"""Cited reviewer briefs: closed packet, strict validation, no fabricated output.

The model transport is faked; no network request is made. The tests also cover
the packet builder and the database-independent route guards.
"""

from __future__ import annotations

import asyncio
import copy
import json

import httpx
import pytest
from pydantic import ValidationError

from app.inference.brief import (
    CONFLICT_FINDINGS,
    MAX_CONFLICT_ITEMS,
    Brief,
    SummaryConsent,
    build_packet,
)
from app.inference.client import (
    BRIEF_CONFLICT_LIMIT,
    BRIEF_CONFLICTS,
    BRIEF_FINDING_FAMILIES,
    BRIEF_SIGNALS,
    BRIEF_SYSTEM,
    BRIEF_VERSION,
    MODEL_ID,
    OUTCOMES,
    SIGNALS,
    SKILLS,
    DecisionResult,
    OpenRouterClient,
    brief_request,
    validate_brief_response,
)
from app.inference.reasoning import MAX_TOOL_STEPS, BriefRun, reasoning


def _unit(**overrides):
    unit = {
        "id": "unit:debugging:1",
        "skill": "debugging",
        "family": "task-1",
        "kind": "rings",
        "evidence_ids": ["o1"],
        "action": True,
        "result": True,
        "independent": False,
        "independent_kind": None,
        "note": "raw note that must never leave the server",
    }
    unit.update(overrides)
    return unit


def _report(**overrides):
    report = {
        "disposition": "clear",
        "state": "ready",
        "skills": {},
        "findings": [],
        "claims": [],
        "units": [_unit()],
        "gaps": [],
        "review": {"required": False, "cases": []},
    }
    report.update(overrides)
    return report


def _packet(report=None, *, evidence_ids=None, batch_state="complete"):
    return build_packet(
        report if report is not None else _report(),
        batch_state=batch_state,
        evidence_ids={"o1"} if evidence_ids is None else evidence_ids,
    )


_SKILL_LABELS = {
    "debugging": "Debugging",
    "automated_testing": "Automated Testing",
    "backend_delivery": "Backend Delivery",
    "caching": "Caching",
    "sql": "SQL",
    "algorithms": "Algorithms",
    "ml_experimentation": "ML Experimentation",
    "reproducibility": "Reproducibility",
    "collaboration": "Collaboration",
    "release_engineering": "Release Engineering",
}


def _reason_for(item):
    if item["support"] == "partial":
        return "partial_evidence"
    if item["kind"] == "rings" and item["skill"] == "debugging":
        return "recovered_failure_observed"
    if item["kind"] == "forge" and item["skill"] == "backend_delivery":
        return "change_merged"
    if item["kind"] == "forge" and item["skill"] == "automated_testing":
        return "tests_passed"
    if item["kind"] == "forge" and item["skill"] == "collaboration":
        return "review_contributed"
    if item["kind"] == "cp" and item["skill"] == "algorithms":
        return "problem_accepted"
    if item["kind"] == "ml" and item["skill"] == "ml_experimentation":
        return "experiment_linked"
    raise AssertionError(f"no test reason for {item}")


def _response_for(packet, *, verdict=None):
    by_ordinal = {item["ordinal"]: item for item in packet["items"]}
    summary = []
    for item in packet["items"]:
        if item["kind"] != "finding" and item["support"] in ("supporting", "partial"):
            summary.append(
                {
                    "ordinal": item["ordinal"],
                    "skill": item["skill"],
                    "reason": _reason_for(item),
                }
            )
            break
    conflicts = [
        {"ordinal": entry["ordinal"], "code": entry["code"]}
        for entry in packet["conflicts"]
    ]
    if verdict is None:
        if conflicts:
            verdict = "conflicting"
        elif packet["disposition"] != "clear" or not summary:
            verdict = "insufficient"
        elif any(
            by_ordinal[entry["ordinal"]]["support"] != "supporting" for entry in summary
        ):
            verdict = "insufficient"
        else:
            verdict = "supported"
    if summary:
        item = by_ordinal[summary[0]["ordinal"]]
        label = _SKILL_LABELS.get(item["skill"], item["skill"])
        narrative_en = (
            f"One cited {item['kind']} item supports the {label} "
            f"finding at {item['support']} support. The signature proves issuer "
            "and integrity only; authorship, completeness and independent skill "
            "remain unverified."
        )
        narrative_hi = (
            f"एक उद्धृत {item['kind']} प्रमाण {label} निष्कर्ष का समर्थन करता है। "
            "हस्ताक्षर केवल जारीकर्ता और अखंडता प्रमाणित करता है; लेखकत्व, "
            "पूर्णता और स्वतंत्र कौशल असत्यापित रहते हैं।"
        )
    else:
        narrative_en = (
            "No cited evidence item supports a demonstrated skill in this packet. "
            "The signature proves issuer and integrity only; authorship, "
            "completeness and independent skill remain unverified."
        )
        narrative_hi = (
            "इस पैकेट में कोई उद्धृत प्रमाण प्रदर्शित कौशल का समर्थन नहीं करता। "
            "हस्ताक्षर केवल जारीकर्ता और अखंडता प्रमाणित करता है; लेखकत्व, "
            "पूर्णता और स्वतंत्र कौशल असत्यापित रहते हैं।"
        )
    investigation_notes = (
        "The listed anomaly needs human judgment before relying on this item."
        if conflicts
        else ""
    )
    return {
        "purpose": "reviewer_brief",
        "version": BRIEF_VERSION,
        "summary": summary,
        "conflicts": conflicts,
        "gaps": list(packet["gaps"]),
        "limitations": list(packet["available_limitations"]),
        "next_steps": list(packet["required_next_steps"]),
        "verdict": verdict,
        "narrative_en": narrative_en,
        "narrative_hi": narrative_hi,
        "investigation_notes": investigation_notes,
    }


def _client(handler, **kwargs):
    return OpenRouterClient(
        api_key=kwargs.pop("api_key", "test-key"),
        model=kwargs.pop("model", MODEL_ID),
        transport=httpx.MockTransport(handler),
        retry_delay=kwargs.pop("retry_delay", 0),
        **kwargs,
    )


def _completion(payload):
    return {
        "choices": [{"message": {"content": json.dumps(payload)}}],
    }


def _run_brief_graph(handler, packet, *, jev_client=None):
    async def scenario():
        async with _client(handler) as client:
            run = BriefRun(
                client, packet, retry_delay=0, jev_client=jev_client
            )
            state = await reasoning.ainvoke(
                {"phase": "starting", "attempt": 0}, context=run
            )
            return state, run

    return asyncio.run(scenario())


