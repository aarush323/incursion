"""OpenRouter chat transport and validated evidence brief contract.

One configured model only. No fallback model, no implicit provider switch and
no synthesized payloads: every failure is reported as disabled or unresolved
so the caller can use its deterministic path.
"""

from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass
from typing import Literal, Self

import httpx

from ..config import ROOT, settings
from ..scoring.importance import priority_request, validate_priority_response
from ..scoring.taxonomy import ScoringError
from ..validation.contracts import PREDICATES
from ..validation.contracts import SKILL_IDS as EVIDENCE_SKILLS

ENDPOINT = "https://openrouter.ai/api/v1/chat/completions"
MODEL_ID = "deepseek/deepseek-v4-flash-0731"
DECISION_SYSTEM = (
    "Decide whether this observation is relevant to the skill. "
    "Return only the specified JSON. If uncertain choose unknown."
)
PRIORITY_SYSTEM = (
    "Assign one importance enum to every input item. Return only JSON with "
    'purpose "jd_priority", version "scoring-v1" and items, where items has '
    "one {index, importance} entry per input index in order and importance "
    "is core, important, supporting or unclear. Never return weights."
)
DECISION_CONFIG_VERSION = f"{MODEL_ID}:decision-v1"

_CONTRACTS = ROOT / "docs" / "contracts"
_REQUEST_SCHEMA = json.loads(
    (_CONTRACTS / "decision-request.schema.json").read_text(encoding="utf-8")
)
_RESPONSE_SCHEMA = json.loads(
    (_CONTRACTS / "decision-response.schema.json").read_text(encoding="utf-8")
)
_PRIORITY_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["purpose", "version", "items"],
    "properties": {
        "purpose": {"const": "jd_priority"},
        "version": {"const": "scoring-v1"},
        "items": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["index", "importance"],
                "properties": {
                    "index": {"type": "integer"},
                    "importance": {
                        "enum": ["core", "important", "supporting", "unclear"]
                    },
                },
            },
        },
    },
}
SKILLS: tuple[str, ...] = tuple(_REQUEST_SCHEMA["properties"]["skill"]["enum"])
SIGNALS: tuple[str, ...] = tuple(_REQUEST_SCHEMA["properties"]["signal"]["enum"])
OUTCOMES: tuple[str, ...] = tuple(_REQUEST_SCHEMA["properties"]["outcome"]["enum"])
DECISIONS: tuple[str, ...] = tuple(_RESPONSE_SCHEMA["properties"]["decision"]["enum"])

BRIEF_VERSION = "brief-v1"
BRIEF_CONFIG_VERSION = f"{MODEL_ID}:brief-v1:prompt-4"
BRIEF_DISCLOSURE_VERSION = "brief-v1"
BRIEF_DISCLOSURE = (
    "DeepSeek Flash generates the brief through OpenRouter. Fieldmark "
    "sends the model only closed vocabulary values and numbered facts derived "
    "from the collected records, never raw records, identifiers, free text, "
    "sources or account details. The model selects cited facts and reason "
    "codes. Fieldmark checks every citation before showing the summary. You can "
    "withdraw reviewer sharing at any time."
)
BRIEF_SYSTEM = """Prepare a private evidence brief for human review. Return one schema-valid JSON object.
Select representative work by strength and relevance. Prefer independently confirmed results and avoid redundant examples. Cite each ordinal at most once, using its exact skill and one of its allowed reasons. A finding belongs only in conflicts.
Copy each listed conflict code and ordinal pair and every gap exactly once. Copy every listed limitation exactly once. Choose next steps only from the listed available steps, and include every required step exactly once.
Set verdict to conflicting when the conflict list is not empty. Otherwise set verdict to insufficient when disposition is not clear, the summary is empty, or any cited item's support is not supporting. Otherwise set verdict to supported. Limitations and next steps never change the verdict. Do not cite an item as supported when its support is partial, insufficient, contradicting, or conflicting, or when review is open.
Never infer intent, identity or employability. Never include prose, URLs, explanations of your reasoning or new facts."""


