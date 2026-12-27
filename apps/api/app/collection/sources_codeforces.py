"""Codeforces live connector (Module 01, platform authority).

Reads the documented public endpoints for one handle: user.status for
submissions and user.rating for rating changes. With a token
("apiKey:apiSecret") every call is signed per the apiHelp method; ownership
is set to confirmed only after a signed call restricted to the key owner's
own account succeeds (includeSources=true is requested with count=1 and the
response is discarded immediately, never stored).

The documented limit is one call per two seconds; a Pacer enforces it and a
FAILED "Call limit exceeded" surfaces as rate_limited.
"""

from __future__ import annotations

import hashlib
import random
import re
import string
import time as _time
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlparse

import httpx

from . import sources_common as common

BASE_URL = "https://codeforces.com/api"
CALL_INTERVAL = 2.0
PAGE_SIZE = 100
OVERLAP = 10
MAX_PAGES = 20

_pacer = common.Pacer(CALL_INTERVAL)

_VERDICTS = {
    "OK": "accepted",
    "WRONG_ANSWER": "wrong",
    "PRESENTATION_ERROR": "wrong",
    "PARTIAL": "wrong",
    "CHALLENGED": "wrong",
    "TIME_LIMIT_EXCEEDED": "timeout",
    "IDLENESS_LIMIT_EXCEEDED": "timeout",
    "RUNTIME_ERROR": "runtime",
    "MEMORY_LIMIT_EXCEEDED": "runtime",
    "SKIPPED": "skipped",
}
_NON_FINAL_VERDICTS = {"TESTING"}

_PARTICIPANT_KINDS = {
    "CONTESTANT": "contest",
    "PRACTICE": "practice",
    "VIRTUAL": "virtual",
    "MANAGER": "unofficial",
    "OUT_OF_COMPETITION": "unofficial",
}

_TAGS = {"dp", "math", "trees", "graphs", "arrays"}

_LANGUAGE_PREFIXES = (
    ("cpp", ("gnu c++", "clang")),
    ("python", ("python", "pypy")),
    ("java", ("java",)),
    ("go", ("go",)),
    ("rust", ("rust",)),
    ("javascript", ("javascript", "node.js")),
)

_HANDLE_RE = re.compile(r"^[A-Za-z0-9._-]{1,24}$")


def parse_locator(locator: str) -> str:
    value = locator.strip()
    if "://" in value:
        parsed = urlparse(value)
        if parsed.hostname not in {"codeforces.com", "www.codeforces.com", "codeforces.ru", "codeforces.net"}:
            raise ValueError(f"not a Codeforces URL: {locator!r}")
        parts = [part for part in parsed.path.split("/") if part]
        if len(parts) != 2 or parts[0] != "profile":
            raise ValueError(f"expected a Codeforces profile URL, got {locator!r}")
        value = parts[1]
    if not _HANDLE_RE.fullmatch(value):
        raise ValueError(f"invalid Codeforces handle {locator!r}")
    return value


def _sign(method: str, api_key: str, api_secret: str, params: dict[str, Any]) -> dict[str, Any]:
    signed = {**params, "apiKey": api_key, "time": str(int(_time.time()))}
    sorted_params = "&".join(f"{key}={signed[key]}" for key in sorted(signed))
    rand = "".join(random.choices(string.ascii_letters + string.digits, k=6))
    digest = hashlib.sha512(f"{rand}/{method}?{sorted_params}#{api_secret}".encode("utf-8")).hexdigest()
    return {**signed, "apiSig": rand + digest}


def _language(raw: Any) -> str:
    if not isinstance(raw, str):
        return "other"
    lowered = raw.lower()
    for mapped, prefixes in _LANGUAGE_PREFIXES:
        if any(lowered.startswith(prefix) for prefix in prefixes):
            return mapped
    return "other"


