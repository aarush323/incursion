"""POST /roles/weights wiring: validated model decisions feed the preview.

The OpenRouter client is faked at the transport boundary so no request
leaves the process. The endpoint recomputes priorities from the sanitized
JD cues; the fallback cue mapping is used only when inference is
unavailable, never to invent or silently replace a successful response.
"""

import asyncio
import json
from types import SimpleNamespace

import httpx

from app import employer
from app.employer import WeightDecision, WeightPreview
from app.inference.jev import IMPORTANCES, MODEL, JevClient
from app.scoring import sanitized_cues

MANAGER = SimpleNamespace(kind="manager")
JD = "You will own debugging for our payments service and lead SQL schema migrations."
CUE_SKILLS = [item["skill"] for item in sanitized_cues(JD)["items"]]


def _priority_client(importance_by_skill):
    def handler(request):
        body = json.loads(request.content)
        choice = importance_by_skill[body["state"]["skill"]]
        return httpx.Response(
            200,
            json={
                "model": MODEL,
                "answers": {
                    "importance": {
                        "type": "choice",
                        "choice": choice,
                        "confidence": 1,
                        "probabilities": {v: float(choice == v) for v in IMPORTANCES},
                    }
                },
            },
        )

    return JevClient(api_key="test-key", transport=httpx.MockTransport(handler))


def _body(*rows):
    return WeightPreview(jd=JD, rows=[WeightDecision(**row) for row in rows])


def test_endpoint_applies_model_decisions_and_preserves_locks(monkeypatch):
    client = _priority_client({"debugging": "core", "sql": "important"})
    monkeypatch.setattr("app.inference.jev.JevClient", lambda **_: client)
    body = _body(
        {"skill": "debugging", "locked": True, "current": 40},
        {"skill": "sql", "locked": False, "current": 60},
    )

    result = asyncio.run(employer.weights(body, MANAGER))

    assert result["state"] == "ready"
    weights = {row["skill"]: row["weight"] for row in result["rows"]}
    assert weights == {"debugging": 40, "sql": 60}
    assert sum(weights.values()) == 100


def test_endpoint_leaves_unclear_skills_for_the_author(monkeypatch):
    client = _priority_client({"debugging": "core", "sql": "unclear"})
    monkeypatch.setattr("app.inference.jev.JevClient", lambda **_: client)
    body = _body(
        {"skill": "debugging", "locked": False, "current": 50},
        {"skill": "sql", "locked": False, "current": 50},
    )

    result = asyncio.run(employer.weights(body, MANAGER))

    assert result["state"] == "stuck"
    assert result["rows"] is None
    assert result["unresolved"] == ["sql"]


def test_confirmed_priorities_are_authoritative_without_a_second_model_call(
    monkeypatch,
):
    def unexpected():
        raise AssertionError("Confirmed preview called the provider")

    monkeypatch.setattr("app.inference.jev.JevClient", unexpected)
    body = _body({"skill": "sql", "priority": 5}, {"skill": "debugging", "priority": 1})
    result = asyncio.run(employer.weights(body, MANAGER))
    assert result["inference"] == "confirmed"
    assert {row["skill"]: row["weight"] for row in result["rows"]} == {
        "sql": 83,
        "debugging": 17,
    }
