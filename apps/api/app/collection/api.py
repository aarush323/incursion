import asyncio
from datetime import timedelta
from typing import Literal,Annotated
from uuid import UUID
import json
from fastapi import APIRouter, Header, Form, UploadFile
from pydantic import Field
from sqlalchemy import select, delete,update
from sqlalchemy.dialects.postgresql import insert
from .decision_map import decision_pair
from .replay import PUBLIC_EXAMPLES
from ..config import DEMO,cipher
from ..db import Scope,Analysis,AnalysisPlan,Batch,Job,Observation,Suggestion,Target,Review,Card,Reveal,Event,Application,DB,active,check,now,require
from ..identity import Actor,Body,allow,context

router=APIRouter()
FIXTURES={"rings","github","codeforces","huggingface"}
SOURCES={"github","gitlab","codeforces","atcoder","kaggle","huggingface","pypi","leetcode","codechef"}
_DRAFT_KEYS={"predicate","source","issuer","record","holder","validity","proof","outcome","organizer_confirmed"}
_COUNT_KEYS={"easy","medium","hard","solved","rating"}

def _public_drafts(drafts):
    if not isinstance(drafts,list): return []
    return [dict(draft) for draft in drafts if isinstance(draft,dict) and set(draft)<=_DRAFT_KEYS]

def _public_counts(counts):
    if not isinstance(counts,dict) or not counts or not set(counts)<=_COUNT_KEYS: return None
    if not all(isinstance(value,int) and not isinstance(value,bool) and value>=0 for value in counts.values()): return None
    return dict(counts)

class Source(Body):
    source:str
    locator:str=Field(min_length=1,max_length=1024)
class Consent(Body):
    targets:list[Source]=Field(min_length=1,max_length=20)
    days:int=Field(default=90,ge=1,le=3650)
    expires_days:int=Field(default=30,ge=1,le=365)
    inference_allowed:bool=False

class Start(Body):
    scope_id:UUID
    skills:list[str]=Field(default_factory=list,max_length=7)
    summary_disclosure:str|None=None
    claims:list[Literal["authored_change","reviewed_change","merged_change","published_release","recovered_failure","solved_problem","implemented_cache","distributed_operation","trained_model","achieved_result","holds_credential","improved_metric"]]=Field(default_factory=list,max_length=12)

@router.post("/collection/intake")
async def intake(db:DB,user:Actor,file:UploadFile,kind:Annotated[str,Form()]):
    from .intake import extract
    allow(user,"candidate")
    data=await file.read(10*1024**2+1)
    check(len(data)<=10*1024**2,413,"File too large")
    try:
        result=await asyncio.to_thread(extract,data,kind,file.filename or "",file.content_type or "")
    except ValueError:
        check(False,422,"Unsupported or unreadable document")
    options=[]
    for item in result.get("suggestions",[]):
        if item["source"] not in SOURCES: continue
        target=Target(owner=user.id,source=item["source"],locator=cipher.encrypt(item["locator"].encode()),expires=now()+timedelta(minutes=15))
        db.add(target)
        await db.flush()
        options.append({"source":target.source,"target_id":target.id})
    drafts=_public_drafts(result.get("claim_drafts",[]))
    payload={"suggestions":options,"tags":result.get("claim_tags",[]),"warnings":result.get("warnings",[]),"claim_drafts":drafts}
    counts=_public_counts(result.get("proposed_counts"))
    if counts is not None: payload["proposed_counts"]=counts
    return payload

@router.post("/collection/scopes",status_code=201)
async def authorize(body:Consent,user:Actor,db:DB):
    allow(user,"candidate")
    check(len({t.source for t in body.targets})==len(body.targets),422,"Choose each source once")
    end=now()
    expires=end+timedelta(days=body.expires_days)
    targets=[]
    for t in body.targets:
        source,locator=t.source,t.locator.strip()
        if DEMO:
            check(source in FIXTURES and locator in PUBLIC_EXAMPLES,422,"Choose a synthetic source")
        else:
            check(source in SOURCES,422,"Unavailable integration")
            if locator.startswith("intake:"):
                try: ref=UUID(locator[7:])
                except ValueError:check(False,422,"Invalid reference")
                saved=await require(db,Target,ref)
                check(saved.owner==user.id and saved.source==source and saved.expires>end)
                locator=cipher.decrypt(saved.locator).decode()
            if source in {"leetcode","codechef"}:
                check(locator.isdecimal() and len(locator)<7,422,"Enter a solved count")
                locator=json.dumps({"solved":int(locator),"easy":None,"medium":None,"hard":None,"rating":None})
            else:
                check(locator and not any(c in locator for c in "@?#\\\n\r"),422,"Enter a public profile or repository")
        target=Target(owner=user.id,source=source,locator=cipher.encrypt(locator.encode()),expires=expires)
        db.add(target)
        await db.flush()
        targets.append(str(target.id))
    scope=Scope(owner=user.id,targets=targets,expires=expires,start_at=end-timedelta(days=body.days),end_at=end,inference_allowed=body.inference_allowed)
    db.add(scope)
    await db.flush()
    return {"scope_id":scope.id,"expires_at":expires}