BRIEF_KINDS: tuple[str, ...] = (
    "rings",
    "forge",
    "cp",
    "ml",
    "release",
    "assessment",
    "claim",
    "finding",
)
BRIEF_ACTIONS: tuple[str, ...] = ("observed", "missing")
BRIEF_RESULTS: tuple[str, ...] = ("confirmed", "unconfirmed")
BRIEF_SUPPORTS: tuple[str, ...] = (
    "supporting",
    "partial",
    "insufficient",
    "contradicting",
    "conflicting",
)
BRIEF_DISPOSITIONS: tuple[str, ...] = ("clear", "review", "flagged", "insufficient")
BRIEF_VERDICTS: tuple[str, ...] = ("supported", "conflicting", "insufficient")
BRIEF_REASONS: tuple[str, ...] = (
    "recovered_failure_observed",
    "change_merged",
    "tests_passed",
    "review_contributed",
    "problem_accepted",
    "experiment_linked",
    "reproducible_inputs",
    "release_published",
    "assessment_passed",
    "cache_path_observed",
    "partial_evidence",
)
BRIEF_CONFLICTS: tuple[str, ...] = (
    "attribution_conflict",
    "conflicting_evidence",
    "claim_contradicted",
    "duplicate_delivery",
    "invalid_proof",
    "credential_holder_mismatch",
    "padding_contradiction",
    "uncertain_order",
    "assessed_failure",
)
BRIEF_GAPS: tuple[str, ...] = (
    "missing_field",
    "invalid_record",
    "schema_drift",
    "truncated",
    "cursor_stalled",
    "count_mismatch",
    "private",
    "denied",
    "unavailable",
    "rate_limited",
    "timeout",
    "upstream_error",
    "unsupported",
    "duplicate_event",
    "sparse_evidence",
    "insufficient_evidence",
)
BRIEF_LIMITATIONS: tuple[str, ...] = (
    "review_open",
    "conflicts_present",
    "gaps_present",
    "no_independent_confirmation",
    "partial_collection",
    "insufficient_claim",
    "sparse_evidence",
    "repeated_trace",
    "regular_interval_pattern",
    "low_active_fraction",
)
BRIEF_NEXT_STEPS: tuple[str, ...] = (
    "await_reviewer",
    "resolve_conflict",
    "request_additional_source",
    "collect_missing_stream",
    "confirm_attribution",
    "provide_comparable_baseline",
    "request_independent_review",
    "confirm_event_order",
    "review_assessed_failure",
    "none",
)
BRIEF_SIGNALS: tuple[str, ...] = (
    "invalid_record",
    "schema_drift",
    "interval_regularity",
    "repeated_trace",
    "idle_fraction",
    "padding_contradiction",
    "duplicate_delivery",
    "sparse_evidence",
    "uncertain_order",
    "conflicting_evidence",
    "claim_contradicted",
    "invalid_proof",
    "attribution_conflict",
    "credential_holder_mismatch",
    "review_required",
    "invalid_claim",
    "level_zero",
    "duplicate_event",
)
BRIEF_CLAIM_LABELS: tuple[str, ...] = (
    "supported",
    "contradicted",
    "conflicting",
    "insufficient",
)

# A reason is a predicate over one cited work item. The validator rejects a
# reason whose required fact is absent, so the model cannot relabel evidence.
BRIEF_REASON_RULES: dict[str, dict[str, object]] = {
    "recovered_failure_observed": {
        "kind": "rings",
        "skill": "debugging",
        "action": True,
        "result": True,
    },
    "change_merged": {
        "kind": "forge",
        "skill": "backend_delivery",
        "result": True,
        "supports": ("supporting", "partial"),
    },
    "tests_passed": {
        "kind": "forge",
        "skill": "automated_testing",
        "result": True,
        "supports": ("supporting", "partial"),
    },
    "review_contributed": {
        "kind": "forge",
        "skill": "collaboration",
        "action": True,
        "supports": ("supporting", "partial"),
    },
    "problem_accepted": {
        "kind": "cp",
        "skill": "algorithms",
        "result": True,
        "supports": ("supporting", "partial"),
    },
    "experiment_linked": {
        "kind": "ml",
        "skill": "ml_experimentation",
        "result": True,
        "supports": ("supporting", "partial"),
    },
    "reproducible_inputs": {
        "kind": "ml",
        "skill": "reproducibility",
        "action": True,
        "supports": ("supporting", "partial"),
    },
    "release_published": {
        "kind": "release",
        "skill": "release_engineering",
        "result": True,
        "supports": ("supporting", "partial"),
    },
    "assessment_passed": {
        "kind": "assessment",
        "result": True,
        "supports": ("supporting", "partial"),
    },
    "cache_path_observed": {
        "kind": "claim",
        "skill": "caching",
        "action": True,
        "supports": ("supporting", "partial"),
    },
    "partial_evidence": {"support": "partial"},
}

