"""Streaming schema inference.

A :class:`Schema` holds one :class:`StreamStats` per detected format (a mixed
file contributes to several streams). Each stream keeps one
:class:`FieldStats` per flattened field path. Everything is bounded:

* at most ``max_fields`` fields per stream (extra fields are counted, not kept),
* per field: one HyperLogLog (exact set until 512 distinct, then 4 KiB),
  one 512-value reservoir for numeric fields, at most 64 tracked distinct
  string values (enough to decide "enum" and spot new enum values), 3 examples,
* one Drain tree per stream with at most ``max_templates`` clusters,
* lines are cut at 64 KiB and messages at 4096 characters for mining,
* strings longer than 256 characters skip type detection (they are plain strings).

So memory depends on the number of fields and templates, not on the number of
lines. ``tests/test_memory.py`` streams a few hundred MB of generated lines
and checks the peak.
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from pathlib import Path

from . import formats
from .drain import Drain
from .fieldtypes import NUMERIC, classify, is_time_name, to_number
from .hll import HyperLogLog, hash64
from .redact import redact_value
from .sketch import NumericSketch
from .sources import cap_line, expand_paths, iter_file_lines

SCHEMA_VERSION = 1
ENUM_MAX = 20
ENUM_MIN_PRESENT = 20
VALUE_TRACK = 64
VALUE_MAX_LEN = 128
EXAMPLES = 3
MAX_DEPTH = 8
SNIFF_LINES = 200


def flatten(obj: dict, prefix: str = "", depth: int = 0, out: list | None = None) -> list[tuple[str, object]]:
    """Nested dicts become dotted paths. Lists stay whole values (type ``array``)."""
    if out is None:
        out = []
    for k, v in obj.items():
        path = f"{prefix}.{k}" if prefix else str(k)
        if isinstance(v, dict) and v and depth < MAX_DEPTH:
            flatten(v, path, depth + 1, out)
        else:
            out.append((path, v))
    return out


class FieldStats:
    __slots__ = ("name", "timey", "present", "types", "ts_formats", "hll", "numeric", "values", "values_overflow", "examples", "max_len")

    def __init__(self, name: str) -> None:
        self.name = name
        self.timey = is_time_name(name)
        self.present = 0
        self.types: dict[str, int] = {}
        self.ts_formats: dict[str, int] = {}
        self.hll = HyperLogLog()
        self.numeric: NumericSketch | None = None
        self.values: dict[str, int] = {}
        self.values_overflow = False
        self.examples: list[str] = []
        self.max_len = 0

    def add(self, value: object, native: bool) -> None:
        self.present += 1
        t, fmt = classify(value, native=native, timey=self.timey)
        self.types[t] = self.types.get(t, 0) + 1
        if t == "null":
            return
        if fmt:
            self.ts_formats[fmt] = self.ts_formats.get(fmt, 0) + 1
        if isinstance(value, bool):
            s = "true" if value else "false"
        elif isinstance(value, (list, dict)):
            s = json.dumps(value, sort_keys=True, default=str)
        else:
            s = str(value)
        self.hll.add_hash(hash64(s))
        if t in NUMERIC:
            x = to_number(value)
            if x is not None:
                if self.numeric is None:
                    self.numeric = NumericSketch(seed=self.name)
                self.numeric.add(x)
        if t in ("string", "bool") or (t == "int" and not native):
            if len(s) > self.max_len:
                self.max_len = len(s)
            if s in self.values:
                self.values[s] += 1
            elif not self.values_overflow and len(s) <= VALUE_MAX_LEN:
                if len(self.values) < VALUE_TRACK:
                    self.values[s] = 1
                else:
                    self.values_overflow = True
            elif len(s) > VALUE_MAX_LEN:
                self.values_overflow = True
        if len(self.examples) < EXAMPLES:
            ex = s[:160]
            if ex not in self.examples:
                self.examples.append(ex)

    # ---- derived views -------------------------------------------------
    def non_null(self) -> int:
        return self.present - self.types.get("null", 0)

    def type_shares(self) -> dict[str, float]:
        nn = self.non_null()
        if nn <= 0:
            return {}
        return {t: c / nn for t, c in sorted(self.types.items(), key=lambda kv: -kv[1]) if t != "null"}

    def dominant_type(self) -> str:
        shares = self.type_shares()
        if not shares:
            return "null"
        return next(iter(shares))

    def is_enum(self) -> bool:
        return (
            self.dominant_type() in ("string", "bool")
            and not self.values_overflow
            and 0 < len(self.values) <= ENUM_MAX
            and self.non_null() >= ENUM_MIN_PRESENT
            and len(self.values) <= 0.5 * self.non_null()
        )

    def type_label(self) -> str:
        shares = self.type_shares()
        if not shares:
            return "null"
        major = [t for t, s in shares.items() if s >= 0.05]
        base = "enum" if self.is_enum() and major[0] == "string" else major[0]
        if len(major) > 1:
            return "mixed(" + "|".join(major) + ")"
        return base

    def cardinality(self) -> float:
        return self.hll.estimate()

    def ts_format_shares(self) -> dict[str, float]:
        total = sum(self.ts_formats.values())
        if not total:
            return {}
        return {f: c / total for f, c in sorted(self.ts_formats.items(), key=lambda kv: -kv[1])}

    def to_dict(self) -> dict:
        return {
            "present": self.present,
            "types": self.types,
            "ts_formats": self.ts_formats,
            "hll": self.hll.to_dict(),
            "numeric": None if self.numeric is None else self.numeric.to_dict(),
            "values": {redact_value(self.name, k): v for k, v in self.values.items()},
            "values_overflow": self.values_overflow,
            "examples": [redact_value(self.name, e) for e in self.examples],
            "max_len": self.max_len,
        }

    @classmethod
    def from_dict(cls, name: str, d: dict) -> FieldStats:
        f = cls(name)
        f.present = int(d["present"])
        f.types = {str(k): int(v) for k, v in d.get("types", {}).items()}
        f.ts_formats = {str(k): int(v) for k, v in d.get("ts_formats", {}).items()}
        f.hll = HyperLogLog.from_dict(d["hll"])
        f.numeric = None if d.get("numeric") is None else NumericSketch.from_dict(d["numeric"], seed=name)
        f.values = {}
        for k, v in d.get("values", {}).items():
            f.values[str(k)] = f.values.get(str(k), 0) + int(v)
        f.values_overflow = bool(d.get("values_overflow", False))
        f.examples = list(d.get("examples", []))
        f.max_len = int(d.get("max_len", 0))
        return f


class StreamStats:
    def __init__(self, fmt: str, max_fields: int = 500, max_templates: int = 1000) -> None:
        self.format = fmt
        self.records = 0
        self.fields: dict[str, FieldStats] = {}
        self.fields_overflow = 0
        self.max_fields = max_fields
        self.message_field: str | None = None
        self.drain = Drain(max_clusters=max_templates)

    def add_record(self, record: dict) -> None:
        self.records += 1
        native = self.format in formats.NATIVE
        items = flatten(record) if native else list(record.items())
        fields = self.fields
        for name, value in items:
            f = fields.get(name)
            if f is None:
                if len(fields) >= self.max_fields:
                    self.fields_overflow += 1
                    continue
                f = fields[name] = FieldStats(name)
            f.add(value, native)
        if self.message_field is None:
            for cand in formats.MESSAGE_CANDIDATES.get(self.format, ()):
                if isinstance(record.get(cand), str):
                    self.message_field = cand
                    break
        if self.message_field is not None:
            msg = record.get(self.message_field)
            if isinstance(msg, str) and msg:
                self.drain.add(msg[:4096])

    def presence(self, name: str) -> float:
        f = self.fields.get(name)
        return f.present / self.records if f and self.records else 0.0

    def to_dict(self) -> dict:
        drain = self.drain.to_dict()
        for c in drain["clusters"]:
            c["tokens"] = [redact_value("", t) if t != "<*>" else t for t in c["tokens"]]
            c["example"] = redact_value(self.message_field or "", c["example"])
        return {
            "format": self.format,
            "records": self.records,
            "fields_overflow": self.fields_overflow,
            "max_fields": self.max_fields,
            "message_field": self.message_field,
            "fields": {k: v.to_dict() for k, v in sorted(self.fields.items())},
            "templates": drain,
        }

    @classmethod
    def from_dict(cls, d: dict) -> StreamStats:
        s = cls(d["format"], max_fields=int(d.get("max_fields", 500)))
        s.records = int(d["records"])
        s.fields_overflow = int(d.get("fields_overflow", 0))
        s.message_field = d.get("message_field")
        s.fields = {k: FieldStats.from_dict(k, v) for k, v in d.get("fields", {}).items()}
        s.drain = Drain.from_dict(d["templates"])
        return s


class Schema:
    def __init__(self, max_fields: int = 500, max_templates: int = 1000) -> None:
        self.streams: dict[str, StreamStats] = {}
        self.sources: list[dict] = []
        self.lines = 0
        self.blank = 0
        self.stats: dict[str, int] = {}
        self.max_fields = max_fields
        self.max_templates = max_templates

    def stream(self, fmt: str) -> StreamStats:
        s = self.streams.get(fmt)
        if s is None:
            s = self.streams[fmt] = StreamStats(fmt, self.max_fields, self.max_templates)
        return s

    def feed_lines(self, lines: Iterable[str], source: str = "<stream>", max_lines: int | None = None) -> dict:
        """Consume a line iterator. The first non-empty lines are buffered to sniff the format."""
        it = iter(lines)
        buf: list[str] = []
        for line in it:
            buf.append(line)
            if sum(1 for b in buf if b.strip()) >= SNIFF_LINES:
                break
        fmt, conf, sniff_counts = formats.sniff(buf)
        info = {"path": source, "format": fmt, "confidence": round(conf, 4), "lines": 0, "by_format": {}}
        by_format: dict[str, int] = {}
        n = 0

        def consume(line: str) -> None:
            nonlocal n
            n += 1
            line = cap_line(line, stats=self.stats)
            if not line.strip():
                self.blank += 1
                return
            got_fmt, record = formats.detect(line, fmt)
            by_format[got_fmt] = by_format.get(got_fmt, 0) + 1
            self.stream(got_fmt).add_record(record)

        for line in buf:
            if max_lines is not None and n >= max_lines:
                break
            consume(line)
        for line in it:
            if max_lines is not None and n >= max_lines:
                break
            consume(line)
        self.lines += n
        info["lines"] = n
        info["by_format"] = dict(sorted(by_format.items(), key=lambda kv: -kv[1]))
        total = sum(by_format.values())
        info["mixed"] = bool(total) and max(by_format.values()) / total < 0.9
        self.sources.append(info)
        return info

    def feed_path(self, path: str | Path, max_lines: int | None = None) -> dict:
        p = Path(path)
        return self.feed_lines(iter_file_lines(p, self.stats), source=str(p), max_lines=max_lines)

    def to_dict(self) -> dict:
        return {
            "log_schema": SCHEMA_VERSION,
            "lines": self.lines,
            "blank": self.blank,
            "stats": self.stats,
            "sources": self.sources,
            "streams": {k: v.to_dict() for k, v in sorted(self.streams.items(), key=lambda kv: -kv[1].records)},
        }

    @classmethod
    def from_dict(cls, d: dict) -> Schema:
        if d.get("log_schema") != SCHEMA_VERSION:
            raise ValueError("not a log-schema state file (missing or unknown 'log_schema' version)")
        s = cls()
        s.lines = int(d.get("lines", 0))
        s.blank = int(d.get("blank", 0))
        s.stats = dict(d.get("stats", {}))
        s.sources = list(d.get("sources", []))
        s.streams = {k: StreamStats.from_dict(v) for k, v in d.get("streams", {}).items()}
        return s

    def save(self, path: str | Path) -> None:
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(self.to_dict(), separators=(",", ":")), encoding="utf-8", newline="\n")


def is_state_file(path: Path) -> bool:
    if not path.is_file() or path.suffix.lower() != ".json":
        return False
    with open(path, "rb") as f:
        head = f.read(64)
    return head.lstrip().startswith(b'{"log_schema"')


def load(paths: Iterable[str | Path], max_lines: int | None = None, max_fields: int = 500, max_templates: int = 1000) -> Schema:
    """Build a schema from log files and directories, or load a saved state file."""
    plist = expand_paths(paths)
    if len(plist) == 1 and is_state_file(plist[0]):
        return Schema.from_dict(json.loads(plist[0].read_text(encoding="utf-8")))
    schema = Schema(max_fields=max_fields, max_templates=max_templates)
    for p in plist:
        schema.feed_path(p, max_lines=max_lines)
    return schema


def infer_lines(lines: Iterable[str], source: str = "<stream>", **kw) -> Schema:
    schema = Schema(**kw)
    schema.feed_lines(lines, source=source)
    return schema
