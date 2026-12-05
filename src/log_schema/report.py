"""Text, Markdown and JSON renderers, and the payload shared with the HTML report."""

from __future__ import annotations

import json

from .diff import SEVERITIES, Finding
from .generate import json_schema, mapping_rows, vector_snippet
from .redact import redact_text, redact_value
from .schema import FieldStats, Schema, StreamStats


def _num(x: float | None) -> str:
    if x is None:
        return "n/a"
    if x == int(x) and abs(x) < 1e15:
        return f"{int(x):,}"
    return f"{x:,.4g}"


def field_summary(name: str, f: FieldStats, stream: StreamStats) -> dict:
    d = {
        "field": name,
        "type": f.type_label(),
        "presence": round(f.present / stream.records, 4) if stream.records else 0.0,
        "cardinality": round(f.cardinality()),
        "cardinality_exact": f.hll.exact,
        "examples": [redact_value(name, e) for e in f.examples],
    }
    shares = f.ts_format_shares()
    if shares:
        d["timestamp_formats"] = {k: round(v, 4) for k, v in shares.items()}
    if f.numeric and f.numeric.count:
        q = f.numeric.quantiles()
        d["numeric"] = {
            "count": f.numeric.count,
            "min": f.numeric.min,
            "max": f.numeric.max,
            "mean": round(f.numeric.mean, 6),
            **{k: v for k, v in q.items()},
        }
    if f.is_enum():
        d["enum_values"] = {redact_value(name, k): v for k, v in sorted(f.values.items(), key=lambda kv: -kv[1])}
    shares_t = f.type_shares()
    if len(shares_t) > 1:
        d["type_shares"] = {k: round(v, 4) for k, v in shares_t.items()}
    return d


def stream_summary(s: StreamStats, top_templates: int = 15) -> dict:
    return {
        "format": s.format,
        "records": s.records,
        "fields_overflow": s.fields_overflow,
        "message_field": s.message_field,
        "fields": [field_summary(n, f, s) for n, f in sorted(s.fields.items())],
        "templates": [
            {
                "template": redact_text(c.template),
                "count": c.count,
                "share": round(c.count / max(s.drain.total, 1), 4),
                "example": redact_text(c.example),
            }
            for c in s.drain.templates()[:top_templates]
        ],
        "template_clusters": len(s.drain.clusters),
        "template_overflow": s.drain.overflow,
    }


def infer_payload(schema: Schema) -> dict:
    return {
        "lines": schema.lines,
        "blank": schema.blank,
        "truncated": schema.stats.get("truncated", 0),
        "sources": schema.sources,
        "streams": [stream_summary(s) for s in sorted(schema.streams.values(), key=lambda s: -s.records)],
    }


def diff_payload(baseline: Schema, current: Schema, findings: list[Finding]) -> dict:
    counts = {s: 0 for s in SEVERITIES}
    for f in findings:
        counts[f.severity] += 1
    return {
        "baseline": infer_payload(baseline),
        "current": infer_payload(current),
        "findings": [f.to_dict() for f in findings],
        "counts": counts,
    }


# ---- text --------------------------------------------------------------------


def _source_lines(sources: list[dict]) -> list[str]:
    out = []
    for src in sources:
        mix = ", ".join(f"{k} {v:,}" for k, v in src.get("by_format", {}).items())
        flag = "  MIXED" if src.get("mixed") else ""
        out.append(f"  {src['path']}: {src['format']} (confidence {src['confidence']:.0%}), {src['lines']:,} lines [{mix}]{flag}")
    return out


def infer_text(payload: dict, max_examples: int = 1) -> str:
    out = [f"log-schema infer: {payload['lines']:,} lines ({payload['blank']:,} blank, {payload['truncated']:,} truncated)", "", "Sources:"]
    out += _source_lines(payload["sources"])
    for s in payload["streams"]:
        out += [
            "",
            f"Stream {s['format']}: {s['records']:,} records, {len(s['fields'])} fields"
            + (f" (+{s['fields_overflow']:,} values in fields over the cap)" if s["fields_overflow"] else ""),
        ]
        w = max([len(f["field"]) for f in s["fields"]] + [5])
        out.append(f"  {'field'.ljust(w)}  {'type':<18} {'present':>8} {'distinct':>9}  detail")
        for f in s["fields"]:
            detail = ""
            if "timestamp_formats" in f:
                detail = "format " + ", ".join(f["timestamp_formats"])
            elif "numeric" in f:
                n = f["numeric"]
                detail = f"min {_num(n['min'])}  p50 {_num(n['p50'])}  p95 {_num(n['p95'])}  max {_num(n['max'])}"
            elif "enum_values" in f:
                detail = "values " + ", ".join(list(f["enum_values"])[:6])
            elif f["examples"][:max_examples]:
                detail = "e.g. " + f["examples"][0][:60]
            card = f"{f['cardinality']:,}" + ("" if f["cardinality_exact"] else "~")
            out.append(f"  {f['field'].ljust(w)}  {f['type']:<18} {f['presence']:>8.1%} {card:>9}  {detail}")
        if s["templates"]:
            out.append(f"  templates on '{s['message_field']}' ({s['template_clusters']} clusters):")
            for t in s["templates"][:8]:
                out.append(f"    {t['count']:>7,}  {t['template'][:110]}")
    return "\n".join(out)


