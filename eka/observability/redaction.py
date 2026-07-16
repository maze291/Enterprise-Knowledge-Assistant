"""Redaction for serializable traces and failure reports."""

from __future__ import annotations

import re

SENSITIVE_KEY = re.compile(
    r"(?i)(api[_-]?key|authorization|cookie|credential|password|private[_-]?header|secret|token)"
)
SENSITIVE_VALUE = [
    re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/=-]+"),
    re.compile(r"\bsk-[A-Za-z0-9_-]{12,}\b"),
]


def redact_string(value: str) -> str:
    cleaned = value
    for pattern in SENSITIVE_VALUE:
        cleaned = pattern.sub("[REDACTED]", cleaned)
    return cleaned


def redact(value):
    """Recursively redact secret-shaped keys and values while preserving shape."""
    if isinstance(value, dict):
        return {
            key: ("[REDACTED]" if SENSITIVE_KEY.search(str(key)) else redact(item))
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [redact(item) for item in value]
    if isinstance(value, tuple):
        return [redact(item) for item in value]
    if isinstance(value, str):
        return redact_string(value)
    return value
