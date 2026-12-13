"""Provider-neutral sanitized JD importance adapter (docs/03-scoring.md,
step 2-3 of "Job description to approved weights").

The role-only inference contract carries canonical skill enums and
necessity / frequency / proficiency cues only. Raw JD text, company names,
contacts and candidate data never enter the payload. Jev (or any deployed
provider) returns one importance enum per input index; it never returns
final weights. A deterministic cue mapping serves as the no-inference
fallback.
"""

from __future__ import annotations

from .role_parser import parse_jd
from .taxonomy import CANONICAL_SKILLS, ScoringError, importance_priority
from .weights import distribute

NECESSITY_ENUMS = {"required", "preferred", "unspecified"}
FREQUENCY_ENUMS = {"primary", "recurring", "occasional", "unspecified"}
PROFICIENCY_ENUMS = {"assist", "deliver", "own", "lead", "unspecified"}
IMPORTANCE_ENUMS = {"core", "important", "supporting", "unclear"}

_PRIORITY_BY_IMPORTANCE: dict[str, int | None] = {
    "core": 5,
    "important": 3,
    "supporting": 1,
    "unclear": None,
}

_ITEM_KEYS = {"skill", "necessity", "frequency", "proficiency"}
PURPOSE = "jd_priority"
VERSION = "scoring-v1"


def _validate_items(items: list[dict]) -> None:
    if not isinstance(items, list):
        raise ScoringError("invalid_items", "items must be a list")
    for item in items:
        if not isinstance(item, dict) or set(item) - _ITEM_KEYS:
            raise ScoringError("invalid_items", "unknown item field")
        if item.get("skill") not in CANONICAL_SKILLS:
            raise ScoringError("invalid_items", f"unknown skill {item.get('skill')!r}")
        if item.get("necessity") not in NECESSITY_ENUMS:
            raise ScoringError("invalid_items", "invalid necessity enum")
        if item.get("frequency") not in FREQUENCY_ENUMS:
            raise ScoringError("invalid_items", "invalid frequency enum")
        if item.get("proficiency") not in PROFICIENCY_ENUMS:
            raise ScoringError("invalid_items", "invalid proficiency enum")


def sanitized_cues(jd: str) -> dict:
    """Parse a JD into the sanitized role-only inference contract.

    Returns {item_count, items} where each item is
    {skill, necessity, frequency, proficiency} with canonical enums only.
    No text, offsets, names or contact details are included. Negated items
    are excluded.
    """
    parsed = parse_jd(jd)
    items = [
        {
            "skill": item["skill"],
            "necessity": item["necessity"],
            "frequency": item["frequency"],
            "proficiency": item["proficiency"],
        }
        for item in parsed["items"]
    ]
    return {"item_count": len(items), "items": items}


def priorities_from_importance(items: list[dict]) -> list[int]:
    """Deterministic cue-to-priority mapping (inference-free fallback)."""
    _validate_items(items)
    return [
        importance_priority(item["necessity"], item["frequency"], False)
        for item in items
    ]


def priority_request(items: list[dict], locale: str = "en") -> dict:
    """Build the provider-neutral request payload for a deployed model.

    Strict allowlist: only validated enum items plus purpose, version,
    locale and item_count. Never includes raw JD text.
    """
    _validate_items(items)
    return {
        "purpose": PURPOSE,
        "version": VERSION,
        "locale": locale,
        "item_count": len(items),
        "items": [
            {
                "skill": item["skill"],
                "necessity": item["necessity"],
                "frequency": item["frequency"],
                "proficiency": item["proficiency"],
            }
            for item in items
        ],
    }


def validate_priority_response(payload: dict, item_count: int) -> list[int | None]:
    """Validate a provider response and map it to priorities 5/3/1/None.

    Accepts exactly {purpose, version, items} with purpose jd_priority and
    one {index, importance} item per input index, in order. Unclear maps to
    None (waits for role-author confirmation). Raises ScoringError on any
    unknown field, novel value, wrong count or out-of-order index.
    """
    if not isinstance(payload, dict):
        raise ScoringError("invalid_response", "response must be a dict")
    if set(payload) != {"purpose", "version", "items"}:
        raise ScoringError("invalid_response", "unknown response fields")
    if payload["purpose"] != PURPOSE:
        raise ScoringError("invalid_response", "wrong purpose")
    if not isinstance(payload["version"], str) or not payload["version"]:
        raise ScoringError("invalid_response", "invalid version")
    items = payload["items"]
    if not isinstance(items, list) or len(items) != item_count:
        raise ScoringError("invalid_response", "item count mismatch")
    priorities: list[int | None] = []
    for position, item in enumerate(items):
        if not isinstance(item, dict) or set(item) != {"index", "importance"}:
            raise ScoringError("invalid_response", "invalid response item")
        if item["index"] != position:
            raise ScoringError("invalid_response", "response indexes out of order")
        if item["importance"] not in IMPORTANCE_ENUMS:
            raise ScoringError("invalid_response", "unknown importance enum")
        priorities.append(_PRIORITY_BY_IMPORTANCE[item["importance"]])
    return priorities


def decide_priorities(
    items: list[dict], importances: list[str]
) -> list[int | None]:
    """Map validated per-index importance labels back to the input skills.

    The model returns one enum per input index; this pairs it with the
    already-deduplicated canonical skills so the role author can review or
    override each decision. Unrecognized labels stay unclear.
    """
    _validate_items(items)
    if not isinstance(importances, list) or len(importances) != len(items):
        raise ScoringError("invalid_response", "item count mismatch")
    mapped: list[int | None] = []
    for importance in importances:
        if importance not in IMPORTANCE_ENUMS:
            raise ScoringError("invalid_response", "unknown importance enum")
        mapped.append(_PRIORITY_BY_IMPORTANCE[importance])
    return mapped


_PRIORITY_REASON: dict[int, str] = {5: "core", 3: "important", 1: "supporting"}


def weights_preview(
    priorities: list[int | None], locked: list[int | None]
) -> dict:
    """Preview integer weights for the decided 5/3/1 priorities.

    ``priorities`` align with ``locked`` by canonical position. A locked
    weight is kept exactly; the remainder is distributed over the unlocked
    rows by ``weights.distribute`` so the preview always totals 100. An
    unclear priority returns {state: "stuck"} so the role author resolves it
    first; an impossible locked total returns {state: "invalid", error}.
    Nothing is persisted here.
    """
    if not priorities:
        return {"state": "invalid", "error": "invalid_weights"}
    if len(priorities) != len(locked):
        return {"state": "invalid", "error": "invalid_weights"}
    if any(priority is None for priority in priorities):
        return {"state": "stuck"}
    resolved = [priority for priority in priorities if priority is not None]
    try:
        weights = distribute(resolved, locked)
    except ScoringError as error:
        return {"state": "invalid", "error": error.code}
    return {
        "state": "ready",
        "rows": [
            {
                "priority": priority,
                "weight": weight,
                "locked": lock is not None,
                "reason": "locked" if lock is not None else _PRIORITY_REASON[priority],
            }
            for priority, weight, lock in zip(resolved, weights, locked)
        ],
    }