_BRIEF_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": [
        "purpose",
        "version",
        "summary",
        "conflicts",
        "gaps",
        "limitations",
        "next_steps",
        "verdict",
    ],
    "properties": {
        "purpose": {"const": "reviewer_brief"},
        "version": {"const": BRIEF_VERSION},
        "summary": {
            "type": "array",
            "maxItems": 12,
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["ordinal", "skill", "reason"],
                "properties": {
                    "ordinal": {"type": "integer", "minimum": 1},
                    "skill": {"enum": list(EVIDENCE_SKILLS)},
                    "reason": {"enum": list(BRIEF_REASONS)},
                },
            },
        },
        "conflicts": {
            "type": "array",
            "maxItems": 12,
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["ordinal", "code"],
                "properties": {
                    "ordinal": {"type": "integer", "minimum": 1},
                    "code": {"enum": list(BRIEF_CONFLICTS)},
                },
            },
        },
        "gaps": {
            "type": "array",
            "maxItems": len(BRIEF_GAPS),
            "items": {"enum": list(BRIEF_GAPS)},
        },
        "limitations": {
            "type": "array",
            "maxItems": len(BRIEF_LIMITATIONS),
            "items": {"enum": list(BRIEF_LIMITATIONS)},
        },
        "next_steps": {
            "type": "array",
            "minItems": 1,
            "maxItems": len(BRIEF_NEXT_STEPS),
            "items": {"enum": list(BRIEF_NEXT_STEPS)},
        },
        "verdict": {"enum": list(BRIEF_VERDICTS)},
    },
}

State = Literal["disabled", "unresolved", "ok"]


@dataclass(frozen=True)
class DecisionResult:
    state: State
    http_status: int | None = None
    decision: str | None = None


@dataclass(frozen=True)
class PriorityResult:
    state: State
    http_status: int | None = None
    priorities: list[int | None] | None = None
    importances: list[str] | None = None


@dataclass(frozen=True)
class BriefResult:
    state: State
    http_status: int | None = None
    output: dict | None = None


def _reject_duplicates(pairs: list[tuple[str, object]]) -> dict:
    seen: dict = {}
    for key, value in pairs:
        if key in seen:
            raise ValueError("duplicate key")
        seen[key] = value
    return seen


def _strict_json(content: str) -> dict | None:
    try:
        payload = json.loads(content, object_pairs_hook=_reject_duplicates)
    except ValueError:
        return None
    return payload if isinstance(payload, dict) else None


def _brief_fail(message: str) -> None:
    raise ValueError(message)


def _brief_enum(value: object, allowed: tuple[str, ...], label: str) -> str:
    if not isinstance(value, str) or value not in allowed:
        _brief_fail(label)
    return value


def _brief_int(value: object, label: str) -> int:
    if type(value) is not int or value < 1:
        _brief_fail(label)
    return value


def _brief_codes(
    value: object, allowed: tuple[str, ...], label: str, *, unique: bool = True
) -> list[str]:
    if not isinstance(value, list):
        _brief_fail(label)
    out = [_brief_enum(entry, allowed, label) for entry in value]
    if unique and len(set(out)) != len(out):
        _brief_fail(label)
    return out


