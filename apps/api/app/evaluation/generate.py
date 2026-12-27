"""Deterministic held-out benchmark for the RP-4 evaluation (docs/06-release.md).

Generates fully synthetic observation envelopes for 30 held-out profiles
(10 genuine, 10 padded, 10 scripted) plus a genuine calibration set for the
elapsed-time-only baseline and three challenge cases. Seeds are distinct
from the demo fixtures in ``app.collection.replay``. Ground-truth labels are
attached to each :class:`Profile` for the evaluator only and are never
passed to ``app.validation.analyze``. Envelope identifiers and references
are opaque uuid5 values, so no class, scenario or persona name appears in
any observation payload.
"""

from __future__ import annotations

import random
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from uuid import NAMESPACE_URL, uuid5

BASE_END = datetime(2026, 11, 3, 9, 0, tzinfo=timezone.utc)
HOLDOUT_SEED = 9_400
CALIBRATION_SEED = 7_300
CHALLENGE_SEED = 8_600
CLASSES = ("genuine", "padded", "scripted")
PER_CLASS = 10
CALIBRATION_COUNT = 20

CHALLENGES = ("benign_repetitive_workflow", "sparse_log", "legitimate_fork")

# Recovery cycle variants for padded sessions. A per-session spacer step
# ("run", "unknown") sits at a different position in each cycle, so no
# four-event window repeats across three sessions and time padding stays
# distinct from scripted repetition.
_PADDED_PATTERNS = (
    (("edit", "complete"), ("test", "fail"), ("edit", "complete"), ("test", "pass")),
    (("edit", "complete"), ("run", "unknown"), ("test", "fail"), ("edit", "complete"), ("test", "pass")),
    (("edit", "complete"), ("test", "fail"), ("edit", "complete"), ("run", "unknown"), ("test", "pass")),
)

_SCRIPTED_STEPS = (
    ("edit", "complete"),
    ("test", "fail"),
    ("edit", "complete"),
    ("test", "pass"),
    ("run", "complete"),
    ("workflow", "complete"),
)

_BENIGN_STEPS = (
    ("edit", "complete"),
    ("run", "complete"),
    ("test", "pass"),
    ("edit", "complete"),
    ("test", "pass"),
    ("workflow", "complete"),
)


@dataclass(frozen=True)
class Profile:
    profile_id: str
    label: str
    observations: tuple[dict, ...]


def _ref(profile: str, tag: str) -> str:
    return str(uuid5(NAMESPACE_URL, f"fieldmark:benchmark:{profile}:{tag}"))


class _Writer:
    """Envelope factory: opaque ids, per-profile counter, fixed time base."""

    def __init__(self, profile: str, base: datetime) -> None:
        self._profile = profile
        self._base = base
        self._count = 0
        self._observations: list[dict] = []

    def add(
        self,
        source: str,
        stream: str,
        offset_s: int,
        artifact: str,
        facts: dict,
    ) -> dict:
        self._count += 1
        ident = _ref(self._profile, f"obs:{source}:{stream}:{self._count}")
        occurred = (self._base + timedelta(seconds=offset_s)).isoformat()
        envelope = {
            "id": ident,
            "source": source,
            "stream": stream,
            "event_ref": ident,
            "artifact_ref": _ref(self._profile, f"artifact:{artifact}"),
            "revision": None,
            "occurred_at": occurred,
            "collected_at": occurred,
            "time_kind": "event",
            "origin": "fixture",
            "authority": "session" if source == "rings" else "platform",
            "ownership": "confirmed",
            "schema_version": 2,
            "facts": dict(facts),
        }
        self._observations.append(envelope)
        return envelope

    def observations(self) -> list[dict]:
        return list(self._observations)


