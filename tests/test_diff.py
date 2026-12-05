import pytest

from log_schema.diff import KINDS, compare, should_fail
from log_schema.schema import infer_lines
from log_schema.synth import DRIFT_KINDS, make_scenario


def _run(kinds, fmt="json", intensity="strong", seed=3, records=2500):
    sc = make_scenario(seed, fmt=fmt, kinds=kinds, records=records, intensity=intensity)
    found = compare(infer_lines(sc.baseline_lines()), infer_lines(sc.current_lines()))
    return sc, found


@pytest.mark.parametrize("kind", DRIFT_KINDS)
@pytest.mark.parametrize("fmt", ["json", "logfmt"])
def test_each_planted_kind_is_found(kind, fmt):
    sc, found = _run([kind], fmt=fmt)
    assert sc.truth, "nothing planted"
    got = {(f.kind, f.field) for f in found}
    assert set(sc.truth) <= got, (sc.truth, got)
    assert got - set(sc.truth) == set(), got


def test_clean_samples_produce_no_findings():
    for seed in (1, 2):
        _, found = _run([], seed=seed)
        assert found == []


def test_severity_order_and_fail_on():
    _, found = _run(["missing_field", "new_field", "timestamp_format_change"])
    sev = [f.severity for f in found]
    assert sev == sorted(sev, key=["high", "medium", "low"].index)
    assert should_fail(found, "high") and should_fail(found, "low")
    assert not should_fail(found, "never") and not should_fail([], "low")
    assert all(f.kind in KINDS and f.why for f in found)


def test_cardinality_spike_suppresses_enum_noise():
    import random

    from log_schema.synth import checkout_spec, generate, plant

    base = checkout_spec()
    cur = [f for f in base]
    cur, truth = plant(base, ["cardinality_spike"], random.Random(0))
    spiked = truth[0][1]
    b = infer_lines(generate(base, "json", 2000, 1))
    c = infer_lines(generate(cur, "json", 2000, 2))
    kinds = {(f.kind, f.field) for f in compare(b, c)}
    assert ("cardinality_spike", spiked) in kinds and ("enum_new_values", spiked) not in kinds


def test_format_change():
    from log_schema.synth import syslog_lines, text_lines

    b = infer_lines(text_lines(300, 1))
    c = infer_lines(list(text_lines(300, 2)) + list(syslog_lines(300, 3)))
    assert any(f.kind == "format_change" for f in compare(b, c))
