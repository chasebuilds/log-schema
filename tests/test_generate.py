import json

from log_schema.generate import STARTING_POINT, json_schema, logstash_snippet, mapping_rows, vector_snippet
from log_schema.schema import infer_lines
from log_schema.synth import combined_lines, syslog_lines


def test_json_schema_nests_and_types(json_lines):
    st = infer_lines(json_lines).streams["json"]
    js = json_schema(st)
    assert js["$schema"].endswith("2020-12/schema")
    props = js["properties"]
    assert props["http"]["type"] == "object"
    assert props["http"]["properties"]["status"]["type"] == "integer"
    assert props["latency_ms"]["type"] == "number"
    assert props["ts"]["format"] == "date-time"
    assert props["request_id"]["format"] == "uuid"
    assert set(props["level"]["enum"]) == {"info", "warn", "error", "debug"}
    assert "ts" in js["required"] and "user_id" not in js["required"]
    json.dumps(js)


def test_mapping_notes(json_lines):
    rows = {r["field"]: r for r in mapping_rows(infer_lines(json_lines).streams["json"])}
    assert rows["ts"]["index_type"] == "date"
    assert rows["client.ip"]["index_type"] == "ip"
    assert "credential" in rows["http.headers.authorization"]["notes"]
    assert "high cardinality" in rows["request_id"]["notes"] or rows["request_id"]["type"] == "uuid"


def test_snippets_are_labelled_starting_points(logfmt_lines):
    s = infer_lines(logfmt_lines).streams["logfmt"]
    v, ls = vector_snippet(s), logstash_snippet(s)
    assert STARTING_POINT in v and STARTING_POINT in ls
    assert "parse_logfmt!" in v and "to_int(.http.status)" in v.replace('"', "")
    assert "kv {" in ls and '"[http][status]" => "integer"' in ls


def test_access_and_syslog_snippets():
    s = infer_lines(combined_lines(200, 1)).streams["combined"]
    assert "COMBINEDAPACHELOG" in logstash_snippet(s) and 'format: "combined"' in vector_snippet(s)
    s = infer_lines(syslog_lines(200, 2)).streams["syslog5424"]
    assert "parse_syslog!" in vector_snippet(s)


def test_unstructured_template_regex_compiles():
    import re

    lines = [f"worker {i % 7} reached checkpoint {i}" for i in range(200)]
    s = infer_lines(lines).streams["unstructured"]
    snippet = vector_snippet(s)
    rx = [line.split("r'", 1)[1].rsplit("')", 1)[0] for line in snippet.splitlines() if line.startswith("parsed, err")]
    assert rx and re.match(rx[0], "worker 3 reached checkpoint 99")
