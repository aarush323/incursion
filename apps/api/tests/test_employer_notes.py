"""Unit tests for private-note encoding and single-application withdrawal.

The notes regression: notes were once encrypted as raw UTF-8 while every
reader called json.loads, so any note crashed the feed. Decoding now
accepts both the JSON-encoded form and legacy plain text. The withdrawal
transition clears exactly one application's shared state and leaves the
candidate's other applications and passport scope untouched.

The database-backed cases run against a disposable database named by the
FIELD_UNIT_DB environment variable; without one they skip and the pure
decoding and transition cases still cover the crash and the transition.
"""

import asyncio
import json
import os
from datetime import timedelta
from types import SimpleNamespace
from uuid import uuid4

import pytest

from app.config import cipher
from app.db import (
    Analysis,
    Application,
    Batch,
    Card,
    Event,
    Reveal,
    Role,
    Scope,
    User,
    now,
)
from app.employer import (
    Message,
    add_note,
    decoded_text,
    event_body,
    notes,
    withdraw_application,
)
from app.employer import withdraw as withdraw_endpoint


class FakeEvent(SimpleNamespace):
    """Event-shaped stand-in: decoding only touches kind and body."""


def test_json_encoded_note_decodes_to_text():
    body = cipher.encrypt(json.dumps("First note").encode())
    assert decoded_text(FakeEvent(kind="note", body=body)) == "First note"


def test_legacy_plain_text_note_decodes_without_crashing():
    body = cipher.encrypt("Legacy note".encode())
    assert decoded_text(FakeEvent(kind="note", body=body)) == "Legacy note"


def test_note_that_looks_like_json_stays_text():
    # Legacy rows holding text that parses as JSON keep their literal text.
    # A legacy note of exactly "" is byte-identical to a JSON-encoded empty
    # string, so it is indistinguishable and not listed here.
    for text in ("123", '{"a": 1}', "[1, 2]", "null"):
        body = cipher.encrypt(text.encode())
        assert decoded_text(FakeEvent(kind="note", body=body)) == text, text


def test_json_encoded_empty_note_decodes_to_empty():
    body = cipher.encrypt(json.dumps("").encode())
    assert decoded_text(FakeEvent(kind="note", body=body)) == ""


def test_new_style_numeric_note_stays_text():
    body = cipher.encrypt(json.dumps("42").encode())
    assert decoded_text(FakeEvent(kind="note", body=body)) == "42"


def test_event_body_handles_legacy_feedback_string():
    body = cipher.encrypt("Thank you".encode())
    assert event_body(FakeEvent(kind="feedback", body=body)) == {
        "text": "Thank you",
        "skill_ids": [],
        "read": True,
    }


def test_event_body_keeps_structured_decisions():
    payload = {"action": "approve", "reason": "role_evidence", "revision": 3}
    body = cipher.encrypt(json.dumps(payload).encode())
    assert event_body(FakeEvent(kind="decision", body=body)) == payload


def test_event_body_survives_legacy_note_text():
    body = cipher.encrypt("Plain manager note".encode())
    assert event_body(FakeEvent(kind="note", body=body)) == "Plain manager note"


def test_withdraw_application_transitions_state():
    app = Application(stage="submitted", revision=4, search_allowed=True, cohort_allowed=True)
    app.current_card = uuid4()
    result = withdraw_application(app)
    assert result == {"stage": "withdrawn", "revision": 5}
    assert app.stage == "withdrawn"
    assert app.current_card is None
    assert app.search_allowed is False
    assert app.cohort_allowed is False


# ---------------------------------------------------------------------------
# Database-backed journeys against a disposable database (FIELD_UNIT_DB).
# ---------------------------------------------------------------------------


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


async def _seed_application(db, candidate, manager, role, *, with_card):
    app = Application(owner=candidate.id, role_id=role.id)
    db.add(app)
    await db.flush()
    scope = Scope(owner=candidate.id, expires=now() + timedelta(days=30),
                  start_at=now() - timedelta(days=1), end_at=now(),
                  targets=[], inference_allowed=True)
    db.add(scope)
    await db.flush()
    batch = Batch(owner=candidate.id, scope_id=scope.id, request_key=uuid4())
    db.add(batch)
    await db.flush()
    analysis = Analysis(scope_id=scope.id, batch_id=batch.id, owner=candidate.id,
                        revision=0, result={}, disposition="clear")
    db.add(analysis)
    await db.flush()
    card = None
    if with_card:
        card = Card(owner=candidate.id, scope_id=scope.id, analysis_id=analysis.id,
                    application_id=app.id, projection={}, token="token",
                    handle=f"handle-{app.id}", expires=now() + timedelta(days=7))
        db.add(card)
        await db.flush()
        app.current_card = card.id
        app.stage = "submitted"
        app.search_allowed = True
        app.cohort_allowed = True
        db.add(Reveal(card_id=card.id, manager=manager.id, fields=["name"],
                      purpose="interview_coordination", expires=now() + timedelta(days=1)))
    db.add(Event(application_id=app.id, actor=manager.id, kind="decision",
                 body=cipher.encrypt(json.dumps({"action": "approve"}).encode())))
    await db.flush()
    return app, scope, card


