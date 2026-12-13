"""Work-unit derivation (docs/02-analysis.md unit of work, docs/03-scoring.md).

A change with its commits, CI, reviews, release and session is one work unit
per skill. Stable family keys prevent double counting: one unit per
(stream-kind, family) and a second observation of the same action never
increases depth. Units are derived from observations only; claim linkage
adds caching units separately (see service.build_claim_units).
"""

from __future__ import annotations

import hashlib
from collections import defaultdict
from dataclasses import dataclass
from typing import Any, Iterable

from . import contracts as c
from .contracts import Snapshot
from .snapshot import order_events

FORGE_SOURCES = frozenset({"github", "gitlab"})
CP_SOURCES = frozenset({"codeforces", "atcoder"})
ML_SOURCES = frozenset({"kaggle", "huggingface"})


@dataclass(frozen=True)
class Unit:
    id: str
    skill: str
    family: str  # stable logical family key: task_ref / change_ref / problem_ref / revision
    kind: str  # rings | forge | cp | ml | release | assessment | claim
    evidence_ids: tuple[str, ...]
    action: bool
    result: bool
    independent: bool = False
    independent_kind: str | None = None
    level_zero: bool = False
    note: str | None = None


def _is_true(value: Any) -> bool:
    return value is True


def _is_false(value: Any) -> bool:
    return value is False


def _unit_id(skill: str, family: str) -> str:
    digest = hashlib.sha256(f"{skill}:{family}".encode("utf-8")).hexdigest()[:16]
    return f"unit:{skill}:{digest}"


def _sorted_ids(observations: Iterable[c.Observation]) -> tuple[str, ...]:
    return tuple(sorted(o.id for o in observations))


# --------------------------------------------------------------------------
# Rings: debugging via fail -> edit -> pass on the same task and check.
# --------------------------------------------------------------------------


def _same_check(fail: c.Observation, pas: c.Observation) -> tuple[bool, str | None]:
    fail_check = fail.facts.get("check_ref")
    pass_check = pas.facts.get("check_ref")
    if isinstance(fail_check, str) and isinstance(pass_check, str):
        if fail_check != pass_check:
            return False, "fail and pass reference different checks"
    fail_rev = fail.facts.get("revision_ref")
    pass_rev = pas.facts.get("revision_ref")
    if isinstance(fail_rev, str) and isinstance(pass_rev, str) and fail_rev == pass_rev:
        return False, "rerun tested the same revision that failed"
    if isinstance(fail_check, str) or isinstance(pass_check, str):
        return True, "same-check reference not available on both events"
    return True, None


def build_rings_units(
    snapshot: Snapshot,
) -> tuple[list[Unit], list[tuple[str, tuple[str, ...]]]]:
    """Debugging units; returns (units, uncertain task refs for findings)."""
    workflow = [
        o
        for o in snapshot.observations
        if o.stream == "workflow" and o.origin != "import"
    ]
    groups: dict[str, list[c.Observation]] = defaultdict(list)
    for event in workflow:
        task_ref = event.facts.get("task_ref")
        if isinstance(task_ref, str) and task_ref:
            groups[task_ref].append(event)

    units: list[Unit] = []
    uncertain_tasks: list[tuple[str, tuple[str, ...]]] = []
    for task_ref in sorted(groups):
        ordered, uncertain = order_events(groups[task_ref])
        if uncertain:
            uncertain_tasks.append((task_ref, _sorted_ids(groups[task_ref])))
            continue
        fails = [
            (i, o)
            for i, o in enumerate(ordered)
            if o.facts.get("result") == "fail" and o.facts.get("action") in ("test", "run")
        ]
        if not fails:
            continue
        for fail_index, fail_event in fails:
            edits = [
                o for o in ordered[fail_index + 1 :] if o.facts.get("action") == "edit"
            ]
            if not edits:
                continue
            edit_event = edits[0]
            edit_index = ordered.index(edit_event)
            passes = [
                o
                for o in ordered[edit_index + 1 :]
                if o.facts.get("result") == "pass"
                and o.facts.get("action") in ("test", "run")
            ]
            note: str | None = None
            chosen: c.Observation | None = None
            for pas in passes:
                ok, why = _same_check(fail_event, pas)
                if not ok:
                    continue
                edit_rev = edit_event.facts.get("revision_ref")
                pass_rev = pas.facts.get("revision_ref")
                if isinstance(edit_rev, str) and isinstance(pass_rev, str):
                    if edit_rev != pass_rev:
                        continue
                if isinstance(edit_rev, str) or isinstance(pass_rev, str):
                    note = "edit-to-pass revision link not available on both events"
                chosen = pas
                note = note or why
                break
            if chosen is None:
                continue
            units.append(
                Unit(
                    id=_unit_id("debugging", task_ref),
                    skill="debugging",
                    family=task_ref,
                    kind="rings",
                    evidence_ids=_sorted_ids((fail_event, edit_event, chosen)),
                    action=True,
                    result=True,
                    independent=False,
                    note=note,
                )
            )
            break
    units.sort(key=lambda u: u.id)
    uncertain_tasks.sort(key=lambda item: item[0])
    return units, uncertain_tasks


