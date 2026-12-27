"""Unit tests for the RP-4 evaluation harness.

Covers the benchmark contract (30 held-out profiles with separate labels,
no leakage of class or scenario names into payloads), the measured
separation of the frozen rules, the metric arithmetic with exact counts and
Wilson intervals, the frozen elapsed-time baseline and determinism of the
published report.
"""

import math

import pytest

from app.evaluation import (
    build_calibration,
    build_challenges,
    build_holdout,
    confusion_matrix,
    headline,
    measured_report,
    rate,
    wilson_interval,
)
from app.evaluation.generate import CALIBRATION_COUNT, CHALLENGES, CLASSES, PER_CLASS, Profile
from app.evaluation.run import baseline_disposition, baseline_threshold, elapsed_seconds
from app.validation.service import analyze

LEAK_TERMS = (
    *CLASSES,
    "benign_repetitive_workflow",
    "sparse_log",
    "legitimate_fork",
    "summit",
    "terrace",
    "ridge",
)


def _dispositions(profiles):
    return {
        label: [
            analyze(list(p.observations))["disposition"]
            for p in profiles
            if p.label == label
        ]
        for label in CLASSES
    }


def test_holdout_shape_and_labels():
    holdout = build_holdout()
    assert len(holdout) == PER_CLASS * len(CLASSES)
    for label in CLASSES:
        assert sum(1 for p in holdout if p.label == label) == PER_CLASS
    ids = [p.profile_id for p in holdout]
    assert len(set(ids)) == len(holdout)
    for profile in holdout:
        assert isinstance(profile, Profile)
        assert profile.observations


def test_payloads_carry_no_class_or_scenario_names():
    for profile in [*build_holdout(), *build_calibration(), *build_challenges()]:
        blob = repr(profile.observations).lower()
        for term in LEAK_TERMS:
            assert term.lower() not in blob, (profile.profile_id, term)


def test_frozen_rules_separate_the_classes():
    buckets = _dispositions(build_holdout())
    assert set(buckets["genuine"]) == {"clear"}
    assert set(buckets["padded"]) == {"review"}
    assert set(buckets["scripted"]) == {"flagged"}


def test_challenge_cases_keep_their_routes():
    observed = {p.profile_id: analyze(list(p.observations))["disposition"] for p in build_challenges()}
    assert set(observed) == set(CHALLENGES)
    assert observed["benign_repetitive_workflow"] == "clear"
    assert observed["sparse_log"] == "review"
    assert observed["legitimate_fork"] == "clear"


def test_calibration_set_feeds_the_threshold():
    calibration = build_calibration()
    assert len(calibration) == CALIBRATION_COUNT
    durations = [elapsed_seconds(p) for p in calibration]
    assert all(value is not None for value in durations)
    threshold = baseline_threshold(calibration)
    rank = math.ceil(0.95 * len(durations)) - 1
    assert threshold == sorted(durations)[rank]


def _with_duration(seconds):
    observation = {"source": "rings", "stream": "sessions", "facts": {"duration_s": seconds}}
    return Profile(f"duration-{seconds}", "genuine", (observation,))


def test_baseline_disposition_rules():
    under, over, missing = _with_duration(5000), _with_duration(9000), Profile("missing", "genuine", ())
    assert baseline_disposition(under, 6000) == "clear"
    assert baseline_disposition(over, 6000) == "flagged"
    assert baseline_disposition(missing, 6000) == "review"


def test_baseline_catches_padding_but_misses_scripted_repetition():
    holdout = build_holdout()
    threshold = baseline_threshold(build_calibration())
    predicted = {}
    for profile in holdout:
        predicted.setdefault(profile.label, set()).add(baseline_disposition(profile, threshold))
    assert predicted["genuine"] == {"clear"}
    assert predicted["padded"] == {"flagged"}
    assert predicted["scripted"] == {"clear"}


