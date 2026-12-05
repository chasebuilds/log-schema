import json
import re

import pytest

from log_schema.cli import main
from log_schema.synth import generate, make_scenario


@pytest.fixture
def pair(tmp_path):
    sc = make_scenario(4, fmt="json", kinds=["missing_field", "enum_new_values", "new_template"], records=1500)
    b, c = tmp_path / "base line.jsonl", tmp_path / "cur.jsonl"
    b.write_text("\n".join(sc.baseline_lines()) + "\n", encoding="utf-8")
    c.write_text("\n".join(sc.current_lines()) + "\n", encoding="utf-8")
    return b, c, sc


def test_infer_all_formats(tmp_path, pair, capsys):
    b, _, _ = pair
    assert main(["infer", str(b)]) == 0
    assert "Stream json" in capsys.readouterr().out
    for fmt in ("json", "md", "html"):
        out = tmp_path / "out" / f"r.{fmt}"
        assert main(["infer", str(b), "--format", fmt, "--out", str(out)]) == 0
        assert out.stat().st_size > 1000
    json.loads((tmp_path / "out" / "r.json").read_text(encoding="utf-8"))


def test_diff_exit_codes_and_state_file(tmp_path, pair, capsys):
    b, c, sc = pair
    assert main(["diff", str(b), str(c)]) == 0
    assert main(["diff", str(b), str(c), "--fail-on", "high"]) == 1
    assert main(["diff", str(b), str(b), "--fail-on", "low"]) == 0
    state = tmp_path / "base.schema.json"
    assert main(["infer", str(b), "--save", str(state), "--out", str(tmp_path / "x.txt")]) == 0
    capsys.readouterr()
    assert main(["diff", str(state), str(c), "--format", "json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    got = {(f["kind"], f["field"]) for f in payload["findings"]}
    assert set(sc.truth) <= got


def test_html_is_self_contained(tmp_path, pair):
    b, c, _ = pair
    out = tmp_path / "drift.html"
    assert main(["diff", str(b), str(c), "--format", "html", "--out", str(out)]) == 0
    html = out.read_text(encoding="utf-8")
    assert not re.search(r"""(src|href)\s*=\s*["']?(https?:)?//""", html)
    assert "@import" not in html and "url(http" not in html
    assert 'data-theme="dark"' in html and "prefers-color-scheme: dark" in html
    assert "</script>" not in html.split('id="data">', 1)[1].split("</script>", 1)[0]


def test_templates_and_generate(tmp_path, pair, capsys):
    b, _, _ = pair
    assert main(["templates", str(b), "--top", "5"]) == 0
    assert "<*>" in capsys.readouterr().out
    outdir = tmp_path / "cfg"
    assert main(["generate", str(b), "--out-dir", str(outdir)]) == 0
    names = sorted(p.name for p in outdir.iterdir())
    assert names == ["json.logstash.conf", "json.mapping.md", "json.schema.json", "json.vector.toml"]
    json.loads((outdir / "json.schema.json").read_text(encoding="utf-8"))


def test_missing_input_is_exit_2(tmp_path, capsys):
    assert main(["infer", str(tmp_path / "nope.log")]) == 2
    assert "error" in capsys.readouterr().err


def test_synth_writes_examples(tmp_path):
    assert main(["synth", "--out-dir", str(tmp_path / "ex"), "--records", "200"]) == 0
    assert (tmp_path / "ex" / "planted.json").exists()
    assert len(json.loads((tmp_path / "ex" / "planted.json").read_text(encoding="utf-8"))) == 9


def test_eval_small(capsys):
    assert (
        main(
            [
                "eval",
                "--seeds",
                "1",
                "--scenarios",
                "3",
                "--records",
                "1500",
                "--messages",
                "2000",
                "--hll-sizes",
                "1000",
                "--format",
                "json",
            ]
        )
        == 0
    )
    r = json.loads(capsys.readouterr().out)
    assert r["drift"]["overall"]["recall"] >= 0.9 and r["drift"]["overall"]["precision"] >= 0.9
    assert r["hll"]["rows"][0]["mean_abs_rel_error"] < 0.05
    assert all(row["grouping_accuracy"] > 0.7 for row in r["templates"]["rows"])


def test_synth_uses_documentation_ips_only():
    ips = set()
    for line in generate(__import__("log_schema.synth", fromlist=["checkout_spec"]).checkout_spec(), "json", 500, 1):
        ips.update(re.findall(r"\b\d{1,3}(?:\.\d{1,3}){3}\b", line))
        for v6 in re.findall(r"\b[0-9a-f]{1,4}:[0-9a-f:]+\b", line):
            if "::" in v6:
                assert v6.startswith("2001:db8:")
    assert ips and all(ip.startswith(("192.0.2.", "198.51.100.", "203.0.113.")) for ip in ips)
