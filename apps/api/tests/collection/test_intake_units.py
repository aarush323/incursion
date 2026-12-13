"""Focused unit tests for the link allowlist, skills, counts and drafts."""

import pytest

from app.collection.intake_counts import parse_proposed_counts
from app.collection.intake_drafts import detect_issuer
from app.collection.intake_links import (
    extract_text_urls,
    normalize_display_text,
    parse_allowed_url,
    suggestions_from_urls,
)
from app.collection.intake_skills import extract_skill_tags


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("https://github.com/alice", ("github", "github.com/alice")),
        ("https://www.github.com/alice", ("github", "github.com/alice")),
        ("https://github.com/Alice-Dev/", ("github", "github.com/alice-dev")),
        ("https://github.com/alice/repo/tree/main", ("github", "github.com/alice")),
        (
            "https://github.com/alice?tab=repositories#section",
            ("github", "github.com/alice"),
        ),
        ("https://gitlab.com/alice_1", ("gitlab", "gitlab.com/alice_1")),
        (
            "https://codeforces.com/profile/Alice.CP",
            ("codeforces", "codeforces.com/profile/alice.cp"),
        ),
        ("https://atcoder.jp/users/alice_cp", ("atcoder", "atcoder.jp/users/alice_cp")),
        (
            "https://huggingface.co/alice-dev/models",
            ("huggingface", "huggingface.co/alice-dev"),
        ),
        ("https://kaggle.com/alice1", ("kaggle", "kaggle.com/alice1")),
        ("https://pypi.org/user/alice/", ("pypi", "pypi.org/user/alice")),
        ("https://pypi.org/project/requests/", ("pypi", "pypi.org/project/requests")),
        ("https://leetcode.com/u/Alice_1", ("leetcode", "leetcode.com/u/alice_1")),
        ("https://leetcode.com/alice_1", ("leetcode", "leetcode.com/u/alice_1")),
        (
            "https://codechef.com/users/alice_cp",
            ("codechef", "codechef.com/users/alice_cp"),
        ),
        (
            "https://credly.com/users/alice/badges/abc-123",
            ("credential", "credly.com/users/alice/badges/abc-123"),
        ),
        ("https://credly.com/users/alice", ("credential", "credly.com/users/alice")),
        (
            "https://credly.acclaim.com/badges/xyz",
            ("credential", "credly.acclaim.com/badges/xyz"),
        ),
    ],
)
def test_allowed_urls(url, expected):
    assert parse_allowed_url(url) == expected


@pytest.mark.parametrize(
    "url",
    [
        "http://github.com/alice",
        "ftp://github.com/alice",
        "https://github.com:443/alice",
        "https://user@github.com/alice",
        "https://user:pass@github.com/alice",
        "https://192.168.1.5/alice",
        "https://[::1]/alice",
        "https://github.com/%61lice",
        "https://github.com/alice/../bob",
        "https://github.com/alice\\bob",
        "https://github.com/ali\u202ece",
        "https://github.com/\u00e9lise",
        "https://evil.github.com/alice",
        "https://github.com",
        "https://github.com/",
        "https://github.com/-alice",
        "https://github.com/alice-",
        "https://github.com/explore",
        "https://github.com/users/alice",
        "https://gitlab.com/users/sign_in",
        "https://huggingface.co/datasets/x/y",
        "https://kaggle.com/competitions",
        "https://leetcode.com/problems/two-sum",
        "https://codechef.com/practice",
        "https://linkedin.com/in/alice",
        "https://twitter.com/alice",
        "https://credly.com/badges/x",
        "https://credly.acclaim.com/users/x",
        "https://pypi.org/simple/requests/",
    ],
)
def test_rejected_urls(url):
    assert parse_allowed_url(url) is None


def test_extract_text_urls_trims_punctuation():
    text = (
        "see (https://github.com/alice) and https://codeforces.com/profile/alice, "
        "plus https://atcoder.jp/users/alice_cp."
    )
    urls = extract_text_urls(text)
    assert urls == [
        "https://github.com/alice",
        "https://codeforces.com/profile/alice",
        "https://atcoder.jp/users/alice_cp",
    ]