@router.post("/collection/batches",status_code=202)
async def start(body:Start,user:Actor,db:DB,idempotency_key:Annotated[UUID,Header()]):
    allow(user,"candidate")
    scope=await require(db,Scope,body.scope_id,lock=True)
    check(scope.owner==user.id)
    active(scope)
    from ..inference import SKILLS
    from ..inference.client import BRIEF_DISCLOSURE_VERSION
    check(len(set(body.skills)) == len(body.skills) and set(body.skills) <= set(SKILLS),422,"Choose valid skill tags")
    check(not body.skills or scope.inference_allowed,403,"Skill checks require consent")
    check(body.summary_disclosure in (None,BRIEF_DISCLOSURE_VERSION),409,"Review the current summary disclosure")
    prior=await db.scalar(select(Batch).where(Batch.owner==user.id,Batch.request_key==idempotency_key))
    if prior:
        check(prior.scope_id==scope.id and prior.claims==[{"predicate":c} for c in body.claims],409,"Conflicting request")
        plan=await db.get(AnalysisPlan,prior.id)
        check((plan.skills if plan else [])==body.skills and (plan.disclosure if plan else None)==body.summary_disclosure,409,"Conflicting analysis request")
        return {"batch_id":prior.id}
    existing=await db.scalar(select(Batch).where(Batch.scope_id==scope.id,Batch.state.in_(["queued","running","deferred"])))
    check(not existing,409,"Collection is already running")
    progress=[]
    for ref in scope.targets:
        target=await require(db,Target,UUID(ref))
        progress.append({"source":target.source,"state":"queued","count":0,"gaps":[]})
    batch=Batch(owner=user.id,scope_id=scope.id,request_key=idempotency_key,progress=progress,claims=[{"predicate":c} for c in body.claims])
    db.add(batch)
    await db.flush()
    db.add(AnalysisPlan(batch_id=batch.id,skills=body.skills,disclosure=body.summary_disclosure,
        relevance="queued" if body.skills else "not_requested",
        brief="queued" if body.summary_disclosure else "not_requested"))
    db.add(Job(owner=user.id,batch_id=batch.id))
    return {"batch_id":batch.id}

@router.get("/collection/batches/{bid}")
async def get_batch(bid:UUID,user:Actor,db:DB):
    batch=await require(db,Batch,bid)
    check(batch.owner==user.id)
    active(await require(db,Scope,batch.scope_id))
    analysis=await db.scalar(select(Analysis.id).where(Analysis.batch_id==bid,Analysis.retired.is_(False)))
    return {"id":batch.id,"status":batch.state,"progress":batch.progress,"revision":batch.revision,"analysis_id":analysis,"scope_id":batch.scope_id}

@router.get("/analyses")
async def history(user:Actor,db:DB):
    allow(user,"candidate")
    result=await db.execute(select(Batch,Analysis,Scope).join(Scope,Scope.id==Batch.scope_id).outerjoin(Analysis,(Analysis.batch_id==Batch.id)&(Analysis.retired.is_(False))).where(Batch.owner==user.id,Scope.revoked.is_(False),Scope.expires>now()).order_by(Batch.created.desc()))
    return [{"batch_id":b.id,"scope_id":s.id,"expires":s.expires,"created":b.created,"status":b.state,"progress":b.progress,"analysis_id":a.id if a else None,"disposition":a.disposition if a else None,"skills":list(a.result.get("skills",{})) if a else []} for b,a,s in result]

