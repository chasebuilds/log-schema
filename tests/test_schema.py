import gzip
import json

from log_schema.schema import Schema, flatten, infer_lines, is_state_file, load


def test_flatten_nested_and_arrays():
    assert flatten({"a": {"b": {"c": 1}}, "d": [1, 2], "e": {}}) == [("a.b.c", 1), ("d", [1, 2]), ("e", {})]


def test_infer_json_types_and_enum(json_lines):
    s = infer_lines(json_lines).streams["json"]
    f = s.fields
    assert f["ts"].type_label() == "timestamp"
    assert f["level"].type_label() == "enum"
    assert f["http.status"].type_label() == "int"
    assert f["latency_ms"].type_label() == "float"
    assert f["client.ip"].type_label() == "ip"
    assert f["request_id"].type_label() == "uuid"
    assert f["cache.hit"].type_label() == "bool"
    assert f["user_id"].type_label() == "string"
    assert 0.85 < s.presence("user_id") < 0.97
    assert abs(f["request_id"].cardinality() - 1500) / 1500 < 0.05
    assert f["http.route"].cardinality() == 40
    q = f["latency_ms"].numeric.quantiles()
    assert q["p5"] < q["p50"] < q["p95"]
    assert s.message_field == "msg" and len(s.drain.clusters) <= 14


def test_infer_logfmt_detects_numbers_from_text(logfmt_lines):
    f = infer_lines(logfmt_lines).streams["logfmt"].fields
    assert f["http.status"].type_label() == "int"
    assert f["latency_ms"].type_label() == "float"
    assert f["retry"].type_label() == "bool"


def test_examples_are_redacted_in_saved_state(json_lines):
    d = infer_lines(json_lines).to_dict()["streams"]["json"]["fields"]
    assert all(e == "<redacted>" for e in d["http.headers.authorization"]["examples"])
    assert all("example.com" not in e for e in d["user.email"]["examples"])


def test_state_round_trip(tmp_path, json_lines):
    s = infer_lines(json_lines)
    p = tmp_path / "state dir" / "base.json"
    s.save(p)
    assert is_state_file(p)
    s2 = load([p])
    a, b = s.streams["json"], s2.streams["json"]
    assert a.records == b.records and set(a.fields) == set(b.fields)
    for name in a.fields:
        assert a.fields[name].type_label() == b.fields[name].type_label()
        assert round(a.fields[name].cardinality()) == round(b.fields[name].cardinality())
    assert len(a.drain.clusters) == len(b.drain.clusters)


def test_gzip_directory_and_unicode_paths(tmp_path, json_lines):
    d = tmp_path / "logs déjà"
    d.mkdir()
    with gzip.open(d / "a.log.gz", "wt", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(json_lines[:500]) + "\n")
    (d / "b.log").write_text("\r\n".join(json_lines[500:800]) + "\r\n", encoding="utf-8")
    (d / ".hidden").write_text("ignored", encoding="utf-8")
    s = load([d])
    assert s.streams["json"].records == 800
    assert [src["format"] for src in s.sources] == ["json", "json"]


def test_long_lines_are_cut_and_counted(tmp_path):
    p = tmp_path / "long.log"
    p.write_bytes(b"level=info msg=" + b"x" * 200_000 + b"\nlevel=warn msg=short\n")
    s = load([p])
    assert s.stats.get("truncated") == 1
    assert sum(st.records for st in s.streams.values()) == 2


def test_field_cap():
    lines = (json.dumps({f"k{i}": i, "n": 1}) for i in range(100))
    s = Schema(max_fields=10)
    s.feed_lines(lines)
    st = s.streams["json"]
    assert len(st.fields) == 10 and st.fields_overflow > 0


def test_max_lines_and_blank_lines():
    s = Schema()
    info = s.feed_lines(["", '{"a":1}', "  ", '{"a":2}', '{"a":3}'], max_lines=4)
    assert info["lines"] == 4 and s.blank == 2 and s.streams["json"].records == 2


def test_mixed_file_marks_sources():
    from log_schema.synth import mixed_lines

    s = infer_lines(mixed_lines(600, 9))
    assert s.sources[0]["mixed"] is True
    assert {"json", "text", "syslog3164"} <= set(s.streams)
