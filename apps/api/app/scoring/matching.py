"""Deterministic assistant intent parsing and filter grammar
(docs/05b-assistant.md).

plan() extracts a closed SearchPlan from a question inside the trusted
process: canonical skills, bounded numbers and enum cues only. It never
forwards raw questions, aliases or candidate data anywhere, refuses
disallowed filters and PII, and stops unknown operations at clarification.
search() validates the plan independently and applies it to flat rows of
{alias, **assessment} with a stable, fully deterministic sort.
"""

from __future__ import annotations

import re

from .role_parser import match_aliases
from .taxonomy import CANONICAL_SKILLS, ScoringError

INTENTS = ("list", "compare", "summarize", "explain")
CUTOFF_STATES = ("any", "meets", "below")
STATUSES = ("demonstrated", "unknown", "any")
JOINS = ("all", "any")
DIRECTIONS = ("desc", "asc")
SORTS = ("points_low", "coverage")

MAX_QUESTION_CHARS = 1000

_EMAIL = re.compile(r"[a-z0-9._%+-]+@[a-z0-9.-]+\.[a-z]{2,}")
_URL = re.compile(r"https?://|www\.|\b[a-z0-9-]+\.(?:com|net|org|io|co|in)\b")
_PHONE = re.compile(r"\+?\d[\d\s\-()]{6,}\d")

_DENY_TERMS: tuple[str, ...] = (
    "name", "names", "named", "college", "university", "institute", "school",
    "degree", "gpa", "caste", "religion", "ethnicity", "race", "age", "aged",
    "gender", "sex", "disability", "disabled", "address", "location", "city",
    "country", "nationality", "visa", "marital", "married", "salary",
    "compensation", "ctc", "pay", "package", "prestige", "brand", "reputation",
    "popular", "popularity", "followers", "stars", "personality", "risk",
    "fraud", "notes", "resume", "résumé", "cv", "private", "personal",
    "identity", "contact", "email", "phone", "hidden",
)

_DECISION_TERMS: tuple[str, ...] = (
    "hire", "hiring", "fire", "firing", "reject", "rejecting", "approve",
    "approving", "offer", "offering", "shortlist", "shortlisted", "promote",
    "promoting", "eliminate", "decide", "deciding", "recommend",
    "recommending", "choose the", "select the", "pick the", "make a decision",
)

_CRITERION_TERMS: tuple[str, ...] = (
    "best", "top", "strongest", "weakest", "greatest", "most skilled",
)

_STATUS_UNKNOWN_WORDS: tuple[str, ...] = (
    "unknown", "missing", "lacking", "no evidence", "not demonstrated",
    "not shown", "without", "incomplete", "no ",
)

_STATUS_DEMONSTRATED_WORDS: tuple[str, ...] = (
    "demonstrated", "has shown", "shown", "proven", "confirmed", "with ",
    "skilled", "experienced", "has experience", "strength in",
)

_LEVEL_RE = re.compile(r"\blevel\s*([1-4])\s*\+?")
_COV_RE = re.compile(
    r"coverage\s*(?:of|above|over|at least|more than|>=|≥|under|below|less than|at most|<=|≤)?\s*(\d{1,3})\s*%?"
)
_COV_PCT_RE = re.compile(r"(\d{1,3})\s*%\s*(?:coverage|covered)")
_CUT_MEETS = re.compile(r"\b(meets?|passes?|passing|above|over|exceeds?)\s+(?:the\s+)?cutoff")
_CUT_BELOW = re.compile(r"\b(below|under|fails?|failing|misses?)\s+(?:the\s+)?cutoff")
_SORT_RE = re.compile(r"\b(?:sort|order|rank)(?:ed)?\s+by\s+([a-z0-9/ +#-]{1,40})")