def brief_request(packet: dict) -> dict:
    """Build the model-visible brief packet from validated facts.

    The returned packet contains only closed enums, booleans
    and per-request sequential ordinals.
    """
    if not isinstance(packet, dict):
        _brief_fail("packet")
    disposition = _brief_enum(
        packet.get("disposition"), BRIEF_DISPOSITIONS, "disposition"
    )
    review_required = packet.get("review_required")
    partial = packet.get("partial")
    if not isinstance(review_required, bool) or not isinstance(partial, bool):
        _brief_fail("packet flags")
    raw_items = packet.get("items")
    if not isinstance(raw_items, list) or len(raw_items) > 120:
        _brief_fail("items")
    item_keys = {
        "ordinal",
        "kind",
        "skill",
        "action",
        "result",
        "independent",
        "support",
        "gap",
        "conflict",
    }
    items: list[dict] = []
    for position, raw in enumerate(raw_items, 1):
        if not isinstance(raw, dict) or set(raw) != item_keys:
            _brief_fail("item keys")
        ordinal = _brief_int(raw["ordinal"], "ordinal")
        if ordinal != position:
            _brief_fail("ordinals")
        kind = _brief_enum(raw["kind"], BRIEF_KINDS, "kind")
        support = _brief_enum(raw["support"], BRIEF_SUPPORTS, "support")
        action = _brief_enum(raw["action"], BRIEF_ACTIONS, "action")
        result = _brief_enum(raw["result"], BRIEF_RESULTS, "result")
        if not isinstance(raw["independent"], bool):
            _brief_fail("independent")
        gap = raw["gap"]
        if gap is not None:
            _brief_enum(gap, BRIEF_GAPS, "gap")
        if kind == "finding":
            if raw["skill"] != "none":
                _brief_fail("finding skill")
            if support not in ("conflicting", "contradicting"):
                _brief_fail("finding support")
            conflict = _brief_enum(raw["conflict"], BRIEF_CONFLICTS, "conflict")
        else:
            _brief_enum(raw["skill"], EVIDENCE_SKILLS, "skill")
            if raw["conflict"] is not None:
                _brief_fail("item conflict")
            conflict = None
        items.append(
            {
                "ordinal": ordinal,
                "kind": kind,
                "skill": raw["skill"],
                "action": action,
                "result": result,
                "independent": raw["independent"],
                "support": support,
                "gap": gap,
                "conflict": conflict,
            }
        )
    by_ordinal = {item["ordinal"]: item for item in items}
    raw_conflicts = packet.get("conflicts")
    if not isinstance(raw_conflicts, list):
        _brief_fail("conflicts")
    conflicts: list[dict] = []
    seen_conflicts: set[int] = set()
    for raw in raw_conflicts:
        if not isinstance(raw, dict) or set(raw) != {"ordinal", "code"}:
            _brief_fail("conflict keys")
        ordinal = _brief_int(raw["ordinal"], "conflict ordinal")
        if ordinal in seen_conflicts:
            _brief_fail("conflict duplicate")
        seen_conflicts.add(ordinal)
        item = by_ordinal.get(ordinal)
        if item is None or item["kind"] != "finding" or item["conflict"] is None:
            _brief_fail("conflict ordinal")
        code = _brief_enum(raw["code"], BRIEF_CONFLICTS, "conflict code")
        if code != item["conflict"]:
            _brief_fail("conflict code")
        conflicts.append({"ordinal": ordinal, "code": code})
    finding_ordinals = {item["ordinal"] for item in items if item["kind"] == "finding"}
    if seen_conflicts != finding_ordinals:
        _brief_fail("conflict coverage")
    gaps = _brief_codes(packet.get("gaps"), BRIEF_GAPS, "gaps")
    skills = _brief_codes(packet.get("skills"), EVIDENCE_SKILLS, "skills")
    signals = _brief_codes(packet.get("signals"), BRIEF_SIGNALS, "signals")
    raw_claims = packet.get("claims")
    if not isinstance(raw_claims, list) or len(raw_claims) > 20:
        _brief_fail("claims")
    claims: list[dict] = []
    for raw in raw_claims:
        if not isinstance(raw, dict) or set(raw) != {"predicate", "label"}:
            _brief_fail("claim keys")
        claims.append(
            {
                "predicate": _brief_enum(raw["predicate"], PREDICATES, "predicate"),
                "label": _brief_enum(raw["label"], BRIEF_CLAIM_LABELS, "claim label"),
            }
        )
    for item in items:
        item["allowed_reasons"] = [
            reason for reason in BRIEF_REASONS if _brief_reason_matches(item, reason)
        ]
    limitations = _brief_codes(
        packet.get("available_limitations"), BRIEF_LIMITATIONS, "limitations"
    )
    required_steps = _brief_codes(
        packet.get("required_next_steps"), BRIEF_NEXT_STEPS, "required steps"
    )
    available_steps = _brief_codes(
        packet.get("available_next_steps"), BRIEF_NEXT_STEPS, "available steps"
    )
    if not set(required_steps) <= set(available_steps):
        _brief_fail("required steps not available")
    return {
        "purpose": "reviewer_brief",
        "version": BRIEF_VERSION,
        "disposition": disposition,
        "review_required": review_required,
        "partial": partial,
        "items": items,
        "conflicts": conflicts,
        "gaps": sorted(gaps),
        "skills": sorted(skills, key=EVIDENCE_SKILLS.index),
        "signals": sorted(signals, key=BRIEF_SIGNALS.index),
        "claims": claims,
        "available_limitations": sorted(limitations, key=BRIEF_LIMITATIONS.index),
        "required_next_steps": sorted(required_steps, key=BRIEF_NEXT_STEPS.index),
        "available_next_steps": sorted(available_steps, key=BRIEF_NEXT_STEPS.index),
    }


