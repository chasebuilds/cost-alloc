"""Bounded top-k by cost (Space-Saving with batched eviction).

Keeps at most 2k keys. When full, the k largest stay and the largest dropped value becomes
the floor; a key that (re)enters starts at the floor. So for every kept key:
    recorded - error <= true total <= recorded
and any key whose true total exceeds the floor is guaranteed to be kept. Only positive
charges are fed in; credits are reported elsewhere.
"""

from __future__ import annotations

from decimal import Decimal

from .money import ZERO


class TopK:
    def __init__(self, k: int = 200):
        self.k = max(1, k)
        self.vals: dict[str, Decimal] = {}
        self.err: dict[str, Decimal] = {}
        self.meta: dict[str, tuple] = {}
        self.count: dict[str, int] = {}
        self.floor = ZERO

    def add(self, key: str, amount: Decimal, meta: tuple = ()) -> None:
        v = self.vals.get(key)
        if v is None:
            self.vals[key] = self.floor + amount
            self.err[key] = self.floor
            self.meta[key] = meta
            self.count[key] = 1
            if len(self.vals) > 2 * self.k:
                self._prune()
        else:
            self.vals[key] = v + amount
            self.count[key] += 1

    def _prune(self) -> None:
        items = sorted(self.vals.items(), key=lambda kv: kv[1], reverse=True)
        keep = items[: self.k]
        self.floor = max(self.floor, items[self.k][1])
        self.vals = dict(keep)
        self.err = {k: self.err[k] for k, _ in keep}
        self.meta = {k: self.meta[k] for k, _ in keep}
        self.count = {k: self.count[k] for k, _ in keep}

    def top(self, n: int = 25) -> list[dict]:
        items = sorted(self.vals.items(), key=lambda kv: (-kv[1], kv[0]))[:n]
        return [{"key": k, "cost": v, "error_bound": self.err[k], "lines_seen": self.count[k], "meta": self.meta[k]} for k, v in items]

    @property
    def exact(self) -> bool:
        return self.floor == 0
