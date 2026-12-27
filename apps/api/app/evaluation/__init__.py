"""RP-4 evaluation harness: frozen held-out benchmark, measured counts and
the elapsed-time-only baseline (docs/06-release.md). Labels stay in the
evaluator; ``app.validation.analyze`` never sees them."""

from .generate import Profile, build_calibration, build_challenges, build_holdout
from .metrics import confusion_matrix, headline, rate, wilson_interval
from .run import measured_report

__all__ = [
    "Profile",
    "build_calibration",
    "build_challenges",
    "build_holdout",
    "confusion_matrix",
    "headline",
    "measured_report",
    "rate",
    "wilson_interval",
]
