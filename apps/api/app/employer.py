import json
import secrets
from datetime import timedelta
from uuid import UUID
from typing import Literal
from fastapi import APIRouter,HTTPException
from pydantic import Field
from sqlalchemy import delete,select
from .config import ISSUER,cipher
from .db import Application,Card,Role,Invitation,Event,Reveal,Scope,User,Analysis,DB,now,check,require,active
from .identity import Actor,Body,allow,digest
from .scoring.taxonomy import CANONICAL_SKILLS

router=APIRouter()

class Requirement(Body):
    skill:str
    target:int=Field(ge=1,le=4)
    weight:int=Field(ge=1,le=100)
    required:bool
    locked:bool=False

class JobDescription(Body):
    jd:str=Field(min_length=1,max_length=100000)

class WeightDecision(Body):
    skill:str
    priority:Literal[1,3,5]|None=None
    locked:bool=False
    current:int|None=Field(default=None,ge=1,le=100)

class WeightPreview(Body):
    jd:str=Field(min_length=1,max_length=100000)
    rows:list[WeightDecision]=Field(min_length=1,max_length=10)

class Publish(Body):
    title:str=Field(min_length=1,max_length=100)
    requirements:list[Requirement]=Field(min_length=1,max_length=10)
    cutoff:float|None=Field(default=None,ge=0,le=100)
    parent:UUID|None=None

class Code(Body):
    code:str=Field(min_length=24,max_length=128)

def role_data(role):
    return {"id":role.id,"title":role.title,"version":role.version,"requirements":role.requirements,"cutoff":role.cutoff,"created":role.created}

async def managed(db,user,rid):
    allow(user,"manager")
    role=await require(db,Role,rid)
    check(role.manager==user.id and role.active)
    return role

@router.post("/roles/extract")
async def extract(body:JobDescription,user:Actor):
    from .scoring import extract
    allow(user,"manager")
    try:return extract(body.jd)
    except ValueError:raise HTTPException(422,"Select requirements manually")

@router.post("/roles/priorities")
async def priorities(body:JobDescription,user:Actor):
    from .inference.jev import JevClient
    from .scoring import priorities_from_importance,sanitized_cues
    allow(user,"manager")
    try:items=sanitized_cues(body.jd)["items"]
    except ValueError:raise HTTPException(422,"Select requirements manually")
    fallback=priorities_from_importance(items)
    async with JevClient() as client:
        result=await client.priorities(items)
    if result.state=="ok":return {"inference":"model","priorities":result.priorities}
    if result.state=="disabled":return {"inference":"disabled","priorities":fallback}
    return {"inference":"unresolved","priorities":fallback}

@router.post("/roles/weights")
async def weights(body:WeightPreview,user:Actor):
    from .scoring import sanitized_cues,weights_preview
    from .scoring.taxonomy import SKILL_INDEX
    allow(user,"manager")
    skills=[row.skill for row in body.rows]
    if len(set(skills))!=len(skills) or not set(skills)<=set(CANONICAL_SKILLS):
        raise HTTPException(422,"Choose unique skills from the engineering dictionary")
    if any(row.locked and row.current is None for row in body.rows):
        raise HTTPException(422,"Enter a weight for every locked skill")
    ordered=sorted(body.rows,key=lambda row:SKILL_INDEX[row.skill])
    explicit=["priority" in row.model_fields_set for row in ordered]
    if all(explicit):
        resolved=[row.priority for row in ordered]
        source="confirmed"
    elif any(explicit):
        raise HTTPException(422,"Confirm all priorities together")
    else:
        response=await priorities(JobDescription(jd=body.jd),user)
        items=sanitized_cues(body.jd)["items"]
        by_skill=dict(zip((item["skill"] for item in items), response["priorities"],strict=True))
        resolved=[by_skill.get(row.skill) for row in ordered]
        source=response["inference"]
    locked=[row.current if row.locked else None for row in ordered]
    preview=weights_preview(resolved,locked)
    if preview["state"]=="stuck":
        return {"inference":source,"state":"stuck","rows":None,"unresolved":[skill for skill,priority in zip([row.skill for row in ordered],resolved) if priority is None]}
    if preview["state"]=="invalid":
        return {"inference":source,"state":"invalid","rows":None,"error":preview["error"]}
    return {"inference":source,"state":"ready","rows":[{"skill":row.skill,"priority":decision["priority"],"weight":decision["weight"],"locked":decision["locked"],"reason":decision["reason"]} for row,decision in zip(ordered,preview["rows"])]}

