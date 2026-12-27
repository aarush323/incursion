"""Jev Decision API adapter for the core closed inference contracts.

One fixed choice model, one fixed question per call. Only sanitized contract
values leave the process: the decision pair for relevance and the four role
cues for JD importance. There is no fallback model and no synthesized answer;
a missing key, transport failure or off-contract output stays disabled or
unresolved. Jev probabilities and confidence are validated
but never used: deterministic validation and scoring consume only the discrete
choice.
"""

from __future__ import annotations

import asyncio
import secrets
from typing import Self

import httpx

from ..config import settings
from ..scoring.importance import (
    IMPORTANCE_ENUMS,
    priority_request,
    validate_priority_response,
)
from ..scoring.taxonomy import ScoringError
from .client import (
    DECISION_SYSTEM,
    DECISIONS,
    OUTCOMES,
    SIGNALS,
    SKILLS,
    DecisionResult,
    PriorityResult,
    _strict_json,
)

ENDPOINT = "https://openrouter.ai/api/alpha/decisions"
MODEL = "typesafe/jev-1.13"
DECISION_QUESTION = "relevance"
PRIORITY_QUESTION = "importance"
IMPORTANCES: tuple[str, ...] = tuple(sorted(IMPORTANCE_ENUMS))

_DECISION_CRITERIA = {
    "related": "The observation is relevant to the skill.",
    "unrelated": "The observation is not relevant to the skill.",
    "unknown": "The observation cannot be judged from the supplied values.",
}
_PRIORITY_CRITERIA = {
    "core": "Central requirement of the role.",
    "important": "Clearly requested but not central.",
    "supporting": "Minor or optional requirement.",
    "unclear": "The cues do not determine an importance.",
}
_PRIORITY_INSTRUCTIONS = (
    "Assign one importance to the requirement in the state. Return exactly one "
    "listed choice; use unclear when the cues do not decide."
)
_ANSWER_KEYS = {"type", "choice", "probabilities", "confidence"}


def _probability(value: object) -> bool:
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and 0 <= value <= 1
    )


def _answer(payload: object, question: str, options: tuple[str, ...]) -> str | None:
    """Return the single validated choice, or None for any off-contract shape."""
    if not isinstance(payload, dict):
        return None
    if set(payload) - {"model", "answers", "usage", "id", "provider"}:
        return None
    if payload.get("model") not in (MODEL, MODEL + "-20260917"):
        return None
    answers = payload.get("answers")
    if not isinstance(answers, dict) or set(answers) != {question}:
        return None
    item = answers[question]
    if not isinstance(item, dict) or set(item) != _ANSWER_KEYS:
        return None
    if item["type"] != "choice":
        return None
    choice = item["choice"]
    if not isinstance(choice, str) or choice not in options:
        return None
    probabilities = item["probabilities"]
    if not isinstance(probabilities, dict) or set(probabilities) != set(options):
        return None
    if not all(_probability(value) for value in probabilities.values()):
        return None
    if not _probability(item["confidence"]):
        return None
    return choice


class JevClient:
    """Decision API client for the relevance and JD importance contracts.

    Construct with the site key and an optional test transport. Remote calls
    default to an IPv4 local address so OpenRouter's alpha endpoint does not
    stall on an IPv6 fallback. Calls made outside the async context manager
    resolve to unresolved without a request.
    """

    def __init__(
        self,
        api_key: str | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
        timeout: float = 20.0,
    ) -> None:
        self._api_key = settings.openrouter_api_key if api_key is None else api_key
        self._transport = transport
        self._timeout = timeout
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

    async def _post(
        self,
        state: dict,
        *,
        question: str,
        instructions: str,
        criteria: dict[str, str],
        options: tuple[str, ...],
    ) -> tuple[int | None, str | None]:
        client = self._client
        if client is None:
            return None, None
        body = {
            "model": MODEL,
            "state": state,
            "questions": {
                question: {
                    "type": "choice",
                    "instructions": instructions,
                    "criteria": criteria,
                }
            },
        }
        try:
            response = await client.post(
                ENDPOINT,
                headers={
                    "Authorization": f"Bearer {self._api_key}",
                    "Idempotency-Key": secrets.token_hex(16),
                },
                json=body,
            )
        except httpx.HTTPError:
            return None, None
        if response.status_code != 200:
            return response.status_code, None
        parsed = _strict_json(response.text)
        if parsed is None:
            return response.status_code, None
        return response.status_code, _answer(parsed, question, options)

    async def decide(self, skill: str, signal: str, outcome: str) -> DecisionResult:
        if not self.enabled:
            return DecisionResult("disabled")
        if skill not in SKILLS or signal not in SIGNALS or outcome not in OUTCOMES:
            return DecisionResult("unresolved")
        status, choice = await self._post(
            {"skill": skill, "signal": signal, "outcome": outcome},
            question=DECISION_QUESTION,
            instructions=DECISION_SYSTEM,
            criteria=_DECISION_CRITERIA,
            options=DECISIONS,
        )
        if choice is None:
            return DecisionResult("unresolved", status)
        return DecisionResult("ok", status, choice)

    async def priorities(self, items: list[dict]) -> PriorityResult:
        if not self.enabled:
            return PriorityResult("disabled")
        try:
            request = priority_request(items)
        except ScoringError:
            return PriorityResult("unresolved")
        if not request["items"]:
            return PriorityResult("ok", priorities=[], importances=[])
        importances: list[str] = []
        status: int | None = None

        async def classify(state: dict) -> tuple[int | None, str | None]:
            return await self._post(
                state,
                question=PRIORITY_QUESTION,
                instructions=_PRIORITY_INSTRUCTIONS,
                criteria=_PRIORITY_CRITERIA,
                options=IMPORTANCES,
            )

        # Preserve canonical order even when independent decisions finish out of order.
        try:
            async with asyncio.timeout(65):
                for start in range(0, len(items), 4):
                    group = request["items"][start : start + 4]
                    answers = await asyncio.gather(*(classify(item) for item in group))
                    for answer_status, choice in answers:
                        if answer_status is not None:
                            status = answer_status
                        if choice is None:
                            return PriorityResult("unresolved", answer_status)
                        importances.append(choice)
        except TimeoutError:
            return PriorityResult("unresolved")
        response = {
            "purpose": request["purpose"],
            "version": request["version"],
            "items": [
                {"index": index, "importance": importance}
                for index, importance in enumerate(importances)
            ],
        }
        try:
            priorities = validate_priority_response(response, len(items))
        except ScoringError:
            return PriorityResult("unresolved", status)
        return PriorityResult("ok", status, priorities, importances)
