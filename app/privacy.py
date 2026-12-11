"""Active PII and secret redaction utilities applied before logs and memory storage."""

from __future__ import annotations

import re
from typing import Any

# Patterns cover common PII and credential formats without external network dependencies.
_REDACTION_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("EMAIL", re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")),
    ("SSN", re.compile(r"\b\d{3}-\d{2}-\d{4}\b")),
    ("CREDIT_CARD", re.compile(r"\b(?:\d[ -]*?){13,16}\b")),
    (
        "PHONE",
        re.compile(
            r"(?<!\w)(?:\+?\d{1,3}[\s.-]?)?(?:\(\d{3}\)|\d{3})[\s.-]?\d{3}[\s.-]?\d{4}(?!\w)"
        ),
    ),
    ("API_KEY", re.compile(r"\b(?:AIza[0-9A-Za-z_-]{20,}|sk-[A-Za-z0-9]{16,})\b")),
    ("BEARER_TOKEN", re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._~+/=-]{12,}\b")),
)


def redact_text(text: str) -> str:
    """Replaces detected PII and secret tokens with typed placeholders.

    Args:
        text: Arbitrary text destined for logs, traces, or long-term memory.

    Returns:
        Sanitized text with sensitive values replaced (e.g., ``[REDACTED_EMAIL]``).
    """
    sanitized = text
    for label, pattern in _REDACTION_PATTERNS:
        sanitized = pattern.sub(f"[REDACTED_{label}]", sanitized)
    return sanitized


def redact_value(value: Any) -> Any:
    """Recursively redacts sensitive strings inside dicts, lists, and tuples.

    Dictionary keys that indicate credentials (e.g. ``api_key``, ``token``,
    ``password``, ``secret``) have their values replaced unconditionally.
    """
    sensitive_keys = {"api_key", "apikey", "token", "secret", "password", "authorization"}
    if isinstance(value, str):
        return redact_text(value)
    if isinstance(value, dict):
        redacted: dict[str, Any] = {}
        for k, v in value.items():
            if str(k).lower() in sensitive_keys:
                redacted[str(k)] = "[REDACTED_SECRET]"
            else:
                redacted[str(k)] = redact_value(v)
        return redacted
    if isinstance(value, list):
        return [redact_value(item) for item in value]
    if isinstance(value, tuple):
        return tuple(redact_value(item) for item in value)
    return value


def contains_pii_or_secret(text: str) -> list[str]:
    """Returns the list of PII/secret category labels detected in ``text``."""
    return [label for label, pattern in _REDACTION_PATTERNS if pattern.search(text)]
