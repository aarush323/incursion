"""Run the default-on Jev and OpenRouter stages after publishing baseline."""

import logging
from dataclasses import dataclass
from typing import Literal
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from ..config import settings
from ..db import (
    Analysis,
    AnalysisPlan,
    Batch,
    Job,
    Observation,
    Scope,
    Suggestion,
    User,
    now,
    sessions,
)
from ..identity import context
from ..inference.brief import SummaryConsent, create_brief
from ..inference.client import BRIEF_DISCLOSURE_VERSION, SKILLS
from ..inference.relevance import DecisionRun, resolve
from .decision_map import decision_pair

logger = logging.getLogger(__name__)
Purpose = Literal["brief", "relevance"]
ACTIVE = {"queued", "running"}
PENDING = ACTIVE | {"not_requested"}


@dataclass(frozen=True, slots=True)
class PendingSteps:
    relevance: bool = False
    brief: bool = False


def core_configured() -> bool:
    return bool(settings.openrouter_api_key.strip())


def _stage_pending(plan, purpose: Purpose, configured: bool) -> bool:
    if not configured:
        return False
    return getattr(plan, purpose) in PENDING


def prepare_stages(plan) -> bool:
    """Mark core stages for the run and report whether any work remains."""
    configured = core_configured()
    for purpose in ("relevance", "brief"):
        status = getattr(plan, purpose)
        if configured:
            if status == "not_requested":
                setattr(plan, purpose, "queued")
        elif status in PENDING:
            setattr(plan, purpose, "disabled")
    return any(
        _stage_pending(plan, purpose, configured)
        for purpose in ("relevance", "brief")
    )


async def pending_steps(point) -> PendingSteps:
    """Reload which default-on core stages still need this run."""
    async with sessions() as db:
        job = await _lease(db, point.job_id, point.batch_id, point.generation)
        if not job:
            return PendingSteps()
        await context(db, job.owner)
        plan = await db.get(AnalysisPlan, point.batch_id)
        if not plan or not plan.analysis_id:
            return PendingSteps()
        current = await db.scalar(
            select(Analysis.id).where(
                Analysis.id == plan.analysis_id, ~Analysis.retired
            )
        )
        if current is None:
            return PendingSteps()
        configured = core_configured()
        return PendingSteps(
            relevance=_stage_pending(plan, "relevance", configured),
            brief=_stage_pending(plan, "brief", configured),
        )


async def _lease(db, job_id: UUID, bid: UUID, generation: int):
    job = await db.get(Job, job_id, with_for_update=True, populate_existing=True)
    if (
        not job
        or job.generation != generation
        or job.batch_id != bid
        or job.eligible <= now()
    ):
        return None
    return job


async def _checkpoint(db, point, purpose: Purpose, status: str):
    """A stale lease invalidates both the provider write and its checkpoint."""
    job = await _lease(db, point.job_id, point.batch_id, point.generation)
    if not job:
        await db.rollback()
        return
    plan = await db.get(
        AnalysisPlan, point.batch_id, with_for_update=True, populate_existing=True
    )
    analysis = (
        await db.get(Analysis, plan.analysis_id, populate_existing=True)
        if plan and plan.analysis_id
        else None
    )
    if not analysis or analysis.retired or getattr(plan, purpose) not in ACTIVE:
        await db.rollback()
        return
    setattr(plan, purpose, status)
    await db.commit()


async def _authorize_relevance(
    db,
    point,
    scope_id: UUID,
    revision: int,
    analysis_id: UUID | None = None,
):
    """Recheck live lease, consent, batch and revision before provider groups."""
    db.expire_all()
    await context(db, point.owner)
    job = await _lease(db, point.job_id, point.batch_id, point.generation)
    if not job:
        raise PermissionError
    scope = await db.get(Scope, scope_id)
    batch = await db.get(Batch, point.batch_id)
    user = await db.get(User, point.owner)
    plan = await db.get(AnalysisPlan, point.batch_id)
    current = (
        await db.get(Analysis, analysis_id) if analysis_id is not None else None
    )
    if (
        not scope
        or not batch
        or not user
        or not plan
        or scope.owner != point.owner
        or batch.owner != point.owner
        or batch.scope_id != scope_id
        or scope.revoked
        or scope.expires <= now()
        or not user.is_active
        or not user.is_verified
        or batch.state not in ("complete", "partial")
        or batch.revision != revision
        or plan.relevance not in ACTIVE
        or (
            analysis_id is not None
            and (
                not current
                or plan.analysis_id != analysis_id
                or current.retired
                or current.owner != point.owner
                or current.scope_id != scope_id
                or current.revision != revision
            )
        )
    ):
        raise PermissionError
    await db.commit()


