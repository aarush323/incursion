"""GitHub reach report (docs/02a-github.md).

Private, candidate-scoped view of project reach, attributable work and
gaps. Reach is context only: it never enters skill levels, integrity or
disposition. Returns ``{"report": {...}, "conflicts": [...]}``; an empty
dict means no forge observations are present.
"""

from __future__ import annotations

from typing import Any

from .. import contracts as c
from ..snapshot import Snapshot
from .aggregate import (
    DestinationSummary,
    OriginalSummary,
    destination_summaries,
    original_summaries,
    reach_band,
)
from .attribute import independent_questions, repositories
from .normalize import detect_conflicts, select_latest

FORGE_SOURCES = frozenset({"github", "gitlab"})


def _original_row(summary: OriginalSummary) -> dict[str, Any]:
    return {
        "repository": summary.repository_ref,
        "stars": summary.stars,
        "star_band": reach_band(summary.stars),
        "forks": summary.forks,
        "archived": summary.archived,
        "template": summary.template,
        "attributable_commits": summary.attributable_commits,
        "has_tests": summary.has_tests,
        "has_ci": summary.has_ci,
        "license_class": summary.license_class,
        "languages": list(summary.languages),
    }


def _destination_row(summary: DestinationSummary) -> dict[str, Any]:
    return {
        "repository": summary.repository_ref,
        "stars": summary.stars,
        "star_band": reach_band(summary.stars),
        "merged_count": summary.merged_count,
        "active_months": summary.active_months,
        "areas": summary.areas,
        "independent_reviews": summary.independent_reviews,
        "checks_passed": summary.checks_passed,
        "self_merged": summary.self_merged_count,
        "most_recent": summary.most_recent,
    }


def build_github_report(snapshot: Snapshot) -> dict[str, Any]:
    forge_observations = [
        o for o in snapshot.observations if o.source in FORGE_SOURCES
    ]
    if not forge_observations:
        return {}

    repos = repositories(snapshot)
    originals, forks = original_summaries(snapshot, repos)
    known_stars = [s.stars for s in originals if s.stars is not None]
    original_star_sum = sum(known_stars) if known_stars else None

    destinations = destination_summaries(snapshot, repos)
    most_starred = max(
        (d for d in destinations if d.stars is not None),
        key=lambda d: (d.stars, -d.merged_count, d.repository_ref),
        default=None,
    )
    most_sustained = max(
        destinations,
        key=lambda d: (d.merged_count, d.most_recent or "", d.repository_ref),
        default=None,
    )

    changes = select_latest(snapshot, ("changes",))
    reviews = select_latest(snapshot, ("reviews",))
    self_merges = sum(
        1 for ch in changes if ch.facts.get("self_merged") is True
    )
    submitted_reviews = sum(
        1
        for r in reviews
        if r.facts.get("candidate_reviewer") is True
        and r.facts.get("bot") is not True
    )
    unmerged_proposals = sum(
        1
        for ch in changes
        if ch.facts.get("candidate_author") is True
        and ch.facts.get("state") != "merged"
    )

    questions = [
        {
            "change_ref": q.change_ref,
            "account_linked": q.account_linked,
            "opened_pr": q.opened_pr,
            "accepted": q.accepted,
            "changed": list(q.changed),
            "reviewed_independently": q.reviewed_independently,
            "checks_covered_revision": q.checks_covered_revision,
            "evidence_ids": list(q.evidence_ids),
        }
        for q in independent_questions(snapshot, repos)
    ]

    report = {
        "rules_version": c.GITHUB_VERSION,
        "originals": [_original_row(s) for s in originals],
        "original_star_sum": original_star_sum,
        "originals_coverage": {
            "known": len(known_stars),
            "total": len(originals),
        },
        "forks": [_original_row(s) for s in forks],
        "external_destinations": [_destination_row(d) for d in destinations],
        "most_starred_destination": (
            _destination_row(most_starred) if most_starred else None
        ),
        "most_sustained_destination": (
            _destination_row(most_sustained) if most_sustained else None
        ),
        "self_merges": self_merges,
        "submitted_reviews": submitted_reviews,
        "unmerged_proposals": unmerged_proposals,
        "independent_questions": questions,
    }
    conflicts = [
        {
            "change_ref": conflict.change_ref,
            "reason": conflict.reason,
            "evidence_ids": list(conflict.evidence_ids),
        }
        for conflict in detect_conflicts(snapshot)
    ]
    return {"report": report, "conflicts": conflicts}
