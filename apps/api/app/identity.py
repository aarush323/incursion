from collections import defaultdict, deque
from datetime import timedelta
import hashlib
import secrets
from time import monotonic
from types import SimpleNamespace
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Request, Response
from fastapi_users import BaseUserManager, UUIDIDMixin, schemas
from fastapi_users.authentication.strategy.db import DatabaseStrategy
from fastapi_users_db_sqlalchemy import SQLAlchemyUserDatabase
from fastapi_users_db_sqlalchemy.access_token import SQLAlchemyAccessTokenDatabase
from pydantic import BaseModel, SecretStr, Field, ConfigDict
from sqlalchemy import text

from .config import DEMO, settings
from .db import DB, Token, User, check, now

router=APIRouter()
COOKIE="fieldmark_session"
SECURE=settings.field_origin.startswith("https://")
class Body(BaseModel):
    model_config=ConfigDict(extra="forbid")
class Credentials(Body):
    email:str=Field(min_length=3,max_length=255)
    password:SecretStr=Field(min_length=8,max_length=256)
class NewUser(schemas.BaseUserCreate):
    label:str
    kind:Literal["candidate","manager","reviewer"]

class UserManager(UUIDIDMixin, BaseUserManager[User,UUID]):
    pass

def manager(db): return UserManager(SQLAlchemyUserDatabase(db,User))
def strategy(db): return DatabaseStrategy(SQLAlchemyAccessTokenDatabase(db,Token),lifetime_seconds=28800)
def digest(value): return hashlib.sha256(value.encode()).hexdigest()

def profile(u):
    return {"alias":u.label,"kind":u.kind,"verified":u.is_verified,"synthetic":DEMO}

async def context(db, user_id:UUID):
    await db.execute(text("SELECT set_config('app.owner',:u,true)"),{"u":str(user_id)})

async def principal(request:Request,db:DB):
    token=request.cookies.get(COOKIE)
    check(token,401,"Sign in required")
    user=await strategy(db).read_token(token,manager(db))
    check(user and user.is_active and user.is_verified,401,"Session expired")
    session=await db.get(Token,token)
    check(session and now()-session.seen<timedelta(minutes=30),401,"Session expired")
    if now()-session.seen>timedelta(minutes=1):
        session.seen=now()
    await context(db,user.id)
    return user

Actor=Annotated[User,Depends(principal,scope="function")]
def allow(u,kind):
    check(u.kind==kind,403,"Unavailable for this account")

def nonce(response):
    value=secrets.token_urlsafe(32)
    response.set_cookie("fm_csrf",value,path="/",secure=SECURE,samesite="strict")
    return value

@router.get("/csrf")
async def csrf(request:Request,response:Response):
    return {"token":request.cookies.get("fm_csrf") or nonce(response)}

_attempts:dict[str,deque]=defaultdict(deque)
@router.post("/login")
async def login(body:Credentials, request:Request,response:Response,db:DB):
    key=digest(body.email.lower().strip())
    attempts=_attempts[key]
    while attempts and attempts[0]<monotonic()-60: attempts.popleft()
    check(len(attempts)<8,429,"Try again in a minute")
    attempts.append(monotonic())
    u=await manager(db).authenticate(SimpleNamespace(username=body.email.strip(),password=body.password.get_secret_value()))
    check(u and u.is_active and u.is_verified,401,"Check your sign-in details")
    old=request.cookies.get(COOKIE)
    if old: await strategy(db).destroy_token(old,u)
    token=await strategy(db).write_token(u)
    response.set_cookie(COOKIE,token,path="/",httponly=True,secure=SECURE,samesite="lax",max_age=28800)
    nonce(response)
    _attempts.pop(key,None)
    return profile(u)

@router.get("/me")
async def me(user:Actor): return profile(user)
@router.post("/logout")
async def logout(user:Actor,db:DB,request:Request,response:Response):
    await strategy(db).destroy_token(request.cookies[COOKIE],user)
    response.delete_cookie(COOKIE)
    response.delete_cookie("fm_csrf")
    return {"ok":True}
