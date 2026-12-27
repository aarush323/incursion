"""Closed vocabularies and typed records for analysis-v1.

Pure stdlib. No database or network access. All enums, reason codes and
skill identifiers used by the validation engine are defined once here.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Mapping

RULES_VERSION = "analysis-v1"
DETECTION_VERSION = "detection-v1"
GITHUB_VERSION = "github-v2"

# docs/03-scoring.md: the versioned engineering dictionary.
SKILL_IDS: tuple[str, ...] = (
    "debugging",
    "automated_testing",
    "backend_delivery",
    "caching",
    "sql",
    "algorithms",
    "ml_experimentation",
    "reproducibility",
    "collaboration",
    "release_engineering",
)

# docs/02-analysis.md: allowed claim predicates.
PREDICATES: tuple[str, ...] = (
    "authored_change",
    "reviewed_change",
    "merged_change",
    "published_release",
    "recovered_failure",
    "solved_problem",
    "implemented_cache",
    "distributed_operation",
    "improved_metric",
    "trained_model",
    "achieved_result",
    "holds_credential",
)

SOURCES: frozenset[str] = frozenset(
    {
        "rings",
        "github",
        "gitlab",
        "codeforces",
        "atcoder",
        "leetcode",
        "codechef",
        "kaggle",
        "huggingface",
        "credential",
        "hackathon",
        "pypi",
    }
)

STREAMS: frozenset[str] = frozenset(
    {
        "sessions",
        "workflow",
        "activity",
        "projects",
        "commits",
        "changes",
        "reviews",
        "checks",
        "submissions",
        "ratings",
        "counts",
        "versions",
        "metrics",
        "credentials",
        "results",
        "releases",
        "revision_membership",
        "reach",
        "comparisons",
        "benchmarks",
        "assessment",
    }
)

AUTHORITIES: frozenset[str] = frozenset(
    {"platform", "mirror", "self_report", "issuer", "session"}
)
OWNERSHIPS: frozenset[str] = frozenset({"unknown", "confirmed"})
TIME_KINDS: frozenset[str] = frozenset({"event", "snapshot"})
ORIGINS: frozenset[str] = frozenset({"fixture", "api", "import"})

WORKFLOW_ACTIONS: frozenset[str] = frozenset({"edit", "run", "test", "workflow"})
WORKFLOW_RESULTS: frozenset[str] = frozenset({"pass", "fail", "complete", "unknown"})
CHECK_RESULTS: frozenset[str] = frozenset(
    {"pass", "fail", "skipped", "cancelled", "pending", "unknown"}
)
VERDICTS: frozenset[str] = frozenset(
    {"accepted", "wrong", "timeout", "runtime", "skipped", "pending", "other"}
)
CHANGE_STATES: frozenset[str] = frozenset({"open", "closed", "merged"})
REVIEW_STATES: frozenset[str] = frozenset(
    {"approved", "requested_changes", "commented", "dismissed", "unknown"}
)
ARTIFACT_TYPES: frozenset[str] = frozenset({"notebook", "model", "dataset", "space"})
METRICS: frozenset[str] = frozenset({"accuracy", "f1", "loss", "rank", "other"})
METRIC_CONTEXTS: frozenset[str] = frozenset(
    {"public", "private", "reported", "independent"}
)
ISSUERS: frozenset[str] = frozenset(
    {"aws", "microsoft", "credly", "nptel", "digilocker", "open_badges", "other"}
)
CREDENTIAL_RECORDS: frozenset[str] = frozenset({"found", "absent", "unavailable"})
CREDENTIAL_HOLDERS: frozenset[str] = frozenset({"bound", "mismatch", "unknown"})
CREDENTIAL_VALIDITIES: frozenset[str] = frozenset(
    {"current", "expired", "revoked", "unknown"}
)
CREDENTIAL_PROOFS: frozenset[str] = frozenset({"valid", "invalid", "unchecked"})
HACKATHON_OUTCOMES: frozenset[str] = frozenset(
    {"submitted", "finalist", "winner", "unknown"}
)
ATTESTATIONS: frozenset[str] = frozenset({"valid", "invalid", "unavailable"})
MEMBERSHIP_RELATIONS: frozenset[str] = frozenset({"included", "squash", "published"})
PARTICIPANT_KINDS: frozenset[str] = frozenset(
    {"contest", "practice", "virtual", "unofficial", "unknown"}
)
ASSESSMENT_BASES: frozenset[str] = frozenset(
    {"provider_event", "controlled_test", "adjudicated"}
)
LICENSE_CLASSES: frozenset[str] = frozenset({"osi", "other", "unknown"})
OWNER_KINDS: frozenset[str] = frozenset(
    {"candidate", "organization", "other", "unknown"}
)
CANDIDATE_ROLES: frozenset[str] = frozenset({"author", "coauthor", "other", "unknown"})
AREAS: frozenset[str] = frozenset(
    {"generated", "tests", "docs", "automation", "implementation", "other"}
)
BENCHMARK_METRICS: frozenset[str] = frozenset(
    {"latency", "throughput", "accuracy", "loss"}
)
BENCHMARK_UNITS: frozenset[str] = frozenset({"ms", "per_second", "fraction"})
BENCHMARK_STATISTICS: frozenset[str] = frozenset({"mean", "median", "p95", "p99"})

# Required facts per stream (docs/01-collection.md closed facts objects).
REQUIRED_FACTS: dict[str, frozenset[str]] = {
    "sessions": frozenset({"session_ref", "duration_s", "completed_tasks"}),
    "workflow": frozenset({"session_ref", "task_ref", "action", "result"}),
    "activity": frozenset({"task_ref", "session_ref", "action_class", "count"}),
    "projects": frozenset({"fork", "languages", "has_tests", "has_ci"}),
    "commits": frozenset({"revision_ref", "parent_refs", "committed_at"}),
    "changes": frozenset({"change_ref", "base_ref", "head_ref", "state"}),
    "reviews": frozenset({"change_ref", "state"}),
    "checks": frozenset({"revision_ref", "result"}),
    "submissions": frozenset({"problem_ref", "verdict"}),
    "ratings": frozenset({"contest_ref", "after"}),
    "counts": frozenset(),
    "versions": frozenset({"revision_ref", "artifact_type"}),
    "metrics": frozenset({"metric", "value", "context"}),
    "credentials": frozenset({"issuer", "record", "holder", "validity", "proof"}),
    "results": frozenset({"outcome", "organizer_confirmed"}),
    "releases": frozenset({"version_ref", "attestation"}),
    "revision_membership": frozenset({"change_ref", "revision_ref", "relation"}),
    "reach": frozenset({"metric", "interval", "measured_at", "value"}),
    "comparisons": frozenset(
        {
            "base_ref",
            "head_ref",
            "matched_tokens",
            "eligible_tokens",
            "changed_cells",
            "excluded_count",
            "method_version",
        }
    ),
    "benchmarks": frozenset(
        {
            "metric",
            "unit",
            "statistic",
            "baseline",
            "observed",
            "baseline_workload_ref",
            "observed_workload_ref",
            "baseline_environment_ref",
            "observed_environment_ref",
        }
    ),
    "assessment": frozenset({"task_ref", "artifact_ref", "skill", "action", "result", "basis"}),
}

# Typed finding codes. Every finding carries a rule version, severity,
# uncertainty and a plain-language alternative explanation.
INVALID_RECORD = "invalid_record"
SCHEMA_DRIFT = "schema_drift"
INTERVAL_REGULARITY = "interval_regularity"
REPEATED_TRACE = "repeated_trace"
IDLE_FRACTION = "idle_fraction"
PADDING_CONTRADICTION = "padding_contradiction"
DUPLICATE_DELIVERY = "duplicate_delivery"
SPARSE_EVIDENCE = "sparse_evidence"
UNCERTAIN_ORDER = "uncertain_order"
CONFLICTING_EVIDENCE = "conflicting_evidence"
CLAIM_CONTRADICTED = "claim_contradicted"
INVALID_PROOF = "invalid_proof"
ATTRIBUTION_CONFLICT = "attribution_conflict"
CREDENTIAL_HOLDER_MISMATCH = "credential_holder_mismatch"
REVIEW_REQUIRED = "review_required"
INVALID_CLAIM = "invalid_claim"
LEVEL_ZERO = "level_zero"
DUPLICATE_EVENT = "duplicate_event"
COMMIT_BURST_FARMING = "commit_burst_farming"
BULK_CODE_DUMP = "bulk_code_dump"
TRIVIAL_SELF_MERGED_PRS = "trivial_self_merged_prs"
UNMODIFIED_FORK = "unmodified_fork"
COMMIT_TIMESTAMP_SKEW = "commit_timestamp_skew"
CP_RATING_SPIKE = "cp_rating_spike"
CP_BURST_AC_RATE = "cp_burst_ac_rate"
CP_DIFFICULTY_CLIFF = "cp_difficulty_cliff"
ML_UNVERIFIED_METRIC_JUMP = "ml_unverified_metric_jump"
CROSS_PLATFORM_CONTRADICTION = "cross_platform_contradiction"
SELF_REPORT_ONLY = "self_report_only"

SEVERITIES: frozenset[str] = frozenset({"low", "medium", "high"})
UNCERTAINTIES: frozenset[str] = frozenset({"low", "medium", "high"})

SEVERITY_RANK = {"low": 0, "medium": 1, "high": 2}

# Graph edge kinds (docs/02-analysis.md records table).
EDGE_KINDS: frozenset[str] = frozenset(
    {
        "CONTAINS",
        "PRODUCED",
        "INCLUDED_IN",
        "TESTED",
        "ACCEPTED_BY",
        "PUBLISHED_FROM",
        "DERIVED_FROM",
        "DESCRIBES",
        "SUPPORTS",
        "CONTRADICTS",
        "DEMONSTRATES",
    }
)

NODE_KINDS: frozenset[str] = frozenset(
    {
        "session",
        "task",
        "revision",
        "change",
        "artifact",
        "check",
        "release",
        "observation",
        "work_unit",
        "claim",
        "skill",
    }
)


class InvalidObservation(ValueError):
    """Raised when an observation envelope fails closed-vocabulary checks."""

    def __init__(self, code: str, reason: str, observation_id: str | None = None):
        super().__init__(reason)
        self.code = code
        self.reason = reason
        self.observation_id = observation_id


@dataclass(frozen=True)
class Observation:
    """A validated Module 01 observation envelope (docs/01-collection.md)."""

    id: str
    source: str
    stream: str
    event_ref: str
    artifact_ref: str | None
    revision: str | None
    occurred_at: datetime | None
    collected_at: datetime | None
    time_kind: str | None
    origin: str | None
    authority: str
    ownership: str
    schema_version: int | None
    facts: Mapping[str, Any]
    sequence: int | None = None


@dataclass(frozen=True)
class Gap:
    """A recorded collection/validation gap, e.g. invalid_record."""

    code: str
    reason: str
    observation_id: str | None = None


@dataclass
class Snapshot:
    """Frozen, validated observation set plus recorded gaps."""

    observations: list[Observation] = field(default_factory=list)
    gaps: list[Gap] = field(default_factory=list)
    by_id: dict[str, Observation] = field(default_factory=dict)
