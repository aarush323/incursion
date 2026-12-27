"""OpenRouter chat transport and validated evidence brief contract.

The configured OpenRouter model is server-selected through Settings. There is
no fallback model, no implicit provider switch and no synthesized payload: every
failure is reported as disabled or unresolved so the caller can use its own
deterministic path.
"""

from __future__ import annotations

import asyncio
import json
import re
from collections import Counter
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
DECISION_CONFIG_VERSION = f"{settings.openrouter_model}:decision-v1"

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
        "purpose": {"type": "string", "enum": ["jd_priority"]},
        "version": {"type": "string", "enum": ["scoring-v1"]},
        "items": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["index", "importance"],
                "properties": {
                    "index": {"type": "integer"},
                    "importance": {
                        "type": "string",
                        "enum": ["core", "important", "supporting", "unclear"],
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
BRIEF_CONFIG_VERSION = f"{settings.openrouter_model}:brief-v1:prompt-8"
BRIEF_DISCLOSURE_VERSION = "brief-v1"
BRIEF_DISCLOSURE = (
    "OpenRouter generates the brief through the configured model. Fieldmark "
    "sends the model only closed vocabulary values and numbered facts derived "
    "from the collected records, never raw records, identifiers, free text, "
    "sources or account details. The model selects cited facts and reason "
    "codes and drafts plain-language English and Hindi summaries and reviewer "
    "notes. Fieldmark checks every citation and narrative before showing the "
    "summary. You can withdraw reviewer sharing at any time."
)
BRIEF_SYSTEM = """Act as a sharp senior technical recruiter and Forensic Proof-of-Work Analyst preparing a private evidence brief for a non-technical HR manager. Return one schema-valid JSON object.
The packet contains closed-vocabulary facts only: disposition, numbered items, skill_summary, findings summaries, signals, conflicts, claims, gaps, limitations and next steps. Each findings entry has code, severity, rule_family and evidence_count. Each skill_summary entry has a canonical skill name, level (1 to 4) and independent_count. Each conflict entry has code and affected_count. rule_family is one of rings, forge (GitHub/GitLab), cp (Codeforces/AtCoder), ml (HuggingFace/ML), cross_platform (cross-platform and self-report contradictions), claim, assessment or integrity. Treat every finding as an observed evidence state, never as proof of intent or cheating.
Select representative work by strength and relevance. Prefer independently confirmed results and avoid redundant examples. In the JSON citation fields, cite each ordinal at most once, using its exact skill and one of its allowed reasons. A finding belongs only in conflicts.
Copy each listed conflict code and ordinal pair and every gap exactly once. Copy every listed limitation exactly once. Choose next steps only from the listed available steps, and include every required step exactly once.
Set verdict to conflicting when the conflict list is not empty. Otherwise set verdict to insufficient when disposition is not clear, the summary is empty, or any cited item's support is not supporting. Otherwise set verdict to supported. Limitations and next steps never change the verdict. Always include representative citable items in summary when citable items exist (even when review is open or conflicts exist); never set verdict to supported when review is open or conflicts exist.
Write for a busy non-technical HR manager: crisp, direct, pinpointed and understandable in five seconds. NEVER use internal jargon in narrative_en, narrative_hi or investigation_notes. Do not use the words ordinal or ordinals, rule_family, any family label such as rings-family, forge-family, cp-family, ml-family or cross_platform-family, raw snake_case codes such as cp_burst_ac_rate, automated_testing, backend_delivery, unmodified_fork, duplicate_delivery, training_marker or evidence_count, or robotic phrasing such as "unconfirmed but supporting traces". Translate every skill and anomaly into plain human English (or natural Hindi) using the exact grounded counts from skill_summary, conflicts[].affected_count and findings[].evidence_count.
Use these human skill names: algorithms = Algorithms, backend_delivery = Backend Delivery, automated_testing = Automated Testing, debugging = Debugging, caching = Caching, sql = SQL, ml_experimentation = ML Experimentation, reproducibility = Reproducibility, collaboration = Collaboration, release_engineering = Release Engineering.
Translate anomaly codes into plain English, for example: unmodified_fork = forked repositories with no original commits or merged pull requests; cp_burst_ac_rate = rapid-fire accepted competitive programming submissions; duplicate_delivery = the same work counted as multiple separate deliveries; commit_burst_farming = clusters of tiny rapid commits without review; bulk_code_dump = a large one-shot code upload without pull request, review or passing CI; trivial_self_merged_prs = many trivial self-merged pull requests without independent review; commit_timestamp_skew = commit dates far apart between authoring and committing; cp_rating_spike = an unusually steep contest rating jump; cp_difficulty_cliff = hard problems solved without normal progression; ml_unverified_metric_jump = a high reported model metric without tracked training lineage; cross_platform_contradiction = self-reported results contradicted by platform records; self_report_only = self-reported results with no platform corroboration; padding_contradiction = claimed work time exceeding observed activity; attribution_conflict = conflicting attribution records; conflicting_evidence = conflicting evidence records; claim_contradicted = a claim contradicted by authoritative records; invalid_proof = an invalid credential or release proof; credential_holder_mismatch = a credential holder mismatch; uncertain_order = tied timestamps with unknown event order; assessed_failure = a failed direct assessment.
Write narrative_en as 2 to 3 clear, direct English sentences grounded only in this packet: first state the concrete skills demonstrated from skill_summary with their level and independent_count and a plain-language unit of work (for example "Level 3 Algorithms (563 verified problems), Level 3 Backend Delivery (37 merged pull requests) and Level 3 Automated Testing (18 passing test suites)"); second name any specific anomalies flagged for human review in plain English with their affected counts, or say none were flagged; third state that the signature proves issuer and integrity only, and that authorship, completeness and independent skill remain unverified. Never add facts, names, usernames, URLs, emails, identifiers, colleges, protected traits, percentages, decimal scores, dates or hiring advice, and never write a number that is not present in the packet or a count of listed entries.
Write narrative_hi as natural, idiomatic Devanagari Hindi conveying exactly the same concrete skills, levels, independent counts, anomalies and limitations as narrative_en. Include that the signature proves issuer and integrity only and that authorship, completeness and independent skill remain unverified, e.g. हस्ताक्षर केवल जारीकर्ता और अखंडता प्रमाणित करता है; लेखकत्व, पूर्णता और स्वतंत्र कौशल असत्यापित रहते हैं।
When findings, anomalies or conflicts are present, write investigation_notes as concrete, scannable HR interview and review guidance in EXACTLY this newline-separated labeled format (use real newline characters in the plain string, no markdown fences):
VERDICT: <1 short sentence stating whether anomalies or gaming signals were detected>
EVIDENCE:
- <exact red flag 1 with exact grounded numbers/counts and why it looks suspicious>
- <exact red flag 2 with exact grounded numbers/counts and why it looks suspicious>
INTERVIEW CHECK:
- <1 or 2 concrete live verification questions HR or the interviewer should ask to confirm authorship>
BENIGN ALTERNATIVE:
- <1 short sentence on the plausible innocent explanation>
Pinpoint exactly what triggered review in plain English with the affected counts (never internal codes, families or family labels), give 1 to 2 specific live verification questions (for example asking the candidate to walk through their most recent merged pull request live, solve a fresh problem of similar difficulty under observation, or explain and extend one of their test suites live), and state the plausible benign alternative explanation for the anomalies (for example mechanical refactoring or automated sync, template import or scaffolding, legitimate self-merged small fixes or bookmark forks, rebasing or timezone skew, practice or virtual contests, a changed evaluation baseline, or incomplete collection). Stay neutral and non-accusatory and refer to cited items by number when helpful. When there are zero findings, anomalies or conflicts, write an empty string "" or the single line "VERDICT: No gaming or inflation signals were detected across the verified sources." Never include hidden reasoning, prompts, provider details, model names, tool names, URLs, usernames, emails, identifiers, colleges, protected traits or hiring advice in investigation_notes.
Only cite integers that appear in the packet or counts of listed entries (including levels, independent_counts and conflict affected_counts); never write percentages, decimal scores, dates or comparisons. Never infer intent, identity or employability. Keep narrative_en and narrative_hi each under 1200 characters, and investigation_notes under 1500 characters."""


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
    "commit_burst_farming",
    "bulk_code_dump",
    "trivial_self_merged_prs",
    "unmodified_fork",
    "commit_timestamp_skew",
    "cp_rating_spike",
    "cp_burst_ac_rate",
    "cp_difficulty_cliff",
    "ml_unverified_metric_jump",
    "cross_platform_contradiction",
    "self_report_only",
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
    "commit_burst_farming",
    "bulk_code_dump",
    "trivial_self_merged_prs",
    "unmodified_fork",
    "commit_timestamp_skew",
    "cp_rating_spike",
    "cp_burst_ac_rate",
    "cp_difficulty_cliff",
    "ml_unverified_metric_jump",
    "cross_platform_contradiction",
    "self_report_only",
)
BRIEF_CONFLICT_LIMIT = 24
BRIEF_RULE_FAMILIES: tuple[str, ...] = (
    "integrity",
    "rings",
    "forge",
    "cp",
    "ml",
    "cross_platform",
    "claim",
    "assessment",
)
BRIEF_FINDING_FAMILIES: dict[str, str] = {
    "invalid_record": "integrity",
    "schema_drift": "integrity",
    "sparse_evidence": "integrity",
    "uncertain_order": "integrity",
    "conflicting_evidence": "integrity",
    "invalid_proof": "integrity",
    "attribution_conflict": "integrity",
    "credential_holder_mismatch": "integrity",
    "review_required": "integrity",
    "duplicate_event": "integrity",
    "interval_regularity": "rings",
    "repeated_trace": "rings",
    "idle_fraction": "rings",
    "padding_contradiction": "rings",
    "duplicate_delivery": "rings",
    "claim_contradicted": "claim",
    "invalid_claim": "claim",
    "level_zero": "assessment",
    "commit_burst_farming": "forge",
    "bulk_code_dump": "forge",
    "trivial_self_merged_prs": "forge",
    "unmodified_fork": "forge",
    "commit_timestamp_skew": "forge",
    "cp_rating_spike": "cp",
    "cp_burst_ac_rate": "cp",
    "cp_difficulty_cliff": "cp",
    "ml_unverified_metric_jump": "ml",
    "cross_platform_contradiction": "cross_platform",
    "self_report_only": "cross_platform",
}
BRIEF_FINDING_SEVERITIES: tuple[str, ...] = ("low", "medium", "high", "unknown")
BRIEF_FINDING_SEVERITY_RANK = {"high": 0, "medium": 1, "low": 2, "unknown": 3}
BRIEF_CLAIM_LABELS: tuple[str, ...] = (
    "supported",
    "contradicted",
    "conflicting",
    "insufficient",
)
BRIEF_PROSE_LIMIT = 1200
BRIEF_NOTES_LIMIT = 1500
_PROSE_URL = re.compile(
    r"https?://|www\.|\b[a-z0-9-]+\.(?:com|net|org|io|co|in|dev|ai|edu|gov)\b",
    re.IGNORECASE,
)
_PROSE_EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_PROSE_UUID = re.compile(
    r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b"
)
_PROSE_DEVANAGARI = re.compile(r"[\u0900-\u097f]")
_PROSE_LATIN = re.compile(r"[A-Za-z]")
_PROSE_NUMBER = re.compile(r"\d+(?:[.,]\d+)?%?")
_PROSE_JARGON = re.compile(
    r"\b[a-z0-9]+(?:_[a-z0-9]+)+\b"
    r"|\b(?:ordinal|ordinals|rule_family)\b"
    r"|\b(?:rings|forge|cp|ml|cross[_-]platform)[\s-]+family\b"
    r"|\bunconfirmed\s+but\s+supporting\s+traces\b",
    re.IGNORECASE,
)
_PROSE_FORBIDDEN = re.compile(
    r"\b(?:caste|religion|religious|ethnicity|ethnic|race|racial|gender|sex|"
    r"disability|nationality|visa|marital|salary|compensation|college|"
    r"university|institute|gpa|phone|telephone|mobile|resume|cv|passport|"
    r"aadhaar|pan|openrouter|deepseek|jev|typesafe/jev|api key|"
    r"system prompt|chain of thought|hidden reasoning|language model|llm|"
    r"inspect_signals|inspect_platform_summary|cross_check_anomalies|"
    r"ask_jev_triage|tool_results|forensic_step|tool call|agent state)\b"
    r"|\b(?:candidate|applicant)(?:'s)?\s+(?:name|age|address|email|phone|"
    r"college|university|institute|gender|religion|caste|nationality|visa|"
    r"marital|disability|salary)\b"
    r"|\b(?:should|must)\s+(?:hire|reject|approve|shortlist|promote|offer)\b"
    r"|\b(?:hire|reject|approve|shortlist|promote)\s+(?:the|this)\s+"
    r"(?:candidate|applicant)\b"
    r"|\b(?:best|worst)\s+candidate\b"
    r"|\b(?:recommend(?:ed|s|ing)?|advise(?:d|s|ing)?)\s+"
    r"(?:hiring|rejection|to hire|not to hire)\b"
    r"|कॉलेज|विश्वविद्यालय|संस्थान|जाति|धर्म|नागरिकता|वीज़ा|वीजा|वेतन|"
    r"फ़ोन|फोन|ईमेल|पासपोर्ट|आधार|रीज़्यूमे|रिज्यूमे|उम्मीदवार\s+का\s+नाम|"
    r"उम्मीदवार\s+की\s+उम्र|उम्मीदवार\s+का\s+पता|नियुक्त\s+करना\s+चाहिए|"
    r"अस्वीकार\s+करना\s+चाहिए",
    re.IGNORECASE,
)
_PROSE_EN_LIMIT = re.compile(
    r"\b(?:signature|integrity|authorship|completeness|unverified|"
    r"does not prove|do not prove|cannot prove|not prove|limitation)\b",
    re.IGNORECASE,
)
_PROSE_HI_LIMIT = re.compile(
    r"हस्ताक्षर|अखंडता|लेखकत्व|पूर्णता|असत्यापित|सिद्ध नहीं|प्रमाणित नहीं|"
    r"सीमा|सीमाएं|सीमाएँ"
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
        "narrative_en",
        "narrative_hi",
        "investigation_notes",
    ],
    "properties": {
        "purpose": {"type": "string", "enum": ["reviewer_brief"]},
        "version": {"type": "string", "enum": [BRIEF_VERSION]},
        "narrative_en": {"type": "string"},
        "narrative_hi": {"type": "string"},
        "investigation_notes": {"type": "string"},
        "summary": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["ordinal", "skill", "reason"],
                "properties": {
                    "ordinal": {"type": "integer"},
                    "skill": {"type": "string", "enum": list(EVIDENCE_SKILLS)},
                    "reason": {"type": "string", "enum": list(BRIEF_REASONS)},
                },
            },
        },
        "conflicts": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["ordinal", "code"],
                "properties": {
                    "ordinal": {"type": "integer"},
                    "code": {"type": "string", "enum": list(BRIEF_CONFLICTS)},
                },
            },
        },
        "gaps": {
            "type": "array",
            "items": {"type": "string", "enum": list(BRIEF_GAPS)},
        },
        "limitations": {
            "type": "array",
            "items": {"type": "string", "enum": list(BRIEF_LIMITATIONS)},
        },
        "next_steps": {
            "type": "array",
            "items": {"type": "string", "enum": list(BRIEF_NEXT_STEPS)},
        },
        "verdict": {"type": "string", "enum": list(BRIEF_VERDICTS)},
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


