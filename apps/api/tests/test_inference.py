"""Strict validation for the two OpenRouter call shapes.

The transport is faked; no network request is made. Every malformed payload
must stay unresolved so a caller can never persist a synthesized decision.
"""

import asyncio
import json

import httpx

from app.inference import (
    DECISION_SYSTEM,
    MODEL_ID,
    OpenRouterClient,
)
from app.scoring.importance import priority_request
from app.scoring.role_parser import parse_jd


def _client(handler, *, api_key="test-key", model=MODEL_ID, **kwargs):
    return OpenRouterClient(
        api_key=api_key,
        model=model,
        transport=httpx.MockTransport(handler),
        retry_delay=0,
        **kwargs,
    )


def _decision_body(decision):
    return {"choices": [{"message": {"content": json.dumps({"decision": decision})}}]}


def test_decision_accepts_closed_json_and_sends_only_contract_fields():
    captured = {}

    def handler(request):
        captured["body"] = json.loads(request.content)
        captured["authorization"] = request.headers.get("authorization")
        return httpx.Response(200, json=_decision_body("related"))

    async def scenario():
        async with _client(handler) as client:
            return await client.decide("sql", "check", "passed")

    result = asyncio.run(scenario())

    assert result.state == "ok"
    assert result.decision == "related"
    assert result.http_status == 200
    body = captured["body"]
    assert body["model"] == MODEL_ID
    assert body["temperature"] == 0
    assert body["messages"][0]["content"] == DECISION_SYSTEM
    assert json.loads(body["messages"][1]["content"]) == {
        "skill": "sql",
        "signal": "check",
        "outcome": "passed",
    }
    assert captured["authorization"] == "Bearer test-key"


def test_decision_rejects_markdown():
    def handler(_):
        return httpx.Response(
            200,
            json={
                "choices": [
                    {"message": {"content": '```json\n{"decision":"related"}\n```'}}
                ]
            },
        )

    async def scenario():
        async with _client(handler) as client:
            return await client.decide("sql", "check", "passed")

    assert asyncio.run(scenario()).state == "unresolved"


def test_decision_rejects_extra_or_duplicate_keys_and_novel_values():
    payloads = [
        '{"decision":"related","confidence":0.9}',
        '{"decision":"related","decision":"unknown"}',
        '{"decision":"maybe"}',
        '["related"]',
    ]

    for content in payloads:
        def handler(_, content=content):
            return httpx.Response(
                200, json={"choices": [{"message": {"content": content}}]}
            )

        async def scenario():
            async with _client(handler) as client:
                return await client.decide("sql", "check", "passed")

        assert asyncio.run(scenario()).state == "unresolved", content


def test_decision_rejects_unknown_vocabulary_before_calling():
    calls = []

    def handler(_):
        calls.append(1)
        return httpx.Response(200, json=_decision_body("related"))

    async def scenario():
        async with _client(handler) as client:
            return await client.decide("rust", "check", "passed")

    assert asyncio.run(scenario()).state == "unresolved"
    assert calls == []


def test_priority_accepts_validated_importance_and_never_sends_raw_jd():
    items = parse_jd("SQL and caching are required.")["items"]
    captured = {}

    def handler(request):
        captured["body"] = json.loads(request.content)
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "content": json.dumps(
                                {
                                    "purpose": "jd_priority",
                                    "version": "scoring-v1",
                                    "items": [
                                        {"index": index, "importance": "core"}
                                        for index in range(len(items))
                                    ],
                                }
                            )
                        }
                    }
                ]
            },
        )

    async def scenario():
        async with _client(handler) as client:
            return await client.priorities(items)

    result = asyncio.run(scenario())

    assert result.state == "ok"
    assert result.http_status == 200
    assert result.priorities == [5 for _ in items]
    assert result.importances == ["core" for _ in items]
    user_payload = json.loads(captured["body"]["messages"][1]["content"])
    assert user_payload == priority_request(items)
    assert "SQL and caching are required." not in captured["body"]["messages"][1][
        "content"
    ]


def test_priority_rejects_weights_and_count_mismatch():
    items = parse_jd("SQL and caching are required.")["items"]
    payloads = [
        {
            "purpose": "jd_priority",
            "version": "scoring-v1",
            "items": [
                {"index": index, "importance": "core", "weight": 100}
                for index in range(len(items))
            ],
        },
        {
            "purpose": "jd_priority",
            "version": "scoring-v1",
            "items": [{"index": 0, "importance": "core"}],
        },
        {
            "purpose": "jd_priority",
            "version": "scoring-v1",
            "items": [
                {"index": index, "importance": "unclear"}
                for index in reversed(range(len(items)))
            ],
        },
    ]

    for payload in payloads:
        def handler(_, payload=payload):
            return httpx.Response(
                200,
                json={"choices": [{"message": {"content": json.dumps(payload)}}]},
            )

        async def scenario():
            async with _client(handler) as client:
                return await client.priorities(items)

        assert asyncio.run(scenario()).state == "unresolved", payload


