"""Run the candidate-authorized inference branches after publishing the baseline."""

import logging
from typing import Literal
from uuid import UUID

from sqlalchemy import select

from ..db import Analysis, AnalysisPlan, Batch, Job, User, now, sessions
from ..identity import context
from ..inference.brief import SummaryConsent, create_brief
from .api import Selection, suggestions

logger = logging.getLogger(__name__)
Purpose = Literal["brief", "relevance"]
ACTIVE = {"queued", "running"}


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


async def run_step(point, purpose: Purpose):
    async with sessions() as db:
        job = await _lease(db, point.job_id, point.batch_id, point.generation)
        if not job:
            return
        plan = await db.get(AnalysisPlan, point.batch_id, with_for_update=True)
        if not plan or not plan.analysis_id or getattr(plan, purpose) not in ACTIVE:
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
        aid, skills, disclosure, revision = (
            analysis.id,
            plan.skills,
            plan.disclosure,
            analysis.revision,
        )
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
            else:
                result = await suggestions(
                    point.batch_id,
                    Selection(revision=revision, skills=skills),
                    user,
                    db,
                )
                status = result["inference"]
                if status == "model":
                    status = "partial" if result["unresolved_count"] else "ready"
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
        if plan and (plan.relevance in ACTIVE or plan.brief in ACTIVE):
            current = await db.scalar(
                select(Analysis.id).where(
                    Analysis.id == plan.analysis_id, ~Analysis.retired
                )
            )
            if current:
                job.eligible = now()
                return
        await db.delete(job)