class _FakeJev:
    def __init__(self, result):
        self.result = result
        self.calls = []

    async def decide(self, skill, signal, outcome):
        self.calls.append((skill, signal, outcome))
        if isinstance(self.result, Exception):
            raise self.result
        return self.result


def test_client_sends_only_the_closed_packet_and_returns_validated_citations():
    packet = _packet()
    expected = _response_for(packet)
    captured = {}

    def handler(request):
        captured["body"] = json.loads(request.content)
        return httpx.Response(200, json=_completion(expected))

    async def scenario():
        async with _client(handler) as client:
            return await client.brief(packet)

    result = asyncio.run(scenario())

    assert result.state == "ok"
    assert result.http_status == 200
    assert result.output["verdict"] == "supported"
    assert result.output["narrative_en"].startswith("One cited rings item")
    assert result.output["narrative_hi"]
    assert "\u0900" <= result.output["narrative_hi"][0] <= "\u097f"
    assert result.output["investigation_notes"] == ""
    assert result.output["citations"] == [
        {
            "ordinal": 1,
            "kind": "rings",
            "skill": "debugging",
            "action": "observed",
            "result": "confirmed",
            "independent": False,
            "support": "supporting",
            "conflict": None,
        }
    ]
    body = captured["body"]
    assert body["model"] == MODEL_ID
    assert body["temperature"] == 0
    assert body["messages"][0]["content"] == BRIEF_SYSTEM
    assert body["response_format"]["json_schema"]["name"] == "reviewer_brief"
    assert body["response_format"]["json_schema"]["strict"] is True
    sent = json.loads(body["messages"][1]["content"])
    assert sent == brief_request(packet)
    assert sent["available_limitations"] == packet["available_limitations"]
    assert sent["required_next_steps"] == packet["required_next_steps"]
    assert sent["available_next_steps"] == packet["available_next_steps"]
    assert "limitations" not in sent
    assert sent["signals"] == []
    assert sent["claims"] == []
    raw = json.dumps(sent, sort_keys=True)
    assert "o1" not in raw
    assert "unit:" not in raw
    assert "raw note" not in raw
    assert "task-1" not in raw


def _conflict_packet():
    report = _report(
        disposition="flagged",
        units=[
            _unit(
                id="unit:backend_delivery:1",
                skill="backend_delivery",
                kind="forge",
                independent=True,
            )
        ],
        findings=[
            {
                "code": "duplicate_delivery",
                "evidence_ids": ["o1"],
                "severity": "high",
                "reason": "same work delivered twice",
                "uncertainty": "low",
                "alternative": "unknown",
            }
        ],
        review={
            "required": True,
            "cases": [
                {
                    "code": "duplicate_delivery",
                    "evidence_ids": ["o1"],
                    "severity": "high",
                    "reason": "same work delivered twice",
                }
            ],
        },
    )
    return _packet(report)


def test_client_rejects_invented_ordinals_reasons_free_text_and_unsafe_verdicts():
    packet = _conflict_packet()
    valid = _response_for(packet)
    assert valid["verdict"] == "conflicting"

    def mutate(path, value):
        payload = copy.deepcopy(valid)
        target = payload
        for key in path[:-1]:
            target = target[key]
        target[path[-1]] = value
        return payload

    mutations = [
        mutate(["summary", 0, "ordinal"], 99),
        mutate(["summary", 0, "reason"], "made_up"),
        mutate(["summary", 0, "skill"], "sql"),
        mutate(["summary", 0, "note"], "free text"),
        mutate(["verdict"], "supported"),
        mutate(["gaps"], ["made_up"]),
        mutate(["limitations"], []),
        mutate(["next_steps"], ["none"]),
        mutate(["conflicts"], []),
    ]
    extra = copy.deepcopy(valid)
    extra["note"] = "free text"
    mutations.append(extra)

    for payload in mutations:

        def handler(_, payload=payload):
            return httpx.Response(200, json=_completion(payload))

        async def scenario():
            async with _client(handler) as client:
                return await client.brief(packet)

        assert asyncio.run(scenario()).state == "unresolved", payload


def test_client_rejects_omitted_gaps_and_limitations():
    report = _report(
        gaps=[{"code": "timeout", "reason": "provider timed out"}],
        units=[_unit(independent=True)],
    )
    packet = _packet(report)
    valid = _response_for(packet)
    assert valid["gaps"] == ["timeout"]
    assert "gaps_present" in valid["limitations"]

    omitted_gap = copy.deepcopy(valid)
    omitted_gap["gaps"] = []
    omitted_limitation = copy.deepcopy(valid)
    omitted_limitation["limitations"] = []

    for payload in (omitted_gap, omitted_limitation):

        def handler(_, payload=payload):
            return httpx.Response(200, json=_completion(payload))

        async def scenario():
            async with _client(handler) as client:
                return await client.brief(packet)

        assert asyncio.run(scenario()).state == "unresolved", payload


def test_client_reports_disabled_and_unresolved_without_a_substitute():
    packet = _packet()
    calls = []

    def handler(_):
        calls.append(1)
        return httpx.Response(200, json=_completion(_response_for(packet)))

    async def disabled():
        async with _client(handler, api_key="") as client:
            return await client.brief(packet)

    assert asyncio.run(disabled()).state == "disabled"
    assert calls == []

    def failure(_):
        return httpx.Response(503, json={"error": "upstream"})

    def markdown(_):
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": "```json\n{}\n```"}}]},
        )

    async def failed():
        async with _client(failure) as client:
            return await client.brief(packet)

    async def malformed():
        async with _client(markdown) as client:
            return await client.brief(packet)

    assert asyncio.run(failed()).state == "unresolved"
    assert asyncio.run(malformed()).state == "unresolved"


def test_brief_uses_configured_openrouter_model_without_fallback():
    packet = _packet()
    captured = {}
    configured = "deepseek/deepseek-v4.1-flash-1214"

    def handler(request):
        captured["body"] = json.loads(request.content)
        return httpx.Response(200, json=_completion(_response_for(packet)))

    async def scenario():
        async with _client(handler, model=configured) as client:
            return await client.brief(packet)

    result = asyncio.run(scenario())
    assert result.state == "ok"
    assert captured["body"]["model"] == configured
    assert result.output["narrative_hi"]