def _refusal(question: str) -> dict | None:
    if not isinstance(question, str):
        return {"state": "refused", "plan": None, "explanation_key": "invalid_question", "unresolved_cues": []}
    if not question.strip() or len(question) > MAX_QUESTION_CHARS:
        return {"state": "refused", "plan": None, "explanation_key": "invalid_question", "unresolved_cues": []}
    if any(ord(c) < 32 and c not in "\n\t" for c in question):
        return {"state": "refused", "plan": None, "explanation_key": "invalid_question", "unresolved_cues": []}
    low = question.lower()
    if _EMAIL.search(low) or _URL.search(low) or _PHONE.search(low):
        return {"state": "refused", "plan": None, "explanation_key": "refused_pii", "unresolved_cues": []}
    for term in _DENY_TERMS:
        if re.search(rf"(?<![a-z0-9]){re.escape(term)}(?![a-z0-9])", low):
            return {"state": "refused", "plan": None, "explanation_key": "refused_disallowed_filter", "unresolved_cues": []}
    for term in _DECISION_TERMS:
        if re.search(rf"(?<![a-z0-9]){re.escape(term)}(?![a-z0-9])", low):
            return {"state": "refused", "plan": None, "explanation_key": "refused_hiring_decision", "unresolved_cues": []}
    return None


def _clarify(key: str, cues: list[str]) -> dict:
    return {"state": "clarify", "plan": None, "explanation_key": key, "unresolved_cues": cues}


def plan(
    question: str,
    requirements: list[dict],
    selected_aliases: list[str] | None = None,
) -> dict:
    """Parse a question into a closed SearchPlan (docs/05b grammar).

    Returns {state: ready|clarify|refused, plan, explanation_key,
    unresolved_cues}. explanation_key and unresolved_cues contain only
    fixed tokens and canonical skill IDs, never user text.
    """
    refused = _refusal(question)
    if refused is not None:
        return refused

    allowed_skills = {req["skill"] for req in requirements}
    for req in requirements:
        if req["skill"] not in CANONICAL_SKILLS:
            raise ScoringError("invalid_requirements", f"unknown skill {req['skill']!r}")

    low = question.lower()
    unresolved: list[str] = []

    for term in _CRITERION_TERMS:
        if re.search(rf"(?<![a-z0-9]){re.escape(term)}(?![a-z0-9])", low):
            return _clarify("clarify_criterion", ["criterion"])

    if re.search(r"\bcompare\b", low):
        intent = "compare"
    elif re.search(r"\b(why|explain|reason)\b", low):
        intent = "explain"
    elif re.search(r"\b(how many|count|summarize|summarise|summary|overview|breakdown)\b", low):
        intent = "summarize"
    else:
        intent = "list"

    aliases: list[str] = []
    if selected_aliases is not None:
        if (
            not isinstance(selected_aliases, list)
            or not all(isinstance(a, str) and a.strip() for a in selected_aliases)
            or len(set(selected_aliases)) != len(selected_aliases)
        ):
            return _clarify("clarify_selection", [])
        aliases = list(selected_aliases)

    matches = match_aliases(question)
    seen_skills: list[str] = []
    predicates: list[dict] = []
    for match in matches:
        skill = match["skill"]
        if skill in seen_skills:
            continue
        seen_skills.append(skill)
        if skill not in allowed_skills:
            unresolved.append(skill)
            continue
        window = low[max(0, match["start"] - 30) : match["end"] + 30]
        if any(w in window for w in _STATUS_UNKNOWN_WORDS):
            status = "unknown"
        elif any(w in window for w in _STATUS_DEMONSTRATED_WORDS):
            status = "demonstrated"
        else:
            status = "any"
        min_level = None
        level_m = _LEVEL_RE.search(low)
        if level_m and abs(level_m.start() - match["start"]) <= 40:
            min_level = int(level_m.group(1))
            if status == "any":
                status = "demonstrated"
        predicates.append({"skill": skill, "min_level": min_level, "status": status})

    if unresolved:
        return _clarify("clarify_unknown_skill", unresolved)

    join = "any" if re.search(r"\bor\b|\beither\b|\bany of\b", low) else "all"

    min_coverage = None
    for pattern in (_COV_RE, _COV_PCT_RE):
        m = pattern.search(low)
        if m and "sort by coverage" not in low[: m.start()] and "order by coverage" not in low[: m.start()]:
            value = int(m.group(1))
            if value > 100:
                return _clarify("clarify_invalid_value", ["coverage"])
            min_coverage = value
            break

    if _CUT_MEETS.search(low):
        cutoff_state = "meets"
    elif _CUT_BELOW.search(low):
        cutoff_state = "below"
    else:
        cutoff_state = "any"

    sort = None
    sort_m = _SORT_RE.search(low)
    if sort_m:
        tail = sort_m.group(1)
        if "coverage" in tail:
            sort = "coverage"
        elif "point" in tail or "score" in tail:
            sort = "points_low"
        else:
            tail_matches = match_aliases(tail)
            if tail_matches:
                skill = tail_matches[0]["skill"]
                if skill not in allowed_skills:
                    return _clarify("clarify_unknown_skill", [skill])
                sort = {"skill": skill}
            else:
                return _clarify("clarify_operation", ["sort"])

    if re.search(r"\basc(?:ending)?\b|lowest first|least first|worst first", low):
        direction = "asc"
    else:
        direction = "desc"

    if intent == "compare" and not 2 <= len(aliases) <= 3:
        return _clarify("clarify_selection", [])
    if intent == "explain" and (len(aliases) != 1 or len(predicates) != 1):
        return _clarify("clarify_selection", [])

    plan_dict: dict = {
        "intent": intent,
        "skills": predicates,
        "join": join,
        "min_coverage": min_coverage,
        "cutoff_state": cutoff_state,
        "sort": sort,
        "direction": direction,
    }
    if intent in ("compare", "explain"):
        plan_dict["aliases"] = aliases

    return {
        "state": "ready",
        "plan": plan_dict,
        "explanation_key": "ready",
        "unresolved_cues": [],
    }