async def _run_relevance(
    db,
    point,
    *,
    analysis: Analysis,
    skills: tuple[str, ...],
) -> str:
    if not core_configured():
        return "disabled"
    if (
        not skills
        or len(set(skills)) != len(skills)
        or not set(skills) <= set(SKILLS)
    ):
        return "unresolved"
    rows = (
        await db.execute(
            select(Observation.id, Observation.data)
            .where(Observation.batch_id == point.batch_id)
            .order_by(Observation.created, Observation.id)
        )
    ).all()
    pairs: list[tuple[UUID, str, str, str]] = []
    for observation_id, data in rows:
        pair = decision_pair(data)
        if not pair:
            continue
        signal, outcome = pair
        pairs.extend((observation_id, skill, signal, outcome) for skill in skills)
    scope_id, revision = analysis.scope_id, analysis.revision
    analysis_id = analysis.id
    await db.commit()

    async def authorize_group():
        await _authorize_relevance(
            db, point, scope_id, revision, analysis_id=analysis_id
        )

    from ..inference.jev import MODEL as jev_model
    from ..inference.jev import JevClient

    async with JevClient() as client:
        run = DecisionRun(client, [pair[1:] for pair in pairs], authorize_group)
        resolved = await resolve(run)
        enabled = client.enabled

    await _authorize_relevance(
        db, point, scope_id, revision, analysis_id=analysis_id
    )
    validated = [
        (pair, resolved[pair[1:]]) for pair in pairs if pair[1:] in resolved
    ]
    if validated:
        await context(db, point.owner)
        current = await db.get(Batch, point.batch_id, with_for_update=True)
        scope = await db.get(Scope, scope_id, with_for_update=True)
        user = await db.get(User, point.owner)
        if (
            not current
            or current.revision != revision
            or current.state not in ("complete", "partial")
            or not scope
            or scope.owner != point.owner
            or scope.revoked
            or scope.expires <= now()
            or not user
            or not user.is_active
            or not user.is_verified
        ):
            raise PermissionError
        await db.execute(
            insert(Suggestion)
            .values(
                [
                    {
                        "scope_id": scope.id,
                        "batch_id": current.id,
                        "revision": current.revision,
                        "observation_id": pair[0],
                        "skill": pair[1],
                        "decision": decision,
                        "model_config_version": jev_model + ":decision-v1",
                    }
                    for pair, decision in validated
                ]
            )
            .on_conflict_do_nothing()
        )
        await db.commit()
    if not enabled:
        return "disabled"
    if not pairs:
        return "ready"
    if not validated:
        return "unresolved"
    if len(validated) < len(pairs):
        return "partial"
    return "ready"


async def run_step(point, purpose: Purpose):
    async with sessions() as db:
        job = await _lease(db, point.job_id, point.batch_id, point.generation)
        if not job:
            return
        plan = await db.get(AnalysisPlan, point.batch_id, with_for_update=True)
        if (
            not plan
            or not plan.analysis_id
            or getattr(plan, purpose) not in PENDING
        ):
            return
        if not core_configured():
            setattr(plan, purpose, "disabled")
            await db.commit()
            return
        analysis = await db.get(Analysis, plan.analysis_id)
        user = await db.get(User, point.owner)
        if (
            not analysis
            or analysis.retired
            or not user
            or not user.is_active
            or not user.is_verified
        ):
            setattr(plan, purpose, "unresolved")
            await db.commit()
            return
        setattr(plan, purpose, "running")
        aid = analysis.id
        skills = (
            tuple(dict.fromkeys(plan.skills)) if plan.skills else tuple(SKILLS)
        )
        disclosure = plan.disclosure or BRIEF_DISCLOSURE_VERSION
        await db.commit()
        await context(db, point.owner)
        try:
            if purpose == "brief":
                result = await create_brief(
                    aid,
                    SummaryConsent(
                        consent=True,
                        disclosure_version=disclosure,
                        share_reviewer=False,
                    ),
                    user,
                    db,
                )
                status = result["state"]
                if status not in {"ready", "disabled", "unresolved"}:
                    status = "unresolved"
            else:
                status = await _run_relevance(
                    db, point, analysis=analysis, skills=skills
                )
            await _checkpoint(db, point, purpose, status)
        except Exception as error:
            # Invalidated grants and provider failures cannot erase the baseline.
            await db.rollback()
            logger.warning(
                "Analysis step stopped: %s %s", purpose, type(error).__name__
            )
            await _checkpoint(db, point, purpose, "unresolved")


async def finish_run(job_id: UUID, bid: UUID, generation: int):
    async with sessions.begin() as db:
        job = await _lease(db, job_id, bid, generation)
        if not job:
            return
        await context(db, job.owner)
        batch = await db.get(Batch, bid)
        if not batch or batch.state not in ("complete", "partial"):
            return
        plan = await db.get(AnalysisPlan, bid)
        configured = core_configured()
        if plan and (
            _stage_pending(plan, "relevance", configured)
            or _stage_pending(plan, "brief", configured)
        ):
            current = await db.scalar(
                select(Analysis.id).where(
                    Analysis.id == plan.analysis_id, ~Analysis.retired
                )
            )
            if current:
                job.eligible = now()
                return
        await db.delete(job)
