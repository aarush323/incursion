"""Focused worker-graph tests: orchestration, resume and sibling isolation.

These tests never open a database connection. They exercise the compiled
LangGraph edges, the opaque state contract and the dispatch fan-out with
monkeypatched durable-checkpoint helpers.
"""

import asyncio
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from app import validation
from app.collection import graph, worker


def state():
    return {
        "job_id": str(uuid4()),
        "batch_id": str(uuid4()),
        "generation": 4,
    }


def checkpoint(progress):
    start = datetime(2026, 1, 1, tzinfo=UTC)
    return graph.Checkpoint(
        job_id=uuid4(),
        batch_id=uuid4(),
        generation=4,
        owner=uuid4(),
        scope_id=uuid4(),
        start=start,
        end=start + timedelta(days=7),
        targets=tuple(uuid4() for _ in progress),
        progress=tuple(progress),
    )


def test_worker_hands_the_graph_only_opaque_identifiers(monkeypatch):
    seen = {}

    async def run(current):
        seen.update(current)

    monkeypatch.setattr(worker, "run_collection_job", run)
    job_id, batch_id = uuid4(), uuid4()

    asyncio.run(worker.execute(job_id, 5, batch_id))

    assert seen == {
        "job_id": str(job_id),
        "batch_id": str(batch_id),
        "generation": 5,
    }


def test_graph_runs_authorize_then_dispatch_then_publish_with_opaque_state(monkeypatch):
    calls = []
    observed = []

    def node(name):
        async def run(current):
            calls.append(name)
            observed.append(dict(current))
            return {}

        return run

    monkeypatch.setattr(graph, "authorize", node("authorize"))
    monkeypatch.setattr(graph, "dispatch", node("dispatch"))
    monkeypatch.setattr(graph, "publish", node("publish"))
    for name in ("assess_relevance", "prepare_brief", "settle"):
        monkeypatch.setattr(graph, name, node(name))
    compiled = graph.build_graph()
    initial = state()

    result = asyncio.run(compiled.ainvoke(initial))

    assert calls == [
        "authorize",
        "dispatch",
        "publish",
        "assess_relevance",
        "prepare_brief",
        "settle",
    ]
    assert result == initial
    for current in observed:
        assert set(current) == {"job_id", "batch_id", "generation"}
    assert compiled.checkpointer is None


def test_resume_skips_finished_sources_only():
    progress = [
        {"source": "rings", "state": "complete"},
        {"source": "github", "state": "partial"},
        {"source": "codeforces", "state": "empty"},
        {"source": "huggingface", "state": "failed"},
        {"source": "gitlab", "state": "queued"},
    ]
    assert graph.pending_indexes(progress) == [3, 4]


def test_source_and_batch_state_mapping():
    assert graph.source_state([{"id": "a"}], []) == "complete"
    assert graph.source_state([], []) == "empty"
    assert graph.source_state([{"id": "a"}], ["timeout"]) == "partial"
    assert graph.source_state([], ["denied"]) == "failed"

    assert graph.batch_state([{"gaps": []}], True) == "complete"
    assert graph.batch_state([{"gaps": []}, {"gaps": ["timeout"]}], True) == "partial"
    assert graph.batch_state([{"gaps": []}], False) == "failed"


def test_dispatch_starts_every_unfinished_target_concurrently_and_isolates_failures(
    monkeypatch,
):
    point = checkpoint(
        [
            {"source": "rings", "state": "complete"},
            {"source": "github", "state": "queued"},
            {"source": "codeforces", "state": "queued"},
            {"source": "huggingface", "state": "queued"},
        ]
    )

    async def load_checkpoint(*_):
        return point

    started = []
    finished = []
    failures = []
    gate = asyncio.Event()

    async def collect(_point, index):
        started.append(index)
        if index == 2:
            raise RuntimeError("commit failed")
        await gate.wait()
        finished.append(index)

    async def mark_failed(_point, index):
        failures.append(index)

    monkeypatch.setattr(graph, "load_checkpoint", load_checkpoint)
    monkeypatch.setattr(graph, "collect_target", collect)
    monkeypatch.setattr(graph, "_mark_failed", mark_failed)

    async def scenario():
        task = asyncio.create_task(graph.dispatch(state()))
        for _ in range(20):
            if len(started) == 3:
                break
            await asyncio.sleep(0)
        assert started == [1, 2, 3]
        assert finished == []
        gate.set()
        await task

    asyncio.run(scenario())

    assert sorted(finished) == [1, 3]
    assert failures == [2]