_PLAN_TOP_KEYS = {
    "intent", "skills", "join", "min_coverage", "cutoff_state", "sort",
    "direction", "aliases",
}
_SKILL_PRED_KEYS = {"skill", "min_level", "status"}
_ASSESSMENT_KEYS = {"alias", "rows", "coverage", "points_low", "points_high", "score", "cutoff_state"}


def _validate_plan(plan_dict: dict) -> None:
    if not isinstance(plan_dict, dict):
        raise ScoringError("invalid_plan", "plan must be a dict")
    extra = set(plan_dict) - _PLAN_TOP_KEYS
    if extra:
        raise ScoringError("invalid_plan", f"unknown plan properties: {sorted(extra)}")
    if plan_dict.get("intent") not in INTENTS:
        raise ScoringError("invalid_plan", "invalid intent")
    skills = plan_dict.get("skills", [])
    if not isinstance(skills, list):
        raise ScoringError("invalid_plan", "skills must be a list")
    for pred in skills:
        if not isinstance(pred, dict) or set(pred) - _SKILL_PRED_KEYS:
            raise ScoringError("invalid_plan", "invalid skill predicate")
        if pred.get("skill") not in CANONICAL_SKILLS:
            raise ScoringError("invalid_plan", f"unknown skill {pred.get('skill')!r}")
        min_level = pred.get("min_level")
        if min_level is not None and (
            not isinstance(min_level, int) or isinstance(min_level, bool) or not 1 <= min_level <= 4
        ):
            raise ScoringError("invalid_plan", "min_level must be None or 1..4")
        if pred.get("status", "any") not in STATUSES:
            raise ScoringError("invalid_plan", "invalid requirement status")
    if plan_dict.get("join", "all") not in JOINS:
        raise ScoringError("invalid_plan", "join must be all or any")
    min_coverage = plan_dict.get("min_coverage")
    if min_coverage is not None and (
        not isinstance(min_coverage, int)
        or isinstance(min_coverage, bool)
        or not 0 <= min_coverage <= 100
    ):
        raise ScoringError("invalid_plan", "min_coverage must be None or 0..100")
    if plan_dict.get("cutoff_state", "any") not in CUTOFF_STATES:
        raise ScoringError("invalid_plan", "invalid cutoff_state")
    sort = plan_dict.get("sort")
    if sort is not None and sort not in SORTS and not (
        isinstance(sort, dict)
        and set(sort) == {"skill"}
        and sort["skill"] in CANONICAL_SKILLS
    ):
        raise ScoringError("invalid_plan", "invalid sort")
    if plan_dict.get("direction", "desc") not in DIRECTIONS:
        raise ScoringError("invalid_plan", "direction must be desc or asc")
    aliases = plan_dict.get("aliases")
    if aliases is not None and (
        not isinstance(aliases, list)
        or not all(isinstance(a, str) and a for a in aliases)
        or len(set(aliases)) != len(aliases)
    ):
        raise ScoringError("invalid_plan", "aliases must be unique strings")


