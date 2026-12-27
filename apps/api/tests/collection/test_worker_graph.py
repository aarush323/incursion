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


def _pipeline_nodes(monkeypatch, *, authorized=True, relevance=True, brief=True):
    calls = []
    observed = []

    def record(name, update):
        async def run(current):
            calls.append(name)
            observed.append(dict(current))
            return update

        return run

    monkeypatch.setattr(
        graph,
        "authorize",
        record(
            "authorize",
            {
                "stage": "authorized" if authorized else "stopped",
                "authorized": authorized,
                "published": False,
            },
        ),
    )
    monkeypatch.setattr(graph, "dispatch", record("dispatch", {"stage": "dispatched"}))
    monkeypatch.setattr(
        graph,
        "publish",
        record(
            "publish",
            {
                "stage": "published",
                "published": True,
                "relevance_requested": relevance,
                "brief_requested": brief,
            },
        ),
    )
    monkeypatch.setattr(
        graph,
        "assess_relevance",
        record("assess_relevance", {"stage": "relevance", "relevance_requested": False}),
    )
    monkeypatch.setattr(
        graph,
        "prepare_brief",
        record("prepare_brief", {"stage": "brief", "brief_requested": False}),
    )
    monkeypatch.setattr(graph, "settle", record("settle", {"stage": "settled"}))
    return calls, observed


def test_graph_runs_the_consented_pipeline_with_progress_only_state(monkeypatch):
    calls, observed = _pipeline_nodes(monkeypatch)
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
    assert observed[0] == initial
    assert result["job_id"] == initial["job_id"]
    assert result["batch_id"] == initial["batch_id"]
    assert result["generation"] == initial["generation"]
    assert result["stage"] == "settled"
    assert result["authorized"] is True
    assert result["published"] is True
    assert result["relevance_requested"] is False
    assert result["brief_requested"] is False
    allowed = {
        "job_id",
        "batch_id",
        "generation",
        "stage",
        "authorized",
        "published",
        "relevance_requested",
        "brief_requested",
    }
    for current in observed:
        assert set(current) <= allowed
        assert {"job_id", "batch_id", "generation"} <= set(current)
    assert compiled.checkpointer is None


@pytest.mark.parametrize(
    ("relevance", "brief", "expected"),
    [
        (False, False, ["authorize", "dispatch", "publish", "settle"]),
        (False, True, ["authorize", "dispatch", "publish", "prepare_brief", "settle"]),
        (True, False, ["authorize", "dispatch", "publish", "assess_relevance", "settle"]),
        (
            True,
            True,
            [
                "authorize",
                "dispatch",
                "publish",
                "assess_relevance",
                "prepare_brief",
                "settle",
            ],
        ),
    ],
)
def test_graph_conditional_router_skips_unconsented_steps(
    monkeypatch, relevance, brief, expected
):
    calls, observed = _pipeline_nodes(
        monkeypatch, relevance=relevance, brief=brief
    )
    compiled = graph.build_graph()

    result = asyncio.run(compiled.ainvoke(state()))

    assert calls == expected
    assert result["stage"] == "settled"
    assert len(observed) == len(expected)


def test_graph_stops_when_authorization_fails(monkeypatch):
    calls, observed = _pipeline_nodes(monkeypatch, authorized=False)
    compiled = graph.build_graph()

    result = asyncio.run(compiled.ainvoke(state()))

    assert calls == ["authorize"]
    assert len(observed) == 1
    assert result["stage"] == "stopped"
    assert result["authorized"] is False


def test_router_decisions_are_explicit():
    assert graph.route_after_authorize({"authorized": False}) == graph.END
    assert graph.route_after_authorize({"authorized": True}) == "dispatch"
    assert graph.route_post_analysis({"published": False}) == "settle"
    assert (
        graph.route_post_analysis(
            {"published": True, "relevance_requested": True, "brief_requested": True}
        )
        == "assess_relevance"
    )
    assert (
        graph.route_post_analysis(
            {"published": True, "relevance_requested": False, "brief_requested": True}
        )
        == "prepare_brief"
    )
    assert (
        graph.route_post_analysis(
            {"published": True, "relevance_requested": False, "brief_requested": False}
        )
        == "settle"
    )
    assert graph.route_after_relevance({"brief_requested": True}) == "prepare_brief"
    assert graph.route_after_relevance({"brief_requested": False}) == "settle"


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


