"""GitHub-specific validation functions (docs/02a-github.md)."""

from .aggregate import reach_band
from .attribute import independent_questions, repositories
from .normalize import Conflict, detect_conflicts, select_latest
from .report import build_github_report

__all__ = [
    "Conflict",
    "build_github_report",
    "detect_conflicts",
    "independent_questions",
    "reach_band",
    "repositories",
    "select_latest",
]