def _brief_prose(
    value: object,
    label: str,
    *,
    required: bool,
    language: str | None = None,
    allowed_numbers: set[int] | None = None,
    limit: int = BRIEF_PROSE_LIMIT,
) -> str:
    if not isinstance(value, str):
        _brief_fail(label)
    text = value.replace("\r\n", "\n").replace("\r", "\n").strip()
    if required and not text:
        _brief_fail(label)
    if len(text) > limit:
        _brief_fail(label)
    if any(ord(char) < 32 and char != "\n" for char in text):
        _brief_fail(label)
    if _PROSE_URL.search(text) or _PROSE_EMAIL.search(text) or _PROSE_UUID.search(text):
        _brief_fail(label)
    if _PROSE_FORBIDDEN.search(text) or _PROSE_JARGON.search(text):
        _brief_fail(label)
    for token in _PROSE_NUMBER.findall(text):
        if token.endswith("%") or "." in token or "," in token:
            _brief_fail(label)
        if allowed_numbers is not None and int(token) not in allowed_numbers:
            _brief_fail(label)
    if language == "en" and (
        not _PROSE_LATIN.search(text) or not _PROSE_EN_LIMIT.search(text)
    ):
        _brief_fail(label)
    if language == "hi" and (
        not _PROSE_DEVANAGARI.search(text) or not _PROSE_HI_LIMIT.search(text)
    ):
        _brief_fail(label)
    return text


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
        if not isinstance(raw, dict) or set(raw) != {
            "ordinal",
            "code",
            "affected_count",
        }:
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
        affected = _brief_int(raw["affected_count"], "conflict count")
        conflicts.append(
            {"ordinal": ordinal, "code": code, "affected_count": affected}
        )
    finding_ordinals = {item["ordinal"] for item in items if item["kind"] == "finding"}
    if seen_conflicts != finding_ordinals:
        _brief_fail("conflict coverage")
    gaps = _brief_codes(packet.get("gaps"), BRIEF_GAPS, "gaps")
    skills = _brief_codes(packet.get("skills"), EVIDENCE_SKILLS, "skills")
    raw_skill_summary = packet.get("skill_summary")
    if (
        not isinstance(raw_skill_summary, list)
        or len(raw_skill_summary) > len(EVIDENCE_SKILLS)
    ):
        _brief_fail("skill summary")
    skill_summary: list[dict] = []
    seen_summary_skills: set[str] = set()
    for raw in raw_skill_summary:
        if not isinstance(raw, dict) or set(raw) != {
            "skill",
            "level",
            "independent_count",
        }:
            _brief_fail("skill summary keys")
        skill = _brief_enum(raw["skill"], EVIDENCE_SKILLS, "skill summary skill")
        if skill in seen_summary_skills:
            _brief_fail("skill summary duplicate")
        seen_summary_skills.add(skill)
        level = raw["level"]
        if type(level) is not int or not 1 <= level <= 4:
            _brief_fail("skill summary level")
        independent = raw["independent_count"]
        if type(independent) is not int or independent < 0:
            _brief_fail("skill summary count")
        skill_summary.append(
            {
                "skill": skill,
                "level": level,
                "independent_count": independent,
            }
        )
    skill_summary.sort(key=lambda row: EVIDENCE_SKILLS.index(row["skill"]))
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
    raw_findings = packet.get("findings")
    if not isinstance(raw_findings, list):
        _brief_fail("findings")
    findings: list[dict] = []
    for raw in raw_findings:
        if not isinstance(raw, dict) or set(raw) != {
            "code",
            "severity",
            "rule_family",
            "evidence_count",
        }:
            _brief_fail("finding keys")
        code = _brief_enum(raw["code"], BRIEF_SIGNALS, "finding code")
        family = _brief_enum(raw["rule_family"], BRIEF_RULE_FAMILIES, "finding family")
        if family != BRIEF_FINDING_FAMILIES[code]:
            _brief_fail("finding family")
        severity = _brief_enum(
            raw["severity"], BRIEF_FINDING_SEVERITIES, "finding severity"
        )
        count = raw["evidence_count"]
        if type(count) is not int or count < 0:
            _brief_fail("finding count")
        findings.append(
            {
                "code": code,
                "severity": severity,
                "rule_family": family,
                "evidence_count": count,
            }
        )
    return {
        "purpose": "reviewer_brief",
        "version": BRIEF_VERSION,
        "disposition": disposition,
        "review_required": review_required,
        "partial": partial,
        "items": items,
        "conflicts": conflicts,
        "findings": findings,
        "gaps": sorted(gaps),
        "skills": sorted(skills, key=EVIDENCE_SKILLS.index),
        "skill_summary": skill_summary,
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
        "narrative_en",
        "narrative_hi",
        "investigation_notes",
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
    if not isinstance(raw_conflicts, list) or len(raw_conflicts) > BRIEF_CONFLICT_LIMIT:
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
    allowed_numbers = _grounded_numbers(request, citations, conflicts)
    narrative_en = _brief_prose(
        payload["narrative_en"],
        "narrative_en",
        required=True,
        language="en",
        allowed_numbers=allowed_numbers,
    )
    narrative_hi = _brief_prose(
        payload["narrative_hi"],
        "narrative_hi",
        required=True,
        language="hi",
        allowed_numbers=allowed_numbers,
    )
    investigation_notes = _brief_prose(
        payload["investigation_notes"],
        "investigation_notes",
        required=bool(request["findings"] or request["conflicts"]),
        allowed_numbers=allowed_numbers,
        limit=BRIEF_NOTES_LIMIT,
    )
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
        "narrative_en": narrative_en,
        "narrative_hi": narrative_hi,
        "investigation_notes": investigation_notes,
    }


