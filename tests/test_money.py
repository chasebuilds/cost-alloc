from decimal import Decimal
from fractions import Fraction

import pytest

from cost_alloc.money import MoneyError, cents_str, largest_remainder, parse_cost, round_half_up_cents


@pytest.mark.parametrize("raw,want", [
    ("12.5", "12.5"), ("$1,234.50", "1234.50"), ("(3.20)", "-3.20"), ("-0.000001", "-0.000001"), ("1E-7", "1E-7"), ("", "0"), ("  7 ", "7"),
])
def test_parse_cost(raw, want):
    assert parse_cost(raw) == Decimal(want)


@pytest.mark.parametrize("raw", ["abc", "NaN", "Infinity", "1.2.3"])
def test_parse_cost_rejects(raw):
    with pytest.raises(MoneyError):
        parse_cost(raw)


def test_round_half_up_both_signs():
    assert round_half_up_cents(Decimal("0.005")) == 1
    assert round_half_up_cents(Decimal("-0.005")) == -1
    assert round_half_up_cents(Decimal("0.00499999")) == 0
    assert round_half_up_cents(Fraction(1, 3)) == 33


def test_largest_remainder_thirds():
    parts = {k: Fraction(100, 3) for k in "abc"}  # 33.333... each
    cents = largest_remainder(parts, 10000)
    assert sum(cents.values()) == 10000
    assert sorted(cents.values()) == [3333, 3333, 3334]
    assert cents["a"] == 3334  # ties go by key, deterministically


def test_largest_remainder_with_credits():
    parts = {"a": Fraction("-10.005"), "b": Fraction("20.004"), "c": Fraction("0.006")}
    total = round_half_up_cents(sum(parts.values()))
    cents = largest_remainder(parts, total)
    assert sum(cents.values()) == total
    for k, v in parts.items():
        assert abs(cents[k] - v * 100) < 1


def test_largest_remainder_rejects_mismatch():
    with pytest.raises(MoneyError):
        largest_remainder({"a": Fraction(1)}, 500)


def test_cents_str():
    assert cents_str(-5) == "-0.05"
    assert cents_str(123456) == "1234.56"