def _pending(monkeypatch, *, relevance=False, brief=False):
    from app.collection import analysis_steps

    async def pending(_):
        return analysis_steps.PendingSteps(relevance=relevance, brief=brief)

    monkeypatch.setattr(analysis_steps, "pending_steps", pending)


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
    _pending(monkeypatch, relevance=True, brief=True)

    result = asyncio.run(graph.publish(state()))

    assert calls[0] == ("analyze", rows, claims)
    assert calls[1] == ("store", point, 7, {"disposition": "clear"})
    assert result == {
        "stage": "published",
        "published": True,
        "relevance_requested": True,
        "brief_requested": True,
    }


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
    _pending(monkeypatch)

    result = asyncio.run(graph.publish(state()))

    assert calls == [(point, 3, None)]
    assert result == {
        "stage": "published",
        "published": True,
        "relevance_requested": False,
        "brief_requested": False,
    }


def test_publish_rechecks_durable_routing_flags_for_an_already_published_batch(
    monkeypatch,
):
    import dataclasses

    point = dataclasses.replace(
        checkpoint([{"source": "rings", "state": "complete"}]), published=True
    )
    calls = []

    async def load_checkpoint(*_):
        return point

    async def read_snapshot(_):
        raise AssertionError("published batch must not reread observations")

    async def store_analysis(*_):
        raise AssertionError("published batch must not store another analysis")

    monkeypatch.setattr(graph, "load_checkpoint", load_checkpoint)
    monkeypatch.setattr(graph, "read_snapshot", read_snapshot)
    monkeypatch.setattr(graph, "store_analysis", store_analysis)
    _pending(monkeypatch, relevance=False, brief=True)

    result = asyncio.run(graph.publish(state()))

    assert result == {
        "stage": "published",
        "published": True,
        "relevance_requested": False,
        "brief_requested": True,
    }
    assert calls == []


def test_publish_stops_routing_when_store_rejects_a_stale_revision(monkeypatch):
    point = checkpoint([{"source": "rings", "state": "complete"}])

    async def load_checkpoint(*_):
        return point

    async def read_snapshot(_):
        return graph.Snapshot(rows=[{"id": "row"}], claims=[], revision=2)

    async def store_analysis(*_):
        return False

    async def pending(*_):
        raise AssertionError("stale publish must not read enrichment flags")

    from app.collection import analysis_steps

    monkeypatch.setattr(graph, "load_checkpoint", load_checkpoint)
    monkeypatch.setattr(graph, "read_snapshot", read_snapshot)
    monkeypatch.setattr(validation, "analyze", lambda *_: {"disposition": "clear"})
    monkeypatch.setattr(graph, "store_analysis", store_analysis)
    monkeypatch.setattr(analysis_steps, "pending_steps", pending)

    result = asyncio.run(graph.publish(state()))

    assert result == {
        "stage": "published",
        "published": False,
        "relevance_requested": False,
        "brief_requested": False,
    }


def test_collector_rechecks_grant_before_retry(monkeypatch):
    point = checkpoint([{"source": "github", "state": "queued"}])
    calls = []
    marked = []

    async def authorize(*_):
        calls.append("check")
        return ("github", "owner/repo") if len(calls) == 1 else None

    async def load(*_):
        calls.append("read")
        return {"observations": [], "gaps": ["timeout"]}

    async def mark_failed(_point, index):
        marked.append(index)

    monkeypatch.setattr(graph, "_authorized_locator", authorize)
    monkeypatch.setattr(graph, "load", load)
    monkeypatch.setattr(graph, "_mark_failed", mark_failed)
    monkeypatch.setattr(graph, "RETRY_DELAY", 0)
    asyncio.run(graph.collect_target(point, 0))
    assert calls == ["check", "read", "check"]
    assert marked == [0]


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


class StoreSession:
    def __init__(self, plan_row, point, job, batch, existing=None):
        self.plan = plan_row
        self.point = point
        self.job = job
        self.batch = batch
        self.existing = existing
        self.added = []
        self.deleted = []
        self.flushed = 0

    async def get(self, model, _key, **_kwargs):
        if model is graph.Scope:
            return type(
                "Scope",
                (),
                {
                    "revoked": False,
                    "expires": datetime(2100, 1, 1, tzinfo=UTC),
                },
            )()
        if model is graph.Job:
            return self.job
        if model is graph.Batch:
            return self.batch
        if model is graph.AnalysisPlan:
            return self.plan
        raise AssertionError("unexpected model read")

    async def scalar(self, _):
        return self.existing

    def add(self, row):
        self.added.append(row)

    async def flush(self):
        self.flushed += 1

    async def delete(self, row):
        self.deleted.append(row)


