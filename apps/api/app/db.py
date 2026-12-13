from datetime import datetime, timezone
from typing import Annotated
from uuid import UUID, uuid4
from fastapi import Depends, HTTPException
from fastapi_users_db_sqlalchemy import SQLAlchemyBaseUserTableUUID
from fastapi_users_db_sqlalchemy.access_token import SQLAlchemyBaseAccessTokenTableUUID
from sqlalchemy import DateTime, ForeignKey, UniqueConstraint, Index, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker, AsyncSession
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column
from .config import URL

engine = create_async_engine(URL, pool_pre_ping=True, hide_parameters=True)
sessions = async_sessionmaker(engine, expire_on_commit=False)
def now(): return datetime.now(timezone.utc)
class Base(DeclarativeBase):
    type_annotation_map={datetime:DateTime(timezone=True),dict:JSONB,list:JSONB}
class User(SQLAlchemyBaseUserTableUUID, Base):
    kind: Mapped[str]
    label: Mapped[str]
class Token(SQLAlchemyBaseAccessTokenTableUUID, Base):
    seen: Mapped[datetime] = mapped_column(default=now)
class Record(Base):
    __abstract__ = True
    id: Mapped[UUID] = mapped_column(primary_key=True,default=uuid4)
    created: Mapped[datetime] = mapped_column(default=now)
class Role(Record):
    __tablename__="roles"
    manager: Mapped[UUID] = mapped_column(ForeignKey("user.id"),index=True)
    title: Mapped[str]
    requirements: Mapped[list]
    cutoff: Mapped[float|None]
    version: Mapped[int] = mapped_column(default=1)
    parent: Mapped[UUID|None] = mapped_column(ForeignKey("roles.id"))
    active: Mapped[bool] = mapped_column(default=True)
class Invitation(Record):
    __tablename__="invitations"
    role_id: Mapped[UUID]=mapped_column(ForeignKey("roles.id"))
    digest: Mapped[str]=mapped_column(unique=True)
    expires: Mapped[datetime]
    redeemed: Mapped[UUID|None]=mapped_column(ForeignKey("user.id"))
class Application(Record):
    __tablename__="applications"
    __table_args__=(UniqueConstraint("owner","role_id"),)
    owner: Mapped[UUID]=mapped_column(ForeignKey("user.id"),index=True)
    role_id: Mapped[UUID]=mapped_column(ForeignKey("roles.id"),index=True)
    stage: Mapped[str]=mapped_column(default="draft")
    revision: Mapped[int]=mapped_column(default=1)
    search_allowed: Mapped[bool]=mapped_column(default=False)
    cohort_allowed: Mapped[bool]=mapped_column(default=False)
    current_card: Mapped[UUID|None]
class Scope(Record):
    __tablename__="scopes"
    owner: Mapped[UUID]=mapped_column(ForeignKey("user.id"),index=True)
    expires: Mapped[datetime]
    start_at: Mapped[datetime]
    end_at: Mapped[datetime]
    targets: Mapped[list]
    inference_allowed: Mapped[bool]
    revoked: Mapped[bool]=mapped_column(default=False)
class Batch(Record):
    __tablename__="batches"
    __table_args__=(UniqueConstraint("owner","request_key"),Index("one_active","scope_id",unique=True,postgresql_where=text("state in ('queued','running','deferred')")))
    owner: Mapped[UUID]=mapped_column(ForeignKey("user.id"),index=True)
    scope_id: Mapped[UUID]=mapped_column(ForeignKey("scopes.id"))
    request_key: Mapped[UUID]
    state: Mapped[str]=mapped_column(default="queued")
    revision: Mapped[int]=mapped_column(default=0)
    lease: Mapped[datetime|None]
    progress: Mapped[list]=mapped_column(default=list)
    claims: Mapped[list]=mapped_column(default=list)
class AnalysisPlan(Base):
    """Per-batch consent and completion checkpoints for post-publication work."""
    __tablename__ = "analysis_plans"
    batch_id: Mapped[UUID] = mapped_column(ForeignKey("batches.id",ondelete="CASCADE"),primary_key=True)
    analysis_id: Mapped[UUID|None] = mapped_column(ForeignKey("analyses.id",ondelete="CASCADE"))
    skills: Mapped[list]
    disclosure: Mapped[str|None]
    consented_at: Mapped[datetime] = mapped_column(default=now)
    relevance: Mapped[str]
    brief: Mapped[str]

class Observation(Record):
    __tablename__="observations"
    __table_args__=(UniqueConstraint("batch_id","fingerprint"),)
    owner: Mapped[UUID]=mapped_column(ForeignKey("user.id"))
    batch_id: Mapped[UUID]=mapped_column(ForeignKey("batches.id",ondelete="CASCADE"),index=True)
    fingerprint: Mapped[str]
    revision: Mapped[int]
    data: Mapped[dict]