@router.post("/roles",status_code=201)
async def publish(body:Publish,user:Actor,db:DB):
    allow(user,"manager")
    skills={r.skill for r in body.requirements}
    check(body.title.strip() and skills.issubset(CANONICAL_SKILLS) and len(skills)==len(body.requirements) and sum(r.weight for r in body.requirements)==100,422,"Use unique skills and weights totaling 100")
    version=1
    if body.parent:
        parent=await managed(db,user,body.parent)
        version=parent.version+1
    role=Role(manager=user.id,title=body.title.strip(),requirements=[r.model_dump() for r in body.requirements],cutoff=body.cutoff,parent=body.parent,version=version)
    db.add(role)
    await db.flush()
    return role_data(role)

@router.get("/roles")
async def roles(user:Actor,db:DB):
    allow(user,"manager")
    return [role_data(r) for r in await db.scalars(select(Role).where(Role.manager==user.id,Role.active).order_by(Role.created.desc()))]

@router.post("/roles/{rid}/invite")
async def invite(rid:UUID,user:Actor,db:DB):
    await managed(db,user,rid)
    code=secrets.token_urlsafe(32)
    expires=now()+timedelta(days=7)
    db.add(Invitation(role_id=rid,digest=digest(code),expires=expires))
    return {"code":code,"expires":expires}

@router.post("/invitations/{action}")
async def invitation(action:Literal["preview","accept"],body:Code,user:Actor,db:DB):
    allow(user,"candidate")
    item=await db.scalar(select(Invitation).where(Invitation.digest==digest(body.code)).with_for_update())
    check(item and item.expires>now() and item.redeemed in (None,user.id),404,"This invitation is unavailable")
    role=await require(db,Role,item.role_id)
    check(role.active)
    org=await require(db,User,role.manager)
    data={**role_data(role),"organization":org.label}
    if action=="accept":
        item.redeemed=user.id
        current=await db.scalar(select(Application).where(Application.owner==user.id,Application.role_id==role.id))
        if not current:
            current=Application(owner=user.id,role_id=role.id)
            db.add(current)
            await db.flush()
        data["application_id"]=current.id
    return data

@router.get("/me/applications")
async def mine(user:Actor,db:DB):
    allow(user,"candidate")
    rows=await db.execute(select(Application,Role,User).join(Role,Application.role_id==Role.id).join(User,User.id==Role.manager).where(Application.owner==user.id,Role.active).order_by(Application.created.desc()))
    return [{**role_data(role),"organization":manager.label,"application_id":app.id,"stage":app.stage,"search_allowed":app.search_allowed,"cohort_allowed":app.cohort_allowed} for app,role,manager in rows]

def withdraw_application(app):
    app.stage="withdrawn"
    app.current_card=None
    app.search_allowed=False
    app.cohort_allowed=False
    app.revision+=1
    return {"stage":app.stage,"revision":app.revision}

@router.post("/applications/{alias}/withdraw")
async def withdraw(alias:UUID,user:Actor,db:DB):
    allow(user,"candidate")
    app=await require(db,Application,alias,lock=True)
    check(app.owner==user.id)
    if app.current_card:
        card=await require(db,Card,app.current_card,lock=True)
        check(card.application_id==app.id)
        card.revoked=True
        await db.execute(delete(Reveal).where(Reveal.card_id==card.id))
    await db.execute(delete(Event).where(Event.application_id==app.id))
    return withdraw_application(app)

