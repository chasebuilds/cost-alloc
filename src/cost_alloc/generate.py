"""Synthetic billing data with known true owners and planted anomalies.

Everything here is invented: team and app names are generic, account ids end in "-example",
resource ids are random hex. The same author wrote this generator and the allocator, so the
eval measures the tool against the generator's assumptions, not against a real bill.
"""

from __future__ import annotations

import csv
import json
import random
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path

TEAMS = ["payments", "search", "growth", "data-platform", "mobile", "ml-research"]
APPS = {
    "payments": ["checkout", "ledger"],
    "search": ["indexer", "query-api"],
    "growth": ["campaigns", "referrals"],
    "data-platform": ["lakehouse", "etl"],
    "mobile": ["mobile-bff", "push"],
    "ml-research": ["trainer", "notebooks"],
}
TYPO = {"payments": "paymnts", "search": "serch", "growth": "grwth", "data-platform": "data_platfrom", "mobile": "mobil", "ml-research": "ml-reserch"}
ACCT_PROD = "100000000001-example"
ACCT_NONPROD = "100000000002-example"
ACCT_TEAM = {"data-platform": "100000000003-example", "ml-research": "100000000004-example"}
ACCT_NAMES = {ACCT_PROD: "shared-prod", ACCT_NONPROD: "shared-nonprod", ACCT_TEAM["data-platform"]: "data", ACCT_TEAM["ml-research"]: "ml"}

# service -> (usage type, base daily cost range per resource, weekend factor, id prefix)
SERVICES = {
    "Compute": ("BoxUsage:m7.large", (25, 110), 0.8, "i-"),
    "Kubernetes": ("NodeHours", (30, 70), 0.9, "eks-node-"),
    "Object Storage": ("TimedStorage-ByteHrs", (4, 35), 1.0, "bkt-"),
    "Managed Database": ("InstanceUsage:db.r7", (40, 140), 1.0, "db-"),
    "Serverless": ("Request-Units", (2, 25), 0.7, "fn-"),
    "Data Warehouse": ("Compute-Credits", (60, 180), 0.6, "dw-"),
    "GPU Compute": ("GPUHours:g6", (120, 300), 0.9, "i-"),
    "CDN": ("DataTransfer-Out", (10, 60), 1.1, "cdn-"),
    "Message Queue": ("Requests", (3, 18), 0.9, "mq-"),
}
PROFILE = {
    "payments": {"Compute": 4, "Kubernetes": 2, "Managed Database": 2, "Object Storage": 2, "Serverless": 2, "Message Queue": 1},
    "search": {"Compute": 5, "Kubernetes": 3, "Object Storage": 2, "Managed Database": 1, "CDN": 1},
    "growth": {"Compute": 2, "Serverless": 3, "Object Storage": 2, "CDN": 2, "Message Queue": 1},
    "data-platform": {"Data Warehouse": 2, "Compute": 3, "Object Storage": 4, "Kubernetes": 2, "Message Queue": 2},
    "mobile": {"Compute": 2, "CDN": 3, "Serverless": 3, "Object Storage": 1},
    "ml-research": {"GPU Compute": 2, "Compute": 2, "Object Storage": 3, "Data Warehouse": 1},
}
NEW_SERVICES = ["Vector Database", "Search Appliance", "Stream Processing"]
COMMITMENT = "sp-example-0001"


@dataclass
class Resource:
    rid: str
    team: str
    service: str
    account: str
    base: float
    weekend: float
    usage_type: str
    tags: dict
    tag_status: str  # tagged | app-only | typo | wrong | untagged | shared
    owner: str  # true owner: team or pool:<name>
    covered: bool = False
    start_day: int = 0
    tags_json: str = ""


@dataclass
class Planted:
    kind: str
    team: str
    service: str
    start: str
    days: int
    factor: float

    def to_dict(self) -> dict:
        return self.__dict__.copy()


@dataclass
class Spec:
    seed: int = 7
    days: int = 90
    start: date = date(2026, 1, 1)
    scale: int = 1  # multiplies resources per team (the streaming test uses this)
    anomalies: bool = True
    commitment: bool = True
    resources: list = field(default_factory=list)
    planted: list = field(default_factory=list)
    multipliers: dict = field(default_factory=dict)  # (team, service) -> [factor per day]


def _hex(rng: random.Random, n: int = 12) -> str:
    return "".join(rng.choice("0123456789abcdef") for _ in range(n))


