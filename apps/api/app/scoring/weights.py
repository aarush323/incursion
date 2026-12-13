"""Draft weight distribution from priorities 5/3/1 with locked weights
(docs/03-scoring.md, "Job description to approved weights" step 4).

Reserve one percentage point per included skill, distribute the remainder
proportionally, floor, then distribute leftover points by descending
fractional remainder with canonical position as tie breaker.
"""

from __future__ import annotations

from collections.abc import Sequence
from fractions import Fraction

from .taxonomy import ScoringError

TOTAL_WEIGHT = 100


def distribute(
    priorities: Sequence[int], locked: Sequence[int | None]
) -> list[int]:
    """Return positive integer weights summing to 100.

    ``priorities`` and ``locked`` align by position (canonical order).
    A locked weight is kept exactly. Raises ScoringError("invalid_weights")
    when totals are impossible: non-positive weights, locked sum over 100,
    all-locked not equal to 100, or fewer remaining points than unlocked
    requirements.
    """
    if not priorities:
        raise ScoringError("invalid_weights", "at least one skill is required")
    if len(locked) != len(priorities):
        raise ScoringError("invalid_weights", "priorities and locked must align")

    result: list[int] = []
    locked_sum = 0
    for priority, lock in zip(priorities, locked):
        if not isinstance(priority, int) or isinstance(priority, bool) or priority <= 0:
            raise ScoringError("invalid_weights", "priorities must be positive integers")
        if lock is not None:
            if not isinstance(lock, int) or isinstance(lock, bool) or lock <= 0:
                raise ScoringError("invalid_weights", "a locked weight cannot be zero")
            if lock > TOTAL_WEIGHT:
                raise ScoringError("invalid_weights", "a locked weight exceeds 100")
            locked_sum += lock
    if locked_sum > TOTAL_WEIGHT:
        raise ScoringError("invalid_weights", "locked weights exceed 100")

    unlocked = [i for i, lock in enumerate(locked) if lock is None]
    if not unlocked:
        if locked_sum != TOTAL_WEIGHT:
            raise ScoringError("invalid_weights", "all locked weights must sum to 100")
        return [lock for lock in locked if lock is not None]  # type: ignore[list-item]

    remaining = TOTAL_WEIGHT - locked_sum
    if remaining < len(unlocked):
        raise ScoringError(
            "invalid_weights",
            "locked weights leave fewer points than unlocked requirements",
        )

    result = [locked[i] if locked[i] is not None else 1 for i in range(len(priorities))]
    pool = remaining - len(unlocked)
    total_priority = sum(priorities[i] for i in unlocked)

    fractions: dict[int, Fraction] = {}
    for i in unlocked:
        share = Fraction(pool * priorities[i], total_priority)
        floor = share.numerator // share.denominator
        result[i] += floor
        fractions[i] = share - floor

    leftover = TOTAL_WEIGHT - sum(result)
    if leftover < 0 or leftover > len(unlocked):
        raise ScoringError("invalid_weights", "weight distribution is inconsistent")
    order = sorted(unlocked, key=lambda i: (-fractions[i], i))
    for i in order[:leftover]:
        result[i] += 1

    if sum(result) != TOTAL_WEIGHT:
        raise ScoringError("invalid_weights", "weights do not sum to 100")
    return result