def _tags(raw: Any) -> list[str]:
    if not isinstance(raw, list):
        return []
    return sorted({tag if tag in _TAGS else "other" for tag in raw if isinstance(tag, str)})


def _team(author: dict[str, Any]) -> bool | None:
    members = author.get("members") if isinstance(author, dict) else None
    if not isinstance(members, list) or not members:
        return None
    return len(members) > 1


async def _call(
    client: httpx.AsyncClient,
    method: str,
    params: dict[str, Any],
    token_parts: tuple[str, str] | None,
    gaps: common.GapSet,
) -> Any | None:
    if token_parts is not None:
        params = _sign(method, token_parts[0], token_parts[1], params)
    await _pacer.wait()
    try:
        response = await client.get(f"/{method}", params=params)
    except httpx.TimeoutException:
        gaps.add("timeout")
        return None
    except httpx.TransportError:
        gaps.add("upstream_error")
        return None
    if response.status_code == 429:
        gaps.add("rate_limited")
        return None
    if response.status_code >= 500:
        gaps.add("upstream_error")
        return None
    if response.status_code >= 400:
        gaps.add("denied")
        return None
    try:
        payload = response.json()
    except ValueError:
        gaps.add("schema_drift")
        return None
    if not isinstance(payload, dict) or payload.get("status") != "OK":
        comment = str((payload or {}).get("comment", "")).lower()
        if "call limit exceeded" in comment:
            gaps.add("rate_limited")
        elif "not found" in comment or "does not exist" in comment:
            gaps.add("unavailable")
        elif token_parts is not None:
            gaps.add("denied")
        else:
            gaps.add("upstream_error")
        return None
    return payload.get("result")


async def _submissions(
    client: httpx.AsyncClient,
    handle: str,
    floor: float | None,
    ceil: float,
    token_parts: tuple[str, str] | None,
    ownership: str,
    gaps: common.GapSet,
) -> list[dict[str, Any]]:
    observations: list[dict[str, Any]] = []
    seen: set[int] = set()
    offset = 1
    pages = 0
    while pages < MAX_PAGES:
        result = await _call(
            client,
            "user.status",
            {"handle": handle, "from": offset, "count": PAGE_SIZE},
            token_parts,
            gaps,
        )
        if result is None:
            break
        if not isinstance(result, list):
            gaps.add("schema_drift")
            break
        if not result:
            break
        oldest: float | None = None
        for row in result:
            if not isinstance(row, dict):
                gaps.add("schema_drift")
                continue
            submission_id = row.get("id")
            created = row.get("creationTimeSeconds")
            if not isinstance(submission_id, int) or not isinstance(created, (int, float)):
                gaps.add("invalid_record")
                continue
            if submission_id in seen:
                continue
            seen.add(submission_id)
            oldest = created if oldest is None else min(oldest, created)
            if created >= ceil:
                continue
            if floor is not None and created < floor:
                continue
            verdict = row.get("verdict")
            if verdict is None or verdict in _NON_FINAL_VERDICTS:
                continue
            mapped = _VERDICTS.get(verdict)
            drifted = mapped is None
            if drifted:
                mapped = "other"
            problem = row.get("problem")
            if not isinstance(problem, dict):
                gaps.add("invalid_record")
                continue
            index = problem.get("index")
            if not isinstance(index, str) or not index:
                gaps.add("invalid_record")
                continue
            contest_id = problem.get("contestId")
            if contest_id is not None and not isinstance(contest_id, int):
                contest_id = None
            rating = problem.get("rating")
            if drifted:
                gaps.add("schema_drift")
            problem_key = f"codeforces:problem:{contest_id or 0}:{index}"
            facts = {
                "problem_ref": common.ref(problem_key),
                "contest_ref": common.ref(f"codeforces:contest:{contest_id}") if contest_id else None,
                "verdict": mapped,
                "language": _language(row.get("programmingLanguage")),
                "difficulty": rating if isinstance(rating, int) else None,
                "tags": _tags(problem.get("tags")),
                "participant_kind": _PARTICIPANT_KINDS.get(
                    (row.get("author") or {}).get("participantType"), "unknown"
                ),
                "team": _team(row.get("author")),
            }
            observations.append(
                common.build_observation(
                    source="codeforces",
                    stream="submissions",
                    event_key=f"codeforces:submission:{submission_id}",
                    artifact_key=problem_key,
                    occurred_at=datetime.fromtimestamp(created, tz=timezone.utc),
                    authority="platform",
                    ownership=ownership,
                    facts=facts,
                )
            )
        offset = max(1, offset + PAGE_SIZE - OVERLAP)
        pages += 1
        if floor is None:
            continue
        if oldest is not None and oldest < floor:
            break
    else:
        gaps.add("truncated")
    return observations


