"""Local JD parsing into canonical requirement cues (docs/03-scoring.md).

Parses inside the application trust boundary. Never stores or forwards raw
JD text, company names, contacts or any personal data; only canonical skill
IDs, enum cues and character offsets leave this module. Offsets address the
exact unsaved input text.
"""

from __future__ import annotations

import re

from .taxonomy import (
    ALIASES,
    FREQ_OCCASIONAL,
    FREQ_PRIMARY,
    FREQ_RECURRING,
    NECESSITY_PREFERRED,
    NECESSITY_PREFERRED_PHRASES,
    NECESSITY_REQUIRED,
    NECESSITY_REQUIRED_PHRASES,
    NEGATION_PHRASES,
    NEGATION_WORDS,
    PROF_ASSIST,
    PROF_DELIVER,
    PROF_LEAD,
    PROF_OWN,
    SKILL_INDEX,
    ScoringError,
    importance_priority,
)
from .weights import distribute

MAX_JD_CHARS = 100_000

_WORD_CHARS = "0-9a-z\u0900-\u097f"
_SENTENCE = re.compile(r"[^\n.,!?;]+")
_PROTECTED = re.compile(r"\b(Go|Rust)\b|\bC\b|\bR\b")

_ALIAS_PATTERNS: list[tuple[str, str, re.Pattern[str]]] = [
    (
        alias,
        skill,
        re.compile(
            rf"(?<![{_WORD_CHARS}]){re.escape(alias)}(?![{_WORD_CHARS}])",
            re.IGNORECASE,
        ),
    )
    for alias, skill in sorted(ALIASES.items(), key=lambda kv: len(kv[0]), reverse=True)
]

_NEG_WORD = re.compile(
    rf"(?<![{_WORD_CHARS}])(?:{'|'.join(re.escape(w) for w in NEGATION_WORDS)})(?![{_WORD_CHARS}])",
    re.IGNORECASE,
)


def _word_in(haystack: str, word: str) -> bool:
    if " " in word or "-" in word:
        return word in haystack
    return (
        re.search(
            rf"(?<![{_WORD_CHARS}]){re.escape(word)}(?![{_WORD_CHARS}])",
            haystack,
            re.IGNORECASE,
        )
        is not None
    )


def _any_cue(haystack: str, words: tuple[str, ...]) -> bool:
    return any(_word_in(haystack, w) for w in words)


def _find_word(haystack: str, word: str) -> int:
    if " " in word or "-" in word:
        return haystack.find(word)
    m = re.search(
        rf"(?<![{_WORD_CHARS}]){re.escape(word)}(?![{_WORD_CHARS}])",
        haystack,
        re.IGNORECASE,
    )
    return m.start() if m else -1


def match_aliases(text: str) -> list[dict]:
    """Longest-first, non-overlapping alias matches into canonical skills."""
    low = text.lower()
    found: list[tuple[int, int, str, str]] = []
    for alias, skill, pattern in _ALIAS_PATTERNS:
        for m in pattern.finditer(low):
            found.append((m.start(), m.end(), alias, skill))
    found.sort(key=lambda t: (t[0], -(t[1] - t[0])))
    picked: list[dict] = []
    last_end = 0
    for start, end, alias, skill in found:
        if start >= last_end:
            picked.append({"start": start, "end": end, "alias": alias, "skill": skill})
            last_end = end
    return picked


def _sentence_spans(text: str) -> list[tuple[int, int]]:
    return [(m.start(), m.end()) for m in _SENTENCE.finditer(text)]


def _cue_scan(text: str, match: dict) -> dict:
    """Return {negated, necessity, frequency, proficiency} for one match."""
    low = text.lower()
    spans = _sentence_spans(text)
    window = next(
        (s for s in spans if s[0] <= match["start"] < s[1]),
        (match["start"], match["end"]),
    )
    clause = low[window[0] : window[1]]
    before = clause[: match["start"] - window[0]]

    negated = bool(_NEG_WORD.search(before)) or any(p in before for p in NEGATION_PHRASES)

    if _any_cue(clause, NECESSITY_REQUIRED) or any(
        p in clause for p in NECESSITY_REQUIRED_PHRASES
    ):
        necessity = "required"
    elif _any_cue(clause, NECESSITY_PREFERRED) or any(
        p in clause for p in NECESSITY_PREFERRED_PHRASES
    ):
        necessity = "preferred"
    else:
        necessity = "unspecified"

    if _any_cue(clause, FREQ_PRIMARY):
        frequency = "primary"
    elif _any_cue(clause, FREQ_RECURRING):
        frequency = "recurring"
    elif _any_cue(clause, FREQ_OCCASIONAL):
        frequency = "occasional"
    else:
        frequency = "unspecified"

    groups = (
        (PROF_LEAD, "lead"),
        (PROF_OWN, "own"),
        (PROF_DELIVER, "deliver"),
        (PROF_ASSIST, "assist"),
    )
    best_pos: int | None = None
    proficiency: str | None = None
    for words, label in groups:
        positions = (pos for w in words if (pos := _find_word(clause, w)) >= 0)
        position = min(positions, default=-1)
        if position >= 0 and (best_pos is None or position < best_pos):
            best_pos = position
            proficiency = label

    return {
        "negated": negated,
        "necessity": necessity,
        "frequency": frequency,
        "proficiency": proficiency,
    }


