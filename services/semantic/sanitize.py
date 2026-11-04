"""Sanitize glossary/catalog text before embedding or LLM context."""

from __future__ import annotations

import re

_PATTERNS = [
    re.compile(r"ignore\s+previous", re.I),
    re.compile(r"system\s*:", re.I),
    re.compile(r"you\s+are\s+now", re.I),
    re.compile(r"<\|.*?\|>"),
]


def sanitize(text: str) -> str:
    out = text or ""
    for pat in _PATTERNS:
        out = pat.sub("[filtered]", out)
    return out.strip()
