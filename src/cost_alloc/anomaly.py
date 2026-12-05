"""Daily cost anomalies per (team, service): spikes, sustained increases (ramps) and new services.

spike: robust z-score against a trailing window, z = (x - median) / (1.4826 * MAD), with the
       MAD floored at 1% of the median (and 1 cent) so a perfectly flat series cannot make a
       rounding wobble infinite. Flagged when z >= threshold AND x - median >= min_dollars.
ramp:  median of the last 7 days vs the median of the 21 days before them; flagged when the
       ratio is >= ramp_ratio and the extra spend per week is >= min_dollars. Slow ramps
       move the trailing median along with them, which is why the z-score alone misses them.
new:   a (team, service) series that first appears after the first `min_history` days of the
       data and reaches min_dollars in a day within its first week.
Only increases are flagged. Shared pools are skipped (monthly fees look like spikes).
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import date, timedelta
from decimal import Decimal
from statistics import median

from .rules import is_pool


@dataclass
class Params:
    window: int = 14
    min_history: int = 7
    z: float = 3.5
    min_dollars: float = 50.0
    ramp_short: int = 7
    ramp_long: int = 21
    ramp_ratio: float = 1.5
    include_pools: bool = False


@dataclass
class Anomaly:
    kind: str  # spike | ramp | new
    team: str
    service: str
    start: str
    end: str
    days: int
    cost: float  # peak day cost (spike, new) or last-7-day median (ramp)
    expected: float  # trailing median, 21-day median, or 0 for new
    excess: float  # dollars above expected over the episode (ramp: per week)
    score: float  # z for spikes, ratio for ramps, 0 for new
    series: list  # last ~45 daily values up to the episode end, for sparklines

    def to_dict(self) -> dict:
        return asdict(self)


def _dates(first: str, last: str) -> list[str]:
    a, b = date.fromisoformat(first), date.fromisoformat(last)
    return [(a + timedelta(days=i)).isoformat() for i in range((b - a).days + 1)]


def build_series(daily: dict[tuple[str, str, str], Decimal], include_pools: bool = False) -> tuple[list[str], dict[tuple[str, str], list]]:
    if not daily:
        return [], {}
    days = _dates(min(k[0] for k in daily), max(k[0] for k in daily))
    pos = {d: i for i, d in enumerate(days)}
    series: dict[tuple[str, str], list] = {}
    for (d, team, svc), v in daily.items():
        if is_pool(team) and not include_pools:
            continue
        s = series.get((team, svc))
        if s is None:
            s = series[(team, svc)] = [None] * len(days)
        s[pos[d]] = (s[pos[d]] or 0.0) + float(v)
    for s in series.values():
        first = next(i for i, x in enumerate(s) if x is not None)
        for i in range(first, len(s)):
            if s[i] is None:
                s[i] = 0.0
    return days, series


def detect(daily: dict[tuple[str, str, str], Decimal], p: Params | None = None) -> list[Anomaly]:
    p = p or Params()
    days, series = build_series(daily, p.include_pools)
    out: list[Anomaly] = []
    for (team, svc), s in sorted(series.items()):
        first = next(i for i, x in enumerate(s) if x is not None)
        vals = s

        def spark(end: int, vals=vals) -> list:
            return [round(x, 2) if x is not None else None for x in vals[max(0, end - 44): end + 1]]

        # new service
        if first >= p.min_history:
            for i in range(first, min(first + 7, len(vals))):
                if vals[i] >= p.min_dollars:
                    out.append(Anomaly("new", team, svc, days[i], days[i], 1, vals[i], 0.0, vals[i], 0.0, spark(i)))
                    break
        # spikes, grouped into episodes of consecutive flagged days
        ep = None
        for i in range(first + p.min_history, len(vals)):
            hist = vals[max(first, i - p.window): i]
            med = median(hist)
            mad = median(abs(x - med) for x in hist)
            scale = 1.4826 * max(mad, 0.01 * abs(med), 0.01)
            x = vals[i]
            z = (x - med) / scale
            hit = z >= p.z and x - med >= p.min_dollars
            if hit:
                if ep and ep["end"] == i - 1:
                    ep["end"] = i
                    ep["excess"] += x - med
                    if x > ep["peak"]:
                        ep.update(peak=x, z=z, med=med)
                else:
                    if ep:
                        out.append(_spike(ep, team, svc, days, spark))
                    ep = {"start": i, "end": i, "peak": x, "z": z, "med": med, "excess": x - med}
        if ep:
            out.append(_spike(ep, team, svc, days, spark))
        # ramps: one flag per sustained increase, then 28 days of quiet for this series
        quiet_until = -1
        need = p.ramp_short + p.ramp_long
        for i in range(first + need - 1, len(vals)):
            if i <= quiet_until:
                continue
            short = median(vals[i - p.ramp_short + 1: i + 1])
            long = median(vals[i - need + 1: i - p.ramp_short + 1])
            if long > 0 and short >= p.ramp_ratio * long and (short - long) * 7 >= p.min_dollars:
                out.append(Anomaly("ramp", team, svc, days[i - p.ramp_short + 1], days[i], p.ramp_short, short, long,
                                   (short - long) * 7, short / long, spark(i)))
                quiet_until = i + 28
    out.sort(key=lambda a: (a.start, a.team, a.service, a.kind))
    return out


def _spike(ep: dict, team: str, svc: str, days: list[str], spark) -> Anomaly:
    return Anomaly("spike", team, svc, days[ep["start"]], days[ep["end"]], ep["end"] - ep["start"] + 1,
                   ep["peak"], ep["med"], ep["excess"], ep["z"], spark(ep["end"]))