def build(spec: Spec) -> Spec:
    rng = random.Random(spec.seed)
    res: list[Resource] = []
    for team in TEAMS:
        for svc, count in PROFILE[team].items():
            ut, (lo, hi), wk, prefix = SERVICES[svc]
            for _ in range(count * spec.scale):
                acct = ACCT_TEAM.get(team) or (ACCT_PROD if rng.random() < 0.8 else ACCT_NONPROD)
                rid = f"eks-node-{team}-{rng.randrange(1000):03d}{_hex(rng, 4)}" if svc == "Kubernetes" else f"{prefix}{_hex(rng)}"
                r = rng.random()
                if svc == "Kubernetes":
                    r = 0.9 if rng.random() < 0.7 else r  # node groups are usually untagged; the naming rule picks them up
                app = rng.choice(APPS[team])
                env = "prod" if acct != ACCT_NONPROD else "staging"
                if r < 0.68:
                    tags, status = {"team": team, "app": app, "env": env}, "tagged"
                elif r < 0.78:
                    tags, status = {"app": app, "env": env}, "app-only"
                elif r < 0.82:
                    tags, status = {"team": TYPO[team], "env": env}, "typo"
                elif r < 0.84:
                    tags, status = {"team": rng.choice([t for t in TEAMS if t != team]), "env": env}, "wrong"
                else:
                    tags, status = ({"env": env} if rng.random() < 0.5 else {}), "untagged"
                res.append(Resource(rid, team, svc, acct, rng.uniform(lo, hi), wk, ut, tags, status, team))
    # commitment-covered compute: zero unblended cost, list cost carried for amortization weights
    if spec.commitment:
        comp = [r for r in res if r.service == "Compute" and r.team in ("payments", "search", "growth") and r.tag_status == "tagged"]
        for r in rng.sample(comp, min(len(comp), 6 * spec.scale)):
            r.covered = True
    shared = [
        ("Shared Networking", "NatGateway-Hours", f"nat-{_hex(rng, 8)}", 95.0, "pool:network"),
        ("Shared Networking", "Transit-Attachment", f"tgw-{_hex(rng, 8)}", 60.0, "pool:network"),
        ("Security Tooling", "Findings-Ingest", f"sec-{_hex(rng, 8)}", 45.0, "pool:security"),
    ]
    for svc, ut, rid, base, owner in shared:
        res.append(Resource(rid, "", svc, ACCT_PROD, base, 1.0, ut, {"env": "prod"}, "shared", owner))
    for i in range(5 * spec.scale):
        res.append(Resource(f"eks-node-shared-{i:03d}{_hex(rng, 4)}", "", "Kubernetes", ACCT_PROD, rng.uniform(40, 55), 1.0,
                            "NodeHours", {"team": "platform", "env": "prod"}, "shared", "pool:platform-cluster"))
    spec.resources = res
    spec.planted = []
    spec.multipliers = {}
    if spec.anomalies and spec.days >= 45:  # shorter spans have no room for history plus events
        _plant(spec, rng)
    for r in spec.resources:
        r.tags_json = json.dumps(r.tags) if r.tags else ""
    return spec


def _series_base(spec: Spec, team: str, svc: str) -> float:
    return sum(r.base for r in spec.resources if r.team == team and r.service == svc and not r.covered)


