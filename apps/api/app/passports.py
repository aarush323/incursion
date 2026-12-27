"""Candidate-controlled disclosure and employer-bound identity requests."""
from datetime import timedelta
from typing import Literal
from uuid import UUID,uuid4
import json
import secrets
from fastapi import APIRouter,HTTPException,Request
from pydantic import Field
from sqlalchemy import select,delete,update
from .config import DEMO,ISSUER,cipher
from .db import Analysis,Application,Batch,Card,DB,Event,Observation,Preview,Reveal,Role,Scope,Token,User,active,check,now,require
from .employer import assigned,current
from .identity import Actor,Body,COOKIE,allow,digest

router=APIRouter()
IdentityField=Literal["name","college"]

class Selection(Body):
    analysis_id:UUID
    application_id:UUID|None=None
    skills:list[str]=Field(max_length=10)
    days:int=Field(default=30,ge=1,le=90)
    search_allowed:bool=False
    cohort_allowed:bool=False

class Approval(Body):
    preview_id:UUID
    digest:str
    holder_public_jwk:dict
    identity:dict[IdentityField,str]=Field(default_factory=dict)

async def fresh(db,request):
    token=await require(db,Token,request.cookies[COOKIE])
    check(now()-token.created_at<timedelta(minutes=10),403,"Sign in again to confirm this action")

async def ownership(db,user,aid):
    allow(user,"candidate")
    analysis=await require(db,Analysis,aid)
    check(analysis.owner==user.id)
    scope=await require(db,Scope,analysis.scope_id,lock=True)
    active(scope)
    await db.refresh(analysis,with_for_update=True)
    check(not analysis.retired,409,"Evidence has changed")
    return analysis,scope

async def destination(db,owner,application_id):
    application=await require(db,Application,application_id,lock=True)
    check(application.owner==owner)
    role=await require(db,Role,application.role_id)
    manager=await require(db,User,role.manager)
    check(role.active and manager.is_active and manager.is_verified)
    return application,role,manager

def grounded_summary(output):
    """Sanitized reviewer-brief language for signed cards: bounded strings
    from the validated brief output plus closed limitation codes. Briefs
    carry no identity fields, so nothing here can disclose PII."""
    summary={}
    for key in ("narrative_en","narrative_hi"):
        value=output.get(key)
        if isinstance(value,str):
            text=value.strip()
            if text and text.isprintable():summary[key]=text[:2000]
    limits=output.get("limitations")
    if isinstance(limits,list):
        codes=sorted({code.strip() for code in limits if isinstance(code,str) and code.strip()})
        if codes:summary["limitations"]=codes
    return summary

@router.post("/cards/preview")
async def preview(body:Selection,user:Actor,db:DB):
    from .scoring import assess
    from .validation.skills import LEVEL_ANCHORS
    analysis,scope=await ownership(db,user,body.analysis_id)
    batch=await require(db,Batch,analysis.batch_id)
    check(batch.state in ("complete","partial"),409,"Collection is still running")
    skills=analysis.result["skills"]
    check(set(body.skills)<=skills.keys(),422,"Select demonstrated skills")
    selected={k:skills[k] for k in sorted(set(body.skills))} if analysis.disposition=="clear" else {}
    check(selected or analysis.disposition!="clear",422,"Choose a skill backed by evidence")
    proof={}
    events=await db.scalars(select(Observation.data).where(Observation.batch_id==batch.id))
    for row in events:
        proof[row["id"]]=(row["source"],row["stream"],row["authority"])
    shared=[]
    for skill,info in selected.items():
        level=info["level"]
        anchors=LEVEL_ANCHORS[skill]
        facts=sorted({proof[i] for i in info["evidence_ids"] if i in proof})
        shared.append({"skill":skill,"level":level,"independent_count":info["independent_count"],"basis":anchors["independent" if level==4 else "result" if level>=2 else "action"] if level else "Reviewed assessment","sources":[{"source":s,"stream":t,"authority":a} for s,t,a in facts]})
    expires=min(scope.expires,now()+timedelta(days=body.days))
    projection={"synthetic":DEMO,"skills":shared,"status":analysis.disposition,"partial":batch.state=="partial" or bool(analysis.result["gaps"]),"expires":int(expires.timestamp()),"audience":"public"}
    if analysis.disposition=="clear":
        from .inference.brief import Brief
        brief=await db.scalar(select(Brief).where(Brief.analysis_id==analysis.id))
        if brief:
            summary=grounded_summary(brief.output or {})
            if summary:projection["summary"]=summary
    revision=None
    if body.application_id:
        app,role,manager=await destination(db,user.id,body.application_id)
        revision=app.revision
        projection.update(audience="employer",organization=manager.label,role=role.title,version=role.version,assessment=assess(selected,role.requirements,role.cutoff))
    else:
        check(not body.search_allowed and not body.cohort_allowed,422,"Choose an application first")
    signature=digest(json.dumps(projection,sort_keys=True))
    p=Preview(id=uuid4(),owner=user.id,analysis_id=analysis.id,application_id=body.application_id,projection=projection,digest=signature,expires=now()+timedelta(minutes=10),card_expires=expires,search_allowed=body.search_allowed,cohort_allowed=body.cohort_allowed,application_revision=revision)
    db.add(p)
    return {"preview_id":p.id,"projection":projection,"digest":signature,"expires":p.expires}