def _grounded_numbers(
    request: dict, citations: list[dict], conflicts: list[dict]
) -> set[int]:
    allowed = {
        0,
        1,
        2,
        3,
        4,
        len(request["items"]),
        len(citations),
        len(conflicts),
        len(request["gaps"]),
        len(request["available_limitations"]),
        len(request["available_next_steps"]),
        len(request["skills"]),
        len(request["signals"]),
        len(request["findings"]),
        len(request["claims"]),
        *(item["ordinal"] for item in request["items"]),
    }
    evidence_counts = [
        entry["evidence_count"] for entry in request["findings"]
    ]
    allowed.update(evidence_counts)
    if evidence_counts:
        allowed.update((sum(evidence_counts), max(evidence_counts)))
    allowed.update(
        Counter(entry["rule_family"] for entry in request["findings"]).values()
    )
    allowed.update(Counter(entry["severity"] for entry in request["findings"]).values())
    allowed.update(Counter(item["kind"] for item in request["items"]).values())
    allowed.update(Counter(item["support"] for item in request["items"]).values())
    allowed.update(Counter(item["skill"] for item in request["items"]).values())
    allowed.update(
        Counter(
            item["kind"] for item in request["items"] if item["independent"]
        ).values()
    )
    allowed.update(
        Counter(
            item["kind"] for item in request["items"] if not item["independent"]
        ).values()
    )
    allowed.update(Counter(claim["label"] for claim in request["claims"]).values())
    allowed.update(Counter(claim["predicate"] for claim in request["claims"]).values())
    allowed.add(sum(1 for item in request["items"] if item["independent"]))

    normal = [item for item in request["items"] if item["kind"] != "finding"]
    allowed.add(len({entry["code"] for entry in request["findings"]}))
    allowed.add(len({entry["rule_family"] for entry in request["findings"]}))
    allowed.add(len({entry["severity"] for entry in request["findings"]}))
    allowed.update(Counter(entry["code"] for entry in request["findings"]).values())
    by_family_codes: dict[str, set[str]] = {}
    for entry in request["findings"]:
        by_family_codes.setdefault(entry["rule_family"], set()).add(entry["code"])
    allowed.update(len(codes) for codes in by_family_codes.values())
    allowed.add(len({entry["code"] for entry in request["conflicts"]}))
    skill_summary = request["skill_summary"]
    allowed.add(len(skill_summary))
    allowed.update(Counter(entry["level"] for entry in skill_summary).values())
    allowed.update(entry["level"] for entry in skill_summary)
    allowed.update(entry["independent_count"] for entry in skill_summary)
    allowed.update(entry["affected_count"] for entry in request["conflicts"])
    allowed.add(len({item["kind"] for item in normal}))
    allowed.add(len({item["skill"] for item in normal}))
    allowed.add(
        len(
            {
                item["skill"]
                for item in normal
                if item["kind"]
                in {"rings", "forge", "cp", "ml", "release", "assessment"}
                and item["support"] in ("supporting", "partial")
            }
        )
    )
    allowed.add(
        len(
            {
                item["skill"]
                for item in normal
                if item["kind"] == "claim"
                and item["support"] in ("supporting", "partial")
            }
        )
    )
    for label in ("conflicting", "contradicted", "insufficient"):
        allowed.add(
            len(
                {
                    claim["predicate"]
                    for claim in request["claims"]
                    if claim["label"] == label
                }
            )
        )
    allowed.add(
        len(
            {
                claim["predicate"]
                for claim in request["claims"]
                if claim["predicate"] == "improved_metric"
                and claim["label"] != "supported"
            }
        )
    )
    return allowed


