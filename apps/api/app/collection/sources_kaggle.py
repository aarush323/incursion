"""Kaggle live connector (platform authority, narrow scope).

Uses the documented REST endpoints under /api/v1 with Basic auth from a
"username:key" token: kernels list (versions snapshot of the current
version only), competitions list (rank metric) and the token owner's
submissions per entered competition (public/private score metrics). Kaggle
does not expose kernel version history, so parent_ref stays null and the
stream records missing_field. Scores never carry a revision_ref. A team
rank does not establish individual contribution, so rank observations keep
ownership unknown.
"""

from __future__ import annotations

import base64
from typing import Any
from urllib.parse import urlparse

import httpx

from . import sources_common as common

BASE_URL = "https://www.kaggle.com/api/v1"
PAGE_SIZE = 100
MAX_KERNEL_PAGES = 50
MAX_SUBMISSION_COMPETITIONS = 20
MAX_SUBMISSION_PAGES = 50

_ALLOWED_HOSTS = {"www.kaggle.com", "kaggle.com"}


def parse_locator(locator: str) -> str:
    value = locator.strip()
    if "://" in value:
        parsed = urlparse(value)
        if parsed.hostname not in _ALLOWED_HOSTS:
            raise ValueError(f"not a Kaggle URL: {locator!r}")
        parts = [part for part in parsed.path.split("/") if part]
        if len(parts) != 1:
            raise ValueError(f"expected a Kaggle profile URL, got {locator!r}")
        value = parts[0]
    if not value or len(value) > 32 or not (value[0].isalnum()):
        raise ValueError(f"invalid Kaggle username {locator!r}")
    if any(not (c.isalnum() or c in "._-") for c in value):
        raise ValueError(f"invalid Kaggle username {locator!r}")
    return value


async def _rows(
    client: httpx.AsyncClient,
    url: str,
    params: dict[str, Any],
    headers: dict[str, str],
    gaps: common.GapSet,
) -> list[dict[str, Any]] | None:
    try:
        response = await client.get(url, params=params, headers=headers)
    except httpx.TimeoutException:
        gaps.add("timeout")
        return None
    except httpx.TransportError:
        gaps.add("upstream_error")
        return None
    if response.status_code == 429:
        gaps.add("rate_limited")
        return None
    if response.status_code in (401, 403):
        gaps.add("denied")
        return None
    if response.status_code == 404:
        gaps.add("unavailable")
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
    rows = payload if isinstance(payload, list) else None
    if rows is None and isinstance(payload, dict):
        rows = payload.get("items", payload.get("kernels", payload.get("submissions")))
    if not isinstance(rows, list):
        gaps.add("schema_drift")
        return None
    if not all(isinstance(row, dict) for row in rows):
        gaps.add("schema_drift")
        return None
    return rows


async def _kernels(
    client: httpx.AsyncClient,
    username: str,
    authenticated_user: str | None,
    floor: float | None,
    ceil: float,
    headers: dict[str, str],
    gaps: common.GapSet,
) -> list[dict[str, Any]]:
    observations: list[dict[str, Any]] = []
    page = 1
    while page <= MAX_KERNEL_PAGES:
        rows = await _rows(
            client,
            "/kernels/list",
            {"page": page, "pageSize": PAGE_SIZE, "user": username, "sortBy": "dateCreated"},
            headers,
            gaps,
        )
        if rows is None:
            break
        for row in rows:
            kernel_ref = row.get("ref")
            if not isinstance(kernel_ref, str) or not kernel_ref:
                gaps.add("invalid_record")
                continue
            author = row.get("author")
            if authenticated_user is not None and author != authenticated_user:
                continue
            last_run = common.parse_iso_optional(row.get("lastRunTime"))
            if (
                last_run is not None
                and floor is not None
                and last_run.timestamp() < floor
            ):
                continue
            if last_run is not None and last_run.timestamp() >= ceil:
                continue
            version_number = row.get("versionNumber")
            if version_number is not None:
                revision_key = f"v{version_number}"
            else:
                revision_key = f"last:{row.get('lastRunTime') or 'never'}"
            gaps.add("missing_field")
            facts = {
                "revision_ref": common.ref(f"kaggle:kernel:{kernel_ref}:{revision_key}"),
                "parent_ref": None,
                "artifact_type": "notebook",
                "changed_cells": None,
                "training_marker": None,
                "candidate_author": (
                    True if authenticated_user is not None and author == authenticated_user else None
                ),
            }
            observations.append(
                common.build_observation(
                    source="kaggle",
                    stream="versions",
                    event_key=f"kaggle:kernel:{kernel_ref}:{revision_key}",
                    artifact_key=f"kaggle:kernel:{kernel_ref}",
                    occurred_at=last_run or common.now_utc(),
                    authority="platform",
                    ownership="confirmed" if authenticated_user is not None else "unknown",
                    facts=facts,
                )
            )
        if len(rows) < PAGE_SIZE:
            break
        page += 1
    else:
        gaps.add("truncated")
    return observations


