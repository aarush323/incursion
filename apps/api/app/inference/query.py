"""Validated employer assistant planning and qualifier binding.

Two LangGraph flows share the closed OpenRouter transport:

* ``query_graph`` binds mixed evidence qualifiers to already-parsed clauses.
* ``query_plan_graph`` lets the configured model interpret natural-language
  hiring queries into a validated SearchPlan over a sanitized cue packet.

Deterministic planning runs first. Protected attributes, disallowed filters
and hiring-decision verbs are refused locally, and ambiguous requests clarify
without a model call. No raw question text, aliases, applicant rows or PII are
ever sent to inference; a model plan must preserve every trusted skill and
constraint. Provider failures return the deterministic plan with an explicit
inference state rather than inventing or silently substituting one.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.runtime import Runtime

from ..scoring.matching import (
    INTENTS,
    plan as deterministic_plan,
    search,
)
from ..scoring.role_parser import match_aliases
from ..scoring.taxonomy import CANONICAL_SKILLS, ScoringError
from .client import OpenRouterClient, _strict_json

SYSTEM = """Bind evidence qualifiers to the listed skills for a read-only search.
Each clause contains recognized skill codes and evidence qualifiers in reading order.
A qualifier applies to its own clause. A following bare skill may continue a list with
the same qualifier. Never move a qualifier across an explicit different qualifier.
Unknown means no disclosed evidence. It does not mean an assessed failure.
Return exactly one status per skill in input order. If a binding is ambiguous, use
clarify. Never infer missing facts, suggest a person, or change the search order."""

SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["statuses"],
    "properties": {
        "statuses": {
            "type": "array",
            "items": {"enum": ["demonstrated", "unknown", "clarify"]},
        }
    },
}
QUALIFIER = re.compile(
    r"\b(?:(?P<unknown>unknown|missing|not demonstrated|without|no evidence|incomplete)"
    r"|demonstrated|confirmed|proven|shown)\b",
    re.IGNORECASE,
)


def clause_tokens(question: str) -> list[list[str]]:
    """Drop all text except fixed dictionary matches before constructing a run."""
    tokens = []
    for part in re.split(r"\b(?:and|or|but)\b|[,;]", question, flags=re.IGNORECASE):
        found = [(m["start"], m["skill"]) for m in match_aliases(part)]
        found.extend(
            (m.start(), "unknown" if m["unknown"] else "demonstrated")
            for m in QUALIFIER.finditer(part)
        )
        if found:
            tokens.append([token for _, token in sorted(found)])
    return tokens


@dataclass
class QueryRun:
    clauses: list[list[str]]
    client: OpenRouterClient
    statuses: list[str] | None = None
    response: dict | None = None
    source: str = "unresolved"


class QueryState(TypedDict):
    phase: Literal["start", "verify", "stop"]


async def interpret(state: QueryState, runtime: Runtime[QueryRun]) -> QueryState:
    run = runtime.context
    allowed = {*CANONICAL_SKILLS, "demonstrated", "unknown"}
    if not run.clauses or any(t not in allowed for c in run.clauses for t in c):
        return {"phase": "stop"}
    unavailable = run.client._unavailable()
    if unavailable:
        run.source = unavailable
        return {"phase": "stop"}
    _, content = await run.client._chat(
        SYSTEM, {"clauses": run.clauses}, schema_name="search_binding_v1", schema=SCHEMA
    )
    if content is None:
        return {"phase": "stop"}
    run.response = _strict_json(content)
    return {"phase": "verify"}


def verify(state: QueryState, runtime: Runtime[QueryRun]) -> QueryState:
    run = runtime.context
    result, run.response = run.response, None
    if not result or set(result) != {"statuses"}:
        return {"phase": "stop"}
    statuses = result["statuses"]
    expected = []
    active = None
    for clause in run.clauses:
        cues = {t for t in clause if t not in CANONICAL_SKILLS}
        if len(cues) > 1:
            return {"phase": "stop"}
        if cues:
            active = next(iter(cues))
        expected.extend(active for t in clause if t in CANONICAL_SKILLS)
    if isinstance(statuses, list) and len(statuses) == len(expected):
        if "clarify" in statuses and all(
            s in ("unknown", "demonstrated", "clarify") for s in statuses
        ):
            run.source = "model"
        elif None not in expected and statuses == expected:
            run.statuses = statuses
            run.source = "model"
    return {"phase": "stop"}


def _build():
    graph = StateGraph(QueryState, context_schema=QueryRun)
    graph.add_edge(START, "interpret")
    graph.add_node(interpret)
    graph.add_conditional_edges(
        "interpret", lambda state: state["phase"], {"verify": "verify", "stop": END}
    )
    graph.add_node(verify)
    graph.add_edge("verify", END)
    return graph.compile(name="search_qualifiers")


query_graph = _build()


async def bind_statuses(
    clauses: list[list[str]], requested: bool
) -> tuple[str, list[str] | None]:
    if not requested:
        return "local", None
    async with OpenRouterClient(timeout=35) as client:
        run = QueryRun(clauses, client)
        await query_graph.ainvoke({"phase": "start"}, context=run)
    return run.source, run.statuses


PLAN_VERSION = "search-plan-v1"
PLAN_KEYS = frozenset(
    {
        "purpose",
        "version",
        "intent",
        "skills",
        "join",
        "min_coverage",
        "cutoff_state",
        "sort",
        "direction",
    }
)
PLAN_SYSTEM = """Interpret one employer hiring search from the sanitized cues into a closed SearchPlan JSON object.
Use only the supplied cue fields: canonical skill codes, qualifier clauses, comparator enums, bounded numeric coverage and level cues, and the locale. Never add, remove, rename or reorder a skill. Never drop a user constraint or add a new one.
Keep the listed skills in the same order. Each skill predicate must contain exactly skill, min_level (integer 1-4 or null) and status (demonstrated, unknown or any). Follow the qualifier clauses for status; unknown means no disclosed evidence, not an assessed failure.
Use only the listed comparator enums for intent, join, cutoff_state, sort and direction. Choose min_coverage only from coverage_bounds, and choose sort only from sort_cues. Empty cues mean the neutral default: list, join all, no coverage bound, cutoff any, no sort, direction desc.
Return exactly purpose, version, intent, skills, join, min_coverage, cutoff_state, sort and direction with no extra keys or commentary."""
PLAN_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": [
        "purpose",
        "version",
        "intent",
        "skills",
        "join",
        "min_coverage",
        "cutoff_state",
        "sort",
        "direction",
    ],
    "properties": {
        "purpose": {"const": "query_plan"},
        "version": {"const": PLAN_VERSION},
        "intent": {"enum": list(INTENTS)},
        "skills": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["skill", "min_level", "status"],
                "properties": {
                    "skill": {"enum": list(CANONICAL_SKILLS)},
                    "min_level": {"type": ["integer", "null"]},
                    "status": {"enum": ["demonstrated", "unknown", "any"]},
                },
            },
        },
        "join": {"enum": ["all", "any"]},
        "min_coverage": {"type": ["integer", "null"]},
        "cutoff_state": {"enum": ["any", "meets", "below"]},
        "sort": {
            "anyOf": [
                {"enum": ["points_low", "coverage"]},
                {
                    "type": "object",
                    "additionalProperties": False,
                    "required": ["skill"],
                    "properties": {"skill": {"enum": list(CANONICAL_SKILLS)}},
                },
                {"type": "null"},
            ]
        },
        "direction": {"enum": ["desc", "asc"]},
    },
}

_PERCENT_RE = re.compile(r"(?<![0-9])(\d{1,3})\s*(?:%|percent\b|per\s+cent\b)", re.I)
_COVERAGE_NUMBER_RE = re.compile(r"\bcoverage\b[^0-9]{0,30}(\d{1,3})(?![0-9])", re.I)
_LEVEL_RE = re.compile(r"\blevel\s*([1-4])\s*\+?", re.I)
_CUTOFF_CONTEXT_RE = re.compile(r"\b(?:cut[\s-]?off|threshold|bar)\b", re.I)
_CUTOFF_MEETS_RE = re.compile(
    r"\b(?:meets?|pass(?:es|ing)?|clears?|above|over|exceeds?|at\s+or\s+above)\b",
    re.I,
)
_CUTOFF_BELOW_RE = re.compile(
    r"\b(?:below|under|fails?|failing|misses?|does\s+not\s+meet|doesn't\s+meet)\b",
    re.I,
)
_SORT_COVERAGE_RE = re.compile(
    r"\b(?:highest|lowest|most|least)\s+coverage\b"
    r"|\b(?:sort|order|rank)(?:ed)?\s+by\s+coverage\b"
    r"|\bcoverage\s+first\b",
    re.I,
)
_SORT_POINTS_RE = re.compile(
    r"\b(?:highest|lowest|most|least)\s+(?:points?|scores?)\b"
    r"|\b(?:sort|order|rank)(?:ed)?\s+by\s+(?:points?|scores?)\b",
    re.I,
)


def _intent_cues(low: str) -> list[str]:
    if re.search(r"\bcompare\b", low):
        return ["compare"]
    if re.search(r"\b(why|explain|reason)\b", low):
        return ["explain"]
    if re.search(
        r"\b(how many|count|summarize|summarise|summary|overview|breakdown)\b", low
    ):
        return ["summarize"]
    return ["list"]


def _sort_token(value: object) -> str | None:
    if value == "coverage":
        return "coverage"
    if value == "points_low":
        return "points"
    if isinstance(value, dict) and set(value) == {"skill"}:
        skill = value["skill"]
        if skill in CANONICAL_SKILLS:
            return skill
    return None


def _sort_from_cue(token: str) -> dict | str | None:
    if token == "coverage":
        return "coverage"
    if token == "points":
        return "points_low"
    if token in CANONICAL_SKILLS:
        return {"skill": token}
    return None


def _clause_statuses(clauses: list[list[str]]) -> dict[str, str]:
    occurrences: dict[str, list[str | None]] = {}
    active: str | None = None
    for clause in clauses:
        for token in clause:
            if token in ("demonstrated", "unknown"):
                active = token
            elif token in CANONICAL_SKILLS:
                occurrences.setdefault(token, []).append(active)
    statuses: dict[str, str] = {}
    for skill, values in occurrences.items():
        if values and all(value is not None for value in values) and len(set(values)) == 1:
            statuses[skill] = values[0]  # type: ignore[assignment]
    return statuses


def _expected_statuses(
    deterministic: dict, clauses: list[list[str]]
) -> dict[str, str]:
    clause_statuses = _clause_statuses(clauses)
    expected: dict[str, str] = {}
    for entry in deterministic["plan"]["skills"]:
        skill = entry["skill"]
        expected[skill] = clause_statuses.get(skill, entry["status"])
    return expected


def query_cues(
    question: str,
    requirements: list[dict],
    deterministic: dict,
    *,
    locale: str | None = None,
) -> dict:
    """Build the closed, sanitized model input from trusted local cues only."""
    low = question.lower()
    plan = deterministic["plan"]
    mentioned = [entry["skill"] for entry in plan["skills"]]
    mentioned_set = set(mentioned)
    clauses = [
        [
            token
            for token in clause
            if token in mentioned_set or token in ("demonstrated", "unknown")
        ]
        for clause in clause_tokens(question)
    ]
    clauses = [clause for clause in clauses if clause]

    bounds: set[int] = set()
    for pattern in (_PERCENT_RE, _COVERAGE_NUMBER_RE):
        for match in pattern.finditer(low):
            value = int(match.group(1))
            if 0 <= value <= 100:
                bounds.add(value)
    if plan["min_coverage"] is not None:
        bounds.add(plan["min_coverage"])

    levels = {int(match.group(1)) for match in _LEVEL_RE.finditer(low)}
    for entry in plan["skills"]:
        if entry["min_level"] is not None:
            levels.add(entry["min_level"])

    cutoff_cues: set[str] = set()
    if plan["cutoff_state"] in ("meets", "below"):
        cutoff_cues.add(plan["cutoff_state"])
    if _CUTOFF_CONTEXT_RE.search(low):
        if _CUTOFF_MEETS_RE.search(low):
            cutoff_cues.add("meets")
        if _CUTOFF_BELOW_RE.search(low):
            cutoff_cues.add("below")

    baseline_sort = _sort_token(plan["sort"])
    if baseline_sort is not None:
        sort_cues = [baseline_sort]
    else:
        sort_cues = []
        if _SORT_COVERAGE_RE.search(low):
            sort_cues.append("coverage")
        if _SORT_POINTS_RE.search(low):
            sort_cues.append("points")

    if locale is None:
        locale = "hi" if re.search(r"[\u0900-\u097f]", question) else "en"
    expected = _expected_statuses(deterministic, clauses)
    return {
        "purpose": "query_plan",
        "version": PLAN_VERSION,
        "locale": locale if locale in ("en", "hi") else "en",
        "mentioned_skills": mentioned,
        "qualifiers": clauses,
        "status_cues": [
            {"skill": entry["skill"], "status": expected[entry["skill"]]}
            for entry in plan["skills"]
        ],
        "intent_cues": _intent_cues(low),
        "join_cues": [plan["join"]],
        "coverage_bounds": sorted(bounds),
        "level_cues": sorted(levels),
        "cutoff_cues": sorted(cutoff_cues),
        "sort_cues": sort_cues,
        "direction_cues": [plan["direction"]],
    }


def validate_query_plan(payload: object, deterministic: dict, cues: dict) -> dict:
    """Accept only a closed SearchPlan over the same trusted tokens and facts."""
    if not isinstance(payload, dict) or set(payload) != PLAN_KEYS:
        raise ValueError("invalid plan keys")
    if payload["purpose"] != "query_plan" or payload["version"] != PLAN_VERSION:
        raise ValueError("invalid plan envelope")
    skills = payload["skills"]
    if not isinstance(skills, list):
        raise ValueError("invalid skills")
    for entry in skills:
        if not isinstance(entry, dict) or set(entry) != {
            "skill",
            "min_level",
            "status",
        }:
            raise ValueError("invalid skill predicate")
    candidate = {
        "intent": payload["intent"],
        "skills": skills,
        "join": payload["join"],
        "min_coverage": payload["min_coverage"],
        "cutoff_state": payload["cutoff_state"],
        "sort": payload["sort"],
        "direction": payload["direction"],
    }
    try:
        search([], candidate)
    except ScoringError as error:
        raise ValueError("invalid search plan") from error

    baseline = deterministic["plan"]
    if candidate["intent"] != baseline["intent"]:
        raise ValueError("intent changed")
    expected_skills = baseline["skills"]
    if len(skills) != len(expected_skills):
        raise ValueError("skill set changed")
    expected_statuses = _expected_statuses(deterministic, cues["qualifiers"])
    level_cues = cues["level_cues"]
    for actual, expected in zip(skills, expected_skills, strict=True):
        if actual["skill"] != expected["skill"]:
            raise ValueError("skill changed")
        if actual["status"] != expected_statuses[actual["skill"]]:
            raise ValueError("status changed")
        if expected["min_level"] is not None:
            if actual["min_level"] != expected["min_level"]:
                raise ValueError("level changed")
        elif len(level_cues) == 1:
            if actual["min_level"] not in (None, level_cues[0]):
                raise ValueError("novel level")
        elif actual["min_level"] is not None:
            raise ValueError("novel level")
        if actual["min_level"] is not None and actual["status"] != "demonstrated":
            raise ValueError("level requires demonstrated status")

    if candidate["join"] != baseline["join"]:
        raise ValueError("join changed")
    bounds = cues["coverage_bounds"]
    if baseline["min_coverage"] is not None:
        if candidate["min_coverage"] != baseline["min_coverage"]:
            raise ValueError("coverage changed")
    elif bounds:
        if candidate["min_coverage"] not in bounds:
            raise ValueError("coverage outside cues")
    elif candidate["min_coverage"] is not None:
        raise ValueError("novel coverage")

    cutoff_cues = cues["cutoff_cues"]
    if baseline["cutoff_state"] != "any":
        if candidate["cutoff_state"] != baseline["cutoff_state"]:
            raise ValueError("cutoff changed")
    elif cutoff_cues:
        if candidate["cutoff_state"] not in cutoff_cues:
            raise ValueError("cutoff outside cues")
    elif candidate["cutoff_state"] != "any":
        raise ValueError("novel cutoff")

    sort_cues = cues["sort_cues"]
    if baseline["sort"] is not None:
        if candidate["sort"] != baseline["sort"]:
            raise ValueError("sort changed")
    elif sort_cues:
        allowed_sorts = [_sort_from_cue(token) for token in sort_cues]
        if candidate["sort"] not in allowed_sorts:
            raise ValueError("sort outside cues")
    elif candidate["sort"] is not None:
        raise ValueError("novel sort")

    if candidate["direction"] != baseline["direction"]:
        raise ValueError("direction changed")

    if candidate["intent"] in ("compare", "explain"):
        candidate["aliases"] = list(baseline.get("aliases", []))
    try:
        search([], candidate)
    except ScoringError as error:
        raise ValueError("invalid search plan") from error
    return candidate


@dataclass
class QueryPlanRun:
    deterministic: dict
    cues: dict
    client: OpenRouterClient
    proposed: dict | None = None
    result: dict | None = None


class PlanState(TypedDict):
    phase: Literal["start", "verify", "stop"]


async def interpret_plan(
    state: PlanState, runtime: Runtime[QueryPlanRun]
) -> PlanState:
    run = runtime.context
    unavailable = run.client._unavailable()
    if unavailable:
        run.result = {**run.deterministic, "inference": unavailable}
        return {"phase": "stop"}
    _, content = await run.client._chat(
        PLAN_SYSTEM,
        run.cues,
        schema_name="search_plan",
        schema=PLAN_SCHEMA,
    )
    if content is None:
        run.result = {**run.deterministic, "inference": "unresolved"}
        return {"phase": "stop"}
    proposed = _strict_json(content)
    if proposed is None:
        run.result = {**run.deterministic, "inference": "unresolved"}
        return {"phase": "stop"}
    run.proposed = proposed
    return {"phase": "verify"}


def verify_plan(state: PlanState, runtime: Runtime[QueryPlanRun]) -> PlanState:
    run = runtime.context
    proposed, run.proposed = run.proposed, None
    try:
        validated = validate_query_plan(proposed, run.deterministic, run.cues)
    except (TypeError, ValueError, KeyError, ScoringError):
        run.result = {**run.deterministic, "inference": "unresolved"}
        return {"phase": "stop"}
    run.result = {
        "state": "ready",
        "plan": validated,
        "explanation_key": "ready",
        "unresolved_cues": [],
        "inference": "model",
    }
    return {"phase": "stop"}


def _build_plan_graph():
    graph = StateGraph(PlanState, context_schema=QueryPlanRun)
    graph.add_edge(START, "interpret")
    graph.add_node("interpret", interpret_plan)
    graph.add_conditional_edges(
        "interpret",
        lambda state: state["phase"],
        {"verify": "verify", "stop": END},
    )
    graph.add_node("verify", verify_plan)
    graph.add_edge("verify", END)
    return graph.compile(name="search_plan")


query_plan_graph = _build_plan_graph()


async def plan_query(
    question: str,
    requirements: list[dict],
    *,
    requested: bool = True,
    selected_aliases: list[str] | None = None,
    locale: str | None = None,
    client: OpenRouterClient | None = None,
) -> dict:
    """Interpret a hiring question into a validated closed SearchPlan.

    Returns the deterministic plan shape plus an ``inference`` field:
    ``local`` when no model was used or needed, ``model`` when the configured
    OpenRouter model produced a validated plan, ``disabled``/``unresolved``
    when inference was requested but unavailable or rejected.
    """
    deterministic = deterministic_plan(question, requirements, selected_aliases)
    if deterministic["state"] != "ready" or not requested:
        return {**deterministic, "inference": "local"}
    cues = query_cues(question, requirements, deterministic, locale=locale)
    if client is not None:
        run = QueryPlanRun(deterministic, cues, client)
        await query_plan_graph.ainvoke({"phase": "start"}, context=run)
        assert run.result is not None
        return run.result
    async with OpenRouterClient(timeout=35) as opened:
        run = QueryPlanRun(deterministic, cues, opened)
        await query_plan_graph.ainvoke({"phase": "start"}, context=run)
        assert run.result is not None
        return run.result


interpret_query = plan_query
