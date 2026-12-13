"""LangGraph orchestration for one durable collection job.

The graph state is deliberately limited to opaque identifiers and the lease
generation. Work items, locators, observations and analysis payloads stay in
PostgreSQL and are reloaded by each step. Application rows are the only
checkpoint; the graph is compiled without a persistence backend or tracing.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
from dataclasses import dataclass
from datetime import datetime
from typing import Any, TypedDict
from uuid import UUID, uuid4

from langgraph.graph import END, START, StateGraph
from langgraph.runtime import Runtime
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from ..config import DEMO, cipher
from ..db import (
    Analysis,
    AnalysisPlan,
    Batch,
    Job,
    Observation,
    Review,
    Scope,
    Target,
    now,
    sessions,
)
from ..identity import context
from .replay import generate

logger = logging.getLogger(__name__)

FINISHED_STATES = frozenset({"complete", "empty", "partial"})


class CollectionState(TypedDict):
    job_id: str
    batch_id: str
    generation: int


@dataclass(frozen=True, slots=True)
class Checkpoint:
    """Authorized job facts reloaded from PostgreSQL, never graph state."""

    job_id: UUID
    batch_id: UUID
    generation: int
    owner: UUID
    scope_id: UUID
    start: datetime
    end: datetime
    targets: tuple[UUID, ...]
    progress: tuple[dict[str, Any], ...]
    published: bool = False


@dataclass(frozen=True, slots=True)
class Snapshot:
    rows: list[dict[str, Any]]
    claims: list[dict[str, Any]]
    revision: int


def pending_indexes(
    progress: tuple[dict[str, Any], ...] | list[dict[str, Any]],
) -> list[int]:
    """Unfinished sources only; completed streams never restart on resume."""
    return [
        index
        for index, entry in enumerate(progress)
        if entry.get("state") not in FINISHED_STATES
    ]


def source_state(rows: list[Any], gaps: list[str]) -> str:
    if gaps and rows:
        return "partial"
    if gaps:
        return "failed"
    return "complete" if rows else "empty"


def batch_state(progress: list[dict[str, Any]], has_rows: bool) -> str:
    if not has_rows:
        return "failed"
    return "partial" if any(entry.get("gaps") for entry in progress) else "complete"


async def load(
    source: str, locator: str, start: datetime, end: datetime
) -> dict[str, Any]:
    if DEMO:
        return {"observations": generate(source, locator, end), "gaps": []}
    tool = select_tool(source)
    if tool == "read_forge":
        from .forge import collect
    elif tool == "read_platform":
        from .sources import collect
    elif tool == "import_counts":
        ident = str(uuid4())
        return {
            "observations": [
                {
                    "id": ident,
                    "event_ref": ident,
                    "source": source,
                    "artifact_ref": ident,
                    "occurred_at": None,
                    "stream": "counts",
                    "ownership": "unknown",
                    "authority": "self_report",
                    "origin": "import",
                    "facts": json.loads(locator),
                }
            ],
            "gaps": [],
        }
    else:
        return {"observations": [], "gaps": ["unsupported"]}
    return await collect(
        source, locator, since=start.isoformat(), until=end.isoformat()
    )


def _state_point(state: CollectionState) -> tuple[UUID, UUID, int]:
    return UUID(state["job_id"]), UUID(state["batch_id"]), state["generation"]


async def load_checkpoint(
    job_id: UUID, batch_id: UUID, generation: int
) -> Checkpoint | None:
    """Reload and authorize the durable job checkpoint.

    Inactive consent deletes the queued work; a stale generation is left alone
    because a newer worker owns it.
    """
    async with sessions.begin() as db:
        job = await db.get(Job, job_id, with_for_update=True)
        if (
            not job
            or job.generation != generation
            or job.eligible <= now()
            or job.batch_id != batch_id
        ):
            return None
        await context(db, job.owner)
        batch = await db.get(Batch, batch_id)
        scope = await db.get(Scope, batch.scope_id) if batch else None
        if (
            not batch
            or not scope
            or batch.owner != job.owner
            or scope.owner != job.owner
            or scope.revoked
            or scope.expires <= now()
        ):
            await db.delete(job)
            return None
        return Checkpoint(
            job_id=job.id,
            batch_id=batch.id,
            generation=job.generation,
            owner=job.owner,
            scope_id=scope.id,
            start=scope.start_at,
            end=scope.end_at,
            targets=tuple(UUID(str(value)) for value in scope.targets),
            progress=tuple(dict(entry) for entry in batch.progress),
            published=batch.state in ("complete", "partial"),
        )


async def authorize(state: CollectionState) -> dict[str, Any]:
    """First graph step: verify owner, generation, lease and consent."""
    await load_checkpoint(*_state_point(state))
    return {}


async def _authorized_locator(point: Checkpoint, index: int) -> tuple[str, str] | None:
    """Recheck consent immediately before a provider read."""
    async with sessions.begin() as db:
        job = await db.get(Job, point.job_id)
        if not job or job.generation != point.generation or job.eligible <= now():
            return None
        await context(db, job.owner)
        batch = await db.get(Batch, point.batch_id)
        scope = await db.get(Scope, point.scope_id) if batch else None
        if (
            not batch
            or not scope
            or batch.scope_id != point.scope_id
            or scope.revoked
            or scope.expires <= now()
            or index >= len(scope.targets)
        ):
            return None
        target = await db.get(Target, UUID(str(scope.targets[index])))
        if (
            not target
            or target.owner != point.owner
            or target.expires <= now()
            or index >= len(point.progress)
            or point.progress[index].get("source") != target.source
        ):
            return None
        return target.source, cipher.decrypt(target.locator).decode()


async def _commit(
    point: Checkpoint,
    index: int,
    source: str,
    rows: list[dict[str, Any]],
    gaps: list[str],
    state: str,
) -> None:
    async with sessions.begin() as db:
        await context(db, point.owner)
        scope = await db.get(Scope, point.scope_id, with_for_update=True)
        job = await db.get(Job, point.job_id, with_for_update=True)
        if (
            not job
            or job.generation != point.generation
            or job.eligible <= now()
            or not scope
            or scope.revoked
            or scope.expires <= now()
        ):
            return
        batch = await db.get(Batch, point.batch_id, with_for_update=True)
        if not batch or batch.scope_id != point.scope_id:
            return
        progress = list(batch.progress)
        if index >= len(progress):
            return
        batch.revision += 1
        inserts = []
        for row in rows:
            payload = json.loads(json.dumps(row, default=str, allow_nan=False))
            fingerprint = hashlib.sha256(
                json.dumps(payload, sort_keys=True).encode()
            ).hexdigest()
            inserts.append(
                {
                    "id": uuid4(),
                    "batch_id": point.batch_id,
                    "owner": point.owner,
                    "revision": batch.revision,
                    "fingerprint": fingerprint,
                    "data": payload,
                }
            )
        for start in range(0, len(inserts), 500):
            await db.execute(
                insert(Observation)
                .values(inserts[start : start + 500])
                .on_conflict_do_nothing()
            )
        progress[index] = {
            "source": source,
            "state": state,
            "count": len(inserts),
            "gaps": gaps,
        }
        batch.progress = progress


async def _mark_failed(point: Checkpoint, index: int) -> None:
    async with sessions.begin() as db:
        await context(db, point.owner)
        scope = await db.get(Scope, point.scope_id, with_for_update=True)
        job = await db.get(Job, point.job_id, with_for_update=True)
        if (
            not job
            or job.generation != point.generation
            or job.eligible <= now()
            or not scope
            or scope.revoked
            or scope.expires <= now()
        ):
            return
        batch = await db.get(Batch, point.batch_id, with_for_update=True)
        if not batch or batch.scope_id != point.scope_id:
            return
        progress = list(batch.progress)
        if index >= len(progress):
            return
        source = progress[index].get("source") or (
            point.progress[index].get("source")
            if index < len(point.progress)
            else "unknown"
        )
        progress[index] = {
            "source": source,
            "state": "failed",
            "count": 0,
            "gaps": ["unavailable"],
        }
        batch.progress = progress


@dataclass(frozen=True, slots=True)
class TargetRun:
    point: Checkpoint
    index: int


def select_tool(source: str) -> str:
    if source in {"github", "gitlab"}:
        return "read_forge"
    if source in {"codeforces", "atcoder", "kaggle", "huggingface", "pypi"}:
        return "read_platform"
    if source == "rings" and DEMO:
        return "read_sessions"
    if source in {"leetcode", "codechef"} and not DEMO:
        return "import_counts"
    return "unsupported"


def _route_target(state: CollectionState, runtime: Runtime[TargetRun]) -> str:
    run = runtime.context
    return select_tool(run.point.progress[run.index]["source"])


def _bound_tool(tool: str, *, retry: bool = False):
    async def read(state: CollectionState, runtime: Runtime[TargetRun]) -> dict:
        point, index = runtime.context.point, runtime.context.index
        if _state_point(state) != (point.job_id, point.batch_id, point.generation):
            return {}
        authorized = await _authorized_locator(point, index)
        if authorized is None:
            await _mark_failed(point, index)
            return {}
        source, locator = authorized
        if select_tool(source) != tool or tool == "unsupported":
            await _commit(point, index, source, [], ["unsupported"], "failed")
            return {}
        try:
            result = await load(source, locator, point.start, point.end)
            rows, gaps = result["observations"], result["gaps"]
        except Exception as error:
            logger.warning("Source failed: %s %s", source, type(error).__name__)
            rows, gaps = [], ["unavailable"]
        if (
            not retry
            and not rows
            and gaps
            and set(gaps) <= {"timeout", "upstream_error"}
        ):
            # One retry for a transient failure only, with a new grant check.
            await asyncio.sleep(1)
            return await _bound_tool(tool, retry=True)(state, runtime)
        await _commit(point, index, source, rows, gaps, source_state(rows, gaps))
        return {}

    return read


def build_collector():
    """Each invocation has exactly one server-selected, consent-bound target."""
    graph = StateGraph(CollectionState, context_schema=TargetRun)
    tools = (
        "read_sessions",
        "read_forge",
        "read_platform",
        "import_counts",
        "unsupported",
    )
    graph.add_conditional_edges(START, _route_target, list(tools))
    for tool in tools:
        graph.add_node(tool, _bound_tool(tool))
        graph.add_edge(tool, END)
    return graph.compile(name="collector")


collector = build_collector()


async def collect_target(point: Checkpoint, index: int) -> None:
    state = CollectionState(
        job_id=str(point.job_id),
        batch_id=str(point.batch_id),
        generation=point.generation,
    )
    await collector.ainvoke(state, context=TargetRun(point, index))


async def dispatch(state: CollectionState) -> dict[str, Any]:
    """Second graph step: start every unfinished target concurrently."""
    point = await load_checkpoint(*_state_point(state))
    if point is None or point.published:
        return {}
    indexes = pending_indexes(point.progress)
    results = await asyncio.gather(
        *(collect_target(point, index) for index in indexes),
        return_exceptions=True,
    )
    for index, result in zip(indexes, results):
        if isinstance(result, BaseException):
            logger.warning("Target commit failed: %s", type(result).__name__)
            await _mark_failed(point, index)
    return {}


async def read_snapshot(point: Checkpoint) -> Snapshot | None:
    async with sessions.begin() as db:
        job = await db.get(Job, point.job_id)
        if not job or job.generation != point.generation or job.eligible <= now():
            return None
        await context(db, job.owner)
        batch = await db.get(Batch, point.batch_id)
        scope = await db.get(Scope, point.scope_id) if batch else None
        if not batch or not scope or scope.revoked or scope.expires <= now():
            return None
        rows = list(
            await db.scalars(
                select(Observation.data)
                .where(Observation.batch_id == point.batch_id)
                .order_by(Observation.created, Observation.id)
            )
        )
        return Snapshot(rows=rows, claims=list(batch.claims), revision=batch.revision)


async def store_analysis(
    point: Checkpoint, revision: int, report: dict[str, Any] | None
) -> bool:
    """Publish one immutable analysis, rejecting stale generation or revision."""
    async with sessions.begin() as db:
        await context(db, point.owner)
        scope = await db.get(Scope, point.scope_id, with_for_update=True)
        job = await db.get(Job, point.job_id, with_for_update=True)
        if (
            not job
            or job.generation != point.generation
            or job.eligible <= now()
            or not scope
            or scope.revoked
            or scope.expires <= now()
        ):
            return False
        batch = await db.get(Batch, point.batch_id, with_for_update=True)
        if not batch or batch.scope_id != point.scope_id:
            return False
        if batch.revision != revision:
            job.eligible = now()
            return False
        batch.state = batch_state(batch.progress, report is not None)
        existing = await db.scalar(
            select(Analysis.id).where(
                Analysis.batch_id == batch.id, Analysis.revision == batch.revision
            )
        )
        if report is not None and existing is None:
            analysis = Analysis(
                id=uuid4(),
                owner=point.owner,
                batch_id=batch.id,
                scope_id=point.scope_id,
                revision=batch.revision,
                result=json.loads(json.dumps(report, default=str)),
                disposition=report["disposition"],
            )
            db.add(analysis)
            await db.flush()
            if analysis.disposition != "clear":
                db.add(Review(analysis_id=analysis.id))
        plan = await db.get(AnalysisPlan, point.batch_id)
        if plan and report is not None:
            plan.analysis_id = existing or analysis.id
        if not plan or report is None or not (plan.skills or plan.disclosure):
            await db.delete(job)
        return True


async def publish(state: CollectionState) -> dict[str, Any]:
    """Third graph step: analyze the durable checkpoint and publish one revision."""
    point = await load_checkpoint(*_state_point(state))
    if point is None or point.published:
        return {}
    snapshot = await read_snapshot(point)
    if snapshot is None:
        return {}
    if not snapshot.rows:
        await store_analysis(point, snapshot.revision, None)
        return {}
    from ..validation import analyze

    report = await asyncio.to_thread(analyze, snapshot.rows, snapshot.claims)
    await store_analysis(point, snapshot.revision, report)
    return {}


async def assess_relevance(state: CollectionState) -> dict:
    from .analysis_steps import run_step

    point = await load_checkpoint(*_state_point(state))
    if point and point.published:
        await run_step(point, "relevance")
    return {}


async def prepare_brief(state: CollectionState) -> dict:
    from .analysis_steps import run_step

    point = await load_checkpoint(*_state_point(state))
    if point and point.published:
        await run_step(point, "brief")
    return {}


async def settle(state: CollectionState) -> dict:
    from .analysis_steps import finish_run

    await finish_run(*_state_point(state))
    return {}


def build_graph():
    graph = StateGraph(CollectionState)
    graph.add_node("authorize", authorize)
    graph.add_node("dispatch", dispatch)
    graph.add_node("publish", publish)
    graph.add_edge(START, "authorize")
    graph.add_edge("authorize", "dispatch")
    graph.add_edge("dispatch", "publish")
    graph.add_node("assess_relevance", assess_relevance)
    graph.add_node("prepare_brief", prepare_brief)
    graph.add_node("settle", settle)
    graph.add_edge("publish", "assess_relevance")
    graph.add_edge("assess_relevance", "prepare_brief")
    graph.add_edge("prepare_brief", "settle")
    graph.add_edge("settle", END)
    return graph.compile(name="evidence_pipeline")


_compiled = None


async def run_collection_job(state: CollectionState) -> None:
    global _compiled
    if _compiled is None:
        _compiled = build_graph()
    await _compiled.ainvoke(state)
