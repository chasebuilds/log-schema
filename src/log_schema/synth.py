"""Synthetic log generator with plantable drift, used by the eval, the tests and the examples.

Everything here is made up. IP addresses come only from the documentation
ranges (192.0.2.0/24, 198.51.100.0/24, 203.0.113.0/24, 2001:db8::/32) and
domains only from example.com / example.test. The tool and this generator were
written by the same author, so eval numbers measure agreement with the
generator's idea of drift, not performance on real production logs.
"""

from __future__ import annotations

import copy
import json
import math
import random
import uuid
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

DOC_V4 = ("192.0.2.", "198.51.100.", "203.0.113.")
MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
WORDS = ("alpha", "bravo", "charlie", "delta", "echo", "foxtrot", "golf", "hotel", "india", "juliet", "kilo", "lima")
T0 = datetime(2026, 3, 2, 8, 0, 0, tzinfo=UTC)

TS_FORMATS = ("iso_ms_z", "iso_offset", "space", "epoch_ms", "epoch_s", "clf")


@dataclass
class FieldSpec:
    name: str
    kind: str
    params: dict = field(default_factory=dict)
    presence: float = 1.0


def doc_ip(rng: random.Random, v6_share: float = 0.05) -> str:
    if rng.random() < v6_share:
        return f"2001:db8:{rng.randrange(0x10000):x}::{rng.randrange(1, 0x10000):x}"
    return f"{rng.choice(DOC_V4)}{rng.randrange(1, 255)}"


def fmt_ts(dt: datetime, fmt: str) -> str | int:
    if fmt == "iso_ms_z":
        return dt.strftime("%Y-%m-%dT%H:%M:%S.") + f"{dt.microsecond // 1000:03d}Z"
    if fmt == "iso_offset":
        return dt.strftime("%Y-%m-%dT%H:%M:%S") + "+00:00"
    if fmt == "space":
        return dt.strftime("%Y-%m-%d %H:%M:%S")
    if fmt == "epoch_ms":
        return int(dt.timestamp() * 1000)
    if fmt == "epoch_s":
        return int(dt.timestamp())
    if fmt == "clf":
        return f"{dt.day:02d}/{MONTHS[dt.month - 1]}/{dt.year}:{dt:%H:%M:%S} +0000"
    if fmt == "syslog":
        return f"{MONTHS[dt.month - 1]} {dt.day:2d} {dt:%H:%M:%S}"
    raise ValueError(fmt)


def _slot(name: str, rng: random.Random) -> str:
    if name == "int":
        return str(rng.randrange(1, 5000))
    if name == "ms":
        return f"{rng.randrange(1, 900)}ms"
    if name == "ip":
        return doc_ip(rng, 0.0)
    if name == "uuid":
        return str(uuid.UUID(int=rng.getrandbits(128), version=4))
    if name == "word":
        return rng.choice(WORDS)
    if name == "path":
        return f"/api/items/{rng.randrange(1, 900)}"
    if name == "user":
        return f"u-{rng.randrange(1, 3000):05d}"
    if name == "email":
        return f"{rng.choice(WORDS)}{rng.randrange(100)}@example.com"
    if name == "hex":
        return f"{rng.getrandbits(64):016x}"
    raise ValueError(name)


def render_template(text: str, rng: random.Random) -> str:
    out = []
    i = 0
    while i < len(text):
        j = text.find("{", i)
        if j < 0:
            out.append(text[i:])
            break
        k = text.index("}", j)
        out.append(text[i:j])
        out.append(_slot(text[j + 1 : k], rng))
        i = k + 1
    return "".join(out)


def truth_template(text: str) -> str:
    out = []
    i = 0
    while i < len(text):
        j = text.find("{", i)
        if j < 0:
            out.append(text[i:])
            break
        k = text.index("}", j)
        out.append(text[i:j] + "<*>")
        i = k + 1
    return "".join(out)


