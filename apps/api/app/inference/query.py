"""Resolve mixed evidence qualifiers without disclosing questions or a roster."""

import re
from dataclasses import dataclass
from typing import Literal, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.runtime import Runtime

from ..scoring.role_parser import match_aliases
from ..scoring.taxonomy import CANONICAL_SKILLS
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
