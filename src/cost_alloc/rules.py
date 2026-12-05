"""Allocation rules as data (TOML), first match wins, every decision explained.

A target is a team name ("payments") or a shared-cost pool ("pool:support"). Lines that no
rule claims go to "unallocated", which is reported as its own row so totals still reconcile.
"""

from __future__ import annotations

import re
import tomllib
from dataclasses import dataclass, field
from fractions import Fraction
from pathlib import Path

from .mapping import Item

RULE_TYPES = ("tag", "account", "resource", "service", "default")
METHODS = ("even", "proportional", "fixed", "driver")
POOL = "pool:"
UNALLOCATED = "unallocated"

_COMMON = {"name", "type", "team", "pool", "when_service", "when_account", "when_charge_type", "note"}
_ALLOWED = {
    "tag": _COMMON | {"key", "map", "passthrough"},
    "account": _COMMON | {"map", "accounts"},
    "resource": _COMMON | {"pattern", "ignore_case"},
    "service": _COMMON | {"services", "pattern"},
    "default": _COMMON,
}
_POOL_KEYS = {"name", "method", "targets", "shares", "driver", "note"}


@dataclass
class Issue:
    level: str  # error | warn
    where: str
    message: str

    def __str__(self) -> str:
        return f"{self.level.upper():5} {self.where}: {self.message}"


class RulesError(ValueError):
    def __init__(self, issues: list[Issue]):
        self.issues = issues
        super().__init__("; ".join(str(i) for i in issues if i.level == "error"))


def norm_target(s: str) -> str:
    s = str(s).strip().lower()
    if s.startswith(POOL):
        return POOL + s[len(POOL):].strip()
    return s


def is_pool(t: str) -> bool:
    return t.startswith(POOL)


@dataclass
class Pool:
    name: str
    method: str
    targets: list[str] | None = None
    shares: dict[str, Fraction] | None = None
    driver: str | None = None
    note: str = ""

    @property
    def key(self) -> str:
        return POOL + self.name


@dataclass
class Rule:
    idx: int
    name: str
    type: str
    target: str | None = None
    key: str | None = None
    map: dict[str, str] = field(default_factory=dict)
    passthrough: bool = True
    accounts: set[str] = field(default_factory=set)
    regex: re.Pattern | None = None
    services: set[str] = field(default_factory=set)
    when_service: re.Pattern | None = None
    when_account: set[str] | None = None
    when_charge: set[str] | None = None
    teams: frozenset[str] | None = None

    def _ok(self, t: str) -> bool:
        return is_pool(t) or self.teams is None or t in self.teams

    def match(self, it: Item) -> tuple[str | None, str]:
        """Return (target, detail). target None means no match; detail may explain a fall-through."""
        if self.when_service is not None and not self.when_service.search(it.service):
            return None, ""
        if self.when_account is not None and it.account not in self.when_account:
            return None, ""
        if self.when_charge is not None and it.charge_type not in self.when_charge:
            return None, ""
        t = self.type
        if t == "tag":
            raw = it.tags.get(self.key)
            if raw is None or not raw.strip():
                return None, ""
            v = raw.strip().lower()
            team = self.map.get(v) or (v if self.passthrough else None)
            if team is None:
                return None, f"tag {self.key}={raw!r} has no mapping"
            if not self._ok(team):
                return None, f"tag {self.key}={raw!r} is not a known team"
            return team, f"tag {self.key}={raw}" + (f" -> {team}" if team != v else "")
        if t == "account":
            if self.map:
                team = self.map.get(it.account)
                return (team, f"account {it.account} -> {team}") if team else (None, "")
            return (self.target, f"account {it.account}") if it.account in self.accounts else (None, "")
        if t == "resource":
            if not it.resource_id:
                return None, ""
            m = self.regex.search(it.resource_id)
            if not m:
                return None, ""
            if self.target:
                return self.target, f"resource_id matches /{self.regex.pattern}/"
            team = norm_target(m.group("team"))
            if not self._ok(team):
                return None, f"resource_id team part {team!r} is not a known team"
            return team, f"resource_id matches /{self.regex.pattern}/, team={team}"
        if t == "service":
            if self.services and it.service.lower() in self.services:
                return self.target, f"service {it.service}"
            if self.regex is not None and self.regex.search(it.service):
                return self.target, f"service {it.service} matches /{self.regex.pattern}/"
            return None, ""
        return self.target, "default"


@dataclass
class RuleSet:
    rules: list[Rule]
    pools: dict[str, Pool]
    teams: frozenset[str] | None
    required_tag: str
    tag_keys: list[str]
    pool_order: list[str]  # pool keys in topological order (upstream first)
    issues: list[Issue] = field(default_factory=list)

    def assign(self, it: Item) -> tuple[str, int, str]:
        notes = []
        for r in self.rules:
            target, detail = r.match(it)
            if target is not None:
                if notes:
                    detail += "; after: " + "; ".join(notes)
                return target, r.idx, detail
            if detail:
                notes.append(detail)
        return UNALLOCATED, -1, "; ".join(notes) or "no rule matched"

    def tagged(self, it: Item) -> bool:
        """Has the required tag with a usable value (a known team when teams are declared)."""
        v = it.tags.get(self.required_tag)
        if not v or not v.strip():
            return False
        return self.teams is None or v.strip().lower() in self.teams