def diff_text(payload: dict) -> str:
    c = payload["counts"]
    out = [
        f"log-schema diff: {len(payload['findings'])} finding(s): {c['high']} high, {c['medium']} medium, {c['low']} low",
        "",
        "Baseline:",
    ]
    out += _source_lines(payload["baseline"]["sources"])
    out.append("Current:")
    out += _source_lines(payload["current"]["sources"])
    out.append("")
    if not payload["findings"]:
        out.append("No drift found.")
    for f in payload["findings"]:
        out.append(f"[{f['severity'].upper():<6}] {f['kind']:<24} {f['stream']}: {f['message']}")
        out.append(f"         why: {f['why']}")
    return "\n".join(out)


def templates_text(payload: dict, top: int = 50) -> str:
    out = []
    for s in payload["streams"]:
        if not s["templates"]:
            continue
        out.append(f"{s['format']} / {s['message_field']}: {s['template_clusters']} templates")
        for t in s["templates"][:top]:
            out.append(f"  {t['count']:>8,} {t['share']:>7.2%}  {t['template']}")
        out.append("")
    return "\n".join(out).rstrip() or "No free-text message field found."


# ---- markdown ----------------------------------------------------------------


def _md_escape(s: str) -> str:
    return s.replace("|", "\\|").replace("\n", " ")


def infer_md(payload: dict) -> str:
    out = [
        "# Log schema",
        "",
        f"{payload['lines']:,} lines read.",
        "",
        "| source | format | confidence | lines | mix |",
        "|---|---|---:|---:|---|",
    ]
    for src in payload["sources"]:
        mix = ", ".join(f"{k} {v:,}" for k, v in src["by_format"].items())
        out.append(f"| `{_md_escape(src['path'])}` | {src['format']} | {src['confidence']:.0%} | {src['lines']:,} | {mix} |")
    for s in payload["streams"]:
        out += [
            "",
            f"## {s['format']} ({s['records']:,} records)",
            "",
            "| field | type | presence | distinct | detail |",
            "|---|---|---:|---:|---|",
        ]
        for f in s["fields"]:
            if "numeric" in f:
                n = f["numeric"]
                detail = f"p50 {_num(n['p50'])}, p95 {_num(n['p95'])}, max {_num(n['max'])}"
            elif "timestamp_formats" in f:
                detail = ", ".join(f"`{k}`" for k in f["timestamp_formats"])
            elif "enum_values" in f:
                detail = ", ".join(f"`{_md_escape(v)}`" for v in list(f["enum_values"])[:8])
            else:
                detail = ", ".join(f"`{_md_escape(e[:40])}`" for e in f["examples"][:2])
            out.append(f"| `{f['field']}` | {f['type']} | {f['presence']:.1%} | {f['cardinality']:,} | {detail} |")
        if s["templates"]:
            out += ["", f"Top templates on `{s['message_field']}`:", "", "| count | share | template |", "|---:|---:|---|"]
            for t in s["templates"][:10]:
                out.append(f"| {t['count']:,} | {t['share']:.1%} | `{_md_escape(t['template'])}` |")
    return "\n".join(out) + "\n"


def diff_md(payload: dict) -> str:
    c = payload["counts"]
    out = [
        "# Log schema drift",
        "",
        f"**{len(payload['findings'])} findings**: {c['high']} high, {c['medium']} medium, {c['low']} low.",
        "",
    ]
    if payload["findings"]:
        out += ["| severity | kind | stream | field | finding |", "|---|---|---|---|---|"]
        for f in payload["findings"]:
            out.append(f"| {f['severity']} | {f['kind']} | {f['stream']} | `{f['field'] or ''}` | {_md_escape(f['message'])} |")
        out += ["", "## Why each one matters", ""]
        for f in payload["findings"]:
            out.append(f"- **{f['kind']}** `{f['field'] or f['stream']}`: {f['why']}")
    else:
        out.append("No drift found.")
    return "\n".join(out) + "\n"


def to_json(payload: dict) -> str:
    return json.dumps(payload, indent=2, default=str) + "\n"


def html_payload(
    schema: Schema, baseline: Schema | None = None, findings: list[Finding] | None = None, title: str = "Log schema report"
) -> dict:
    cur = infer_payload(schema)
    base = infer_payload(baseline) if baseline is not None else None
    if base:
        bmap = {(s["format"], f["field"]): f for s in base["streams"] for f in s["fields"]}
        for s in cur["streams"]:
            for f in s["fields"]:
                bf = bmap.get((s["format"], f["field"]))
                f["base_presence"] = None if bf is None else bf["presence"]
                f["base_cardinality"] = None if bf is None else bf["cardinality"]
                f["base_type"] = None if bf is None else bf["type"]
        missing = []
        cur_keys = {(s["format"], f["field"]) for s in cur["streams"] for f in s["fields"]}
        for key, bf in bmap.items():
            if key not in cur_keys:
                missing.append({"stream": key[0], **bf})
        cur["missing_fields"] = missing
        new_t = {(f["stream"], f["details"].get("template")) for f in (x.to_dict() for x in findings or []) if f["kind"] == "new_template"}
        for s in cur["streams"]:
            for t in s["templates"]:
                t["new"] = (s["format"], t["template"]) in new_t
    configs = {}
    for name, s in schema.streams.items():
        configs[name] = {
            "json_schema": json.dumps(json_schema(s), indent=2),
            "vector": vector_snippet(s),
            "mapping": mapping_rows(s),
        }
    counts = {sev: 0 for sev in SEVERITIES}
    for f in findings or []:
        counts[f.severity] += 1
    return {
        "title": title,
        "mode": "diff" if baseline is not None else "infer",
        "current": cur,
        "baseline": base,
        "findings": [f.to_dict() for f in findings or []],
        "counts": counts,
        "configs": configs,
    }
