"""Line format detection and parsing.

Formats, tried in this order for a line with no hint:

``json``        one JSON object per line (nested objects are flattened later)
``syslog5424``  ``<PRI>VERSION TIMESTAMP HOST APP PROCID MSGID [SD] MSG``
``syslog3164``  ``<PRI>Mmm dd hh:mm:ss HOST APP[PID]: MSG`` (PRI optional)
``combined``    nginx/Apache "combined" access log (``common`` when referer and
                user agent are absent); extra trailing nginx fields land in ``extra``
``text``        ``TIMESTAMP LEVEL message`` application text logs
``logfmt``      ``key=value key2="quoted value"``
``unstructured`` anything else: the whole line becomes ``message``

A file is sniffed from its first lines; the majority format is the file
format and its share is the confidence. Each line is still parsed on its own:
the file format is tried first and the others are the fallback, so mixed
files work.
"""

from __future__ import annotations

import json
import re
from collections import Counter

FORMATS = ("json", "syslog5424", "syslog3164", "combined", "common", "text", "logfmt", "unstructured")
NATIVE = frozenset({"json"})

# Which field holds free text for template mining, per format.
MESSAGE_CANDIDATES = {
    "json": ("message", "msg", "log", "event_message"),
    "logfmt": ("msg", "message"),
    "syslog5424": ("message",),
    "syslog3164": ("message",),
    "text": ("message",),
    "unstructured": ("message",),
    "combined": (),
    "common": (),
}

_SYSLOG5424 = re.compile(
    r"<(?P<pri>\d{1,3})>(?P<version>\d{1,2}) (?P<timestamp>\S+) (?P<host>\S+) (?P<app>\S+) (?P<procid>\S+) (?P<msgid>\S+) "
    r"(?P<sd>-|(?:\[(?:[^\]\"\\]|\"(?:[^\"\\]|\\.)*\"|\\.)*\])+)(?: (?P<message>.*))?"
)
_SD_ELEMENT = re.compile(r"\[(?P<id>[^\s\]]+)(?P<params>(?:\s+[^=\s\]]+=\"(?:[^\"\\]|\\.)*\")*)\s*\]")
_SD_PARAM = re.compile(r"([^=\s\]]+)=\"((?:[^\"\\]|\\.)*)\"")
_SYSLOG3164 = re.compile(
    r"(?:<(?P<pri>\d{1,3})>)?(?P<timestamp>[A-Z][a-z]{2} [ \d]\d \d{2}:\d{2}:\d{2}) (?P<host>\S+) (?P<app>[^\s:\[]+)(?:\[(?P<pid>\d+)\])?: (?P<message>.*)"
)
_COMBINED = re.compile(
    r"(?P<remote_addr>\S+) (?P<ident>\S+) (?P<remote_user>\S+) \[(?P<time_local>[^\]]+)\] \"(?P<request>(?:[^\"\\]|\\.)*)\" "
    r"(?P<status>\d{3}) (?P<body_bytes_sent>\d+|-)(?: \"(?P<http_referer>(?:[^\"\\]|\\.)*)\" \"(?P<http_user_agent>(?:[^\"\\]|\\.)*)\")?(?P<extra>.*)"
)
_TEXT = re.compile(
    r"(?P<timestamp>\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}(?:[.,]\d+)?(?:Z|[+-]\d{2}:?\d{2})?)\s+\[?(?P<level>TRACE|DEBUG|INFO|NOTICE|WARN|WARNING|ERROR|ERR|CRITICAL|CRIT|FATAL)\]?:?\s+(?P<message>.*)",
    re.I,
)
_LOGFMT_PAIR = re.compile(r"([A-Za-z_@][\w.\-/@]*)=(\"(?:[^\"\\]|\\.)*\"|\S*)")


def _unquote(v: str) -> str:
    if len(v) >= 2 and v[0] == '"' and v[-1] == '"':
        return v[1:-1].replace('\\"', '"').replace("\\\\", "\\")
    return v


