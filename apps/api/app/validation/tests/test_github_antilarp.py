"""GitHub/GitLab Anti-LARP detection scenarios (docs/02, docs/02a).

Positive cases cover all five structural anomaly detectors and their routing:
a single high-signal pattern routes to review, and two or more independent
signals flag the snapshot and open a review case. Negative controls prove
ordinary engineering work stays clear.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from app.collection.replay import generate
from app.validation import analyze

from . import fixtures as fx

LARP_CODES = frozenset(
    {
        "commit_burst_farming",
        "bulk_code_dump",
        "trivial_self_merged_prs",
        "unmodified_fork",
        "commit_timestamp_skew",
    }
)

NEW_LARP_CODES = frozenset(
    {
        "cp_rating_spike",
        "cp_burst_ac_rate",
        "cp_difficulty_cliff",
        "ml_unverified_metric_jump",
        "cross_platform_contradiction",
        "self_report_only",
    }
)

ANTI_LARP_CODES = LARP_CODES | NEW_LARP_CODES


def finding_codes(out: dict) -> set[str]:
    return {finding["code"] for finding in out["findings"]}


def review_codes(out: dict) -> set[str]:
    return {case["code"] for case in out["review"]["cases"]}


def _commit(
    revision_ref: str,
    occurred_at: str,
    *,
    repo_ref: str | None = None,
    additions: int | None = None,
    deletions: int | None = None,
    test_files: int = 0,
    candidate_role: str = "author",
    committed_at: str | None = None,
    bot: bool | None = None,
    merge_commit: bool | None = None,
) -> dict:
    raw = fx.github_commit(
        revision_ref,
        occurred_at,
        repo_ref=repo_ref,
        candidate_role=candidate_role,
        test_files=test_files,
    )
    facts = raw["facts"]
    if additions is not None:
        facts["additions"] = additions
    if deletions is not None:
        facts["deletions"] = deletions
    if committed_at is not None:
        facts["committed_at"] = committed_at
    if bot is not None:
        facts["bot"] = bot
    if merge_commit is not None:
        facts["merge_commit"] = merge_commit
    return raw


def _change(
    change_ref: str,
    occurred_at: str,
    *,
    additions: int | None = None,
    deletions: int | None = None,
    **kwargs,
) -> dict:
    raw = fx.github_change(change_ref, occurred_at, **kwargs)
    if additions is not None:
        raw["facts"]["additions"] = additions
    if deletions is not None:
        raw["facts"]["deletions"] = deletions
    return raw


def _submission(
    problem_ref: str,
    verdict: str,
    occurred_at: str,
    *,
    source: str = "codeforces",
    difficulty: float | None = None,
    participant_kind: str = "contest",
    contest_ref: str | None = None,
    team: bool | None = None,
) -> dict:
    raw = fx.submission(
        problem_ref,
        verdict,
        occurred_at,
        source=source,
        participant_kind=participant_kind,
        contest_ref=contest_ref,
        team=team,
    )
    if difficulty is not None:
        raw["facts"]["difficulty"] = difficulty
    return raw


def _rating(
    contest_ref: str,
    after: int,
    occurred_at: str,
    *,
    before: int | None = None,
) -> dict:
    raw = fx.rating(contest_ref, after, occurred_at)
    if before is not None:
        raw["facts"]["before"] = before
    return raw


def _counts(
    source: str,
    facts: dict,
    occurred_at: str,
) -> dict:
    return fx.envelope(
        source,
        "counts",
        facts,
        occurred_at,
        authority="self_report",
        time_kind="snapshot",
    )


# ---------------------------------------------------------------------------
# Positive cases: each LARP pattern on its own routes to review.
# ---------------------------------------------------------------------------


def test_commit_burst_farming_tiny_commits_routes_to_review():
    base = datetime(2026, 12, 1, 9, 0, tzinfo=timezone.utc)
    observations = [
        fx.github_project(
            "repo-tiny",
            base.isoformat(),
            owner_kind="candidate",
            fork=False,
            has_tests=True,
            has_ci=True,
        ),
    ]
    for index in range(8):
        at = (base + timedelta(minutes=10 * index)).isoformat()
        if index == 0:
            observations.append(
                _commit(
                    f"rev-tiny-{index}",
                    at,
                    repo_ref="repo-tiny",
                    additions=40,
                    deletions=10,
                    test_files=1,
                )
            )
        else:
            observations.append(
                _commit(
                    f"rev-tiny-{index}",
                    at,
                    repo_ref="repo-tiny",
                    additions=2,
                    deletions=1,
                    test_files=0,
                )
            )
    out = analyze(observations)
    assert "commit_burst_farming" in finding_codes(out)
    assert out["disposition"] == "review"
    assert out["review"]["required"] is True
    assert "commit_burst_farming" in review_codes(out)
    finding = next(
        f for f in out["findings"] if f["code"] == "commit_burst_farming"
    )
    assert finding["severity"] in {"medium", "high"}
    assert finding["evidence_ids"]
    assert finding["alternative"]


def test_commit_burst_farming_dense_burst_routes_to_review():
    base = datetime(2026, 12, 1, 10, 0, tzinfo=timezone.utc)
    observations = [
        _commit(
            f"rev-burst-{index}",
            (base + timedelta(seconds=9 * index)).isoformat(),
            repo_ref="repo-burst",
            additions=30,
            deletions=10,
            test_files=1,
        )
        for index in range(10)
    ]
    out = analyze(observations)
    assert "commit_burst_farming" in finding_codes(out)
    assert out["disposition"] == "review"
    assert "commit_burst_farming" in review_codes(out)


def test_commit_burst_with_linked_merged_pr_stays_clear():
    base = datetime(2026, 12, 1, 11, 0, tzinfo=timezone.utc)
    observations = [
        _commit(
            f"rev-pr-{index}",
            (base + timedelta(seconds=9 * index)).isoformat(),
            repo_ref="repo-burst",
            additions=30,
            deletions=10,
            test_files=1,
        )
        for index in range(10)
    ]
    observations.append(
        _change(
            "c-burst",
            (base + timedelta(minutes=5)).isoformat(),
            destination_ref="repo-burst",
            candidate_author=True,
            state="merged",
            head_ref="rev-pr-0",
            areas=["implementation"],
            self_merged=False,
        )
    )
    out = analyze(observations)
    assert finding_codes(out).isdisjoint(LARP_CODES)
    assert out["disposition"] == "clear"


def test_bulk_code_dump_routes_to_review():
    base = datetime(2026, 12, 1, 9, 0, tzinfo=timezone.utc)
    observations = [
        fx.github_project(
            "repo-dump",
            base.isoformat(),
            owner_kind="candidate",
            fork=False,
            stars=10,
        ),
        _commit(
            "rev-dump-1",
            (base + timedelta(minutes=1)).isoformat(),
            repo_ref="repo-dump",
            additions=1200,
            deletions=5,
            test_files=0,
        ),
        _commit(
            "rev-dump-2",
            (base + timedelta(minutes=2)).isoformat(),
            repo_ref="repo-dump",
            additions=400,
            deletions=5,
            test_files=0,
        ),
    ]
    out = analyze(observations)
    assert "bulk_code_dump" in finding_codes(out)
    assert out["disposition"] == "review"
    assert "bulk_code_dump" in review_codes(out)
    finding = next(f for f in out["findings"] if f["code"] == "bulk_code_dump")
    assert finding["severity"] in {"medium", "high"}
    assert finding["evidence_ids"]
    assert finding["alternative"]


def test_bulk_dump_with_excessive_deletions_stays_clear():
    base = datetime(2026, 12, 1, 9, 0, tzinfo=timezone.utc)
    observations = [
        _commit(
            "rev-mod",
            base.isoformat(),
            repo_ref="repo-mod",
            additions=2000,
            deletions=100,
            test_files=1,
        ),
    ]
    out = analyze(observations)
    assert "bulk_code_dump" not in finding_codes(out)
    assert out["disposition"] == "clear"


def test_trivial_self_merged_prs_routes_to_review():
    base = datetime(2026, 12, 1, 9, 0, tzinfo=timezone.utc)
    observations = [
        _change(
            "c-pr-1",
            (base + timedelta(days=1)).isoformat(),
            destination_ref="repo-self",
            candidate_author=True,
            state="merged",
            self_merged=True,
            areas=["implementation"],
            additions=2,
        ),
        _change(
            "c-pr-2",
            (base + timedelta(days=2)).isoformat(),
            destination_ref="repo-self",
            candidate_author=True,
            state="merged",
            self_merged=True,
            areas=["docs"],
        ),
        _change(
            "c-pr-3",
            (base + timedelta(days=3)).isoformat(),
            destination_ref="repo-self",
            candidate_author=True,
            state="merged",
            self_merged=True,
            areas=["other"],
            additions=5,
        ),
    ]
    out = analyze(observations)
    assert "trivial_self_merged_prs" in finding_codes(out)
    assert out["disposition"] == "review"
    assert "trivial_self_merged_prs" in review_codes(out)
    finding = next(
        f for f in out["findings"] if f["code"] == "trivial_self_merged_prs"
    )
    assert finding["severity"] in {"medium", "high"}
    assert finding["alternative"]


def test_unmodified_fork_routes_to_review():
    at = "2026-12-01T09:00:00+00:00"
    observations = [
        fx.github_project(
            "repo-fork",
            at,
            owner_kind="candidate",
            fork=True,
            parent_ref="repo-upstream",
            stars=90000,
        ),
        _commit(
            "rev-bot",
            at,
            repo_ref="repo-fork",
            candidate_role="author",
            bot=True,
            test_files=0,
        ),
    ]
    out = analyze(observations)
    assert "unmodified_fork" in finding_codes(out)
    assert out["disposition"] == "review"
    assert "unmodified_fork" in review_codes(out)
    finding = next(f for f in out["findings"] if f["code"] == "unmodified_fork")
    assert finding["severity"] in {"medium", "high"}
    assert finding["alternative"]


def test_commit_timestamp_skew_routes_to_review():
    base = datetime(2026, 12, 1, 10, 0, tzinfo=timezone.utc)
    observations = []
    for index in range(3):
        author_time = base + timedelta(days=index)
        committer_time = author_time + timedelta(days=8)
        observations.append(
            _commit(
                f"rev-skew-{index}",
                author_time.isoformat(),
                repo_ref="repo-skew",
                additions=20,
                deletions=5,
                test_files=1,
                committed_at=committer_time.isoformat(),
            )
        )
    out = analyze(observations)
    assert "commit_timestamp_skew" in finding_codes(out)
    finding = next(
        f for f in out["findings"] if f["code"] == "commit_timestamp_skew"
    )
    assert finding["severity"] in {"medium", "high"}
    assert (
        "Rebasing or cherry-picking an old branch can also separate author "
        "and committer dates"
    ) in finding["alternative"]
    assert out["disposition"] == "review"
    assert out["review"]["required"] is True


def test_commit_timestamp_skew_requires_three_attributed_commits():
    base = datetime(2026, 12, 1, 10, 0, tzinfo=timezone.utc)
    observations = []
    for index in range(2):
        author_time = base + timedelta(days=index)
        observations.append(
            _commit(
                f"rev-skew-{index}",
                author_time.isoformat(),
                repo_ref="repo-skew",
                additions=20,
                deletions=5,
                test_files=1,
                committed_at=(author_time + timedelta(days=8)).isoformat(),
            )
        )
    observations.extend(
        [
            _commit(
                "rev-bot-skew",
                base.isoformat(),
                repo_ref="repo-skew",
                additions=20,
                deletions=5,
                test_files=1,
                bot=True,
                committed_at=(base + timedelta(days=9)).isoformat(),
            ),
            _commit(
                "rev-small-skew",
                (base + timedelta(days=3)).isoformat(),
                repo_ref="repo-skew",
                additions=20,
                deletions=5,
                test_files=1,
                committed_at=(base + timedelta(days=6)).isoformat(),
            ),
        ]
    )
    out = analyze(observations)
    assert "commit_timestamp_skew" not in finding_codes(out)
    assert out["disposition"] == "clear"


# ---------------------------------------------------------------------------
# Combined signals flag the snapshot and always open a review case.
# ---------------------------------------------------------------------------


def test_two_larp_signals_flag_snapshot_and_open_review():
    at = "2026-12-01T09:00:00+00:00"
    observations = [
        fx.github_project(
            "repo-dump", at, owner_kind="candidate", fork=False, stars=5
        ),
        _commit(
            "rev-dump",
            "2026-12-01T09:05:00+00:00",
            repo_ref="repo-dump",
            additions=2200,
            deletions=0,
            test_files=0,
        ),
        fx.github_project(
            "repo-fork",
            at,
            owner_kind="candidate",
            fork=True,
            parent_ref="repo-upstream",
            stars=90000,
        ),
    ]
    out = analyze(observations)
    assert {"bulk_code_dump", "unmodified_fork"} <= finding_codes(out)
    assert out["disposition"] == "flagged"
    assert out["review"]["required"] is True
    assert "review_required" in review_codes(out)


def test_all_five_larp_signals_combined_flag_snapshot():
    base = datetime(2026, 12, 1, 9, 0, tzinfo=timezone.utc)
    observations = [
        fx.github_project(
            "repo-dump", base.isoformat(), owner_kind="candidate", fork=False
        ),
        _commit(
            "rev-dump",
            (base + timedelta(minutes=1)).isoformat(),
            repo_ref="repo-dump",
            additions=2000,
            deletions=0,
            test_files=0,
        ),
        fx.github_project(
            "repo-fork",
            base.isoformat(),
            owner_kind="candidate",
            fork=True,
            parent_ref="repo-upstream",
            stars=90000,
        ),
    ]
    for index in range(8):
        author_time = base + timedelta(minutes=10 * index)
        observations.append(
            _commit(
                f"rev-farm-{index}",
                author_time.isoformat(),
                repo_ref="repo-farm",
                additions=2,
                deletions=1,
                test_files=0,
                committed_at=(author_time + timedelta(days=8)).isoformat(),
            )
        )
    for index in range(3):
        observations.append(
            _change(
                f"c-self-{index}",
                (base + timedelta(hours=3 + index)).isoformat(),
                destination_ref="repo-self",
                candidate_author=True,
                state="merged",
                self_merged=True,
                areas=["docs"],
            )
        )
    out = analyze(observations)
    assert LARP_CODES <= finding_codes(out)
    assert out["disposition"] == "flagged"
    assert out["review"]["required"] is True
    assert "review_required" in review_codes(out)


# ---------------------------------------------------------------------------
# Negative controls: legitimate engineering work stays clear.
# ---------------------------------------------------------------------------


def test_normal_feature_commits_with_tests_and_reviews_stay_clear():
    base = datetime(2026, 12, 1, 9, 0, tzinfo=timezone.utc)
    observations = [
        fx.github_project(
            "repo-feature",
            base.isoformat(),
            owner_kind="candidate",
            stars=80,
            has_tests=True,
            has_ci=True,
            license_class="osi",
        ),
    ]
    for index in range(3):
        at = (base + timedelta(days=index)).isoformat()
        change = f"c-feature-{index}"
        revision = f"rev-feature-{index}"
        observations.extend(
            [
                _change(
                    change,
                    at,
                    destination_ref="repo-feature",
                    candidate_author=True,
                    state="merged",
                    head_ref=revision,
                    merge_ref=f"merge-{index}",
                    areas=["implementation", "tests"],
                    self_merged=False,
                    additions=90 + index,
                    deletions=20,
                ),
                _commit(
                    revision,
                    at,
                    repo_ref="repo-feature",
                    additions=90 + index,
                    deletions=20,
                    test_files=2,
                ),
                fx.github_check(revision, "pass", at),
                fx.github_review(
                    change,
                    "approved",
                    at,
                    candidate_reviewer=False,
                    reviewer_is_author=False,
                    bot=False,
                ),
            ]
        )
    out = analyze(observations)
    assert finding_codes(out).isdisjoint(LARP_CODES)
    assert out["disposition"] == "clear"


def test_legitimate_single_commit_pr_with_review_and_ci_stays_clear():
    at = "2026-12-01T09:00:00+00:00"
    observations = [
        fx.github_project("repo-import", at, owner_kind="candidate", stars=5),
        _commit(
            "rev-init",
            at,
            repo_ref="repo-import",
            additions=2400,
            deletions=0,
            test_files=1,
        ),
        _change(
            "c-init",
            at,
            destination_ref="repo-import",
            candidate_author=True,
            state="merged",
            head_ref="rev-init",
            areas=["implementation"],
            self_merged=False,
            additions=2400,
        ),
        fx.github_check("rev-init", "pass", at),
        fx.github_review(
            "c-init",
            "approved",
            at,
            candidate_reviewer=False,
            reviewer_is_author=False,
            bot=False,
        ),
    ]
    out = analyze(observations)
    assert finding_codes(out).isdisjoint(LARP_CODES)
    assert out["disposition"] == "clear"


def test_legitimate_fork_with_real_commits_stays_clear():
    at = "2026-12-01T09:00:00+00:00"
    observations = [
        fx.github_project(
            "repo-fork-live",
            at,
            owner_kind="candidate",
            fork=True,
            parent_ref="repo-upstream",
            stars=500,
        ),
        _commit(
            "rev-fork",
            at,
            repo_ref="repo-fork-live",
            additions=120,
            deletions=20,
            test_files=2,
        ),
        _change(
            "c-fork",
            at,
            destination_ref="repo-fork-live",
            candidate_author=True,
            state="merged",
            head_ref="rev-fork",
            areas=["implementation"],
            self_merged=False,
            additions=120,
        ),
        fx.github_check("rev-fork", "pass", at),
        fx.github_review(
            "c-fork",
            "approved",
            at,
            candidate_reviewer=False,
            reviewer_is_author=False,
            bot=False,
        ),
    ]
    out = analyze(observations)
    assert finding_codes(out).isdisjoint(LARP_CODES)
    assert out["disposition"] == "clear"


def test_legitimate_docs_prs_reviewed_by_maintainer_stay_clear():
    base = datetime(2026, 12, 1, 9, 0, tzinfo=timezone.utc)
    observations = []
    for index in range(3):
        at = (base + timedelta(days=index)).isoformat()
        change = f"c-docs-{index}"
        observations.extend(
            [
                _change(
                    change,
                    at,
                    destination_ref="repo-docs",
                    candidate_author=True,
                    state="merged",
                    areas=["docs"],
                    self_merged=True,
                ),
                fx.github_review(
                    change,
                    "approved",
                    at,
                    candidate_reviewer=False,
                    reviewer_is_author=False,
                    bot=False,
                ),
            ]
        )
    out = analyze(observations)
    assert "trivial_self_merged_prs" not in finding_codes(out)
    assert finding_codes(out).isdisjoint(LARP_CODES)
    assert out["disposition"] == "clear"


def test_summit_github_fixture_has_no_larp_findings_and_stays_clear():
    end = datetime(2026, 12, 10, 12, 0, tzinfo=timezone.utc)
    observations = generate("github", "summit", end)
    out = analyze(observations)
    assert finding_codes(out).isdisjoint(LARP_CODES)
    assert out["disposition"] == "clear"


# ---------------------------------------------------------------------------
# Competitive programming Anti-LARP signals.
# ---------------------------------------------------------------------------


def test_cp_rating_spike_single_contest_routes_to_review():
    out = analyze([_rating("c1", 1650, "2026-12-01T09:00:00+00:00", before=1200)])
    assert "cp_rating_spike" in finding_codes(out)
    assert out["disposition"] == "review"
    assert out["review"]["required"] is True
    assert "cp_rating_spike" in review_codes(out)
    finding = next(f for f in out["findings"] if f["code"] == "cp_rating_spike")
    assert finding["severity"] in {"medium", "high"}
    assert finding["evidence_ids"]
    assert "new account" in finding["alternative"]
    assert "calibration contests" in finding["alternative"]


def test_cp_rating_spike_cumulative_across_three_contests_routes_to_review():
    observations = [
        _rating("c1", 1050, "2026-12-01T09:00:00+00:00"),
        _rating("c2", 1350, "2026-12-08T09:00:00+00:00"),
        _rating("c3", 1650, "2026-12-15T09:00:00+00:00"),
    ]
    out = analyze(observations)
    assert "cp_rating_spike" in finding_codes(out)
    assert out["disposition"] == "review"
    assert "cp_rating_spike" in review_codes(out)
    finding = next(f for f in out["findings"] if f["code"] == "cp_rating_spike")
    assert "consecutive contests" in finding["reason"]


def test_cp_burst_ac_rate_routes_to_review():
    base = datetime(2026, 12, 1, 9, 0, tzinfo=timezone.utc)
    observations = [
        _submission(
            f"p-{index}",
            "accepted",
            (base + timedelta(seconds=60 * index)).isoformat(),
            difficulty=1200 + 100 * index,
        )
        for index in range(5)
    ]
    out = analyze(observations)
    assert "cp_burst_ac_rate" in finding_codes(out)
    assert out["disposition"] == "review"
    assert "cp_burst_ac_rate" in review_codes(out)
    finding = next(f for f in out["findings"] if f["code"] == "cp_burst_ac_rate")
    assert finding["severity"] in {"medium", "high"}
    assert finding["evidence_ids"]
    assert "virtual" in finding["alternative"]
    assert "practice" in finding["alternative"]


def test_cp_burst_ac_rate_supports_atcoder():
    base = datetime(2026, 12, 1, 10, 0, tzinfo=timezone.utc)
    observations = [
        _submission(
            f"at-{index}",
            "accepted",
            (base + timedelta(seconds=45 * index)).isoformat(),
            source="atcoder",
            difficulty=1300,
        )
        for index in range(5)
    ]
    out = analyze(observations)
    assert "cp_burst_ac_rate" in finding_codes(out)
    assert out["disposition"] == "review"


def test_cp_difficulty_cliff_without_progression_routes_to_review():
    base = datetime(2026, 12, 1, 9, 0, tzinfo=timezone.utc)
    observations = [
        _submission(
            f"hard-{index}",
            "accepted",
            (base + timedelta(days=index + 1)).isoformat(),
            difficulty=difficulty,
        )
        for index, difficulty in enumerate((1900, 2000, 2100, 800))
    ]
    out = analyze(observations)
    assert "cp_difficulty_cliff" in finding_codes(out)
    assert out["disposition"] == "review"
    assert "cp_difficulty_cliff" in review_codes(out)
    finding = next(f for f in out["findings"] if f["code"] == "cp_difficulty_cliff")
    assert finding["severity"] in {"medium", "high"}
    assert finding["evidence_ids"]
    assert "another judge" in finding["alternative"]
    assert "editorials" in finding["alternative"]


def test_cp_difficulty_cliff_practice_vs_contest_gap_routes_to_review():
    base = datetime(2026, 12, 1, 9, 0, tzinfo=timezone.utc)
    observations = [
        _submission(
            "practice-hard-1",
            "accepted",
            (base + timedelta(days=1)).isoformat(),
            difficulty=1900,
            participant_kind="practice",
        ),
        _submission(
            "practice-hard-2",
            "accepted",
            (base + timedelta(days=2)).isoformat(),
            difficulty=2000,
            participant_kind="practice",
        ),
        _submission(
            "practice-hard-3",
            "accepted",
            (base + timedelta(days=3)).isoformat(),
            difficulty=2100,
            participant_kind="practice",
        ),
        _submission(
            "mid-1",
            "accepted",
            (base + timedelta(days=4)).isoformat(),
            difficulty=1300,
        ),
        _submission(
            "mid-2",
            "accepted",
            (base + timedelta(days=5)).isoformat(),
            difficulty=1400,
        ),
        _rating("c1", 1150, (base + timedelta(days=6)).isoformat()),
    ]
    out = analyze(observations)
    assert "cp_difficulty_cliff" in finding_codes(out)
    finding = next(f for f in out["findings"] if f["code"] == "cp_difficulty_cliff")
    assert "practice-only" in finding["reason"]
    assert out["disposition"] == "review"
    assert "cp_rating_spike" not in finding_codes(out)


# ---------------------------------------------------------------------------
# ML Anti-LARP signals.
# ---------------------------------------------------------------------------


def test_ml_unverified_metric_jump_missing_training_marker_routes_to_review():
    observations = [
        fx.version(
            "v1",
            "model",
            "2026-12-01T09:00:00+00:00",
            candidate_author=True,
            parent_ref="base-model",
            source="huggingface",
        ),
        fx.metric(
            "v1",
            0.97,
            "reported",
            "2026-12-01T10:00:00+00:00",
            source="huggingface",
        ),
    ]
    out = analyze(observations)
    assert "ml_unverified_metric_jump" in finding_codes(out)
    assert out["disposition"] == "review"
    assert "ml_unverified_metric_jump" in review_codes(out)
    finding = next(
        f for f in out["findings"] if f["code"] == "ml_unverified_metric_jump"
    )
    assert finding["severity"] in {"medium", "high"}
    assert finding["evidence_ids"]
    assert "fine-tuning" in finding["alternative"]
    assert "outside the tracked hub" in finding["alternative"]
    assert "training_marker=True" in finding["reason"]


def test_ml_unverified_metric_jump_missing_lineage_routes_to_review():
    base = datetime(2026, 12, 1, 9, 0, tzinfo=timezone.utc)
    metric = fx.metric(
        "v1",
        0.99,
        "reported",
        (base + timedelta(hours=1)).isoformat(),
    )
    metric["facts"]["metric"] = "f1"
    observations = [
        fx.version(
            "v1",
            "model",
            base.isoformat(),
            candidate_author=True,
            training_marker=True,
        ),
        metric,
    ]
    out = analyze(observations)
    assert "ml_unverified_metric_jump" in finding_codes(out)
    finding = next(
        f for f in out["findings"] if f["code"] == "ml_unverified_metric_jump"
    )
    assert "lineage" in finding["reason"]
    assert out["disposition"] == "review"


# ---------------------------------------------------------------------------
# Cross-platform / self-report Anti-LARP signals.
# ---------------------------------------------------------------------------


def test_cross_platform_contradiction_self_report_counts_vs_codeforces_rating():
    observations = [
        _counts(
            "leetcode",
            {"solved": 500, "rating": 2100},
            "2026-12-01T09:00:00+00:00",
        ),
        _rating("c1", 900, "2026-12-02T09:00:00+00:00"),
    ]
    out = analyze(observations)
    assert "cross_platform_contradiction" in finding_codes(out)
    assert out["disposition"] == "review"
    assert "cross_platform_contradiction" in review_codes(out)
    finding = next(
        f for f in out["findings"] if f["code"] == "cross_platform_contradiction"
    )
    assert finding["severity"] in {"medium", "high"}
    assert finding["alternative"]
    assert "codeforces rating" in finding["reason"]


def test_cross_platform_contradiction_low_contest_acceptance_routes_to_review():
    base = datetime(2026, 12, 1, 9, 0, tzinfo=timezone.utc)
    observations = [
        _counts(
            "codechef",
            {"solved": 450},
            base.isoformat(),
        ),
        *[
            _submission(
                f"p-{index}",
                "wrong",
                (base + timedelta(days=index + 1)).isoformat(),
                difficulty=1300,
            )
            for index in range(5)
        ],
    ]
    out = analyze(observations)
    assert "cross_platform_contradiction" in finding_codes(out)
    assert out["disposition"] == "review"
    finding = next(
        f for f in out["findings"] if f["code"] == "cross_platform_contradiction"
    )
    assert "contest submissions" in finding["reason"]


def test_self_report_only_routes_to_review():
    observations = [
        _counts("leetcode", {"solved": 120}, "2026-12-01T09:00:00+00:00"),
    ]
    out = analyze(observations)
    assert "self_report_only" in finding_codes(out)
    assert "self_report_only" in review_codes(out)
    assert out["disposition"] == "review"
    assert out["review"]["required"] is True
    finding = next(f for f in out["findings"] if f["code"] == "self_report_only")
    assert finding["severity"] in {"medium", "high"}
    assert finding["evidence_ids"]
    assert finding["alternative"]


def test_combined_github_cp_ml_signals_flag_snapshot():
    base = datetime(2026, 12, 1, 9, 0, tzinfo=timezone.utc)
    observations = [
        fx.github_project(
            "repo-dump",
            base.isoformat(),
            owner_kind="candidate",
            fork=False,
        ),
        _commit(
            "rev-dump",
            (base + timedelta(minutes=1)).isoformat(),
            repo_ref="repo-dump",
            additions=2000,
            deletions=0,
            test_files=0,
        ),
        *[
            _submission(
                f"burst-{index}",
                "accepted",
                (base + timedelta(seconds=60 * index)).isoformat(),
                difficulty=1200 + 100 * index,
            )
            for index in range(5)
        ],
        fx.version(
            "v1",
            "model",
            (base + timedelta(hours=1)).isoformat(),
            candidate_author=True,
            source="huggingface",
        ),
        fx.metric(
            "v1",
            0.98,
            "reported",
            (base + timedelta(hours=2)).isoformat(),
            source="huggingface",
        ),
    ]
    out = analyze(observations)
    assert {"bulk_code_dump", "cp_burst_ac_rate", "ml_unverified_metric_jump"} <= finding_codes(out)
    assert out["disposition"] == "flagged"
    assert out["review"]["required"] is True
    assert "review_required" in review_codes(out)


# ---------------------------------------------------------------------------
# Negative controls for CP, ML and cross-platform signals.
# ---------------------------------------------------------------------------


def test_cp_gradual_rating_and_progress_stays_clear():
    base = datetime(2026, 12, 1, 9, 0, tzinfo=timezone.utc)
    observations = [
        _rating(
            "c1",
            1000,
            (base + timedelta(days=1)).isoformat(),
            before=900,
        ),
        _rating(
            "c2",
            1150,
            (base + timedelta(days=2)).isoformat(),
            before=1000,
        ),
        _rating(
            "c3",
            1300,
            (base + timedelta(days=3)).isoformat(),
            before=1150,
        ),
        _rating(
            "c4",
            1450,
            (base + timedelta(days=4)).isoformat(),
            before=1300,
        ),
        _submission(
            "p-1",
            "accepted",
            (base + timedelta(days=5)).isoformat(),
            difficulty=1300,
        ),
        _submission(
            "p-2",
            "accepted",
            (base + timedelta(days=6)).isoformat(),
            difficulty=1400,
        ),
    ]
    out = analyze(observations)
    assert finding_codes(out).isdisjoint(NEW_LARP_CODES)
    assert out["disposition"] == "clear"


def test_cp_spaced_and_repeated_submissions_stay_clear():
    base = datetime(2026, 12, 1, 9, 0, tzinfo=timezone.utc)
    spaced = [
        _submission(
            f"spaced-{index}",
            "accepted",
            (base + timedelta(seconds=400 * index)).isoformat(),
            difficulty=800 + 100 * index,
        )
        for index in range(5)
    ]
    repeated = [
        _submission(
            "same-problem",
            "accepted",
            (base + timedelta(seconds=60 * index)).isoformat(),
            difficulty=1300,
        )
        for index in range(6)
    ]
    for observations in (spaced, repeated):
        out = analyze(observations)
        assert finding_codes(out).isdisjoint(NEW_LARP_CODES)
        assert out["disposition"] == "clear"


def test_cp_difficulty_progression_with_normal_rating_stays_clear():
    base = datetime(2026, 12, 1, 9, 0, tzinfo=timezone.utc)
    observations = [
        _submission(
            f"hard-{index}",
            "accepted",
            (base + timedelta(days=index + 1)).isoformat(),
            difficulty=difficulty,
            participant_kind="practice",
        )
        for index, difficulty in enumerate((1900, 2000, 2100))
    ]
    observations.extend(
        [
            _submission(
                "mid-1",
                "accepted",
                (base + timedelta(days=4)).isoformat(),
                difficulty=1300,
            ),
            _submission(
                "mid-2",
                "accepted",
                (base + timedelta(days=5)).isoformat(),
                difficulty=1400,
            ),
            _rating("c1", 1500, (base + timedelta(days=6)).isoformat()),
        ]
    )
    out = analyze(observations)
    assert finding_codes(out).isdisjoint(NEW_LARP_CODES)
    assert out["disposition"] == "clear"


def test_ml_trained_version_with_lineage_stays_clear():
    observations = [
        fx.version(
            "v1",
            "model",
            "2026-12-01T09:00:00+00:00",
            candidate_author=True,
            parent_ref="base-model",
            training_marker=True,
            source="huggingface",
        ),
        fx.metric(
            "v1",
            0.99,
            "reported",
            "2026-12-01T10:00:00+00:00",
            source="huggingface",
        ),
    ]
    out = analyze(observations)
    assert finding_codes(out).isdisjoint(NEW_LARP_CODES)
    assert out["disposition"] == "clear"


def test_ml_public_and_low_reported_metrics_stay_clear():
    base = datetime(2026, 12, 1, 9, 0, tzinfo=timezone.utc)
    observations = [
        fx.version(
            "v1",
            "model",
            base.isoformat(),
            candidate_author=True,
            source="huggingface",
        ),
        fx.metric(
            "v1",
            0.99,
            "public",
            (base + timedelta(hours=1)).isoformat(),
            source="huggingface",
        ),
        fx.metric(
            "v1",
            0.80,
            "reported",
            (base + timedelta(hours=2)).isoformat(),
            source="huggingface",
        ),
    ]
    out = analyze(observations)
    assert finding_codes(out).isdisjoint(NEW_LARP_CODES)
    assert out["disposition"] == "clear"


def test_consistent_self_report_with_platform_corroboration_stays_clear():
    base = datetime(2026, 12, 1, 9, 0, tzinfo=timezone.utc)
    observations = [
        _counts("leetcode", {"solved": 420}, base.isoformat()),
        _rating("c1", 1500, (base + timedelta(days=1)).isoformat()),
        _submission(
            "p-1",
            "accepted",
            (base + timedelta(days=2)).isoformat(),
            difficulty=1300,
        ),
        _submission(
            "p-2",
            "accepted",
            (base + timedelta(days=3)).isoformat(),
            difficulty=1400,
        ),
        _submission(
            "p-3",
            "wrong",
            (base + timedelta(days=4)).isoformat(),
            difficulty=1500,
        ),
        _submission(
            "p-4",
            "wrong",
            (base + timedelta(days=5)).isoformat(),
            difficulty=1600,
        ),
        _submission(
            "p-5",
            "wrong",
            (base + timedelta(days=6)).isoformat(),
            difficulty=1200,
        ),
    ]
    out = analyze(observations)
    assert finding_codes(out).isdisjoint(NEW_LARP_CODES)
    assert out["disposition"] == "clear"
