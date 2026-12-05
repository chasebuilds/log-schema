"""Value type detection: int, float, bool, string, timestamp (with format), ip, uuid, null.

``native`` means the value came from a typed source (JSON). For JSON a string
``"200"`` stays a string, so an integer field that starts arriving quoted
shows up as type drift. For text sources (logfmt, syslog, access logs) every
value is a string, so numbers and booleans are recognised from the text.

Epoch numbers count as timestamps only when the field name looks like a time
field (``ts``, ``time``, ``timestamp``, ``*_at`` and so on); otherwise a large
integer is just an integer.
"""

from __future__ import annotations

import ipaddress
import re
from functools import lru_cache

TYPES = ("null", "bool", "int", "float", "string", "timestamp", "ip", "uuid", "array", "object")
NUMERIC = ("int", "float")

_INT = re.compile(r"[+-]?\d{1,19}")
_FLOAT = re.compile(r"[+-]?(?:\d+\.\d*|\.\d+|\d+(?=[eE]))(?:[eE][+-]?\d+)?")
_UUID = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")
_IPV4ISH = re.compile(r"\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}")
_IPV6ISH = re.compile(r"[0-9A-Fa-f:]*:[0-9A-Fa-f:.]*")
_ISO = re.compile(r"(\d{4})-(\d{2})-(\d{2})([T ])(\d{2}):(\d{2}):(\d{2})(?:([.,])(\d{1,9}))?(Z|z|[+-]\d{2}:?\d{2})?")
_DATE = re.compile(r"(\d{4})-(\d{2})-(\d{2})")
_CLF = re.compile(r"\d{2}/[A-Z][a-z]{2}/\d{4}:\d{2}:\d{2}:\d{2} [+-]\d{4}")
_SYSLOG = re.compile(r"[A-Z][a-z]{2} [ \d]\d \d{2}:\d{2}:\d{2}")
_RFC1123 = re.compile(r"[A-Z][a-z]{2}, \d{2} [A-Z][a-z]{2} \d{4} \d{2}:\d{2}:\d{2} (?:GMT|UTC|[+-]\d{4})")
_NULLISH = frozenset({"", "-", "null", "nil", "none", "None", "NULL"})
_BOOLS = frozenset({"true", "false", "True", "False", "TRUE", "FALSE"})
_TIME_NAMES = frozenset({"ts", "time", "timestamp", "@timestamp", "date", "datetime", "time_local", "eventtime", "event_time", "t"})

MAX_CLASSIFY_LEN = 256


def is_time_name(name: str) -> bool:
    last = name.rsplit(".", 1)[-1].lower()
    return last in _TIME_NAMES or last.endswith(("_at", "_time", "_ts", "timestamp"))


def _epoch_format(x: float, is_int: bool) -> str | None:
    a = abs(x)
    if 1e9 <= a < 4.2e9:
        return "epoch_s" if is_int else "epoch_s_frac"
    if is_int and 1e12 <= a < 4.2e12:
        return "epoch_ms"
    if is_int and 1e15 <= a < 4.2e15:
        return "epoch_us"
    return None


def timestamp_format(s: str) -> str | None:
    """Return a strftime-style label for a recognised timestamp string, else None."""
    m = _ISO.fullmatch(s)
    if m:
        mo, d, h = int(m.group(2)), int(m.group(3)), int(m.group(5))
        if not (1 <= mo <= 12 and 1 <= d <= 31 and h < 24):
            return None
        label = "%Y-%m-%d" + m.group(4) + "%H:%M:%S"
        if m.group(9):
            label += m.group(8) + "%f"
        tz = m.group(10)
        if tz:
            label += "Z" if tz in "Zz" else "%z"
        return label
    if _CLF.fullmatch(s):
        return "%d/%b/%Y:%H:%M:%S %z"
    if _SYSLOG.fullmatch(s):
        return "%b %d %H:%M:%S"
    if _RFC1123.fullmatch(s):
        return "%a, %d %b %Y %H:%M:%S %Z"
    m = _DATE.fullmatch(s)
    if m and 1 <= int(m.group(2)) <= 12 and 1 <= int(m.group(3)) <= 31:
        return "%Y-%m-%d"
    return None


def _is_ip(s: str) -> bool:
    if _IPV4ISH.fullmatch(s) or (":" in s and _IPV6ISH.fullmatch(s) and s.count(":") >= 2):
        try:
            ipaddress.ip_address(s)
            return True
        except ValueError:
            return False
    return False


@lru_cache(maxsize=8192)
def _classify_str(s: str, native: bool, timey: bool) -> tuple[str, str | None]:
    if not native:
        if s in _NULLISH:
            return "null", None
        if s in _BOOLS:
            return "bool", None
        if _INT.fullmatch(s):
            if timey:
                fmt = _epoch_format(int(s), True)
                if fmt:
                    return "timestamp", fmt
            return "int", None
        if _FLOAT.fullmatch(s):
            if timey:
                fmt = _epoch_format(float(s), False)
                if fmt:
                    return "timestamp", fmt
            return "float", None
    first = s[:1]
    if first.isdigit() or first in "ADFJMNOSTW":
        fmt = timestamp_format(s)
        if fmt:
            return "timestamp", fmt
    if len(s) == 36 and _UUID.fullmatch(s):
        return "uuid", None
    if _is_ip(s):
        return "ip", None
    return "string", None


def classify(value: object, *, native: bool, timey: bool = False) -> tuple[str, str | None]:
    """Return (type, timestamp_format_or_None) for one value."""
    if value is None:
        return "null", None
    if isinstance(value, bool):
        return "bool", None
    if isinstance(value, int):
        if timey:
            fmt = _epoch_format(value, True)
            if fmt:
                return "timestamp", fmt
        return "int", None
    if isinstance(value, float):
        if timey:
            fmt = _epoch_format(value, value.is_integer())
            if fmt:
                return "timestamp", fmt
        return "float", None
    if isinstance(value, list):
        return "array", None
    if isinstance(value, dict):
        return "object", None
    s = str(value)
    # No timestamp, number, IP or UUID is this long; skipping keeps big strings out of the cache.
    if len(s) > MAX_CLASSIFY_LEN:
        return "string", None
    return _classify_str(s, native, timey)


def to_number(value: object) -> float | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    try:
        return float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None
