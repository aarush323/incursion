"""Anchored rubric levels (docs/03-scoring.md).

Scores the highest fully satisfied level per skill from distinct accepted
work units. Higher levels require lower levels. Unknown is distinct from
zero: a skill with no attributable, relevant evidence is omitted entirely.
Level 0 requires a completed, directly assessed task that explicitly fails
a predefined rubric for the criterion, with a reviewed result.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass

from . import contracts as c
from .units import Unit

LEVEL_ANCHORS: dict[str, dict[str, str]] = {
    "debugging": {
        "action": "attributed edit",
        "result": "same-task failed check fixed",
        "independent": "independent reproduction or acceptance of the fix",
    },
    "automated_testing": {
        "action": "authored test change",
        "result": "same-revision check passed for that test",
        "independent": "substantive independent review of a test change",
    },
    "backend_delivery": {
        "action": "service implementation",
        "result": "linked integration test or deployment",
        "independent": "verified acceptance by another maintainer",
    },
    "caching": {
        "action": "implemented cache path",
        "result": "validated hit/miss behavior",
        "independent": "independently reproduced test",
    },
    "sql": {
        "action": "query or schema change",
        "result": "matching integration result",
        "independent": "independent review of that change",
    },
    "algorithms": {
        "action": "attributed problem attempt",
        "result": "accepted verdict",
        "independent": "independent contest result on linked task",
    },
    "ml_experimentation": {
        "action": "changed experiment",
        "result": "linked evaluation",
        "independent": "independent reproduction",
    },
    "reproducibility": {
        "action": "versioned inputs and method",
        "result": "repeatable matching result",
        "independent": "external reproduction",
    },
    "collaboration": {
        "action": "substantive review",
        "result": "resolved finding",
        "independent": "author confirmation in linked revision",
    },
    "release_engineering": {
        "action": "attributed release change",
        "result": "linked distribution",
        "independent": "independent attestation on the same release",
    },
}


@dataclass(frozen=True)
class SkillResult:
    skill: str
    level: int
    evidence_ids: tuple[str, ...]
    independent_count: int
    reason: str
    next_anchor: str
    level_zero_reviewed: bool = False


def _reason_text(skill: str, level: int, families: list[str], anchor: str) -> str:
    if level == 0:
        return (
            f"level 0: a directly assessed task explicitly failed the rubric for "
            f"{skill} with a reviewed result"
        )
    label = {
        1: "one attributable action",
        2: "one unit with a successful outcome",
        3: "two distinct successful units on separate tasks",
        4: "level 3 plus independently verified acceptance of one result",
    }[level]
    return f"Level {level} · {label}"


def compute_skills(units: list[Unit]) -> dict[str, SkillResult]:
    by_skill: dict[str, list[Unit]] = defaultdict(list)
    for unit in units:
        by_skill[unit.skill].append(unit)

    results: dict[str, SkillResult] = {}
    for skill in c.SKILL_IDS:
        skill_units = by_skill.get(skill)
        if not skill_units:
            continue
        anchors = LEVEL_ANCHORS[skill]
        successful = [u for u in skill_units if u.result and not u.level_zero]
        assessed_zero = [u for u in skill_units if u.level_zero]
        action_units = [u for u in skill_units if u.action and not u.level_zero]
        families = sorted({u.family for u in successful})

        if assessed_zero and not successful:
            evidence = sorted({oid for u in assessed_zero for oid in u.evidence_ids})
            results[skill] = SkillResult(
                skill=skill,
                level=0,
                evidence_ids=tuple(evidence),
                independent_count=0,
                reason=_reason_text(skill, 0, [], anchors["action"]),
                next_anchor=anchors["action"],
                level_zero_reviewed=True,
            )
            continue

        level = 0
        if action_units:
            level = 1
        if successful:
            level = 2
        if len(families) >= 2:
            level = 3
        independent_units = [u for u in successful if u.independent]
        if level == 3 and independent_units:
            level = 4

        if level == 0:
            continue

        evidence: set[str] = set()
        if level >= 1:
            for u in action_units:
                evidence.update(u.evidence_ids)
        if level >= 2:
            for u in successful:
                evidence.update(u.evidence_ids)
        if level >= 4:
            for u in independent_units:
                evidence.update(u.evidence_ids)

        if level == 4:
            next_anchor = "none"
        elif level >= 2 and len(families) < 2:
            next_anchor = "a second successful unit on a separate task"
        elif level == 1:
            next_anchor = anchors["result"]
        else:
            next_anchor = anchors["independent"]

        if assessed_zero:
            note = (
                f"{_reason_text(skill, level, families, anchors['action'])}; "
                "a reviewed assessed failure is present and kept as a conflict"
            )
        else:
            note = _reason_text(skill, level, families, anchors["action"])

        results[skill] = SkillResult(
            skill=skill,
            level=level,
            evidence_ids=tuple(sorted(evidence)),
            independent_count=len(families),
            reason=note,
            next_anchor=next_anchor,
        )
    return results
