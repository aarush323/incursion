import asyncio
import logging
import secrets
from contextlib import asynccontextmanager
from datetime import timedelta
from fastapi import FastAPI,Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy import select,delete,update,text
from sqlalchemy.exc import IntegrityError
from . import identity,employer,passports
from .collection.api import router,purge
from .collection.worker import worker
from .inference.brief import router as briefs
from .config import settings,DEMO
from .db import DB,sessions,Scope,Reveal,Target,Token,now,engine

async def sweep():
    while True:
        try:
            async with sessions.begin() as db:
                scopes=await db.scalars(select(Scope).where(~Scope.revoked,Scope.expires<=now()).with_for_update(skip_locked=True).limit(20))
                for scope in scopes:
                    await identity.context(db,scope.owner)
                    await purge(db,scope)
                await db.execute(delete(Target).where(Target.expires<=now()))
                await db.execute(update(Reveal).where(Reveal.expires<=now(),Reveal.status.in_(("pending","approved"))).values(encrypted=None,status="expired",nonce_hash=None))
                await db.execute(delete(Token).where(Token.created_at<now()-timedelta(hours=8)))
        except Exception as error:
            logging.warning("Retention sweep failed (%s)",type(error).__name__)
        await asyncio.sleep(60)

@asynccontextmanager
async def lifespan(app):
    tasks=[asyncio.create_task(f()) for f in (worker,sweep)]
    yield
    for task in tasks:task.cancel()
    await asyncio.gather(*tasks,return_exceptions=True)
    await engine.dispose()

app=FastAPI(lifespan=lifespan,docs_url=None,redoc_url=None,openapi_url=None)
@app.middleware("http")
async def guard(request:Request,call_next):
    if request.method not in ("GET","HEAD"):
        cookie=request.cookies.get("fm_csrf","")
        origin=request.headers.get("origin")
        local=settings.field_origin.replace("://127.0.0.1","://localhost",1)
        if origin not in {settings.field_origin, local} or not cookie or not secrets.compare_digest(cookie.encode(),request.headers.get("x-csrf-token","").encode()):
            return JSONResponse({"detail":"Refresh the page and try again"},403)
        if int(request.headers.get("content-length") or 0)>11*1024*1024:
            return JSONResponse({"detail":"File too large"},413)
    response=await call_next(request)
    response.headers.update({"Cache-Control":"private, no-store","X-Content-Type-Options":"nosniff","Referrer-Policy":"no-referrer","X-Robots-Tag":"noindex"})
    return response

@app.exception_handler(RequestValidationError)
async def invalid(_,error):
    return JSONResponse({"detail":"Check your input and try again"},422)
@app.exception_handler(IntegrityError)
async def conflict(_,error):
    return JSONResponse({"detail":"This record changed. Refresh and try again."},409)
@app.get("/v1/health")
async def health(db:DB):
    await db.execute(text("SELECT 1"))
    return {"synthetic":DEMO,"status":"ok"}

app.include_router(identity.router,prefix="/v1/auth")
for group in [router,briefs,employer.router,passports.router]:
    app.include_router(group,prefix="/v1")
