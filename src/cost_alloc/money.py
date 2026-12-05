"""Exact money arithmetic.

Line costs are parsed as Decimal and summed in a 60-digit context that traps Inexact, so a
sum is either exact or the run stops. Shared-cost splits use Fraction (1/3 stays 1/3). Only
the final per-month figures are rounded to cents, with the largest remainder method so the
rounded parts add up to the rounded total.
"""

from __future__ import annotations

import math
from decimal import Context, Decimal, Inexact, InvalidOperation
from fractions import Fraction

ZERO = Decimal(0)
EXACT = Context(prec=60, traps=[Inexact, InvalidOperation])


class MoneyError(ValueError):
    pass


def parse_cost(raw: str) -> Decimal:
    """Parse a cost cell. Accepts "1,234.50", "$12", "(3.20)" for negatives, and scientific notation."""
    s = (raw or "").strip().replace(",", "").replace("$", "")
    if not s:
        return ZERO
    neg = s.startswith("(") and s.endswith(")")
    if neg:
        s = s[1:-1]
    try:
        d = Decimal(s)
    except InvalidOperation as e:
        raise MoneyError(f"not a number: {raw!r}") from e
    if not d.is_finite():
        raise MoneyError(f"not a finite number: {raw!r}")
    return -d if neg else d


def round_half_up_cents(x: Fraction | Decimal) -> int:
    """Round to whole cents, halves away from zero (the usual invoice convention)."""
    f = Fraction(x) * 100
    n = math.floor(abs(f) + Fraction(1, 2))
    return -n if f < 0 else n


def largest_remainder(amounts: dict[str, Fraction], total_cents: int) -> dict[str, int]:
    """Round each exact amount to cents so the parts sum to total_cents.

    Every part is floored to a cent, then the leftover cents (between 0 and len(amounts)) go
    one each to the parts with the largest fractional cent, ties broken by key so the result
    is deterministic. Works for negative amounts (credits) because floor is used on both sides.
    """
    if not amounts:
        if total_cents:
            raise MoneyError(f"{total_cents} cents to place but nothing to place them on")
        return {}
    floors = {k: math.floor(v * 100) for k, v in amounts.items()}
    left = total_cents - sum(floors.values())
    if left < 0 or left > len(amounts):
        raise MoneyError(f"rounding residual {left} cents is outside 0..{len(amounts)}: parts do not sum to the total")
    order = sorted(amounts, key=lambda k: (-(amounts[k] * 100 - floors[k]), k))
    for k in order[:left]:
        floors[k] += 1
    return floors


def cents_str(c: int) -> str:
    sign = "-" if c < 0 else ""
    c = abs(c)
    return f"{sign}{c // 100}.{c % 100:02d}"


def cents_dec(c: int) -> Decimal:
    return Decimal(cents_str(c))


def frac_str(x: Fraction) -> str:
    """Exact amount shown to cents (half up) for display only."""
    return cents_str(round_half_up_cents(x))
