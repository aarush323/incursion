"""One consented evidence brief. Never checkpoint or trace model output."""

import asyncio
import logging
from dataclasses import dataclass, field
from typing import Literal, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.runtime import Runtime

from .client import (
    _BRIEF_SCHEMA,
    BRIEF_SYSTEM,
    BriefResult,
    OpenRouterClient,
    _strict_json,
    brief_request,
    validate_brief_response,
)


@dataclass
class BriefRun:
    client: OpenRouterClient
    packet: dict
    request: dict | None = None
    response: dict | None = None
    status: int | None = None
    result: BriefResult = field(default_factory=lambda: BriefResult("unresolved"))


class BriefState(TypedDict):
    phase: Literal["starting", "prepared", "received", "invalid", "finished"]
    attempt: int


def prepare(state: BriefState, runtime: Runtime[BriefRun]) -> dict:
    run = runtime.context
    unavailable = run.client._unavailable()
    if unavailable:
        run.result = BriefResult(unavailable)
        return {"phase": "finished"}
    try:
        run.request = brief_request(run.packet)
    except (KeyError, TypeError, ValueError):
        return {"phase": "finished"}
    return {"phase": "prepared"}


async def reason(state: BriefState, runtime: Runtime[BriefRun]) -> dict:
    run = runtime.context
    assert run.request is not None
    instruction = BRIEF_SYSTEM
    if state["attempt"]:
        # A provider rejection or an invalid draft gets a clean retry.
        # Never feed rejected text or provider diagnostics back to inference.
        await asyncio.sleep(2)
        instruction += (
            " Recheck the numbered facts from scratch. Match every ordinal to its "
            "skill and permitted reason. Copy the complete gap, limitation and "
            "conflict sets. Include all mandatory next steps exactly once. "
            "Set the verdict from disposition, conflicts and cited support only."
        )
    run.status, content = await run.client._chat(
        instruction, run.request, schema_name="reviewer_brief", schema=_BRIEF_SCHEMA
    )
    attempt = state["attempt"] + 1
    if content is None:
        run.result = BriefResult("unresolved", run.status)
        return {"phase": "invalid" if attempt < 3 else "finished", "attempt": attempt}
    run.response = _strict_json(content)
    return {"phase": "received", "attempt": attempt}


def verify(state: BriefState, runtime: Runtime[BriefRun]) -> dict:
    run = runtime.context
    try:
        if run.response is None:
            raise ValueError("Invalid JSON")
        output = validate_brief_response(run.response, run.packet)
    except (TypeError, ValueError, KeyError, IndexError) as error:
        logger.warning("Brief rejected: %s", error)
        run.result = BriefResult("unresolved", run.status)
        return {"phase": "invalid" if state["attempt"] < 3 else "finished"}
    finally:
        run.response = None
    run.result = BriefResult("ok", run.status, output)
    return {"phase": "finished"}


def route(state: BriefState) -> str:
    return {"prepared": "reason", "received": "verify", "invalid": "reason"}.get(
        state["phase"], END
    )


def build_reasoning_graph():
    graph = StateGraph(BriefState, context_schema=BriefRun)
    graph.add_edge(START, "prepare")
    for node in (prepare, reason, verify):
        graph.add_node(node)
        graph.add_conditional_edges(node.__name__, route)
    return graph.compile(name="evidence_brief")


reasoning = build_reasoning_graph()
logger = logging.getLogger(__name__)