async def _seed_accounts(db, email_prefix):
    candidate = User(email=f"{email_prefix}-candidate@example.test", kind="candidate",
                     label="Candidate", is_active=True, is_verified=True,
                     hashed_password="x")
    manager = User(email=f"{email_prefix}-manager@example.test", kind="manager",
                   label="Employer", is_active=True, is_verified=True,
                   hashed_password="x")
    db.add_all([candidate, manager])
    await db.flush()
    role = Role(manager=manager.id, title="Platform engineer", requirements=[], version=1)
    other_role = Role(manager=manager.id, title="Second role", requirements=[], version=1)
    db.add_all([role, other_role])
    await db.flush()
    return candidate, manager, role, other_role


@pytest.fixture(scope="module")
def unit_db():
    database = os.environ.get("FIELD_UNIT_DB")
    if not database:
        pytest.skip("set FIELD_UNIT_DB to a disposable database name for the DB cases")
    stack = UnitStack(database)
    asyncio.run(stack.create_schema())
    yield stack
    asyncio.run(stack.close())


def test_notes_round_trip_survives_legacy_rows(unit_db):
    def seed(db):
        async def steps():
            candidate, manager, role, _ = await _seed_accounts(db, "notes")
            app, _, _ = await _seed_application(db, candidate, manager, role, with_card=True)
            db.add(Event(application_id=app.id, actor=manager.id, kind="note",
                         body=cipher.encrypt("Legacy plain note".encode())))
            await db.flush()
            return manager.id, manager.label, app.id
        return steps()

    def write(db, manager_id, manager_label, app_id):
        async def steps():
            await add_note(app_id, Message(body="A fresh 100% note"),
                           SimpleNamespace(kind="manager", id=manager_id,
                                           label=manager_label), db)
        return steps()

    def read(db, manager_id, app_id):
        async def steps():
            return await notes(app_id, SimpleNamespace(kind="manager", id=manager_id), db)
        return steps()

    manager_id, manager_label, app_id = _run(unit_db, seed)
    _run(unit_db, lambda db: write(db, manager_id, manager_label, app_id))
    bodies = {row["body"] for row in _run(unit_db, lambda db: read(db, manager_id, app_id))}
    assert "A fresh 100% note" in bodies
    assert "Legacy plain note" in bodies


def test_withdraw_revokes_card_and_cleans_one_application(unit_db):
    def seed(db):
        async def steps():
            candidate, manager, role, other_role = await _seed_accounts(db, "withdraw")
            target, target_scope, card = await _seed_application(db, candidate, manager, role, with_card=True)
            other, _, other_card = await _seed_application(db, candidate, manager, other_role, with_card=True)
            return candidate, target.id, other.id, card.id, target_scope.id, other_card.id
        return steps()

    def withdraw(db, candidate, target_id):
        async def steps():
            return await withdraw_endpoint(target_id, candidate, db)
        return steps()

    def verify(db, target_id, other_id, card_id, scope_id, other_card_id):
        async def steps():
            from sqlalchemy import select

            target = await db.get(Application, target_id)
            other = await db.get(Application, other_id)
            card = await db.get(Card, card_id)
            other_card = await db.get(Card, other_card_id)
            reveals = (await db.scalars(select(Reveal).where(Reveal.card_id == card_id))).all()
            other_reveals = (await db.scalars(select(Reveal).where(Reveal.card_id == other_card_id))).all()
            events = (await db.scalars(select(Event).where(Event.application_id == target_id))).all()
            other_events = (await db.scalars(select(Event).where(Event.application_id == other_id))).all()
            scope = await db.get(Scope, scope_id)
            return target, other, card, other_card, reveals, other_reveals, events, other_events, scope
        return steps()

    candidate, target_id, other_id, card_id, scope_id, other_card_id = _run(unit_db, seed)
    result = _run(unit_db, lambda db: withdraw(db, candidate, target_id))
    assert result == {"stage": "withdrawn", "revision": 2}

    (target, other, card, other_card, reveals, other_reveals,
     events, other_events, scope) = _run(
        unit_db, lambda db: verify(db, target_id, other_id, card_id, scope_id, other_card_id))
    assert (target.stage, target.current_card, target.revision) == ("withdrawn", None, 2)
    assert target.search_allowed is False and target.cohort_allowed is False
    assert card.revoked is True
    assert reveals == [] and events == []
    assert other_card.revoked is False and other_reveals and other_events
    assert other.current_card == other_card.id and other.stage == "submitted"
    assert scope.revoked is False