async def _competitions(
    client: httpx.AsyncClient,
    username: str,
    ceil: float,
    headers: dict[str, str],
    gaps: common.GapSet,
) -> tuple[list[dict[str, Any]], list[str]]:
    observations: list[dict[str, Any]] = []
    entered: list[str] = []
    rows = await _rows(client, "/competitions/list", {"user": username}, headers, gaps)
    if rows is None:
        return observations, entered
    for row in rows:
        competition_ref = row.get("ref")
        if not isinstance(competition_ref, str) or not competition_ref:
            gaps.add("invalid_record")
            continue
        entered_value = row.get("userHasEntered")
        entered_bool = entered_value is True or entered_value == 1 or entered_value == "true"
        if entered_bool:
            entered.append(competition_ref)
        rank = common.finite_number(row.get("userRank"))
        if rank is None:
            continue
        facts = {
            "revision_ref": None,
            "metric": "rank",
            "value": rank,
            "context": "public",
        }
        observations.append(
            common.build_observation(
                source="kaggle",
                stream="metrics",
                event_key=f"kaggle:competition:{competition_ref}:rank",
                artifact_key=f"kaggle:competition:{competition_ref}",
                occurred_at=common.now_utc(),
                authority="platform",
                ownership="unknown",
                facts=facts,
            )
        )
    return observations, entered


async def _submissions(
    client: httpx.AsyncClient,
    competitions: list[str],
    authenticated_user: str | None,
    floor: float | None,
    ceil: float,
    headers: dict[str, str],
    gaps: common.GapSet,
) -> list[dict[str, Any]]:
    observations: list[dict[str, Any]] = []
    if len(competitions) > MAX_SUBMISSION_COMPETITIONS:
        competitions = competitions[:MAX_SUBMISSION_COMPETITIONS]
        gaps.add("truncated")
    for competition_ref in competitions:
        page = 1
        previous_keys: set[tuple[str, str]] = set()
        while page <= MAX_SUBMISSION_PAGES:
            rows = await _rows(
                client,
                f"/competitions/submissions/list/{competition_ref}",
                {"page": page, "pageSize": PAGE_SIZE},
                headers,
                gaps,
            )
            if rows is None:
                break
            keys = {
                (str(row.get("ref") or ""), str(row.get("date") or ""))
                for row in rows
            }
            if keys == previous_keys and keys:
                gaps.add("cursor_stalled")
                break
            previous_keys = keys
            for row in rows:
                submission_ref = row.get("ref")
                occurred = common.parse_iso_optional(row.get("date")) or common.now_utc()
                if floor is not None and occurred.timestamp() < floor:
                    continue
                if occurred.timestamp() >= ceil:
                    continue
                event_base = (
                    f"{submission_ref}" if isinstance(submission_ref, str) and submission_ref
                    else f"{occurred.isoformat()}"
                )
                for context, field in (("public", "publicScore"), ("private", "privateScore")):
                    score = common.finite_number(row.get(field))
                    if score is None:
                        continue
                    facts = {
                        "revision_ref": None,
                        "metric": "other",
                        "value": score,
                        "context": context,
                    }
                    observations.append(
                        common.build_observation(
                            source="kaggle",
                            stream="metrics",
                            event_key=f"kaggle:submission:{competition_ref}:{event_base}:{field}",
                            artifact_key=f"kaggle:competition:{competition_ref}",
                            occurred_at=occurred,
                            authority="platform",
                            ownership="confirmed" if authenticated_user is not None else "unknown",
                            facts=facts,
                        )
                    )
            if len(rows) < PAGE_SIZE:
                break
            page += 1
        else:
            gaps.add("truncated")
    return observations


async def collect(
    locator: str,
    token: str | None = None,
    *,
    since: float | None = None,
    until: float | None = None,
    client: httpx.AsyncClient | None = None,
) -> dict[str, Any]:
    username = parse_locator(locator)
    ceil = until if until is not None else common.now_utc().timestamp()
    authenticated_user: str | None = None
    headers: dict[str, str] = {}
    if token is not None:
        auth_user, separator, api_key = token.partition(":")
        if not separator or not auth_user or not api_key:
            raise ValueError("kaggle token must be username:key")
        authenticated_user = auth_user
        credentials = base64.b64encode(f"{auth_user}:{api_key}".encode("utf-8")).decode("ascii")
        headers["Authorization"] = f"Basic {credentials}"
    gaps = common.GapSet()
    owns_client = client is None
    if client is None:
        client = common.make_client(base_url=BASE_URL, headers=headers)
    try:
        observations = await _kernels(client, username, authenticated_user, since, ceil, headers, gaps)
        competition_rows, entered = await _competitions(client, username, ceil, headers, gaps)
        observations.extend(competition_rows)
        if entered:
            observations.extend(
                await _submissions(client, entered, authenticated_user, since, ceil, headers, gaps)
            )
    finally:
        if owns_client:
            await client.aclose()
    return {"observations": observations, "gaps": gaps}
