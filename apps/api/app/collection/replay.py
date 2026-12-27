"""Generate synthetic observations. Labels never enter the analysis envelope."""
from datetime import datetime, timedelta
from uuid import uuid5,NAMESPACE_URL

PUBLIC_EXAMPLES={"summit":"Release recovery","terrace":"Extended session","ridge":"Repeated deliveries"}

def generate(source:str,example:str,end:datetime,seed:int=0)->list[dict]:
    def ref(value):
        return str(uuid5(NAMESPACE_URL,f"fieldmark:fixture:{seed}:{value}"))
    output=[]
    base=end-timedelta(hours=7,seconds=seed)
    def add(stream,offset,artifact,facts):
        ident=ref(f"{source}/{stream}/{len(output)}")
        output.append({"source":source,"stream":stream,"id":ident,"event_ref":ident,
            "artifact_ref":ref(artifact),"occurred_at":(base+timedelta(seconds=offset)).isoformat(),
            "authority":"session" if source=="rings" else "platform",
            "origin":"fixture","ownership":"confirmed","facts":facts})
    repeated=example=="ridge"
    extended=example=="terrace"
    if source=="rings":
        if repeated:
            # Scripted deliveries: one workflow replayed per task and counted
            # as separate deliveries, so one revision completes under three
            # tasks with identical event sequences.
            for i in range(3):
                sid=ref(f"session{i}")
                artifact=f"artifact{i}"
                task=ref(f"task{i}")
                rev=ref("delivery")
                offset=i*7200
                add("sessions",offset,artifact,dict(session_ref=sid,duration_s=1200,
                    active_s=1200,idle_s=0,completed_tasks=1))
                for j,(action,result) in enumerate([("edit","complete"),("test","fail"),("edit","complete"),("run","complete"),("test","pass"),("workflow","complete")]):
                    add("workflow",offset+60*(j+1),artifact,dict(session_ref=sid,task_ref=task,
                        check_ref=ref(f"check{i}"),action=action,result=result,revision_ref=rev if j>=2 else ref(f"before{i}")))
        elif extended:
            # Padded session: mostly idle with evenly spaced activity bursts
            # that contradict the claimed active time. A per-task spacer step
            # keeps the sequences distinct so only time padding repeats.
            patterns=[
                [("edit","complete"),("test","fail"),("edit","complete"),("test","pass")],
                [("edit","complete"),("run","unknown"),("test","fail"),("edit","complete"),("test","pass")],
                [("edit","complete"),("test","fail"),("edit","complete"),("run","unknown"),("test","pass")],
            ]
            for i in range(3):
                sid=ref(f"session{i}")
                artifact=f"artifact{i}"
                task=ref(f"task{i}")
                rev=ref(f"rev{i}")
                offset=i*7200
                add("sessions",offset,artifact,dict(session_ref=sid,duration_s=7200,
                    active_s=600,idle_s=6600,completed_tasks=1))
                for j in range(24):
                    action,result=patterns[i][j%len(patterns[i])]
                    add("workflow",offset+10+15*j,artifact,dict(session_ref=sid,task_ref=task,
                        check_ref=ref(f"check{i}"),action=action,result=result,revision_ref=rev if j>=2 else ref(f"before{i}")))
        else:
            # Genuine recovery: every task contains a failed test, an edit and
            # a passing rerun under the same check, with sequences that differ
            # between tasks and activity spanning the claimed active time.
            stories=[
                [("edit","complete"),("test","fail"),("edit","complete"),("test","pass"),("run","complete"),("workflow","complete")],
                [("run","complete"),("edit","complete"),("test","fail"),("edit","complete"),("test","pass"),("workflow","complete")],
                [("edit","complete"),("run","complete"),("test","fail"),("edit","complete"),("test","pass"),("workflow","complete")],
            ]
            for i in range(3):
                sid=ref(f"session{i}")
                artifact=f"artifact{i}"
                task=ref(f"task{i}")
                rev=ref(f"rev{i}")
                offset=i*7200
                add("sessions",offset,artifact,dict(session_ref=sid,duration_s=1500,
                    active_s=1100,idle_s=400,completed_tasks=1))
                for j,(action,result) in enumerate(stories[i]):
                    add("workflow",offset+[20,180,420,640,900,1150][j]+i*7*j,artifact,dict(session_ref=sid,task_ref=task,
                        check_ref=ref(f"check{i}"),action=action,result=result,revision_ref=rev if j>=2 else ref(f"before{i}")))
    elif source=="github":
        for i in range(3):
            revision=ref(f"rev{i}")
            task=f"artifact{i}"
            change=ref(f"change{i}")
            start=i*7200
            add("projects",start,task,dict(fork=False,parent_ref=None,languages=["python","sql"],has_tests=True,has_ci=True,owner_kind="organization",root_ref=ref(task),stars=[42,273,1042][i],forks=7,template=False,archived=False,license_class="osi",pushed_at=None))
            add("commits",start+500,task,dict(revision_ref=revision,parent_refs=[ref(f"before{i}")],committed_at=(base+timedelta(seconds=start+500)).isoformat(),additions=80+i,deletions=31,changed_files=5,test_files=2,candidate_role="author",bot=False,merge_commit=False))
            add("checks",start+820,task,dict(revision_ref=revision,result="pass"))
            add("reviews",start+870,task,dict(change_ref=change,revision_ref=revision,state="approved",candidate_reviewer=False,reviewer_is_author=False,bot=False,submitted_at=(base+timedelta(seconds=start+870)).isoformat()))
            add("changes",start+920,task,dict(change_ref=change,base_ref=ref(f"before{i}"),head_ref=revision,state="merged",merge_ref=ref(f"merge{i}"),external=True,destination_ref=ref(task),source_ref=ref(f"fork{i}"),candidate_author=True,created_at=(base+timedelta(seconds=start+520)).isoformat(),merged_at=(base+timedelta(seconds=start+920)).isoformat(),self_merged=False,changed_files=5,additions=80+i,deletions=31,areas=["implementation","tests"],files_complete=True))
    elif source=="codeforces":
        for i in range(6):
            add("submissions",1200*i,"algorithms",dict(problem_ref=ref(f"p{i}"),contest_ref=ref(f"c{i//2}"),verdict="accepted",language="cpp",difficulty=1300+i*100,tags=["graphs"],participant_kind="contest",team=False))
    elif source=="huggingface":
        for i in range(2):
            add("versions",3000*i,"model",dict(revision_ref=ref(f"m{i}"),parent_ref=ref("m0") if i else None,artifact_type="model",changed_cells=None,training_marker=True,candidate_author=True))
            add("metrics",3000*i+100,"model",dict(revision_ref=ref(f"m{i}"),metric="accuracy",value=0.78+i*0.03,context="reported"))
    else:
        raise ValueError("unsupported")
    return output