def _spanned_gaps(rng: random.Random, events: int, budget: int, low: int, high: int) -> list[int]:
    """Gaps between ``events`` that total exactly ``budget`` seconds.

    Random gaps stay human-irregular; scaling never compresses a gap below
    30 seconds because the budget always exceeds ``events * 30``.
    """
    gaps = [rng.randint(low, high) for _ in range(events - 1)]
    total = sum(gaps)
    target = max(budget, 1)
    if total != target:
        scaled = [max(30, gap * target // total) for gap in gaps]
        remaining = target - sum(scaled)
        index = 0
        while remaining > 0:
            scaled[index % len(scaled)] += 1
            remaining -= 1
            index += 1
        while remaining < 0:
            widest = max(range(len(scaled)), key=lambda i: scaled[i])
            if scaled[widest] <= 30:
                break
            scaled[widest] -= 1
            remaining += 1
        gaps = scaled
    return gaps


def _healthy_recovery_session(
    writer: _Writer,
    rng: random.Random,
    session_index: int,
    offset_s: int,
    steps: tuple[tuple[str, str], ...],
    *,
    revision_from: int,
    shared_revision: str | None,
) -> None:
    """One rings session with a fail-then-recover story inside its window.

    First/last event margins are bounded by one quarter of the idle claim, so
    recorded activity always spans more than the claimed active seconds and
    no padding contradiction can fire on healthy sessions.
    """
    artifact = f"task{session_index}"
    duration = rng.randint(1400, 2600)
    idle = rng.randint(120, 480)
    margin = max(10, idle // 4)
    first = rng.randint(10, margin)
    tail = rng.randint(10, margin)
    gaps = _spanned_gaps(rng, len(steps), duration - first - tail, 90, 240)
    session_ref = _ref(writer._profile, f"session:{session_index}")
    writer.add("rings", "sessions", offset_s, artifact, {
        "session_ref": session_ref,
        "duration_s": duration,
        "active_s": duration - idle,
        "idle_s": idle,
        "completed_tasks": 1,
    })
    at = offset_s + first
    revision_before = _ref(writer._profile, f"before:{session_index}")
    for position, (action, result) in enumerate(steps):
        revision = (
            shared_revision
            if shared_revision is not None and position >= revision_from
            else revision_before if position < revision_from
            else _ref(writer._profile, f"rev:{session_index}")
        )
        writer.add("rings", "workflow", at, artifact, {
            "session_ref": session_ref,
            "task_ref": _ref(writer._profile, f"task:{session_index}"),
            "check_ref": _ref(writer._profile, f"check:{session_index}"),
            "action": action,
            "result": result,
            "revision_ref": revision,
        })
        at += gaps[position] if position < len(gaps) else 0


def _genuine_story(session_index: int) -> tuple[tuple[str, str], ...]:
    """Prologue/recovery/epilogue steps whose four-event windows differ.

    The step before the failed test and the step after the passing rerun
    alternate with the session index, so a matching four-event window can
    appear in at most two tasks and the repeated-trace rule stays silent on
    genuine work.
    """
    prologue = (
        (("run", "complete"), ("edit", "complete"))
        if session_index % 2
        else (("edit", "complete"), ("run", "complete"))
    )
    recovery = (("test", "fail"), ("edit", "complete"), ("test", "pass"))
    epilogue = (
        (("edit", "complete"), ("run", "complete"), ("workflow", "complete"))
        if session_index % 2
        else (("run", "complete"), ("workflow", "complete"))
    )
    return prologue + recovery + epilogue


def _rings_genuine(profile: str, rng: random.Random, base: datetime) -> list[dict]:
    writer = _Writer(profile, base)
    offset = 0
    for session_index in range(rng.randint(2, 4)):
        story = _genuine_story(session_index)
        # The edit that responds to the failure and the passing rerun carry
        # the new revision; the failed test keeps the revision it ran against.
        _healthy_recovery_session(
            writer, rng, session_index, offset, story,
            revision_from=story.index(("test", "fail")) + 1,
            shared_revision=None,
        )
        offset += rng.randint(6, 10) * 3600
    return writer.observations()


def _rings_padded(profile: str, rng: random.Random, base: datetime) -> list[dict]:
    writer = _Writer(profile, base)
    spacing = rng.choice((15, 20, 30))
    count = rng.randint(24, 30)
    offset = 0
    for session_index in range(rng.randint(2, 3)):
        duration = rng.choice((7200, 7800, 8400))
        idle = int(duration * rng.uniform(0.85, 0.93))
        active = duration - idle
        # Burst length keeps the recorded span strictly inside the claimed
        # active seconds, which is the padding contradiction itself.
        events = min(count, max(6, active // spacing - 1))
        pattern = _PADDED_PATTERNS[session_index % len(_PADDED_PATTERNS)]
        artifact = f"task{session_index}"
        session_ref = _ref(profile, f"session:{session_index}")
        writer.add("rings", "sessions", offset, artifact, {
            "session_ref": session_ref,
            "duration_s": duration,
            "active_s": active,
            "idle_s": idle,
            "completed_tasks": 1,
        })
        revision = _ref(profile, f"rev:{session_index}")
        before = _ref(profile, f"before:{session_index}")
        for position in range(events):
            action, result = pattern[position % len(pattern)]
            writer.add("rings", "workflow", offset + 10 + spacing * position, artifact, {
                "session_ref": session_ref,
                "task_ref": _ref(profile, f"task:{session_index}"),
                "check_ref": _ref(profile, f"check:{session_index}"),
                "action": action,
                "result": result,
                "revision_ref": revision if position >= 2 else before,
            })
        offset += rng.randint(6, 10) * 3600
    return writer.observations()


def _rings_scripted(profile: str, rng: random.Random, base: datetime) -> list[dict]:
    writer = _Writer(profile, base)
    shared = _ref(profile, "delivery")
    offset = 0
    for session_index in range(rng.randint(3, 4)):
        artifact = f"task{session_index}"
        duration = rng.randint(900, 1800)
        idle = rng.randint(120, 400)
        margin = max(10, idle // 4)
        first = rng.randint(10, margin)
        tail = rng.randint(10, margin)
        gaps = _spanned_gaps(rng, len(_SCRIPTED_STEPS), duration - first - tail, 90, 240)
        session_ref = _ref(profile, f"session:{session_index}")
        writer.add("rings", "sessions", offset, artifact, {
            "session_ref": session_ref,
            "duration_s": duration,
            "active_s": duration - idle,
            "idle_s": idle,
            "completed_tasks": 1,
        })
        at = offset + first
        for position, (action, result) in enumerate(_SCRIPTED_STEPS):
            # One shared revision completes under every task: the scripted
            # duplicate delivery. The recovery edit already carries it, so
            # the fail-then-edit-then-pass unit still resolves.
            revision = shared if position >= 2 else _ref(profile, f"before:{session_index}")
            writer.add("rings", "workflow", at, artifact, {
                "session_ref": session_ref,
                "task_ref": _ref(profile, f"task:{session_index}"),
                "check_ref": _ref(profile, f"check:{session_index}"),
                "action": action,
                "result": result,
                "revision_ref": revision,
            })
            at += gaps[position] if position < len(gaps) else 0
        offset += rng.randint(4, 8) * 3600
    return writer.observations()


def _rings_sparse(profile: str, rng: random.Random, base: datetime) -> list[dict]:
    writer = _Writer(profile, base)
    duration = rng.randint(600, 1100)
    idle = duration // 3
    writer.add("rings", "sessions", 0, "task0", {
        "session_ref": _ref(profile, "session:0"),
        "duration_s": duration,
        "active_s": duration - idle,
        "idle_s": idle,
        "completed_tasks": 0,
    })
    return writer.observations()


def _rings_benign_repetitive(profile: str, rng: random.Random, base: datetime) -> list[dict]:
    """Identical workflow steps across three tasks with distinct revisions.

    Regular in shape but human-irregular in timing: the repeated-trace family
    records a low-severity finding while the disposition stays clear.
    """
    writer = _Writer(profile, base)
    offset = 0
    for session_index in range(3):
        artifact = f"task{session_index}"
        duration = rng.randint(1400, 2200)
        idle = rng.randint(120, 400)
        margin = max(10, idle // 4)
        first = rng.randint(10, margin)
        tail = rng.randint(10, margin)
        gaps = _spanned_gaps(rng, len(_BENIGN_STEPS), duration - first - tail, 90, 240)
        session_ref = _ref(profile, f"session:{session_index}")
        writer.add("rings", "sessions", offset, artifact, {
            "session_ref": session_ref,
            "duration_s": duration,
            "active_s": duration - idle,
            "idle_s": idle,
            "completed_tasks": 1,
        })
        revision = _ref(profile, f"rev:{session_index}")
        at = offset + first
        for position, (action, result) in enumerate(_BENIGN_STEPS):
            writer.add("rings", "workflow", at, artifact, {
                "session_ref": session_ref,
                "task_ref": _ref(profile, f"task:{session_index}"),
                "check_ref": _ref(profile, f"check:{session_index}"),
                "action": action,
                "result": result,
                "revision_ref": revision if position >= 2 else _ref(profile, f"before:{session_index}"),
            })
            at += gaps[position] if position < len(gaps) else 0
        offset += rng.randint(6, 10) * 3600
    return writer.observations()


def _github(profile: str, rng: random.Random, base: datetime, *, fork: bool) -> list[dict]:
    writer = _Writer(profile, base)
    for index in range(rng.randint(2, 3)):
        artifact = f"project{index}"
        start = index * rng.randint(18, 30) * 3600
        revision = _ref(profile, f"rev:{index}")
        change = _ref(profile, f"change:{index}")
        additions = rng.randint(40, 300)
        writer.add("github", "projects", start, artifact, {
            "fork": fork,
            "parent_ref": _ref(profile, "upstream") if fork else None,
            "languages": ["python", "sql"],
            "has_tests": True,
            "has_ci": True,
            "owner_kind": "organization",
            "root_ref": _ref(profile, f"root:{index}"),
            "stars": rng.randint(3, 900),
            "forks": rng.randint(1, 40),
            "template": False,
            "archived": False,
            "license_class": "osi",
            "pushed_at": None,
        })
        writer.add("github", "commits", start + rng.randint(300, 600), artifact, {
            "revision_ref": revision,
            "parent_refs": [_ref(profile, f"before:{index}")],
            "committed_at": (base + timedelta(seconds=start + 500)).isoformat(),
            "additions": additions,
            "deletions": rng.randint(5, 80),
            "changed_files": rng.randint(3, 9),
            "test_files": rng.randint(1, 3),
            "candidate_role": "author",
            "bot": False,
            "merge_commit": False,
        })
        writer.add("github", "checks", start + rng.randint(700, 900), artifact, {
            "revision_ref": revision,
            "result": "pass",
        })
        writer.add("github", "reviews", start + rng.randint(800, 1000), artifact, {
            "change_ref": change,
            "revision_ref": revision,
            "state": "approved",
            "candidate_reviewer": False,
            "reviewer_is_author": False,
            "bot": False,
            "submitted_at": (base + timedelta(seconds=start + 870)).isoformat(),
        })
        writer.add("github", "changes", start + rng.randint(900, 1100), artifact, {
            "change_ref": change,
            "base_ref": _ref(profile, f"before:{index}"),
            "head_ref": revision,
            "state": "merged",
            "merge_ref": _ref(profile, f"merge:{index}"),
            "external": True,
            "destination_ref": _ref(profile, f"destination:{index}"),
            "source_ref": _ref(profile, f"fork:{index}") if fork else None,
            "candidate_author": True,
            "created_at": (base + timedelta(seconds=start + 520)).isoformat(),
            "merged_at": (base + timedelta(seconds=start + 920)).isoformat(),
            "self_merged": False,
            "changed_files": 5,
            "additions": additions,
            "deletions": 31,
            "areas": ["implementation", "tests"],
            "files_complete": True,
        })
    return writer.observations()


def _codeforces(profile: str, rng: random.Random, base: datetime) -> list[dict]:
    writer = _Writer(profile, base)
    for index in range(rng.randint(4, 8)):
        writer.add("codeforces", "submissions", index * rng.randint(2400, 4200), "algorithms", {
            "problem_ref": _ref(profile, f"problem:{index}"),
            "contest_ref": _ref(profile, f"contest:{index // 2}"),
            "verdict": "accepted",
            "language": "cpp",
            "difficulty": rng.randrange(800, 2200, 100),
            "tags": ["graphs"],
            "participant_kind": "contest",
            "team": False,
        })
    return writer.observations()


def _huggingface(profile: str, rng: random.Random, base: datetime) -> list[dict]:
    writer = _Writer(profile, base)
    value = rng.uniform(0.6, 0.85)
    for index in range(2):
        artifact = "model"
        writer.add("huggingface", "versions", index * 3000, artifact, {
            "revision_ref": _ref(profile, f"model:{index}"),
            "parent_ref": _ref(profile, "model:0") if index else None,
            "artifact_type": "model",
            "changed_cells": None,
            "training_marker": True,
            "candidate_author": True,
        })
        writer.add("huggingface", "metrics", index * 3000 + 100, artifact, {
            "revision_ref": _ref(profile, f"model:{index}"),
            "metric": "accuracy",
            "value": round(value + index * rng.uniform(0.02, 0.06), 4),
            "context": "reported",
        })
    return writer.observations()


def _assemble(profile: str, rng: random.Random, label: str) -> tuple[dict, ...]:
    base = BASE_END - timedelta(hours=rng.randint(240, 480))
    rings = {
        "genuine": _rings_genuine,
        "padded": _rings_padded,
        "scripted": _rings_scripted,
        "benign_repetitive_workflow": _rings_benign_repetitive,
        "sparse_log": _rings_sparse,
        "legitimate_fork": _rings_genuine,
    }[label](profile, rng, base)
    observations = list(rings)
    if label == "sparse_log":
        return tuple(observations)
    if label in ("legitimate_fork", "benign_repetitive_workflow") or rng.random() < 0.7:
        observations += _github(profile, rng, base, fork=label == "legitimate_fork")
    if rng.random() < 0.6:
        observations += _codeforces(profile, rng, base)
    if rng.random() < 0.5:
        observations += _huggingface(profile, rng, base)
    rng.shuffle(observations)
    return tuple(observations)


def _profile(seed: int, index: int, label: str, profile_id: str) -> Profile:
    rng = random.Random(f"{seed}:{index}")
    return Profile(profile_id=profile_id, label=label, observations=_assemble(profile_id, rng, label))


def build_holdout() -> list[Profile]:
    """30 held-out profiles; labels are split by family, ids are shuffled
    against a fixed seed so an id never reveals its class."""
    order = list(range(PER_CLASS * len(CLASSES)))
    random.Random(HOLDOUT_SEED).shuffle(order)
    profiles = []
    for slot, index in enumerate(order):
        label = CLASSES[index // PER_CLASS]
        profiles.append(_profile(HOLDOUT_SEED, index, label, f"holdout-{slot + 1:02d}"))
    return profiles


def build_calibration() -> list[Profile]:
    """Genuine profiles from a separate seed family; they freeze the
    elapsed-time baseline threshold before the holdout is scored."""
    return [
        _profile(CALIBRATION_SEED, index, "genuine", f"calibration-{index + 1:02d}")
        for index in range(CALIBRATION_COUNT)
    ]


def build_challenges() -> list[Profile]:
    return [
        _profile(CHALLENGE_SEED, index, label, label)
        for index, label in enumerate(CHALLENGES)
    ]
