from log_schema import formats
from log_schema.synth import combined_lines, mixed_lines, syslog_lines, text_lines


def test_each_format():
    assert formats.detect('{"a": 1}')[0] == "json"
    assert formats.detect('<34>1 2026-03-02T08:00:00.000Z host app 12 ID47 [ex@1 a="b c"] hello world') == (
        "syslog5424",
        {
            "version": "1",
            "timestamp": "2026-03-02T08:00:00.000Z",
            "host": "host",
            "app": "app",
            "procid": "12",
            "msgid": "ID47",
            "message": "hello world",
            "facility": "4",
            "severity": "2",
            "sd.ex@1.a": "b c",
        },
    )
    fmt, d = formats.detect("<13>Mar  2 08:00:00 web-1 cron[42]: job ran")
    assert fmt == "syslog3164" and d["pid"] == "42" and d["message"] == "job ran"
    fmt, d = formats.detect('192.0.2.1 - - [02/Mar/2026:08:00:00 +0000] "GET /a HTTP/1.1" 200 12 "-" "curl/8" rt=0.01')
    assert fmt == "combined" and d["request.path"] == "/a" and d["extra"] == "rt=0.01"
    fmt, d = formats.detect('192.0.2.1 - - [02/Mar/2026:08:00:00 +0000] "GET /a HTTP/1.1" 404 -')
    assert fmt == "common" and d["body_bytes_sent"] == "-"
    fmt, d = formats.detect("2026-03-02 08:00:00,123 ERROR [main] boom")
    assert fmt == "text" and d["level"] == "ERROR"
    fmt, d = formats.detect('level=info msg="hello there" n=3')
    assert fmt == "logfmt" and d == {"level": "info", "msg": "hello there", "n": "3"}
    assert formats.detect("just words here")[0] == "unstructured"
    assert formats.detect("x=1 and lots of other words that are not pairs")[0] == "unstructured"


def test_sniff_confidence_on_clean_files():
    for gen, fmt in (
        (combined_lines(300, 1), "combined"),
        (syslog_lines(300, 2), "syslog5424"),
        (syslog_lines(300, 3, rfc="3164"), "syslog3164"),
        (text_lines(300, 4), "text"),
    ):
        got, conf, _ = formats.sniff(list(gen))
        assert got == fmt and conf == 1.0


def test_sniff_mixed():
    fmt, conf, counts = formats.sniff(list(mixed_lines(400, 5)))
    assert fmt == "json" and 0.5 < conf < 0.9 and {"text", "syslog3164"} <= set(counts)


def test_hint_falls_back():
    assert formats.detect("plain text line", hint="json")[0] == "unstructured"
    assert formats.detect('{"a":1}', hint="logfmt")[0] == "json"