async def _ratings(
    client: httpx.AsyncClient,
    handle: str,
    floor: float | None,
    ceil: float,
    token_parts: tuple[str, str] | None,
    ownership: str,
    gaps: common.GapSet,
) -> list[dict[str, Any]]:
    observations: list[dict[str, Any]] = []
    result = await _call(client, "user.rating", {"handle": handle}, token_parts, gaps)
    if result is None:
        return observations
    if not isinstance(result, list):
        gaps.add("schema_drift")
        return observations
    for row in result:
        if not isinstance(row, dict):
            gaps.add("schema_drift")
            continue
        contest_id = row.get("contestId")
        updated = row.get("ratingUpdateTimeSeconds")
        after = row.get("newRating")
        if not isinstance(contest_id, int) or not isinstance(updated, (int, float)):
            gaps.add("invalid_record")
            continue
        if not isinstance(after, int):
            gaps.add("invalid_record")
            continue
        if updated >= ceil or (floor is not None and updated < floor):
            continue
        before = row.get("oldRating")
        rank = row.get("rank")
        facts = {
            "contest_ref": common.ref(f"codeforces:contest:{contest_id}"),
            "before": before if isinstance(before, int) else None,
            "after": after,
            "rank": rank if isinstance(rank, int) else None,
        }
        observations.append(
            common.build_observation(
                source="codeforces",
                stream="ratings",
                event_key=f"codeforces:rating:{handle}:{contest_id}",
                artifact_key=f"codeforces:contest:{contest_id}",
                occurred_at=datetime.fromtimestamp(updated, tz=timezone.utc),
                authority="platform",
                ownership=ownership,
                facts=facts,
            )
        )
    return observations


async def collect(
    locator: str,
    token: str | None = None,
    *,
    since: float | None = None,
    until: float | None = None,
    client: httpx.AsyncClient | None = None,
) -> dict[str, Any]:
    handle = parse_locator(locator)
    ceil = until if until is not None else common.now_utc().timestamp()
    token_parts: tuple[str, str] | None = None
    if token is not None:
        api_key, separator, api_secret = token.partition(":")
        if not separator or not api_key or not api_secret:
            raise ValueError("codeforces token must be apiKey:apiSecret")
        token_parts = (api_key, api_secret)
    gaps = common.GapSet()
    ownership = "unknown"
    owns_client = client is None
    if client is None:
        client = common.make_client(base_url=BASE_URL)
    try:
        if token_parts is not None:
            check = await _call(
                client,
                "user.status",
                {"handle": handle, "from": 1, "count": 1, "includeSources": "true"},
                token_parts,
                gaps,
            )
            if check is not None:
                ownership = "confirmed"
            elif "rate_limited" not in gaps and "timeout" not in gaps:
                gaps.add("denied")
        observations = await _submissions(client, handle, since, ceil, token_parts, ownership, gaps)
        observations.extend(await _ratings(client, handle, since, ceil, token_parts, ownership, gaps))
    finally:
        if owns_client:
            await client.aclose()
    return {"observations": observations, "gaps": gaps}