def parse_json(line: str) -> dict | None:
    s = line.lstrip()
    if not s.startswith("{"):
        return None
    try:
        obj = json.loads(s)
    except ValueError:
        return None
    return obj if isinstance(obj, dict) else None


def parse_syslog5424(line: str) -> dict | None:
    m = _SYSLOG5424.fullmatch(line)
    if not m:
        return None
    d = {k: v for k, v in m.groupdict().items() if k != "sd"}
    pri = int(d.pop("pri"))
    d["facility"], d["severity"] = str(pri >> 3), str(pri & 7)
    sd = m.group("sd")
    if sd and sd != "-":
        for el in _SD_ELEMENT.finditer(sd):
            for k, v in _SD_PARAM.findall(el.group("params")):
                d[f"sd.{el.group('id')}.{k}"] = v.replace('\\"', '"')
    if d.get("message") is None:
        d.pop("message", None)
    elif d["message"].startswith("\ufeff"):
        d["message"] = d["message"][1:]
    return d


def parse_syslog3164(line: str) -> dict | None:
    m = _SYSLOG3164.fullmatch(line)
    if not m:
        return None
    d = m.groupdict()
    pri = d.pop("pri")
    if pri is not None:
        d["facility"], d["severity"] = str(int(pri) >> 3), str(int(pri) & 7)
    if d.get("pid") is None:
        d.pop("pid", None)
    return d


def parse_combined(line: str) -> tuple[str, dict] | None:
    m = _COMBINED.fullmatch(line)
    if not m:
        return None
    d = m.groupdict()
    fmt = "common" if d.get("http_referer") is None else "combined"
    if fmt == "common":
        d.pop("http_referer", None)
        d.pop("http_user_agent", None)
    extra = (d.pop("extra") or "").strip()
    if extra:
        d["extra"] = extra
    parts = d["request"].split(" ")
    if len(parts) == 3:
        d["request.method"], d["request.path"], d["request.protocol"] = parts
    return fmt, d


def parse_text(line: str) -> dict | None:
    m = _TEXT.fullmatch(line)
    return m.groupdict() if m else None


def parse_logfmt(line: str) -> dict | None:
    stripped = line.strip()
    if "=" not in stripped:
        return None
    pairs = list(_LOGFMT_PAIR.finditer(stripped))
    if len(pairs) < 2:
        return None
    covered = sum(len(m.group(0)) for m in pairs)
    nonspace = len(stripped) - stripped.count(" ")
    if covered < 0.7 * nonspace:
        return None
    return {m.group(1): _unquote(m.group(2)) for m in pairs}


def _try(fmt: str, line: str) -> tuple[str, dict] | None:
    if fmt == "json":
        d = parse_json(line)
    elif fmt == "syslog5424":
        d = parse_syslog5424(line)
    elif fmt == "syslog3164":
        d = parse_syslog3164(line)
    elif fmt in ("combined", "common"):
        return parse_combined(line)
    elif fmt == "text":
        d = parse_text(line)
    elif fmt == "logfmt":
        d = parse_logfmt(line)
    elif fmt == "unstructured":
        return "unstructured", {"message": line}
    else:
        return None
    return None if d is None else (fmt, d)


_ORDER = ("json", "syslog5424", "syslog3164", "combined", "text", "logfmt")


def detect(line: str, hint: str | None = None) -> tuple[str, dict]:
    """Parse one line. Try ``hint`` first, then every format in order."""
    if hint and hint != "unstructured":
        r = _try(hint, line)
        if r:
            return r
    for fmt in _ORDER:
        if fmt == hint:
            continue
        r = _try(fmt, line)
        if r:
            return r
    return "unstructured", {"message": line}


def sniff(lines: list[str]) -> tuple[str, float, dict[str, int]]:
    """Majority format of a sample of lines, its share (confidence) and the per-format counts."""
    counts: Counter[str] = Counter()
    for line in lines:
        if line.strip():
            counts[detect(line)[0]] += 1
    if not counts:
        return "unstructured", 0.0, {}
    fmt, n = counts.most_common(1)[0]
    return fmt, n / sum(counts.values()), dict(counts)
