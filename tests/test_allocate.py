import csv
from decimal import Decimal

from cost_alloc.allocate import Allocator, load_budgets
from cost_alloc.mapping import Mapping, open_rows
from cost_alloc.rules import load_rules
from cost_alloc.shared import load_drivers


def _run(sample, **kw):
    rules = load_rules(sample["rules"])
    alloc = Allocator(rules, Mapping.load(sample["mapping"]), **kw).consume(open_rows(sample["billing"]))
    return alloc, alloc.finalize(load_drivers(sample["drivers"]), load_budgets(sample["budgets"]))


def test_reconciles_to_the_cent_every_month_both_views(sample):
    alloc, res = _run(sample)
    with open(sample["billing"], encoding="utf-8", newline="") as fh:
        billed = sum(Decimal(r["cost"]) for r in csv.DictReader(fh))
    assert res.read.rejected == 0
    for view in ("unblended", "amortized"):
        assert all(r["residual"] == "0.00" and r["exact_match"] for r in res.recon[view])
    total = sum(Decimal(r["total"]) for r in res.showback["unblended"])
    assert abs(total - billed) < Decimal("0.01") * len(res.months)  # per-month rounding only
    assert total == sum(Decimal(r["billed"]) for r in res.recon["unblended"])


def test_showback_rows_mom_and_budget(sample):
    _, res = _run(sample)
    rows = [r for r in res.showback["amortized"] if r["team"] == "search"]
    assert [r["month"] for r in rows] == ["2026-01", "2026-02", "2026-03"]
    assert rows[0]["mom_delta"] == "" and rows[1]["mom_delta"] != ""
    assert Decimal(rows[1]["mom_delta"]) == Decimal(rows[1]["total"]) - Decimal(rows[0]["total"])
    assert rows[1]["budget"] and Decimal(rows[1]["variance"]) == Decimal(rows[1]["total"]) - Decimal(rows[1]["budget"])
    assert any(r["team"] == "unallocated" for r in res.showback["unblended"])


def test_shared_pools_fully_distributed(sample):
    _, res = _run(sample)
    assert not any(r["team"].startswith("pool:") for r in res.showback["unblended"])
    pools = {f.pool for f in res.flows["unblended"]}
    assert {"pool:support", "pool:network", "pool:platform-cluster", "pool:security", "pool:commitments"} <= pools


def test_explain_callback_and_rule_stats(sample):
    seen = []
    _, res = _run(sample, on_line=lambda it, t, idx, why: seen.append((t, why)))
    assert len(seen) == res.read.accepted
    assert sum(r["lines"] for r in res.rule_stats) == res.read.accepted
    assert all(why for _, why in seen)


def test_offenders_are_bounded_and_flag_inexact(sample):
    _, res = _run(sample, top_k=3)
    assert len(res.top_untagged) <= 25
    assert not res.untagged_exact  # many more untagged resources than 2k = 6 slots
    for r in res.top_untagged:
        assert Decimal(r["cost"]) >= Decimal(r["error_bound"])


def test_topk_bounds_hold():
    import random

    from cost_alloc.sketch import TopK

    rng = random.Random(3)
    true = {}
    tk = TopK(5)
    for _ in range(5000):
        k = f"r{int(rng.paretovariate(1.2)) % 200}"
        v = Decimal(rng.randrange(1, 100))
        true[k] = true.get(k, 0) + v
        tk.add(k, v)
    for e in tk.top(5):
        assert e["cost"] - e["error_bound"] <= true[e["key"]] <= e["cost"]
    heavy = [k for k, v in true.items() if v > tk.floor]
    assert set(heavy) <= set(tk.vals)