def _cycle(edges: dict[str, list[str]]) -> list[str] | None:
    color: dict[str, int] = {}
    stack: list[str] = []

    def dfs(u: str) -> list[str] | None:
        color[u] = 1
        stack.append(u)
        for v in edges.get(u, []):
            if color.get(v) == 1:
                return stack[stack.index(v):] + [v]
            if color.get(v, 0) == 0:
                c = dfs(v)
                if c:
                    return c
        stack.pop()
        color[u] = 2
        return None

    for u in sorted(edges):
        if color.get(u, 0) == 0:
            c = dfs(u)
            if c:
                return c
    return None


def _topo(edges: dict[str, list[str]], nodes: list[str]) -> list[str]:
    indeg = {n: 0 for n in nodes}
    for u in nodes:
        for v in edges.get(u, []):
            if v in indeg:
                indeg[v] += 1
    ready = sorted(n for n in nodes if indeg[n] == 0)
    out = []
    while ready:
        u = ready.pop(0)
        out.append(u)
        for v in edges.get(u, []):
            if v in indeg:
                indeg[v] -= 1
                if indeg[v] == 0:
                    ready.append(v)
                    ready.sort()
    return out


def parse_rules(data: dict) -> tuple[RuleSet | None, list[Issue]]:
    issues: list[Issue] = []

    def err(where: str, msg: str) -> None:
        issues.append(Issue("error", where, msg))

    def warn(where: str, msg: str) -> None:
        issues.append(Issue("warn", where, msg))

    for k in sorted(set(data) - {"settings", "rule", "pool"}):
        warn(k, "unknown top-level table (expected [settings], [[rule]], [[pool]])")
    settings = data.get("settings", {})
    teams_raw = settings.get("teams")
    teams = frozenset(norm_target(t) for t in teams_raw) if teams_raw else None
    if teams and any(is_pool(t) for t in teams):
        err("settings.teams", "team names cannot start with 'pool:'")
    if teams and UNALLOCATED in teams:
        err("settings.teams", f"'{UNALLOCATED}' is reserved")
    required_tag = str(settings.get("required_tag", "team")).lower()
    tag_keys = [str(k).lower() for k in settings.get("tag_keys", [required_tag])]

    # Pools first, so rule targets can be checked against them.
    pools: dict[str, Pool] = {}
    for i, p in enumerate(data.get("pool", []), start=1):
        where = f"pool #{i} ({p.get('name', '?')})"
        for k in sorted(set(p) - _POOL_KEYS):
            warn(where, f"unknown key '{k}'")
        name = str(p.get("name", "")).strip().lower()
        if not name:
            err(where, "pool needs a name")
            continue
        if name in pools:
            err(where, f"duplicate pool name '{name}'")
            continue
        method = p.get("method", "proportional")
        if method not in METHODS:
            err(where, f"method '{method}' is not one of {', '.join(METHODS)}")
            continue
        targets = [norm_target(t) for t in p["targets"]] if p.get("targets") else None
        shares = None
        if method == "fixed":
            raw = p.get("shares")
            if not raw:
                err(where, "fixed method needs shares = {target = percent, ...}")
                continue
            try:
                shares = {norm_target(k): Fraction(str(v)) for k, v in raw.items()}
            except (ValueError, ZeroDivisionError):
                err(where, "shares must be numbers")
                continue
            total = sum(shares.values())
            if total != 100:
                err(where, f"shares sum to {float(total):g}, not 100")
            if any(v < 0 for v in shares.values()):
                err(where, "shares cannot be negative")
            if targets and set(targets) != set(shares):
                warn(where, "targets differ from shares keys; shares win for the fixed method")
            targets = list(shares)
        elif p.get("shares"):
            warn(where, f"shares are ignored for the {method} method")
        driver = p.get("driver")
        if method == "driver" and not driver:
            err(where, "driver method needs driver = '<name in the driver CSV>'")
        if targets is not None and not targets:
            err(where, "targets is empty")
        pools[name] = Pool(name, method, targets, shares, str(driver) if driver else None, str(p.get("note", "")))

    def check_target(where: str, t: str) -> None:
        if is_pool(t):
            if t[len(POOL):] not in pools:
                err(where, f"target '{t}' refers to an undefined pool")
        elif t == UNALLOCATED:
            pass
        elif teams is not None and t not in teams:
            err(where, f"team '{t}' is not in settings.teams")

    for p in pools.values():
        for t in p.targets or []:
            check_target(f"pool {p.name}", t)
            if t == p.key:
                err(f"pool {p.name}", "pool targets itself")

    rules: list[Rule] = []
    names: set[str] = set()
    seen_default = None
    used_pools: set[str] = set()
    for i, r in enumerate(data.get("rule", []), start=1):
        name = str(r.get("name") or f"rule {i}")
        where = f"rule #{i} ({name})"
        typ = r.get("type")
        if typ not in RULE_TYPES:
            err(where, f"type '{typ}' is not one of {', '.join(RULE_TYPES)}")
            continue
        for k in sorted(set(r) - _ALLOWED[typ]):
            warn(where, f"unknown key '{k}' for a {typ} rule")
        if name in names:
            warn(where, "duplicate rule name; explanations will be ambiguous")
        names.add(name)
        if seen_default:
            warn(where, f"unreachable: comes after the default rule '{seen_default}'")
        if "team" in r and "pool" in r:
            err(where, "set team or pool, not both")
            continue
        target = norm_target(r["team"]) if "team" in r else (POOL + str(r["pool"]).strip().lower() if "pool" in r else None)
        rule = Rule(i, name, typ, target=target, teams=teams)
        try:
            if r.get("when_service"):
                rule.when_service = re.compile(str(r["when_service"]), re.I)
            if r.get("when_account"):
                rule.when_account = {str(a) for a in r["when_account"]}
            if r.get("when_charge_type"):
                rule.when_charge = {str(c).lower() for c in r["when_charge_type"]}
        except re.error as e:
            err(where, f"bad when_service regex: {e}")
            continue
        if typ == "tag":
            if not r.get("key"):
                err(where, "tag rule needs key = '<tag name>'")
                continue
            rule.key = str(r["key"]).strip().lower()
            rule.map = {str(k).strip().lower(): norm_target(v) for k, v in r.get("map", {}).items()}
            rule.passthrough = bool(r.get("passthrough", not rule.map))
            if target:
                err(where, "tag rules take their team from the tag value (or map); drop team/pool")
            for v in rule.map.values():
                check_target(where, v)
        elif typ == "account":
            if r.get("map"):
                rule.map = {str(k).strip(): norm_target(v) for k, v in r["map"].items()}
                for v in rule.map.values():
                    check_target(where, v)
                if target:
                    warn(where, "team/pool is ignored when map is given")
            elif r.get("accounts") and target:
                rule.accounts = {str(a).strip() for a in r["accounts"]}
            else:
                err(where, "account rule needs map = {account = team} or accounts = [...] with team/pool")
                continue
        elif typ == "resource":
            if not r.get("pattern"):
                err(where, "resource rule needs pattern = '<regex on resource_id>'")
                continue
            try:
                rule.regex = re.compile(str(r["pattern"]), re.I if r.get("ignore_case") else 0)
            except re.error as e:
                err(where, f"bad regex: {e}")
                continue
            if not target and "team" not in rule.regex.groupindex:
                err(where, "resource rule needs team/pool or a (?P<team>...) group in the pattern")
                continue
        elif typ == "service":
            if r.get("services"):
                rule.services = {str(s).strip().lower() for s in r["services"]}
            if r.get("pattern"):
                try:
                    rule.regex = re.compile(str(r["pattern"]), re.I)
                except re.error as e:
                    err(where, f"bad regex: {e}")
                    continue
            if not rule.services and rule.regex is None:
                err(where, "service rule needs services = [...] or pattern")
                continue
            if not target:
                err(where, "service rule needs team or pool")
                continue
        else:
            if not target:
                err(where, "default rule needs team or pool")
                continue
            seen_default = name
        if target:
            check_target(where, target)
        for t in [target, *rule.map.values()]:
            if t and is_pool(t):
                used_pools.add(t[len(POOL):])
        rules.append(rule)

    edges = {p.key: [t for t in (p.targets or []) if is_pool(t)] for p in pools.values()}
    for p in pools.values():
        used_pools.update(t[len(POOL):] for t in edges[p.key])
    cyc = _cycle(edges)
    if cyc:
        err("pools", "allocation cycle: " + " -> ".join(cyc))
    for name in sorted(set(pools) - used_pools):
        warn(f"pool {name}", "defined but no rule or pool sends cost to it")
    if not rules:
        err("rules", "no usable [[rule]] entries")
    if any(i.level == "error" for i in issues):
        return None, issues
    order = _topo(edges, sorted(edges))
    rs = RuleSet(rules, pools, teams, required_tag, tag_keys, order, issues)
    return rs, issues


def load_rules(path: str | Path) -> RuleSet:
    rs, issues = lint_file(path)
    if rs is None:
        raise RulesError(issues)
    return rs


def lint_file(path: str | Path) -> tuple[RuleSet | None, list[Issue]]:
    p = Path(path).expanduser()
    try:
        data = tomllib.loads(p.read_text(encoding="utf-8-sig"))
    except tomllib.TOMLDecodeError as e:
        return None, [Issue("error", p.name, f"TOML syntax: {e}")]
    return parse_rules(data)