def test_dispatch_does_nothing_without_an_authorized_checkpoint(monkeypatch):
    async def load_checkpoint(*_):
        return None

    async def collect(*_):
        raise AssertionError("no target should be read")

    monkeypatch.setattr(graph, "load_checkpoint", load_checkpoint)
    monkeypatch.setattr(graph, "collect_target", collect)

    asyncio.run(graph.dispatch(state()))


def test_collect_target_does_not_read_without_current_consent(monkeypatch):
    async def no_consent(*_):
        return None

    async def load(*_):
        raise AssertionError("provider read must not start")

    async def commit(*_):
        raise AssertionError("no checkpoint write without a read")

    async def mark_failed(*_):
        return None

    monkeypatch.setattr(graph, "_authorized_locator", no_consent)
    monkeypatch.setattr(graph, "load", load)
    monkeypatch.setattr(graph, "_commit", commit)
    monkeypatch.setattr(graph, "_mark_failed", mark_failed)

    asyncio.run(graph.collect_target(checkpoint([{"source": "rings"}]), 0))


def test_collect_target_records_provider_failure_as_a_gap(monkeypatch):
    async def consent(*_):
        return "github", "owner/repo"

    async def load(*_):
        raise TimeoutError("upstream")

    recorded = []

    async def commit(_point, index, source, rows, gaps, state):
        recorded.append((index, source, rows, gaps, state))

    monkeypatch.setattr(graph, "_authorized_locator", consent)
    monkeypatch.setattr(graph, "load", load)
    monkeypatch.setattr(graph, "_commit", commit)

    asyncio.run(graph.collect_target(checkpoint([{"source": "github"}]), 0))

    assert recorded == [(0, "github", [], ["unavailable"], "failed")]


def test_commit_rejects_a_reclaimed_generation_without_writing(monkeypatch):
    point = checkpoint([{"source": "rings"}])
    writes = []

    class FakeSession:
        async def get(self, model, _key, **_kwargs):
            if model is graph.Scope:
                return type(
                    "Scope",
                    (),
                    {"revoked": False, "expires": datetime(2100, 1, 1, tzinfo=UTC)},
                )()
            if model is graph.Job:
                return type("Job", (), {"generation": point.generation + 1})()
            raise AssertionError("batch must not be read after a stale generation")

        async def execute(self, *args, **kwargs):
            writes.append((args, kwargs))
            raise AssertionError("stale generation must not write")

    class Begin:
        async def __aenter__(self):
            return FakeSession()

        async def __aexit__(self, *_):
            return False

    class FakeSessions:
        def begin(self):
            return Begin()

    async def no_context(*_):
        return None

    monkeypatch.setattr(graph, "sessions", FakeSessions())
    monkeypatch.setattr(graph, "context", no_context)

    asyncio.run(graph._commit(point, 0, "rings", [{"id": "row"}], [], "complete"))

    assert writes == []


def test_publish_reads_the_durable_snapshot_and_stores_the_analysis(monkeypatch):
    point = checkpoint([{"source": "rings", "state": "complete"}])
    rows = [{"id": "observation-1"}]
    claims = [{"predicate": "recovered_failure"}]
    calls = []

    async def load_checkpoint(*_):
        return point

    async def read_snapshot(_):
        return graph.Snapshot(rows=rows, claims=claims, revision=7)

    def analyze(observations, confirmed):
        calls.append(("analyze", observations, confirmed))
        return {"disposition": "clear"}

    async def store_analysis(stored_point, revision, report):
        calls.append(("store", stored_point, revision, report))
        return True

    monkeypatch.setattr(graph, "load_checkpoint", load_checkpoint)
    monkeypatch.setattr(graph, "read_snapshot", read_snapshot)
    monkeypatch.setattr(validation, "analyze", analyze)
    monkeypatch.setattr(graph, "store_analysis", store_analysis)

    asyncio.run(graph.publish(state()))

    assert calls[0] == ("analyze", rows, claims)
    assert calls[1] == ("store", point, 7, {"disposition": "clear"})