class Suggestion(Record):
    __tablename__="suggestions"
    __table_args__=(UniqueConstraint("batch_id","revision","observation_id","skill","model_config_version"),)
    scope_id: Mapped[UUID]=mapped_column(ForeignKey("scopes.id"))
    batch_id: Mapped[UUID]=mapped_column(ForeignKey("batches.id",ondelete="CASCADE"),index=True)
    revision: Mapped[int]
    observation_id: Mapped[UUID]=mapped_column(ForeignKey("observations.id",ondelete="CASCADE"))
    skill: Mapped[str]
    decision: Mapped[str]
    model_config_version: Mapped[str]
class Analysis(Record):
    __tablename__="analyses"
    __table_args__=(UniqueConstraint("batch_id","revision"),)
    owner: Mapped[UUID]=mapped_column(ForeignKey("user.id"),index=True)
    batch_id: Mapped[UUID]=mapped_column(ForeignKey("batches.id",ondelete="CASCADE"))
    scope_id: Mapped[UUID]=mapped_column(ForeignKey("scopes.id"))
    revision: Mapped[int]
    result: Mapped[dict]
    disposition: Mapped[str]
    retired: Mapped[bool]=mapped_column(default=False)
class Review(Record):
    __tablename__="reviews"
    analysis_id: Mapped[UUID]=mapped_column(ForeignKey("analyses.id",ondelete="CASCADE"),unique=True)
    assigned: Mapped[UUID|None]=mapped_column(ForeignKey("user.id"))
    decision: Mapped[str|None]
    reason: Mapped[str|None]
    resolved: Mapped[datetime|None]
class Card(Record):
    handle: Mapped[str]=mapped_column(unique=True)
    __tablename__="cards"
    owner: Mapped[UUID]=mapped_column(ForeignKey("user.id"),index=True)
    scope_id: Mapped[UUID]=mapped_column(ForeignKey("scopes.id"))
    analysis_id: Mapped[UUID]=mapped_column(ForeignKey("analyses.id",ondelete="CASCADE"))
    application_id: Mapped[UUID|None]=mapped_column(ForeignKey("applications.id"))
    projection: Mapped[dict]
    token: Mapped[str]
    expires: Mapped[datetime]
    revoked: Mapped[bool]=mapped_column(default=False)
class Reveal(Record):
    purpose: Mapped[str]
    __tablename__="reveals"
    card_id: Mapped[UUID]=mapped_column(ForeignKey("cards.id",ondelete="CASCADE"),index=True)
    manager: Mapped[UUID]=mapped_column(ForeignKey("user.id"))
    fields: Mapped[list]
    status: Mapped[str]=mapped_column(default="pending")
    nonce_hash: Mapped[str|None]
    challenge_end: Mapped[datetime|None]
    expires: Mapped[datetime]
    encrypted: Mapped[bytes|None]
class Event(Record):
    __tablename__="events"
    application_id: Mapped[UUID]=mapped_column(ForeignKey("applications.id",ondelete="CASCADE"),index=True)
    actor: Mapped[UUID]=mapped_column(ForeignKey("user.id"))
    kind: Mapped[str]
    body: Mapped[bytes]

async def session():
    async with sessions() as db:
        yield db
        await db.commit()
DB=Annotated[AsyncSession,Depends(session,scope="function")]
async def require(db, model, key, *, lock=False):
    row=await db.get(model,key,with_for_update=lock)
    if not row: raise HTTPException(404,"Not found")
    return row
def check(ok, code=404, message="Not found"):
    if not ok: raise HTTPException(code,message)
def active(scope):
    check(not scope.revoked and scope.expires>now(),410,"Permission expired or withdrawn")

class Job(Record):
    __tablename__="jobs"
    owner: Mapped[UUID]=mapped_column(ForeignKey("user.id"))
    batch_id: Mapped[UUID]=mapped_column(unique=True)
    eligible: Mapped[datetime]=mapped_column(default=now,index=True)
    generation: Mapped[int]=mapped_column(default=0)
class Target(Record):
    __tablename__="targets"
    owner: Mapped[UUID]=mapped_column(ForeignKey("user.id"),index=True)
    source: Mapped[str]
    locator: Mapped[bytes]
    expires: Mapped[datetime]

class Preview(Record):
    __tablename__="previews"
    owner: Mapped[UUID]=mapped_column(ForeignKey("user.id"))
    analysis_id: Mapped[UUID]=mapped_column(ForeignKey("analyses.id",ondelete="CASCADE"))
    application_id: Mapped[UUID|None]=mapped_column(ForeignKey("applications.id"))
    projection: Mapped[dict]
    digest: Mapped[str]
    expires: Mapped[datetime]
    card_expires: Mapped[datetime]
    search_allowed: Mapped[bool]
    cohort_allowed: Mapped[bool]
    application_revision: Mapped[int|None]