def test_missing_key_is_disabled_without_network():
    calls = []

    def handler(_):
        calls.append(1)
        return httpx.Response(200, json=_decision_body("related"))

    async def scenario():
        async with _client(handler, api_key="") as client:
            return await client.decide("sql", "check", "passed")

    assert asyncio.run(scenario()).state == "disabled"
    assert calls == []


def test_configured_model_is_sent_as_configured_without_fallback():
    for configured in (
        "deepseek/deepseek-v4.1-flash-1214",
        "z-ai/glm-5.3:free",
        "google/gemma-4-26b-a4b-it:free",
    ):
        captured = {}
        calls = []

        def handler(request, captured=captured, calls=calls):
            calls.append(1)
            captured["body"] = json.loads(request.content)
            return httpx.Response(200, json=_decision_body("related"))

        async def scenario():
            async with _client(handler, model=configured) as client:
                return await client.decide("sql", "check", "passed")

        result = asyncio.run(scenario())
        assert result.state == "ok"
        assert result.decision == "related"
        assert calls == [1]
        assert captured["body"]["model"] == configured


def test_blank_model_is_unresolved_without_network():
    calls = []

    def handler(_):
        calls.append(1)
        return httpx.Response(200, json=_decision_body("related"))

    async def scenario():
        async with _client(handler, model="   ") as client:
            return await client.decide("sql", "check", "passed")

    assert asyncio.run(scenario()).state == "unresolved"
    assert calls == []


def test_client_reads_the_configured_settings_model_by_default():
    from app.config import Settings, settings

    captured = {}

    def handler(request):
        captured["body"] = json.loads(request.content)
        return httpx.Response(200, json=_decision_body("related"))

    async def scenario():
        async with OpenRouterClient(
            api_key="test-key", transport=httpx.MockTransport(handler)
        ) as client:
            return await client.decide("sql", "check", "passed")

    result = asyncio.run(scenario())
    assert result.state == "ok"
    assert captured["body"]["model"] == settings.openrouter_model
    assert captured["body"]["model"]
    assert Settings.model_fields["openrouter_model"].default == MODEL_ID


def test_default_transport_binds_ipv4_and_custom_transport_is_preserved():
    async def default_transport():
        async with OpenRouterClient(api_key="test-key") as client:
            return client._client._transport._pool._local_address

    assert asyncio.run(default_transport()) == "0.0.0.0"

    custom = httpx.MockTransport(lambda _: httpx.Response(200))
    async def custom_transport():
        async with OpenRouterClient(
            api_key="test-key", transport=custom
        ) as client:
            return client._client._transport is custom

    assert asyncio.run(custom_transport()) is True


def test_http_failure_is_unresolved_with_status():
    def handler(_):
        return httpx.Response(502, text="upstream failed")

    async def scenario():
        async with _client(handler) as client:
            return await client.decide("sql", "check", "passed")

    result = asyncio.run(scenario())
    assert result.state == "unresolved"
    assert result.http_status == 502


def test_observation_mapping_skips_streams_outside_the_vocabulary():
    from app.collection.decision_map import decision_pair

    assert decision_pair(
        {"stream": "workflow", "facts": {"action": "test", "result": "pass"}}
    ) == ("test_run", "passed")
    assert decision_pair(
        {"stream": "workflow", "facts": {"action": "edit", "result": "complete"}}
    ) == ("workflow", "observed")
    assert decision_pair(
        {"stream": "changes", "facts": {"state": "merged"}}
    ) == ("change", "merged")
    assert decision_pair(
        {"stream": "reviews", "facts": {"state": "approved"}}
    ) == ("review", "reviewed")
    assert decision_pair(
        {"stream": "checks", "facts": {"result": "fail"}}
    ) == ("check", "failed")
    assert decision_pair(
        {"stream": "submissions", "facts": {"verdict": "accepted"}}
    ) == ("submission", "accepted")
    assert decision_pair(
        {"stream": "versions", "facts": {"artifact_type": "model"}}
    ) == ("model", "observed")
    assert decision_pair({"stream": "checks", "facts": {}}) == ("check", "unknown")
    for stream in ("projects", "commits", "sessions", "metrics"):
        assert decision_pair({"stream": stream, "facts": {}}) is None
    assert decision_pair(
        {"stream": "versions", "facts": {"artifact_type": "dataset"}}
    ) is None