@router.get("/analyses/{aid}/activity")
async def activity(aid:UUID,user:Actor,db:DB):
    from sqlalchemy import func
    from ..inference.brief import Brief
    allow(user,"candidate")
    analysis=await require(db,Analysis,aid)
    check(analysis.owner==user.id and not analysis.retired)
    active(await require(db,Scope,analysis.scope_id))
    plan=await db.get(AnalysisPlan,analysis.batch_id)
    current=plan is not None and plan.analysis_id==aid
    counts={}
    if current:
        rows=await db.execute(select(Suggestion.skill,Suggestion.decision,func.count()).where(
            Suggestion.batch_id==analysis.batch_id,Suggestion.revision==analysis.revision
        ).group_by(Suggestion.skill,Suggestion.decision))
        for skill,decision,count in rows:
            counts.setdefault(skill,{})[decision]=count
    has_brief=await db.scalar(select(Brief.id).where(Brief.analysis_id==aid))
    return {
        "brief":"ready" if has_brief else plan.brief if current else "not_requested",
        "relevance":plan.relevance if current else "not_requested",
        "skills":plan.skills if current else [],
        "counts":counts,
    }

@router.get("/analyses/{aid}")
async def details(aid:UUID,user:Actor,db:DB):
    a=await require(db,Analysis,aid)
    check(a.owner==user.id and not a.retired)
    scope=await require(db,Scope,a.scope_id)
    active(scope)
    batch=await require(db,Batch,a.batch_id)
    check(batch.owner==user.id)
    events=(await db.scalars(select(Observation.data).where(Observation.batch_id==a.batch_id).order_by(Observation.created))).all()
    return {"id":a.id,"created":a.created,"scope_id":a.scope_id,"revision":a.revision,"batch_id":a.batch_id,"batch_revision":batch.revision,"inference_allowed":scope.inference_allowed,"report":a.result,"events":events}

async def purge(db,scope):
    scope.revoked=True
    cards=select(Card.id).where(Card.scope_id==scope.id)
    linked=select(Application.id).where(Application.current_card.in_(cards))
    await db.execute(delete(Event).where(Event.application_id.in_(linked)))
    await db.execute(update(Application).where(Application.current_card.in_(cards)).values(stage="withdrawn",current_card=None,search_allowed=False,cohort_allowed=False))
    await db.execute(delete(Job).where(Job.batch_id.in_(select(Batch.id).where(Batch.scope_id==scope.id))))
    await db.execute(delete(Batch).where(Batch.scope_id==scope.id))
    await db.execute(delete(Target).where(Target.id.in_([UUID(i) for i in scope.targets])))
    scope.targets=[]

@router.delete("/collection/scopes/{sid}",status_code=204)
async def revoke(sid:UUID,user:Actor,db:DB):
    scope=await require(db,Scope,sid,lock=True)
    check(scope.owner==user.id)
    if not scope.revoked: await purge(db,scope)

class ReviewResult(Body):
    outcome:Literal["clear","flagged","insufficient"]
    reason:Literal["corroborated","duplicate_delivery","conflicting_evidence","insufficient","authorized_automation"]
    evidence_ids:list[str]=Field(min_length=1,max_length=30)

@router.get("/reviews")
async def reviews(user:Actor,db:DB):
    allow(user,"reviewer")
    result=await db.execute(select(Review,Analysis).join(Analysis,Review.analysis_id==Analysis.id).join(Scope,Scope.id==Analysis.scope_id).where(Review.decision.is_(None),Scope.expires>now(),Scope.revoked.is_(False),Analysis.owner!=user.id,Analysis.retired.is_(False)).order_by(Review.created))
    return [{"id":r.id,"created":r.created,"disposition":a.disposition,"findings":a.result["findings"],"nodes":a.result["nodes"]} for r,a in result if r.assigned in (None,user.id)]