def log_event(db,user,app,kind,value):
    db.add(Event(application_id=app.id,actor=user.id,kind=kind,body=cipher.encrypt(json.dumps(value).encode())))

def decoded_text(event):
    """Return the stored string for events written before JSON encoding."""
    raw=cipher.decrypt(event.body).decode("utf-8")
    try:value=json.loads(raw)
    except ValueError:return raw
    return value if isinstance(value,str) else raw

async def current(db,app):
    check(app.current_card)
    card=await require(db,Card,app.current_card)
    check(card.application_id==app.id and not card.revoked and card.expires>now())
    active(await require(db,Scope,card.scope_id))
    check(not (await require(db,Analysis,card.analysis_id)).retired)
    return card

async def assigned(db,user,alias,lock=False):
    allow(user,"manager")
    app=await require(db,Application,alias,lock=lock)
    await managed(db,user,app.role_id)
    return app,await current(db,app)

def entry(app,card):
    return {"alias":app.id,"stage":app.stage,"revision":app.revision,"shared":card.created,"expires":card.expires,**card.projection["assessment"]}

async def roster(db,rid,*,search=False,cohort=False):
    query=select(Application,Card).join(Card,Card.id==Application.current_card).join(Scope,Scope.id==Card.scope_id).join(Analysis,Analysis.id==Card.analysis_id).where(Application.role_id==rid,Card.application_id==Application.id,~Card.revoked,Card.expires>now(),~Scope.revoked,Scope.expires>now(),~Analysis.retired)
    if search:query=query.where(Application.search_allowed)
    if cohort:query=query.where(Application.cohort_allowed)
    return [entry(a,c) for a,c in await db.execute(query.order_by(Card.created.desc()))]

@router.get("/roles/{rid}/applications")
async def applications(rid:UUID,user:Actor,db:DB):
    await managed(db,user,rid)
    return await roster(db,rid)

@router.get("/roles/{rid}/analytics")
async def analytics(rid:UUID,user:Actor,db:DB):
    role=await managed(db,user,rid)
    rows=await roster(db,rid,cohort=True)
    if len(rows)<5:return {"state":"suppressed"}
    return {"state":"ok","count":len(rows),"coverage":round(sum(r["coverage"] for r in rows)/len(rows),1),"skills":[{"skill":req["skill"],"observed":sum(any(s["skill"]==req["skill"] and s["level"] is not None for s in row["rows"]) for row in rows)} for req in role.requirements]}

def allowed_actions(stage):
    actions=["approve","waitlist","reject"]
    return actions if stage=="submitted" else [a for a in actions if a!=stage]+["reopen"]

@router.get("/applications/{alias}")
async def detail(alias:UUID,user:Actor,db:DB):
    app,card=await assigned(db,user,alias)
    role=await require(db,Role,app.role_id)
    org=await require(db,User,role.manager)
    return {**entry(app,card),"projection":card.projection,"token":card.token,"handle":card.handle,"role":role.title,"role_version":role.version,"organization":org.label,"allowed_actions":allowed_actions(app.stage)}

class Decision(Body):
    action:Literal["approve","waitlist","reject","reopen"]
    reason:Literal["role_evidence","interview","additional_evidence","correction","position_closed"]
    revision:int
@router.post("/applications/{alias}/decisions")
async def decide(alias:UUID,body:Decision,user:Actor,db:DB):
    app,_=await assigned(db,user,alias,True)
    stage={"approve":"approved","waitlist":"waitlisted","reject":"rejected","reopen":"submitted"}[body.action]
    check(app.revision==body.revision and app.stage!=stage,409,"Check the latest application before deciding")
    app.stage=stage
    app.revision+=1
    log_event(db,user,app,"decision",body.model_dump())
    return {"stage":stage,"revision":app.revision}

class Message(Body):
    body:str=Field(min_length=1,max_length=2000)

