"""Bounded memory: billing rows stream through and the peak does not grow with row count.

Rows come from the synthetic generator and never touch the disk. Resources are built before
tracing starts, so the peak measures the allocator. Set COST_ALLOC_BIG=1 to also run a
3-million-row pass (slow, about a minute).
"""

import os
import tomllib
import tracemalloc

import pytest

from cost_alloc.allocate import Allocator
from cost_alloc.generate import MAPPING_TOML, RULES_TOML, Spec, build, stream
from cost_alloc.mapping import Mapping
from cost_alloc.rules import parse_rules


def _peak(scale: int, days: int = 30) -> tuple[int, int]:
    rules, _ = parse_rules(tomllib.loads(RULES_TOML))
    mapping = Mapping.from_dict(tomllib.loads(MAPPING_TOML))
    spec = build(Spec(seed=1, days=days, scale=scale))
    rows = (row for row, _ in stream(spec))
    tracemalloc.start()
    alloc = Allocator(rules, mapping).consume(rows)
    res = alloc.finalize()
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    assert all(r["residual"] == "0.00" for r in res.recon["unblended"])
    return peak, alloc.stats.accepted


def test_peak_memory_flat_in_row_count():
    small_peak, small_rows = _peak(10)
    big_peak, big_rows = _peak(100)
    assert big_rows > 9 * small_rows and big_rows > 200_000
    # 10x the rows; resource ids grow 10x too, but the offender sketch caps them.
    assert big_peak < small_peak * 1.5 + 2 * 1024 * 1024, (small_peak, big_peak)
    assert big_peak < 16 * 1024 * 1024


@pytest.mark.skipif(not os.environ.get("COST_ALLOC_BIG"), reason="set COST_ALLOC_BIG=1 for the 3M-row run")
def test_three_million_rows():
    peak, rows = _peak(1500, days=30)
    assert rows >= 3_000_000
    assert peak < 16 * 1024 * 1024, peak
