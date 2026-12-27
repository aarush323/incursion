"""Detection rules v1 (docs/02-analysis.md).

Pure functions over a validated snapshot. Each rule yields at most one
structured Signal; a signal is context until combined by triage. Negative
controls: imported duplicates (origin=import), scheduled/bot activity,
practice-mode competitive programming and reading/background training are
excluded from the signal families that would otherwise misfire on them.
"""

from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Iterable

from . import contracts as c
from .github.attribute import destination_of
from .github.normalize import FORGE_SOURCES, select_latest
from .snapshot import Snapshot, order_events

REGULARITY_MIN_INTERVALS = 20
REGULARITY_BUCKET_FRACTION = 0.9
REPEATED_SEQUENCE_LENGTH = 4
REPEATED_SEQUENCE_TASKS = 3
IDLE_FRACTION_THRESHOLD = 0.8
IDLE_SESSION_MIN_SECONDS = 30 * 60

# GitHub/GitLab Anti-LARP thresholds. These are deterministic structural
# anomalies, not learned probabilities or intent labels.
BURST_FARMING_MIN_COMMITS = 8
BURST_FARMING_TINY_CHURN_MAX = 5
BURST_FARMING_TINY_CHURN_FRACTION = 0.8
BURST_FARMING_WINDOW_SECONDS = 120
BURST_FARMING_WINDOW_MIN_COMMITS = 10
BULK_DUMP_MIN_ADDITIONS = 1500
BULK_DUMP_MAX_COMMITS = 2
BULK_DUMP_DELETION_FRACTION = 0.02
TRIVIAL_MERGED_PR_MIN_COUNT = 3
TRIVIAL_MERGED_PR_MAX_ADDITIONS = 5
TIMESTAMP_SKEW_THRESHOLD = timedelta(days=7)
TIMESTAMP_SKEW_MIN_COMMITS = 3

# Competitive programming, ML and cross-platform anti-LARP thresholds.
CP_SOURCES = frozenset({"codeforces", "atcoder"})
CP_RATING_SOURCE = "codeforces"
CP_RATING_SINGLE_JUMP = 350
CP_RATING_CUMULATIVE_JUMP = 600
CP_RATING_MAX_CUMULATIVE_CONTESTS = 3
CP_BURST_MIN_PROBLEMS = 5
CP_BURST_MAX_GAP_SECONDS = 300
CP_HARD_DIFFICULTY = 1900
CP_MID_DIFFICULTY_MIN = 1200
CP_MID_DIFFICULTY_MAX = 1699
CP_HARD_MIN_COUNT = 3
CP_MID_MAX_COUNT = 1
CP_LOW_RATING = 1200
CP_PRACTICE_KINDS = frozenset({"practice", "virtual"})
ML_SOURCES = frozenset({"huggingface", "kaggle"})
ML_HIGH_METRIC_VALUE = 0.95
ML_HIGH_METRICS = frozenset({"accuracy", "f1"})
SELF_REPORT_COUNT_SOURCES = frozenset({"leetcode", "codechef"})
SELF_REPORT_SOLVED_THRESHOLD = 400
SELF_REPORT_RATING_THRESHOLD = 2000
CONTRADICTION_LOW_RATING = 1100
CONTRADICTION_MIN_CONTEST_SUBMISSIONS = 5
CONTRADICTION_MAX_AC_RATE = 0.20


@dataclass(frozen=True)
class Signal:
    code: str
    evidence_ids: tuple[str, ...]
    detail: str


def _analyzable_workflow(snapshot: Snapshot) -> list[c.Observation]:
    """Workflow events eligible for behavioral signals."""
    return [
        o
        for o in snapshot.observations
        if o.stream == "workflow"
        and o.occurred_at is not None
        and o.origin != "import"
        and o.facts.get("action") in c.WORKFLOW_ACTIONS
        and o.facts.get("result") in c.WORKFLOW_RESULTS
    ]


def _task_groups(events: Iterable[c.Observation]) -> dict[str, list[c.Observation]]:
    groups: dict[str, list[c.Observation]] = defaultdict(list)
    for event in events:
        task_ref = event.facts.get("task_ref")
        if isinstance(task_ref, str) and task_ref:
            groups[task_ref].append(event)
    return dict(groups)


def interval_regularity(snapshot: Snapshot) -> Signal | None:
    """At least 20 positive intervals with >=90% in one one-second bucket."""
    events = _analyzable_workflow(snapshot)
    intervals: list[float] = []
    evidence: set[str] = set()
    for task_events in _task_groups(events).values():
        ordered, _ = order_events(task_events)
        for left, right in zip(ordered, ordered[1:]):
            assert left.occurred_at is not None and right.occurred_at is not None
            delta = (right.occurred_at - left.occurred_at).total_seconds()
            if delta > 0:
                intervals.append(delta)
                evidence.update((left.id, right.id))
    if len(intervals) < REGULARITY_MIN_INTERVALS:
        return None
    buckets: dict[int, int] = defaultdict(int)
    for delta in intervals:
        buckets[int(delta)] += 1
    top_bucket, top_count = max(buckets.items(), key=lambda item: (item[1], item[0]))
    if top_count / len(intervals) < REGULARITY_BUCKET_FRACTION:
        return None
    return Signal(
        code=c.INTERVAL_REGULARITY,
        evidence_ids=tuple(sorted(evidence)),
        detail=(
            f"{top_count}/{len(intervals)} positive inter-event intervals share the "
            f"{top_bucket}s bucket (>= {REGULARITY_BUCKET_FRACTION:.0%})"
        ),
    )


