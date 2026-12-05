from fractions import Fraction as F

import pytest

from cost_alloc.money import largest_remainder, round_half_up_cents
from cost_alloc.shared import load_drivers, split_month

from .conftest import rules_from

RULES = """
[[rule]]
type = "default"
pool = "net"

[[pool]]
name = "even"
method = "even"

[[pool]]
name = "prop"
method = "proportional"

[[pool]]
name = "fix"
method = "fixed"
shares = { a = 50, b = 25, c = 25 }

[[pool]]
name = "drv"
method = "driver"
driver = "cpu"

[[pool]]
name = "net"
method = "fixed"
shares = { "pool:drv" = 40, a = 60 }
"""


@pytest.fixture
def rs():
    r, issues = rules_from(RULES)
    assert r, issues
    return r


DIRECT = {"a": F(600), "b": F(300), "c": F(100)}


def test_even(rs):
    out, flows, _ = split_month("2026-01", {**DIRECT, "pool:even": F(100)}, rs, {})
    assert out == {"a": F(600) + F(100, 3), "b": F(300) + F(100, 3), "c": F(100) + F(100, 3)}
    assert len(flows) == 3


def test_proportional_to_direct_spend(rs):
    out, _, _ = split_month("2026-01", {**DIRECT, "pool:prop": F(100)}, rs, {})
    assert out["a"] - 600 == 60 and out["b"] - 300 == 30 and out["c"] - 100 == 10


def test_fixed(rs):
    out, _, _ = split_month("2026-01", {**DIRECT, "pool:fix": F(100)}, rs, {})
    assert (out["a"] - 600, out["b"] - 300, out["c"] - 100) == (50, 25, 25)


def test_driver_and_multi_step(rs):
    drivers = {("2026-01", "cpu"): {"b": F(3), "c": F(1)}}
    out, flows, notes = split_month("2026-01", {**DIRECT, "pool:net": F(1000)}, rs, drivers)
    # net: 60% to a, 40% to pool:drv, which then splits 3:1 between b and c
    assert out["a"] == 600 + 600
    assert out["b"] == 300 + 300 and out["c"] == 100 + 100
    assert [f.pool for f in flows] == ["pool:net", "pool:net", "pool:drv", "pool:drv"]
    assert not notes


def test_driver_missing_falls_back_with_note(rs):
    out, _, notes = split_month("2026-02", {**DIRECT, "pool:drv": F(100)}, rs, {})
    assert out["a"] == 660 and "fell back to proportional" in notes[0]


def test_no_targets_goes_to_unallocated(rs):
    out, _, notes = split_month("2026-01", {"pool:prop": F(10)}, rs, {})
    assert out == {"unallocated": F(10)} and "no targets" in notes[-1]


def test_rounding_reconciles_to_the_cent(rs):
    # 100.00 split three ways plus odd sub-cent direct amounts
    direct = {"a": F("0.001"), "b": F("0.002"), "c": F("0.0033"), "pool:even": F(100)}
    out, _, _ = split_month("2026-01", direct, rs, {})
    total = round_half_up_cents(sum(direct.values()))
    cents = largest_remainder(out, total)
    assert sum(cents.values()) == total == 10001


def test_credit_in_pool(rs):
    out, _, _ = split_month("2026-01", {**DIRECT, "pool:fix": F(-40)}, rs, {})
    assert out["a"] == 580 and sum(out.values()) == 960


def test_load_drivers(tmp_path):
    p = tmp_path / "d.csv"
    p.write_text("month,driver,target,value\n2026-01-15,cpu,B,3\n2026-01,cpu,b,1\n", encoding="utf-8")
    assert load_drivers(p) == {("2026-01", "cpu"): {"b": F(4)}}
    p.write_text("month,driver,target,value\n2026-01,cpu,b,-1\n", encoding="utf-8")
    with pytest.raises(ValueError):
        load_drivers(p)
