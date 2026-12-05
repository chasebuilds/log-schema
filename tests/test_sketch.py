import random

import pytest

from log_schema.sketch import NumericSketch


def test_exact_moments_and_bounded_sample():
    s = NumericSketch(k=256, seed="x")
    xs = [float(i) for i in range(10_000)]
    for x in xs:
        s.add(x)
    assert s.count == 10_000 and s.min == 0 and s.max == 9_999
    assert s.mean == pytest.approx(4999.5)
    assert len(s.sample) == 256


def test_quantile_rank_error_within_documented_bound():
    rng = random.Random(5)
    xs = [rng.lognormvariate(3, 0.7) for _ in range(50_000)]
    s = NumericSketch(k=512, seed="lat")
    for x in xs:
        s.add(x)
    ordered = sorted(xs)
    for q in (0.25, 0.5, 0.95):
        est = s.quantile(q)
        rank = sum(1 for x in ordered if x <= est) / len(ordered)
        sd = (q * (1 - q) / 512) ** 0.5
        assert abs(rank - q) < 4 * sd, (q, rank)


def test_merge_keeps_proportions():
    a, b = NumericSketch(k=400, seed=1), NumericSketch(k=400, seed=2)
    for _ in range(30_000):
        a.add(0.0)
    for _ in range(10_000):
        b.add(1.0)
    a.merge(b)
    assert a.count == 40_000
    share = sum(a.sample) / len(a.sample)
    assert 0.15 < share < 0.35
    assert a.mean == pytest.approx(0.25)


def test_nan_ignored_and_round_trip():
    s = NumericSketch()
    s.add(float("nan"))
    assert s.count == 0 and s.quantile(0.5) is None
    s.add(3.0)
    s2 = NumericSketch.from_dict(s.to_dict())
    assert s2.count == 1 and s2.quantile(0.5) == 3.0