# --------------------------------------------------------------------------
# Forges (GitHub / GitLab): testing, delivery, collaboration.
# --------------------------------------------------------------------------


def _forge_observations(snapshot: Snapshot) -> list[c.Observation]:
    return [o for o in snapshot.observations if o.source in FORGE_SOURCES]


def _index_checks(snapshot: Snapshot) -> dict[str, list[c.Observation]]:
    index: dict[str, list[c.Observation]] = defaultdict(list)
    for obs in _forge_observations(snapshot):
        if obs.stream != "checks":
            continue
        revision_ref = obs.facts.get("revision_ref")
        if isinstance(revision_ref, str):
            index[revision_ref].append(obs)
    return dict(index)


def _index_membership(
    snapshot: Snapshot,
) -> tuple[dict[str, list[tuple[str, str]]], dict[str, list[tuple[str, str]]]]:
    """(change_ref -> (revision_ref, relation)), (revision_ref -> (change_ref, relation))."""
    by_change: dict[str, list[tuple[str, str]]] = defaultdict(list)
    by_revision: dict[str, list[tuple[str, str]]] = defaultdict(list)
    for obs in snapshot.observations:
        if obs.stream != "revision_membership":
            continue
        change_ref = obs.facts.get("change_ref")
        revision_ref = obs.facts.get("revision_ref")
        relation = obs.facts.get("relation")
        if (
            isinstance(change_ref, str)
            and isinstance(revision_ref, str)
            and relation in c.MEMBERSHIP_RELATIONS
        ):
            by_change[change_ref].append((revision_ref, relation))
            by_revision[revision_ref].append((change_ref, relation))
    return dict(by_change), dict(by_revision)


def _independent_review(
    reviews_by_change: dict[str, list[c.Observation]], change_ref: str
) -> bool:
    for review in reviews_by_change.get(change_ref, []):
        if review.facts.get("state") != "approved":
            continue
        if _is_true(review.facts.get("candidate_reviewer")):
            continue
        if _is_true(review.facts.get("reviewer_is_author")):
            continue
        if _is_true(review.facts.get("bot")):
            continue
        return True
    return False


