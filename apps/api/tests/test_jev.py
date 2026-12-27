"""Strict request and response tests for the Jev Decision API adapter.

The transport is faked; no network request is made. JevClient uses the fixed
OpenRouter alpha decisions endpoint and model. Every off-contract request or
response must stay disabled or unresolved so a caller can never persist a
synthesized decision or importance.
"""

import asyncio
import copy
import json
import re

import httpx
import pytest

from app.inference import DECISION_SYSTEM, DECISIONS
from app.inference.jev import (
    DECISION_QUESTION,
    ENDPOINT,
    IMPORTANCES,
    MODEL,
    PRIORITY_QUESTION,
    JevClient,
)
from app.scoring.role_parser import parse_jd

_IMPORTANCE_PRIORITY = {"core": 5, "important": 3, "supporting": 1, "unclear": None}


def _client(handler, *, api_key="test-key"):
    return JevClient(api_key, transport=httpx.MockTransport(handler))


def _answer(question, choice, options, *, model=MODEL):
    return {
        "model": model,
        "answers": {
            question: {
                "type": "choice",
                "choice": choice,
                "probabilities": {opt: float(opt == choice) for opt in options},
                "confidence": 0.9,
            }
        },
    }


def test_decide_maps_choice_and_sends_only_contract_fields():
    captured = {}

    def handler(request):
        captured["url"] = str(request.url)
        captured["body"] = json.loads(request.content)
        captured["authorization"] = request.headers.get("authorization")
        captured["idempotency"] = request.headers.get("idempotency-key")
        return httpx.Response(
            200, json=_answer(DECISION_QUESTION, "related", DECISIONS)
        )

    async def scenario():
        async with _client(handler) as client:
            return await client.decide("sql", "check", "passed")

    result = asyncio.run(scenario())

    assert result.state == "ok"
    assert result.decision == "related"
    assert result.http_status == 200
    assert captured["url"] == ENDPOINT
    assert ENDPOINT == "https://openrouter.ai/api/alpha/decisions"
    assert captured["authorization"] == "Bearer test-key"
    assert re.fullmatch(r"[A-Za-z0-9_-]{8,64}", captured["idempotency"])
    body = captured["body"]
    assert set(body) == {"model", "state", "questions"}
    assert body["model"] == MODEL
    assert MODEL == "typesafe/jev-1.13"
    assert body["state"] == {"skill": "sql", "signal": "check", "outcome": "passed"}
    question = body["questions"][DECISION_QUESTION]
    assert set(body["questions"]) == {DECISION_QUESTION}
    assert question["type"] == "choice"
    assert question["instructions"] == DECISION_SYSTEM
    assert set(question["criteria"]) == set(DECISIONS)


def test_jev_accepts_the_dated_alpha_model_and_rejects_other_models():
    date_model = _answer(
        DECISION_QUESTION, "related", DECISIONS, model=MODEL + "-20260917"
    )

    async def dated():
        async with _client(lambda _: httpx.Response(200, json=date_model)) as client:
            return await client.decide("sql", "check", "passed")

    result = asyncio.run(dated())
    assert result.state == "ok"
    assert result.decision == "related"

    other = _answer(DECISION_QUESTION, "related", DECISIONS, model="other/model")

    async def rejected():
        async with _client(lambda _: httpx.Response(200, json=other)) as client:
            return await client.decide("sql", "check", "passed")

    assert asyncio.run(rejected()).state == "unresolved"


def test_jev_default_transport_is_ipv4_and_custom_transport_is_preserved():
    async def default_transport():
        async with JevClient(api_key="test-key") as client:
            transport = client._client._transport
            assert isinstance(transport, httpx.AsyncHTTPTransport)
            return transport._pool._local_address

    assert asyncio.run(default_transport()) == "0.0.0.0"

    custom = httpx.MockTransport(
        lambda _: httpx.Response(
            200, json=_answer(DECISION_QUESTION, "related", DECISIONS)
        )
    )

    async def custom_transport():
        async with JevClient(api_key="test-key", transport=custom) as client:
            assert client._client._transport is custom

    asyncio.run(custom_transport())


def test_decide_rejects_unknown_vocabulary_before_calling():
    calls = []

    def handler(_):
        calls.append(1)
        return httpx.Response(
            200, json=_answer(DECISION_QUESTION, "related", DECISIONS)
        )

    async def scenario():
        async with _client(handler) as client:
            return await client.decide("rust", "check", "passed")

    assert asyncio.run(scenario()).state == "unresolved"
    assert calls == []


def test_decide_disabled_without_network():
    calls = []

    def handler(_):
        calls.append(1)
        return httpx.Response(
            200, json=_answer(DECISION_QUESTION, "related", DECISIONS)
        )

    async def scenario():
        async with _client(handler, api_key="") as client:
            return await client.decide("sql", "check", "passed")

    assert asyncio.run(scenario()).state == "disabled"
    assert calls == []


