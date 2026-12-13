"""AtCoder live connector via the AtCoder Problems mirror (mirror authority).

Reads /atcoder-api/v3/user/submissions with a from_second cursor. The mirror
asks for more than one second between accesses, which a Pacer enforces. The
cursor is inclusive, so pages are deduplicated by submission id; a full page
that does not advance the cursor is cursor_stalled. Difficulty comes from
problem-models.json, kept as a raw provider decimal (null when the problem is
experimental or absent). AtCoder exposes no authentication, so ownership is
always unknown.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlparse

import httpx

from . import sources_common as common

BASE_URL = "https://kenkoooo.com"
CALL_INTERVAL = 1.1
MAX_PAGES = 100

_pacer = common.Pacer(CALL_INTERVAL)

_VERDICTS = {
    "AC": "accepted",
    "WA": "wrong",
    "TLE": "timeout",
    "RE": "runtime",
    "MLE": "runtime",
    "OLE": "runtime",
    "CE": "other",
    "IE": "other",
}
_NON_FINAL_VERDICTS = {"WJ", "WR"}

_LANGUAGE_PREFIXES = (
    ("cpp", ("c++", "gcc", "clang")),
    ("python", ("python", "pypy")),
    ("java", ("java",)),
    ("go", ("go",)),
    ("rust", ("rust",)),
    ("javascript", ("javascript", "node")),
)


def parse_locator(locator: str) -> str:
    value = locator.strip()
    if "://" in value:
        parsed = urlparse(value)
        if parsed.hostname not in {"atcoder.jp", "www.atcoder.jp"}:
            raise ValueError(f"not an AtCoder URL: {locator!r}")
        parts = [part for part in parsed.path.split("/") if part]
        if len(parts) != 2 or parts[0] != "users":
            raise ValueError(f"expected an AtCoder user URL, got {locator!r}")
        value = parts[1]
    if not value or len(value) > 32 or any(not (c.isalnum() or c in "_-") for c in value):
        raise ValueError(f"invalid AtCoder user id {locator!r}")
    return value


def _language(raw: Any) -> str:
    if not isinstance(raw, str):
        return "other"
    lowered = raw.lower()
    for mapped, prefixes in _LANGUAGE_PREFIXES:
        if any(lowered.startswith(prefix) for prefix in prefixes):
            return mapped
    return "other"


async def _difficulty_models(
    client: httpx.AsyncClient, gaps: common.GapSet
) -> dict[str, dict[str, Any]]:
    await _pacer.wait()
    try:
        response = await client.get("/atcoder/resources/problem-models.json")
    except httpx.TimeoutException:
        gaps.add("timeout")
        return {}
    except httpx.TransportError:
        gaps.add("upstream_error")
        return {}
    if response.status_code == 429:
        gaps.add("rate_limited")
        return {}
    if response.status_code >= 400:
        gaps.add("upstream_error")
        return {}
    try:
        payload = response.json()
    except ValueError:
        gaps.add("schema_drift")
        return {}
    if not isinstance(payload, dict):
        gaps.add("schema_drift")
        return {}
    return {key: value for key, value in payload.items() if isinstance(value, dict)}


def _difficulty(model: dict[str, Any] | None) -> float | None:
    if model is None or model.get("is_experimental"):
        return None
    return common.finite_number(model.get("difficulty"))


async def collect(
    locator: str,
    token: str | None = None,
    *,
    since: float | None = None,
    until: float | None = None,
    client: httpx.AsyncClient | None = None,
) -> dict[str, Any]:
    del token
    user_id = parse_locator(locator)
    ceil = until if until is not None else common.now_utc().timestamp()
    gaps = common.GapSet()
    owns_client = client is None
    if client is None:
        client = common.make_client(base_url=BASE_URL)
    observations: list[dict[str, Any]] = []
    try:
        models = await _difficulty_models(client, gaps)
        seen: set[int] = set()
        from_second = int(since) if since is not None else 0
        pages = 0
        while pages < MAX_PAGES:
            await _pacer.wait()
            try:
                response = await client.get(
                    "/atcoder/atcoder-api/v3/user/submissions",
                    params={"user": user_id, "from_second": from_second},
                )
            except httpx.TimeoutException:
                gaps.add("timeout")
                break
            except httpx.TransportError:
                gaps.add("upstream_error")
                break
            if response.status_code == 429:
                gaps.add("rate_limited")
                break
            if response.status_code == 404:
                gaps.add("unavailable")
                break
            if response.status_code >= 500:
                gaps.add("upstream_error")
                break
            if response.status_code >= 400:
                gaps.add("denied")
                break
            try:
                payload = response.json()
            except ValueError:
                gaps.add("schema_drift")
                break
            rows = payload if isinstance(payload, list) else None
            if rows is None and isinstance(payload, dict):
                rows = payload.get("submissions")
            if not isinstance(rows, list):
                gaps.add("schema_drift")
                break
            pages += 1
            stopped = False
            max_second = from_second
            for row in rows:
                if not isinstance(row, dict):
                    gaps.add("schema_drift")
                    continue
                submission_id = row.get("id")
                epoch_second = row.get("epoch_second")
                if not isinstance(submission_id, int) or not isinstance(epoch_second, (int, float)):
                    gaps.add("invalid_record")
                    continue
                max_second = max(max_second, int(epoch_second))
                if submission_id in seen:
                    continue
                if epoch_second >= ceil:
                    stopped = True
                    continue
                if since is not None and epoch_second < since:
                    continue
                seen.add(submission_id)
                result = row.get("result")
                if result is None or result in _NON_FINAL_VERDICTS:
                    continue
                mapped = _VERDICTS.get(result)
                drifted = mapped is None
                if drifted:
                    mapped = "other"
                    gaps.add("schema_drift")
                problem_id = row.get("problem_id")
                if not isinstance(problem_id, str) or not problem_id:
                    gaps.add("invalid_record")
                    continue
                contest_id = row.get("contest_id")
                if not isinstance(contest_id, str) or not contest_id:
                    contest_id = None
                facts = {
                    "problem_ref": common.ref(f"atcoder:problem:{problem_id}"),
                    "contest_ref": common.ref(f"atcoder:contest:{contest_id}") if contest_id else None,
                    "verdict": mapped,
                    "language": _language(row.get("language")),
                    "difficulty": _difficulty(models.get(problem_id)),
                    "tags": [],
                    "participant_kind": None,
                    "team": None,
                }
                observations.append(
                    common.build_observation(
                        source="atcoder",
                        stream="submissions",
                        event_key=f"atcoder:submission:{submission_id}",
                        artifact_key=f"atcoder:problem:{problem_id}",
                        occurred_at=datetime.fromtimestamp(epoch_second, tz=timezone.utc),
                        authority="mirror",
                        ownership="unknown",
                        facts=facts,
                    )
                )
            if stopped:
                break
            if len(rows) >= 500:
                if max_second <= from_second:
                    gaps.add("cursor_stalled")
                    break
                from_second = max_second
            else:
                break
        else:
            gaps.add("truncated")
    finally:
        if owns_client:
            await client.aclose()
    return {"observations": observations, "gaps": gaps}