def test_brief_rejects_invalid_narratives_and_investigation_notes():
    packet = _packet()
    valid = _response_for(packet)
    assert valid["investigation_notes"] == ""
    assert validate_brief_response(valid, packet)["investigation_notes"] == ""

    def mutate(key, value):
        payload = copy.deepcopy(valid)
        payload[key] = value
        return payload

    invalid = [
        {key: value for key, value in valid.items() if key != "narrative_en"},
        mutate("narrative_en", ""),
        mutate("narrative_en", "   "),
        mutate("narrative_hi", ""),
        mutate("narrative_en", 3),
        mutate("narrative_hi", ["not", "text"]),
        mutate("investigation_notes", None),
        mutate("narrative_en", "x" * 1201),
        mutate("narrative_hi", "क" * 1201),
        mutate("narrative_en", "Evidence at https://example.com/profile is valid."),
        mutate("narrative_hi", "Contact candidate@example.com for proof."),
        mutate("investigation_notes", "Review analysis 123e4567-e89b-12d3-a456-426614174000."),
        mutate("narrative_en", "Evidence\x00 hidden"),
    ]
    for payload in invalid:
        with pytest.raises(ValueError):
            validate_brief_response(payload, packet)

    notes = mutate(
        "investigation_notes",
        "  Item 1 rests on self-reported evidence; a human should confirm scope.  ",
    )
    validated = validate_brief_response(notes, packet)
    assert validated["investigation_notes"].startswith("Item 1 rests")
    assert validated["investigation_notes"].endswith("scope.")

    calls = []

    def handler(_, payload=invalid[1]):
        calls.append(1)
        return httpx.Response(200, json=_completion(payload))

    async def scenario():
        async with _client(handler) as client:
            return await client.brief(packet)

    assert asyncio.run(scenario()).state == "unresolved"
    assert len(calls) == 3


def test_packet_uses_only_actual_evidence_and_marks_conflicts():
    report = _report(
        disposition="review",
        units=[
            _unit(),
            _unit(
                id="unit:sql:ghost",
                skill="sql",
                kind="assessment",
                evidence_ids=["ghost"],
            ),
        ],
        findings=[
            {
                "code": "level_zero",
                "evidence_ids": ["o1"],
                "severity": "high",
                "reason": "assessment failed",
                "uncertainty": "low",
                "alternative": "unknown",
            },
            {
                "code": "duplicate_delivery",
                "evidence_ids": ["ghost"],
                "severity": "high",
                "reason": "duplicate",
                "uncertainty": "low",
                "alternative": "unknown",
            },
        ],
        gaps=[{"code": "timeout", "reason": "provider timed out"}],
        claims=[
            {
                "predicate": "improved_metric",
                "label": "insufficient",
                "reason": "no comparable baseline",
                "evidence_ids": ["o1"],
            }
        ],
        review={
            "required": True,
            "cases": [
                {
                    "code": "level_zero",
                    "evidence_ids": ["o1"],
                    "severity": "high",
                    "reason": "assessment failed",
                }
            ],
        },
    )
    packet = _packet(report)

    assert [item["ordinal"] for item in packet["items"]] == [1, 2]
    assert packet["items"][0]["skill"] == "debugging"
    assert packet["items"][0]["support"] == "contradicting"
    assert packet["items"][1]["kind"] == "finding"
    assert packet["items"][1]["conflict"] == "assessed_failure"
    assert packet["items"][1]["support"] == "contradicting"
    assert packet["conflicts"] == [
        {"ordinal": 2, "code": "assessed_failure", "affected_count": 1}
    ]
    assert "timeout" in packet["gaps"]
    assert "insufficient_evidence" in packet["gaps"]
    assert packet["signals"] == ["duplicate_delivery", "level_zero"]
    assert packet["claims"] == [
        {"predicate": "improved_metric", "label": "insufficient"}
    ]
    assert "conflicts_present" in packet["available_limitations"]
    assert "gaps_present" in packet["available_limitations"]
    assert "review_open" in packet["available_limitations"]
    assert "insufficient_claim" in packet["available_limitations"]
    assert "resolve_conflict" in packet["required_next_steps"]
    assert "request_additional_source" in packet["required_next_steps"]
    assert "await_reviewer" in packet["required_next_steps"]
    assert "review_assessed_failure" in packet["required_next_steps"]
    assert "provide_comparable_baseline" in packet["required_next_steps"]

    request = brief_request(packet)
    assert request["signals"] == ["duplicate_delivery", "level_zero"]
    assert request["claims"] == [
        {"predicate": "improved_metric", "label": "insufficient"}
    ]
    raw = json.dumps(request, sort_keys=True)
    for forbidden in ("ghost", "evidence_ids", "unit_id", "note", "analysis_id"):
        assert forbidden not in raw


def test_packet_has_no_units_or_evidence_support_and_reports_insufficient():
    packet = _packet(_report(units=[], findings=[], gaps=[]), evidence_ids={"o1"})

    assert packet["items"] == []
    assert packet["disposition"] == "insufficient"
    assert "insufficient_evidence" in packet["gaps"]
    assert "sparse_evidence" in packet["available_limitations"]
    assert "request_additional_source" in packet["required_next_steps"]
    response = _response_for(packet)
    assert response["summary"] == []
    assert response["verdict"] == "insufficient"
    assert validate_brief_response(response, packet)["verdict"] == "insufficient"


def test_validation_never_turns_conflict_or_partial_evidence_into_support():
    conflict_packet = _conflict_packet()
    conflict_response = _response_for(conflict_packet)
    validate_brief_response(conflict_response, conflict_packet)
    conflict_response["verdict"] = "supported"
    with pytest.raises(ValueError):
        validate_brief_response(conflict_response, conflict_packet)

    partial_report = _report(
        units=[_unit(result=False, independent=True)],
    )
    partial_packet = _packet(partial_report)
    partial_response = _response_for(partial_packet)
    assert partial_response["verdict"] == "insufficient"
    validate_brief_response(partial_response, partial_packet)
    partial_response["verdict"] = "supported"
    with pytest.raises(ValueError):
        validate_brief_response(partial_response, partial_packet)

    review_report = _report(
        disposition="review",
        units=[_unit(independent=True)],
        review={
            "required": True,
            "cases": [
                {
                    "code": "review_required",
                    "evidence_ids": ["o1"],
                    "severity": "medium",
                    "reason": "human review",
                }
            ],
        },
    )
    review_packet = _packet(review_report)
    review_response = _response_for(review_packet)
    assert review_response["verdict"] == "insufficient"
    validate_brief_response(review_response, review_packet)
    review_response["verdict"] = "supported"
    with pytest.raises(ValueError):
        validate_brief_response(review_response, review_packet)