CHECKOUT_TEMPLATES = [
    ("request completed status={int} in {ms}", 30),
    ("cache lookup hit for key {hex}", 14),
    ("cache lookup miss for key {hex}", 6),
    ("order created order_id={uuid} items={int}", 10),
    ("payment authorized for order {uuid} amount={int}", 8),
    ("inventory reserved sku {word} qty={int}", 7),
    ("upstream call to {ip} took {ms}", 9),
    ("retrying upstream call attempt={int} backoff={ms}", 4),
    ("user session refreshed for {user}", 6),
    ("rate limit applied to client {ip} bucket {word}", 3),
    ("failed to load profile for {user}: timeout after {ms}", 2),
    ("notification queued to {email}", 1),
]

NEW_TEMPLATES = [
    "circuit breaker opened for dependency {word} after {int} failures",
    "schema validation rejected payload field {word} at offset {int}",
    "fallback pricing engine engaged for region {word}",
    "token refresh denied for client {ip} reason {word}",
    "slow query detected on table {word} took {ms}",
]


def checkout_spec() -> list[FieldSpec]:
    return [
        FieldSpec("ts", "ts", {"fmt": "iso_ms_z"}),
        FieldSpec("level", "enum", {"values": ["info", "warn", "error", "debug"], "weights": [80, 12, 6, 2]}),
        FieldSpec("service", "const", {"value": "checkout-api"}),
        FieldSpec("msg", "message", {"templates": CHECKOUT_TEMPLATES}),
        FieldSpec("http.method", "enum", {"values": ["GET", "POST", "PUT", "DELETE"], "weights": [60, 30, 7, 3]}),
        FieldSpec("http.route", "id", {"card": 40, "pattern": "/api/v2/catalog/c{:03d}"}),
        FieldSpec("http.status", "enum_int", {"values": [200, 201, 204, 400, 404, 500], "weights": [70, 8, 6, 6, 7, 3]}),
        FieldSpec("latency_ms", "float", {"mu": 3.2, "sigma": 0.5, "decimals": 2}),
        FieldSpec("bytes", "int", {"mu": 7.5, "sigma": 0.8}),
        FieldSpec("client.ip", "ip", {}),
        FieldSpec("user_id", "id", {"card": 2000, "pattern": "u-{:05d}"}, presence=0.92),
        FieldSpec("request_id", "uuid", {}),
        FieldSpec("region", "enum", {"values": ["us-east", "us-west", "eu-central"], "weights": [50, 30, 20]}),
        FieldSpec("pod", "id", {"card": 12, "pattern": "checkout-7f9c-{:02d}"}),
        FieldSpec(
            "tenant", "enum", {"values": ["acme", "globex", "initech", "umbrella", "hooli"], "weights": [30, 25, 20, 15, 10]}, presence=0.97
        ),
        FieldSpec("retry", "bool", {"p": 0.1}, presence=0.3),
        FieldSpec("cache.hit", "bool", {"p": 0.7}),
        FieldSpec("trace.span_id", "hex", {"len": 16}, presence=0.6),
        FieldSpec("queue_depth", "int", {"mu": 2.0, "sigma": 0.6}, presence=0.95),
        FieldSpec("user.email", "email", {}, presence=0.2),
        FieldSpec("http.headers.authorization", "bearer", {}, presence=0.05),
    ]


def _value(spec: FieldSpec, rng: random.Random, dt: datetime):
    k, p = spec.kind, spec.params
    if k == "ts":
        alt = p.get("alt")
        v = fmt_ts(dt, alt if alt and rng.random() < p.get("alt_share", 1.0) else p["fmt"])
    elif k == "enum" or k == "enum_int":
        v = rng.choices(p["values"], weights=p["weights"])[0]
    elif k == "const":
        v = p["value"]
    elif k == "message":
        texts = [t for t, _ in p["templates"]]
        weights = [w for _, w in p["templates"]]
        v = render_template(rng.choices(texts, weights=weights)[0], rng)
    elif k == "id":
        card = p["card"]
        v = p["pattern"].format(rng.randrange(card)) if card < 10**6 else p["pattern"].format(rng.getrandbits(48))
    elif k == "float":
        v = round(math.exp(rng.gauss(p["mu"], p["sigma"])) * p.get("scale", 1.0), p.get("decimals", 3))
    elif k == "int":
        v = int(math.exp(rng.gauss(p["mu"], p["sigma"])) * p.get("scale", 1.0))
    elif k == "ip":
        v = doc_ip(rng)
    elif k == "uuid":
        v = str(uuid.UUID(int=rng.getrandbits(128), version=4))
    elif k == "bool":
        v = rng.random() < p["p"]
    elif k == "hex":
        v = f"{rng.getrandbits(4 * p['len']):0{p['len']}x}"
    elif k == "email":
        v = f"{rng.choice(WORDS)}.{rng.randrange(1000)}@example.com"
    elif k == "bearer":
        v = "Bearer " + "".join(rng.choice("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789") for _ in range(32))
    else:
        raise ValueError(k)
    share = p.get("as_string_share")
    if share and not isinstance(v, str) and rng.random() < share:
        v = f"{v}{p.get('suffix', '')}" if p.get("suffix") else str(v)
    return v