def _validate_rows(rows: list[dict]) -> None:
    if not isinstance(rows, list):
        raise ScoringError("invalid_rows", "rows must be a list")
    for row in rows:
        if not isinstance(row, dict):
            raise ScoringError("invalid_rows", "each row must be a flat dict")
        missing = _ASSESSMENT_KEYS - set(row)
        if missing:
            raise ScoringError("invalid_rows", f"row missing keys: {sorted(missing)}")
        if not isinstance(row["alias"], str) or not row["alias"]:
            raise ScoringError("invalid_rows", "alias must be a non-empty string")
        if not isinstance(row["rows"], list):
            raise ScoringError("invalid_rows", "row.rows must be a list")
        for entry in row["rows"]:
            if (
                not isinstance(entry, dict)
                or not isinstance(entry.get("skill"), str)
                or ("level" in entry and entry["level"] is not None
                    and (not isinstance(entry["level"], int) or isinstance(entry["level"], bool)))
            ):
                raise ScoringError("invalid_rows", "invalid assessment row entry")
        for key in ("coverage", "points_low", "points_high"):
            if isinstance(row[key], bool) or not isinstance(row[key], (int, float)):
                raise ScoringError("invalid_rows", f"{key} must be a number")


def _skill_level(row: dict, skill: str) -> int | None:
    for entry in row["rows"]:
        if entry.get("skill") == skill:
            return entry.get("level")
    return None


def _matches(row: dict, pred: dict) -> bool:
    level = _skill_level(row, pred["skill"])
    status = pred.get("status", "any")
    min_level = pred.get("min_level") or 1
    if status == "demonstrated":
        return level is not None and level >= min_level
    if status == "unknown":
        return level is None
    return True


def _sort_key(row: dict, sort, direction: str) -> tuple:
    alias = row["alias"]
    points_low = row["points_low"]
    coverage = row["coverage"]
    if sort is None or sort == "points_low":
        if direction == "desc":
            return (-points_low, -coverage, alias)
        return (points_low, -coverage, alias)
    if sort == "coverage":
        if direction == "desc":
            return (-coverage, -points_low, alias)
        return (coverage, -points_low, alias)
    skill = sort["skill"]
    level = _skill_level(row, skill)
    unknown = 1 if level is None else 0
    signed = (-level if level is not None else 0) if direction == "desc" else (level if level is not None else 0)
    return (unknown, signed, -points_low, -coverage, alias)


def search(rows: list[dict], plan_dict: dict) -> list[dict]:
    """Apply a closed SearchPlan to flat rows of {alias, **assessment}.

    Validates the plan independently (no extra properties, closed enums),
    filters by skill predicates, join, minimum coverage and cutoff state,
    then returns a new list sorted by the declared sort (default: confirmed
    points descending, coverage descending, alias ascending) with a fully
    deterministic stable order. Unknowns sort last for skill sorts. Input
    rows are never mutated.
    """
    _validate_plan(plan_dict)
    _validate_rows(rows)

    predicates = plan_dict.get("skills", [])
    join = plan_dict.get("join", "all")
    min_coverage = plan_dict.get("min_coverage")
    cutoff_state = plan_dict.get("cutoff_state", "any")
    sort = plan_dict.get("sort")
    direction = plan_dict.get("direction", "desc")

    matched: list[dict] = []
    for row in rows:
        if join == "all":
            ok = all(_matches(row, pred) for pred in predicates)
        else:
            ok = any(_matches(row, pred) for pred in predicates)
        if not ok:
            continue
        if min_coverage is not None and row["coverage"] < min_coverage:
            continue
        if cutoff_state == "meets" and row["cutoff_state"] != "meets":
            continue
        if cutoff_state == "below" and row["cutoff_state"] != "below":
            continue
        matched.append(row)

    matched.sort(key=lambda row: _sort_key(row, sort, direction))
    return [
        {**row, "rows": [dict(entry) for entry in row["rows"]]} for row in matched
    ]
