"""Fixed-dictionary skill tagging for document intake."""

import re

from .intake_links import normalize_display_text

SKILL_TOKENS = frozenset({"redis", "python", "sql", "testing", "caching", "graphs", "ml"})

_TOKEN_RE = re.compile(r"[a-z0-9]+")


def extract_skill_tags(text: str) -> list[str]:
    tokens = set(_TOKEN_RE.findall(normalize_display_text(text).lower()))
    return sorted(token for token in tokens if token in SKILL_TOKENS)
