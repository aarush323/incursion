"""Bounded Jev fan-out for one authorized snapshot. No persisted graph state."""

import asyncio
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass, field
from typing import TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.runtime import Runtime

from .client import DECISIONS
from .jev import JevClient

Question = tuple[str, str, str]
PARALLELISM = 6


@dataclass
class DecisionRun:
    client: JevClient
    questions: Sequence[Question]
    authorize: Callable[[], Awaitable[None]]
    unique: tuple[Question, ...] = ()
    resolved: dict[Question, str] = field(default_factory=dict)


class Progress(TypedDict):
    offset: int
    remaining: int


def plan(state: Progress, runtime: Runtime[DecisionRun]) -> Progress:
    run = runtime.context
    run.unique = tuple(dict.fromkeys(run.questions)) if run.client.enabled else ()
    return {"offset": 0, "remaining": len(run.unique)}


async def decide(state: Progress, runtime: Runtime[DecisionRun]) -> Progress:
    run = runtime.context
    await run.authorize()
    offset = state["offset"]
    group = run.unique[offset : offset + PARALLELISM]
    answers = await asyncio.gather(*(run.client.decide(*q) for q in group))
    for question, answer in zip(group, answers, strict=True):
        if answer.state == "ok" and answer.decision in DECISIONS:
            run.resolved[question] = answer.decision
    offset += len(group)
    return {"offset": offset, "remaining": len(run.unique) - offset}


def route(state: Progress) -> str:
    return "decide" if state["remaining"] else END


def build_graph():
    graph = StateGraph(Progress, context_schema=DecisionRun)
    graph.add_edge(START, "plan")
    for node in (plan, decide):
        graph.add_node(node)
        graph.add_conditional_edges(node.__name__, route, ["decide", END])
    return graph.compile(name="evidence_relevance")


relevance = build_graph()


async def resolve(run: DecisionRun) -> dict[Question, str]:
    # Preserve only fully validated groups if the overall deadline expires.
    try:
        async with asyncio.timeout(70):
            await relevance.ainvoke(
                {"offset": 0, "remaining": 0},
                context=run,
                config={"recursion_limit": 3 + len(run.questions) // PARALLELISM},
            )
    except TimeoutError:
        pass
    return run.resolved