def _logfmt_value(v) -> str:
    if isinstance(v, bool):
        return "true" if v else "false"
    s = str(v)
    if s == "" or any(c in s for c in ' "=\t'):
        return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'
    return s


def render_record(fields: list[FieldSpec], rng: random.Random, dt: datetime) -> dict:
    rec = {}
    for spec in fields:
        if spec.presence >= 1.0 or rng.random() < spec.presence:
            rec[spec.name] = _value(spec, rng, dt)
    return rec


def to_json_line(rec: dict) -> str:
    nested: dict = {}
    for k, v in rec.items():
        parts = k.split(".")
        node = nested
        for part in parts[:-1]:
            node = node.setdefault(part, {})
        node[parts[-1]] = v
    return json.dumps(nested, separators=(",", ":"))


def to_logfmt_line(rec: dict) -> str:
    return " ".join(f"{k}={_logfmt_value(v)}" for k, v in rec.items())


def generate(fields: list[FieldSpec], fmt: str, n: int, seed: int, start: datetime = T0) -> Iterator[str]:
    rng = random.Random(seed)
    dt = start
    for _ in range(n):
        dt += timedelta(milliseconds=rng.randrange(5, 120))
        rec = render_record(fields, rng, dt)
        yield to_json_line(rec) if fmt == "json" else to_logfmt_line(rec)


# ---- drift planting ----------------------------------------------------------

DRIFT_KINDS = (
    "new_field",
    "missing_field",
    "presence_change",
    "type_drift",
    "timestamp_format_change",
    "cardinality_spike",
    "enum_new_values",
    "numeric_range_shift",
    "new_template",
)
_PROTECTED = {"ts", "msg"}


def _eligible(fields: list[FieldSpec], kind: str, used: set[str]) -> list[FieldSpec]:
    free = [f for f in fields if f.name not in used and f.name not in _PROTECTED]
    if kind == "missing_field":
        return [f for f in free if f.presence >= 0.9]
    if kind == "presence_change":
        return [f for f in free if f.presence >= 0.9 or 0.2 <= f.presence <= 0.4]
    if kind == "type_drift":
        return [f for f in free if f.kind in ("int", "float", "enum_int")]
    if kind == "cardinality_spike":
        return [f for f in free if f.kind == "id" and f.params["card"] <= 100]
    if kind == "enum_new_values":
        return [f for f in free if f.kind == "enum" and f.presence >= 0.9]
    if kind == "numeric_range_shift":
        return [f for f in free if f.kind in ("int", "float")]
    return []


# Magnitudes per intensity. "strong" is an obvious break; "subtle" is a partial rollout or a small change.
INTENSITY = {
    "strong": {
        "new_presence": 1.0,
        "presence_hi": 0.4,
        "presence_lo": 0.9,
        "type_share": 0.6,
        "ts_share": 1.0,
        "card_mult": None,
        "enum_weight": 0.08,
        "scale": (3.0, 0.3),
        "template_weight": 0.06,
    },
    "subtle": {
        "new_presence": 0.05,
        "presence_hi": 0.8,
        "presence_lo": 0.45,
        "type_share": 0.1,
        "ts_share": 0.2,
        "card_mult": 5,
        "enum_weight": 0.01,
        "scale": (1.5, 0.67),
        "template_weight": 0.01,
    },
}