@router.post("/reviews/{rid}/decision")
async def adjudicate(rid:UUID,body:ReviewResult,user:Actor,db:DB):
    allow(user,"reviewer")
    review=await require(db,Review,rid,lock=True)
    a=await require(db,Analysis,review.analysis_id,lock=True)
    check(a.owner!=user.id and review.assigned in (None,user.id))
    active(await require(db,Scope,a.scope_id))
    check(not a.retired and review.decision is None,409,"Already resolved")
    refs={str(v) for f in a.result["findings"] for v in f.get("evidence_ids",[])}|{str(v["id"]) for v in a.result["nodes"]}
    check(set(body.evidence_ids)<=refs,422,"Select cited evidence")
    check((body.outcome,body.reason) in {("clear","corroborated"),("clear","authorized_automation"),("flagged","duplicate_delivery"),("flagged","conflicting_evidence"),("insufficient","insufficient")},422,"Decision needs a matching reason")
    review.assigned=user.id
    review.resolved=now()
    review.decision=body.outcome
    review.reason=body.reason
    a.retired=True
    await db.execute(update(Card).where(Card.analysis_id==a.id).values(revoked=True))
    decision="review" if body.outcome=="insufficient" else body.outcome
    new=Analysis(scope_id=a.scope_id,batch_id=a.batch_id,owner=a.owner,revision=a.revision+1,disposition=decision,result={**a.result,"disposition":decision,"review":body.model_dump()})
    db.add(new)
    await db.flush()
    # The successor is the batch's current analysis, and a "review" disposition
    # only stays actionable with an open case; without one the loop dead-ends.
    plan=await db.get(AnalysisPlan,a.batch_id)
    if plan: plan.analysis_id=new.id
    if decision=="review": db.add(Review(analysis_id=new.id))
    return {"status":decision}

class Selection(Body):
    revision:int=Field(ge=0)
    skills:list[str]=Field(min_length=1,max_length=7)

@router.post("/collection/batches/{bid}/suggestions")
async def suggestions(bid:UUID,body:Selection,user:Actor,db:DB):
    from ..inference import SKILLS
    from ..inference.jev import JevClient, MODEL
    from ..inference.relevance import DecisionRun, resolve
    allow(user,"candidate")
    check(len(set(body.skills))==len(body.skills) and set(body.skills)<=set(SKILLS),422,"Choose suggested skills")
    batch=await require(db,Batch,bid)
    check(batch.owner==user.id)
    scope=await require(db,Scope,batch.scope_id)
    check(scope.owner==user.id)
    active(scope)
    check(scope.inference_allowed,403,"Inference is not allowed for this scope")
    check(batch.state in ("complete","partial"),409,"Collection is not ready")
    check(batch.revision==body.revision,409,"Check the latest collection before requesting suggestions")
    rows=(await db.execute(select(Observation.id,Observation.data).where(Observation.batch_id==bid).order_by(Observation.created,Observation.id))).all()
    pairs=[]
    for observation_id,data in rows:
        pair=decision_pair(data)
        if not pair: continue
        signal,outcome=pair
        pairs.extend((observation_id,skill,signal,outcome) for skill in body.skills)
    owner,scope_id=user.id,scope.id
    await db.commit()

    async def authorize_group():
        # Release the connection before every provider call. Each new group
        # needs fresh authorization, including after a slow provider response.
        db.expire_all()
        await context(db,owner)
        grant=await require(db,Scope,scope_id)
        check(grant.owner==owner)
        active(grant)
        check(grant.inference_allowed,403,"Inference is not allowed for this scope")
        latest=await require(db,Batch,bid)
        check(latest.owner==owner and latest.scope_id==scope_id)
        check(latest.state in ("complete","partial") and latest.revision==body.revision,409,"Check the latest collection before requesting suggestions")
        await db.commit()

    async with JevClient() as client:
        run=DecisionRun(client,[pair[1:] for pair in pairs],authorize_group)
        resolved=await resolve(run)
        enabled=client.enabled
    db.expire_all()
    await context(db,owner)
    validated=[(pair,resolved[pair[1:]]) for pair in pairs if pair[1:] in resolved]
    # Consent and revision are rechecked after every outcome, including runs
    # where all model calls failed, before anything is stored or returned.
    scope=await require(db,Scope,scope_id,lock=True)
    check(scope.owner==owner)
    active(scope)
    check(scope.inference_allowed,403,"Inference is not allowed for this scope")
    current=await require(db,Batch,bid,lock=True)
    check(current.owner==owner)
    check(current.state in ("complete","partial"),409,"Collection is not ready")
    check(current.revision==body.revision,409,"Check the latest collection before requesting suggestions")
    if validated:
        await db.execute(insert(Suggestion).values([
            {"scope_id":scope.id,"batch_id":current.id,"revision":current.revision,"observation_id":pair[0],"skill":pair[1],"decision":decision,"model_config_version":MODEL+":decision-v1"}
            for pair,decision in validated
        ]).on_conflict_do_nothing())
    items=[{"observation_id":str(pair[0]),"skill":pair[1],"decision":decision} for pair,decision in validated]
    inference="model" if validated else "disabled" if not enabled else "unresolved"
    return {"inference":inference,"items":items,"unresolved_count":len(pairs)-len(items)}

