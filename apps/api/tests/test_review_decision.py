"""An insufficient reviewer decision must keep the case actionable."""

import asyncio
import os
from datetime import timedelta
from uuid import uuid4

import pytest
from sqlalchemy import select

from app.collection.api import ReviewResult, adjudicate
from app.db import (
    Analysis,
    AnalysisPlan,
    Batch,
    Review,
    Scope,
    User,
    now,
)


class UnitStack:
    """Own engine and sessionmaker for the disposable unit database."""

    def __init__(self, database: str) -> None:
        from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

        from app.config import URL
        from app.db import Base
        import app.db  # noqa: F401 - register tables
        import app.inference.brief  # noqa: F401 - register the brief table

        self.engine = create_async_engine(URL.set(database=database))
        self.sessions = async_sessionmaker(self.engine, expire_on_commit=False)

    async def create_schema(self) -> None:
        from app.db import Base

        async with self.engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    async def close(self) -> None:
        await self.engine.dispose()


def _run(stack, work):
    async def runner():
        async with stack.sessions.begin() as db:
            return await work(db)
    return asyncio.run(runner())


@pytest.fixture(scope="module")
def unit_db():
    database = os.environ.get("FIELD_UNIT_DB")
    if not database:
        pytest.skip("set FIELD_UNIT_DB to a disposable database name for the DB cases")
    stack = UnitStack(database)
    asyncio.run(stack.create_schema())
    yield stack
    asyncio.run(stack.close())


def _seed(db, tag):
    async def steps():
        candidate = User(email=f"{tag}-candidate@example.test", kind="candidate",
                         label="Candidate", is_active=True, is_verified=True,
                         hashed_password="x")
        reviewer = User(email=f"{tag}-reviewer@example.test", kind="reviewer",
                        label="Review desk", is_active=True, is_verified=True,
                        hashed_password="x")
        db.add_all([candidate, reviewer])
        await db.flush()
        scope = Scope(owner=candidate.id, expires=now() + timedelta(days=30),
                      start_at=now() - timedelta(days=1), end_at=now(),
                      targets=[], inference_allowed=True)
        db.add(scope)
        await db.flush()
        batch = Batch(owner=candidate.id, scope_id=scope.id, request_key=uuid4())
        db.add(batch)
        await db.flush()
        analysis = Analysis(
            scope_id=scope.id, batch_id=batch.id, owner=candidate.id, revision=2,
            disposition="review",
            result={"findings": [{"code": "cp_rating_spike", "severity": "high",
                                  "evidence_ids": ["ev-1"]}],
                    "nodes": [{"id": "n-1"}], "skills": {}},
        )
        db.add(analysis)
        await db.flush()
        review = Review(analysis_id=analysis.id)
        plan = AnalysisPlan(batch_id=batch.id, analysis_id=analysis.id, skills=[],
                            disclosure=None, relevance="not_requested", brief="ready")
        db.add_all([review, plan])
        await db.flush()
        return candidate, reviewer, analysis, review.id
    return steps()


def _decide(db, rid, reviewer, outcome, reason):
    async def steps():
        return await adjudicate(
            rid, ReviewResult(outcome=outcome, reason=reason, evidence_ids=["ev-1"]),
            reviewer, db,
        )
    return steps()


def _successor(db, batch_id, revision):
    async def steps():
        return await db.scalar(select(Analysis).where(
            Analysis.batch_id == batch_id, Analysis.revision == revision))
    return steps()


def test_insufficient_reopens_the_case_on_the_successor(unit_db):
    tag = uuid4().hex[:8]
    candidate, reviewer, analysis, rid = _run(unit_db, lambda db: _seed(db, tag))

    assert _run(unit_db, lambda db: _decide(
        db, rid, reviewer, "insufficient", "insufficient")) == {"status": "review"}

    def check(db):
        async def steps():
            successor = await db.scalar(select(Analysis).where(
                Analysis.batch_id == analysis.batch_id,
                Analysis.revision == analysis.revision + 1))
            plan = await db.get(AnalysisPlan, analysis.batch_id)
            reopened = await db.scalar(select(Review).where(
                Review.analysis_id == successor.id))
            resolved = await db.get(Review, rid)
            return successor, plan, reopened, resolved
        return steps()

    successor, plan, reopened, resolved = _run(unit_db, check)
    assert successor.disposition == "review" and not successor.retired
    assert plan.analysis_id == successor.id
    assert reopened is not None and reopened.decision is None
    assert resolved.decision == "insufficient"


def test_flagged_decision_closes_the_loop_without_a_new_case(unit_db):
    tag = uuid4().hex[:8]
    _, reviewer, analysis, rid = _run(unit_db, lambda db: _seed(db, tag))

    assert _run(unit_db, lambda db: _decide(
        db, rid, reviewer, "flagged", "duplicate_delivery")) == {"status": "flagged"}

    def check(db):
        async def steps():
            successor = await db.scalar(select(Analysis).where(
                Analysis.batch_id == analysis.batch_id,
                Analysis.revision == analysis.revision + 1))
            plan = await db.get(AnalysisPlan, analysis.batch_id)
            reopened = await db.scalar(select(Review).where(
                Review.analysis_id == successor.id))
            return successor, plan, reopened
        return steps()

    successor, plan, reopened = _run(unit_db, check)
    assert successor.disposition == "flagged" and not successor.retired
    assert plan.analysis_id == successor.id
    assert reopened is None
