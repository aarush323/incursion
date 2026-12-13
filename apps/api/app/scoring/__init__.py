"""Scoring, JD extraction, role proposals, assistant intent and filter
grammar (docs/03-scoring.md, docs/05b-assistant.md).

Pure Python 3.12, no external calls. Auth, suppression, model integration
and persistence are handled by the caller.

Exact contract
--------------

extract(jd: str) -> list[dict]
    Parse a JD inside the trust boundary into proposed requirements, in
    canonical skill order. Each row is exactly
    {skill, target, weight, required, locked}: skill is one of the 10
    canonical IDs, target is an evidence-depth level 1-4 or None when the
    JD leaves proficiency unspecified (role author must confirm), weight is
    a positive integer, all weights sum to 100, required is a bool from
    necessity language, locked is always False for parsed drafts. Negated
    items are excluded. Ambiguous language tags (Go, C, R) never become
    skills. Raises ScoringError("invalid_jd") on non-string, oversized or
    control-character input. Raw JD text is never stored or forwarded.

assess(skills: dict, requirements: list[dict], cutoff: float | None = None) -> dict
    skills maps canonical skill -> {level: None|0..4, evidence_ids,
    independent_count, reason} (optional conflict: bool). requirements is a
    frozen role version with weights summing to 100. Returns exactly
    {rows, coverage, points_low, points_high, score, cutoff_state,
    strength}:
    - rows: per requirement {skill, level, target, weight, required,
      points}; points is the weight contribution rounded half-up to one
      decimal or None when unknown (unknown is distinct from level 0).
    - coverage: percentage of requested weight with a known level.
    - points_low / points_high: whole-role range [P, P + 100 - coverage].
    - score: full score only at complete coverage with no open material
      conflict, else None.
    - cutoff_state: unconfigured | meets | below | incomplete.
    - strength: {skill, level, independent_count} for the highest
      demonstrated level >= 2 (ties: independent count desc, canonical ID
      asc) or None.
    Raises ScoringError with codes invalid_requirements, invalid_skills,
    invalid_cutoff.

plan(question: str, requirements: list[dict],
     selected_aliases: list[str] | None = None) -> dict
    Deterministic assistant intent parser. Returns
    {state: ready|clarify|refused, plan, explanation_key,
    unresolved_cues}. The ready plan is a closed SearchPlan:
    {intent: list|compare|summarize|explain,
     skills: [{skill, min_level: None|1..4, status: demonstrated|unknown|any}],
     join: all|any, min_coverage: None|0..100,
     cutoff_state: any|meets|below,
     sort: None|"points_low"|"coverage"|{"skill": canonical},
     direction: desc|asc,
     aliases?: [str] (compare/explain only)}.
    No extra properties. Refuses PII, disallowed filters (name, college,
    compensation, social reach, notes, ...) and hiring decisions; clarifies
    vague criteria, unknown skills, unresolved sorts and missing alias
    selections. Never forwards raw question text or aliases anywhere.

search(rows: list[dict], plan: dict) -> list[dict]
    rows are flat dicts {alias, **assessment}. Validates the plan
    independently (rejects extra properties), filters by skill predicates,
    join, minimum coverage and cutoff state, then returns a new list in
    deterministic stable order: default confirmed points desc, coverage
    desc, alias asc; skill sorts place unknowns last. Input rows are never
    mutated. Raises ScoringError with codes invalid_plan, invalid_rows.

Optional provider-neutral sanitized JD importance adapter
---------------------------------------------------------
sanitized_cues(jd) -> {item_count, items:[{skill, necessity, frequency,
proficiency}]} - canonical enums only, no text.
priorities_from_importance(items) -> list[int] - deterministic cue mapping.
priority_request(items, locale="en") -> dict - strict provider payload.
validate_priority_response(payload, item_count) -> list[int|None] - strict
response validation mapping core/important/supporting/unclear to 5/3/1/None.
"""

from __future__ import annotations

from .anchors import attainment, validate_level
from .importance import (
    decide_priorities,
    priorities_from_importance,
    priority_request,
    sanitized_cues,
    validate_priority_response,
    weights_preview,
)
from .matching import plan, search
from .role_parser import extract, match_aliases, parse_jd
from .score import assess
from .taxonomy import CANONICAL_SKILLS, SKILL_INDEX, ScoringError
from .weights import distribute

__all__ = [
    "CANONICAL_SKILLS",
    "SKILL_INDEX",
    "ScoringError",
    "assess",
    "attainment",
    "decide_priorities",
    "distribute",
    "extract",
    "match_aliases",
    "parse_jd",
    "plan",
    "priorities_from_importance",
    "priority_request",
    "sanitized_cues",
    "search",
    "validate_level",
    "validate_priority_response",
    "weights_preview",
]
