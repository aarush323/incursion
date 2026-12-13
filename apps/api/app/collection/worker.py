import asyncio
import logging
from datetime import timedelta
from uuid import UUID

from sqlalchemy import select, update

from ..db import Batch, Job, Scope, now, sessions
from ..identity import context
from .graph import run_collection_job

logger = logging.getLogger(__name__)
LEASE = timedelta(seconds=60)


async def claim():
    async with sessions.begin() as db:
        job = await db.scalar(
            select(Job)
            .where(Job.eligible <= now())
            .order_by(Job.eligible)
            .with_for_update(skip_locked=True)
            .limit(1)
        )
        if not job:
            return None
        await context(db, job.owner)
        batch = await db.get(Batch, job.batch_id)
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
        job.generation += 1
        job.eligible = now() + LEASE
        if batch.state not in ("complete", "partial"):
            batch.state = "running"
        return job.id, job.generation, job.owner, batch.id


async def execute(job_id: UUID, generation: int, batch_id: UUID):
    task = asyncio.create_task(
        run_collection_job(
            {"job_id": str(job_id), "batch_id": str(batch_id), "generation": generation}
        )
    )
    try:
        while not task.done():
            done, _ = await asyncio.wait([task], timeout=20)
            if done:
                break
            async with sessions.begin() as db:
                refreshed = await db.scalar(
                    update(Job)
                    .where(
                        Job.id == job_id,
                        Job.generation == generation,
                        Job.eligible > now(),
                    )
                    .values(eligible=now() + LEASE)
                    .returning(Job.id)
                )
                if refreshed is None:
                    return
        await task
    finally:
        if not task.done():
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)


async def work(job_id: UUID, generation: int, owner: UUID, batch_id: UUID):
    try:
        await execute(job_id, generation, batch_id)
    except Exception as error:  # noqa: BLE001 - report the job and release the lease
        logger.error("Collection job error: %s", type(error).__name__)
        async with sessions.begin() as db:
            await context(db, owner)
            job = await db.get(Job, job_id, with_for_update=True)
            if job and job.generation == generation:
                batch = await db.get(Batch, batch_id)
                if batch and batch.state in ("complete", "partial"):
                    # Retry unfinished enrichment without collecting again.
                    job.eligible = now() + LEASE
                    return
                if batch:
                    batch.state = "failed"
                await db.delete(job)


async def worker():
    while True:
        claimed = None
        try:
            claimed = await claim()
            if claimed:
                await work(*claimed)
                continue
        except Exception as error:  # noqa: BLE001 - keep the worker polling
            logger.error("Collection claim error: %s", type(error).__name__)
        await asyncio.sleep(1)