def test_rate_publishes_counts_and_handles_empty_denominator():
    assert rate(3, 4) == {"numerator": 3, "denominator": 4, "rate": 0.75, "wilson_interval": wilson_interval(3, 4)}
    empty = rate(0, 0)
    assert empty["numerator"] == 0 and empty["denominator"] == 0 and empty["rate"] is None
    assert empty["wilson_interval"] is None


def test_wilson_interval_bounds():
    interval = wilson_interval(1, 10)
    assert interval[0] < 1 / 10 < interval[1]
    assert wilson_interval(0, 5) == [0.0, 0.4345]
    assert wilson_interval(5, 5)[0] > 0.5


def test_confusion_matrix_counts_every_cell():
    rows = [
        {"label": "genuine", "disposition": "clear"},
        {"label": "genuine", "disposition": "flagged"},
        {"label": "padded", "disposition": "review"},
        {"label": "scripted", "disposition": "flagged"},
        {"label": "scripted", "disposition": "clear"},
    ]
    matrix = confusion_matrix(rows)
    assert matrix["genuine"] == {"clear": 1, "review": 0, "flagged": 1, "insufficient": 0}
    assert matrix["padded"]["review"] == 1
    assert matrix["scripted"] == {"clear": 1, "review": 0, "flagged": 1, "insufficient": 0}


def test_headline_metrics_carry_exact_counts():
    # Same arithmetic example as docs/06-release.md: 8 legitimate clear,
    # 1 legitimate flagged, 1 legitimate review, 14 manipulated flagged,
    # 2 manipulated clear, 4 manipulated review.
    rows = [{"label": "genuine", "disposition": "clear"} for _ in range(8)]
    rows.append({"label": "genuine", "disposition": "flagged"})
    rows.append({"label": "genuine", "disposition": "review"})
    for index in range(14):
        rows.append({"label": "padded" if index % 2 else "scripted", "disposition": "flagged"})
    rows.append({"label": "padded", "disposition": "clear"})
    rows.append({"label": "scripted", "disposition": "clear"})
    rows.extend({"label": "padded", "disposition": "review"} for _ in range(2))
    rows.extend({"label": "scripted", "disposition": "review"} for _ in range(2))
    summary = headline(rows)
    assert summary["submitted"] == 30
    assert summary["true_classes"] == {"genuine": 10, "padded": 10, "scripted": 10}
    assert summary["dispositions"] == {"clear": 10, "review": 5, "flagged": 15, "insufficient": 0}
    assert summary["decision_coverage"] == rate(25, 30)
    assert summary["review_burden"] == rate(5, 30)
    assert summary["selective_accuracy"] == rate(22, 25)
    assert summary["false_positive_rate"] == rate(1, 10)
    assert summary["flag_precision"] == rate(14, 15)
    assert summary["escape_rate"] == rate(2, 20)


def test_report_is_deterministic_and_aggregate_only():
    first = measured_report()
    second = measured_report()
    assert first == second
    assert first["schema"] == "fieldmark.evaluation/1"
    assert first["dataset"]["profile_count"] == 30
    assert first["dataset"]["class_counts"] == {"genuine": 10, "padded": 10, "scripted": 10}
    coverage = first["holdout"]["metrics"]["decision_coverage"]
    assert coverage["numerator"] == 20 and coverage["denominator"] == 30
    matrix = first["holdout"]["confusion_matrix"]
    assert matrix["genuine"]["clear"] == 10
    assert matrix["padded"]["review"] == 10
    assert matrix["scripted"]["flagged"] == 10
    blob = repr(first).lower()
    assert "holdout-01" not in blob and "calibration-01" not in blob


@pytest.mark.parametrize("seed,repeat", [(0, 2)])
def test_generation_is_reproducible(seed, repeat):
    first = _dispositions(build_holdout())
    for _ in range(repeat - 1):
        assert _dispositions(build_holdout()) == first
