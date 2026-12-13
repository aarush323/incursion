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

from app.inference.brief import Brief, SummaryConsent, build_packet
from app.inference.client import (
    BRIEF_SYSTEM,
    BRIEF_VERSION,
    MODEL_ID,
    OpenRouterClient,
    brief_request,
    validate_brief_response,
)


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


def _reason_for(item):
    if item["support"] == "partial":
        return "partial_evidence"
    if item["kind"] == "rings" and item["skill"] == "debugging":
        return "recovered_failure_observed"
    if item["kind"] == "forge" and item["skill"] == "backend_delivery":
        return "change_merged"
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
    return {
        "purpose": "reviewer_brief",
        "version": BRIEF_VERSION,
        "summary": summary,
        "conflicts": conflicts,
        "gaps": list(packet["gaps"]),
        "limitations": list(packet["available_limitations"]),
        "next_steps": list(packet["required_next_steps"]),
        "verdict": verdict,
    }


def _client(handler, **kwargs):
    return OpenRouterClient(
        api_key=kwargs.pop("api_key", "test-key"),
        model=kwargs.pop("model", MODEL_ID),
        transport=httpx.MockTransport(handler),
        **kwargs,
    )


def _completion(payload):
    return {
        "choices": [{"message": {"content": json.dumps(payload)}}],
    }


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

    async def wrong_model():
        async with _client(handler, model="another/model") as client:
            return await client.brief(packet)

    assert asyncio.run(disabled()).state == "disabled"
    assert asyncio.run(wrong_model()).state == "unresolved"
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
    assert packet["conflicts"] == [{"ordinal": 2, "code": "assessed_failure"}]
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
    packet = _packet()
    calls = []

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
