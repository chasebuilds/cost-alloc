"""Shared-cost pools: split a month's pool total across teams (or other pools), exactly.

Pools are processed upstream first (topological order, cycles rejected when the rules load),
so a pool that receives cost from another pool is split only after it has everything. All
arithmetic is Fraction: the month total before and after the splits is identical, not
approximately identical.
"""

from __future__ import annotations

import csv
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path

from .money import MoneyError, parse_cost
from .rules import POOL, UNALLOCATED, RuleSet, is_pool


@dataclass
class Flow:
    month: str
    pool: str
    target: str
    amount: Fraction
    method: str
    weight: Fraction
    note: str = ""


# drivers[(month, driver)] = {target: value}
Drivers = dict[tuple[str, str], dict[str, Fraction]]


def load_drivers(path: str | Path | None) -> Drivers:
    """Driver table CSV with columns month, driver, target, value (e.g. vCPU-hours per team)."""
    out: Drivers = {}
    if not path:
        return out
    p = Path(path).expanduser()
    with open(p, encoding="utf-8-sig", newline="") as fh:
        for n, row in enumerate(csv.DictReader(fh), start=2):
            try:
                month = row["month"].strip()[:7]
                key = (month, row["driver"].strip())
                target = row["target"].strip().lower()
                val = Fraction(parse_cost(row["value"]))
            except (KeyError, AttributeError, MoneyError) as e:
                raise ValueError(f"{p.name} line {n}: need month, driver, target, value ({e})") from e
            if val < 0:
                raise ValueError(f"{p.name} line {n}: driver values cannot be negative")
            bucket = out.setdefault(key, {})
            bucket[target] = bucket.get(target, Fraction(0)) + val
    return out


def _weights(pool, month: str, amounts: dict[str, Fraction], direct: dict[str, Fraction], drivers: Drivers) -> tuple[dict, str, str]:
    """Return ({target: weight}, method actually used, note)."""
    teams_present = sorted(t for t in direct if not is_pool(t) and t != UNALLOCATED)
    targets = pool.targets if pool.targets is not None else teams_present
    m = pool.method
    if m == "fixed":
        return {t: w for t, w in pool.shares.items() if w > 0}, m, ""
    if m == "driver":
        table = drivers.get((month, pool.driver), {})
        w = {t: v for t, v in table.items() if v > 0 and (pool.targets is None or t in pool.targets)}
        if w:
            return w, m, ""
        note = f"no '{pool.driver}' driver rows for {month}; fell back to proportional"
        m = "proportional"
    else:
        note = ""
    if m == "proportional":
        w = {t: direct.get(t, Fraction(0)) for t in targets}
        w = {t: v for t, v in w.items() if v > 0}
        if w:
            return w, m, note
        note = (note + "; " if note else "") + "no positive direct spend among targets; fell back to even"
    return {t: Fraction(1) for t in targets}, "even", note


def split_month(month: str, direct: dict[str, Fraction], rules: RuleSet, drivers: Drivers) -> tuple[dict[str, Fraction], list[Flow], list[str]]:
    """Distribute every pool's balance for one month. Returns final amounts per target, flows, notes."""
    amounts = dict(direct)
    flows: list[Flow] = []
    notes: list[str] = []
    for key in rules.pool_order:
        bal = amounts.pop(key, Fraction(0))
        if bal == 0:
            continue
        pool = rules.pools[key[len(POOL):]]
        weights, used, note = _weights(pool, month, amounts, direct, drivers)
        if note:
            notes.append(f"{month} {key}: {note}")
        if not weights:
            amounts[UNALLOCATED] = amounts.get(UNALLOCATED, Fraction(0)) + bal
            notes.append(f"{month} {key}: no targets; {float(bal):.2f} left unallocated")
            flows.append(Flow(month, key, UNALLOCATED, bal, used, Fraction(0), "no targets"))
            continue
        total_w = sum(weights.values())
        for t in sorted(weights):
            share = bal * weights[t] / total_w
            amounts[t] = amounts.get(t, Fraction(0)) + share
            flows.append(Flow(month, key, t, share, used, weights[t] / total_w, note))
    # Pools nobody defined (rules reject this) or leftovers would be a leak; fail loudly.
    left = [k for k, v in amounts.items() if is_pool(k) and v != 0]
    if left:
        raise MoneyError(f"{month}: pool balance not distributed: {', '.join(left)}")
    amounts = {k: v for k, v in amounts.items() if not is_pool(k)}
    if sum(amounts.values()) != sum(direct.values()):
        raise MoneyError(f"{month}: shared allocation changed the month total")
    return amounts, flows, notes
