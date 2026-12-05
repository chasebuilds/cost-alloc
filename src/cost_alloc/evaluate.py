"""Eval against synthetic data with known owners and planted anomalies.

One author wrote both the generator and the allocator. The numbers show the tool does what
the generator's world rewards; they are not evidence about any real bill.
"""

from __future__ import annotations

import csv
import json
import time
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

from .allocate import Allocator, load_budgets
from .anomaly import Params, detect
from .generate import Spec, build, write
from .mapping import Mapping, open_rows
from .rules import load_rules
from .shared import load_drivers

WINDOW = {"spike": (-1, 1), "ramp": (0, 21), "new": (0, 7)}  # match tolerance in days around the planted start / end


@dataclass
class Tally:
    lines: int = 0
    correct: int = 0
    cost: Decimal = Decimal(0)
    correct_cost: Decimal = Decimal(0)

    def add(self, ok: bool, c: Decimal) -> None:
        self.lines += 1
        self.correct += ok
        self.cost += abs(c)
        if ok:
            self.correct_cost += abs(c)


@dataclass
class EvalResult:
    by_rule_type: dict = field(default_factory=dict)
    by_tag_status: dict = field(default_factory=dict)
    recon: list = field(default_factory=list)
    anomaly: dict = field(default_factory=dict)
    coverage_err: list = field(default_factory=list)  # (seed, month, team, true_pct, est_pct)
    coverage_overall: list = field(default_factory=list)
    rows: int = 0
    seconds: float = 0.0
    seeds: list = field(default_factory=list)
    days: int = 0


def _match(a, p) -> bool:
    if (a.team, a.service) != (p["team"], p["service"]):
        return False
    s = date.fromisoformat(p["start"])
    lo, hi = WINDOW[p["kind"]]
    end = s + timedelta(days=(p["days"] - 1 if p["kind"] == "spike" else 0) + hi)
    return s + timedelta(days=lo) <= date.fromisoformat(a.start) <= end


def run(seeds: list[int], days: int, workdir: str | Path, params: Params | None = None) -> EvalResult:
    params = params or Params()
    workdir = Path(workdir).expanduser()
    ev = EvalResult(seeds=list(seeds), days=days)
    an = {k: {"planted": 0, "found": 0, "found_same_kind": 0, "flags": 0, "true_flags": 0} for k in ("spike", "ramp", "new")}
    for seed in seeds:
        spec = build(Spec(seed=seed, days=days))
        paths = write(workdir / f"seed-{seed}", spec)
        with open(paths["truth"], encoding="utf-8", newline="") as fh:
            truth = [(r["owner"], r["tag_status"]) for r in csv.DictReader(fh)]
        rules = load_rules(paths["rules"])
        mapping = Mapping.load(paths["mapping"])
        true_cov: dict[tuple[str, str], list[Decimal]] = {}
        types = {r.idx: r.type for r in rules.rules}

        def on_line(it, target, idx, detail, truth=truth, rules=rules, true_cov=true_cov, types=types):
            owner, status = truth[it.line_no - 2]
            rtype = types.get(idx, "unallocated")
            ok = target == owner
            ev.by_rule_type.setdefault(rtype, Tally()).add(ok, it.cost)
            ev.by_tag_status.setdefault(status, Tally()).add(ok, it.cost)
            if it.charge_type != "upfront" and not owner.startswith("pool:"):
                a = true_cov.setdefault((it.month, owner), [Decimal(0), Decimal(0)])
                a[0] += it.cost
                if rules.tagged(it):
                    a[1] += it.cost

        t0 = time.perf_counter()
        alloc = Allocator(rules, mapping, on_line=on_line).consume(open_rows(paths["billing"]))
        res = alloc.finalize(load_drivers(paths["drivers"]), load_budgets(paths["budgets"]))
        ev.seconds += time.perf_counter() - t0
        ev.rows += alloc.stats.accepted
        for view in ("unblended", "amortized"):
            rs = res.recon[view]
            ev.recon.append({"seed": seed, "view": view, "months": len(rs),
                             "max_abs_residual": max(abs(Decimal(r["residual"])) for r in rs),
                             "exact": sum(1 for r in rs if r["exact_match"]),
                             "billed": sum(Decimal(r["billed"]) for r in rs),
                             "expected": sum(Decimal(r["expected"]) for r in rs),
                             "allocated": sum(Decimal(r["allocated"]) for r in rs)})
        est: dict[tuple[str, str], list[Decimal]] = {}
        for r in res.coverage:
            a = est.setdefault((r["month"], r["team"]), [Decimal(0), Decimal(0)])
            a[0] += Decimal(r["cost"])
            a[1] += Decimal(r["tagged"])
        for key, (tot, tg) in sorted(true_cov.items()):
            if tot <= 0:
                continue
            e = est.get(key, [Decimal(0), Decimal(0)])
            ev.coverage_err.append((seed, key[0], key[1], float(tg / tot * 100), float(e[1] / e[0] * 100) if e[0] > 0 else 0.0))
        t_all = sum(v[0] for v in true_cov.values())
        g_all = sum(v[1] for v in true_cov.values())
        e_all = sum(v[0] for k, v in est.items() if not k[1].startswith("pool:"))
        eg_all = sum(v[1] for k, v in est.items() if not k[1].startswith("pool:"))
        ev.coverage_overall.append((seed, float(g_all / t_all * 100), float(eg_all / e_all * 100)))
        planted = json.loads(paths["planted"].read_text(encoding="utf-8"))
        flags = detect(res.daily, params)
        for a in flags:
            an[a.kind]["flags"] += 1
            if any(_match(a, p) for p in planted):
                an[a.kind]["true_flags"] += 1
        for p in planted:
            an[p["kind"]]["planted"] += 1
            hits = [a for a in flags if _match(a, p)]
            if hits:
                an[p["kind"]]["found"] += 1
            if any(a.kind == p["kind"] for a in hits):
                an[p["kind"]]["found_same_kind"] += 1
    ev.anomaly = an
    return ev