def test_http_and_transport_failures_are_unresolved():
    def failing(_):
        return httpx.Response(502, text="upstream failed")

    async def http_scenario():
        async with _client(failing) as client:
            return await client.decide("sql", "check", "passed")

    result = asyncio.run(http_scenario())
    assert result.state == "unresolved"
    assert result.http_status == 502
    assert result.decision is None

    def broken(_):
        raise httpx.ConnectError("offline")

    async def transport_scenario():
        async with _client(broken) as client:
            return await client.decide("sql", "check", "passed")

    result = asyncio.run(transport_scenario())
    assert result.state == "unresolved"
    assert result.http_status is None


def test_decide_rejects_off_contract_payloads():
    base = _answer(DECISION_QUESTION, "related", DECISIONS)

    def variant(mutate):
        payload = copy.deepcopy(base)
        mutate(payload)
        return json.dumps(payload)

    def answer(payload):
        return payload["answers"][DECISION_QUESTION]

    cases = [
        variant(lambda p: p.update(code=1)),
        variant(lambda p: p.update(code=False)),
        variant(lambda p: p.update(model="liquid/d1", meta={})),
        variant(lambda p: p.update(model="liquid/d1")),
        variant(lambda p: answer(p).update(reason="because")),
        variant(lambda p: answer(p).update(type="score")),
        variant(lambda p: answer(p).update(choice="maybe")),
        variant(lambda p: answer(p)["probabilities"].update(maybe=0.0)),
        variant(lambda p: answer(p)["probabilities"].pop("unknown")),
        variant(lambda p: answer(p).update(confidence=1.5)),
        variant(lambda p: answer(p).update(confidence=True)),
        variant(lambda p: answer(p)["probabilities"].update(related=True)),
        variant(lambda p: answer(p).update(probabilities=[])),
        variant(lambda p: p["answers"].update(second=copy.deepcopy(answer(p)))),
        json.dumps(base)[:-1] + ',"meta":{}}',
        '{"code":0,' + json.dumps(base)[1:],
        '```json\n{"code":0}\n```',
        "not json",
    ]

    for content in cases:

        def handler(_, content=content):
            return httpx.Response(200, text=content)

        async def scenario():
            async with _client(handler) as client:
                return await client.decide("sql", "check", "passed")

        result = asyncio.run(scenario())
        assert result.state == "unresolved", content
        assert result.http_status == 200, content


def test_priorities_sends_each_sanitized_item_and_maps_importance():
    items = parse_jd("SQL and caching are required.")["items"]
    importances = ["core", "important", "supporting", "unclear"][: len(items)]
    captured = []

    def handler(request):
        index = len(captured)
        captured.append(
            (
                json.loads(request.content),
                request.headers.get("idempotency-key"),
            )
        )
        return httpx.Response(
            200, json=_answer(PRIORITY_QUESTION, importances[index], IMPORTANCES)
        )

    async def scenario():
        async with _client(handler) as client:
            return await client.priorities(items)

    result = asyncio.run(scenario())

    assert result.state == "ok"
    assert result.http_status == 200
    assert result.importances == importances
    assert result.priorities == [_IMPORTANCE_PRIORITY[value] for value in importances]
    assert len(captured) == len(items)
    keys = set()
    for (body, idempotency), item in zip(captured, items):
        assert set(body) == {"model", "state", "questions"}
        assert body["model"] == MODEL
        assert body["state"] == item
        assert set(body["state"]) == {"skill", "necessity", "frequency", "proficiency"}
        question = body["questions"][PRIORITY_QUESTION]
        assert question["type"] == "choice"
        assert set(question["criteria"]) == set(IMPORTANCES)
        assert "SQL and caching are required." not in json.dumps(body)
        assert re.fullmatch(r"[A-Za-z0-9_-]{8,64}", idempotency)
        keys.add(idempotency)
    assert len(keys) == len(items)


def test_priorities_rejects_invalid_items_without_calling():
    item = parse_jd("SQL and caching are required.")["items"][0]
    invalid = [
        [dict(item, extra="text")],
        [dict(item, skill="rust")],
        [dict(item, necessity="maybe")],
    ]

    def run(candidate, handler):
        async def scenario():
            async with _client(handler) as client:
                return await client.priorities(candidate)

        return asyncio.run(scenario())

    for items in invalid:
        calls = []

        def handler(_, calls=calls):
            calls.append(1)
            return httpx.Response(
                200, json=_answer(PRIORITY_QUESTION, "core", IMPORTANCES)
            )

        assert run(items, handler).state == "unresolved", items
        assert calls == [], items


