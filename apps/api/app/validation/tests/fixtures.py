"""Synthetic observation fixtures for integration tests.

Fully synthetic envelope builders per docs/01-collection.md. All times are
offset-aware UTC. No persona or expected verdict field exists in any input;
labels live only in the test assertions.
"""

from __future__ import annotations

from typing import Any

_counter = 0


def _next_id(prefix: str) -> str:
    global _counter
    _counter += 1
    return f"{prefix}-{_counter:04d}"


def envelope(
    source: str,
    stream: str,
    facts: dict[str, Any],
    occurred_at: str,
    *,
    event_ref: str | None = None,
    artifact_ref: str | None = None,
    authority: str = "platform",
    ownership: str = "confirmed",
    origin: str = "fixture",
    time_kind: str = "event",
    schema_version: int = 2,
    sequence: int | None = None,
) -> dict[str, Any]:
    if source == "rings":
        authority = "session"
    if sequence is not None:
        facts = {**facts, "sequence": sequence}
    return {
        "id": _next_id(source),
        "source": source,
        "stream": stream,
        "event_ref": event_ref or _next_id("event"),
        "artifact_ref": artifact_ref,
        "revision": None,
        "occurred_at": occurred_at,
        "collected_at": occurred_at,
        "time_kind": time_kind,
        "origin": origin,
        "authority": authority,
        "ownership": ownership,
        "schema_version": schema_version,
        "facts": facts,
    }


def rings_session(
    session_ref: str,
    duration_s: int,
    active_s: int | None,
    idle_s: int | None,
    completed_tasks: int,
    occurred_at: str,
) -> dict[str, Any]:
    facts: dict[str, Any] = {
        "session_ref": session_ref,
        "duration_s": duration_s,
        "completed_tasks": completed_tasks,
    }
    if active_s is not None:
        facts["active_s"] = active_s
    if idle_s is not None:
        facts["idle_s"] = idle_s
    return envelope("rings", "sessions", facts, occurred_at)


def workflow(
    session_ref: str,
    task_ref: str,
    action: str,
    result: str,
    occurred_at: str,
    *,
    revision_ref: str | None = None,
    check_ref: str | None = None,
    sequence: int | None = None,
) -> dict[str, Any]:
    facts: dict[str, Any] = {
        "session_ref": session_ref,
        "task_ref": task_ref,
        "action": action,
        "result": result,
    }
    if revision_ref is not None:
        facts["revision_ref"] = revision_ref
    if check_ref is not None:
        facts["check_ref"] = check_ref
    return envelope(
        "rings", "workflow", facts, occurred_at, sequence=sequence
    )


def github_project(
    repo_ref: str,
    occurred_at: str,
    *,
    owner_kind: str = "candidate",
    fork: bool = False,
    parent_ref: str | None = None,
    stars: int | None = None,
    has_tests: bool | None = None,
    has_ci: bool | None = None,
    license_class: str | None = None,
) -> dict[str, Any]:
    facts: dict[str, Any] = {
        "fork": fork,
        "languages": ["python"],
        "has_tests": has_tests,
        "has_ci": has_ci,
        "owner_kind": owner_kind,
    }
    if parent_ref is not None:
        facts["parent_ref"] = parent_ref
    if stars is not None:
        facts["stars"] = stars
    if license_class is not None:
        facts["license_class"] = license_class
    return envelope(
        "github",
        "projects",
        facts,
        occurred_at,
        artifact_ref=repo_ref,
        time_kind="snapshot",
    )


def github_change(
    change_ref: str,
    occurred_at: str,
    *,
    destination_ref: str | None = None,
    candidate_author: bool | None = None,
    state: str = "merged",
    head_ref: str | None = None,
    merge_ref: str | None = None,
    areas: list[str] | None = None,
    self_merged: bool | None = None,
    external: bool | None = None,
    schema_version: int = 2,
) -> dict[str, Any]:
    facts: dict[str, Any] = {
        "change_ref": change_ref,
        "base_ref": f"base-{change_ref}",
        "head_ref": head_ref or f"head-{change_ref}",
        "state": state,
    }
    if destination_ref is not None:
        facts["destination_ref"] = destination_ref
    if candidate_author is not None:
        facts["candidate_author"] = candidate_author
    if merge_ref is not None:
        facts["merge_ref"] = merge_ref
    if areas is not None:
        facts["areas"] = areas
        facts["files_complete"] = True
    if self_merged is not None:
        facts["self_merged"] = self_merged
    if external is not None:
        facts["external"] = external
    return envelope(
        "github",
        "changes",
        facts,
        occurred_at,
        schema_version=schema_version,
    )


def github_commit(
    revision_ref: str,
    occurred_at: str,
    *,
    repo_ref: str | None = None,
    candidate_role: str = "author",
    test_files: int = 0,
) -> dict[str, Any]:
    facts: dict[str, Any] = {
        "revision_ref": revision_ref,
        "parent_refs": [],
        "committed_at": occurred_at,
        "candidate_role": candidate_role,
        "test_files": test_files,
    }
    return envelope(
        "github", "commits", facts, occurred_at, artifact_ref=repo_ref
    )


