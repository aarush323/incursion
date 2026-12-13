"""Aggregation for GitHub/GitLab reach (docs/02a-github.md).

Counts never multiply merged PRs by stars and no popularity figure enters
skill or integrity calculations. Unknown counts remain null; a fork never
inherits its parent's stars.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from .. import contracts as c
from ..snapshot import Snapshot
from .attribute import Repository, destination_of
from .normalize import select_latest

FORGE_SOURCES = frozenset({"github", "gitlab"})


def _attributable_commits(snapshot: Snapshot, repository_ref: str) -> int:
    commits = select_latest(snapshot, ("commits",))
    return sum(
        1
        for commit in commits
        if commit.artifact_ref == repository_ref
        and commit.facts.get("candidate_role") in ("author", "coauthor")
        and commit.facts.get("bot") is not True
    )


def _merged_authored_changes(snapshot: Snapshot) -> list[c.Observation]:
    changes = select_latest(snapshot, ("changes",))
    return [
        change
        for change in changes
        if change.facts.get("candidate_author") is True
        and change.facts.get("state") == "merged"
    ]


@dataclass(frozen=True)
class DestinationSummary:
    repository_ref: str
    stars: int | None
    merged_count: int
    active_months: int
    areas: dict[str, int]
    independent_reviews: int
    checks_passed: int
    self_merged_count: int
    most_recent: str | None


def _event_time(change: c.Observation) -> datetime | None:
    return change.occurred_at


def _month_key(change: c.Observation) -> str | None:
    when = _event_time(change)
    if when is None:
        return None
    return f"{when.year:04d}-{when.month:02d}"


def destination_summaries(
    snapshot: Snapshot, repos: dict[str, Repository]
) -> list[DestinationSummary]:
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

    grouped: dict[str, list[c.Observation]] = defaultdict(list)
    for change in _merged_authored_changes(snapshot):
        dest = destination_of(change)
        if dest:
            grouped[dest].append(change)

    summaries: list[DestinationSummary] = []
    for dest, changes in sorted(grouped.items()):
        months = {m for c in changes if (m := _month_key(c)) is not None}
        areas: Counter[str] = Counter()
        independent = 0
        checks_passed = 0
        self_merged = 0
        for change in changes:
            change_ref = change.facts.get("change_ref")
            for area in change.facts.get("areas") or []:
                if area in c.AREAS:
                    areas[area] += 1
            for review in reviews_by_change.get(str(change_ref), []):
                if (
                    review.facts.get("state") in ("approved", "requested_changes")
                    and review.facts.get("candidate_reviewer") is not True
                    and review.facts.get("reviewer_is_author") is not True
                    and review.facts.get("bot") is not True
                ):
                    independent += 1
                    break
            revisions: set[str] = set()
            for obs in snapshot.observations:
                if (
                    obs.stream == "revision_membership"
                    and obs.facts.get("change_ref") == change_ref
                    and isinstance(obs.facts.get("revision_ref"), str)
                ):
                    revisions.add(str(obs.facts["revision_ref"]))
            for ref in (change.facts.get("head_ref"), change.facts.get("merge_ref")):
                if isinstance(ref, str):
                    revisions.add(ref)
            if revisions & check_revisions and any(
                check.facts.get("result") == "pass"
                for check in checks
                if check.facts.get("revision_ref") in revisions
            ):
                checks_passed += 1
            if change.facts.get("self_merged") is True:
                self_merged += 1
        repo = repos.get(dest)
        most_recent = max(
            (c for c in changes if _event_time(c) is not None),
            key=lambda c: _event_time(c),
            default=None,
        )
        summaries.append(
            DestinationSummary(
                repository_ref=dest,
                stars=repo.stars if repo else None,
                merged_count=len(changes),
                active_months=len(months),
                areas=dict(sorted(areas.items())),
                independent_reviews=independent,
                checks_passed=checks_passed,
                self_merged_count=self_merged,
                most_recent=(
                    _event_time(most_recent).isoformat() if most_recent else None
                ),
            )
        )
    summaries.sort(
        key=lambda s: (-(s.merged_count or 0), s.repository_ref)
    )
    return summaries


@dataclass(frozen=True)
class OriginalSummary:
    repository_ref: str
    stars: int | None
    forks: int | None
    archived: bool | None
    template: bool | None
    attributable_commits: int
    has_tests: bool | None
    has_ci: bool | None
    license_class: str | None
    languages: tuple[str, ...]


def original_summaries(
    snapshot: Snapshot, repos: dict[str, Repository]
) -> tuple[list[OriginalSummary], list[OriginalSummary]]:
    originals: list[OriginalSummary] = []
    forks: list[OriginalSummary] = []
    for ref in sorted(repos):
        repo = repos[ref]
        summary = OriginalSummary(
            repository_ref=ref,
            stars=repo.stars,
            forks=repo.forks,
            archived=repo.archived,
            template=repo.template,
            attributable_commits=_attributable_commits(snapshot, ref),
            has_tests=repo.has_tests,
            has_ci=repo.has_ci,
            license_class=repo.license_class,
            languages=repo.languages,
        )
        if repo.owned_original:
            originals.append(summary)
        elif repo.fork is True:
            forks.append(summary)
    originals.sort(key=lambda s: (-(s.stars if s.stars is not None else -1), s.repository_ref))
    forks.sort(key=lambda s: (-(s.stars if s.stars is not None else -1), s.repository_ref))
    return originals, forks


def reach_band(value: int | None) -> str:
    """Blind-card star band (docs/02a): exact counts need separate disclosure."""
    if value is None:
        return "unknown"
    if value <= 0:
        return "0"
    if value <= 99:
        return "1-99"
    if value <= 999:
        return "100-999"
    if value <= 9999:
        return "1k-9,999"
    return "10k+"