def repeated_trace(snapshot: Snapshot) -> Signal | None:
    """Identical ordered action/result sequence of length >= 4 over >= 3 tasks."""
    events = _analyzable_workflow(snapshot)
    task_sequences: dict[str, tuple[tuple[str, str], ...]] = {}
    for task_ref, task_events in _task_groups(events).items():
        ordered, uncertain = order_events(task_events)
        if uncertain:
            # Unknown order cannot establish an identical sequence.
            continue
        seq = tuple(
            (str(o.facts.get("action")), str(o.facts.get("result"))) for o in ordered
        )
        task_sequences[task_ref] = seq

    windows: dict[tuple[tuple[str, str], ...], set[str]] = defaultdict(set)
    for task_ref, seq in task_sequences.items():
        for length in range(REPEATED_SEQUENCE_LENGTH, len(seq) + 1):
            for start in range(0, len(seq) - length + 1):
                windows[seq[start : start + length]].add(task_ref)

    candidates = [
        (window, tasks)
        for window, tasks in windows.items()
        if len(tasks) >= REPEATED_SEQUENCE_TASKS
    ]
    if not candidates:
        return None
    # Longest window, then lexicographic order, keeps the result deterministic.
    window, tasks = max(candidates, key=lambda item: (len(item[0]), item[0]))
    evidence: set[str] = set()
    task_events_by_ref = _task_groups(events)
    for task_ref in sorted(tasks):
        for event in task_events_by_ref.get(task_ref, []):
            evidence.add(event.id)
    return Signal(
        code=c.REPEATED_TRACE,
        evidence_ids=tuple(sorted(evidence)),
        detail=(
            f"The same sequence of {len(window)} actions and results appeared "
            f"across {len(tasks)} distinct tasks."
        ),
    )


def idle_fraction_signal(snapshot: Snapshot) -> Signal | None:
    """Reported idle fraction above 80% in a >=30min session claiming work."""
    for obs in snapshot.observations:
        if obs.stream != "sessions" or obs.origin == "import":
            continue
        duration_s = obs.facts.get("duration_s")
        idle_s = obs.facts.get("idle_s")
        completed_tasks = obs.facts.get("completed_tasks")
        if not isinstance(duration_s, int) or not isinstance(idle_s, int):
            continue
        if duration_s < IDLE_SESSION_MIN_SECONDS:
            continue
        if not isinstance(completed_tasks, int) or completed_tasks < 1:
            continue
        if duration_s > 0 and idle_s / duration_s > IDLE_FRACTION_THRESHOLD:
            return Signal(
                code=c.IDLE_FRACTION,
                evidence_ids=(obs.id,),
                detail=(
                    f"session reports idle fraction {idle_s}/{duration_s} "
                    f"({idle_s / duration_s:.1%}) while claiming {completed_tasks} "
                    "completed task(s)"
                ),
            )
    return None


def padding_contradiction(snapshot: Snapshot) -> Signal | None:
    """Claimed active duration exceeds the deduplicated observed activity span.

    Contradiction requires a matching window (workflow events carry the
    session_ref), complete timing (every event has occurred_at) and a defined
    active-time claim (facts.active_s). Low activity alone is inconclusive.
    """
    sessions = [
        o
        for o in snapshot.observations
        if o.stream == "sessions"
        and o.origin != "import"
        and isinstance(o.facts.get("active_s"), int)
        and isinstance(o.facts.get("session_ref"), str)
    ]
    if not sessions:
        return None
    workflow = [
        o
        for o in snapshot.observations
        if o.stream == "workflow"
        and o.origin != "import"
        and o.occurred_at is not None
    ]
    by_session: dict[str, list[c.Observation]] = defaultdict(list)
    for event in workflow:
        session_ref = event.facts.get("session_ref")
        if isinstance(session_ref, str):
            by_session[session_ref].append(event)

    for session in sessions:
        session_ref = str(session.facts["session_ref"])
        active_s = int(session.facts["active_s"])
        events = by_session.get(session_ref, [])
        if not events:
            continue
        if any(event.occurred_at is None for event in events):
            continue  # incomplete timing: inconclusive
        span = (
            max(e.occurred_at for e in events) - min(e.occurred_at for e in events)
        ).total_seconds()
        if active_s > span:
            return Signal(
                code=c.PADDING_CONTRADICTION,
                evidence_ids=tuple(
                    sorted({session.id, *(e.id for e in events)})
                ),
                detail=(
                    f"The session reported {active_s} active seconds. The {len(events)} "
                    f"recorded events span {span:g} seconds."
                ),
            )
    return None


def duplicate_delivery(snapshot: Snapshot) -> Signal | None:
    """The same completed output counted as several distinct deliveries.

    docs/02: flag a demonstrable duplicate-delivery inconsistency when
    identical output is counted as separate independent deliveries with
    authoritative source records proving the same underlying task. Detected
    when one revision_ref completes (pass/complete) under two or more distinct
    task_refs, or one artifact_ref backs two distinct change_refs.
    """
    workflow = [
        o
        for o in snapshot.observations
        if o.stream == "workflow"
        and o.origin != "import"
        and o.facts.get("result") in c.WORKFLOW_RESULTS
    ]
    by_revision: dict[str, dict[str, list[c.Observation]]] = defaultdict(
        lambda: defaultdict(list)
    )
    for event in workflow:
        revision_ref = event.facts.get("revision_ref")
        task_ref = event.facts.get("task_ref")
        result = event.facts.get("result")
        if not isinstance(revision_ref, str) or not isinstance(task_ref, str):
            continue
        if result in ("pass", "complete"):
            by_revision[revision_ref][task_ref].append(event)

    for revision_ref, tasks in sorted(by_revision.items()):
        if len(tasks) >= 2:
            evidence: list[str] = []
            for task_events in tasks.values():
                evidence.extend(event.id for event in task_events)
            return Signal(
                code=c.DUPLICATE_DELIVERY,
                evidence_ids=tuple(sorted(set(evidence))),
                detail=(
                    f"The same revision was recorded as completed output for {len(tasks)} distinct tasks."
                ),
            )

    changes = [
        o
        for o in snapshot.observations
        if o.stream == "changes" and o.origin != "import"
    ]
    by_head: dict[str, set[str]] = defaultdict(set)
    for change in changes:
        head_ref = change.facts.get("head_ref")
        change_ref = change.facts.get("change_ref")
        if isinstance(head_ref, str) and head_ref and isinstance(change_ref, str) and change_ref:
            by_head[head_ref].add(change_ref)
    for head_ref, change_refs in sorted(by_head.items()):
        if len(change_refs) >= 2:
            matching = [o for o in changes if o.facts.get("head_ref") == head_ref]
            return Signal(
                code=c.DUPLICATE_DELIVERY,
                evidence_ids=tuple(sorted(o.id for o in matching)),
                detail=(
                    f"The same revision was delivered under {len(change_refs)} distinct changes."
                ),
            )
    return None