@router.get("/applications/{alias}/notes")
async def notes(alias:UUID,user:Actor,db:DB):
    await assigned(db,user,alias)
    rows=await db.execute(select(Event,User.label).join(User,User.id==Event.actor).where(Event.application_id==alias,Event.kind=="note").order_by(Event.created.desc()))
    return [{"id":e.id,"created":e.created,"actor":actor,"body":decoded_text(e),"mine":e.actor==user.id} for e,actor in rows]

@router.post("/applications/{alias}/notes",status_code=201)
async def add_note(alias:UUID,body:Message,user:Actor,db:DB):
    app,_=await assigned(db,user,alias,True)
    text=body.body.strip()
    check(text,422,"Enter a note")
    note=Event(application_id=app.id,actor=user.id,kind="note",body=cipher.encrypt(json.dumps(text).encode()))
    db.add(note)
    await db.flush()
    return {"id":note.id,"created":note.created,"actor":user.label,"body":text,"mine":True}

class FeedbackDraft(Body):
    body:str=Field(min_length=1,max_length=2000)
    skill_ids:list[str]=Field(default_factory=list,max_length=10)

@router.post("/applications/{alias}/feedback/preview",status_code=201)
async def feedback_preview(alias:UUID,body:FeedbackDraft,user:Actor,db:DB):
    app,card=await assigned(db,user,alias,True)
    text=body.body.strip()
    check(text,422,"Enter a message")
    shared={s["skill"] for s in card.projection.get("skills",[])}
    check(set(body.skill_ids)<=shared,422,"Choose skills from the shared evidence")
    payload={"body":text,"skill_ids":sorted(set(body.skill_ids))}
    value=json.dumps(payload,sort_keys=True)
    preview=Event(application_id=app.id,actor=user.id,kind="feedback_preview",body=cipher.encrypt(value.encode()))
    db.add(preview)
    await db.flush()
    return {"preview_id":preview.id,"digest":digest(value),**payload}

class FeedbackSend(Body):
    preview_id:UUID
    digest:str

@router.post("/applications/{alias}/feedback",status_code=201)
async def feedback_send(alias:UUID,body:FeedbackSend,user:Actor,db:DB):
    app,_=await assigned(db,user,alias,True)
    preview=await require(db,Event,body.preview_id,lock=True)
    check(preview.application_id==app.id and preview.actor==user.id and preview.kind=="feedback_preview")
    check(now()-preview.created<timedelta(minutes=10),410,"Preview expired")
    payload=json.loads(cipher.decrypt(preview.body))
    check(not payload.get("sent"),409,"This preview was already sent")
    check(digest(json.dumps(payload,sort_keys=True))==body.digest,409,"Preview changed")
    payload["sent"]=True
    preview.body=cipher.encrypt(json.dumps(payload,sort_keys=True).encode())
    message=Event(application_id=app.id,actor=user.id,kind="feedback",body=cipher.encrypt(json.dumps({"text":payload["body"],"skill_ids":payload["skill_ids"],"read":False},sort_keys=True).encode()))
    db.add(message)
    await db.flush()
    return {"id":message.id,"delivered":True}

def event_body(event):
    raw=cipher.decrypt(event.body).decode("utf-8")
    try:value=json.loads(raw)
    except ValueError:value=raw
    if event.kind=="feedback" and isinstance(value,str):return {"text":value,"skill_ids":[],"read":True}
    if not isinstance(value,(dict,list)):return decoded_text(event)
    return value

@router.get("/applications/{alias}/events")
async def events(alias:UUID,user:Actor,db:DB):
    candidate=user.kind=="candidate"
    if candidate:
        app=await require(db,Application,alias)
        check(app.owner==user.id)
        await current(db,app)
    else:await assigned(db,user,alias)
    query=select(Event,User.label).join(User,User.id==Event.actor).where(Event.application_id==alias)
    if candidate:
        query=query.where(Event.kind=="feedback")
        rows=await db.execute(query.order_by(Event.created.desc()))
        return [{"id":e.id,"created":e.created,"kind":e.kind,"body":json.loads(cipher.decrypt(e.body))} for e,_ in rows]
    query=query.where(Event.kind!="feedback_preview")
    rows=await db.execute(query.order_by(Event.created.desc()))
    return [{"id":e.id,"created":e.created,"kind":e.kind,"actor":actor,"body":event_body(e)} for e,actor in rows]