def _validate_jd(jd: str) -> None:
    if not isinstance(jd, str):
        raise ScoringError("invalid_jd", "jd must be a string")
    if len(jd) > MAX_JD_CHARS:
        raise ScoringError("invalid_jd", f"jd exceeds {MAX_JD_CHARS} characters")
    if any(ord(c) < 32 and c not in "\n\t\r" for c in jd):
        raise ScoringError("invalid_jd", "jd contains control characters")


_NEC_ORDER = {"required": 2, "preferred": 1, "unspecified": 0}
_FREQ_ORDER = {"primary": 3, "recurring": 2, "occasional": 1, "unspecified": 0}
_PROF_ORDER = {"lead": 4, "own": 3, "deliver": 2, "assist": 1}


def parse_jd(jd: str) -> dict:
    """Parse a JD inside the trust boundary.

    Returns {requirements, clauses, unresolved, items}:
    - requirements: the exact extract() contract rows, canonical order,
      weights summing to 100.
    - clauses: per-alias-match {skill, clause_start, clause_end, alias,
      necessity, frequency, proficiency, negated} with offsets into the
      exact input text (no text copies).
    - unresolved: protected ambiguous terms (Go, C, R, ...) with offsets.
    - items: sanitized per-skill cues {skill, necessity, frequency,
      proficiency} for the role-only inference contract.
    """
    _validate_jd(jd)
    matches = match_aliases(jd)
    spans = _sentence_spans(jd)

    clauses: list[dict] = []
    excluded: set[str] = set()
    for match in matches:
        cues = _cue_scan(jd, match)
        window = next(
            (s for s in spans if s[0] <= match["start"] < s[1]),
            (match["start"], match["end"]),
        )
        if cues["negated"]:
            excluded.add(match["skill"])
        clauses.append(
            {
                "skill": match["skill"],
                "clause_start": window[0],
                "clause_end": window[1],
                "alias": match["alias"],
                "necessity": cues["necessity"],
                "frequency": cues["frequency"],
                "proficiency": cues["proficiency"],
                "negated": cues["negated"],
            }
        )

    aggregated: dict[str, dict] = {}
    for clause in clauses:
        skill = clause["skill"]
        if skill in excluded:
            continue
        cur = aggregated.setdefault(
            skill,
            {
                "required": False,
                "necessity": "unspecified",
                "frequency": "unspecified",
                "proficiency": None,
            },
        )
        if clause["necessity"] == "required":
            cur["required"] = True
        if _NEC_ORDER[clause["necessity"]] > _NEC_ORDER[cur["necessity"]]:
            cur["necessity"] = clause["necessity"]
        if _FREQ_ORDER[clause["frequency"]] > _FREQ_ORDER[cur["frequency"]]:
            cur["frequency"] = clause["frequency"]
        cur_level = _PROF_ORDER.get(cur["proficiency"] or "", 0)
        clause_level = _PROF_ORDER.get(clause["proficiency"] or "", 0)
        if clause_level > cur_level:
            cur["proficiency"] = clause["proficiency"]

    ordered_skills = sorted(aggregated, key=lambda s: SKILL_INDEX[s])
    priorities: list[int] = []
    requirements: list[dict] = []
    for skill in ordered_skills:
        agg = aggregated[skill]
        if agg["required"]:
            agg["necessity"] = "required"
        priorities.append(
            importance_priority(agg["necessity"], agg["frequency"], agg["required"])
        )
        requirements.append(
            {
                "skill": skill,
                "target": _PROF_ORDER.get(agg["proficiency"] or ""),
                "weight": 0,
                "required": agg["required"],
                "locked": False,
            }
        )

    if priorities:
        weights = distribute(priorities, [None] * len(priorities))
        for req, weight in zip(requirements, weights):
            req["weight"] = weight

    unresolved = [
        {"term": m.group(0).lower(), "start": m.start(), "end": m.end()}
        for m in _PROTECTED.finditer(jd)
    ]

    items = [
        {
            "skill": skill,
            "necessity": aggregated[skill]["necessity"],
            "frequency": aggregated[skill]["frequency"],
            "proficiency": aggregated[skill]["proficiency"] or "unspecified",
        }
        for skill in ordered_skills
    ]

    return {
        "requirements": requirements,
        "clauses": clauses,
        "unresolved": unresolved,
        "items": items,
    }


def extract(jd: str) -> list[dict]:
    """Parse a JD into proposed requirements.

    Each row: {skill, target, weight, required, locked} with skill a
    canonical ID, target an evidence-depth level 1-4 or None when the JD
    leaves proficiency unspecified (role author confirms), weights positive
    integers summing to 100, required a bool from necessity language and
    locked always False for parsed drafts. Negated items are excluded.
    Rows are returned in canonical skill order.
    """
    return parse_jd(jd)["requirements"]