def test_consent_is_explicit_and_brief_cascades_with_analysis():
    with pytest.raises(ValidationError):
        SummaryConsent(consent=False, disclosure_version=BRIEF_VERSION)
    with pytest.raises(ValidationError):
        SummaryConsent(consent=True, disclosure_version=BRIEF_VERSION, extra="x")
    body = SummaryConsent(
        consent=True, disclosure_version=BRIEF_VERSION, share_reviewer=True
    )
    assert body.share_reviewer is True

    foreign_keys = list(Brief.__table__.c.analysis_id.foreign_keys)
    assert len(foreign_keys) == 1
    assert foreign_keys[0].ondelete == "CASCADE"
    assert Brief.__table__.c.analysis_id.unique is True


def test_retry_reuses_validated_facts_and_discards_rejected_content():
    from app.inference.reasoning import BriefRun

    packet = _packet()
    calls = []
    assert BriefRun(_client(lambda _: httpx.Response(200)), packet).retry_delay == 0.5

    def handler(request):
        calls.append(json.loads(request.content)["messages"])
        payload = _response_for(packet)
        if len(calls) == 1:
            payload["summary"][0]["reason"] = "discard-this-content"
        return httpx.Response(200, json=_completion(payload))

    async def scenario():
        async with _client(handler) as client:
            return await client.brief(packet)

    assert asyncio.run(scenario()).state == "ok"
    assert len(calls) == 2
    assert calls[0][1] == calls[1][1]
    assert "discard-this-content" not in json.dumps(calls[1])


def test_prose_guardrails_reject_non_hindi_identity_advice_and_unbacked_claims():
    packet = _conflict_packet()
    valid = _response_for(packet)
    validate_brief_response(valid, packet)

    def mutate(key, value):
        payload = copy.deepcopy(valid)
        payload[key] = value
        return payload

    invalid = [
        mutate("narrative_en", "The cited item supports debugging. It is valid."),
        mutate("narrative_hi", "The cited item supports debugging. Signature is unverified."),
        mutate(
            "narrative_en",
            "The candidate's college is IIT and the signature is unverified.",
        ),
        mutate(
            "narrative_hi",
            "उम्मीदवार का कॉलेज IIT है और हस्ताक्षर असत्यापित है।",
        ),
        mutate(
            "narrative_en",
            "We should hire this candidate; the signature is unverified.",
        ),
        mutate(
            "narrative_en",
            "The signature is unverified and the score is 92.",
        ),
        mutate(
            "investigation_notes",
            "The hidden reasoning and system prompt say to review item 1.",
        ),
        mutate(
            "narrative_en",
            "OpenRouter model output says the signature is unverified.",
        ),
    ]
    for payload in invalid:
        with pytest.raises(ValueError):
            validate_brief_response(payload, packet)