def plant(
    fields: list[FieldSpec], kinds: list[str], rng: random.Random, intensity: str = "strong"
) -> tuple[list[FieldSpec], list[tuple[str, str]]]:
    """Return a mutated copy of ``fields`` and the ground truth [(kind, field)]."""
    mag = INTENSITY[intensity]
    fields = copy.deepcopy(fields)
    truth: list[tuple[str, str]] = []
    used: set[str] = set()
    for kind in kinds:
        if kind == "new_field":
            name = f"feature.{rng.choice(WORDS)}_{rng.choice(WORDS)}"
            while any(f.name == name for f in fields):
                name += "_x"
            fields.append(FieldSpec(name, "enum", {"values": ["on", "off"], "weights": [50, 50]}, presence=mag["new_presence"]))
            truth.append((kind, name))
            used.add(name)
            continue
        if kind == "timestamp_format_change":
            ts = next(f for f in fields if f.name == "ts")
            ts.params["alt"] = rng.choice([f for f in TS_FORMATS if f != ts.params["fmt"]])
            ts.params["alt_share"] = mag["ts_share"]
            truth.append((kind, "ts"))
            continue
        if kind == "new_template":
            msg = next(f for f in fields if f.name == "msg")
            text = rng.choice(NEW_TEMPLATES)
            total = sum(w for _, w in msg.params["templates"])
            msg.params["templates"] = list(msg.params["templates"]) + [(text, total * mag["template_weight"])]
            truth.append((kind, "msg"))
            continue
        cands = _eligible(fields, kind, used)
        if not cands:
            continue
        f = rng.choice(cands)
        used.add(f.name)
        if kind == "missing_field":
            fields.remove(f)
        elif kind == "presence_change":
            f.presence = mag["presence_hi"] if f.presence >= 0.9 else mag["presence_lo"]
        elif kind == "type_drift":
            f.params["as_string_share"] = mag["type_share"]
            f.params["suffix"] = "ms"
        elif kind == "cardinality_spike":
            f.params["card"] = 10**7 if mag["card_mult"] is None else f.params["card"] * mag["card_mult"]
            f.params["pattern"] = f.params["pattern"].split("{")[0] + "{:x}"
        elif kind == "enum_new_values":
            new = f"{rng.choice(WORDS)}-new"
            f.params["values"] = list(f.params["values"]) + [new]
            f.params["weights"] = list(f.params["weights"]) + [sum(f.params["weights"]) * mag["enum_weight"]]
        elif kind == "numeric_range_shift":
            f.params["scale"] = rng.choice(mag["scale"])
        truth.append((kind, f.name))
    return fields, truth


@dataclass
class Scenario:
    fmt: str
    baseline: list[FieldSpec]
    current: list[FieldSpec]
    truth: list[tuple[str, str]]
    seed: int
    records: int

    def baseline_lines(self) -> Iterator[str]:
        return generate(self.baseline, self.fmt, self.records, self.seed * 7919 + 1)

    def current_lines(self) -> Iterator[str]:
        return generate(self.current, self.fmt, self.records, self.seed * 7919 + 2, start=T0 + timedelta(days=1))


def make_scenario(
    seed: int, fmt: str = "json", n_drifts: int = 3, records: int = 4000, kinds: list[str] | None = None, intensity: str = "strong"
) -> Scenario:
    rng = random.Random(seed)
    base = checkout_spec()
    if kinds is None:
        kinds = rng.sample(DRIFT_KINDS, n_drifts) if n_drifts else []
    cur, truth = plant(base, kinds, rng, intensity)
    return Scenario(fmt, base, cur, truth, seed, records)


# ---- other formats for examples and mixed files -------------------------------

PROXY_PATHS = ("/", "/checkout", "/cart", "/api/v2/catalog", "/static/app.js", "/static/app.css", "/login", "/healthz")
AGENTS = (
    "Mozilla/5.0 (X11; Linux x86_64) ExampleBrowser/1.0",
    "curl/8.5.0",
    "example-mobile/3.2 (Android)",
    "probe/1.0 (+https://example.com/bot)",
)


