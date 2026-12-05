"""Baseline vs current comparison.

Each check is a rule with explicit thresholds (see :class:`DiffConfig`). Every
finding carries a kind, a severity (low, medium, high), a one-line message and
a longer explanation of why it matters. Streams (formats) are compared one by
one; a field only exists within its stream.

Kinds:

``new_field``                field absent in baseline, present now
``missing_field``            field present in baseline, absent now
``presence_change``          share of records carrying the field moved a lot
``type_drift``               a type that was (almost) never seen is now common
``timestamp_format_change``  a timestamp field gained a new format
``cardinality_spike``        distinct count jumped (possible label explosion)
``enum_new_values``          a low-cardinality field gained values
``numeric_range_shift``      median moved by a baseline IQR or more, or tail grew
``new_template``             a message template not seen in the baseline
``format_change``            a whole format (stream) appeared or disappeared
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass, field

from .drain import templates_match
from .redact import redact_text, redact_value
from .schema import ENUM_MAX, FieldStats, Schema, StreamStats

SEVERITIES = ("low", "medium", "high")
SEV_RANK = {s: i for i, s in enumerate(SEVERITIES)}
KINDS = (
    "new_field",
    "missing_field",
    "presence_change",
    "type_drift",
    "timestamp_format_change",
    "cardinality_spike",
    "enum_new_values",
    "numeric_range_shift",
    "new_template",
    "format_change",
)


@dataclass
class DiffConfig:
    min_records: int = 30
    min_count: int = 5
    new_field_min_presence: float = 0.01
    presence_abs: float = 0.10
    presence_z: float = 4.0
    type_new_share: float = 0.05
    type_base_max: float = 0.01
    ts_new_share: float = 0.05
    card_min: int = 50
    card_factor: float = 4.0
    card_ratio_factor: float = 2.0
    enum_new_min_share: float = 0.005
    shift_iqr: float = 0.75
    shift_rel: float = 0.25
    tail_factor: float = 3.0
    template_min_share: float = 0.005


@dataclass
class Finding:
    kind: str
    severity: str
    stream: str
    field: str | None
    message: str
    why: str
    details: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return asdict(self)


def _fmt_n(x: float) -> str:
    if x is None:
        return "n/a"
    if abs(x) >= 1000 or x == int(x):
        return f"{x:,.0f}"
    return f"{x:,.3g}"


def _presence_z(p1: float, n1: int, p2: float, n2: int) -> float:
    p = (p1 * n1 + p2 * n2) / (n1 + n2)
    se = math.sqrt(max(p * (1 - p), 1e-12) * (1 / n1 + 1 / n2))
    return abs(p2 - p1) / se


def _compare_field(name: str, b: FieldStats, c: FieldStats, bs: StreamStats, cs: StreamStats, cfg: DiffConfig, out: list[Finding]) -> None:
    sname = bs.format
    pb, pc = b.present / bs.records, c.present / cs.records
    if abs(pc - pb) >= cfg.presence_abs and _presence_z(pb, bs.records, pc, cs.records) >= cfg.presence_z:
        sev = "medium" if abs(pc - pb) >= 0.3 else "low"
        out.append(
            Finding(
                "presence_change",
                sev,
                sname,
                name,
                f"{name}: present in {pb:.0%} of records before, {pc:.0%} now",
                "Dashboards, alerts and parsers that assume this field is always there will silently skip records. "
                "A drop often means a code path or a deploy stopped setting it.",
                {"baseline": round(pb, 4), "current": round(pc, 4)},
            )
        )

    sb, sc = b.type_shares(), c.type_shares()
    new_types = [
        t for t, s in sc.items() if s >= cfg.type_new_share and sb.get(t, 0.0) < cfg.type_base_max and c.types.get(t, 0) >= cfg.min_count
    ]
    if new_types and sb:
        before = b.dominant_type()
        numeric_only = before in ("int", "float") and all(t in ("int", "float") for t in new_types)
        sev = "low" if numeric_only else "high"
        out.append(
            Finding(
                "type_drift",
                sev,
                sname,
                name,
                f"{name}: was {before}, now also {', '.join(f'{t} ({sc[t]:.0%})' for t in new_types)}",
                "Typed sinks (Elasticsearch mappings, columnar stores, metric extractors) reject or coerce values whose type changed. "
                + (
                    "int to float is usually a harmless widening."
                    if numeric_only
                    else "This usually breaks parsing or indexing for the affected records."
                ),
                {"baseline_types": {k: round(v, 4) for k, v in sb.items()}, "current_types": {k: round(v, 4) for k, v in sc.items()}},
            )
        )

    fb, fc = b.ts_format_shares(), c.ts_format_shares()
    if fb and fc:
        new_fmts = [f for f, s in fc.items() if s >= cfg.ts_new_share and fb.get(f, 0.0) < cfg.type_base_max]
        if new_fmts:
            out.append(
                Finding(
                    "timestamp_format_change",
                    "high",
                    sname,
                    name,
                    f"{name}: timestamp format {', '.join(new_fmts)} appeared (baseline: {', '.join(fb)})",
                    "Date parsers configured for the old format fail or fall back to ingest time, "
                    "which reorders events and breaks time-window queries.",
                    {
                        "baseline_formats": {k: round(v, 4) for k, v in fb.items()},
                        "current_formats": {k: round(v, 4) for k, v in fc.items()},
                    },
                )
            )

    cb, cc = b.cardinality(), c.cardinality()
    nb, nc = max(b.non_null(), 1), max(c.non_null(), 1)
    spiked = False
    if cc >= cfg.card_min and cc >= cfg.card_factor * max(cb, 1) and (cc / nc) >= cfg.card_ratio_factor * (cb / nb):
        spiked = True
        out.append(
            Finding(
                "cardinality_spike",
                "high" if cc >= 1000 else "medium",
                sname,
                name,
                f"{name}: about {_fmt_n(cb)} distinct values before, about {_fmt_n(cc)} now ({cc / max(cb, 1):.0f}x)",
                "A field that used to have few values now looks unbounded. If it is used as a metric label or index key, "
                "this is the classic high-cardinality explosion that inflates series counts, memory and cost.",
                {
                    "baseline": round(cb),
                    "current": round(cc),
                    "baseline_per_record": round(cb / nb, 4),
                    "current_per_record": round(cc / nc, 4),
                },
            )
        )

    if not spiked and b.is_enum():
        base_vals = {redact_value(name, v) for v in b.values}
        threshold = max(cfg.min_count, cfg.enum_new_min_share * c.non_null())
        new_vals = {}
        for v, n in c.values.items():
            rv = redact_value(name, v)
            if rv not in base_vals and n >= threshold:
                new_vals[rv] = new_vals.get(rv, 0) + n
        if new_vals:
            shown = sorted(new_vals.items(), key=lambda kv: -kv[1])[:10]
            out.append(
                Finding(
                    "enum_new_values",
                    "medium",
                    sname,
                    name,
                    f"{name}: new value(s) {', '.join(repr(v) for v, _ in shown)} (baseline had {len(base_vals)} values)",
                    "Code and dashboards that switch on a fixed set of values (log level, region, status class) "
                    "may drop or misfile the new ones.",
                    {"new_values": dict(shown), "baseline_values": sorted(base_vals)[:ENUM_MAX]},
                )
            )

    if b.numeric and c.numeric and b.numeric.count >= cfg.min_records and c.numeric.count >= cfg.min_records:
        qb, qc = b.numeric.quantiles(), c.numeric.quantiles()
        mb, mc = qb["p50"], qc["p50"]
        iqr = (qb["p75"] - qb["p25"]) or 0.0
        scale = max(iqr, 0.05 * abs(mb), 1e-9)
        shift = abs(mc - mb) / scale
        rel = abs(mc - mb) / max(abs(mb), 1e-9)
        tail = None
        if qb["p99"] and qb["p99"] > 0 and qc["p99"] is not None:
            tail = qc["p99"] / qb["p99"]
        median_moved = shift >= cfg.shift_iqr and rel >= cfg.shift_rel
        tail_moved = tail is not None and (tail >= cfg.tail_factor or (tail > 0 and tail <= 1 / cfg.tail_factor))
        if median_moved or tail_moved:
            out.append(
                Finding(
                    "numeric_range_shift",
                    "medium",
                    sname,
                    name,
                    f"{name}: median {_fmt_n(mb)} -> {_fmt_n(mc)}, p99 {_fmt_n(qb['p99'])} -> {_fmt_n(qc['p99'])}",
                    "The distribution moved well outside its usual spread. Check units (ms vs s), a changed default, or a real regression; "
                    "fixed alert thresholds and histogram buckets may no longer fit.",
                    {
                        "baseline": {k: v for k, v in qb.items()},
                        "current": {k: v for k, v in qc.items()},
                        "median_shift_iqr": round(shift, 2),
                        "p99_ratio": None if tail is None else round(tail, 3),
                    },
                )
            )


def _compare_templates(bs: StreamStats, cs: StreamStats, cfg: DiffConfig, out: list[Finding]) -> None:
    if not cs.message_field or not cs.drain.clusters:
        return
    base = [c.tokens for c in bs.drain.clusters] if bs.message_field == cs.message_field else []
    total = max(cs.drain.total, 1)
    threshold = max(cfg.min_count, cfg.template_min_share * total)
    for c in cs.drain.templates():
        if c.count < threshold:
            break
        if any(templates_match(c.tokens, t) for t in base):
            continue
        share = c.count / total
        out.append(
            Finding(
                "new_template",
                "medium" if share >= 0.05 else "low",
                cs.format,
                cs.message_field,
                f"new message template ({share:.1%} of messages): {redact_text(c.template)[:160]}",
                "A message shape that never appeared in the baseline. New error paths, new retries and new code show up here first; "
                "log-based alerts keyed on old wording will not see it.",
                {"template": redact_text(c.template), "count": c.count, "share": round(share, 4), "example": redact_text(c.example)},
            )
        )


def compare(baseline: Schema, current: Schema, cfg: DiffConfig | None = None) -> list[Finding]:
    cfg = cfg or DiffConfig()
    out: list[Finding] = []
    for sname in sorted(set(baseline.streams) | set(current.streams)):
        bs, cs = baseline.streams.get(sname), current.streams.get(sname)
        if bs is None or bs.records < cfg.min_records:
            if cs is not None and cs.records >= cfg.min_records and bs is None:
                out.append(
                    Finding(
                        "format_change",
                        "medium",
                        sname,
                        None,
                        f"format {sname} appeared ({cs.records:,} records)",
                        "Lines in a new format are reaching this source; parsers set up for the old format will mis-parse them.",
                        {"current_records": cs.records},
                    )
                )
            continue
        if cs is None or cs.records < cfg.min_records:
            if cs is None:
                out.append(
                    Finding(
                        "format_change",
                        "medium",
                        sname,
                        None,
                        f"format {sname} disappeared (baseline {bs.records:,} records)",
                        "A format that used to be present is gone; a component may have stopped logging or switched format.",
                        {"baseline_records": bs.records},
                    )
                )
            continue
        for name in sorted(set(bs.fields) | set(cs.fields)):
            b, c = bs.fields.get(name), cs.fields.get(name)
            if b is None:
                pc = c.present / cs.records
                if pc >= cfg.new_field_min_presence and c.present >= cfg.min_count:
                    out.append(
                        Finding(
                            "new_field",
                            "medium" if pc >= 0.5 else "low",
                            sname,
                            name,
                            f"{name}: new field, present in {pc:.0%} of records ({c.type_label()})",
                            "Not a break by itself, but strict schemas drop it, dynamic mappings may guess its type from the first value, "
                            "and it may carry data nobody reviewed.",
                            {"current_presence": round(pc, 4), "type": c.type_label()},
                        )
                    )
                continue
            if c is None:
                pb = b.present / bs.records
                if b.present >= cfg.min_count and pb * cs.records >= 10:
                    out.append(
                        Finding(
                            "missing_field",
                            "high" if pb >= 0.9 else "medium",
                            sname,
                            name,
                            f"{name}: present in {pb:.0%} of baseline records, absent now",
                            "Anything that filters, groups or alerts on this field now sees nothing. Usually a rename, a removed "
                            "middleware, or a logger config change.",
                            {"baseline_presence": round(pb, 4)},
                        )
                    )
                continue
            _compare_field(name, b, c, bs, cs, cfg, out)
        _compare_templates(bs, cs, cfg, out)
    out.sort(key=lambda f: (-SEV_RANK[f.severity], KINDS.index(f.kind), f.stream, f.field or ""))
    return out


def worst(findings: list[Finding]) -> str | None:
    if not findings:
        return None
    return max(findings, key=lambda f: SEV_RANK[f.severity]).severity


def should_fail(findings: list[Finding], fail_on: str | None) -> bool:
    if not fail_on or fail_on == "never":
        return False
    return any(SEV_RANK[f.severity] >= SEV_RANK[fail_on] for f in findings)
