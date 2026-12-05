"""Redaction of likely secrets and PII in values the tool prints or saves.

Applied to example values, enum values, message templates and template
examples before they leave the process (reports and saved schema files).
Two rules:

* **By field name.** Fields whose last path segment looks like a credential
  (password, token, secret, api_key, authorization, cookie, ...) have every
  value replaced with ``<redacted>``.
* **By pattern.** Emails, bearer tokens, JWTs, AWS access key ids, common
  vendor key prefixes, ``key=value`` pairs with secret-looking keys, long hex
  strings (40+ chars) and card-like digit runs that pass the Luhn check.

This is a best-effort filter for report output, not a data-loss-prevention
system. Anything not matching a pattern passes through.
"""

from __future__ import annotations

import re

REDACTED = "<redacted>"

_SECRET_NAMES = re.compile(
    r"(pass(word|wd)?|pwd|secret|token|api[_-]?key|apikey|access[_-]?key|private[_-]?key|authorization|auth|cookie|set-cookie|session(_id)?|credential|credentials|signature)$",
    re.I,
)

_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._~+/=-]{8,}"), "Bearer <redacted>"),
    (re.compile(r"\beyJ[A-Za-z0-9_-]{5,}\.[A-Za-z0-9_-]{5,}\.[A-Za-z0-9_-]{5,}"), "<jwt>"),
    (re.compile(r"\b(?:AKIA|ASIA)[A-Z0-9]{16}\b"), "<aws-key-id>"),
    (
        re.compile(r"\b(?:sk|pk|rk)_(?:live|test)_[A-Za-z0-9]{8,}\b|\bgh[pousr]_[A-Za-z0-9]{20,}\b|\bxox[abpr]-[A-Za-z0-9-]{10,}"),
        "<api-key>",
    ),
    (
        re.compile(
            r"(?i)\b(api[_-]?key|apikey|secret|token|password|passwd|pwd|access[_-]?key|private[_-]?key|client[_-]?secret)(\s*[=:]\s*)(\"[^\"]*\"|'[^']*'|[^\s,;&]+)"
        ),
        r"\1\2<redacted>",
    ),
    (re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"), "<email>"),
    (re.compile(r"\b[A-Fa-f0-9]{40,}\b"), "<hex>"),
]
_CARD = re.compile(r"\b(?:\d[ -]?){13,19}\b")


def _luhn_ok(digits: str) -> bool:
    total = 0
    for i, ch in enumerate(reversed(digits)):
        d = int(ch)
        if i % 2 == 1:
            d *= 2
            if d > 9:
                d -= 9
        total += d
    return total % 10 == 0


def _card_sub(m: re.Match[str]) -> str:
    digits = re.sub(r"\D", "", m.group(0))
    return "<card>" if 13 <= len(digits) <= 19 and _luhn_ok(digits) else m.group(0)


def is_secret_field(name: str) -> bool:
    return bool(_SECRET_NAMES.search(name.rsplit(".", 1)[-1]))


def redact_text(text: str) -> str:
    for pat, repl in _PATTERNS:
        text = pat.sub(repl, text)
    return _CARD.sub(_card_sub, text)


def redact_value(field: str, value: object) -> str:
    if value is None:
        return "null"
    if is_secret_field(field):
        return REDACTED
    return redact_text(str(value))