def combined_lines(n: int, seed: int, start: datetime = T0) -> Iterator[str]:
    rng = random.Random(seed)
    dt = start
    for _ in range(n):
        dt += timedelta(milliseconds=rng.randrange(5, 200))
        method = rng.choices(["GET", "POST", "HEAD"], weights=[85, 12, 3])[0]
        path = rng.choice(PROXY_PATHS)
        status = rng.choices([200, 301, 304, 404, 500, 502], weights=[80, 3, 8, 6, 2, 1])[0]
        size = int(math.exp(rng.gauss(7.0, 1.0)))
        ref = rng.choice(["-", "https://www.example.com/", "https://shop.example.test/cart"])
        rt = round(math.exp(rng.gauss(-3.0, 0.7)), 3)
        yield (f'{doc_ip(rng)} - - [{fmt_ts(dt, "clf")}] "{method} {path} HTTP/1.1" {status} {size} "{ref}" "{rng.choice(AGENTS)}" rt={rt}')


SYSLOG_TEMPLATES = [
    ("Accepted publickey for {word} from {ip} port {int} ssh2", 40),
    ("Failed password for invalid user {word} from {ip} port {int} ssh2", 15),
    ("session opened for user {word} by uid {int}", 25),
    ("session closed for user {word}", 20),
]


def syslog_lines(n: int, seed: int, rfc: str = "5424", start: datetime = T0) -> Iterator[str]:
    rng = random.Random(seed)
    dt = start
    texts = [t for t, _ in SYSLOG_TEMPLATES]
    weights = [w for _, w in SYSLOG_TEMPLATES]
    for _ in range(n):
        dt += timedelta(milliseconds=rng.randrange(50, 2000))
        msg = render_template(rng.choices(texts, weights=weights)[0], rng)
        pri = 4 * 8 + rng.choice([6, 6, 6, 5, 4])
        host = rng.choice(["bastion-1.example.test", "bastion-2.example.test"])
        pid = rng.randrange(1000, 40000)
        if rfc == "5424":
            region = rng.choice(["us-east", "eu-central"])
            yield f'<{pri}>1 {fmt_ts(dt, "iso_ms_z")} {host} sshd {pid} - [meta@32473 region="{region}"] {msg}'
        else:
            yield f"<{pri}>{fmt_ts(dt, 'syslog')} {host} sshd[{pid}]: {msg}"


TEXT_TEMPLATES = [
    ("worker {int} picked job {uuid}", 40),
    ("job {uuid} finished in {ms}", 40),
    ("job {uuid} failed: connection reset by {ip}", 5),
    ("heartbeat ok queue={int}", 15),
]


def text_lines(n: int, seed: int, start: datetime = T0) -> Iterator[str]:
    rng = random.Random(seed)
    dt = start
    texts = [t for t, _ in TEXT_TEMPLATES]
    weights = [w for _, w in TEXT_TEMPLATES]
    for _ in range(n):
        dt += timedelta(milliseconds=rng.randrange(10, 500))
        level = rng.choices(["INFO", "WARN", "ERROR"], weights=[85, 10, 5])[0]
        yield f"{fmt_ts(dt, 'iso_ms_z')} {level} {render_template(rng.choices(texts, weights=weights)[0], rng)}"


def mixed_lines(n: int, seed: int) -> Iterator[str]:
    """Mostly JSON with interleaved syslog, text and stray unstructured lines (a container stdout capture)."""
    rng = random.Random(seed)
    j = generate(checkout_spec(), "json", n, seed + 1)
    s = syslog_lines(n, seed + 2, rfc="3164")
    t = text_lines(n, seed + 3)
    for _ in range(n):
        r = rng.random()
        if r < 0.7:
            yield next(j)
        elif r < 0.85:
            yield next(t)
        elif r < 0.97:
            yield next(s)
        else:
            yield rng.choice(["panic recovered, continuing", "Traceback (most recent call last):", "   at Example.Main()"])
