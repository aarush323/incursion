import asyncio
import copy
import json

import httpx
import pytest

from app.inference.client import OpenRouterClient
from app.inference.query import (
    PLAN_VERSION,
    QueryPlanRun,
    QueryRun,
    bind_statuses,
    clause_tokens,
    plan_query,
    query_cues,
    query_graph,
    query_plan_graph,
    validate_query_plan,
)
from app.scoring.matching import plan as deterministic_plan


@pytest.mark.parametrize(
    ("reply", "accepted"),
    [
        ({"statuses": ["demonstrated", "unknown"]}, True),
        ({"statuses": ["unknown", "demonstrated"]}, False),
        ({"statuses": ["unknown"]}, False),
        ({"statuses": ["demonstrated", "unknown"], "sort": "coverage"}, False),
        ({"statuses": ["demonstrated", "invented"]}, False),
    ],
)
def test_filter_binding_never_transmits_text_or_changes_predicates(reply, accepted):
    clauses = clause_tokens("Internal Canary: demonstrated SQL and unknown debugging")

    def handle(request):
        messages = json.loads(request.content)["messages"]
        assert "Canary" not in json.dumps(messages)
        assert json.loads(messages[1]["content"]) == {
            "clauses": [["demonstrated", "sql"], ["unknown", "debugging"]]
        }
        return httpx.Response(
            200, json={"choices": [{"message": {"content": json.dumps(reply)}}]}
        )

    async def exercise():
        async with OpenRouterClient(
            api_key="test", transport=httpx.MockTransport(handle)
        ) as client:
            run = QueryRun(clauses, client)
            await query_graph.ainvoke({"phase": "start"}, context=run)
            return run

    run = asyncio.run(exercise())
    assert run.response is None
    assert run.statuses == (reply["statuses"] if accepted else None)
    assert run.source == ("model" if accepted else "unresolved")


def test_no_consent_no_model():
    assert asyncio.run(bind_statuses([["unknown", "sql"]], False)) == ("local", None)


def _client(handler, *, api_key="test-key", model="test/model"):
    return OpenRouterClient(
        api_key=api_key,
        model=model,
        transport=httpx.MockTransport(handler),
        retry_delay=0,
    )


def _reply(payload):
    return {"choices": [{"message": {"content": json.dumps(payload)}}]}


def _model_plan(
    *,
    intent="list",
    skills=None,
    join="all",
    min_coverage=None,
    cutoff_state="any",
    sort=None,
    direction="desc",
):
    return {
        "purpose": "query_plan",
        "version": PLAN_VERSION,
        "intent": intent,
        "skills": skills or [],
        "join": join,
        "min_coverage": min_coverage,
        "cutoff_state": cutoff_state,
        "sort": sort,
        "direction": direction,
    }


def _skill(skill, status):
    return {"skill": skill, "min_level": None, "status": status}


def test_query_plan_interprets_natural_language_from_sanitized_cues_only():
    question = (
        "Internal Canary: show candidates with demonstrated SQL and "
        "coverage above 60% who meet the cutoff"
    )
    requirements = [{"skill": "sql"}, {"skill": "debugging"}]
    reply = _model_plan(
        skills=[_skill("sql", "demonstrated")],
        min_coverage=60,
        cutoff_state="meets",
    )
    captured = {}

    def handler(request):
        body = json.loads(request.content)
        sent = json.loads(body["messages"][1]["content"])
        captured["body"] = body
        captured["sent"] = sent
        return httpx.Response(200, json=_reply(reply))

    async def scenario():
        async with _client(handler) as client:
            return await plan_query(question, requirements, client=client)

    result = asyncio.run(scenario())

    assert result["state"] == "ready"
    assert result["inference"] == "model"
    assert result["plan"] == {
        "intent": "list",
        "skills": [_skill("sql", "demonstrated")],
        "join": "all",
        "min_coverage": 60,
        "cutoff_state": "meets",
        "sort": None,
        "direction": "desc",
    }
    sent = captured["sent"]
    assert captured["body"]["model"] == "test/model"
    assert "Canary" not in json.dumps(captured["body"]["messages"])
    assert "candidates" not in json.dumps(captured["body"]["messages"])
    assert set(sent) == {
        "purpose",
        "version",
        "locale",
        "mentioned_skills",
        "qualifiers",
        "status_cues",
        "intent_cues",
        "join_cues",
        "coverage_bounds",
        "level_cues",
        "cutoff_cues",
        "sort_cues",
        "direction_cues",
    }
    assert sent["mentioned_skills"] == ["sql"]
    assert sent["qualifiers"] == [["demonstrated", "sql"]]
    assert sent["status_cues"] == [{"skill": "sql", "status": "demonstrated"}]
    assert sent["intent_cues"] == ["list"]
    assert sent["join_cues"] == ["all"]
    assert sent["coverage_bounds"] == [60]
    assert sent["level_cues"] == []
    assert sent["cutoff_cues"] == ["meets"]
    assert sent["sort_cues"] == []
    assert sent["direction_cues"] == ["desc"]
    assert sent["locale"] == "en"


