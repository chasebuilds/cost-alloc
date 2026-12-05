from datetime import date
from decimal import Decimal
from fractions import Fraction as F

from cost_alloc.allocate import Allocator
from cost_alloc.amortize import add_months, month_range, schedule
from cost_alloc.mapping import Mapping

from .conftest import rules_from


def test_add_months_clamps():
    assert add_months(date(2026, 1, 31), 1) == date(2026, 2, 28)
    assert add_months(date(2027, 12, 15), 2) == date(2028, 2, 15)


def test_schedule_is_straight_line_by_day():
    parts, deferred, days = schedule(F(36500), date(2026, 1, 1), 12, month_range("2026-01", "2026-03"))
    assert days == 365
    assert [(m, a) for m, a, _ in parts] == [("2026-01", F(3100)), ("2026-02", F(2800)), ("2026-03", F(3100))]
    assert deferred == 36500 - 9000


def test_schedule_leap_year_and_mid_month_start():
    parts, deferred, days = schedule(F(366), date(2028, 2, 15), 12, month_range("2028-02", "2028-03"))
    assert days == 366
    assert parts[0] == ("2028-02", F(15), 15)  # Feb 15..29 in a leap year
    assert sum(a for _, a, _ in parts) + deferred == 366


RULES = """
[[rule]]
type = "tag"
key = "team"

[[rule]]
type = "service"
services = ["Savings Plan"]
pool = "commit"

[[pool]]
name = "commit"
method = "proportional"
"""


def _run(by: str):
    rs, issues = rules_from(RULES)
    assert rs, issues
    m = Mapping.from_dict({"columns": {"date": "date", "cost": "cost", "tags": "tags", "service": "service", "charge_type": "ct",
                                        "commitment_id": "cid", "term_months": "term", "list_cost": "lc"},
                           "charge_types": {"upfront": ["Upfront"], "covered": ["Covered"]},
                           "amortization": {"allocate_by": by}})
    rows = [{"date": "2026-01-01", "cost": "3650.00", "service": "Savings Plan", "ct": "Upfront", "cid": "sp1", "term": "12"}]
    for d in ("2026-01-05", "2026-02-05"):
        rows += [
            {"date": d, "cost": "100", "tags": '{"team": "a"}'},
            {"date": d, "cost": "300", "tags": '{"team": "b"}'},
            {"date": d, "cost": "0", "tags": '{"team": "b"}', "ct": "Covered", "cid": "sp1", "lc": "50"},
        ]
    return Allocator(rs, m).consume(rows).finalize()


def _total(res, view, month, team):
    return next(Decimal(r["total"]) for r in res.showback[view] if r["month"] == month and r["team"] == team)


def test_unblended_vs_amortized_by_covered_usage():
    res = _run("covered")
    # unblended: the whole fee lands in January, split 1:3 by direct spend
    assert _total(res, "unblended", "2026-01", "a") == Decimal("1012.50")
    assert _total(res, "unblended", "2026-02", "a") == Decimal("100.00")
    # amortized: 10.00 a day, all to b (the only covered usage)
    assert _total(res, "amortized", "2026-01", "b") == Decimal("610.00")
    assert _total(res, "amortized", "2026-02", "b") == Decimal("580.00")
    assert _total(res, "amortized", "2026-01", "a") == Decimal("100.00")
    for view in ("unblended", "amortized"):
        assert all(r["residual"] == "0.00" and r["exact_match"] for r in res.recon[view])
    after = [r for r in res.amortization if r["month"] == "after window"][0]
    assert after["amount"] == "3060.00"


def test_amortized_to_fee_owner():
    res = _run("owner")
    # the fee owner is the pool, which then splits proportionally each month (1:3)
    assert _total(res, "amortized", "2026-01", "a") == Decimal("177.50")