def _store(monkeypatch, session):
    class Begin:
        async def __aenter__(self):
            return session

        async def __aexit__(self, *_):
            return False

    class Sessions:
        def begin(self):
            return Begin()

    async def no_context(*_):
        return None

    monkeypatch.setattr(graph, "sessions", Sessions())
    monkeypatch.setattr(graph, "context", no_context)


def store_case():
    point = checkpoint([{"source": "rings", "state": "complete"}])
    job = type(
        "Job",
        (),
        {
            "generation": point.generation,
            "batch_id": point.batch_id,
            "eligible": datetime(2100, 1, 1, tzinfo=UTC),
        },
    )()
    batch = type(
        "Batch",
        (),
        {
            "id": point.batch_id,
            "scope_id": point.scope_id,
            "revision": 3,
            "progress": [{"source": "rings", "state": "complete"}],
            "state": "running",
        },
    )()
    plan_row = type(
        "Plan",
        (),
        {
            "analysis_id": None,
            "skills": [],
            "disclosure": None,
            "relevance": "not_requested",
            "brief": "not_requested",
        },
    )()
    return point, job, batch, plan_row


def test_default_on_core_stages_queue_even_without_opt_in_parameters(monkeypatch):
    from app.collection import analysis_steps

    point, job, batch, plan_row = store_case()
    session = StoreSession(plan_row, point, job, batch)
    _store(monkeypatch, session)
    monkeypatch.setattr(analysis_steps, "core_configured", lambda: True)

    stored = asyncio.run(
        graph.store_analysis(point, 3, {"disposition": "clear"})
    )

    assert stored is True
    assert plan_row.relevance == "queued"
    assert plan_row.brief == "queued"
    assert plan_row.analysis_id is not None
    assert session.deleted == []


def test_offline_store_marks_core_stages_disabled_and_releases_job(monkeypatch):
    from app.collection import analysis_steps

    point, job, batch, plan_row = store_case()
    session = StoreSession(plan_row, point, job, batch)
    _store(monkeypatch, session)
    monkeypatch.setattr(analysis_steps, "core_configured", lambda: False)

    stored = asyncio.run(
        graph.store_analysis(point, 3, {"disposition": "clear"})
    )

    assert stored is True
    assert plan_row.relevance == "disabled"
    assert plan_row.brief == "disabled"
    assert session.deleted == [job]


def test_prepare_stages_and_pending_statuses_preserve_terminal_states(monkeypatch):
    from types import SimpleNamespace

    from app.collection import analysis_steps

    monkeypatch.setattr(analysis_steps, "core_configured", lambda: True)
    for status in ("queued", "running", "not_requested"):
        row = SimpleNamespace(relevance=status, brief=status)
        assert analysis_steps._stage_pending(row, "relevance", True) is True
    for status in ("ready", "partial", "disabled", "unresolved"):
        row = SimpleNamespace(relevance=status, brief=status)
        assert analysis_steps._stage_pending(row, "relevance", True) is False
    assert analysis_steps._stage_pending(
        SimpleNamespace(relevance="queued"), "relevance", False
    ) is False

    row = SimpleNamespace(relevance="ready", brief="partial")
    assert analysis_steps.prepare_stages(row) is False
    assert (row.relevance, row.brief) == ("ready", "partial")


class RunSession:
    def __init__(self, job, plan_row, analysis, user):
        self.job = job
        self.plan = plan_row
        self.analysis = analysis
        self.user = user
        self.commits = 0

    async def get(self, model, _key, **_kwargs):
        from app.collection import analysis_steps

        if model is analysis_steps.Job:
            return self.job
        if model is analysis_steps.AnalysisPlan:
            return self.plan
        if model is analysis_steps.Analysis:
            return self.analysis
        if model is analysis_steps.User:
            return self.user
        raise AssertionError("unexpected model read")

    async def commit(self):
        self.commits += 1


def _run_steps(monkeypatch, session):
    from app.collection import analysis_steps

    class Context:
        async def __aenter__(self):
            return session

        async def __aexit__(self, *_):
            return False

    class Sessions:
        def __call__(self):
            return Context()

    async def no_context(*_):
        return None

    monkeypatch.setattr(analysis_steps, "sessions", Sessions())
    monkeypatch.setattr(analysis_steps, "context", no_context)
    monkeypatch.setattr(analysis_steps, "core_configured", lambda: True)


