from log_schema.redact import REDACTED, is_secret_field, redact_text, redact_value


def test_patterns():
    s = redact_text("user bob.1@example.com sent Authorization: Bearer abcdefghijklmnop1234 key AKIAABCDEFGHIJKLMNOP")
    assert "example.com" not in s and "abcdefghijklmnop1234" not in s and "AKIA" not in s
    assert "<email>" in s and "Bearer <redacted>" in s


def test_key_value_secrets_and_vendor_keys():
    s = redact_text("password=hunter2 api_key: 'zzz' token=abc sk_test_51abcdefgh ghp_" + "a" * 30)
    assert "hunter2" not in s and "zzz" not in s and "abc " not in s and "sk_test_51" not in s and "ghp_" not in s


def test_jwt_hex_and_card():
    jwt = "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NSJ9.c2lnbmF0dXJlc2ln"
    assert "<jwt>" in redact_text(jwt)
    assert "<hex>" in redact_text("a" * 20 + "0" * 24)
    assert "<card>" in redact_text("card 4111 1111 1111 1111 ok")
    assert "<card>" not in redact_text("order 1234567890123")


def test_field_name_rule():
    assert is_secret_field("http.headers.authorization") and is_secret_field("db_password")
    assert not is_secret_field("author") and not is_secret_field("status")
    assert redact_value("session_id", "abc") == REDACTED
    assert redact_value("status", "ok") == "ok"