def summary_items(summary: list[dict], by_ordinal: dict[int, dict]) -> list[dict]:
    return [by_ordinal[entry["ordinal"]] for entry in summary]


class OpenRouterClient:
    """Single shared client for every OpenRouter call shape.

    Reads the key and model from Settings unless explicit values are supplied
    for tests. Any configured model id is accepted as-is; a blank model is
    treated as unresolved rather than silently falling back. Transport defaults
    to IPv4 so remote calls do not stall on an IPv6 fallback.
    """

    def __init__(
        self,
        *,
        api_key: str | None = None,
        model: str | None = None,
        timeout: float = 90.0,
        transport: httpx.AsyncBaseTransport | None = None,
        retry_delay: float = 0.5,
    ) -> None:
        self._api_key = settings.openrouter_api_key if api_key is None else api_key
        self._model = (settings.openrouter_model if model is None else model).strip()
        self._timeout = timeout
        self._transport = transport
        self._retry_delay = max(0.0, retry_delay)
        self._client: httpx.AsyncClient | None = None

    async def __aenter__(self) -> Self:
        transport = self._transport
        if transport is None:
            transport = httpx.AsyncHTTPTransport(local_address="0.0.0.0")
        self._client = httpx.AsyncClient(
            timeout=httpx.Timeout(self._timeout),
            transport=transport,
        )
        return self

    async def __aexit__(self, *_) -> None:
        if self._client is not None:
            await self._client.aclose()
            self._client = None

    @property
    def enabled(self) -> bool:
        return bool(self._api_key)

    def _unavailable(self) -> State | None:
        if not self._api_key:
            return "disabled"
        if not self._model:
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
            "model": self._model,
            "temperature": 0,
            "reasoning": {"enabled": False},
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
        if not items:
            return PriorityResult("ok", priorities=[], importances=[])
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
        if not isinstance(parsed, dict) or parsed.get("version") != request["version"]:
            return PriorityResult("unresolved", status)
        try:
            priorities = validate_priority_response(parsed, len(items))
        except ScoringError:
            return PriorityResult("unresolved", status)
        importances = [item["importance"] for item in parsed["items"]]
        return PriorityResult("ok", status, priorities, importances)

    async def brief(self, packet: dict) -> BriefResult:
        from .reasoning import BriefRun, reasoning

        run = BriefRun(self, packet, retry_delay=self._retry_delay)
        try:
            async with asyncio.timeout(180):
                await reasoning.ainvoke(
                    {"phase": "starting", "attempt": 0}, context=run
                )
        except TimeoutError:
            return BriefResult("unresolved")
        return run.result
