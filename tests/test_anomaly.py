import random
from datetime import date, timedelta
from decimal import Decimal

from cost_alloc.anomaly import Params, detect


def daily(series: dict[tuple[str, str], list[float]], start=date(2026, 1, 1)):
    out = {}
    for (team, svc), vals in series.items():
        for i, v in enumerate(vals):
            if v is not None:
                out[((start + timedelta(days=i)).isoformat(), team, svc)] = Decimal(str(round(v, 6)))
    return out


def noisy(n, base, seed=1, sd=0.05):
    rng = random.Random(seed)
    return [base * rng.lognormvariate(0, sd) for _ in range(n)]


def test_spike_found_and_flat_series_quiet():
    s = noisy(60, 200)
    s[40] *= 4
    flags = detect(daily({("a", "Compute"): s, ("b", "Storage"): noisy(60, 200, seed=2)}))
    assert [(f.kind, f.team, f.start) for f in flags] == [("spike", "a", "2026-02-10")]


def test_dollar_floor_suppresses_small_series():
    s = noisy(60, 5)
    s[40] *= 6  # +25 dollars: big z, below the 50 dollar floor
    assert detect(daily({("a", "Fn"): s})) == []
    assert detect(daily({("a", "Fn"): s}), Params(min_dollars=10))[0].kind == "spike"


def test_perfectly_flat_series_does_not_divide_by_zero():
    s = [100.0] * 50
    s[45] = 100.4
    assert detect(daily({("a", "x"): s})) == []


def test_slow_ramp_found_once():
    s = noisy(90, 100, sd=0.03)
    for i in range(40, 90):
        s[i] *= 1 + 1.2 * min(1.0, (i - 39) / 20)
    flags = [f for f in detect(daily({("a", "DB"): s})) if f.kind == "ramp"]
    assert len(flags) == 1
    assert "2026-02-10" <= flags[0].start <= "2026-03-05"


def test_new_service():
    vals = [None] * 30 + noisy(30, 150)
    flags = detect(daily({("a", "Compute"): noisy(60, 100), ("a", "Vector DB"): vals}))
    assert [(f.kind, f.service, f.start) for f in flags] == [("new", "Vector DB", "2026-01-31")]


def test_pools_skipped_unless_asked():
    s = [0.0] * 59 + [2000.0]
    s[0] = 2000.0
    d = daily({("pool:support", "Support"): s})
    assert detect(d) == []
    assert detect(d, Params(include_pools=True))
