"""Command line: infer, diff, templates, generate, eval, synth.

Exit codes: 0 ok, 1 drift at or above ``--fail-on``, 2 usage or input error.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import __version__, evaluate, report, synth
from .diff import SEVERITIES, DiffConfig, compare, should_fail
from .generate import json_schema, logstash_snippet, mapping_markdown, vector_snippet
from .report_html import render_html
from .schema import load

EXIT_OK, EXIT_DRIFT, EXIT_ERROR = 0, 1, 2


def _write(text: str, out: str | None) -> None:
    if not out or out == "-":
        sys.stdout.write(text if text.endswith("\n") else text + "\n")
        return
    p = Path(out).expanduser()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text if text.endswith("\n") else text + "\n", encoding="utf-8", newline="\n")
    print(f"wrote {p}", file=sys.stderr)


def _common(p: argparse.ArgumentParser) -> None:
    p.add_argument("--format", "-f", choices=["text", "json", "md", "html"], default="text", help="output format (default text)")
    p.add_argument("--out", "-o", help="write to this file instead of stdout")
    p.add_argument("--max-lines", type=int, help="read at most this many lines per file")
    p.add_argument("--max-fields", type=int, default=500, help="cap on distinct fields kept per format stream (default 500)")


def cmd_infer(a: argparse.Namespace) -> int:
    schema = load(a.paths, max_lines=a.max_lines, max_fields=a.max_fields)
    if a.save:
        schema.save(a.save)
        print(f"saved schema state to {a.save}", file=sys.stderr)
    payload = report.infer_payload(schema)
    if a.format == "json":
        _write(report.to_json(payload), a.out)
    elif a.format == "md":
        _write(report.infer_md(payload), a.out)
    elif a.format == "html":
        _write(render_html(report.html_payload(schema, title="Log schema: " + ", ".join(Path(p).name for p in a.paths))), a.out)
    else:
        _write(report.infer_text(payload), a.out)
    return EXIT_OK


def cmd_diff(a: argparse.Namespace) -> int:
    base = load([a.baseline], max_lines=a.max_lines, max_fields=a.max_fields)
    cur = load([a.current], max_lines=a.max_lines, max_fields=a.max_fields)
    findings = compare(base, cur, DiffConfig(min_records=a.min_records))
    payload = report.diff_payload(base, cur, findings)
    if a.format == "json":
        _write(report.to_json(payload), a.out)
    elif a.format == "md":
        _write(report.diff_md(payload), a.out)
    elif a.format == "html":
        _write(render_html(report.html_payload(cur, baseline=base, findings=findings, title="Log schema drift")), a.out)
    else:
        _write(report.diff_text(payload), a.out)
    return EXIT_DRIFT if should_fail(findings, a.fail_on) else EXIT_OK


def cmd_templates(a: argparse.Namespace) -> int:
    schema = load(a.paths, max_lines=a.max_lines, max_fields=a.max_fields)
    payload = report.infer_payload(schema)
    for s, st in zip(payload["streams"], sorted(schema.streams.values(), key=lambda s: -s.records), strict=True):
        s["templates"] = [
            {
                "template": report.redact_text(c.template),
                "count": c.count,
                "share": round(c.count / max(st.drain.total, 1), 4),
                "example": report.redact_text(c.example),
            }
            for c in st.drain.templates()[: a.top]
        ]
    if a.format == "json":
        _write(
            report.to_json(
                {
                    "streams": [
                        {k: s[k] for k in ("format", "message_field", "template_clusters", "template_overflow", "templates")}
                        for s in payload["streams"]
                    ]
                }
            ),
            a.out,
        )
    elif a.format == "md":
        lines = []
        for s in payload["streams"]:
            if s["templates"]:
                lines += [f"## {s['format']} / `{s['message_field']}`", "", "| count | share | template |", "|---:|---:|---|"]
                lines += [f"| {t['count']:,} | {t['share']:.2%} | `{t['template']}` |" for t in s["templates"]]
                lines.append("")
        _write("\n".join(lines) or "No free-text message field found.", a.out)
    elif a.format == "html":
        _write(render_html(report.html_payload(schema, title="Log templates")), a.out)
    else:
        _write(report.templates_text(payload, top=a.top), a.out)
    return EXIT_OK


def cmd_generate(a: argparse.Namespace) -> int:
    schema = load(a.paths, max_lines=a.max_lines, max_fields=a.max_fields)
    targets = ["jsonschema", "mapping", "vector", "logstash"] if a.target == "all" else [a.target]
    outdir = Path(a.out_dir).expanduser() if a.out_dir else None
    chunks = []
    for name, s in sorted(schema.streams.items(), key=lambda kv: -kv[1].records):
        for t in targets:
            if t == "jsonschema":
                text, ext = json.dumps(json_schema(s), indent=2), "schema.json"
            elif t == "mapping":
                text, ext = mapping_markdown(s), "mapping.md"
            elif t == "vector":
                text, ext = vector_snippet(s), "vector.toml"
            else:
                text, ext = logstash_snippet(s), "logstash.conf"
            if outdir:
                _write(text, str(outdir / f"{name}.{ext}"))
            else:
                chunks.append(f"# ==== {name}: {t} ====\n{text}\n")
    if not outdir:
        _write("\n".join(chunks), None)
    return EXIT_OK


def cmd_eval(a: argparse.Namespace) -> int:
    sizes = tuple(a.hll_sizes) if a.hll_sizes else (100, 1_000, 10_000, 100_000, 1_000_000)
    result = evaluate.run(a.seeds, scenarios_per_seed=a.scenarios, records=a.records, hll_sizes=sizes, template_messages=a.messages)
    if a.format == "json":
        _write(json.dumps(result, indent=2), a.out)
    else:
        _write(evaluate.to_markdown(result), a.out)
    return EXIT_OK


def cmd_synth(a: argparse.Namespace) -> int:
    out = Path(a.out_dir).expanduser()
    out.mkdir(parents=True, exist_ok=True)
    sc = synth.make_scenario(a.seed, fmt="json", n_drifts=0, records=a.records)
    import random

    rng = random.Random(a.seed)
    cur_fields, truth = synth.plant(synth.checkout_spec(), list(synth.DRIFT_KINDS), rng)
    sc.current = cur_fields
    files = {
        "baseline.jsonl": sc.baseline_lines(),
        "current.jsonl": sc.current_lines(),
        "access.log": synth.combined_lines(a.records // 2, a.seed + 10),
        "auth.log": synth.syslog_lines(a.records // 4, a.seed + 11, rfc="5424"),
        "mixed.log": synth.mixed_lines(a.records // 2, a.seed + 12),
    }
    for name, lines in files.items():
        p = out / name
        with open(p, "w", encoding="utf-8", newline="\n") as f:
            for line in lines:
                f.write(line + "\n")
        print(f"wrote {p}", file=sys.stderr)
    (out / "planted.json").write_text(
        json.dumps([{"kind": k, "field": f} for k, f in truth], indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    return EXIT_OK


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="log-schema", description="Log format inference and schema drift detection.")
    p.add_argument("--version", action="version", version=f"log-schema {__version__}")
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("infer", help="infer formats, fields, types and templates")
    s.add_argument("paths", nargs="+", help="log files (plain or .gz) or directories")
    s.add_argument("--save", help="also save the full schema state (JSON) for later diffs")
    _common(s)
    s.set_defaults(func=cmd_infer)

    s = sub.add_parser("diff", help="compare a baseline with a current sample")
    s.add_argument("baseline", help="log file, directory, or a state file from 'infer --save'")
    s.add_argument("current", help="log file, directory, or a state file from 'infer --save'")
    s.add_argument("--fail-on", choices=["never", *SEVERITIES], default="never", help="exit 1 if any finding is at or above this severity")
    s.add_argument("--min-records", type=int, default=30, help="skip streams with fewer records (default 30)")
    _common(s)
    s.set_defaults(func=cmd_diff)

    s = sub.add_parser("templates", help="mine message templates")
    s.add_argument("paths", nargs="+")
    s.add_argument("--top", type=int, default=50)
    _common(s)
    s.set_defaults(func=cmd_templates)

    s = sub.add_parser("generate", help="emit JSON Schema, mapping table, Vector or Logstash snippets")
    s.add_argument("paths", nargs="+", help="log files, directories, or a saved state file")
    s.add_argument("--target", choices=["all", "jsonschema", "mapping", "vector", "logstash"], default="all")
    s.add_argument("--out-dir", help="write one file per stream and target into this directory")
    s.add_argument("--max-lines", type=int)
    s.add_argument("--max-fields", type=int, default=500)
    s.set_defaults(func=cmd_generate)

    s = sub.add_parser("eval", help="run the synthetic evaluation")
    s.add_argument("--seeds", type=int, nargs="+", default=[1, 2, 3])
    s.add_argument("--scenarios", type=int, default=6, help="drift scenarios per seed and format (plus one clean)")
    s.add_argument("--records", type=int, default=4000, help="records per side per scenario")
    s.add_argument("--messages", type=int, default=20000, help="messages per template-mining run")
    s.add_argument("--hll-sizes", type=int, nargs="+")
    s.add_argument("--format", "-f", choices=["md", "json"], default="md")
    s.add_argument("--out", "-o")
    s.set_defaults(func=cmd_eval)

    s = sub.add_parser("synth", help="write synthetic example logs (documentation IPs, example.com domains)")
    s.add_argument("--out-dir", default="examples")
    s.add_argument("--seed", type=int, default=7)
    s.add_argument("--records", type=int, default=2000)
    s.set_defaults(func=cmd_synth)
    return p


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[union-attr]
        except (AttributeError, ValueError):
            pass
    parser = build_parser()
    a = parser.parse_args(argv)
    try:
        return a.func(a)
    except (FileNotFoundError, IsADirectoryError, PermissionError, ValueError) as e:
        print(f"log-schema: error: {e}", file=sys.stderr)
        return EXIT_ERROR
    except BrokenPipeError:
        return EXIT_OK


if __name__ == "__main__":
    raise SystemExit(main())