def _opt_int(value: Any) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value


def _opt_number(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    number = float(value)
    if not math.isfinite(number):
        return None
    return number


def _opt_str(value: Any) -> str | None:
    return value if isinstance(value, str) and value else None


def _parse_timestamp(value: Any) -> datetime | None:
    if isinstance(value, datetime):
        parsed = value
    elif isinstance(value, str) and value:
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
    else:
        return None
    if parsed.tzinfo is None:
        return None
    return parsed.astimezone(timezone.utc)


def _is_newer(candidate: c.Observation, current: c.Observation) -> bool:
    if candidate.collected_at is not None:
        if current.collected_at is None:
            return True
        if candidate.collected_at != current.collected_at:
            return candidate.collected_at > current.collected_at
    elif current.collected_at is not None:
        return False
    return candidate.id > current.id


def _latest_by_key(
    observations: Iterable[c.Observation],
    key_fn: Callable[[c.Observation], str | None],
) -> list[c.Observation]:
    selected: dict[str, c.Observation] = {}
    for obs in observations:
        key = key_fn(obs)
        if key is None:
            continue
        current = selected.get(key)
        if current is None or _is_newer(obs, current):
            selected[key] = obs
    return [selected[key] for key in sorted(selected)]


def _forge_stream(snapshot: Snapshot, stream: str) -> list[c.Observation]:
    """Latest non-imported forge observations of one stream (docs/02a)."""
    return [
        obs for obs in select_latest(snapshot, (stream,)) if obs.origin != "import"
    ]


def _latest_projects(snapshot: Snapshot) -> list[c.Observation]:
    def key(obs: c.Observation) -> str | None:
        ref = obs.artifact_ref
        return ref if isinstance(ref, str) and ref else None

    return _latest_by_key(_forge_stream(snapshot, "projects"), key)


def _latest_changes(snapshot: Snapshot) -> list[c.Observation]:
    def key(obs: c.Observation) -> str:
        ref = obs.facts.get("change_ref")
        return ref if isinstance(ref, str) and ref else obs.event_ref

    return _latest_by_key(_forge_stream(snapshot, "changes"), key)


def _attributed_commits(snapshot: Snapshot) -> list[c.Observation]:
    commits = [
        obs
        for obs in _forge_stream(snapshot, "commits")
        if obs.facts.get("candidate_role") in ("author", "coauthor")
        and obs.facts.get("bot") is not True
    ]

    def key(obs: c.Observation) -> str:
        ref = obs.facts.get("revision_ref")
        return ref if isinstance(ref, str) and ref else obs.id

    return _latest_by_key(commits, key)


def _membership_by_revision(snapshot: Snapshot) -> dict[str, set[str]]:
    by_revision: dict[str, set[str]] = defaultdict(set)
    for obs in snapshot.observations:
        if obs.source not in FORGE_SOURCES or obs.stream != "revision_membership":
            continue
        if obs.origin == "import":
            continue
        change_ref = obs.facts.get("change_ref")
        revision_ref = obs.facts.get("revision_ref")
        if (
            isinstance(change_ref, str)
            and change_ref
            and isinstance(revision_ref, str)
            and revision_ref
        ):
            by_revision[revision_ref].add(change_ref)
    return dict(by_revision)


def _reviews_by_change(snapshot: Snapshot) -> dict[str, list[c.Observation]]:
    by_change: dict[str, list[c.Observation]] = defaultdict(list)
    for review in _forge_stream(snapshot, "reviews"):
        change_ref = review.facts.get("change_ref")
        if isinstance(change_ref, str) and change_ref:
            by_change[change_ref].append(review)
    return dict(by_change)


def _independent_human_review(review: c.Observation) -> bool:
    return (
        review.facts.get("candidate_reviewer") is not True
        and review.facts.get("reviewer_is_author") is not True
        and review.facts.get("bot") is not True
    )


def _tiny_commit(commit: c.Observation) -> bool:
    additions = _opt_int(commit.facts.get("additions"))
    deletions = _opt_int(commit.facts.get("deletions"))
    test_files = _opt_int(commit.facts.get("test_files"))
    return (
        additions is not None
        and deletions is not None
        and additions >= 0
        and deletions >= 0
        and additions + deletions <= BURST_FARMING_TINY_CHURN_MAX
        and test_files == 0
    )


def commit_burst_farming(snapshot: Snapshot) -> Signal | None:
    """Green-square/micro-commit farming or a dense unattached commit burst."""
    commits = _attributed_commits(snapshot)
    if not commits:
        return None
    groups: dict[str | None, list[c.Observation]] = defaultdict(list)
    for commit in commits:
        artifact = _opt_str(commit.artifact_ref)
        groups[artifact].append(commit)
    changes = _latest_changes(snapshot)
    reviews = _forge_stream(snapshot, "reviews")
    membership = _membership_by_revision(snapshot)

    evidence: set[str] = set()
    details: list[str] = []
    for artifact in sorted(groups, key=lambda key: (key is None, key or "")):
        group = groups[artifact]
        if artifact is not None:
            non_merge = [
                commit
                for commit in group
                if commit.facts.get("merge_commit") is not True
            ]
            if len(non_merge) >= BURST_FARMING_MIN_COMMITS:
                tiny = sum(1 for commit in non_merge if _tiny_commit(commit))
                if tiny / len(non_merge) >= BURST_FARMING_TINY_CHURN_FRACTION:
                    evidence.update(commit.id for commit in non_merge)
                    details.append(
                        f"{tiny} of {len(non_merge)} attributed non-merge commits "
                        f"in one repository changed {BURST_FARMING_TINY_CHURN_MAX} "
                        "lines or fewer with no test files"
                    )

        timed = sorted(
            (commit for commit in group if commit.occurred_at is not None),
            key=lambda commit: (commit.occurred_at, commit.id),
        )
        end = 0
        for start in range(len(timed)):
            if end < start:
                end = start
            while end < len(timed) and (
                timed[end].occurred_at - timed[start].occurred_at
            ).total_seconds() <= BURST_FARMING_WINDOW_SECONDS:
                end += 1
            window = timed[start:end]
            if len(window) < BURST_FARMING_WINDOW_MIN_COMMITS:
                continue
            revisions = {
                ref
                for commit in window
                for ref in (_opt_str(commit.facts.get("revision_ref")),)
                if ref is not None
            }
            membership_refs = {
                ref for rev in revisions for ref in membership.get(rev, set())
            }
            related_changes: list[c.Observation] = []
            for change in changes:
                change_ref = change.facts.get("change_ref")
                if (
                    (isinstance(change_ref, str) and change_ref in membership_refs)
                    or change.facts.get("head_ref") in revisions
                    or change.facts.get("merge_ref") in revisions
                ):
                    related_changes.append(change)
            change_refs = membership_refs | {
                ref
                for change in related_changes
                for ref in (change.facts.get("change_ref"),)
                if isinstance(ref, str) and ref
            }
            has_merged_pr = any(
                change.facts.get("state") == "merged" for change in related_changes
            )
            has_review = any(
                review.facts.get("bot") is not True
                and (
                    review.facts.get("change_ref") in change_refs
                    or review.facts.get("revision_ref") in revisions
                )
                for review in reviews
            )
            if has_merged_pr or has_review:
                continue
            span = (
                timed[end - 1].occurred_at - timed[start].occurred_at
            ).total_seconds()
            evidence.update(commit.id for commit in window)
            details.append(
                f"{len(window)} attributed commits in one repository landed "
                f"within a {span:g}-second burst with no associated merged pull "
                "request or review"
            )
            break

    if not details:
        return None
    return Signal(
        code=c.COMMIT_BURST_FARMING,
        evidence_ids=tuple(sorted(evidence)),
        detail="; ".join(details),
    )


def bulk_code_dump(snapshot: Snapshot) -> Signal | None:
    """One-shot copy/paste or monolith upload with no review or CI."""
    by_artifact: dict[str, list[c.Observation]] = defaultdict(list)
    for commit in _attributed_commits(snapshot):
        artifact = _opt_str(commit.artifact_ref)
        if artifact is not None:
            by_artifact[artifact].append(commit)
    if not by_artifact:
        return None
    projects = {
        project.artifact_ref: project for project in _latest_projects(snapshot)
    }
    changes = _latest_changes(snapshot)
    reviews = _forge_stream(snapshot, "reviews")
    checks = _forge_stream(snapshot, "checks")
    membership = _membership_by_revision(snapshot)

    evidence: set[str] = set()
    flagged: list[tuple[int, int, int]] = []
    for artifact in sorted(by_artifact):
        artifact_commits = by_artifact[artifact]
        if not (1 <= len(artifact_commits) <= BULK_DUMP_MAX_COMMITS):
            continue
        project = projects.get(artifact)
        if project is not None and project.facts.get("fork") is True:
            continue
        churn: list[tuple[int, int]] = []
        for commit in artifact_commits:
            additions = _opt_int(commit.facts.get("additions"))
            deletions = _opt_int(commit.facts.get("deletions"))
            if (
                additions is None
                or deletions is None
                or additions < 0
                or deletions < 0
            ):
                churn = []
                break
            churn.append((additions, deletions))
        if not churn:
            continue
        total_additions = sum(entry[0] for entry in churn)
        total_deletions = sum(entry[1] for entry in churn)
        if total_additions < BULK_DUMP_MIN_ADDITIONS:
            continue
        if (
            total_deletions != 0
            and total_deletions >= BULK_DUMP_DELETION_FRACTION * total_additions
        ):
            continue
        revisions = {
            ref
            for commit in artifact_commits
            for ref in (_opt_str(commit.facts.get("revision_ref")),)
            if ref is not None
        }
        linked_change_refs = {
            ref for rev in revisions for ref in membership.get(rev, set())
        }
        related_changes = [
            change
            for change in changes
            if (
                (
                    isinstance(change.facts.get("change_ref"), str)
                    and change.facts.get("change_ref") in linked_change_refs
                )
                or change.facts.get("head_ref") in revisions
                or change.facts.get("merge_ref") in revisions
                or destination_of(change) == artifact
                or change.artifact_ref == artifact
            )
        ]
        if related_changes:
            continue
        has_review = any(
            (
                isinstance(review.facts.get("change_ref"), str)
                and review.facts.get("change_ref") in linked_change_refs
            )
            or review.facts.get("revision_ref") in revisions
            or review.artifact_ref == artifact
            for review in reviews
        )
        if has_review:
            continue
        has_passing_check = any(
            check.facts.get("result") == "pass"
            and (
                check.facts.get("revision_ref") in revisions
                or check.artifact_ref == artifact
            )
            for check in checks
        )
        if has_passing_check:
            continue
        evidence.update(commit.id for commit in artifact_commits)
        if project is not None:
            evidence.add(project.id)
        flagged.append((len(artifact_commits), total_additions, total_deletions))

    if not flagged:
        return None
    if len(flagged) == 1:
        commits_count, additions, deletions = flagged[0]
        if commits_count == 1:
            detail = (
                f"1 attributed commit adds {additions} lines with {deletions} "
                "deletions and has no associated pull requests, reviews or "
                "passing CI checks"
            )
        else:
            detail = (
                f"{commits_count} attributed commits add {additions} lines "
                f"with {deletions} deletions and have no associated pull "
                "requests, reviews or passing CI checks"
            )
    else:
        commits_total = sum(count for count, _, _ in flagged)
        additions_total = sum(added for _, added, _ in flagged)
        deletions_total = sum(deleted for _, _, deleted in flagged)
        detail = (
            f"{len(flagged)} repositories have {commits_total} attributed "
            f"commits adding {additions_total} lines with {deletions_total} "
            "deletions and no associated pull requests, reviews or passing CI checks"
        )
    return Signal(
        code=c.BULK_CODE_DUMP,
        evidence_ids=tuple(sorted(evidence)),
        detail=detail,
    )


def _docs_only(areas: Any) -> bool:
    return (
        isinstance(areas, (list, tuple))
        and bool(areas)
        and all(area == "docs" for area in areas)
    )


def _trivial_change(change: c.Observation) -> bool:
    additions = _opt_int(change.facts.get("additions"))
    if (
        additions is not None
        and 0 <= additions <= TRIVIAL_MERGED_PR_MAX_ADDITIONS
    ):
        return True
    return _docs_only(change.facts.get("areas"))


def trivial_self_merged_prs(snapshot: Snapshot) -> Signal | None:
    """PR-count inflation via many trivial, unreviewed self-merged changes."""
    merged = [
        change
        for change in _latest_changes(snapshot)
        if change.facts.get("candidate_author") is True
        and change.facts.get("state") == "merged"
    ]
    if len(merged) < TRIVIAL_MERGED_PR_MIN_COUNT:
        return None
    reviews_by_change = _reviews_by_change(snapshot)
    evidence: set[str] = set()
    for change in merged:
        if change.facts.get("self_merged") is not True:
            return None
        if not _trivial_change(change):
            return None
        change_ref = _opt_str(change.facts.get("change_ref"))
        related_reviews = (
            reviews_by_change.get(change_ref, []) if change_ref is not None else []
        )
        if any(_independent_human_review(review) for review in related_reviews):
            return None
        evidence.add(change.id)
        evidence.update(review.id for review in related_reviews)
    return Signal(
        code=c.TRIVIAL_SELF_MERGED_PRS,
        evidence_ids=tuple(sorted(evidence)),
        detail=(
            f"{len(merged)} attributed merged changes are all self-merged, "
            f"trivial ({TRIVIAL_MERGED_PR_MAX_ADDITIONS} added lines or fewer or "
            "docs-only), and have no independent human reviews"
        ),
    )


def unmodified_fork(snapshot: Snapshot) -> Signal | None:
    """Fork projects surfaced without any attributed commits or merged work."""
    forks = [
        project
        for project in _latest_projects(snapshot)
        if project.facts.get("fork") is True
    ]
    if not forks:
        return None
    attributed_commits = _attributed_commits(snapshot)
    merged_changes = [
        change
        for change in _latest_changes(snapshot)
        if change.facts.get("candidate_author") is True
        and change.facts.get("state") == "merged"
    ]
    # On an account-wide GitHub scan, active developers often have older
    # untouched forks alongside substantial real merged work. Only suppress
    # background forks when the snapshot has >=3 substantive merged changes
    # (not self-merged trivial docs PRs).
    substantive_merges = [
        change
        for change in merged_changes
        if change.facts.get("self_merged") is not True
        and set(change.facts.get("areas") or ()) != {"docs"}
    ]
    if len(substantive_merges) >= 3:
        return None
    evidence: set[str] = set()
    unmodified = 0
    for project in forks:
        ref = _opt_str(project.artifact_ref)
        if ref is None:
            continue
        has_commit = any(
            commit.artifact_ref == ref for commit in attributed_commits
        )
        has_merged = any(
            destination_of(change) == ref or change.artifact_ref == ref
            for change in merged_changes
        )
        if has_commit or has_merged:
            continue
        evidence.add(project.id)
        unmodified += 1
    if unmodified == 0:
        return None
    if unmodified == 1:
        detail = (
            "1 forked repository had no attributed original commits or merged "
            "pull requests."
        )
    else:
        detail = (
            f"{unmodified} forked repositories had no attributed original "
            "commits or merged pull requests."
        )
    return Signal(
        code=c.UNMODIFIED_FORK,
        evidence_ids=tuple(sorted(evidence)),
        detail=detail,
    )


def commit_timestamp_skew(snapshot: Snapshot) -> Signal | None:
    """Author and committer dates separated by more than 7 days."""
    skewed: list[tuple[c.Observation, timedelta]] = []
    for commit in _attributed_commits(snapshot):
        author_time = commit.occurred_at
        committer_time = _parse_timestamp(commit.facts.get("committed_at"))
        if author_time is None or committer_time is None:
            continue
        delta = abs(author_time - committer_time)
        if delta > TIMESTAMP_SKEW_THRESHOLD:
            skewed.append((commit, delta))
    if len(skewed) < TIMESTAMP_SKEW_MIN_COMMITS:
        return None
    largest = max(delta for _, delta in skewed)
    return Signal(
        code=c.COMMIT_TIMESTAMP_SKEW,
        evidence_ids=tuple(sorted(commit.id for commit, _ in skewed)),
        detail=(
            f"{len(skewed)} attributed commits have author and committer "
            f"timestamps more than {TIMESTAMP_SKEW_THRESHOLD.days} days apart "
            f"(up to {largest.total_seconds() / 86400:.1f} days)"
        ),
    )


def _time_key(obs: c.Observation) -> tuple[bool, datetime, str]:
    return (
        obs.occurred_at is None,
        obs.occurred_at or datetime.min.replace(tzinfo=timezone.utc),
        obs.id,
    )


def cp_rating_spike(snapshot: Snapshot) -> Signal | None:
    """Unnaturally steep Codeforces rating gain in one contest or a short run."""
    raw_ratings = [
        obs
        for obs in snapshot.observations
        if obs.source == CP_RATING_SOURCE
        and obs.stream == "ratings"
        and obs.origin != "import"
        and _opt_number(obs.facts.get("after")) is not None
    ]
    if not raw_ratings:
        return None

    def rating_key(obs: c.Observation) -> str:
        ref = _opt_str(obs.facts.get("contest_ref"))
        return ref if ref is not None else obs.event_ref

    ratings = sorted(_latest_by_key(raw_ratings, rating_key), key=_time_key)
    entries: list[tuple[c.Observation, float, float | None]] = []
    for index, obs in enumerate(ratings):
        after = _opt_number(obs.facts.get("after"))
        assert after is not None
        before = _opt_number(obs.facts.get("before"))
        if before is None and index > 0:
            before = _opt_number(ratings[index - 1].facts.get("after"))
        entries.append((obs, after, before))

    single_evidence: set[str] = set()
    max_single = 0.0
    for obs, after, before in entries:
        if before is None:
            continue
        delta = after - before
        if delta >= CP_RATING_SINGLE_JUMP:
            single_evidence.add(obs.id)
            max_single = max(max_single, delta)

    cumulative_evidence: set[str] = set()
    max_cumulative = 0.0
    best_cumulative_contests = 0
    for start in range(len(entries)):
        start_obs, start_after, start_before = entries[start]
        baseline = start_before if start_before is not None else start_after
        for end in range(
            start + 1, min(len(entries), start + CP_RATING_MAX_CUMULATIVE_CONTESTS)
        ):
            delta = entries[end][1] - baseline
            if delta < CP_RATING_CUMULATIVE_JUMP:
                continue
            contests = end - start + 1
            for index in range(start, end + 1):
                cumulative_evidence.add(entries[index][0].id)
            if delta > max_cumulative or (
                delta == max_cumulative and contests < best_cumulative_contests
            ):
                max_cumulative = delta
                best_cumulative_contests = contests

    evidence = single_evidence | cumulative_evidence
    if not evidence:
        return None
    parts: list[str] = []
    if single_evidence:
        parts.append(
            f"{len(single_evidence)} codeforces contest rating jump(s) of at least "
            f"{CP_RATING_SINGLE_JUMP} points in one contest (max +{max_single:g})"
        )
    if cumulative_evidence:
        parts.append(
            f"codeforces rating rose {max_cumulative:g} points across "
            f"{best_cumulative_contests} consecutive contests (>= "
            f"{CP_RATING_CUMULATIVE_JUMP} within "
            f"{CP_RATING_MAX_CUMULATIVE_CONTESTS} contests)"
        )
    return Signal(
        code=c.CP_RATING_SPIKE,
        evidence_ids=tuple(sorted(evidence)),
        detail="; ".join(parts),
    )


def cp_burst_ac_rate(snapshot: Snapshot) -> Signal | None:
    """Rapid-fire submissions of distinct accepted CP problems."""
    earliest_by_problem: dict[tuple[str, str], c.Observation] = {}
    for obs in snapshot.observations:
        if (
            obs.stream != "submissions"
            or obs.source not in CP_SOURCES
            or obs.origin == "import"
            or obs.facts.get("verdict") != "accepted"
            or obs.facts.get("team") is True
            or obs.occurred_at is None
        ):
            continue
        problem_ref = _opt_str(obs.facts.get("problem_ref"))
        if problem_ref is None:
            continue
        key = (obs.source, problem_ref)
        current = earliest_by_problem.get(key)
        if current is None or _time_key(obs) < _time_key(current):
            earliest_by_problem[key] = obs

    ordered = sorted(earliest_by_problem.values(), key=_time_key)
    if len(ordered) < CP_BURST_MIN_PROBLEMS:
        return None
    runs: list[list[c.Observation]] = []
    start = 0
    for index in range(1, len(ordered)):
        left = ordered[index - 1]
        right = ordered[index]
        assert left.occurred_at is not None and right.occurred_at is not None
        if (
            right.occurred_at - left.occurred_at
        ).total_seconds() > CP_BURST_MAX_GAP_SECONDS:
            if index - start >= CP_BURST_MIN_PROBLEMS:
                runs.append(ordered[start:index])
            start = index
    if len(ordered) - start >= CP_BURST_MIN_PROBLEMS:
        runs.append(ordered[start:])
    if not runs:
        return None
    evidence = {obs.id for run in runs for obs in run}
    longest = max(runs, key=len)
    return Signal(
        code=c.CP_BURST_AC_RATE,
        evidence_ids=tuple(sorted(evidence)),
        detail=(
            f"{len(longest)} distinct accepted problems were submitted with "
            f"consecutive gaps of {CP_BURST_MAX_GAP_SECONDS} seconds or less"
        ),
    )


def cp_difficulty_cliff(snapshot: Snapshot) -> Signal | None:
    """Hard CP problems without normal progression or against a low rating."""
    accepted_by_problem: dict[tuple[str, str], c.Observation] = {}
    for obs in snapshot.observations:
        if (
            obs.stream != "submissions"
            or obs.source not in CP_SOURCES
            or obs.origin == "import"
            or obs.facts.get("verdict") != "accepted"
            or obs.facts.get("team") is True
            or _opt_number(obs.facts.get("difficulty")) is None
        ):
            continue
        problem_ref = _opt_str(obs.facts.get("problem_ref"))
        if problem_ref is None:
            continue
        key = (obs.source, problem_ref)
        if key not in accepted_by_problem:
            accepted_by_problem[key] = obs

    accepted = sorted(accepted_by_problem.values(), key=_time_key)
    if not accepted:
        return None
    hard = [
        obs
        for obs in accepted
        if (_opt_number(obs.facts.get("difficulty")) or 0.0) >= CP_HARD_DIFFICULTY
    ]
    middle = [
        obs
        for obs in accepted
        if CP_MID_DIFFICULTY_MIN
        <= (_opt_number(obs.facts.get("difficulty")) or 0.0)
        <= CP_MID_DIFFICULTY_MAX
    ]
    practice_hard = [
        obs
        for obs in hard
        if obs.facts.get("participant_kind") in CP_PRACTICE_KINDS
    ]

    raw_ratings = [
        obs
        for obs in snapshot.observations
        if obs.source == CP_RATING_SOURCE
        and obs.stream == "ratings"
        and obs.origin != "import"
        and obs.occurred_at is not None
        and _opt_number(obs.facts.get("after")) is not None
    ]

    def rating_key(obs: c.Observation) -> str:
        ref = _opt_str(obs.facts.get("contest_ref"))
        return ref if ref is not None else obs.event_ref

    ratings = sorted(_latest_by_key(raw_ratings, rating_key), key=_time_key)
    latest_rating = ratings[-1] if ratings else None
    latest_after = (
        _opt_number(latest_rating.facts.get("after"))
        if latest_rating is not None
        else None
    )

    evidence: set[str] = set()
    parts: list[str] = []
    if len(hard) >= CP_HARD_MIN_COUNT and len(middle) <= CP_MID_MAX_COUNT:
        evidence.update(obs.id for obs in hard)
        evidence.update(obs.id for obs in middle)
        parts.append(
            f"{len(hard)} accepted problems have difficulty >= {CP_HARD_DIFFICULTY} "
            f"while only {len(middle)} accepted problem(s) are in "
            f"{CP_MID_DIFFICULTY_MIN}-{CP_MID_DIFFICULTY_MAX}"
        )
    if (
        len(practice_hard) >= CP_HARD_MIN_COUNT
        and latest_rating is not None
        and latest_after is not None
        and latest_after < CP_LOW_RATING
    ):
        evidence.update(obs.id for obs in practice_hard)
        evidence.add(latest_rating.id)
        parts.append(
            f"{len(practice_hard)} practice-only accepted problems have difficulty "
            f">= {CP_HARD_DIFFICULTY} while the latest contest rating is "
            f"{latest_after:g} (< {CP_LOW_RATING})"
        )
    if not parts:
        return None
    return Signal(
        code=c.CP_DIFFICULTY_CLIFF,
        evidence_ids=tuple(sorted(evidence)),
        detail="; ".join(parts),
    )


def ml_unverified_metric_jump(snapshot: Snapshot) -> Signal | None:
    """High self-reported ML metrics without tracked training or lineage."""
    high_metrics = [
        obs
        for obs in snapshot.observations
        if obs.stream == "metrics"
        and obs.source in ML_SOURCES
        and obs.origin != "import"
        and obs.facts.get("context") == "reported"
        and obs.facts.get("metric") in ML_HIGH_METRICS
        and (_opt_number(obs.facts.get("value")) or -1.0)
        >= ML_HIGH_METRIC_VALUE
    ]
    if not high_metrics:
        return None

    def version_key(obs: c.Observation) -> str:
        revision = _opt_str(obs.facts.get("revision_ref"))
        if revision is not None:
            return f"{obs.source}:{revision}"
        return f"{obs.source}:event:{obs.event_ref}"

    raw_versions = [
        obs
        for obs in snapshot.observations
        if obs.stream == "versions"
        and obs.source in ML_SOURCES
        and obs.origin != "import"
    ]
    versions = _latest_by_key(raw_versions, version_key)

    evidence: set[str] = set()
    parts: list[str] = []
    for metric in sorted(high_metrics, key=lambda obs: obs.id):
        same_source = [obs for obs in versions if obs.source == metric.source]
        if not same_source:
            same_source = versions
        revision_ref = _opt_str(metric.facts.get("revision_ref"))
        linked = [
            obs
            for obs in same_source
            if revision_ref is not None
            and _opt_str(obs.facts.get("revision_ref")) == revision_ref
        ]
        if not linked and revision_ref is not None:
            linked = [
                obs
                for obs in versions
                if _opt_str(obs.facts.get("revision_ref")) == revision_ref
            ]
        artifact_ref = _opt_str(metric.artifact_ref)
        if artifact_ref is None:
            for obs in linked:
                artifact_ref = _opt_str(obs.artifact_ref)
                if artifact_ref is not None:
                    break
        scoped = [
            obs for obs in same_source if artifact_ref is not None and obs.artifact_ref == artifact_ref
        ]
        if not scoped:
            scoped = same_source

        marker_versions = linked if linked else scoped
        has_training_marker = any(
            obs.facts.get("training_marker") is True for obs in marker_versions
        )
        has_parent_lineage = any(
            _opt_str(obs.facts.get("parent_ref")) is not None for obs in scoped
        )
        has_lineage = has_parent_lineage or len(scoped) > 1
        if has_training_marker and has_lineage:
            continue

        evidence.add(metric.id)
        evidence.update(obs.id for obs in linked)
        evidence.update(obs.id for obs in scoped)
        reasons: list[str] = []
        if not has_training_marker:
            reasons.append("no tracked training marker (training_marker=True)")
        if not has_lineage:
            reasons.append("no parent revision lineage")
        metric_name = metric.facts.get("metric")
        metric_value = _opt_number(metric.facts.get("value"))
        parts.append(
            f"{metric_name} {metric_value:g} (reported) has "
            + " and ".join(reasons)
        )
    if not parts:
        return None
    return Signal(
        code=c.ML_UNVERIFIED_METRIC_JUMP,
        evidence_ids=tuple(sorted(evidence)),
        detail="; ".join(parts),
    )


def cross_platform_contradiction(snapshot: Snapshot) -> Signal | None:
    """Self-reported CP claims contradicted by Codeforces, or self-report-only."""
    observations = list(snapshot.observations)
    if not observations:
        return None
    qualifying_counts: list[tuple[c.Observation, str]] = []
    for obs in observations:
        if (
            obs.stream != "counts"
            or obs.source not in SELF_REPORT_COUNT_SOURCES
            or obs.authority != "self_report"
        ):
            continue
        solved = _opt_number(obs.facts.get("solved"))
        rating = _opt_number(obs.facts.get("rating"))
        claimed: list[str] = []
        if solved is not None and solved >= SELF_REPORT_SOLVED_THRESHOLD:
            claimed.append(f"solved {solved:g}")
        if rating is not None and rating >= SELF_REPORT_RATING_THRESHOLD:
            claimed.append(f"rating {rating:g}")
        if claimed:
            qualifying_counts.append((obs, ", ".join(claimed)))

    if qualifying_counts:
        evidence: set[str] = set()
        for obs, _ in qualifying_counts:
            evidence.add(obs.id)
        contradiction_parts: list[str] = []

        raw_ratings = [
            obs
            for obs in observations
            if obs.source == CP_RATING_SOURCE
            and obs.stream == "ratings"
            and obs.origin != "import"
            and obs.occurred_at is not None
            and _opt_number(obs.facts.get("after")) is not None
        ]

        def rating_key(obs: c.Observation) -> str:
            ref = _opt_str(obs.facts.get("contest_ref"))
            return ref if ref is not None else obs.event_ref

        ratings = sorted(_latest_by_key(raw_ratings, rating_key), key=_time_key)
        if ratings:
            latest = ratings[-1]
            latest_after = _opt_number(latest.facts.get("after"))
            if latest_after is not None and latest_after < CONTRADICTION_LOW_RATING:
                evidence.add(latest.id)
                contradiction_parts.append(
                    f"latest codeforces rating is {latest_after:g} "
                    f"(< {CONTRADICTION_LOW_RATING})"
                )

        contest_submissions = []
        for obs in observations:
            if (
                obs.source != CP_RATING_SOURCE
                or obs.stream != "submissions"
                or obs.origin == "import"
                or obs.facts.get("team") is True
                or obs.facts.get("verdict") in ("pending", "skipped")
                or obs.facts.get("verdict") not in c.VERDICTS
            ):
                continue
            kind = obs.facts.get("participant_kind")
            has_contest = _opt_str(obs.facts.get("contest_ref")) is not None
            if kind != "contest" and not (kind is None and has_contest):
                continue
            contest_submissions.append(obs)
        if len(contest_submissions) >= CONTRADICTION_MIN_CONTEST_SUBMISSIONS:
            accepted = sum(
                1
                for obs in contest_submissions
                if obs.facts.get("verdict") == "accepted"
            )
            if accepted / len(contest_submissions) < CONTRADICTION_MAX_AC_RATE:
                evidence.update(obs.id for obs in contest_submissions)
                contradiction_parts.append(
                    f"{len(contest_submissions)} contest submissions have an "
                    f"accepted rate of {accepted / len(contest_submissions):.0%} "
                    f"(< {CONTRADICTION_MAX_AC_RATE:.0%})"
                )

        if contradiction_parts:
            claims = "; ".join(
                f"self-reported claim from {obs.source}: {claim}"
                for obs, claim in sorted(
                    qualifying_counts, key=lambda item: item[0].id
                )
            )
            return Signal(
                code=c.CROSS_PLATFORM_CONTRADICTION,
                evidence_ids=tuple(sorted(evidence)),
                detail=f"{claims}, while " + " and ".join(contradiction_parts),
            )

    if {obs.authority for obs in observations} == {"self_report"}:
        return Signal(
            code=c.SELF_REPORT_ONLY,
            evidence_ids=tuple(sorted(obs.id for obs in observations)),
            detail=(
                f"{len(observations)} recorded observation(s) are self-reported "
                "with no platform, session or issuer corroboration"
            ),
        )
    return None


def compute_signals(snapshot: Snapshot) -> list[Signal]:
    """Run every detection family; a family contributes at most one signal."""
    signals: list[Signal] = []
    for detector in (
        interval_regularity,
        repeated_trace,
        idle_fraction_signal,
        padding_contradiction,
        duplicate_delivery,
        commit_burst_farming,
        bulk_code_dump,
        trivial_self_merged_prs,
        unmodified_fork,
        commit_timestamp_skew,
        cp_rating_spike,
        cp_burst_ac_rate,
        cp_difficulty_cliff,
        ml_unverified_metric_jump,
        cross_platform_contradiction,
    ):
        signal = detector(snapshot)
        if signal is not None:
            signals.append(signal)
    signals.sort(key=lambda s: (s.code, s.evidence_ids))
    return signals
