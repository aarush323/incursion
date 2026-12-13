import asyncio
import json

import httpx
import pytest

from app.inference.client import OpenRouterClient
from app.inference.query import QueryRun, bind_statuses, clause_tokens, query_graph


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