def _brief_reason_matches(item: dict, reason: str) -> bool:
    rule = BRIEF_REASON_RULES[reason]
    if "kind" in rule and item["kind"] != rule["kind"]:
        return False
    if "skill" in rule and item["skill"] != rule["skill"]:
        return False
    if "action" in rule and item["action"] != (
        "observed" if rule["action"] else "missing"
    ):
        return False
    if "result" in rule and item["result"] != (
        "confirmed" if rule["result"] else "unconfirmed"
    ):
        return False
    supports = rule.get("supports")
    if supports is not None:
        return item["support"] in supports
    if "support" in rule:
        return item["support"] == rule["support"]
    if reason == "partial_evidence":
        return item["support"] == "partial"
    return item["support"] == "supporting"


def validate_brief_response(payload: dict, packet: dict) -> dict:
    """Validate one model brief against the exact packet it was given.

    Every cited ordinal must exist, every reason must be satisfied by the
    cited item's facts, gaps and limitations cannot be invented or omitted,
    next steps must cover the material facts, and a conflict or insufficient
    case can never be returned as supported.
    """
    request = brief_request(packet)
    if not isinstance(payload, dict):
        _brief_fail("payload")
    expected_keys = {
        "purpose",
        "version",
        "summary",
        "conflicts",
        "gaps",
        "limitations",
        "next_steps",
        "verdict",
    }
    if set(payload) != expected_keys:
        _brief_fail("payload keys")
    if payload["purpose"] != "reviewer_brief" or payload["version"] != BRIEF_VERSION:
        _brief_fail("payload version")
    by_ordinal = {item["ordinal"]: item for item in request["items"]}
    raw_summary = payload["summary"]
    if not isinstance(raw_summary, list) or len(raw_summary) > 12:
        _brief_fail("summary")
    summary: list[dict] = []
    seen_summary: set[int] = set()
    for raw in raw_summary:
        if not isinstance(raw, dict) or set(raw) != {"ordinal", "skill", "reason"}:
            _brief_fail("summary keys")
        ordinal = _brief_int(raw["ordinal"], "summary ordinal")
        if ordinal in seen_summary:
            _brief_fail("summary duplicate")
        seen_summary.add(ordinal)
        item = by_ordinal.get(ordinal)
        if item is None or item["kind"] == "finding":
            _brief_fail("summary ordinal")
        skill = _brief_enum(raw["skill"], EVIDENCE_SKILLS, "summary skill")
        reason = _brief_enum(raw["reason"], BRIEF_REASONS, "summary reason")
        if item["skill"] != skill:
            _brief_fail("summary skill match")
        if not _brief_reason_matches(item, reason):
            _brief_fail("summary reason match")
        summary.append({"ordinal": ordinal, "skill": skill, "reason": reason})
    citable = [
        item
        for item in request["items"]
        if item["kind"] != "finding" and item["allowed_reasons"]
    ]
    if citable and not summary:
        _brief_fail("summary required")
    if not citable and summary:
        _brief_fail("summary unsupported")
    raw_conflicts = payload["conflicts"]
    if not isinstance(raw_conflicts, list) or len(raw_conflicts) > 12:
        _brief_fail("conflicts")
    conflicts: list[dict] = []
    seen_conflict_ordinals: set[int] = set()
    for raw in raw_conflicts:
        if not isinstance(raw, dict) or set(raw) != {"ordinal", "code"}:
            _brief_fail("conflict keys")
        ordinal = _brief_int(raw["ordinal"], "conflict ordinal")
        if ordinal in seen_conflict_ordinals:
            _brief_fail("conflict duplicate")
        seen_conflict_ordinals.add(ordinal)
        item = by_ordinal.get(ordinal)
        if item is None or item["kind"] != "finding":
            _brief_fail("conflict ordinal")
        code = _brief_enum(raw["code"], BRIEF_CONFLICTS, "conflict code")
        if item["conflict"] != code:
            _brief_fail("conflict code match")
        conflicts.append({"ordinal": ordinal, "code": code})
    if seen_conflict_ordinals != {entry["ordinal"] for entry in request["conflicts"]}:
        _brief_fail("conflict citation required")
    gaps = _brief_codes(payload["gaps"], BRIEF_GAPS, "gaps")
    if set(gaps) != set(request["gaps"]):
        _brief_fail("gap coverage")
    available_limitations = _brief_codes(
        packet.get("available_limitations"),
        BRIEF_LIMITATIONS,
        "available limitations",
    )
    limitations = _brief_codes(payload["limitations"], BRIEF_LIMITATIONS, "limitations")
    if set(limitations) != set(available_limitations):
        _brief_fail("limitation coverage")
    available_steps = _brief_codes(
        packet.get("available_next_steps"),
        BRIEF_NEXT_STEPS,
        "available next steps",
    )
    required_steps = _brief_codes(
        packet.get("required_next_steps"),
        BRIEF_NEXT_STEPS,
        "required next steps",
    )
    next_steps = _brief_codes(payload["next_steps"], BRIEF_NEXT_STEPS, "next steps")
    if not next_steps:
        _brief_fail("next steps required")
    if not set(required_steps) <= set(available_steps):
        _brief_fail("required steps not available")
    if not set(next_steps) <= set(available_steps):
        _brief_fail("next step unavailable")
    if not set(required_steps) <= set(next_steps):
        _brief_fail("required next step missing")
    if "none" in next_steps and len(next_steps) != 1:
        _brief_fail("none must stand alone")
    verdict = _brief_enum(payload["verdict"], BRIEF_VERDICTS, "verdict")
    if conflicts:
        expected = "conflicting"
    elif (
        request["disposition"] != "clear"
        or not summary
        or any(
            entry["support"] != "supporting"
            for entry in summary_items(summary, by_ordinal)
        )
    ):
        expected = "insufficient"
    else:
        expected = "supported"
    if verdict != expected:
        _brief_fail("verdict")
    cited = sorted(seen_summary | seen_conflict_ordinals)
    citations = [
        {
            key: by_ordinal[ordinal][key]
            for key in (
                "ordinal",
                "kind",
                "skill",
                "action",
                "result",
                "independent",
                "support",
                "conflict",
            )
        }
        for ordinal in cited
    ]
    return {
        "purpose": "reviewer_brief",
        "version": BRIEF_VERSION,
        "verdict": verdict,
        "summary": summary,
        "conflicts": conflicts,
        "gaps": gaps,
        "limitations": limitations,
        "next_steps": next_steps,
        "citations": citations,
    }


