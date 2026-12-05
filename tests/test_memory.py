"""Bounded memory: a few hundred MB of generated log text streams through with a flat peak.

The lines are produced by a generator and never touch the disk. Each line carries an
8 KiB payload so the byte volume is large while the line count stays testable in CI.
"""

import json
import random
import tracemalloc

from log_schema.schema import Schema

PAYLOAD = 8 * 1024


def _lines(n: int, seed: int = 1):
    rng = random.Random(seed)
    blob = "".join(rng.choice("abcdefghijklmnopqrstuvwxyz0123456789") for _ in range(PAYLOAD * 2))
    for i in range(n):
        off = rng.randrange(PAYLOAD)
        rec = {
            "ts": f"2026-03-02T08:{(i // 60) % 60:02d}:{i % 60:02d}.000Z",
            "level": rng.choice(["info", "warn", "error"]),
            "msg": f"request {i} handled in {rng.randrange(900)}ms by worker {rng.randrange(16)}",
            "request_id": f"{rng.getrandbits(128):032x}",
            "latency_ms": rng.random() * 100,
            "client": {"ip": f"192.0.2.{rng.randrange(1, 255)}"},
            # a new field name every 50 lines exercises the per-stream field cap
            f"dyn.f{i // 50}": i,
            "payload": blob[off : off + PAYLOAD],
        }
        yield json.dumps(rec)


def _peak(n: int) -> tuple[int, int]:
    total = 0

    def counted():
        nonlocal total
        for line in _lines(n):
            total += len(line) + 1
            yield line

    tracemalloc.start()
    s = Schema(max_fields=200)
    s.feed_lines(counted())
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    assert s.streams["json"].records == n
    assert len(s.streams["json"].fields) <= 200
    return peak, total


def test_peak_memory_is_flat_over_a_few_hundred_mb():
    small_peak, _ = _peak(4_000)
    big_peak, big_bytes = _peak(40_000)
    assert big_bytes > 300 * 1024 * 1024
    # 10x the input, but the peak may only grow by a small constant (Drain clusters, field cap reached).
    assert big_peak < small_peak * 1.5 + 8 * 1024 * 1024, (small_peak, big_peak)
    assert big_peak < 64 * 1024 * 1024