def test_priorities_is_unresolved_when_any_item_fails():
    items = parse_jd("SQL and caching are required.")["items"]
    calls = []

    def handler(_):
        calls.append(1)
        if len(calls) == 1:
            return httpx.Response(
                200, json=_answer(PRIORITY_QUESTION, "core", IMPORTANCES)
            )
        return httpx.Response(429, text="slow down")

    async def scenario():
        async with _client(handler) as client:
            return await client.priorities(items)

    result = asyncio.run(scenario())
    assert result.state == "unresolved"
    assert result.http_status == 429
    assert result.priorities is None
    assert result.importances is None
    assert len(calls) == 2


def test_priorities_rejects_out_of_contract_importance():
    items = parse_jd("SQL and caching are required.")["items"]

    def handler(_):
        return httpx.Response(
            200,
            json=_answer(PRIORITY_QUESTION, "critical", (*IMPORTANCES, "critical")),
        )

    async def scenario():
        async with _client(handler) as client:
            return await client.priorities(items)

    assert asyncio.run(scenario()).state == "unresolved"


def test_priorities_rejects_multi_question_or_malformed_alpha_payloads():
    items = parse_jd("SQL and caching are required.")["items"]
    base = _answer(PRIORITY_QUESTION, "core", IMPORTANCES)
    malformed = [
        {**copy.deepcopy(base), "answers": {PRIORITY_QUESTION: base["answers"][PRIORITY_QUESTION], "extra": base["answers"][PRIORITY_QUESTION]}},
        {**copy.deepcopy(base), "answers": {}},
        {**copy.deepcopy(base), "answers": []},
        {**copy.deepcopy(base), "model": "other"},
        {**copy.deepcopy(base), "answers": {PRIORITY_QUESTION: {**base["answers"][PRIORITY_QUESTION], "choice": "critical"}}},
    ]
    for payload in malformed:

        def handler(_, payload=payload):
            return httpx.Response(200, json=payload)

        async def scenario():
            async with _client(handler) as client:
                return await client.priorities(items)

        result = asyncio.run(scenario())
        assert result.state == "unresolved"
        assert result.priorities is None


def test_priorities_disabled_and_empty():
    calls = []

    def handler(_):
        calls.append(1)
        return httpx.Response(200, json=_answer(PRIORITY_QUESTION, "core", IMPORTANCES))

    async def disabled():
        async with _client(handler, api_key="") as client:
            return await client.priorities(parse_jd("SQL is required.")["items"])

    assert asyncio.run(disabled()).state == "disabled"
    assert calls == []

    async def empty():
        async with _client(handler) as client:
            return await client.priorities([])

    result = asyncio.run(empty())
    assert result.state == "ok"
    assert result.priorities == []
    assert result.importances == []
    assert calls == []


def test_priorities_rejects_response_failing_priority_validation(monkeypatch):
    items = parse_jd("SQL and caching are required.")["items"]

    def handler(_):
        return httpx.Response(200, json=_answer(PRIORITY_QUESTION, "core", IMPORTANCES))

    from app.scoring.taxonomy import ScoringError

    def reject(*_):
        raise ScoringError("invalid_response", "off contract")

    monkeypatch.setattr("app.inference.jev.validate_priority_response", reject)

    async def scenario():
        async with _client(handler) as client:
            return await client.priorities(items)

    assert asyncio.run(scenario()).state == "unresolved"


def test_relevance_graph_deduplicates_and_preserves_only_valid_decisions():
    from app.inference.relevance import DecisionRun, resolve

    questions = [("sql", "check", "passed"), ("sql", "check", "failed")]
    calls = []

    async def grant():
        calls.append("grant")

    def handler(request):
        outcome = json.loads(request.content)["state"]["outcome"]
        calls.append(outcome)
        if outcome == "failed":
            return httpx.Response(503)
        return httpx.Response(
            200, json=_answer(DECISION_QUESTION, "unknown", DECISIONS)
        )

    async def scenario():
        async with _client(handler) as client:
            return await resolve(DecisionRun(client, questions * 5, grant))

    assert asyncio.run(scenario()) == {questions[0]: "unknown"}
    assert calls == ["grant", "passed", "failed"]


def test_relevance_graph_stops_at_revocation_between_groups():
    from app.inference.client import SKILLS
    from app.inference.relevance import DecisionRun, resolve

    calls = []

    async def grant():
        if calls:
            raise PermissionError

    def handler(request):
        calls.append(1)
        return httpx.Response(
            200, json=_answer(DECISION_QUESTION, "related", DECISIONS)
        )

    async def scenario():
        questions = [
            (skill, "check", outcome)
            for skill in SKILLS
            for outcome in ("passed", "failed")
        ]
        async with _client(handler) as client:
            return await resolve(DecisionRun(client, questions, grant))

    with pytest.raises(PermissionError):
        asyncio.run(scenario())
    assert len(calls) == 6