def summary_items(summary: list[dict], by_ordinal: dict[int, dict]) -> list[dict]:
    return [by_ordinal[entry["ordinal"]] for entry in summary]


class OpenRouterClient:
    """Single shared client for both call shapes.

    Reads the key and model from Settings unless explicit values are supplied
    for tests. The model is fixed to MODEL_ID; any other configured id makes
    remote inference unresolved rather than selecting a second model.
    """

    def __init__(
        self,
        *,
        api_key: str | None = None,
        model: str | None = None,
        timeout: float = 20.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._api_key = settings.openrouter_api_key if api_key is None else api_key
        self._model = settings.openrouter_model if model is None else model
        self._timeout = timeout
        self._transport = transport
        self._client: httpx.AsyncClient | None = None

    async def __aenter__(self) -> Self:
        self._client = httpx.AsyncClient(
            timeout=httpx.Timeout(self._timeout),
            transport=self._transport,
        )
        return self

    async def __aexit__(self, *_) -> None:
        if self._client is not None:
            await self._client.aclose()
            self._client = None

    @property
    def enabled(self) -> bool:
        return bool(self._api_key)

    @property
    def model_allowed(self) -> bool:
        return self._model == MODEL_ID

    def _unavailable(self) -> State | None:
        if not self._api_key:
            return "disabled"
        if not self.model_allowed:
            return "unresolved"
        return None

    async def _chat(
        self,
        system: str,
        payload: dict,
        *,
        schema_name: str,
        schema: dict,
    ) -> tuple[int | None, str | None]:
        client = self._client
        if client is None:
            return None, None
        body = {
            "model": MODEL_ID,
            "temperature": 0,
            "messages": [
                {"role": "system", "content": system},
                {
                    "role": "user",
                    "content": json.dumps(
                        payload, sort_keys=True, separators=(",", ":")
                    ),
                },
            ],
            "response_format": {
                "type": "json_schema",
                "json_schema": {
                    "name": schema_name,
                    "strict": True,
                    "schema": schema,
                },
            },
        }
        try:
            response = await client.post(
                ENDPOINT,
                headers={"Authorization": f"Bearer {self._api_key}"},
                json=body,
            )
        except httpx.HTTPError:
            return None, None
        if response.status_code != 200:
            return response.status_code, None
        try:
            data = response.json()
            content = data["choices"][0]["message"]["content"]
        except (ValueError, KeyError, IndexError, TypeError):
            return response.status_code, None
        return response.status_code, content if isinstance(content, str) else None

    async def decide(self, skill: str, signal: str, outcome: str) -> DecisionResult:
        unavailable = self._unavailable()
        if unavailable:
            return DecisionResult(unavailable)
        if skill not in SKILLS or signal not in SIGNALS or outcome not in OUTCOMES:
            return DecisionResult("unresolved")
        payload = {"skill": skill, "signal": signal, "outcome": outcome}
        status, content = await self._chat(
            DECISION_SYSTEM,
            payload,
            schema_name="decision",
            schema=_RESPONSE_SCHEMA,
        )
        if content is None:
            return DecisionResult("unresolved", status)
        parsed = _strict_json(content)
        if parsed is None or set(parsed) != {"decision"}:
            return DecisionResult("unresolved", status)
        decision = parsed["decision"]
        if decision not in DECISIONS:
            return DecisionResult("unresolved", status)
        return DecisionResult("ok", status, decision)

    async def priorities(self, items: list[dict]) -> PriorityResult:
        unavailable = self._unavailable()
        if unavailable:
            return PriorityResult(unavailable)
        try:
            request = priority_request(items)
        except ScoringError:
            return PriorityResult("unresolved")
        status, content = await self._chat(
            PRIORITY_SYSTEM,
            request,
            schema_name="jd_priority",
            schema=_PRIORITY_SCHEMA,
        )
        if content is None:
            return PriorityResult("unresolved", status)
        parsed = _strict_json(content)
        if parsed is None:
            return PriorityResult("unresolved", status)
        try:
            priorities = validate_priority_response(parsed, len(items))
        except ScoringError:
            return PriorityResult("unresolved", status)
        importances = [item["importance"] for item in parsed["items"]]
        return PriorityResult("ok", status, priorities, importances)

    async def brief(self, packet: dict) -> BriefResult:
        from .reasoning import BriefRun, reasoning

        run = BriefRun(self, packet)
        try:
            async with asyncio.timeout(120):
                await reasoning.ainvoke(
                    {"phase": "starting", "attempt": 0}, context=run
                )
        except TimeoutError:
            return BriefResult("unresolved")
        return run.result
