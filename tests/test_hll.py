import pytest

from log_schema.hll import HyperLogLog

SE = HyperLogLog.standard_error(12)


def _fill(n, seed, p=12):
    h = HyperLogLog(p=p)
    for i in range(n):
        h.add(f"{seed}:{i}")
    return h


def test_standard_error_formula():
    assert SE == pytest.approx(1.04 / 64)


def test_exact_mode_counts_exactly_and_ignores_duplicates():
    h = HyperLogLog()
    for i in range(300):
        h.add(f"v{i % 100}")
    assert h.exact and h.estimate() == 100


@pytest.mark.parametrize("n", [2_000, 9_000, 20_000, 100_000])
def test_error_bound_across_seeds(n):
    errs = [(_fill(n, s).estimate() - n) / n for s in range(6)]
    # documented bound: standard error 1.04/sqrt(m); every run within 3 SE, the average within 1.5 SE
    assert max(abs(e) for e in errs) < 3 * SE, errs
    assert sum(abs(e) for e in errs) / len(errs) < 1.5 * SE, errs


def test_merge_equals_union():
    a, b = HyperLogLog(), HyperLogLog()
    for i in range(30_000):
        a.add(i)
    for i in range(20_000, 50_000):
        b.add(i)
    a.merge(b)
    assert abs(a.estimate() - 50_000) / 50_000 < 3 * SE


def test_merge_small_into_dense_and_precision_mismatch():
    a, b = _fill(5_000, 1), HyperLogLog()
    b.add("only-in-b")
    a.merge(b)
    with pytest.raises(ValueError):
        a.merge(HyperLogLog(p=10))


def test_round_trip_both_modes():
    for n in (50, 5_000):
        h = _fill(n, 3)
        h2 = HyperLogLog.from_dict(h.to_dict())
        assert h2.estimate() == h.estimate()
        assert h2.exact == h.exact


def test_bad_precision():
    with pytest.raises(ValueError):
        HyperLogLog(p=3)
