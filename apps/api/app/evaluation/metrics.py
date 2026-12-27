"""RP-4 holdout metrics (docs/06-release.md).

Every percentage is published beside its exact counts; a rate without a
denominator is null. Binary headline rates carry Wilson score intervals and
the sample size is implicit in the denominator. Predictions are the
automated dispositions of ``app.validation.analyze``; labels are evaluator
owned and never enter the pipeline.
"""

from __future__ import annotations

import math

CLASSES = ("genuine", "padded", "scripted")
DISPOSITIONS = ("clear", "review", "flagged", "insufficient")
WILSON_Z = 1.96


def wilson_interval(successes: int, total: int, z: float = WILSON_Z) -> list[float] | None:
    if total <= 0:
        return None
    p = successes / total
    denominator = 1 + z * z / total
    centre = (p + z * z / (2 * total)) / denominator
    spread = z * math.sqrt(p * (1 - p) / total + z * z / (4 * total * total)) / denominator
    return [round(max(0.0, centre - spread), 4), round(min(1.0, centre + spread), 4)]


def rate(numerator: int, denominator: int) -> dict:
    return {
        "numerator": numerator,
        "denominator": denominator,
        "rate": round(numerator / denominator, 4) if denominator else None,
        "wilson_interval": wilson_interval(numerator, denominator),
    }


def confusion_matrix(rows: list[dict]) -> dict[str, dict[str, int]]:
    matrix = {label: {d: 0 for d in DISPOSITIONS} for label in CLASSES}
    for row in rows:
        per_label = matrix.setdefault(row["label"], {d: 0 for d in DISPOSITIONS})
        per_label.setdefault(row["disposition"], 0)
        per_label[row["disposition"]] += 1
    return matrix


def correct_automatic(row: dict) -> bool:
    """Genuine profiles clear and manipulated profiles flagged."""
    if row["label"] == "genuine":
        return row["disposition"] == "clear"
    return row["disposition"] == "flagged"


def headline(rows: list[dict]) -> dict:
    submitted = len(rows)
    predicted = {d: sum(1 for r in rows if r["disposition"] == d) for d in DISPOSITIONS}
    genuine = [r for r in rows if r["label"] == "genuine"]
    manipulated = [r for r in rows if r["label"] in CLASSES[1:]]
    automatic = predicted["clear"] + predicted["flagged"]
    genuine_flagged = sum(1 for r in genuine if r["disposition"] == "flagged")
    manipulated_flagged = sum(1 for r in manipulated if r["disposition"] == "flagged")
    manipulated_cleared = sum(1 for r in manipulated if r["disposition"] == "clear")
    correct = sum(1 for r in rows if correct_automatic(r))
    return {
        "submitted": submitted,
        "true_classes": {c: sum(1 for r in rows if r["label"] == c) for c in CLASSES},
        "dispositions": predicted,
        "decision_coverage": rate(automatic, submitted),
        "review_burden": rate(predicted["review"], submitted),
        "selective_accuracy": rate(correct, automatic),
        "false_positive_rate": rate(genuine_flagged, len(genuine)),
        "flag_precision": rate(manipulated_flagged, predicted["flagged"]),
        "escape_rate": rate(manipulated_cleared, len(manipulated)),
    }
