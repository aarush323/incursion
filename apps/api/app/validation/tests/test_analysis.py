"""Integration scenarios for analysis-v1 (docs/02, 03, 02a acceptance cases).

Each test builds synthetic observations through the same envelope builders
collection uses, runs the real engine and asserts contract behavior. No
labels exist in the input; expected outcomes live only here.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import pytest

from app.validation import analyze

from . import fixtures as fx


def skill_levels(out: dict) -> dict:
    return {skill: info["level"] for skill, info in out["skills"].items()}


def finding_codes(out: dict) -> set:
    return {f["code"] for f in out["findings"]}


def claim_labels(out: dict) -> dict:
    return {c["predicate"]: c["label"] for c in out["claims"]}


# ---------------------------------------------------------------------------
# Milestone journey: a genuine Rings session with fail -> edit -> pass.
# ---------------------------------------------------------------------------


def test_genuine_rings_recovery_two_tasks():
    observations = [
        fx.rings_session("s1", 3600, 3400, 200, 2, "2026-12-01T09:00:00+00:00"),
        fx.workflow("s1", "t1", "test", "fail", "2026-12-01T10:00:00+00:00",
                    revision_ref="rev-a", check_ref="chk-1", sequence=1),
        fx.workflow("s1", "t1", "edit", "complete", "2026-12-01T10:00:30+00:00", sequence=2),
        fx.workflow("s1", "t1", "test", "pass", "2026-12-01T10:01:00+00:00",
                    revision_ref="rev-b", check_ref="chk-1", sequence=3),
        fx.workflow("s1", "t2", "run", "fail", "2026-12-01T10:10:00+00:00", sequence=1),
        fx.workflow("s1", "t2", "edit", "complete", "2026-12-01T10:10:40+00:00", sequence=2),
        fx.workflow("s1", "t2", "test", "pass", "2026-12-01T10:11:20+00:00", sequence=3),
    ]
    out = analyze(observations)
    assert out["disposition"] == "clear", out["findings"]
    assert out["skills"]["debugging"]["level"] == 3
    assert out["skills"]["debugging"]["independent_count"] == 2
    assert "independent" in out["skills"]["debugging"]["next_anchor"]
    # Graph: session CONTAINS task, task PRODUCED revision.
    kinds = {(e["src"].split(":")[0], e["kind"], e["dst"].split(":")[0]) for e in out["edges"]}
    assert ("session", "CONTAINS", "task") in kinds
    assert ("task", "PRODUCED", "revision") in kinds
    # A claim referencing the task resolves to supported.
    claimed = analyze(
        observations,
        [{"id": "cl-1", "predicate": "recovered_failure", "task_ref": "t1"}],
    )
    assert claimed["claims"][0]["label"] == "supported"
    assert claimed["claims"][0]["review_required"] is False


def test_recovery_requires_same_check():
    observations = [
        fx.workflow("s1", "t1", "test", "fail", "2026-12-01T10:00:00+00:00", check_ref="chk-1", sequence=1),
        fx.workflow("s1", "t1", "edit", "complete", "2026-12-01T10:00:30+00:00", sequence=2),
        fx.workflow("s1", "t1", "test", "pass", "2026-12-01T10:01:00+00:00", check_ref="chk-2", sequence=3),
    ]
    out = analyze(observations)
    assert "debugging" not in out["skills"]
    # Sparse evidence routes to review, never a canned verdict.
    assert out["disposition"] == "review"
    assert "sparse_evidence" in finding_codes(out)


def test_fail_without_pass_is_not_a_recovery():
    observations = [
        fx.workflow("s1", "t1", "test", "fail", "2026-12-01T10:00:00+00:00"),
        fx.workflow("s1", "t1", "edit", "complete", "2026-12-01T10:00:30+00:00"),
    ]
    out = analyze(observations)
    assert "debugging" not in out["skills"]
    claimed = analyze(
        observations,
        [{"predicate": "recovered_failure", "task_ref": "t1"}],
    )
    assert claimed["claims"][0]["label"] == "insufficient"


def test_tied_timestamps_without_sequence_are_unknown_order():
    observations = [
        fx.workflow("s1", "t1", "test", "fail", "2026-12-01T10:00:00+00:00"),
        fx.workflow("s1", "t1", "edit", "complete", "2026-12-01T10:00:00+00:00"),
        fx.workflow("s1", "t1", "test", "pass", "2026-12-01T10:00:00+00:00"),
    ]
    out = analyze(observations)
    assert "debugging" not in out["skills"]
    assert "uncertain_order" in finding_codes(out)


# ---------------------------------------------------------------------------
# Padded session: two signal families plus a concrete inconsistency -> review.
# ---------------------------------------------------------------------------


def test_padded_session_routes_to_review():
    base = datetime(2026, 12, 1, 10, 0, tzinfo=timezone.utc)
    events = [
        fx.workflow(
            "s-pad", "t1",
            "run", "pass" if index % 2 else "complete",
            (base + timedelta(seconds=index * 15)).isoformat(),
        )
        for index in range(22)
    ]
    observations = [
        fx.rings_session("s-pad", 3600, 600, 3000, 2, "2026-12-01T09:00:00+00:00"),
        *events,
    ]
    out = analyze(observations)
    codes = finding_codes(out)
    assert "interval_regularity" in codes
    assert "idle_fraction" in codes
    assert "padding_contradiction" in codes
    assert out["disposition"] == "review"
    assert out["review"]["required"] is True
    assert any("padding" in c["reason"].lower() or "regularity" in c["reason"].lower() for c in out["review"]["cases"])


# ---------------------------------------------------------------------------
# Scripted profile: repeated traces plus duplicate delivery -> flagged.
# ---------------------------------------------------------------------------


def test_scripted_duplicate_delivery_flags_and_reviews():
    observations = [
        fx.rings_session("s-script", 3600, 3400, 200, 3, "2026-12-01T09:00:00+00:00"),
    ]
    for index, task in enumerate(("t1", "t2", "t3")):
        base = 10 + index
        revision = "rev-x" if index < 2 else "rev-z"
        observations.extend(
            [
                fx.workflow("s-script", task, "run", "fail",
                            f"2026-12-01T{base}:00:00+00:00", revision_ref=f"rev-a{index}", sequence=1),
                fx.workflow("s-script", task, "edit", "complete",
                            f"2026-12-01T{base}:00:30+00:00", sequence=2),
                fx.workflow("s-script", task, "run", "pass",
                            f"2026-12-01T{base}:01:00+00:00", revision_ref=revision, sequence=3),
                fx.workflow("s-script", task, "workflow", "complete",
                            f"2026-12-01T{base}:01:30+00:00", sequence=4),
            ]
        )
    out = analyze(observations)
    codes = finding_codes(out)
    assert "duplicate_delivery" in codes
    assert "repeated_trace" in codes
    assert out["disposition"] == "flagged"
    assert out["review"]["required"] is True
    assert any(c["code"] == "duplicate_delivery" for c in out["review"]["cases"])
    # Unaffected units are preserved privately: debugging work is still recorded.
    assert out["skills"]["debugging"]["level"] == 3


# ---------------------------------------------------------------------------
# Forge (GitHub) flows and reach (docs/02a acceptance cases).
# ---------------------------------------------------------------------------


def _forge_scene() -> list[dict]:
    return [
        fx.github_project("repo-p1", "2026-12-01T00:00:00+00:00", owner_kind="candidate",
                          stars=80, has_tests=True, has_ci=True, license_class="osi"),
        fx.github_project("repo-p2", "2026-12-01T00:00:00+00:00", owner_kind="candidate", stars=0),
        fx.github_project("repo-ext", "2026-12-01T00:00:00+00:00", owner_kind="other", stars=42000),
        fx.github_project("repo-f", "2026-12-01T00:00:00+00:00", owner_kind="candidate",
                          fork=True, parent_ref="repo-root", stars=12),
        fx.github_project("repo-root", "2026-12-01T00:00:00+00:00", owner_kind="other", stars=90000),
        fx.github_change("c1", "2026-12-02T09:00:00+00:00", destination_ref="repo-p1",
                         candidate_author=True, state="merged", head_ref="r1",
                         merge_ref="m1", areas=["tests", "implementation"], self_merged=False,
                         external=False),
        fx.github_change("c2", "2026-12-03T09:00:00+00:00", destination_ref="repo-ext",
                         candidate_author=True, state="merged", areas=["implementation"],
                         external=True),
        fx.github_change("c3", "2026-12-04T09:00:00+00:00", destination_ref="repo-f",
                         candidate_author=True, state="merged", areas=["implementation"],
                         external=False),
        fx.membership("c1", "r1", "included", "2026-12-02T09:05:00+00:00"),
        fx.github_check("r1", "pass", "2026-12-02T09:10:00+00:00"),
        fx.github_review("c1", "approved", "2026-12-02T09:20:00+00:00",
                         candidate_reviewer=False, bot=False, reviewer_is_author=False),
        fx.github_commit("r1", "2026-12-02T08:00:00+00:00", repo_ref="repo-p1",
                         test_files=2),
    ]


def test_github_skill_units_and_independent_review():
    out = analyze(_forge_scene())
    levels = skill_levels(out)
    # One test change with a same-revision passing check and an independent
    # human approval: level 2 (a second distinct unit would raise it to 3).
    assert levels["automated_testing"] == 2
    assert levels["backend_delivery"] == 2
    testing = next(u for u in out["units"] if u["skill"] == "automated_testing")
    assert testing["result"] is True
    assert testing["independent"] is True
    # A merged PR without a linked passing check is an action, not a result.
    delivery_units = [u for u in out["units"] if u["skill"] == "backend_delivery"]
    by_family = {u["family"]: u for u in delivery_units}
    assert by_family["c1"]["result"] is True
    assert by_family["c2"]["result"] is False


def test_github_reach_no_star_inheritance():
    out = analyze(_forge_scene())
    reach = out["reach"]["github"]
    originals = {r["repository"]: r for r in reach["originals"]}
    assert originals["repo-p1"]["stars"] == 80
    assert originals["repo-p2"]["stars"] == 0
    assert reach["original_star_sum"] == 80
    assert reach["originals_coverage"] == {"known": 2, "total": 2}
    # Forks carry their own counts; the root is lineage only.
    forks = {r["repository"]: r for r in reach["forks"]}
    assert forks["repo-f"]["stars"] == 12
    destinations = {d["repository"]: d for d in reach["external_destinations"]}
    assert destinations["repo-ext"]["stars"] == 42000
    assert destinations["repo-ext"]["merged_count"] == 1
    assert destinations["repo-f"]["stars"] == 12
    assert "repo-root" not in destinations
    assert reach["most_starred_destination"]["repository"] == "repo-ext"
    assert reach["most_starred_destination"]["star_band"] == "10k+"
    # Independent questions per change are answered yes/no/unknown.
    questions = {q["change_ref"]: q for q in reach["independent_questions"]}
    assert questions["c1"]["accepted"] == "yes"
    assert questions["c1"]["reviewed_independently"] == "yes"
    assert questions["c1"]["checks_covered_revision"] == "yes"


def test_github_conflicting_destination_requires_review():
    scene = _forge_scene()
    # Same logical change collected with two different destinations.
    scene.append(
        fx.github_change("c2", "2026-12-03T09:00:00+00:00", destination_ref="repo-other",
                         candidate_author=True, state="merged", areas=["implementation"])
    )
    out = analyze(scene)
    assert out["disposition"] == "flagged"
    assert any(
        f["code"] == "attribution_conflict" and "destination" in f["reason"]
        for f in out["findings"]
    )
    assert out["review"]["required"] is True


# ---------------------------------------------------------------------------
# Competitive programming: distinct accepted problems, repeated AC counts once.
# ---------------------------------------------------------------------------


def test_algorithms_levels_and_repeated_ac():
    observations = [
        fx.submission("p1", "wrong", "2026-12-01T10:00:00+00:00", contest_ref="c1"),
        fx.submission("p1", "accepted", "2026-12-01T10:05:00+00:00", contest_ref="c1"),
        fx.submission("p1", "accepted", "2026-12-01T10:06:00+00:00", contest_ref="c1"),
        fx.submission("p2", "accepted", "2026-12-02T10:00:00+00:00", contest_ref="c1"),
        fx.submission("p3", "wrong", "2026-12-03T10:00:00+00:00"),
        fx.rating("c1", 1600, "2026-12-04T10:00:00+00:00", participant_kind="contest"),
    ]
    out = analyze(observations)
    assert out["skills"]["algorithms"]["level"] == 4
    # Repeated AC counts once: two distinct problems, not three submissions.
    assert out["skills"]["algorithms"]["independent_count"] == 2
    units = [u for u in out["units"] if u["skill"] == "algorithms"]
    assert len(units) == 3  # p1, p2 successful; p3 attempt-only
    solved = analyze(observations, [{"predicate": "solved_problem", "problem_ref": "p2"}])
    assert solved["claims"][0]["label"] == "supported"
    unsolved = analyze(observations, [{"predicate": "solved_problem", "problem_ref": "p3"}])
    assert unsolved["claims"][0]["label"] == "insufficient"


def test_team_submission_not_individually_attributable():
    observations = [
        fx.submission("p1", "accepted", "2026-12-01T10:00:00+00:00", team=True),
    ]
    out = analyze(observations)
    assert "algorithms" not in out["skills"]


# ---------------------------------------------------------------------------
# Numeric metric claims (docs/02 worked example: 200ms -> 120ms supports 40%).
# ---------------------------------------------------------------------------


def _benchmark_scene() -> list[dict]:
    return [fx.benchmark("2026-12-01T10:00:00+00:00")]


def test_improved_metric_supported_within_tolerance():
    out = analyze(
        _benchmark_scene(),
        [{"predicate": "improved_metric", "metric": "latency", "unit": "ms",
          "statistic": "p95", "claimed_reduction": 40}],
    )
    assert out["claims"][0]["label"] == "supported"
    assert out["disposition"] == "clear"


def test_improved_metric_contradicted_outside_tolerance():
    out = analyze(
        _benchmark_scene(),
        [{"predicate": "improved_metric", "metric": "latency", "unit": "ms",
          "statistic": "p95", "claimed_reduction": 30}],
    )
    assert out["claims"][0]["label"] == "contradicted"
    assert out["claims"][0]["review_required"] is True
    assert out["disposition"] == "flagged"


def test_improved_metric_incomparable_context_is_insufficient():
    observations = [
        fx.benchmark("2026-12-01T10:00:00+00:00"),
        fx.benchmark("2026-12-01T11:00:00+00:00", workload="w2"),
    ]
    # A matching pair still supports; a mismatched workload cannot refute.
    out = analyze(
        observations,
        [{"predicate": "improved_metric", "metric": "latency", "unit": "ms",
          "statistic": "p95", "claimed_reduction": 40}],
    )
    assert out["claims"][0]["label"] == "supported"
    no_pair = analyze(
        [fx.benchmark("2026-12-01T10:00:00+00:00",
                      baseline_workload="w1", observed_workload="w2")],
        [{"predicate": "improved_metric", "metric": "latency", "unit": "ms",
          "statistic": "p95", "claimed_reduction": 40}],
    )
    assert no_pair["claims"][0]["label"] == "insufficient"


def test_improved_metric_missing_metric_is_insufficient():
    out = analyze(
        _benchmark_scene(),
        [{"predicate": "improved_metric", "claimed_reduction": 40}],
    )
    assert out["claims"][0]["label"] == "insufficient"


# ---------------------------------------------------------------------------
# Credentials and authoritative refutations.
# ---------------------------------------------------------------------------


def test_valid_credential_supported():
    out = analyze(
        [fx.credential("2026-12-01T10:00:00+00:00")],
        [{"predicate": "holds_credential", "issuer": "aws"}],
    )
    assert out["claims"][0]["label"] == "supported"
    assert out["disposition"] == "clear"


def test_revoked_credential_contradicts_and_flags():
    out = analyze(
        [fx.credential("2026-12-01T10:00:00+00:00", validity="revoked")],
        [{"predicate": "holds_credential", "issuer": "aws"}],
    )
    assert out["claims"][0]["label"] == "contradicted"
    assert out["disposition"] == "flagged"


def test_invalid_proof_flags_without_a_claim():
    out = analyze([fx.credential("2026-12-01T10:00:00+00:00", proof="invalid")])
    assert "invalid_proof" in finding_codes(out)
    assert out["disposition"] == "flagged"


def test_absent_credential_record_contradicts():
    out = analyze(
        [fx.credential("2026-12-01T10:00:00+00:00", record="absent")],
        [{"predicate": "holds_credential", "issuer": "aws"}],
    )
    assert out["claims"][0]["label"] == "contradicted"


def test_unchecked_credential_is_insufficient_and_reviewed():
    out = analyze(
        [fx.credential("2026-12-01T10:00:00+00:00", proof="unchecked")],
        [{"predicate": "holds_credential", "issuer": "aws"}],
    )
    assert out["claims"][0]["label"] == "insufficient"
    assert out["claims"][0]["review_required"] is True
    assert out["disposition"] == "review"


# ---------------------------------------------------------------------------
# Change state claims.
# ---------------------------------------------------------------------------


def test_closed_change_contradicts_merge_claim():
    observations = [
        fx.github_change("c9", "2026-12-01T10:00:00+00:00", state="closed",
                         candidate_author=True),
    ]
    out = analyze(observations, [{"predicate": "merged_change", "change_ref": "c9"}])
    assert out["claims"][0]["label"] == "contradicted"
    assert out["disposition"] == "flagged"


def test_open_change_merge_claim_insufficient():
    observations = [
        fx.github_change("c9", "2026-12-01T10:00:00+00:00", state="open",
                         candidate_author=True),
    ]
    out = analyze(observations, [{"predicate": "merged_change", "change_ref": "c9"}])
    assert out["claims"][0]["label"] == "insufficient"


# ---------------------------------------------------------------------------
# Assessment stream: explicit level zero and caching anchors.
# ---------------------------------------------------------------------------


def test_assessed_zero_yields_level_zero():
    observations = [
        fx.assessment("t0", "automated_testing", "test", "fail", "adjudicated",
                      "2026-12-01T10:00:00+00:00"),
    ]
    out = analyze(observations)
    assert out["skills"]["automated_testing"]["level"] == 0
    assert out["skills"]["automated_testing"]["level_zero_reviewed"] is True
    assert "level_zero" in finding_codes(out)


def test_assessment_stream_supports_caching_claim():
    observations = [
        fx.assessment("t-cache", "caching", "implement", "pass", "provider_event",
                      "2026-12-01T10:00:00+00:00"),
        fx.benchmark("2026-12-01T11:00:00+00:00"),
    ]
    out = analyze(
        observations,
        [{"predicate": "implemented_cache", "task_ref": "t-cache"}],
    )
    assert out["claims"][0]["label"] == "supported"
    assert out["skills"]["caching"]["level"] == 2
    assert out["skills"]["caching"]["independent_count"] == 1


def test_distributed_operation_stays_unresolved():
    out = analyze(
        _benchmark_scene(),
        [{"predicate": "distributed_operation"}],
    )
    assert out["claims"][0]["label"] == "insufficient"
    assert "nodes" in out["claims"][0]["reason"].lower()


# ---------------------------------------------------------------------------
# ML experimentation.
# ---------------------------------------------------------------------------


def test_ml_version_with_linked_evaluation():
    observations = [
        fx.version("v1", "notebook", "2026-12-01T10:00:00+00:00",
                   candidate_author=True, parent_ref="v0"),
        fx.metric("v1", 0.92, "public", "2026-12-01T11:00:00+00:00"),
    ]
    out = analyze(observations)
    levels = skill_levels(out)
    assert levels["ml_experimentation"] == 2
    assert levels["reproducibility"] == 2


def test_ml_version_without_attribution_is_ignored():
    observations = [
        fx.version("v1", "notebook", "2026-12-01T10:00:00+00:00",
                   candidate_author=False, training_marker=True),
    ]
    out = analyze(observations)
    assert "ml_experimentation" not in out["skills"]


def test_trained_model_claim():
    observations = [
        fx.version("v1", "model", "2026-12-01T10:00:00+00:00",
                   candidate_author=True, training_marker=True, source="huggingface"),
    ]
    out = analyze(
        observations,
        [{"predicate": "trained_model", "revision_ref": "v1"}],
    )
    assert out["claims"][0]["label"] == "supported"


# ---------------------------------------------------------------------------
# Release engineering.
# ---------------------------------------------------------------------------


def test_release_engineering_ladder():
    observations = [
        fx.release("rel-1", "valid", "2026-12-01T10:00:00+00:00", workflow_ref="wf-1"),
        fx.release("rel-2", "valid", "2026-12-02T10:00:00+00:00"),
    ]
    out = analyze(observations)
    # One linked+attested distribution, one unlinked: level 3 needs two
    # distinct successful units, so this stays at 2.
    assert out["skills"]["release_engineering"]["level"] == 2


def test_invalid_attestation_flags():
    out = analyze([fx.release("rel-1", "invalid", "2026-12-01T10:00:00+00:00")])
    assert "invalid_proof" in finding_codes(out)
    assert out["disposition"] == "flagged"


# ---------------------------------------------------------------------------
# Ingestion, invariants and determinism.
# ---------------------------------------------------------------------------


def test_invalid_envelope_becomes_a_gap():
    out = analyze(
        [
            {"id": "bad-1", "source": "rings", "stream": "workflow",
             "event_ref": "e1", "artifact_ref": None, "authority": "session",
             "ownership": "confirmed", "facts": {"session_ref": "s1", "task_ref": "t1",
                                                 "action": "edit", "result": "complete"}},
            fx.workflow("s1", "t1", "test", "pass", "2026-12-01T10:00:00+00:00"),
        ]
    )
    assert out["gaps"][0]["code"] == "invalid_record"
    assert out["manifest"]["counts"]["invalid_records"] == 1


def test_unknown_source_is_schema_drift():
    out = analyze(
        [
            {"id": "x1", "source": "myspace", "stream": "workflow",
             "event_ref": "e1", "artifact_ref": None, "authority": "session",
             "ownership": "confirmed", "occurred_at": "2026-12-01T10:00:00+00:00",
             "facts": {}},
        ]
    )
    assert out["gaps"][0]["code"] == "schema_drift"


def test_duplicate_observation_never_increases_level():
    base = [
        fx.workflow("s1", "t1", "test", "fail", "2026-12-01T10:00:00+00:00", sequence=1),
        fx.workflow("s1", "t1", "edit", "complete", "2026-12-01T10:00:30+00:00", sequence=2),
        fx.workflow("s1", "t1", "test", "pass", "2026-12-01T10:01:00+00:00",
                    revision_ref="rev-b", check_ref="chk-1", sequence=3),
    ]
    duplicated = base + [
        fx.workflow("s1", "t1", "test", "pass", "2026-12-01T10:02:00+00:00",
                    revision_ref="rev-b", check_ref="chk-1"),
    ]
    first = analyze(base)
    second = analyze(duplicated)
    assert first["skills"]["debugging"]["level"] == second["skills"]["debugging"]["level"] == 2
    assert first["skills"]["debugging"]["independent_count"] == 1
    assert second["skills"]["debugging"]["independent_count"] == 1


def test_replay_is_deterministic():
    scene = _forge_scene() + _benchmark_scene()
    claims = [
        {"predicate": "improved_metric", "metric": "latency", "unit": "ms",
         "statistic": "p95", "claimed_reduction": 40},
        {"predicate": "merged_change", "change_ref": "c1"},
    ]
    first = json.dumps(analyze(scene, claims), sort_keys=True)
    second = json.dumps(analyze(list(reversed(scene)), claims), sort_keys=True)
    third = json.dumps(analyze(scene, claims), sort_keys=True)
    assert first == second == third


def test_no_useful_evidence_is_insufficient_without_endorsement():
    out = analyze([])
    assert out["state"] == "insufficient"
    assert out["skills"] == {}
    assert out["disposition"] == "review"


def test_claim_with_unknown_predicate_is_invalid():
    out = analyze(
        _benchmark_scene(),
        [{"predicate": "won_nobel_prize"}],
    )
    assert out["claims"][0]["label"] == "insufficient"
    assert "invalid_claim" in finding_codes(out)
