"""Attribution for GitHub/GitLab observations (docs/02a-github.md).

Classifies repositories (owned original, fork, external) and answers the
independent questions per change: linked account, opened PR, acceptance,
changed areas, independent review and check coverage. Owner mismatch alone
never implies independent community acceptance.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from typing import Any

from .. import contracts as c
from ..snapshot import Snapshot
from .normalize import select_latest

FORGE_SOURCES = frozenset({"github", "gitlab"})


@dataclass(frozen=True)
class Repository:
    ref: str
    observation_id: str
    owner_kind: str | None
    fork: bool | None
    parent_ref: str | None
    root_ref: str | None
    stars: int | None
    forks: int | None
    template: bool | None
    archived: bool | None
    pushed_at: str | None
    license_class: str | None
    has_tests: bool | None
    has_ci: bool | None
    languages: tuple[str, ...]

    @property
    def owned_original(self) -> bool:
        return self.owner_kind == "candidate" and self.fork is not True


def _opt_int(value: Any) -> int | None:
    if isinstance(value, bool) or value is None:
        return None
    return value if isinstance(value, int) else None


def _opt_bool(value: Any) -> bool | None:
    return value if isinstance(value, bool) else None


def repositories(snapshot: Snapshot) -> dict[str, Repository]:
    projects = select_latest(snapshot, ("projects",))
    out: dict[str, Repository] = {}
    for obs in projects:
        ref = obs.artifact_ref
        if not isinstance(ref, str) or not ref:
            continue
        facts = obs.facts
        out[ref] = Repository(
            ref=ref,
            observation_id=obs.id,
            owner_kind=facts.get("owner_kind")
            if facts.get("owner_kind") in c.OWNER_KINDS
            else None,
            fork=_opt_bool(facts.get("fork")),
            parent_ref=facts.get("parent_ref")
            if isinstance(facts.get("parent_ref"), str)
            else None,
            root_ref=facts.get("root_ref")
            if isinstance(facts.get("root_ref"), str)
            else None,
            stars=_opt_int(facts.get("stars")),
            forks=_opt_int(facts.get("forks")),
            template=_opt_bool(facts.get("template")),
            archived=_opt_bool(facts.get("archived")),
            pushed_at=facts.get("pushed_at")
            if isinstance(facts.get("pushed_at"), str)
            else None,
            license_class=facts.get("license_class")
            if facts.get("license_class") in c.LICENSE_CLASSES
            else None,
            has_tests=_opt_bool(facts.get("has_tests")),
            has_ci=_opt_bool(facts.get("has_ci")),
            languages=tuple(
                sorted(
                    lang
                    for lang in (facts.get("languages") or [])
                    if isinstance(lang, str)
                )
            ),
        )
    return out


@dataclass(frozen=True)
class IndependentQuestions:
    change_ref: str
    account_linked: str  # yes | no | unknown
    opened_pr: str
    accepted: str
    changed: tuple[str, ...]
    reviewed_independently: str
    checks_covered_revision: str
    evidence_ids: tuple[str, ...]


def _membership_revisions(snapshot: Snapshot, change_ref: str) -> set[str]:
    out: set[str] = set()
    for obs in snapshot.observations:
        if obs.stream != "revision_membership":
            continue
        if obs.facts.get("change_ref") != change_ref:
            continue
        revision_ref = obs.facts.get("revision_ref")
        if isinstance(revision_ref, str):
            out.add(revision_ref)
    return out


def independent_questions(
    snapshot: Snapshot, repos: dict[str, Repository]
) -> list[IndependentQuestions]:
    changes = select_latest(snapshot, ("changes",))
    reviews = select_latest(snapshot, ("reviews",))
    checks = select_latest(snapshot, ("checks",))
    reviews_by_change: dict[str, list[c.Observation]] = defaultdict(list)
    for review in reviews:
        change_ref = review.facts.get("change_ref")
        if isinstance(change_ref, str):
            reviews_by_change[change_ref].append(review)
    check_revisions = {
        check.facts.get("revision_ref")
        for check in checks
        if isinstance(check.facts.get("revision_ref"), str)
    }

    out: list[IndependentQuestions] = []
    for change in changes:
        change_ref = change.facts.get("change_ref")
        if not isinstance(change_ref, str):
            continue
        authored = change.facts.get("candidate_author")
        if authored is not True:
            continue
        linked = "yes" if authored is True else "unknown"
        state = change.facts.get("state")
        accepted = {"merged": "yes", "closed": "no", "open": "unknown"}.get(
            str(state), "unknown"
        )
        areas = tuple(
            sorted(
                a
                for a in (change.facts.get("areas") or [])
                if a in c.AREAS
            )
        )
        independent_review = any(
            r.facts.get("state") in ("approved", "requested_changes", "commented")
            and r.facts.get("candidate_reviewer") is not True
            and r.facts.get("reviewer_is_author") is not True
            and r.facts.get("bot") is not True
            for r in reviews_by_change.get(change_ref, [])
        )
        revisions = _membership_revisions(snapshot, change_ref)
        for ref in (change.facts.get("head_ref"), change.facts.get("merge_ref")):
            if isinstance(ref, str):
                revisions.add(ref)
        covered = bool(revisions & check_revisions)
        evidence = tuple(
            sorted(
                {change.id, *(r.id for r in reviews_by_change.get(change_ref, []))}
            )
        )
        out.append(
            IndependentQuestions(
                change_ref=change_ref,
                account_linked=linked,
                opened_pr=linked,
                accepted=accepted,
                changed=areas,
                reviewed_independently="yes" if independent_review else "unknown",
                checks_covered_revision="yes" if covered else "unknown",
                evidence_ids=evidence,
            )
        )
    out.sort(key=lambda q: q.change_ref)
    return out


def destination_of(change: c.Observation) -> str | None:
    dest = change.facts.get("destination_ref")
    if isinstance(dest, str) and dest:
        return dest
    return change.artifact_ref