def test_query_plan_resolves_mixed_qualifiers_without_raw_text():
    question = "Internal Canary: demonstrated SQL and unknown debugging"
    requirements = [{"skill": "sql"}, {"skill": "debugging"}]
    reply = _model_plan(
        skills=[_skill("sql", "demonstrated"), _skill("debugging", "unknown")]
    )
    captured = {}

    def handler(request):
        sent = json.loads(
            json.loads(request.content)["messages"][1]["content"]
        )
        captured["sent"] = sent
        assert "Canary" not in json.dumps(request.content.decode())
        return httpx.Response(200, json=_reply(reply))

    async def scenario():
        async with _client(handler) as client:
            return await plan_query(question, requirements, client=client)

    result = asyncio.run(scenario())
    assert result["inference"] == "model"
    assert result["plan"]["skills"] == [
        _skill("sql", "demonstrated"),
        _skill("debugging", "unknown"),
    ]
    assert captured["sent"]["qualifiers"] == [
        ["demonstrated", "sql"],
        ["unknown", "debugging"],
    ]
    assert captured["sent"]["status_cues"] == [
        {"skill": "sql", "status": "demonstrated"},
        {"skill": "debugging", "status": "unknown"},
    ]


def test_query_plan_allows_model_to_resolve_cues_deterministic_parser_left_neutral():
    requirements = [{"skill": "sql"}]

    for question, reply, expected in (
        (
            "candidates with SQL who pass the bar",
            _model_plan(
                skills=[_skill("sql", "demonstrated")], cutoff_state="meets"
            ),
            {"cutoff_state": "meets", "sort": None},
        ),
        (
            "candidates with SQL, highest coverage first",
            _model_plan(
                skills=[_skill("sql", "demonstrated")], sort="coverage"
            ),
            {"cutoff_state": "any", "sort": "coverage"},
        ),
    ):
        captured = {}

        def handler(request, reply=reply, captured=captured):
            captured["sent"] = json.loads(
                json.loads(request.content)["messages"][1]["content"]
            )
            return httpx.Response(200, json=_reply(reply))

        async def scenario():
            async with _client(handler) as client:
                return await plan_query(question, requirements, client=client)

        result = asyncio.run(scenario())
        assert result["inference"] == "model", question
        assert result["plan"]["cutoff_state"] == expected["cutoff_state"]
        assert result["plan"]["sort"] == expected["sort"]
        if "bar" in question:
            assert captured["sent"]["cutoff_cues"] == ["meets"]
        else:
            assert captured["sent"]["sort_cues"] == ["coverage"]


def test_query_plan_attaches_server_owned_compare_aliases_without_sending_them():
    question = "compare SQL and debugging"
    requirements = [{"skill": "sql"}, {"skill": "debugging"}]
    aliases = ["alias-one", "alias-two"]
    captured = {}

    def handler(request):
        captured["messages"] = json.dumps(
            json.loads(request.content)["messages"]
        )
        return httpx.Response(
            200,
            json=_reply(
                _model_plan(
                    intent="compare",
                    skills=[_skill("sql", "any"), _skill("debugging", "any")],
                )
            ),
        )

    async def scenario():
        async with _client(handler) as client:
            return await plan_query(
                question,
                requirements,
                selected_aliases=aliases,
                client=client,
            )

    result = asyncio.run(scenario())
    assert result["inference"] == "model"
    assert result["plan"]["intent"] == "compare"
    assert result["plan"]["aliases"] == aliases
    assert "alias-one" not in captured["messages"]
    assert "alias-two" not in captured["messages"]
    assert "compare SQL and debugging" not in captured["messages"]


@pytest.mark.parametrize(
    "question",
    [
        "find candidates named Alice with SQL",
        "candidates from that college with SQL",
        "show notes for candidates with SQL",
        "candidates by gender with SQL",
        "candidates with SQL at candidate@example.com",
        "candidates with SQL at https://example.com/profile",
        "hire the candidate with SQL",
    ],
)
def test_query_plan_refuses_protected_and_pii_requests_without_model_call(question):
    calls = []

    def handler(_):
        calls.append(1)
        return httpx.Response(200, json=_reply(_model_plan(skills=[])))

    async def scenario():
        async with _client(handler) as client:
            return await plan_query(question, [{"skill": "sql"}], client=client)

    result = asyncio.run(scenario())
    assert result["state"] == "refused", question
    assert result["plan"] is None
    assert result["inference"] == "local"
    assert calls == []