def test_publish_marks_an_empty_snapshot_failed_without_calling_analysis(monkeypatch):
    point = checkpoint([{"source": "rings", "state": "failed"}])
    calls = []

    async def load_checkpoint(*_):
        return point

    async def read_snapshot(_):
        return graph.Snapshot(rows=[], claims=[], revision=3)

    async def store_analysis(stored_point, revision, report):
        calls.append((stored_point, revision, report))
        return True

    monkeypatch.setattr(graph, "load_checkpoint", load_checkpoint)
    monkeypatch.setattr(graph, "read_snapshot", read_snapshot)
    monkeypatch.setattr(
        validation, "analyze", lambda *_: (_ for _ in ()).throw(AssertionError())
    )
    monkeypatch.setattr(graph, "store_analysis", store_analysis)

    asyncio.run(graph.publish(state()))

    assert calls == [(point, 3, None)]


def test_collector_rechecks_grant_before_retry(monkeypatch):
    point = checkpoint([{"source": "github", "state": "queued"}])
    calls = []

    async def authorize(*_):
        calls.append("check")
        return ("github", "owner/repo") if len(calls) == 1 else None

    async def load(*_):
        calls.append("read")
        return {"observations": [], "gaps": ["timeout"]}

    monkeypatch.setattr(graph, "_authorized_locator", authorize)
    monkeypatch.setattr(graph, "load", load)
    asyncio.run(graph.collect_target(point, 0))
    assert calls == ["check", "read", "check"]


class FinishSession:
    def __init__(self, plan, current, state="complete"):
        self.plan = plan
        self.current = current
        self.batch = type("Batch", (), {"state": state})()
        self.deleted = []

    async def get(self, model, _key):
        from app.collection import analysis_steps

        if model is analysis_steps.Batch:
            return self.batch
        if model is analysis_steps.AnalysisPlan:
            return self.plan
        raise AssertionError("unexpected model read")

    async def scalar(self, _):
        return self.current

    async def delete(self, row):
        self.deleted.append(row)


def plan(purpose, status):
    values = {"analysis_id": uuid4(), "relevance": "ready", "brief": "ready"}
    values[purpose] = status
    return type("Plan", (), values)()


def finish(monkeypatch, session, job, moment):
    from app.collection import analysis_steps

    class Begin:
        async def __aenter__(self):
            return session

        async def __aexit__(self, *_):
            return False

    class Sessions:
        def begin(self):
            return Begin()

    async def lease(*_):
        return job

    async def no_context(*_):
        return None

    monkeypatch.setattr(analysis_steps, "sessions", Sessions())
    monkeypatch.setattr(analysis_steps, "_lease", lease)
    monkeypatch.setattr(analysis_steps, "context", no_context)
    monkeypatch.setattr(analysis_steps, "now", lambda: moment)

    asyncio.run(analysis_steps.finish_run(uuid4(), uuid4(), 4))


@pytest.mark.parametrize("purpose", ["relevance", "brief"])
def test_finish_run_releases_the_job_while_an_enrichment_step_is_unfinished(
    monkeypatch, purpose
):
    moment = datetime(2026, 1, 1, tzinfo=UTC)
    job = type(
        "Job", (), {"owner": uuid4(), "eligible": moment + timedelta(seconds=60)}
    )()
    session = FinishSession(plan(purpose, "queued"), uuid4())

    finish(monkeypatch, session, job, moment)

    assert job.eligible == moment
    assert session.deleted == []


def test_finish_run_deletes_the_job_once_enrichment_is_finished(monkeypatch):
    moment = datetime(2026, 1, 1, tzinfo=UTC)
    lease_until = moment + timedelta(seconds=60)
    job = type("Job", (), {"owner": uuid4(), "eligible": lease_until})()
    session = FinishSession(
        type(
            "Plan",
            (),
            {"analysis_id": uuid4(), "relevance": "ready", "brief": "unresolved"},
        )(),
        None,
    )

    finish(monkeypatch, session, job, moment)

    assert session.deleted == [job]
    assert job.eligible == lease_until


def test_finish_run_deletes_the_job_when_the_analysis_is_gone(monkeypatch):
    moment = datetime(2026, 1, 1, tzinfo=UTC)
    lease_until = moment + timedelta(seconds=60)
    job = type("Job", (), {"owner": uuid4(), "eligible": lease_until})()
    session = FinishSession(plan("relevance", "running"), None)

    finish(monkeypatch, session, job, moment)

    assert session.deleted == [job]
    assert job.eligible == lease_until