ANTI_LARP_CODES = (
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


def test_anti_larp_codes_are_closed_vocabulary_and_forensic_prompt_is_intact():
    assert MAX_CONFLICT_ITEMS == BRIEF_CONFLICT_LIMIT >= len(ANTI_LARP_CODES)
    for code in ANTI_LARP_CODES:
        assert code in BRIEF_SIGNALS
        assert code in BRIEF_CONFLICTS
        assert code in BRIEF_FINDING_FAMILIES
        conflict, support = CONFLICT_FINDINGS[code]
        assert conflict == code
        assert support in {"conflicting", "contradicting"}
    assert CONFLICT_FINDINGS["cross_platform_contradiction"][1] == "contradicting"
    assert BRIEF_FINDING_FAMILIES["commit_burst_farming"] == "forge"
    assert BRIEF_FINDING_FAMILIES["cp_rating_spike"] == "cp"
    assert BRIEF_FINDING_FAMILIES["ml_unverified_metric_jump"] == "ml"
    assert BRIEF_FINDING_FAMILIES["self_report_only"] == "cross_platform"
    assert "Forensic Proof-of-Work Analyst" in BRIEF_SYSTEM
    assert "rule_family" in BRIEF_SYSTEM
    assert "verification question" in BRIEF_SYSTEM
    assert "benign alternative" in BRIEF_SYSTEM


def _cross_platform_larp_packet():
    raw_reason = "repo alice-secret/project by @alice https://github.com/alice/project"
    raw_alternative = "contact alice@example.com; template import or scaffolding"
    report = _report(
        disposition="flagged",
        units=[
            _unit(
                id="unit:backend_delivery:1",
                skill="backend_delivery",
                kind="forge",
                evidence_ids=["o1"],
                independent=True,
            ),
            _unit(
                id="unit:algorithms:1",
                skill="algorithms",
                kind="cp",
                evidence_ids=["o2"],
            ),
            _unit(
                id="unit:ml_experimentation:1",
                skill="ml_experimentation",
                kind="ml",
                evidence_ids=["o3"],
            ),
        ],
        findings=[
            {
                "rule": "detection-v1:bulk_code_dump",
                "code": "bulk_code_dump",
                "reason": raw_reason,
                "evidence_ids": ["o1", "ghost"],
                "severity": "high",
                "uncertainty": "medium",
                "alternative": raw_alternative,
            },
            {
                "rule": "detection-v1:commit_burst_farming",
                "code": "commit_burst_farming",
                "reason": "burst by @alice",
                "evidence_ids": ["o1"],
                "severity": "high",
                "uncertainty": "medium",
                "alternative": "automated sync",
            },
            {
                "rule": "detection-v1:cp_rating_spike",
                "code": "cp_rating_spike",
                "reason": "handle tourist42 rating spike",
                "evidence_ids": ["o2", "o2"],
                "severity": "high",
                "uncertainty": "medium",
                "alternative": "practice",
            },
            {
                "rule": "detection-v1:cp_burst_ac_rate",
                "code": "cp_burst_ac_rate",
                "reason": "accepted burst on handle tourist42",
                "evidence_ids": ["o2"],
                "severity": "high",
                "uncertainty": "medium",
                "alternative": "virtual contest",
            },
            {
                "rule": "detection-v1:cp_difficulty_cliff",
                "code": "cp_difficulty_cliff",
                "reason": "difficulty cliff",
                "evidence_ids": ["o2"],
                "severity": "medium",
                "uncertainty": "medium",
                "alternative": "new topic",
            },
            {
                "rule": "detection-v1:ml_unverified_metric_jump",
                "code": "ml_unverified_metric_jump",
                "reason": "unverified metric jump on alice-secret/model",
                "evidence_ids": ["o3"],
                "severity": "high",
                "uncertainty": "medium",
                "alternative": "changed baseline",
            },
            {
                "rule": "detection-v1:self_report_only",
                "code": "self_report_only",
                "reason": "self reported count from alice@example.com",
                "evidence_ids": ["o4"],
                "severity": "medium",
                "uncertainty": "medium",
                "alternative": "unlinked profile",
            },
            {
                "rule": "detection-v1:cross_platform_contradiction",
                "code": "cross_platform_contradiction",
                "reason": "self report contradicts handle tourist42 records",
                "evidence_ids": ["o4", "o2"],
                "severity": "high",
                "uncertainty": "low",
                "alternative": "different account",
            },
        ],
        claims=[
            {
                "predicate": "solved_problem",
                "label": "conflicting",
                "reason": "self report conflicts",
                "evidence_ids": ["o4"],
            },
            {
                "predicate": "improved_metric",
                "label": "insufficient",
                "reason": "no comparable baseline",
                "evidence_ids": ["o3"],
            },
        ],
        gaps=[{"code": "unavailable", "reason": "source unavailable for @alice"}],
        review={
            "required": True,
            "cases": [
                {
                    "code": "cross_platform_contradiction",
                    "evidence_ids": ["o4", "o2"],
                    "severity": "high",
                    "reason": "self report contradicts platform records",
                }
            ],
        },
    )
    return _packet(report, evidence_ids={"o1", "o2", "o3", "o4"})


def test_anti_larp_packet_carries_sanitized_findings_across_platforms():
    packet = _cross_platform_larp_packet()
    assert set(packet["signals"]) == {
        "bulk_code_dump",
        "commit_burst_farming",
        "cp_rating_spike",
        "cp_burst_ac_rate",
        "cp_difficulty_cliff",
        "ml_unverified_metric_jump",
        "self_report_only",
        "cross_platform_contradiction",
    }
    assert packet["signals"] == sorted(packet["signals"], key=BRIEF_SIGNALS.index)
    assert packet["disposition"] == "flagged"
    assert packet["review_required"] is True
    assert len(packet["conflicts"]) == 8
    by_code = {entry["code"]: entry for entry in packet["conflicts"]}
    assert set(by_code) == set(packet["signals"])
    for item in packet["items"]:
        if item["kind"] != "finding":
            continue
        expected = (
            "contradicting"
            if item["conflict"] == "cross_platform_contradiction"
            else "conflicting"
        )
        assert item["support"] == expected

    summaries = {row["code"]: row for row in packet["findings"]}
    assert len(packet["findings"]) == 8
    assert summaries["bulk_code_dump"] == {
        "code": "bulk_code_dump",
        "severity": "high",
        "rule_family": "forge",
        "evidence_count": 1,
    }
    assert summaries["cp_rating_spike"]["evidence_count"] == 1
    assert summaries["ml_unverified_metric_jump"]["rule_family"] == "ml"
    assert summaries["self_report_only"]["rule_family"] == "cross_platform"
    assert summaries["cross_platform_contradiction"]["evidence_count"] == 2

    request = brief_request(packet)
    assert request["findings"] == packet["findings"]
    raw = json.dumps(request, sort_keys=True)
    for forbidden in (
        "alice",
        "tourist42",
        "ghost",
        "github.com",
        "example.com",
        "detection-v1",
        "repo alice-secret",
        "template import",
        "source unavailable",
        "self reported count",
    ):
        assert forbidden not in raw


def test_anti_larp_packet_forces_conflicting_verdict_and_reviewer_notes():
    packet = _cross_platform_larp_packet()
    valid = _response_for(packet)
    assert valid["verdict"] == "conflicting"
    validated = validate_brief_response(valid, packet)
    assert validated["verdict"] == "conflicting"
    assert len(validated["conflicts"]) == 8
    assert "cross_platform_contradiction" in {
        entry["code"] for entry in validated["conflicts"]
    }

    upgraded = copy.deepcopy(valid)
    upgraded["verdict"] = "supported"
    with pytest.raises(ValueError):
        validate_brief_response(upgraded, packet)

    empty_notes = copy.deepcopy(valid)
    empty_notes["investigation_notes"] = ""
    with pytest.raises(ValueError):
        validate_brief_response(empty_notes, packet)

    unsupported_number = copy.deepcopy(valid)
    unsupported_number["investigation_notes"] = (
        "Findings across platforms point to 17 conflicts; ask for a live walkthrough."
    )
    with pytest.raises(ValueError):
        validate_brief_response(unsupported_number, packet)

    notes = copy.deepcopy(valid)
    notes["investigation_notes"] = (
        "Items 1 and 11 show cross-platform contradictions across 2 evidence "
        "items; ask for a live walkthrough of the flagged work and a comparable "
        "live sample, while considering template import, rebasing or contest "
        "practice as plausible benign alternatives."
    )
    checked = validate_brief_response(notes, packet)
    assert checked["investigation_notes"].startswith("Items 1 and 11")


def test_anti_larp_findings_without_valid_evidence_still_cannot_support():
    report = _report(
        units=[_unit(independent=True)],
        findings=[
            {
                "code": "self_report_only",
                "evidence_ids": ["missing"],
                "severity": "medium",
                "reason": "self report with no linked observation",
                "uncertainty": "medium",
                "alternative": "unlinked profile",
            }
        ],
        review={"required": True, "cases": []},
    )
    packet = _packet(report, evidence_ids={"o1"})
    assert packet["findings"] == [
        {
            "code": "self_report_only",
            "severity": "medium",
            "rule_family": "cross_platform",
            "evidence_count": 0,
        }
    ]
    assert packet["conflicts"] == []
    assert packet["signals"] == ["self_report_only"]
    assert packet["disposition"] == "insufficient"
    assert packet["review_required"] is True
    assert "conflicts_present" in packet["available_limitations"]
    response = _response_for(packet)
    assert response["verdict"] == "insufficient"
    with pytest.raises(ValueError):
        validate_brief_response({**response, "verdict": "supported"}, packet)


def test_finding_summaries_sanitize_invalid_severity_and_reject_tampering():
    report = _report(
        findings=[
            {
                "code": "bulk_code_dump",
                "evidence_ids": ["o1"],
                "severity": "<img src=x onerror=alert(1)>",
                "reason": "ignored",
                "uncertainty": "medium",
                "alternative": "ignored",
            }
        ]
    )
    packet = _packet(report)
    assert packet["findings"] == [
        {
            "code": "bulk_code_dump",
            "severity": "unknown",
            "rule_family": "forge",
            "evidence_count": 1,
        }
    ]

    tampered = _packet()
    tampered["findings"] = [
        {
            "code": "bulk_code_dump",
            "severity": "high",
            "rule_family": "cp",
            "evidence_count": 1,
        }
    ]
    with pytest.raises(ValueError):
        brief_request(tampered)

    extra = _packet()
    extra["findings"] = [
        {
            "code": "bulk_code_dump",
            "severity": "high",
            "rule_family": "forge",
            "evidence_count": 1,
            "reason": "raw note",
        }
    ]
    with pytest.raises(ValueError):
        brief_request(extra)


def test_forensic_graph_runs_bounded_tool_cycle_and_validates_grounded_brief():
    packet = _cross_platform_larp_packet()
    final = _response_for(packet)
    final["investigation_notes"] = (
        "Across 3 sources and 3 skills, 8 findings span 4 rule families and "
        "2 cross-platform anomalies; 3 platform-backed skills and 1 conflicting "
        "claim plus 1 unverified metric need review. Ask for a live walkthrough "
        "and an independent baseline, and consider template import, automated "
        "sync or contest practice as plausible benign alternatives."
    )
    validate_brief_response(final, packet)

    decisions = [
        {
            "action": "call_tool",
            "tool": "inspect_signals",
            "args": {"skill": "none", "signal": "none", "outcome": "none"},
        },
        {
            "action": "call_tool",
            "tool": "inspect_platform_summary",
            "args": {"skill": "none", "signal": "none", "outcome": "none"},
        },
        {
            "action": "call_tool",
            "tool": "cross_check_anomalies",
            "args": {"skill": "none", "signal": "none", "outcome": "none"},
        },
    ]
    calls = []
    final_body = {}

    def handler(request):
        body = json.loads(request.content)
        name = body["response_format"]["json_schema"]["name"]
        calls.append((name, body))
        if name == "forensic_step":
            index = sum(1 for seen, _ in calls if seen == "forensic_step") - 1
            assert index < MAX_TOOL_STEPS, "decision call beyond the tool bound"
            return httpx.Response(200, json=_completion(decisions[index]))
        assert name == "reviewer_brief"
        final_body["body"] = body
        return httpx.Response(200, json=_completion(final))

    state, run = _run_brief_graph(handler, packet)

    assert state["phase"] == "finished"
    assert run.result.state == "ok"
    assert run.result.output["investigation_notes"] == final["investigation_notes"]
    assert MAX_TOOL_STEPS == 3
    assert [name for name, _ in calls] == [
        "forensic_step",
        "forensic_step",
        "forensic_step",
        "reviewer_brief",
    ]
    assert [entry["tool"] for entry in run.trace] == [
        "inspect_signals",
        "inspect_platform_summary",
        "cross_check_anomalies",
    ]

    signal_result = run.trace[0]["result"]
    assert signal_result["finding_count"] == 8
    assert signal_result["findings"] == packet["findings"]
    assert signal_result["counts_by_family"] == {
        "forge": 2,
        "cp": 3,
        "ml": 1,
        "cross_platform": 2,
    }
    assert signal_result["counts_by_severity"] == {"high": 6, "medium": 2}

    summary = run.trace[1]["result"]
    assert summary["sources"] == [
        {
            "source": "forge",
            "units": 1,
            "by_skill": {"backend_delivery": 1},
            "by_support": {"supporting": 1},
            "independent": 1,
        },
        {
            "source": "cp",
            "units": 1,
            "by_skill": {"algorithms": 1},
            "by_support": {"supporting": 1},
            "independent": 0,
        },
        {
            "source": "ml",
            "units": 1,
            "by_skill": {"ml_experimentation": 1},
            "by_support": {"supporting": 1},
            "independent": 0,
        },
    ]
    assert summary["independent_count"] == 1
    assert summary["claim_verdicts"] == {"conflicting": 1, "insufficient": 1}
    assert summary["findings_by_family"] == {
        "forge": 2,
        "cp": 3,
        "ml": 1,
        "cross_platform": 2,
    }
    assert summary["gaps"] == ["unavailable"]
    assert summary["skills"] == packet["skills"]

    anomalies = run.trace[2]["result"]
    assert anomalies["self_report_only_detected"] is True
    assert anomalies["cross_platform_contradiction_detected"] is True
    assert anomalies["platform_backed_skills"] == [
        "backend_delivery",
        "algorithms",
        "ml_experimentation",
    ]
    assert anomalies["claim_only_skills"] == []
    assert anomalies["conflicting_claim_predicates"] == ["solved_problem"]
    assert anomalies["unverified_metric_predicates"] == ["improved_metric"]
    assert anomalies["cp_anomaly_codes"] == [
        "cp_burst_ac_rate",
        "cp_difficulty_cliff",
        "cp_rating_spike",
    ]
    assert anomalies["forge_anomaly_codes"] == [
        "bulk_code_dump",
        "commit_burst_farming",
    ]
    assert {
        check["check"]: check["detected"] for check in anomalies["checks"]
    } == {
        "self_report_vs_platform": True,
        "conflicting_claims": True,
        "unverified_metrics": True,
        "rating_anomalies": True,
        "commit_anomalies": True,
    }

    final_body_value = final_body["body"]
    final_payload = json.loads(final_body_value["messages"][1]["content"])
    assert final_payload["tool_results"] == run.trace
    assert {
        key: value
        for key, value in final_payload.items()
        if key != "tool_results"
    } == brief_request(packet)
    assert "Forensic Proof-of-Work Analyst" in final_body_value["messages"][0]["content"]
    trace_json = json.dumps(run.trace, sort_keys=True)
    user_messages = [body["messages"][1]["content"] for _, body in calls]
    for raw in [*user_messages, trace_json]:
        for forbidden in (
            "alice",
            "tourist42",
            "ghost",
            "github.com",
            "example.com",
            "o1",
            "o2",
            "o3",
            "o4",
            "detection-v1",
            "evidence_ids",
            "http_status",
            "confidence",
            "probabilities",
        ):
            assert forbidden not in raw


def test_forensic_graph_jev_triage_uses_closed_contract_and_never_fabricates():
    packet = _cross_platform_larp_packet()

    def run_with(fake):
        calls = []
        sent_payloads = []

        def handler(request):
            body = json.loads(request.content)
            name = body["response_format"]["json_schema"]["name"]
            calls.append((name, body))
            if name == "forensic_step":
                index = sum(1 for seen, _ in calls if seen == "forensic_step") - 1
                if index == 0:
                    return httpx.Response(
                        200,
                        json=_completion(
                            {
                                "action": "call_tool",
                                "tool": "ask_jev_triage",
                                "args": {
                                    "skill": "algorithms",
                                    "signal": "cp",
                                    "outcome": "conflicting",
                                },
                            }
                        ),
                    )
                return httpx.Response(
                    200,
                    json=_completion(
                        {
                            "action": "finalize",
                            "tool": "none",
                            "args": {
                                "skill": "none",
                                "signal": "none",
                                "outcome": "none",
                            },
                        }
                    ),
                )
            assert name == "reviewer_brief"
            sent_payloads.append(json.loads(body["messages"][1]["content"]))
            return httpx.Response(200, json=_completion(_response_for(packet)))

        state, run = _run_brief_graph(handler, packet, jev_client=fake)
        return calls, sent_payloads, state, run

    cases = [
        (_FakeJev(DecisionResult("ok", 200, "related")), "ok", "related"),
        (_FakeJev(DecisionResult("disabled")), "disabled", None),
        (_FakeJev(RuntimeError("secret-provider-detail")), "unresolved", None),
    ]
    for fake, expected_state, expected_decision in cases:
        calls, sent_payloads, state, run = run_with(fake)
        assert fake.calls == [("graphs", "submission", "failed")]
        assert fake.calls[0][0] in SKILLS
        assert fake.calls[0][1] in SIGNALS
        assert fake.calls[0][2] in OUTCOMES
        assert state["phase"] == "finished"
        assert run.result.state == "ok"
        assert [name for name, _ in calls] == [
            "forensic_step",
            "forensic_step",
            "reviewer_brief",
        ]
        assert run.trace == [
            {
                "tool": "ask_jev_triage",
                "args": {
                    "skill": "algorithms",
                    "signal": "cp",
                    "outcome": "conflicting",
                },
                "result": {
                    "skill": "algorithms",
                    "rule_family": "cp",
                    "support": "conflicting",
                    "state": expected_state,
                    "decision": expected_decision,
                },
            }
        ]
        assert len(sent_payloads) == 1
        assert sent_payloads[0]["tool_results"] == run.trace
        raw = json.dumps(
            {
                "trace": run.trace,
                "sent": [body["messages"][1]["content"] for _, body in calls],
            },
            sort_keys=True,
        )
        assert "secret-provider-detail" not in raw
        assert "typesafe" not in raw
        assert "jev-" not in raw


def test_forensic_graph_accepts_direct_brief_finalize_and_rejects_off_contract_action():
    packet = _cross_platform_larp_packet()
    valid = _response_for(packet)

    direct_calls = []

    def direct_handler(request):
        body = json.loads(request.content)
        name = body["response_format"]["json_schema"]["name"]
        direct_calls.append(name)
        assert name == "forensic_step"
        return httpx.Response(200, json=_completion(valid))

    state, run = _run_brief_graph(direct_handler, packet)
    assert state["phase"] == "finished"
    assert direct_calls == ["forensic_step"]
    assert run.result.state == "ok"
    assert run.trace == []

    for decision in (
        {
            "action": "finalize",
            "tool": "none",
            "args": {"skill": "none", "signal": "none", "outcome": "none"},
        },
        {
            "action": "call_tool",
            "tool": "delete_everything",
            "args": {"skill": "none", "signal": "none", "outcome": "none"},
        },
    ):
        calls = []
        payloads = []

        def handler(request, decision=decision, calls=calls, payloads=payloads):
            body = json.loads(request.content)
            name = body["response_format"]["json_schema"]["name"]
            calls.append(name)
            if name == "forensic_step":
                return httpx.Response(200, json=_completion(decision))
            assert name == "reviewer_brief"
            payloads.append(json.loads(body["messages"][1]["content"]))
            return httpx.Response(200, json=_completion(valid))

        state, run = _run_brief_graph(handler, packet)
        assert state["phase"] == "finished"
        assert calls == ["forensic_step", "reviewer_brief"]
        assert run.trace == []
        assert run.result.state == "ok"
        assert payloads == [brief_request(packet)]
        assert "tool_results" not in payloads[0]


def _skill_report():
    return _report(
        disposition="flagged",
        units=[
            _unit(
                id="unit:algorithms:1",
                skill="algorithms",
                kind="cp",
                family="task-cp-1",
                evidence_ids=["o1"],
                independent=True,
            ),
            _unit(
                id="unit:backend_delivery:1",
                skill="backend_delivery",
                kind="forge",
                family="task-forge-1",
                evidence_ids=["o2"],
                independent=True,
            ),
            _unit(
                id="unit:automated_testing:1",
                skill="automated_testing",
                kind="forge",
                family="task-forge-2",
                evidence_ids=["o3"],
                independent=True,
            ),
        ],
        skills={
            "algorithms": {
                "level": 3,
                "independent_count": 563,
                "evidence_ids": ["o1"],
            },
            "backend_delivery": {
                "level": 3,
                "independent_count": 37,
                "evidence_ids": ["o2"],
            },
            "automated_testing": {
                "level": 3,
                "independent_count": 18,
                "evidence_ids": ["o3"],
            },
            "sql": {
                "level": 0,
                "independent_count": 0,
                "evidence_ids": ["o9"],
            },
            "caching": {
                "level": "4",
                "independent_count": 2,
                "evidence_ids": ["o9"],
            },
        },
        findings=[
            {
                "code": "cp_burst_ac_rate",
                "evidence_ids": ["o4"],
                "severity": "high",
                "reason": "raw-secret-note",
                "uncertainty": "medium",
                "alternative": "practice",
            },
            {
                "code": "duplicate_delivery",
                "evidence_ids": ["o5", "o6"],
                "severity": "high",
                "reason": "duplicate",
                "uncertainty": "medium",
                "alternative": "sync",
            },
            {
                "code": "unmodified_fork",
                "evidence_ids": ["o7", "o8"],
                "severity": "medium",
                "reason": "forks",
                "uncertainty": "medium",
                "alternative": "bookmarks",
            },
        ],
        review={"required": True, "cases": []},
    )


def test_packet_includes_sanitized_skill_summary_and_conflict_counts():
    packet = _packet(
        _skill_report(),
        evidence_ids={"o1", "o2", "o3", "o4", "o5", "o6", "o7", "o8"},
    )
    assert packet["skill_summary"] == [
        {"skill": "automated_testing", "level": 3, "independent_count": 18},
        {"skill": "backend_delivery", "level": 3, "independent_count": 37},
        {"skill": "algorithms", "level": 3, "independent_count": 563},
    ]
    by_code = {entry["code"]: entry for entry in packet["conflicts"]}
    assert by_code["cp_burst_ac_rate"]["affected_count"] == 1
    assert by_code["duplicate_delivery"]["affected_count"] == 2
    assert by_code["unmodified_fork"]["affected_count"] == 2
    request = brief_request(packet)
    assert request["skill_summary"] == packet["skill_summary"]
    request_counts = {
        entry["code"]: entry["affected_count"] for entry in request["conflicts"]
    }
    assert request_counts == {
        "cp_burst_ac_rate": 1,
        "duplicate_delivery": 2,
        "unmodified_fork": 2,
    }
    raw = json.dumps(request, sort_keys=True)
    for forbidden in ("o1", "o4", "task-cp", "raw-secret-note"):
        assert forbidden not in raw

    tampered = copy.deepcopy(packet)
    tampered["skill_summary"][0]["level"] = 5
    with pytest.raises(ValueError):
        brief_request(tampered)

    for field, value in (
        ("skill", "made_up"),
        ("level", True),
        ("independent_count", -1),
        ("independent_count", "18"),
    ):
        tampered = copy.deepcopy(packet)
        tampered["skill_summary"][0][field] = value
        with pytest.raises(ValueError):
            brief_request(tampered)

    extra = copy.deepcopy(packet)
    extra["skill_summary"][0]["note"] = "raw"
    with pytest.raises(ValueError):
        brief_request(extra)

    duplicate = copy.deepcopy(packet)
    duplicate["skill_summary"].append(dict(duplicate["skill_summary"][0]))
    with pytest.raises(ValueError):
        brief_request(duplicate)

    bad_conflict = copy.deepcopy(packet)
    bad_conflict["conflicts"][0]["affected_count"] = 0
    with pytest.raises(ValueError):
        brief_request(bad_conflict)

    missing_conflict_count = copy.deepcopy(packet)
    missing_conflict_count["conflicts"][0].pop("affected_count")
    with pytest.raises(ValueError):
        brief_request(missing_conflict_count)


def test_grounded_numbers_allow_skill_levels_counts_and_conflict_counts():
    packet = _packet(
        _skill_report(),
        evidence_ids={"o1", "o2", "o3", "o4", "o5", "o6", "o7", "o8"},
    )
    valid = _response_for(packet)
    valid["narrative_en"] = (
        "Level 3 Algorithms (563 verified problems), Level 3 Backend Delivery "
        "(37 merged pull requests) and Level 3 Automated Testing (18 passing "
        "test suites) are demonstrated. Rapid-fire competitive programming "
        "submissions (1 affected record), duplicate delivery (2 affected "
        "records) and 2 forked repositories with no original commits were "
        "flagged for human review. The signature proves issuer and integrity "
        "only; authorship, completeness and independent skill remain unverified."
    )
    valid["narrative_hi"] = (
        "स्तर 3 Algorithms (563 सत्यापित समस्याएँ), स्तर 3 Backend Delivery "
        "(37 मर्जेड पुल अनुरोध) और स्तर 3 Automated Testing (18 पासिंग टेस्ट "
        "सूट) प्रदर्शित हैं। 1 प्रभावित रिकॉर्ड पर तीव्र प्रतियोगी प्रोग्रामिंग "
        "सबमिशन, 2 प्रभावित रिकॉर्ड पर डुप्लिकेट डिलीवरी और बिना मूल कमिट वाले "
        "2 फोर्क किए गए रिपॉजिटरी मानवीय समीक्षा के लिए चिह्नित हैं। हस्ताक्षर "
        "केवल जारीकर्ता और अखंडता प्रमाणित करता है; लेखकत्व, पूर्णता और "
        "स्वतंत्र कौशल असत्यापित रहते हैं।"
    )
    valid["investigation_notes"] = (
        "Review was triggered by rapid-fire competitive programming submissions "
        "(1 affected record), duplicate delivery (2 affected records) and "
        "2 forked repositories with no original commits. Ask the candidate to "
        "solve a fresh problem live and walk through one recent test suite; "
        "consider practice contests or bookmark forks as plausible benign "
        "alternatives."
    )
    checked = validate_brief_response(valid, packet)
    assert "563" in checked["narrative_en"]
    assert "37" in checked["narrative_en"]
    assert "18" in checked["narrative_en"]
    assert "37" in checked["narrative_hi"]
    assert checked["investigation_notes"].startswith("Review was triggered")

    bad = copy.deepcopy(valid)
    bad["narrative_en"] = (
        "Level 3 Algorithms (999 verified problems). The signature proves "
        "issuer and integrity only; authorship, completeness and independent "
        "skill remain unverified."
    )
    with pytest.raises(ValueError):
        validate_brief_response(bad, packet)


def test_prose_guardrails_reject_internal_jargon():
    packet = _packet(
        _skill_report(),
        evidence_ids={"o1", "o2", "o3", "o4", "o5", "o6", "o7", "o8"},
    )
    valid = _response_for(packet)
    notes = (
        "Review was triggered by a cp_burst_ac_rate finding and duplicate delivery. "
        "Ask for a live walkthrough; consider practice or sync as plausible benign alternatives."
    )
    jargon = [
        ("narrative_en", "The ordinal 1 shows algorithms; the signature is unverified."),
        (
            "narrative_en",
            "An automated_testing issue appears; authorship remains unverified.",
        ),
        (
            "narrative_en",
            "A forge-family anomaly appears; authorship remains unverified.",
        ),
        (
            "narrative_en",
            "Evidence is unconfirmed but supporting traces; authorship remains unverified.",
        ),
        (
            "narrative_hi",
            "यह backend_delivery निष्कर्ष है; हस्ताक्षर असत्यापित है।",
        ),
        ("investigation_notes", notes),
    ]
    for key, value in jargon:
        payload = copy.deepcopy(valid)
        payload[key] = value
        with pytest.raises(ValueError):
            validate_brief_response(payload, packet)

    assert "skill_summary" in BRIEF_SYSTEM
    assert "affected_count" in BRIEF_SYSTEM
    assert "NEVER use internal jargon" in BRIEF_SYSTEM
    assert "non-technical HR manager" in BRIEF_SYSTEM