def receipt(card):
    return {"handle":card.handle,"id":card.id,"token":card.token,"projection":card.projection,"expires":card.expires,"created":card.created,"application_id":card.application_id}

async def retire(db,card):
    card.revoked=True
    await db.execute(delete(Reveal).where(Reveal.card_id==card.id))
    if card.application_id:
        app=await require(db,Application,card.application_id,lock=True)
        if app.current_card==card.id:
            app.current_card=None
            app.stage="withdrawn"
            app.revision+=1
            app.search_allowed=app.cohort_allowed=False
            await db.execute(delete(Event).where(Event.application_id==app.id))

@router.post("/cards",status_code=201)
async def issue_card(body:Approval,request:Request,user:Actor,db:DB):
    from .trust import issue, ClaimError
    await fresh(db,request)
    p=await require(db,Preview,body.preview_id)
    check(p.owner==user.id and p.digest==body.digest)
    analysis,scope=await ownership(db,user,p.analysis_id)
    p=await require(db,Preview,p.id,lock=True)
    check(p.expires>now() and p.card_expires>now(),410,"Preview expired")
    old=await db.get(Card,p.id)
    if old:
        check(not old.revoked)
        return {**receipt(old),"disclosures":{},"reused":True}
    check(not body.identity or p.application_id,422,"Only include identity in employer requests")
    check(all(0<len(v.strip())<=120 and v.isprintable() for v in body.identity.values()),422,"Check identity fields")
    jwk=body.holder_public_jwk
    check(set(jwk)<= {"kty","crv","x","y","ext","key_ops","alg","use","kid"} and jwk.get("kty")=="EC" and jwk.get("crv")=="P-256",422,"Invalid wallet key")
    card=Card(id=p.id,owner=user.id,scope_id=scope.id,analysis_id=analysis.id,application_id=p.application_id,projection=p.projection,handle=secrets.token_urlsafe(24),expires=p.card_expires,created=now())
    if p.application_id:
        app,role,org=await destination(db,user.id,p.application_id)
        check(app.revision==p.application_revision and org.label==p.projection["organization"],409,"Preview again to share")
        if app.current_card:await retire(db,await require(db,Card,app.current_card))
        app.current_card=card.id
        app.stage="submitted"
        app.search_allowed=p.search_allowed
        app.cohort_allowed=p.cohort_allowed
        app.revision+=1
    timestamp=int(card.created.timestamp())
    payload={"iss":ISSUER,"iat":timestamp,"nbf":timestamp,"exp":int(card.expires.timestamp()),"jti":str(uuid4()),"card_id":card.handle,"projection":p.projection,"fields":sorted(body.identity)}
    try:
        result=issue(payload,body.identity,jwk,issuer=ISSUER)
    except (ClaimError,TypeError,ValueError,KeyError):
        raise HTTPException(422,"Unable to bind this wallet")
    card.token=result["token"]
    active(scope)
    check(p.expires>now() and card.expires>now(),410,"Preview expired")
    db.add(card)
    return {**receipt(card),"disclosures":result["disclosures"]}

@router.get("/cards")
async def wallet(user:Actor,db:DB):
    allow(user,"candidate")
    cards=await db.scalars(select(Card).join(Scope,Card.scope_id==Scope.id).join(Analysis,Card.analysis_id==Analysis.id).where(Card.owner==user.id,~Card.revoked,Card.expires>now(),~Scope.revoked,Scope.expires>now(),~Analysis.retired).order_by(Card.created.desc()))
    return [receipt(c) for c in cards]

@router.delete("/cards/{cid}",status_code=204)
async def revoke(cid:UUID,user:Actor,db:DB):
    card=await require(db,Card,cid,lock=True)
    check(card.owner==user.id)
    if not card.revoked:await retire(db,card)

@router.get("/public/keys")
async def keys():
    from .trust import public_jwk
    return {"issuer":ISSUER,"keys":[public_jwk()]}

async def public(db,handle):
    return await db.scalar(select(Card).join(Scope,Card.scope_id==Scope.id).join(Analysis,Card.analysis_id==Analysis.id).where(Card.handle==handle,Card.application_id.is_(None),~Card.revoked,Card.expires>now(),~Scope.revoked,Scope.expires>now(),~Analysis.retired))

@router.get("/public/cards/{handle}")
async def public_card(handle:str,db:DB):
    card=await public(db,handle)
    check(card,404,"This passport is unavailable")
    return {"token":card.token,"checked_at":now()}

@router.get("/public/status/{handle}")
async def status(handle:str,db:DB):
    return {"state":"active" if await public(db,handle) else "unavailable","checked_at":now()}