@router.delete("/notes/{nid}",status_code=204)
async def delete_note(nid:UUID,user:Actor,db:DB):
    note=await require(db,Event,nid)
    check(note.actor==user.id and note.kind=="note")
    await assigned(db,user,note.application_id,True)
    await db.delete(note)

@router.get("/me/inbox")
async def inbox(user:Actor,db:DB):
    allow(user,"candidate")
    rows=await db.execute(select(Event,Role,User).join(Application,Application.id==Event.application_id).join(Role,Role.id==Application.role_id).join(User,User.id==Role.manager).where(Event.kind=="feedback",Application.owner==user.id,Role.active).order_by(Event.created.desc()))
    return [{"id":e.id,"created":e.created,"role":role.title,"organization":manager.label,**event_body(e)} for e,role,manager in rows]

@router.post("/inbox/{mid}/read")
async def mark_read(mid:UUID,user:Actor,db:DB):
    allow(user,"candidate")
    event=await require(db,Event,mid,lock=True)
    check(event.kind=="feedback")
    app=await require(db,Application,event.application_id)
    check(app.owner==user.id)
    value=json.loads(cipher.decrypt(event.body))
    if isinstance(value,dict) and not value.get("read"):
        value["read"]=True
        event.body=cipher.encrypt(json.dumps(value,sort_keys=True).encode())
    return {"ok":True}

@router.get("/applications/{alias}/reveal-requests")
async def reveal_status(alias:UUID,user:Actor,db:DB):
    from .trust import verify
    _,card=await assigned(db,user,alias)
    fields=verify(card.token,issuer=ISSUER).get("fields") or []
    row=await db.scalar(select(Reveal).where(Reveal.manager==user.id,Reveal.card_id==card.id,Reveal.expires>now(),Reveal.status.in_(("pending","approved"))))
    return {"available_fields":fields,"request":{"id":row.id,"fields":row.fields,"purpose":row.purpose,"status":row.status,"expires":row.expires} if row else None}

class Question(Body):
    assist:bool=False
    question:str=Field(min_length=1,max_length=1000)

@router.post("/roles/{rid}/assistant")
async def ask(rid:UUID,body:Question,user:Actor,db:DB):
    from .scoring import plan, search
    from .inference.query import bind_statuses, clause_tokens

    role = await managed(db,user,rid)
    source = "local"
    try:
        intent = plan(body.question,role.requirements)
        if intent["state"] != "ready":
            return {"state":intent["state"]}
        criteria = intent["plan"]
        clauses = clause_tokens(body.question)
        tokens = [token for clause in clauses for token in clause]
        if {"unknown","demonstrated"} <= set(tokens):
            skills = [token for token in tokens if token in CANONICAL_SKILLS]
            if skills != [row["skill"] for row in criteria["skills"]]:
                return {"state":"clarify"}
            if any(row["min_level"] is not None for row in criteria["skills"]):
                return {"state":"clarify"}
            # A single proximity window cannot resolve mixed qualifiers safely.
            # No applicant rows are loaded until the plan is final.
            await db.commit()
            source, statuses = await bind_statuses(clauses, body.assist)
            if statuses is None:
                return {"state":"clarify","inference":source}
            for row, status in zip(criteria["skills"], statuses, strict=True):
                row["status"] = status
            current = await require(db,Role,rid,lock=True)
            check(current.active and current.manager == user.id)
        rows = await roster(db,rid,search=True,cohort=True)
        if len(rows)<5:
            return {"state":"suppressed","inference":source}
        for row in rows:
            row["alias"]=str(row["alias"])
        results=search(rows,criteria)
        if len(results)<5 or 0<len(rows)-len(results)<5:
            return {"state":"suppressed","inference":source}
        return {"state":"ok","rows":results,"plan":intent,"inference":source}
    except ValueError:
        return {"state":"clarify"}
