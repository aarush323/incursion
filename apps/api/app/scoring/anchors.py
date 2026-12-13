"""Evidence-depth anchors and attainment arithmetic (docs/03-scoring.md).

Levels are evidence depth, not career seniority. Unknown (None) is distinct
from an assessed zero (0). Attainment is level/target capped at 1; unknown
yields no attainment and counts no coverage.
"""

from __future__ import annotations

from decimal import Decimal

from .taxonomy import ScoringError

MAX_LEVEL = 4


def validate_level(level: int | None) -> None:
    if level is None:
        return
    if not isinstance(level, int) or isinstance(level, bool) or not 0 <= level <= MAX_LEVEL:
        raise ScoringError("invalid_skills", f"level must be None or 0..{MAX_LEVEL}")


def attainment(level: int | None, target: int) -> Decimal | None:
    """min(level / target, 1) for a known level; None for unknown."""
    if level is None:
        return None
    if level == 0:
        return Decimal(0)
    ratio = Decimal(level) / Decimal(target)
    return ratio if ratio < 1 else Decimal(1)
