"""HyperLogLog cardinality estimator, written from the published algorithm.

Each value is hashed to 64 bits with BLAKE2b. The top ``p`` bits pick one of
``m = 2**p`` registers; the register keeps the largest "rank" (position of the
first 1 bit in the remaining bits) it has seen. The harmonic mean of
``2**-register`` gives the raw estimate, and linear counting replaces it while
many registers are still zero (the small-range correction from the original
paper). No large-range correction is needed because the hash is 64 bits wide.

Two practical additions:

* **Exact small mode.** Until ``exact_limit`` distinct hashes have been seen,
  the sketch keeps the hashes in a set and reports the exact count. Most log
  fields (levels, methods, regions) never leave this mode. Hash collisions are
  possible in principle but negligible at 64 bits.
* **Merge.** Two sketches with the same precision merge by taking the
  register-wise maximum, so per-file sketches can be combined.

Error bound: the relative standard error of the dense estimator is
``1.04 / sqrt(m)``: 1.63% at the default ``p = 12`` (4096 registers, 4 KiB).
Roughly 95% of estimates land within two standard errors (3.25%). The raw
estimator has a small known bias just above the linear-counting switch
(around ``2.5 * m``); HLL++ fixes that with empirical bias tables, which this
implementation does not ship. ``tests/test_hll.py`` and ``log-schema eval``
measure the error against true counts.
"""

from __future__ import annotations

import base64
import hashlib
import math

_MASK64 = (1 << 64) - 1


def hash64(value: object) -> int:
    if isinstance(value, bytes):
        data = value
    else:
        data = str(value).encode("utf-8", "surrogatepass")
    return int.from_bytes(hashlib.blake2b(data, digest_size=8).digest(), "big")


class HyperLogLog:
    __slots__ = ("p", "m", "registers", "small", "exact_limit")

    def __init__(self, p: int = 12, exact_limit: int | None = None) -> None:
        if not 4 <= p <= 16:
            raise ValueError("precision p must be between 4 and 16")
        self.p = p
        self.m = 1 << p
        self.exact_limit = self.m // 8 if exact_limit is None else exact_limit
        self.small: set[int] | None = set()
        self.registers: bytearray | None = None

    @staticmethod
    def standard_error(p: int = 12) -> float:
        return 1.04 / math.sqrt(1 << p)

    def add(self, value: object) -> None:
        self.add_hash(hash64(value))

    def add_hash(self, h: int) -> None:
        if self.small is not None:
            self.small.add(h)
            if len(self.small) > self.exact_limit:
                self._densify()
            return
        self._set(h)

    def _set(self, h: int) -> None:
        idx = h >> (64 - self.p)
        w = (h << self.p) & _MASK64
        rank = (64 - self.p + 1) if w == 0 else (64 - w.bit_length()) + 1
        if rank > self.registers[idx]:
            self.registers[idx] = rank

    def _densify(self) -> None:
        self.registers = bytearray(self.m)
        hashes, self.small = self.small, None
        for h in hashes:
            self._set(h)

    def estimate(self) -> float:
        if self.small is not None:
            return float(len(self.small))
        m = self.m
        alpha = {16: 0.673, 32: 0.697, 64: 0.709}.get(m, 0.7213 / (1 + 1.079 / m))
        total = 0.0
        zeros = 0
        for r in self.registers:
            total += 2.0**-r
            if r == 0:
                zeros += 1
        raw = alpha * m * m / total
        if raw <= 2.5 * m and zeros:
            return m * math.log(m / zeros)
        return raw

    def __len__(self) -> int:
        return int(round(self.estimate()))

    @property
    def exact(self) -> bool:
        return self.small is not None

    def merge(self, other: HyperLogLog) -> None:
        if other.p != self.p:
            raise ValueError("cannot merge sketches with different precision")
        if other.small is not None:
            for h in other.small:
                self.add_hash(h)
            return
        if self.small is not None:
            self._densify()
        regs = self.registers
        for i, r in enumerate(other.registers):
            if r > regs[i]:
                regs[i] = r

    def to_dict(self) -> dict:
        if self.small is not None:
            return {"p": self.p, "exact_limit": self.exact_limit, "small": sorted(self.small)}
        return {"p": self.p, "exact_limit": self.exact_limit, "registers": base64.b64encode(bytes(self.registers)).decode("ascii")}

    @classmethod
    def from_dict(cls, d: dict) -> HyperLogLog:
        h = cls(p=int(d["p"]), exact_limit=int(d.get("exact_limit", (1 << int(d["p"])) // 8)))
        if "registers" in d:
            h.small = None
            h.registers = bytearray(base64.b64decode(d["registers"]))
            if len(h.registers) != h.m:
                raise ValueError("register array has the wrong length")
        else:
            h.small = {int(x) for x in d.get("small", [])}
        return h
