"""RP-4 evaluation entrypoint: run the frozen rules over the held-out
benchmark and report measured counts (docs/06-release.md).

``python -m app.evaluation.run`` scores the 30-profile holdout with the real
``app.validation.analyze`` (labels are never passed to it), compares against
the frozen elapsed-time-only baseline on the same profiles, scores the
challenge cases separately and prints a JSON report (``--markdown`` adds a
human-readable summary). Everything is deterministic: same code and seeds
reproduce the same report byte for byte. No database or network is used.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math

from app.validation import contracts as c
from app.validation.service import analyze

from .generate import CHALLENGES, build_calibration, build_challenges, build_holdout
from . import metrics

SCHEMA = "fieldmark.evaluation/1"
BASELINE_NAME = "elapsed-time-only"
BASELINE_PERCENTILE = 95

# Route the benchmark expects per challenge case; sparse evidence may keep
# its review route without counting as an error (docs/06-release.md).
CHALLENGE_EXPECTED = {
    "benign_repetitive_workflow": "clear",
    "sparse_log": "review",
    "legitimate_fork": "clear",
}


def _canonical(value) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), default=str)


def _digest(value) -> str:
    return hashlib.sha256(_canonical(value).encode("utf-8")).hexdigest()


def elapsed_seconds(profile) -> int | None:
    """Declared development duration: the sum of rings session durations."""
    total = sum(
        o["facts"]["duration_s"]
        for o in profile.observations
        if o["source"] == "rings" and o["stream"] == "sessions"
    )
    return total or None


def baseline_threshold(calibration) -> int:
    """Nearest-rank 95th percentile of genuine calibration durations,
    frozen before the holdout is scored."""
    durations = sorted(
        value
        for value in (elapsed_seconds(p) for p in calibration)
        if value is not None
    )
    if not durations:
        raise ValueError("calibration set produced no durations")
    rank = max(0, math.ceil(BASELINE_PERCENTILE / 100 * len(durations)) - 1)
    return durations[rank]


def baseline_disposition(profile, threshold: int) -> str:
    elapsed = elapsed_seconds(profile)
    if elapsed is None:
        return "review"
    return "flagged" if elapsed > threshold else "clear"


def score(profile) -> dict:
    """Automated disposition for one profile; the label stays behind."""
    result = analyze(list(profile.observations))
    return {
        "profile_id": profile.profile_id,
        "label": profile.label,
        "disposition": result["disposition"],
    }


def assemble() -> dict:
    holdout = build_holdout()
    calibration = build_calibration()
    challenges = build_challenges()
    threshold = baseline_threshold(calibration)

    rows = [score(profile) for profile in holdout]
    baseline_rows = [
        {
            "profile_id": profile.profile_id,
            "label": profile.label,
            "disposition": baseline_disposition(profile, threshold),
        }
        for profile in holdout
    ]
    challenge = [
        {
            "case": profile.profile_id,
            "expected_route": CHALLENGE_EXPECTED[profile.profile_id],
            "disposition": analyze(list(profile.observations))["disposition"],
        }
        for profile in challenges
    ]

    rules = {
        "analysis": c.RULES_VERSION,
        "detection": c.DETECTION_VERSION,
        "github": c.GITHUB_VERSION,
    }
    manifest = _digest(
        {
            "rules": rules,
            "holdout": {
                row["profile_id"]: {
                    "label": row["label"],
                    "observations": _digest(next(p for p in holdout if p.profile_id == row["profile_id"]).observations),
                }
                for row in rows
            },
            "calibration": [_digest(p.observations) for p in calibration],
            "baseline": {"name": BASELINE_NAME, "percentile": BASELINE_PERCENTILE, "threshold_seconds": threshold},
        }
    )
    return {
        "schema": SCHEMA,
        "deterministic": True,
        "policy": {**rules, "baseline": BASELINE_NAME},
        "dataset": {
            "profile_count": len(holdout),
            "class_counts": {label: sum(1 for p in holdout if p.label == label) for label in metrics.CLASSES},
            "challenge_count": len(challenges),
            "challenge_cases": list(CHALLENGES),
            "calibration_profiles": len(calibration),
            "manifest_digest": manifest,
        },
        "holdout": {
            "confusion_matrix": metrics.confusion_matrix(rows),
            "metrics": metrics.headline(rows),
        },
        "baseline_comparison": {
            "name": BASELINE_NAME,
            "definition": (
                f"flag above the {BASELINE_PERCENTILE}th percentile (nearest-rank) of "
                "genuine calibration development durations; missing duration routes to review"
            ),
            "threshold_seconds": threshold,
            "confusion_matrix": metrics.confusion_matrix(baseline_rows),
            "metrics": metrics.headline(baseline_rows),
        },
        "challenge": challenge,
    }


_report: dict | None = None


def measured_report() -> dict:
    """Cached report for the read-only public endpoint."""
    global _report
    if _report is None:
        _report = assemble()
    return _report


def markdown(report: dict) -> str:
    holdout = report["holdout"]["metrics"]
    baseline = report["baseline_comparison"]["metrics"]

    def line(name: str, key: str) -> str:
        left, right = holdout[key], baseline[key]
        return (
            f"| {name} | {left['numerator']}/{left['denominator']} | "
            f"{'' if left['rate'] is None else format(left['rate'], '.0%')} | "
            f"{right['numerator']}/{right['denominator']} | "
            f"{'' if right['rate'] is None else format(right['rate'], '.0%')} |"
        )

    matrix = report["holdout"]["confusion_matrix"]
    rows = "\n".join(
        f"| {label} | " + " | ".join(str(matrix[label][d]) for d in metrics.DISPOSITIONS) + " |"
        for label in metrics.CLASSES
    )
    challenges = "\n".join(
        f"| {c['case']} | {c['expected_route']} | {c['disposition']} |"
        for c in report["challenge"]
    )
    return (
        f"# RP-4 holdout benchmark ({report['dataset']['profile_count']} profiles)\n\n"
        f"Rules: {report['policy']['analysis']} / {report['policy']['detection']} / "
        f"{report['policy']['github']} · manifest `{report['dataset']['manifest_digest'][:16]}…`\n\n"
        "## Confusion matrix (true class × predicted disposition)\n\n"
        f"| True class | {' | '.join(metrics.DISPOSITIONS)} |\n"
        "| --- | " + " --- |" * len(metrics.DISPOSITIONS) + " |\n"
        f"{rows}\n\n"
        "## Metrics with counts (rules vs elapsed-time baseline)\n\n"
        "| Metric | rules | rate | baseline | rate |\n"
        "| --- | --- | --- | --- | --- |\n"
        f"{line('Decision coverage', 'decision_coverage')}\n"
        f"{line('Review burden', 'review_burden')}\n"
        f"{line('Selective accuracy', 'selective_accuracy')}\n"
        f"{line('False positive rate', 'false_positive_rate')}\n"
        f"{line('Flag precision', 'flag_precision')}\n"
        f"{line('Escape rate', 'escape_rate')}\n\n"
        f"Baseline: {report['baseline_comparison']['definition']} "
        f"(threshold {report['baseline_comparison']['threshold_seconds']}s).\n\n"
        "## Challenge cases\n\n"
        "| Case | Expected route | Observed |\n| --- | --- | --- |\n"
        f"{challenges}\n"
    )


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(description="Run the RP-4 held-out benchmark")
    parser.add_argument("--markdown", action="store_true", help="print a markdown summary after the JSON")
    args = parser.parse_args(argv)
    report = measured_report()
    print(json.dumps(report, indent=2, sort_keys=True))
    if args.markdown:
        print(markdown(report))


if __name__ == "__main__":
    main()
