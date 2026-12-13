"""Decision-guided weight preview on top of distribute().

Covers the 5/3/1 -> integer weight mapping used by POST /roles/weights:
locks are preserved, unlocked rows are distributed to a 100 total, unclear
priorities block the preview and impossible totals surface a stable error.
Pure functions only; no network or database.
"""

import pytest

from app.scoring import weights_preview
from app.scoring.importance import decide_priorities

ITEMS = [
    {"skill": "debugging", "necessity": "required", "frequency": "primary", "proficiency": "own"},
    {"skill": "sql", "necessity": "preferred", "frequency": "recurring", "proficiency": "deliver"},
    {"skill": "caching", "necessity": "unspecified", "frequency": "occasional", "proficiency": "unspecified"},
]


def test_preview_maps_priorities_to_weights_summing_to_100():
    preview = weights_preview([5, 3, 1], [None, None, None])

    assert preview["state"] == "ready"
    rows = preview["rows"]
    assert [row["weight"] for row in rows] == [55, 33, 12]
    assert sum(row["weight"] for row in rows) == 100
    assert [row["reason"] for row in rows] == ["core", "important", "supporting"]
    assert all(row["locked"] is False for row in rows)


def test_preview_preserves_locked_weights_and_redistributes_remainder():
    preview = weights_preview([5, 3, 1], [40, None, None])

    assert preview["state"] == "ready"
    assert [row["weight"] for row in preview["rows"]] == [40, 45, 15]
    assert preview["rows"][0]["reason"] == "locked"


def test_preview_blocks_on_unclear_priority():
    preview = weights_preview([5, None, 1], [None, None, None])

    assert preview == {"state": "stuck"}


def test_preview_reports_impossible_locked_total():
    preview = weights_preview([5, 3, 1], [99, None, None])

    assert preview["state"] == "invalid"
    assert preview["error"] == "invalid_weights"


def test_preview_rejects_mismatched_lengths():
    preview = weights_preview([5, 3], [None])

    assert preview["state"] == "invalid"


def test_decide_priorities_maps_importances_to_each_input_skill():
    assert decide_priorities(ITEMS, ["core", "important", "unclear"]) == [5, 3, None]


def test_decide_priorities_rejects_count_mismatch():
    with pytest.raises(ValueError):
        decide_priorities(ITEMS, ["core", "important"])


def test_decide_priorities_rejects_unknown_label():
    with pytest.raises(ValueError):
        decide_priorities(ITEMS, ["core", "important", "critical"])
