import pytest

from log_schema.fieldtypes import classify, is_time_name, timestamp_format


@pytest.mark.parametrize(
    "value,native,timey,expected",
    [
        (None, True, False, "null"),
        (True, True, False, "bool"),
        (200, True, False, "int"),
        (1.5, True, False, "float"),
        ("200", True, False, "string"),
        ("200", False, False, "int"),
        ("2.50", False, False, "float"),
        ("true", False, False, "bool"),
        ("-", False, False, "null"),
        ("192.0.2.10", True, False, "ip"),
        ("2001:db8::1", False, False, "ip"),
        ("999.1.1.1", False, False, "string"),
        ("3f2504e0-4f89-41d3-9a0c-0305e82c3301", True, False, "uuid"),
        ("2026-03-02T08:00:00.123Z", True, False, "timestamp"),
        (1772438400, True, True, "timestamp"),
        (1772438400, True, False, "int"),
        ("1772438400123", False, True, "timestamp"),
        ([1, 2], True, False, "array"),
        ("x" * 5000, True, False, "string"),
    ],
)
def test_classify(value, native, timey, expected):
    assert classify(value, native=native, timey=timey)[0] == expected


@pytest.mark.parametrize(
    "s,fmt",
    [
        ("2026-03-02T08:00:00.123Z", "%Y-%m-%dT%H:%M:%S.%fZ"),
        ("2026-03-02T08:00:00+00:00", "%Y-%m-%dT%H:%M:%S%z"),
        ("2026-03-02 08:00:00", "%Y-%m-%d %H:%M:%S"),
        ("2026-03-02 08:00:00,123", "%Y-%m-%d %H:%M:%S,%f"),
        ("02/Mar/2026:08:00:00 +0000", "%d/%b/%Y:%H:%M:%S %z"),
        ("Mar  2 08:00:00", "%b %d %H:%M:%S"),
        ("Mon, 02 Mar 2026 08:00:00 GMT", "%a, %d %b %Y %H:%M:%S %Z"),
        ("2026-13-02T08:00:00Z", None),
        ("hello", None),
    ],
)
def test_timestamp_formats(s, fmt):
    assert timestamp_format(s) == fmt


def test_epoch_formats():
    assert classify(1772438400123, native=True, timey=True) == ("timestamp", "epoch_ms")
    assert classify(1772438400.5, native=True, timey=True) == ("timestamp", "epoch_s_frac")


def test_time_names():
    assert is_time_name("ts") and is_time_name("event.created_at") and is_time_name("@timestamp")
    assert not is_time_name("latency_ms") and not is_time_name("status")