def build_forge_units(snapshot: Snapshot) -> list[Unit]:
    obs = _forge_observations(snapshot)
    checks_by_revision = _index_checks(snapshot)
    membership_by_change, membership_by_revision = _index_membership(snapshot)

    commits = [o for o in obs if o.stream == "commits"]
    changes_by_ref: dict[str, c.Observation] = {}
    for o in obs:
        if o.stream == "changes":
            ref = o.facts.get("change_ref")
            if isinstance(ref, str):
                changes_by_ref[ref] = o
    reviews_by_change: dict[str, list[c.Observation]] = defaultdict(list)
    for o in obs:
        if o.stream == "reviews":
            ref = o.facts.get("change_ref")
            if isinstance(ref, str):
                reviews_by_change[ref].append(o)

    def revision_pass(revision_ref: str) -> bool:
        return any(
            check.facts.get("result") == "pass"
            for check in checks_by_revision.get(revision_ref, [])
        )

    def change_pass(change: c.Observation) -> bool:
        change_ref = str(change.facts["change_ref"])
        candidates = [
            ref
            for ref, _ in membership_by_change.get(change_ref, [])
        ]
        for ref in (change.facts.get("head_ref"), change.facts.get("merge_ref")):
            if isinstance(ref, str) and ref not in candidates:
                candidates.append(ref)
        return any(revision_pass(ref) for ref in candidates)

    units: list[Unit] = []
    covered_revisions: set[str] = set()
    covered_changes: set[str] = set()

    for change in changes_by_ref.values():
        change_ref = str(change.facts["change_ref"])
        areas = change.facts.get("areas") or []
        authored = _is_true(change.facts.get("candidate_author"))
        merged = change.facts.get("state") == "merged"

        if authored:
            covered_changes.add(change_ref)
            covered_revisions.update(
                ref
                for ref, _ in membership_by_change.get(change_ref, [])
            )
            if merged:
                backend = Unit(
                    id=_unit_id("backend_delivery", change_ref),
                    skill="backend_delivery",
                    family=change_ref,
                    kind="forge",
                    evidence_ids=(change.id,),
                    action=True,
                    result=change_pass(change),
                    independent=_independent_review(reviews_by_change, change_ref),
                    independent_kind=(
                        "human_review" if _independent_review(reviews_by_change, change_ref) else None
                    ),
                    note=None if change_pass(change) else "no linked passing check on a change revision",
                )
                units.append(backend)
            if "tests" in areas:
                units.append(
                    Unit(
                        id=_unit_id("automated_testing", change_ref),
                        skill="automated_testing",
                        family=change_ref,
                        kind="forge",
                        evidence_ids=(change.id,),
                        action=True,
                        result=change_pass(change),
                        independent=_independent_review(reviews_by_change, change_ref),
                        independent_kind=(
                            "human_review"
                            if _independent_review(reviews_by_change, change_ref)
                            else None
                        ),
                    )
                )

    for review in obs:
        if review.stream != "reviews":
            continue
        if not _is_true(review.facts.get("candidate_reviewer")):
            continue
        if _is_true(review.facts.get("bot")):
            continue
        if review.facts.get("state") not in ("approved", "requested_changes"):
            continue
        change_ref = review.facts.get("change_ref")
        if not isinstance(change_ref, str):
            continue
        change = changes_by_ref.get(change_ref)
        resolved = change is not None and change.facts.get("state") == "merged"
        units.append(
            Unit(
                id=_unit_id("collaboration", change_ref),
                skill="collaboration",
                family=change_ref,
                kind="forge",
                evidence_ids=(review.id,),
                action=True,
                result=resolved,
                independent=False,
                note="author confirmation anchor not expressible in forge metadata",
            )
        )

    # Commits not covered by an authored change (direct pushes).
    for commit in commits:
        revision_ref = commit.facts.get("revision_ref")
        if not isinstance(revision_ref, str) or revision_ref in covered_revisions:
            continue
        role = commit.facts.get("candidate_role")
        if role not in ("author", "coauthor"):
            continue
        if _is_true(commit.facts.get("bot")):
            continue
        test_files = commit.facts.get("test_files")
        if not (isinstance(test_files, int) and test_files > 0):
            continue
        independent = False
        for change_ref, _ in membership_by_revision.get(revision_ref, []):
            if _independent_review(reviews_by_change, change_ref):
                independent = True
                break
        units.append(
            Unit(
                id=_unit_id("automated_testing", revision_ref),
                skill="automated_testing",
                family=revision_ref,
                kind="forge",
                evidence_ids=(commit.id,),
                action=True,
                result=revision_pass(revision_ref),
                independent=independent,
                independent_kind="human_review" if independent else None,
            )
        )

    units.sort(key=lambda u: u.id)
    return units


# --------------------------------------------------------------------------
# Competitive programming: algorithms.
# --------------------------------------------------------------------------


def build_cp_units(snapshot: Snapshot) -> list[Unit]:
    submissions = [
        o
        for o in snapshot.observations
        if o.stream == "submissions" and o.source in CP_SOURCES and o.origin != "import"
    ]
    ratings = [
        o
        for o in snapshot.observations
        if o.stream == "ratings" and o.source in CP_SOURCES and o.origin != "import"
    ]
    contests_by_submission: dict[str, set[str]] = defaultdict(set)
    by_problem: dict[str, list[c.Observation]] = defaultdict(list)
    for sub in submissions:
        if _is_true(sub.facts.get("team")):
            continue  # group outcome, not individually attributable
        verdict = sub.facts.get("verdict")
        if verdict in ("pending", "skipped") or verdict not in c.VERDICTS:
            continue  # non-final states are excluded from outcome counts
        problem_ref = sub.facts.get("problem_ref")
        if not isinstance(problem_ref, str):
            continue
        by_problem[problem_ref].append(sub)
        contest_ref = sub.facts.get("contest_ref")
        if isinstance(contest_ref, str):
            contests_by_submission[problem_ref].add(contest_ref)

    official_contests: set[str] = set()
    for rating in ratings:
        if rating.facts.get("participant_kind") == "contest":
            contest_ref = rating.facts.get("contest_ref")
            if isinstance(contest_ref, str):
                official_contests.add(contest_ref)

    units: list[Unit] = []
    for problem_ref in sorted(by_problem):
        problem_subs = sorted(
            by_problem[problem_ref],
            key=lambda o: (
                o.occurred_at is None,
                o.occurred_at,
                o.id,
            ),
        )
        accepted = any(sub.facts.get("verdict") == "accepted" for sub in problem_subs)
        independent = bool(
            contests_by_submission.get(problem_ref, set()) & official_contests
        )
        units.append(
            Unit(
                id=_unit_id("algorithms", problem_ref),
                skill="algorithms",
                family=problem_ref,
                kind="cp",
                evidence_ids=_sorted_ids(problem_subs),
                action=True,
                result=accepted,
                independent=independent,
                independent_kind="official_contest_rating" if independent else None,
            )
        )
    units.sort(key=lambda u: u.id)
    return units


