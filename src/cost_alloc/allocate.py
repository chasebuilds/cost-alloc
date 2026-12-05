"""Streaming allocation: one pass over the line items, aggregates bounded by dimensions, not rows.

Per line: assign a target with the rules, then add the exact cost into a handful of
aggregates (month x target, month x target x service, day x target x service, rule stats,
bounded top-k offenders). Nothing per line is kept, except upfront commitment fees, which
are rare. finalize() runs the shared-cost splits, amortization and rounding.
"""

from __future__ import annotations

import csv
import math
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, localcontext
from fractions import Fraction
from pathlib import Path

from .amortize import month_range, schedule
from .mapping import Item, Mapping, ReadStats, iter_items
from .money import EXACT, ZERO, cents_str, largest_remainder, round_half_up_cents
from .rules import UNALLOCATED, RuleSet, is_pool
from .shared import Drivers, Flow, split_month
from .sketch import TopK

VIEWS = ("unblended", "amortized")


@dataclass
class Result:
    months: list[str]
    teams: list[str]
    showback: dict[str, list[dict]]  # view -> rows
    recon: dict[str, list[dict]]
    flows: dict[str, list[Flow]]
    notes: list[str]
    rule_stats: list[dict]
    coverage: list[dict]
    top_untagged: list[dict]
    top_unallocated: list[dict]
    untagged_exact: bool
    unallocated_exact: bool
    amortization: list[dict]
    read: ReadStats
    daily: dict[tuple[str, str, str], Decimal]
    billed: dict[str, Decimal]
    invalid_tag_lines: int
    budgets_given: bool = False
    meta: dict = field(default_factory=dict)


Budgets = dict[tuple[str, str], int]  # (month, team) -> cents


def load_budgets(path: str | Path | None) -> Budgets:
    out: Budgets = {}
    if not path:
        return out
    from .money import parse_cost

    p = Path(path).expanduser()
    with open(p, encoding="utf-8-sig", newline="") as fh:
        for n, row in enumerate(csv.DictReader(fh), start=2):
            try:
                key = (row["month"].strip()[:7], row["team"].strip().lower())
                out[key] = out.get(key, 0) + round_half_up_cents(parse_cost(row["budget"]))
            except (KeyError, AttributeError, ValueError) as e:
                raise ValueError(f"{p.name} line {n}: need month, team, budget ({e})") from e
    return out


