"""Proposed count extraction from competitive-programming screenshots.

Counts are candidate-only proposals parsed from OCR text. The caller
presents them for confirmation; a screenshot is never treated as account
verification. Only LeetCode and CodeChef have a counts stream.
"""

import re

from .intake_links import normalize_display_text

COUNT_PLATFORMS = frozenset({"leetcode", "codechef"})
_PLATFORM_TOKENS = ("leetcode", "codechef", "codeforces")

_NUMBER_RE = re.compile(r"(?P<num>\d[\d,]*(?:\.\d+)?)(?P<suffix>[kKmM])?")
_LABEL_WINDOW = 160
_RATING_GUARD_RE = re.compile(r"\b(?:max|peak|highest|best|global)\b")

_LABELS: dict[str, dict[str, re.Pattern[str]]] = {
    "leetcode": {
        "easy": re.compile(r"\beasy\b"),
        "medium": re.compile(r"\bmedium\b"),
        "hard": re.compile(r"\bhard\b"),
        "solved": re.compile(r"\b(?:total\s+solved|problems?\s+solved|solved)\b"),
        "rating": re.compile(r"\b(?:contest\s+rating|rating)\b"),
    },
    "codechef": {
        "solved": re.compile(
            r"\b(?:total\s+problems\s+solved|problems?\s+solved|fully\s+solved|solved)\b"
        ),
        "rating": re.compile(
            r"\b(?:codechef\s+rating|current\s+rating|contest\s+rating|rating)\b"
        ),
    },
}
_KEY_ORDER = ("easy", "medium", "hard", "solved", "rating")


def detect_platforms(text: str) -> list[str]:
    toks = set(re.findall(r"[a-z0-9]+", normalize_display_text(text).lower()))
    return [platform for platform in _PLATFORM_TOKENS if platform in toks]


def _parse_number(raw: str, suffix: str | None) -> int | None:
    num = raw.replace(",", "")
    if suffix:
        try:
            base = float(num)
        except ValueError:
            return None
        value = round(base * (1000 if suffix.lower() == "k" else 1_000_000))
    else:
        if "." in num:
            return None
        try:
            value = int(num)
        except ValueError:
            return None
    return value if value >= 0 else None


def _first_number(after_label: str) -> int | None:
    match = _NUMBER_RE.search(after_label)
    if match is None:
        return None
    if after_label[: match.start()].count("\n") > 1:
        return None
    return _parse_number(match["num"], match["suffix"])


def parse_proposed_counts(text: str, platform: str) -> dict[str, int] | None:
    if platform not in COUNT_PLATFORMS:
        return None
    normalized = normalize_display_text(text).lower()
    counts: dict[str, int] = {}
    for key, label_re in _LABELS[platform].items():
        for match in label_re.finditer(normalized):
            if key == "rating" and _RATING_GUARD_RE.search(
                normalized[max(0, match.start() - 16) : match.start()]
            ):
                continue
            value = _first_number(normalized[match.end() : match.end() + _LABEL_WINDOW])
            if value is not None:
                counts[key] = value
                break
    if not counts:
        return None
    return {key: counts[key] for key in _KEY_ORDER if key in counts}