# --------------------------------------------------------------------------
# ML platforms: ml_experimentation and reproducibility.
# --------------------------------------------------------------------------


def build_ml_units(snapshot: Snapshot) -> list[Unit]:
    versions = [
        o
        for o in snapshot.observations
        if o.stream == "versions" and o.source in ML_SOURCES and o.origin != "import"
    ]
    metrics = [
        o
        for o in snapshot.observations
        if o.stream == "metrics" and o.source in ML_SOURCES and o.origin != "import"
    ]
    metrics_by_revision: dict[str, list[c.Observation]] = defaultdict(list)
    for metric in metrics:
        revision_ref = metric.facts.get("revision_ref")
        if isinstance(revision_ref, str):
            metrics_by_revision[revision_ref].append(metric)

    units: list[Unit] = []
    for version in versions:
        if not _is_true(version.facts.get("candidate_author")):
            continue
        revision_ref = version.facts.get("revision_ref")
        if not isinstance(revision_ref, str):
            continue
        linked = metrics_by_revision.get(revision_ref, [])
        independent = any(m.facts.get("context") == "independent" for m in linked)
        units.append(
            Unit(
                id=_unit_id("ml_experimentation", revision_ref),
                skill="ml_experimentation",
                family=revision_ref,
                kind="ml",
                evidence_ids=_sorted_ids([version, *linked]),
                action=True,
                result=bool(linked),
                independent=independent,
                independent_kind="independent_metric" if independent else None,
                note=None if linked else "no evaluation linked to this version",
            )
        )
        if isinstance(version.facts.get("parent_ref"), str):
            units.append(
                Unit(
                    id=_unit_id("reproducibility", revision_ref),
                    skill="reproducibility",
                    family=revision_ref,
                    kind="ml",
                    evidence_ids=_sorted_ids([version, *linked]),
                    action=True,
                    result=bool(linked),
                    independent=independent,
                    independent_kind="independent_metric" if independent else None,
                )
            )
    units.sort(key=lambda u: u.id)
    return units


# --------------------------------------------------------------------------
# Release engineering (PyPI).
# --------------------------------------------------------------------------


def build_release_units(snapshot: Snapshot) -> list[Unit]:
    releases = [
        o for o in snapshot.observations if o.stream == "releases" and o.origin != "import"
    ]
    units: list[Unit] = []
    for release in releases:
        version_ref = release.facts.get("version_ref")
        if not isinstance(version_ref, str):
            continue
        linked = isinstance(release.facts.get("workflow_ref"), str)
        attestation = release.facts.get("attestation")
        units.append(
            Unit(
                id=_unit_id("release_engineering", version_ref),
                skill="release_engineering",
                family=version_ref,
                kind="release",
                evidence_ids=(release.id,),
                action=True,
                result=linked,
                independent=attestation == "valid",
                independent_kind="attestation" if attestation == "valid" else None,
                note=None if linked else "distribution not linked to a workflow revision",
            )
        )
    units.sort(key=lambda u: u.id)
    return units


# --------------------------------------------------------------------------
# Typed assessment stream (docs/01 section 7): explicit per-skill anchors.
# --------------------------------------------------------------------------


def build_assessment_units(snapshot: Snapshot) -> list[Unit]:
    units: list[Unit] = []
    for obs in snapshot.observations:
        if obs.stream != "assessment":
            continue
        skill = obs.facts.get("skill")
        if skill not in c.SKILL_IDS:
            continue
        basis = obs.facts.get("basis")
        if basis not in c.ASSESSMENT_BASES:
            continue
        task_ref = obs.facts.get("task_ref")
        if not isinstance(task_ref, str):
            continue
        result = obs.facts.get("result")
        independent = isinstance(obs.facts.get("independent_ref"), str)
        level_zero = (
            result == "fail" and basis in ("adjudicated", "controlled_test")
        )
        units.append(
            Unit(
                id=_unit_id(skill, task_ref),
                skill=skill,
                family=task_ref,
                kind="assessment",
                evidence_ids=(obs.id,),
                action=True,
                result=result == "pass",
                independent=independent,
                independent_kind="independent_ref" if independent else None,
                level_zero=level_zero,
            )
        )
    units.sort(key=lambda u: u.id)
    return units


def build_event_units(snapshot: Snapshot) -> list[Unit]:
    rings, _ = build_rings_units(snapshot)
    return (
        rings
        + build_forge_units(snapshot)
        + build_cp_units(snapshot)
        + build_ml_units(snapshot)
        + build_release_units(snapshot)
        + build_assessment_units(snapshot)
    )