class Allocator:
    def __init__(self, rules: RuleSet, mapping: Mapping | None = None, *, top_k: int = 200,
                 on_line: Callable[[Item, str, int, str], None] | None = None):
        self.rules = rules
        self.mapping = mapping or Mapping()
        self.on_line = on_line
        self.stats = ReadStats()
        self.billed: dict[str, Decimal] = {}
        self.direct: dict[tuple[str, str], Decimal] = {}
        self.svc: dict[tuple[str, str, str], list[Decimal]] = {}  # (month, target, service) -> [total, tagged]
        self.daily: dict[tuple[str, str, str], Decimal] = {}
        self.rule_hits: dict[int, list] = {}
        self.untagged = TopK(top_k)
        self.unalloc = TopK(top_k)
        self.upfront: list[tuple[Item, str]] = []
        self.covered: dict[tuple[str, str, str], Decimal] = {}
        self.invalid_tag_lines = 0

    def consume(self, rows: Iterable[dict]) -> Allocator:
        with localcontext(EXACT):
            for it in iter_items(rows, self.mapping, self.stats):
                self.add(it)
        return self

    def add(self, it: Item) -> None:
        rules = self.rules
        target, idx, detail = rules.assign(it)
        if self.on_line is not None:
            self.on_line(it, target, idx, detail)
        c = it.cost
        m = it.month
        self.billed[m] = self.billed.get(m, ZERO) + c
        k = (m, target)
        self.direct[k] = self.direct.get(k, ZERO) + c
        h = self.rule_hits.get(idx)
        if h is None:
            self.rule_hits[idx] = [1, c]
        else:
            h[0] += 1
            h[1] += c
        if it.charge_type == "upfront":
            self.upfront.append((it, target))
            return
        tagged = rules.tagged(it)
        if not tagged and it.tags.get(rules.required_tag):
            self.invalid_tag_lines += 1
        sk = (m, target, it.service)
        s = self.svc.get(sk)
        if s is None:
            self.svc[sk] = [c, c if tagged else ZERO]
        else:
            s[0] += c
            if tagged:
                s[1] += c
        dk = (it.date, target, it.service)
        self.daily[dk] = self.daily.get(dk, ZERO) + c
        if it.charge_type == "covered" and it.commitment_id:
            w = it.list_cost if it.list_cost is not None else (abs(c) or Decimal(1))
            ck = (m, it.commitment_id, target)
            self.covered[ck] = self.covered.get(ck, ZERO) + w
        if c > 0:
            key = it.resource_id or f"(no resource id) {it.service} / {it.account}"
            if not tagged:
                self.untagged.add(key, c, (it.service, it.account, target))
            if target == UNALLOCATED:
                self.unalloc.add(key, c, (it.service, it.account, detail))

    # ---------- finalize ----------

    def _amortize(self, months: list[str], direct: dict[tuple[str, str], Fraction]) -> list[dict]:
        rows = []
        for it, target in self.upfront:
            fee = Fraction(it.cost)
            direct[(it.month, target)] = direct.get((it.month, target), Fraction(0)) - fee
            term = it.term_months or self.mapping.default_term_months
            start = date.fromisoformat(it.date)
            parts, deferred, term_days = schedule(fee, start, term, months)
            cid = it.commitment_id or it.resource_id or f"line {it.line_no}"
            for m, amt, days in parts:
                weights = {}
                if self.mapping.amortize_by == "covered":
                    weights = {t: Fraction(w) for (mm, c, t), w in self.covered.items() if mm == m and c == cid and w > 0}
                if weights:
                    tw = sum(weights.values())
                    for t, w in weights.items():
                        direct[(m, t)] = direct.get((m, t), Fraction(0)) + amt * w / tw
                    to = ", ".join(sorted(weights)) + " (by covered usage)"
                else:
                    direct[(m, target)] = direct.get((m, target), Fraction(0)) + amt
                    to = target + " (fee owner)"
                rows.append({"commitment": cid, "purchased": it.date, "fee": cents_str(round_half_up_cents(fee)), "term_months": term,
                             "term_days": term_days, "month": m, "days": days, "amount": cents_str(round_half_up_cents(amt)),
                             "assigned_to": to})
            rows.append({"commitment": cid, "purchased": it.date, "fee": cents_str(round_half_up_cents(fee)), "term_months": term,
                         "term_days": term_days, "month": "after window", "days": None,
                         "amount": cents_str(round_half_up_cents(deferred)), "assigned_to": "prepaid balance (not in any month shown)"})
        return rows

    def finalize(self, drivers: Drivers | None = None, budgets: Budgets | None = None, *, top_n: int = 25) -> Result:
        drivers = drivers or {}
        budgets = budgets or {}
        months = month_range(min(self.billed), max(self.billed)) if self.billed else []
        base = {k: Fraction(v) for k, v in self.direct.items()}
        amort_direct = dict(base)
        amort_rows = self._amortize(months, amort_direct) if self.upfront else []
        notes: list[str] = []
        showback: dict[str, list[dict]] = {}
        recon: dict[str, list[dict]] = {}
        flows: dict[str, list[Flow]] = {}
        teams: set[str] = set()
        for view, direct in (("unblended", base), ("amortized", amort_direct)):
            per_month: dict[str, dict[str, int]] = {}
            direct_cents: dict[str, dict[str, int]] = {}
            flows[view] = []
            recon[view] = []
            for m in months:
                dm = {t: v for (mm, t), v in direct.items() if mm == m}
                final, fl, nt = split_month(m, dm, self.rules, drivers)
                flows[view].extend(fl)
                if view == "unblended":
                    notes.extend(nt)
                exact_total = sum(dm.values(), Fraction(0))
                total_c = round_half_up_cents(exact_total)
                cents = largest_remainder(final, total_c)
                per_month[m] = cents
                direct_cents[m] = {t: round_half_up_cents(v) for t, v in dm.items() if not is_pool(t)}
                teams.update(cents)
                billed_c = round_half_up_cents(self.billed.get(m, ZERO))
                expected_c = billed_c if view == "unblended" else total_c
                floors = sum(math.floor(v * 100) for v in final.values())
                exact = sum(final.values(), Fraction(0)) == exact_total
                if view == "unblended":
                    exact = exact and exact_total == Fraction(self.billed.get(m, ZERO))
                recon[view].append({
                    "view": view, "month": m,
                    "billed": cents_str(billed_c),
                    "expected": cents_str(expected_c),
                    "allocated": cents_str(sum(cents.values())),
                    "residual": cents_str(sum(cents.values()) - expected_c),
                    "exact_match": exact,
                    "remainder_cents": total_c - floors,
                    "targets": len(cents),
                })
            rows = []
            for t in sorted(teams):
                prev = None
                for m in months:
                    tot = per_month[m].get(t, 0)
                    d = direct_cents[m].get(t, 0)
                    b = budgets.get((m, t))
                    row = {"view": view, "month": m, "team": t, "direct": cents_str(d), "shared": cents_str(tot - d), "total": cents_str(tot),
                           "mom_delta": cents_str(tot - prev) if prev is not None else "",
                           "mom_pct": (f"{(tot - prev) / prev * 100:.1f}" if prev else "") if prev is not None else "",
                           "budget": cents_str(b) if b is not None else "",
                           "variance": cents_str(tot - b) if b is not None else "",
                           "budget_used_pct": f"{tot / b * 100:.1f}" if b else ""}
                    rows.append(row)
                    prev = tot
            showback[view] = rows
        rule_stats = []
        for r in self.rules.rules:
            n, c = self.rule_hits.get(r.idx, [0, ZERO])
            rule_stats.append({"order": r.idx, "name": r.name, "type": r.type, "lines": n, "cost": cents_str(round_half_up_cents(c))})
        n, c = self.rule_hits.get(-1, [0, ZERO])
        rule_stats.append({"order": "", "name": "(no rule matched)", "type": "unallocated", "lines": n, "cost": cents_str(round_half_up_cents(c))})
        coverage = []
        for (m, t, s), (tot, tg) in sorted(self.svc.items()):
            coverage.append({"month": m, "team": t, "service": s, "cost": cents_str(round_half_up_cents(tot)),
                             "tagged": cents_str(round_half_up_cents(tg)), "coverage_pct": f"{tg / tot * 100:.1f}" if tot > 0 else ""})

        def offenders(top: TopK, kind: str) -> list[dict]:
            out = []
            for e in top.top(top_n):
                meta = e["meta"]
                out.append({"resource": e["key"], "service": meta[0], "account": meta[1],
                            ("allocated_to" if kind == "untagged" else "why"): meta[2],
                            "cost": cents_str(round_half_up_cents(e["cost"])),
                            "error_bound": cents_str(round_half_up_cents(e["error_bound"])), "lines": e["lines_seen"]})
            return out

        return Result(
            months=months, teams=sorted(teams), showback=showback, recon=recon, flows=flows, notes=notes,
            rule_stats=rule_stats, coverage=coverage,
            top_untagged=offenders(self.untagged, "untagged"), top_unallocated=offenders(self.unalloc, "unallocated"),
            untagged_exact=self.untagged.exact, unallocated_exact=self.unalloc.exact,
            amortization=amort_rows, read=self.stats, daily=self.daily, billed=self.billed,
            invalid_tag_lines=self.invalid_tag_lines, budgets_given=bool(budgets),
        )
