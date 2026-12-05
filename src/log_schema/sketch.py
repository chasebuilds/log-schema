"""Numeric summary: exact count/min/max/mean plus a fixed-size reservoir for quantiles.

The reservoir is Vitter's Algorithm R: the first ``k`` values fill it, and the
``n``-th value replaces a random slot with probability ``k / n``. Every value
seen has the same chance of being in the sample, so sample quantiles are
unbiased estimates of stream quantiles. With ``k = 512`` the rank error of a
quantile ``q`` has standard deviation about ``sqrt(q * (1 - q) / k)``: 2.2
percentage points of rank at the median, 1.0 at p95. Memory is fixed at ``k``
floats per numeric field no matter how long the stream is.

Merging two reservoirs is a weighted sample without replacement (Efraimidis
and Spirakis keys ``u ** (1 / w)``), where each kept item weighs
``count / len(sample)`` of its side, so the merged sample still represents
both streams in proportion to their sizes. The RNG is seeded from the field
name, so runs are reproducible.
"""

from __future__ import annotations

import math
import random
import zlib


class NumericSketch:
    __slots__ = ("k", "count", "min", "max", "mean", "m2", "sample", "_rng")

    def __init__(self, k: int = 512, seed: str | int = 0) -> None:
        self.k = k
        self.count = 0
        self.min = math.inf
        self.max = -math.inf
        self.mean = 0.0
        self.m2 = 0.0
        self.sample: list[float] = []
        self._rng = random.Random(zlib.crc32(str(seed).encode("utf-8")))

    def add(self, x: float) -> None:
        if math.isnan(x) or math.isinf(x):
            return
        self.count += 1
        if x < self.min:
            self.min = x
        if x > self.max:
            self.max = x
        d = x - self.mean
        self.mean += d / self.count
        self.m2 += d * (x - self.mean)
        if len(self.sample) < self.k:
            self.sample.append(x)
        else:
            j = self._rng.randrange(self.count)
            if j < self.k:
                self.sample[j] = x

    @property
    def std(self) -> float:
        return math.sqrt(self.m2 / (self.count - 1)) if self.count > 1 else 0.0

    def quantile(self, q: float) -> float | None:
        if not self.sample:
            return None
        s = sorted(self.sample)
        pos = q * (len(s) - 1)
        lo = math.floor(pos)
        hi = min(lo + 1, len(s) - 1)
        return s[lo] + (s[hi] - s[lo]) * (pos - lo)

    def quantiles(self, qs=(0.05, 0.25, 0.5, 0.75, 0.95, 0.99)) -> dict[str, float | None]:
        if not self.sample:
            return {f"p{round(q * 100)}": None for q in qs}
        s = sorted(self.sample)
        out = {}
        for q in qs:
            pos = q * (len(s) - 1)
            lo = math.floor(pos)
            hi = min(lo + 1, len(s) - 1)
            out[f"p{round(q * 100)}"] = s[lo] + (s[hi] - s[lo]) * (pos - lo)
        return out

    def merge(self, other: NumericSketch) -> None:
        if not other.count:
            return
        if not self.count:
            self.count, self.min, self.max, self.mean, self.m2 = other.count, other.min, other.max, other.mean, other.m2
            self.sample = list(other.sample)
            return
        n = self.count + other.count
        d = other.mean - self.mean
        mean = self.mean + d * other.count / n
        m2 = self.m2 + other.m2 + d * d * self.count * other.count / n
        pool = [(x, self.count / len(self.sample)) for x in self.sample] + [(x, other.count / len(other.sample)) for x in other.sample]
        if len(pool) > self.k:
            keyed = sorted(pool, key=lambda t: self._rng.random() ** (1.0 / t[1]), reverse=True)
            pool = keyed[: self.k]
        self.sample = [x for x, _ in pool]
        self.count, self.mean, self.m2 = n, mean, m2
        self.min = min(self.min, other.min)
        self.max = max(self.max, other.max)

    def to_dict(self) -> dict:
        return {
            "k": self.k,
            "count": self.count,
            "min": None if self.count == 0 else self.min,
            "max": None if self.count == 0 else self.max,
            "mean": self.mean,
            "m2": self.m2,
            "sample": self.sample,
        }

    @classmethod
    def from_dict(cls, d: dict, seed: str | int = 0) -> NumericSketch:
        s = cls(k=int(d.get("k", 512)), seed=seed)
        s.count = int(d["count"])
        s.min = math.inf if d.get("min") is None else float(d["min"])
        s.max = -math.inf if d.get("max") is None else float(d["max"])
        s.mean = float(d.get("mean", 0.0))
        s.m2 = float(d.get("m2", 0.0))
        s.sample = [float(x) for x in d.get("sample", [])][: s.k]
        return s
