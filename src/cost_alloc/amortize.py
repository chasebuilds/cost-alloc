"""Straight-line amortization of upfront commitment fees across their term, by day."""

from __future__ import annotations

import calendar
from datetime import date
from fractions import Fraction


def add_months(d: date, n: int) -> date:
    y, m = divmod(d.month - 1 + n, 12)
    y += d.year
    m += 1
    return date(y, m, min(d.day, calendar.monthrange(y, m)[1]))


def month_range(first: str, last: str) -> list[str]:
    y, m = int(first[:4]), int(first[5:7])
    out = []
    while f"{y:04d}-{m:02d}" <= last:
        out.append(f"{y:04d}-{m:02d}")
        m += 1
        if m == 13:
            y, m = y + 1, 1
    return out


def month_bounds(month: str) -> tuple[date, date]:
    y, m = int(month[:4]), int(month[5:7])
    start = date(y, m, 1)
    return start, add_months(start, 1)


def schedule(fee: Fraction, start: date, term_months: int, months: list[str]) -> tuple[list[tuple[str, Fraction, int]], Fraction, int]:
    """Daily straight-line amounts grouped by month, for months in the window.

    Returns ([(month, amount, days)], amount after the window (deferred), term_days).
    The term is [start, start + term_months) in calendar days, so each day carries fee/term_days.
    """
    if term_months <= 0:
        raise ValueError("term_months must be positive")
    end = add_months(start, term_months)
    term_days = (end - start).days
    out = []
    placed = Fraction(0)
    for m in months:
        a, b = month_bounds(m)
        lo, hi = max(a, start), min(b, end)
        days = (hi - lo).days
        if days > 0:
            amt = fee * days / term_days
            out.append((m, amt, days))
            placed += amt
    return out, fee - placed, term_days