def test_query_plan_clarifies_ambiguous_queries_without_model_call():
    calls = []

    def handler(_):
        calls.append(1)
        return httpx.Response(200, json=_reply(_model_plan(skills=[])))

    async def scenario():
        async with _client(handler) as client:
            return await plan_query(
                "best SQL candidates", [{"skill": "sql"}], client=client
            )

    result = asyncio.run(scenario())
    assert result["state"] == "clarify"
    assert result["explanation_key"] == "clarify_criterion"
    assert result["inference"] == "local"
    assert calls == []


def test_query_plan_rejects_introduced_removed_or_novel_constraints():
    question = "candidates with demonstrated SQL and coverage above 60% who meet the cutoff"
    requirements = [{"skill": "sql"}, {"skill": "debugging"}]
    valid = _model_plan(
        skills=[_skill("sql", "demonstrated")],
        min_coverage=60,
        cutoff_state="meets",
    )
    wrong_status = copy.deepcopy(valid)
    wrong_status["skills"][0]["status"] = "any"
    wrong_level = copy.deepcopy(valid)
    wrong_level["skills"][0]["min_level"] = 2
    mutations = [
        {**copy.deepcopy(valid), "skills": [*valid["skills"], _skill("debugging", "any")]},
        {**copy.deepcopy(valid), "skills": []},
        wrong_status,
        wrong_level,
        {**copy.deepcopy(valid), "min_coverage": 90},
        {**copy.deepcopy(valid), "min_coverage": None},
        {**copy.deepcopy(valid), "cutoff_state": "any"},
        {**copy.deepcopy(valid), "cutoff_state": "below"},
        {**copy.deepcopy(valid), "join": "any"},
        {**copy.deepcopy(valid), "intent": "summarize"},
        {**copy.deepcopy(valid), "sort": "coverage"},
        {**copy.deepcopy(valid), "direction": "asc"},
        {**copy.deepcopy(valid), "aliases": ["a", "b"]},
        {**copy.deepcopy(valid), "sql": "SELECT * FROM users"},
        {**copy.deepcopy(valid), "purpose": "other"},
        {**copy.deepcopy(valid), "version": "other"},
        "not an object",
    ]

    for payload in mutations:
        calls = []

        def handler(_, payload=payload, calls=calls):
            calls.append(1)
            return httpx.Response(200, json=_reply(payload))

        async def scenario():
            async with _client(handler) as client:
                return await plan_query(question, requirements, client=client)

        result = asyncio.run(scenario())
        assert result["inference"] == "unresolved", payload
        assert result["state"] == "ready"
        assert result["plan"]["skills"] == [_skill("sql", "demonstrated")]
        assert result["plan"]["min_coverage"] == 60
        assert result["plan"]["cutoff_state"] == "meets"
        assert len(calls) == 1


def test_query_plan_falls_back_explicitly_when_disabled_failed_or_not_requested():
    question = "candidates with SQL and coverage above 60%"
    requirements = [{"skill": "sql"}]
    expected = deterministic_plan(question, requirements)

    def failure(_):
        return httpx.Response(503, text="upstream")

    async def failed():
        async with _client(failure) as client:
            return await plan_query(question, requirements, client=client)

    result = asyncio.run(failed())
    assert result["inference"] == "unresolved"
    assert result["state"] == "ready"
    assert result["plan"] == expected["plan"]

    calls = []

    def handler(_):
        calls.append(1)
        return httpx.Response(200, json=_reply(_model_plan(skills=[])))

    async def disabled():
        async with _client(handler, api_key="") as client:
            return await plan_query(question, requirements, client=client)

    result = asyncio.run(disabled())
    assert result["inference"] == "disabled"
    assert result["state"] == "ready"
    assert result["plan"] == expected["plan"]
    assert calls == []

    async def local():
        async with _client(handler) as client:
            return await plan_query(
                question, requirements, requested=False, client=client
            )

    result = asyncio.run(local())
    assert result["inference"] == "local"
    assert result["plan"] == expected["plan"]
    assert calls == []


def test_query_plan_graph_is_compiled_without_checkpointing():
    assert query_plan_graph.checkpointer is None
    assert query_graph.checkpointer is None
    assert QueryPlanRun is not None
    assert callable(query_cues)
    assert callable(validate_query_plan)