def _pct(a, b) -> str:
    return f"{a / b * 100:.1f}%" if b else "n/a"


def markdown(ev: EvalResult, params: Params) -> str:
    out = [f"# Eval results\n\nSynthetic data, seeds {', '.join(map(str, ev.seeds))}, {ev.days} days each, {ev.rows:,} billing lines in total. "
           f"Allocation pass: {ev.seconds:.1f} s ({ev.rows / max(ev.seconds, 1e-9):,.0f} lines/s, including CSV parsing). "
           "Generated by `cost-alloc eval`. The generator and the tool share one author; read these as a check of the mechanics, not of real-world accuracy.\n"]
    out.append("## Allocation accuracy by rule type\n\nA line is correct when its assigned owner (team or pool) equals the generator's true owner. "
               "Cost accuracy weights by absolute cost; commitment-covered lines cost 0.00 and count only toward line accuracy.\n")
    out.append("| Rule type | Lines | Cost | Line accuracy | Cost accuracy |\n|---|---:|---:|---:|---:|")
    order = ["service", "tag", "account", "resource", "default", "unallocated"]
    for k in sorted(ev.by_rule_type, key=lambda k: order.index(k) if k in order else 99):
        t = ev.by_rule_type[k]
        out.append(f"| {k} | {t.lines:,} | ${t.cost:,.0f} | {_pct(t.correct, t.lines)} | {_pct(t.correct_cost, t.cost)} |")
    tot = Tally()
    for t in ev.by_rule_type.values():
        tot.lines += t.lines
        tot.correct += t.correct
        tot.cost += t.cost
        tot.correct_cost += t.correct_cost
    out.append(f"| **all** | {tot.lines:,} | ${tot.cost:,.0f} | {_pct(tot.correct, tot.lines)} | {_pct(tot.correct_cost, tot.cost)} |\n")
    out.append("By how the generator tagged the resource:\n\n| Tag status | Lines | Line accuracy | Cost accuracy |\n|---|---:|---:|---:|")
    for k in ["tagged", "app-only", "typo", "wrong", "untagged", "shared"]:
        if k in ev.by_tag_status:
            t = ev.by_tag_status[k]
            out.append(f"| {k} | {t.lines:,} | {_pct(t.correct, t.lines)} | {_pct(t.correct_cost, t.cost)} |")
    out.append("\n## Reconciliation\n\nResidual = allocated cents minus expected cents, per month. Expected is the billed total (unblended) or billed minus upfront fees plus "
               "their amortized share (amortized). Exact = the unrounded allocation equals the unrounded total as exact fractions.\n")
    out.append("| Seed | View | Months | Billed | Expected | Allocated | Max abs residual | Exact months |\n|---:|---|---:|---:|---:|---:|---:|---:|")
    for r in ev.recon:
        out.append(f"| {r['seed']} | {r['view']} | {r['months']} | ${r['billed']:,.2f} | ${r['expected']:,.2f} | ${r['allocated']:,.2f} | {r['max_abs_residual']:.2f} | {r['exact']}/{r['months']} |")
    out.append(f"\n## Anomaly detection\n\nParameters: window {params.window} days, z >= {params.z}, floor ${params.min_dollars:.0f}, ramp {params.ramp_short} vs {params.ramp_long} days at x{params.ramp_ratio}. "
               "Precision is per flag kind (a flag is true if it lands on a planted event of any kind in the same team and service within the tolerance window). "
               "Recall is per planted kind (found by a flag of any kind; same-kind recall in its own column). Unplanted flags include real effects the generator "
               "did not mean as anomalies, such as a resource that the rules misallocate.\n")
    out.append("| Kind | Planted | Recall | Same-kind recall | Flags | Precision |\n|---|---:|---:|---:|---:|---:|")
    for k, a in ev.anomaly.items():
        out.append(f"| {k} | {a['planted']} | {_pct(a['found'], a['planted'])} | {_pct(a['found_same_kind'], a['planted'])} | {a['flags']} | {_pct(a['true_flags'], a['flags'])} |")
    errs = [abs(t - e) for _, _, _, t, e in ev.coverage_err]
    out.append("\n## Tag coverage estimate\n\nTrue coverage groups cost by the true owner; the estimate groups it by the owner the rules assigned. "
               "Both use the same definition of tagged (a known team in the `team` tag). Error is in percentage points per team and month.\n")
    if errs:
        errs.sort()
        out.append("| Team-months | Mean abs error | Median | Max |\n|---:|---:|---:|---:|")
        out.append(f"| {len(errs)} | {sum(errs) / len(errs):.2f} pp | {errs[len(errs) // 2]:.2f} pp | {errs[-1]:.2f} pp |\n")
        out.append("| Seed | True overall coverage | Estimated overall coverage |\n|---:|---:|---:|")
        for s, t, e in ev.coverage_overall:
            out.append(f"| {s} | {t:.2f}% | {e:.2f}% |")
    return "\n".join(out) + "\n"