def test_extract_text_urls_ignores_non_https():
    urls = extract_text_urls("http://github.com/a ftp://github.com/b")
    assert urls == []


def test_normalize_display_text_replaces_bidi_and_controls():
    assert normalize_display_text("Py\u202ethon\u200b Redis\x00") == "Py thon  Redis "
    assert normalize_display_text("\u202bhttps://github.com/alice\u202c") == (
        " https://github.com/alice "
    )
    assert normalize_display_text("line one\nline two") == "line one\nline two"


def test_bidi_url_is_captured_and_rejected():
    urls = extract_text_urls("see https://github.com/ali\u202ece and https://x.com/a")
    assert urls == ["https://github.com/ali\u202ece", "https://x.com/a"]
    assert parse_allowed_url(urls[0]) is None
    assert parse_allowed_url(urls[1]) is None


def test_suggestions_dedupe_and_sort():
    urls = [
        "https://github.com/bob",
        "https://github.com/Bob",
        "https://codeforces.com/profile/bob",
    ]
    assert suggestions_from_urls(urls) == [
        {"source": "codeforces", "locator": "codeforces.com/profile/bob"},
        {"source": "github", "locator": "github.com/bob"},
    ]


def test_skill_tags_whole_tokens_case_insensitive():
    text = "Python, REDIS, SQL, Testing, caching, GRAPHS, ml, python3, cache"
    assert extract_skill_tags(text) == [
        "caching",
        "graphs",
        "ml",
        "python",
        "redis",
        "sql",
        "testing",
    ]


def test_skill_tags_reject_unknown():
    assert extract_skill_tags("kubernetes docker rust typescript") == []


@pytest.mark.parametrize(
    ("text", "issuer", "ambiguous"),
    [
        ("AWS Certified Solutions Architect", "aws", False),
        ("Amazon Web Services certificate", "aws", False),
        ("Microsoft Certified Professional", "microsoft", False),
        ("Credly issued badge", "credly", False),
        ("NPTEL course completed", "nptel", False),
        ("Open Badges compliant", "open_badges", False),
        ("random words", None, False),
    ],
)
def test_detect_issuer(text, issuer, ambiguous):
    assert detect_issuer(text, frozenset()) == (issuer, ambiguous)


def test_detect_issuer_qr_credly_fallback():
    assert detect_issuer("", frozenset({"credly.com"})) == ("credly", False)
    assert detect_issuer("AWS certificate", frozenset({"credly.com"})) == ("aws", False)


@pytest.mark.parametrize(
    ("text", "platform", "expected"),
    [
        (
            "LeetCode Solved 160 Easy 80 Medium 50 Hard 30 Contest Rating 1800",
            "leetcode",
            {"easy": 80, "medium": 50, "hard": 30, "solved": 160, "rating": 1800},
        ),
        (
            "leetcode.com/u/alice solved 1.5k",
            "leetcode",
            {"solved": 1500},
        ),
        (
            "CodeChef Total Problems Solved: 250 Rating: 1750",
            "codechef",
            {"solved": 250, "rating": 1750},
        ),
        (
            "CodeChef Fully Solved: 200",
            "codechef",
            {"solved": 200},
        ),
        ("LeetCode no numbers here", "leetcode", None),
    ],
)
def test_parse_proposed_counts(text, platform, expected):
    assert parse_proposed_counts(text, platform) == expected


def test_parse_proposed_counts_ignores_max_rating():
    counts = parse_proposed_counts("CodeChef Max Rating: 1900 Rating: 1750", "codechef")
    assert counts == {"rating": 1750}


def test_parse_proposed_counts_rejects_unsupported_platform():
    assert parse_proposed_counts("Codeforces Rating 1800", "codeforces") is None


def test_parse_proposed_counts_number_on_next_line():
    counts = parse_proposed_counts("LeetCode\nSolved\n160\nEasy\n80", "leetcode")
    assert counts == {"easy": 80, "solved": 160}


def test_parse_proposed_counts_number_too_far_is_ignored():
    counts = parse_proposed_counts("LeetCode Solved\n\n\n\n160", "leetcode")
    assert counts is None