def _plant(spec: Spec, rng: random.Random) -> None:
    n = spec.days
    candidates = sorted({(r.team, r.service) for r in spec.resources if r.team and not r.covered and _series_base(spec, r.team, r.service) >= 60})
    rng.shuffle(candidates)
    busy: dict[tuple[str, str], list[tuple[int, int]]] = {}

    def free(key, a, b) -> bool:
        return all(b < x - 10 or a > y + 10 for x, y in busy.get(key, []))

    def mult(key) -> list[float]:
        return spec.multipliers.setdefault(key, [1.0] * n)

    for _ in range(max(1, n // 12)):  # spikes
        for _try in range(20):
            key = rng.choice(candidates)
            length = rng.choice([1, 1, 2])
            s = rng.randrange(21, n - 3)
            if free(key, s, s + length):
                f = rng.uniform(2.2, 5.0)
                m = mult(key)
                for d in range(s, s + length):
                    m[d] *= f
                busy.setdefault(key, []).append((s, s + length))
                spec.planted.append(Planted("spike", key[0], key[1], (spec.start + timedelta(days=s)).isoformat(), length, round(f, 2)))
                break
    for _ in range(max(1, n // 30)):  # slow ramps
        for _try in range(20):
            key = rng.choice(candidates)
            dur = rng.randrange(14, 22)
            s = rng.randrange(30, max(31, n - dur - 7))
            if free(key, s, n):
                f = rng.uniform(1.8, 2.6)
                m = mult(key)
                for d in range(s, n):
                    m[d] *= 1 + (f - 1) * min(1.0, (d - s + 1) / dur)
                busy.setdefault(key, []).append((s, n))
                spec.planted.append(Planted("ramp", key[0], key[1], (spec.start + timedelta(days=s)).isoformat(), dur, round(f, 2)))
                break
    for i in range(max(1, n // 30)):  # new services
        team = rng.choice(TEAMS)
        svc = NEW_SERVICES[i % len(NEW_SERVICES)]
        s = rng.randrange(20, n - 10)
        acct = ACCT_TEAM.get(team, ACCT_PROD)
        spec.resources.append(Resource(f"new-{_hex(rng)}", team, svc, acct, rng.uniform(90, 200), 1.0, "Units",
                                       {"team": team, "app": rng.choice(APPS[team]), "env": "prod"}, "tagged", team, start_day=s))
        spec.planted.append(Planted("new", team, svc, (spec.start + timedelta(days=s)).isoformat(), 1, 0.0))


BILLING_COLUMNS = ["date", "account", "service", "resource_id", "usage_type", "cost", "tags", "charge_type", "commitment_id", "term_months", "list_cost"]


def stream(spec: Spec) -> Iterator[tuple[dict, dict]]:
    """Yield (billing row, truth row) pairs day by day. Memory does not grow with days or rows."""
    rng = random.Random(spec.seed * 7919 + 1)
    for d in range(spec.days):
        day = spec.start + timedelta(days=d)
        ds = day.isoformat()
        weekend = day.weekday() >= 5
        trend = 1 + 0.001 * d
        if day.day == 1:
            yield ({"date": ds, "account": ACCT_PROD, "service": "Support", "resource_id": "", "usage_type": "Support-Business",
                    "cost": f"{rng.uniform(1800, 2400):.2f}", "tags": "", "charge_type": "Fee"},
                   {"owner": "pool:support", "tag_status": "shared"})
            if spec.commitment and d == 0:
                yield ({"date": ds, "account": ACCT_PROD, "service": "Savings Plan", "resource_id": COMMITMENT, "usage_type": "ComputeSP:1yrAllUpfront",
                        "cost": "18250.00", "tags": "", "charge_type": "Upfront", "commitment_id": COMMITMENT, "term_months": "12"},
                       {"owner": "pool:commitments", "tag_status": "shared"})
            if d > 0:
                yield ({"date": ds, "account": ACCT_PROD, "service": "Compute", "resource_id": "", "usage_type": "Refund",
                        "cost": f"-{rng.uniform(80, 160):.2f}", "tags": json.dumps({"team": "payments"}), "charge_type": "Refund"},
                       {"owner": "payments", "tag_status": "tagged"})
        for r in spec.resources:
            if d < r.start_day:
                continue
            m = spec.multipliers.get((r.team, r.service))
            f = r.base * trend * (r.weekend if weekend else 1.0) * rng.lognormvariate(0, 0.07) * (m[d] if m else 1.0)
            row = {"date": ds, "account": r.account, "service": r.service, "resource_id": r.rid, "usage_type": r.usage_type,
                   "tags": r.tags_json, "charge_type": "Usage"}
            if r.covered:
                row.update(cost="0.000000", charge_type="Covered", commitment_id=COMMITMENT, list_cost=f"{f:.6f}")
            else:
                row["cost"] = f"{f:.6f}"
            yield row, {"owner": r.owner, "tag_status": r.tag_status}


def drivers_rows(spec: Spec) -> list[dict]:
    rng = random.Random(spec.seed + 99)
    weight = {"payments": 30, "search": 45, "growth": 12, "data-platform": 25, "mobile": 15, "ml-research": 8}
    months = sorted({(spec.start + timedelta(days=d)).isoformat()[:7] for d in range(spec.days)})
    return [{"month": m, "driver": "vcpu_hours", "target": t, "value": f"{w * 720 * rng.uniform(0.85, 1.15):.1f}"} for m in months for t, w in weight.items()]


def budget_rows(spec: Spec) -> list[dict]:
    rng = random.Random(spec.seed + 7)
    months = sorted({(spec.start + timedelta(days=d)).isoformat()[:7] for d in range(spec.days)})
    out = []
    for t in TEAMS:
        base = sum(r.base for r in spec.resources if r.owner == t and not r.covered and r.start_day == 0) * 30
        for m in months:
            out.append({"month": m, "team": t, "budget": f"{round(base * rng.uniform(1.3, 1.65), -2):.2f}"})
    return out


RULES_TOML = """# Example allocation rules for the synthetic data set. First match wins.
[settings]
teams = ["payments", "search", "growth", "data-platform", "mobile", "ml-research"]
required_tag = "team"
tag_keys = ["team", "app", "env"]

# 1. Shared costs go to pools before anything else looks at them.
[[rule]]
name = "shared services"
type = "service"
services = ["Support"]
pool = "support"

[[rule]]
name = "shared networking"
type = "service"
services = ["Shared Networking"]
pool = "network"

[[rule]]
name = "security tooling"
type = "service"
services = ["Security Tooling"]
pool = "security"

[[rule]]
name = "commitment fees"
type = "service"
services = ["Savings Plan"]
pool = "commitments"

[[rule]]
name = "shared cluster nodes"
type = "resource"
pattern = "^eks-node-shared-"
pool = "platform-cluster"

# 2. Tags.
[[rule]]
name = "team tag"
type = "tag"
key = "team"

[[rule]]
name = "app tag"
type = "tag"
key = "app"
map = { checkout = "payments", ledger = "payments", indexer = "search", "query-api" = "search", campaigns = "growth", referrals = "growth", lakehouse = "data-platform", etl = "data-platform", "mobile-bff" = "mobile", push = "mobile", trainer = "ml-research", notebooks = "ml-research" }

# 3. Dedicated accounts.
[[rule]]
name = "team accounts"
type = "account"
map = { "100000000003-example" = "data-platform", "100000000004-example" = "ml-research" }

# 4. Naming conventions.
[[rule]]
name = "team node groups"
type = "resource"
pattern = "^eks-node-(?P<team>[a-z-]+?)-[0-9]"

# 5. Service defaults: a best guess for whoever uses the service most.
[[rule]]
name = "cdn default"
type = "service"
services = ["CDN"]
team = "mobile"

[[rule]]
name = "warehouse default"
type = "service"
services = ["Data Warehouse"]
team = "data-platform"

[[pool]]
name = "support"
method = "proportional"

[[pool]]
name = "security"
method = "even"

[[pool]]
name = "network"
method = "fixed"
shares = { "pool:platform-cluster" = 40, payments = 15, search = 15, growth = 10, mobile = 10, "data-platform" = 5, "ml-research" = 5 }

[[pool]]
name = "platform-cluster"
method = "driver"
driver = "vcpu_hours"

[[pool]]
name = "commitments"
method = "proportional"
targets = ["payments", "search", "growth"]
"""

MAPPING_TOML = """# Generic schema: the column names already match, so this mostly declares charge types.
[columns]
date = "date"
account = "account"
service = "service"
resource_id = "resource_id"
usage_type = "usage_type"
cost = "cost"
tags = "tags"
charge_type = "charge_type"
commitment_id = "commitment_id"
term_months = "term_months"
list_cost = "list_cost"

[charge_types]
upfront = ["Upfront"]
covered = ["Covered"]
credit = ["Refund", "Credit"]
fee = ["Fee"]

[amortization]
default_term_months = 12
allocate_by = "covered"
"""


def write(out: str | Path, spec: Spec) -> dict[str, Path]:
    """Write billing.csv, truth.csv, planted.json, rules.toml, mapping.toml, drivers.csv, budgets.csv."""
    out = Path(out).expanduser()
    out.mkdir(parents=True, exist_ok=True)
    paths = {k: out / v for k, v in {"billing": "billing.csv", "truth": "truth.csv", "planted": "planted.json", "rules": "rules.toml",
                                     "mapping": "mapping.toml", "drivers": "drivers.csv", "budgets": "budgets.csv"}.items()}
    with open(paths["billing"], "w", encoding="utf-8", newline="") as fb, open(paths["truth"], "w", encoding="utf-8", newline="") as ft:
        wb = csv.DictWriter(fb, fieldnames=BILLING_COLUMNS, restval="")
        wt = csv.DictWriter(ft, fieldnames=["line", "owner", "tag_status"])
        wb.writeheader()
        wt.writeheader()
        for i, (row, truth) in enumerate(stream(spec), start=2):
            wb.writerow(row)
            wt.writerow({"line": i, **truth})
    paths["planted"].write_text(json.dumps([p.to_dict() for p in spec.planted], indent=2) + "\n", encoding="utf-8")
    paths["rules"].write_text(RULES_TOML, encoding="utf-8")
    paths["mapping"].write_text(MAPPING_TOML, encoding="utf-8")
    for key, rows, cols in (("drivers", drivers_rows(spec), ["month", "driver", "target", "value"]), ("budgets", budget_rows(spec), ["month", "team", "budget"])):
        with open(paths[key], "w", encoding="utf-8", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=cols)
            w.writeheader()
            w.writerows(rows)
    return paths
