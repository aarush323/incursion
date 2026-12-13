"""Role assessment arithmetic (docs/03-scoring.md, "Arithmetic").

Decimal arithmetic; only final display values are rounded half-up to one
decimal. Unknown is distinct from an assessed zero and contributes no
points and no coverage. A full score exists only at complete coverage with
no open material conflict; otherwise the result is partial with a range.
"""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal

from .anchors import attainment, validate_level
from .taxonomy import CANONICAL_SKILLS, SKILL_INDEX, ScoringError

_ONE_TENTH = Decimal("0.1")


def _round1(value: Decimal) -> float:
    return float(value.quantize(_ONE_TENTH, rounding=ROUND_HALF_UP))


def _validate_requirements(requirements: list[dict]) -> None:
    if not isinstance(requirements, list) or not requirements:
        raise ScoringError("invalid_requirements", "at least one requirement is required")
    seen: set[str] = set()
    total = 0
    for req in requirements:
        if not isinstance(req, dict):
            raise ScoringError("invalid_requirements", "requirements must be dicts")
        skill = req.get("skill")
        if skill not in CANONICAL_SKILLS:
            raise ScoringError("invalid_requirements", f"unknown skill {skill!r}")
        if skill in seen:
            raise ScoringError("invalid_requirements", f"duplicate skill {skill}")
        seen.add(skill)
        target = req.get("target")
        if not isinstance(target, int) or isinstance(target, bool) or not 1 <= target <= 4:
            raise ScoringError("invalid_requirements", f"target for {skill} must be 1..4")
        weight = req.get("weight")
        if not isinstance(weight, int) or isinstance(weight, bool) or weight <= 0:
            raise ScoringError("invalid_requirements", f"weight for {skill} must be positive")
        if not isinstance(req.get("required"), bool):
            raise ScoringError("invalid_requirements", f"required for {skill} must be a bool")
        total += weight
    if total != 100:
        raise ScoringError("invalid_requirements", "weights must sum to 100")


def _validate_skills(skills: dict) -> None:
    if not isinstance(skills, dict):
        raise ScoringError("invalid_skills", "skills must be a dict")
    for skill, info in skills.items():
        if skill not in CANONICAL_SKILLS:
            raise ScoringError("invalid_skills", f"unknown skill {skill!r}")
        if not isinstance(info, dict):
            raise ScoringError("invalid_skills", f"entry for {skill} must be a dict")
        validate_level(info.get("level"))
        independent = info.get("independent_count", 0)
        if (
            not isinstance(independent, int)
            or isinstance(independent, bool)
            or independent < 0
        ):
            raise ScoringError(
                "invalid_skills", f"independent_count for {skill} must be a non-negative int"
            )
        conflict = info.get("conflict", False)
        if not isinstance(conflict, bool):
            raise ScoringError("invalid_skills", f"conflict for {skill} must be a bool")


def _validate_cutoff(cutoff: float | None) -> None:
    if cutoff is None:
        return
    if isinstance(cutoff, bool) or not isinstance(cutoff, (int, float)) or cutoff < 0:
        raise ScoringError("invalid_cutoff", "cutoff must be None or a non-negative number")


def _strength(rows: list[dict], skills: dict) -> dict | None:
    """Highest demonstrated level with a successful outcome (>= 2); ties by
    independent count descending, then canonical skill ID ascending."""
    candidates: list[tuple[str, int, int]] = []
    for row in rows:
        if row["level"] is not None and row["level"] >= 2:
            info = skills.get(row["skill"]) or {}
            candidates.append(
                (row["skill"], row["level"], info.get("independent_count") or 0)
            )
    if not candidates:
        return None
    candidates.sort(key=lambda c: (-c[1], -c[2], SKILL_INDEX[c[0]]))
    skill, level, independent = candidates[0]
    return {"skill": skill, "level": level, "independent_count": independent}


def assess(
    skills: dict, requirements: list[dict], cutoff: float | None = None
) -> dict:
    """Score demonstrated evidence against a frozen role version.

    skills maps canonical skill -> {level: None|0..4, evidence_ids,
    independent_count, reason} (conflict: bool optional marks an open
    material conflict). requirements is the role version's requirement rows
    (weights must sum to 100).

    Returns {rows, coverage, points_low, points_high, score, cutoff_state,
    strength}:
    - rows: per requirement {skill, level, target, weight, required,
      points} where points is the weight contribution rounded to one
      decimal, or None when the level is unknown.
    - coverage: percentage of requested weight with a known level.
    - points_low / points_high: whole-role range [P, P + 100 - coverage].
    - score: full role score only at complete coverage with no material
      conflict, otherwise None.
    - cutoff_state: unconfigured | meets | below | incomplete.
    - strength: {skill, level, independent_count} or None.
    """
    _validate_requirements(requirements)
    _validate_skills(skills)
    _validate_cutoff(cutoff)

    rows: list[dict] = []
    points = Decimal(0)
    known_weight = Decimal(0)
    conflict = False

    for req in requirements:
        skill = req["skill"]
        target = req["target"]
        weight = Decimal(req["weight"])
        info = skills.get(skill) or {}
        level = info.get("level")
        if info.get("conflict"):
            conflict = True
        att = attainment(level, target)
        if att is None:
            contribution = None
        else:
            contribution = weight * att
            points += contribution
            known_weight += weight
        rows.append(
            {
                "skill": skill,
                "level": level,
                "target": target,
                "weight": int(weight),
                "required": bool(req["required"]),
                "points": _round1(contribution) if contribution is not None else None,
            }
        )

    complete = known_weight == 100 and not conflict
    score = _round1(points) if complete else None

    if cutoff is None:
        cutoff_state = "unconfigured"
    elif not complete:
        cutoff_state = "incomplete"
    elif score >= cutoff:
        cutoff_state = "meets"
    else:
        cutoff_state = "below"

    return {
        "rows": rows,
        "coverage": _round1(known_weight),
        "points_low": _round1(points),
        "points_high": _round1(points + (100 - known_weight)),
        "score": score,
        "cutoff_state": cutoff_state,
        "strength": _strength(rows, skills),
    }