class Fields(Body):
    fields:list[IdentityField]=Field(min_length=1,max_length=2)
class RevealRequest(Fields):
    purpose:Literal["interview_coordination","credential_check"]

@router.post("/applications/{alias}/reveal-requests")
async def request_identity(alias:UUID,body:RevealRequest,user:Actor,db:DB):
    from .trust import verify
    app,card=await assigned(db,user,alias,True)
    check(set(body.fields)<=set(verify(card.token,issuer=ISSUER).get("fields",[])),422,"Requested fields are unavailable")
    existing=await db.scalar(select(Reveal).where(Reveal.card_id==card.id,Reveal.expires>now(),Reveal.status.in_(("pending","approved"))))
    check(not existing,409,"A request is already active")
    db.add(Reveal(card_id=card.id,manager=user.id,fields=sorted(set(body.fields)),purpose=body.purpose,expires=min(card.expires,now()+timedelta(days=7))))
    return {"status":"pending"}

@router.get("/me/requests")
async def requests(user:Actor,db:DB):
    allow(user,"candidate")
    items=await db.execute(select(Reveal,Card).join(Card,Card.id==Reveal.card_id).join(Scope,Scope.id==Card.scope_id).where(Card.owner==user.id,~Card.revoked,Scope.expires>now(),~Scope.revoked,Reveal.expires>now(),Reveal.status.in_(("pending","approved"))))
    return [{"id":r.id,"card_id":c.id,"organization":c.projection["organization"],"role":c.projection["role"],"purpose":r.purpose,"fields":r.fields,"expires":r.expires,"status":r.status} for r,c in items]

async def requested(db,user,rid):
    reveal=await require(db,Reveal,rid,lock=True)
    card=await require(db,Card,reveal.card_id)
    check(card.owner==user.id and reveal.expires>now())
    app=await require(db,Application,card.application_id)
    check(app.current_card==card.id)
    await current(db,app)
    return reveal,card

def audience(r,c):return f"{ISSUER}/{r.manager}/{c.application_id}/{r.id}"

@router.post("/reveal-requests/{rid}/challenge")
async def challenge(rid:UUID,body:Fields,user:Actor,db:DB,request:Request):
    await fresh(db,request)
    r,c=await requested(db,user,rid)
    check(r.status=="pending" and set(body.fields)<=set(r.fields),409,"Request changed")
    value=secrets.token_urlsafe(32)
    r.fields=sorted(set(body.fields))
    r.nonce_hash=digest(value)
    r.challenge_end=now()+timedelta(seconds=120)
    return {"nonce":value,"audience":audience(r,c),"fields":r.fields}

class Presentation(Body):
    presentation:str=Field(max_length=64000)
    nonce:str=Field(max_length=64)

@router.post("/reveal-requests/{rid}/present")
async def present(rid:UUID,body:Presentation,user:Actor,db:DB,request:Request):
    from .trust import verify_presentation
    await fresh(db,request)
    r,c=await requested(db,user,rid)
    check(r.status=="pending" and r.nonce_hash==digest(body.nonce) and r.challenge_end>now(),409,"Request expired or already used")
    try:identity=verify_presentation(body.presentation,c.token,audience(r,c),body.nonce,issuer=ISSUER)
    except Exception:raise HTTPException(422,"Presentation could not be verified")
    check(set(identity)==set(r.fields),422,"Field selection changed")
    r.nonce_hash=None
    r.encrypted=cipher.encrypt(json.dumps(identity).encode())
    r.expires=min(r.expires,now()+timedelta(hours=24))
    r.status="approved"
    return {"status":r.status,"expires":r.expires}

@router.delete("/reveal-requests/{rid}",status_code=204)
async def deny(rid:UUID,user:Actor,db:DB):
    r,_=await requested(db,user,rid)
    r.status="revoked"
    r.encrypted=r.nonce_hash=None

@router.get("/applications/{alias}/identity")
async def identity(alias:UUID,user:Actor,db:DB,request:Request):
    await fresh(db,request)
    _,card=await assigned(db,user,alias)
    r=await db.scalar(select(Reveal).where(Reveal.manager==user.id,Reveal.card_id==card.id,Reveal.expires>now(),Reveal.status=="approved"))
    check(r and r.encrypted,404,"No active disclosure")
    return {"fields":json.loads(cipher.decrypt(r.encrypted)),"expires":r.expires,"assurance":"self_report"}

_evaluation_report:dict|None=None

@router.get("/public/evaluation")
async def public_evaluation():
    """Measured RP-4 holdout metrics over the frozen synthetic benchmark.

    The report is deterministic: the same frozen rules and seeds reproduce
    the same counts, so it is computed once per process and cached. Only
    aggregate counts and rates are published; per-profile labels stay in the
    evaluator and are never returned here.
    """
    global _evaluation_report
    if _evaluation_report is None:
        from .evaluation.run import measured_report
        _evaluation_report=measured_report()
    return {"report":_evaluation_report,"checked_at":now()}