def github_review(
    change_ref: str,
    state: str,
    occurred_at: str,
    *,
    candidate_reviewer: bool | None = None,
    bot: bool | None = None,
    reviewer_is_author: bool | None = None,
) -> dict[str, Any]:
    facts: dict[str, Any] = {"change_ref": change_ref, "state": state}
    if candidate_reviewer is not None:
        facts["candidate_reviewer"] = candidate_reviewer
    if bot is not None:
        facts["bot"] = bot
    if reviewer_is_author is not None:
        facts["reviewer_is_author"] = reviewer_is_author
    return envelope("github", "reviews", facts, occurred_at)


def github_check(
    revision_ref: str, result: str, occurred_at: str
) -> dict[str, Any]:
    return envelope(
        "github",
        "checks",
        {"revision_ref": revision_ref, "result": result},
        occurred_at,
    )


def membership(
    change_ref: str, revision_ref: str, relation: str, occurred_at: str
) -> dict[str, Any]:
    return envelope(
        "github",
        "revision_membership",
        {"change_ref": change_ref, "revision_ref": revision_ref, "relation": relation},
        occurred_at,
    )


def submission(
    problem_ref: str,
    verdict: str,
    occurred_at: str,
    *,
    contest_ref: str | None = None,
    participant_kind: str = "contest",
    team: bool | None = None,
    source: str = "codeforces",
) -> dict[str, Any]:
    facts: dict[str, Any] = {
        "problem_ref": problem_ref,
        "verdict": verdict,
        "participant_kind": participant_kind,
    }
    if contest_ref is not None:
        facts["contest_ref"] = contest_ref
    if team is not None:
        facts["team"] = team
    return envelope(source, "submissions", facts, occurred_at)


def rating(
    contest_ref: str, after: int, occurred_at: str, participant_kind: str = "contest"
) -> dict[str, Any]:
    return envelope(
        "codeforces",
        "ratings",
        {"contest_ref": contest_ref, "after": after, "participant_kind": participant_kind},
        occurred_at,
    )


def credential(
    occurred_at: str,
    *,
    issuer: str = "aws",
    record: str = "found",
    holder: str = "bound",
    validity: str = "current",
    proof: str = "valid",
    artifact_ref: str | None = None,
) -> dict[str, Any]:
    return envelope(
        "credential",
        "credentials",
        {
            "issuer": issuer,
            "record": record,
            "holder": holder,
            "validity": validity,
            "proof": proof,
        },
        occurred_at,
        artifact_ref=artifact_ref,
        authority="issuer",
        time_kind="snapshot",
    )


def benchmark(
    occurred_at: str,
    *,
    metric: str = "latency",
    unit: str = "ms",
    statistic: str = "p95",
    baseline: int = 200,
    observed: int = 120,
    workload: str = "w1",
    baseline_workload: str | None = None,
    observed_workload: str | None = None,
    environment: str = "e1",
) -> dict[str, Any]:
    return envelope(
        "rings",
        "benchmarks",
        {
            "metric": metric,
            "unit": unit,
            "statistic": statistic,
            "baseline": baseline,
            "observed": observed,
            "baseline_workload_ref": (
                baseline_workload if baseline_workload is not None else workload
            ),
            "observed_workload_ref": (
                observed_workload if observed_workload is not None else workload
            ),
            "baseline_environment_ref": environment,
            "observed_environment_ref": environment,
        },
        occurred_at,
        authority="session",
    )


def assessment(
    task_ref: str,
    skill: str,
    action: str,
    result: str,
    basis: str,
    occurred_at: str,
    *,
    artifact_ref: str | None = None,
    independent_ref: str | None = None,
) -> dict[str, Any]:
    facts: dict[str, Any] = {
        "task_ref": task_ref,
        "artifact_ref": artifact_ref or f"artifact-{task_ref}",
        "skill": skill,
        "action": action,
        "result": result,
        "basis": basis,
    }
    if independent_ref is not None:
        facts["independent_ref"] = independent_ref
    return envelope(
        "rings", "assessment", facts, occurred_at, authority="session"
    )


def version(
    revision_ref: str,
    artifact_type: str,
    occurred_at: str,
    *,
    candidate_author: bool | None = None,
    parent_ref: str | None = None,
    training_marker: bool | None = None,
    source: str = "kaggle",
) -> dict[str, Any]:
    facts: dict[str, Any] = {
        "revision_ref": revision_ref,
        "artifact_type": artifact_type,
    }
    if candidate_author is not None:
        facts["candidate_author"] = candidate_author
    if parent_ref is not None:
        facts["parent_ref"] = parent_ref
    if training_marker is not None:
        facts["training_marker"] = training_marker
    return envelope(source, "versions", facts, occurred_at)


def metric(
    revision_ref: str,
    value: float,
    context: str,
    occurred_at: str,
    source: str = "kaggle",
) -> dict[str, Any]:
    return envelope(
        source,
        "metrics",
        {"revision_ref": revision_ref, "metric": "accuracy", "value": value, "context": context},
        occurred_at,
    )


def release(
    version_ref: str,
    attestation: str,
    occurred_at: str,
    *,
    workflow_ref: str | None = None,
) -> dict[str, Any]:
    facts: dict[str, Any] = {"version_ref": version_ref, "attestation": attestation}
    if workflow_ref is not None:
        facts["workflow_ref"] = workflow_ref
    return envelope("pypi", "releases", facts, occurred_at)