def run_case(plan_row):
    moment = datetime(2100, 1, 1, tzinfo=UTC)
    point = checkpoint([{"source": "rings", "state": "complete"}])
    job = type(
        "Job",
        (),
        {
            "generation": point.generation,
            "batch_id": point.batch_id,
            "eligible": moment,
            "eligible_until": moment,
        },
    )()
    # _lease reads job.eligible and compares to now(); use a far-future lease.
    job.eligible = datetime(2099, 1, 1, tzinfo=UTC)
    analysis = type(
        "Analysis",
        (),
        {
            "id": uuid4(),
            "scope_id": uuid4(),
            "revision": 3,
            "retired": False,
        },
    )()
    plan_row.analysis_id = analysis.id
    user = type("User", (), {"id": uuid4(), "is_active": True, "is_verified": True})()
    return point, job, analysis, user


def test_run_step_brief_uses_default_disclosure_without_mutating_the_plan(
    monkeypatch,
):
    from app.collection import analysis_steps
    from app.inference.client import BRIEF_DISCLOSURE_VERSION

    plan_row = type(
        "Plan",
        (),
        {
            "analysis_id": None,
            "skills": [],
            "disclosure": None,
            "relevance": "queued",
            "brief": "queued",
        },
    )()
    point, job, analysis, user = run_case(plan_row)
    session = RunSession(job, plan_row, analysis, user)
    _run_steps(monkeypatch, session)

    captured = {}
    checkpointed = []

    async def fake_brief(aid, consent, actor, db):
        captured["aid"] = aid
        captured["consent"] = consent
        captured["actor"] = actor
        captured["db_is_session"] = db is session
        return {"state": "ready"}

    async def fake_checkpoint(_db, _point, purpose, status):
        checkpointed.append((purpose, status))

    monkeypatch.setattr(analysis_steps, "create_brief", fake_brief)
    monkeypatch.setattr(analysis_steps, "_checkpoint", fake_checkpoint)

    asyncio.run(analysis_steps.run_step(point, "brief"))

    assert captured["aid"] == analysis.id
    assert captured["consent"].disclosure_version == BRIEF_DISCLOSURE_VERSION
    assert captured["consent"].consent is True
    assert captured["actor"] is user
    assert captured["db_is_session"] is True
    assert checkpointed == [("brief", "ready")]
    assert plan_row.disclosure is None
    assert plan_row.brief == "running" or plan_row.brief == "ready"


def test_run_step_relevance_uses_all_canonical_skills_by_default(monkeypatch):
    from app.collection import analysis_steps
    from app.inference.client import SKILLS

    plan_row = type(
        "Plan",
        (),
        {
            "analysis_id": None,
            "skills": [],
            "disclosure": None,
            "relevance": "not_requested",
            "brief": "not_requested",
        },
    )()
    point, job, analysis, user = run_case(plan_row)
    session = RunSession(job, plan_row, analysis, user)
    _run_steps(monkeypatch, session)

    captured = {}
    checkpointed = []

    async def fake_relevance(db, got_point, *, analysis, skills):
        captured["db_is_session"] = db is session
        captured["point"] = got_point
        captured["analysis"] = analysis
        captured["skills"] = skills
        return "partial"

    async def fake_checkpoint(_db, _point, purpose, status):
        checkpointed.append((purpose, status))

    monkeypatch.setattr(analysis_steps, "_run_relevance", fake_relevance)
    monkeypatch.setattr(analysis_steps, "_checkpoint", fake_checkpoint)

    asyncio.run(analysis_steps.run_step(point, "relevance"))

    assert captured["db_is_session"] is True
    assert captured["point"] is point
    assert captured["analysis"] is analysis
    assert captured["skills"] == tuple(SKILLS)
    assert checkpointed == [("relevance", "partial")]


def test_run_step_marks_disabled_offline_without_calling_providers(monkeypatch):
    from app.collection import analysis_steps

    plan_row = type(
        "Plan",
        (),
        {
            "analysis_id": None,
            "skills": [],
            "disclosure": None,
            "relevance": "queued",
            "brief": "queued",
        },
    )()
    point, job, analysis, user = run_case(plan_row)
    session = RunSession(job, plan_row, analysis, user)
    _run_steps(monkeypatch, session)
    monkeypatch.setattr(analysis_steps, "core_configured", lambda: False)

    async def unexpected(*_args, **_kwargs):
        raise AssertionError("provider step must not run offline")

    monkeypatch.setattr(analysis_steps, "create_brief", unexpected)
    monkeypatch.setattr(analysis_steps, "_run_relevance", unexpected)

    asyncio.run(analysis_steps.run_step(point, "brief"))

    assert plan_row.brief == "disabled"
    assert session.commits == 1
