"""Detection rules v1 (docs/02-analysis.md).

Pure functions over a validated snapshot. Each rule yields at most one
structured Signal; a signal is context until combined by triage. Negative
controls: imported duplicates (origin=import), scheduled/bot activity,
practice-mode competitive programming and reading/background training are
excluded from the signal families that would otherwise misfire on them.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from typing import Iterable

from . import contracts as c
from .snapshot import Snapshot, order_events

REGULARITY_MIN_INTERVALS = 20
REGULARITY_BUCKET_FRACTION = 0.9
REPEATED_SEQUENCE_LENGTH = 4
REPEATED_SEQUENCE_TASKS = 3
IDLE_FRACTION_THRESHOLD = 0.8
IDLE_SESSION_MIN_SECONDS = 30 * 60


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
    by_artifact: dict[str, set[str]] = defaultdict(set)
    for change in changes:
        artifact_ref = change.artifact_ref
        change_ref = change.facts.get("change_ref")
        if isinstance(artifact_ref, str) and isinstance(change_ref, str):
            by_artifact[artifact_ref].add(change_ref)
    for artifact_ref, change_refs in sorted(by_artifact.items()):
        if len(change_refs) >= 2:
            matching = [o for o in changes if o.artifact_ref == artifact_ref]
            return Signal(
                code=c.DUPLICATE_DELIVERY,
                evidence_ids=tuple(sorted(o.id for o in matching)),
                detail=(
                    f"The same artifact was delivered under {len(change_refs)} distinct changes."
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
    ):
        signal = detector(snapshot)
        if signal is not None:
            signals.append(signal)
    signals.sort(key=lambda s: (s.code, s.evidence_ids))
    return signals
