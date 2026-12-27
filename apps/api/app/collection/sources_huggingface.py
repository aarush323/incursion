"""Hugging Face live connector (platform authority).

Reads repo metadata (/api/{models,datasets,spaces}/{repo_id}), walks the
commit history through /api/.../{repo_id}/commits/{revision} newest-first,
and maps eval_results entries to metric observations. Never downloads
weights, datasets or arbitrary repository files. Community eval results
(open, unmerged PRs) are excluded. With a token, whoami-v2 confirms the
account so per-commit authorship can be attributed; the username is used
transiently for comparison and never stored. RateLimit headers are honoured
and a spent quota stops the stream as rate_limited.
"""

from __future__ import annotations

from typing import Any
from urllib.parse import urlparse

import httpx

from . import sources_common as common

BASE_URL = "https://huggingface.co"
MAX_COMMITS = 100

_REPO_TYPES = {"model": "models", "dataset": "datasets", "space": "spaces"}
_URL_PREFIXES = {"models": "model", "datasets": "dataset", "spaces": "space"}
_REVISION_SEGMENTS = {"tree", "commit", "revision"}
_STOP_SEGMENTS = {"blob", "resolve", "raw", "discussions", "settings", "spaces"}
_ALLOWED_HOSTS = {"huggingface.co", "www.huggingface.co", "hf.co"}

_METRIC_NAMES = {
    "accuracy": "accuracy",
    "f1": "f1",
    "loss": "loss",
    "rank": "rank",
}


def parse_locator(locator: str) -> tuple[str, str, str | None]:
    value = locator.strip()
    repo_type = "model"
    revision: str | None = None
    if "://" in value:
        parsed = urlparse(value)
        if parsed.hostname not in _ALLOWED_HOSTS:
            raise ValueError(f"not a Hugging Face URL: {locator!r}")
        parts = [part for part in parsed.path.split("/") if part]
        if parts and parts[0] in _URL_PREFIXES:
            repo_type = _URL_PREFIXES[parts[0]]
            parts = parts[1:]
        for index, part in enumerate(parts):
            if part in _REVISION_SEGMENTS and index + 1 < len(parts):
                revision = parts[index + 1]
                parts = parts[:index]
                break
            if part in _STOP_SEGMENTS:
                parts = parts[:index]
                break
        value = "/".join(parts)
    segments = value.split("/")
    if not 1 <= len(segments) <= 2:
        raise ValueError(f"invalid Hugging Face repo id {locator!r}")
    for segment in segments:
        if not segment or any(not (c.isalnum() or c in "._-") for c in segment):
            raise ValueError(f"invalid Hugging Face repo id {locator!r}")
    return value, repo_type, revision


def _metric_name(*identifiers: str) -> str:
    lowered = " ".join(identifiers).lower()
    for key, mapped in _METRIC_NAMES.items():
        if key in lowered:
            return mapped
    return "other"


def _rate_limit(response: httpx.Response) -> tuple[int | None, int | None]:
    header = response.headers.get("RateLimit")
    if not header:
        return None, None
    remaining = None
    seconds = None
    for chunk in header.split(";"):
        key, _, value = chunk.strip().partition("=")
        if key == "r":
            remaining = int(value) if value.isdigit() else None
        elif key == "t":
            seconds = int(value) if value.isdigit() else None
    return remaining, seconds


def _author_users(authors: Any) -> list[str]:
    if not isinstance(authors, list):
        return []
    users: list[str] = []
    for author in authors:
        if isinstance(author, dict):
            name = author.get("user")
        elif isinstance(author, str):
            name = author
        else:
            name = None
        if isinstance(name, str) and name:
            users.append(name)
    return users


async def _authenticated_name(
    client: httpx.AsyncClient, token: str, gaps: common.GapSet
) -> str | None:
    try:
        response = await client.get(
            "/api/whoami-v2", headers={"Authorization": f"Bearer {token}"}
        )
    except httpx.TimeoutException:
        gaps.add("timeout")
        return None
    except httpx.TransportError:
        gaps.add("upstream_error")
        return None
    if response.status_code == 401:
        gaps.add("denied")
        return None
    if response.status_code >= 400:
        gaps.add("upstream_error")
        return None
    try:
        payload = response.json()
    except ValueError:
        gaps.add("schema_drift")
        return None
    name = payload.get("name") if isinstance(payload, dict) else None
    if not isinstance(name, str) or not name:
        gaps.add("schema_drift")
        return None
    return name


async def _versions(
    client: httpx.AsyncClient,
    repo_id: str,
    repo_type: str,
    head: str,
    floor: float | None,
    ceil: float,
    authenticated_name: str | None,
    gaps: common.GapSet,
) -> list[dict[str, Any]]:
    observations: list[dict[str, Any]] = []
    api_path = f"/api/{_REPO_TYPES[repo_type]}/{repo_id}"
    limit = 100
    commits: list[dict[str, Any]] = []
    seen: set[str] = set()
    reached_floor = False
    # The commits endpoint paginates with a Link rel=next header carrying a
    # "p" cursor; it ignores any explicit "page" parameter.
    url: str | None = f"{api_path}/commits/{head}"
    params: dict[str, Any] | None = {"limit": limit}
    while url is not None and len(commits) < MAX_COMMITS:
        try:
            response = await client.get(url, params=params)
        except httpx.TimeoutException:
            gaps.add("timeout")
            break
        except httpx.TransportError:
            gaps.add("upstream_error")
            break
        remaining, _ = _rate_limit(response)
        if remaining == 0:
            gaps.add("rate_limited")
            break
        if response.status_code == 403:
            gaps.add("denied")
            break
        if response.status_code == 401:
            gaps.add("denied")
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
        if not isinstance(payload, list):
            gaps.add("schema_drift")
            break
        if not payload:
            break
        page_valid: list[dict[str, Any]] = []
        repeated = False
        for row in payload:
            if not isinstance(row, dict):
                gaps.add("schema_drift")
                continue
            commit_id = row.get("id")
            occurred = common.parse_iso_optional(row.get("date"))
            if not isinstance(commit_id, str) or not commit_id or occurred is None:
                gaps.add("invalid_record")
                continue
            if commit_id in seen:
                repeated = True
                continue
            seen.add(commit_id)
            page_valid.append(
                {"id": commit_id, "occurred": occurred, "authors": row.get("authors")}
            )
        if repeated:
            gaps.add("cursor_stalled")
        commits.extend(page_valid)
        if commits and floor is not None and commits[-1]["occurred"].timestamp() < floor:
            reached_floor = True
            break
        if len(payload) < limit:
            break
        next_url = response.links.get("next", {}).get("url")
        if next_url is None:
            break
        parsed = httpx.URL(str(next_url))
        if parsed.scheme != "https" or parsed.host != "huggingface.co":
            gaps.add("schema_drift")
            break
        url = str(parsed)
        params = None
    if not reached_floor and len(commits) >= MAX_COMMITS:
        gaps.add("truncated")
    for index, commit in enumerate(commits):
        timestamp = commit["occurred"].timestamp()
        if floor is not None and timestamp < floor:
            break
        if timestamp >= ceil:
            continue
        commit_id = commit["id"]
        parent_ref = commits[index + 1]["id"] if index + 1 < len(commits) else None
        if authenticated_name is not None:
            candidate_author = authenticated_name in _author_users(commit["authors"])
        else:
            candidate_author = None
        facts = {
            "revision_ref": common.ref(f"hf:commit:{repo_id}:{commit_id}"),
            "parent_ref": common.ref(f"hf:commit:{repo_id}:{parent_ref}") if parent_ref else None,
            "artifact_type": repo_type,
            "changed_cells": None,
            "training_marker": None,
            "candidate_author": candidate_author,
        }
        observations.append(
            common.build_observation(
                source="huggingface",
                stream="versions",
                event_key=f"hf:commit:{repo_id}:{commit_id}",
                artifact_key=f"hf:{repo_type}:{repo_id}",
                occurred_at=commit["occurred"],
                authority="platform",
                ownership="confirmed" if candidate_author is True else "unknown",
                facts=facts,
            )
        )
    return observations


async def _metrics(
    repo_id: str,
    repo_type: str,
    head: str | None,
    payload: dict[str, Any],
    gaps: common.GapSet,
) -> list[dict[str, Any]]:
    observations: list[dict[str, Any]] = []
    raw = payload.get("eval_results", payload.get("evalResults"))
    if raw is None:
        return observations
    if not isinstance(raw, list):
        gaps.add("schema_drift")
        return observations
    for index, entry in enumerate(raw):
        if not isinstance(entry, dict):
            gaps.add("schema_drift")
            continue
        if "error" in entry:
            gaps.add("invalid_record")
            continue
        if entry.get("pullRequest"):
            continue
        data = entry.get("data", entry)
        if not isinstance(data, dict):
            gaps.add("schema_drift")
            continue
        dataset = data.get("dataset")
        dataset_id = dataset.get("id") if isinstance(dataset, dict) else None
        task_id = dataset.get("task_id") if isinstance(dataset, dict) else None
        value = common.finite_number(data.get("value"))
        if value is None:
            gaps.add("schema_drift")
            continue
        filename = entry.get("filename")
        entry_key = filename if isinstance(filename, str) and filename else str(index)
        facts = {
            "revision_ref": common.ref(f"hf:commit:{repo_id}:{head}") if head else None,
            "metric": _metric_name(str(dataset_id or ""), str(task_id or "")),
            "value": value,
            "context": "independent" if entry.get("verified") is True else "reported",
        }
        occurred = common.parse_iso_optional(data.get("date")) or common.now_utc()
        observations.append(
            common.build_observation(
                source="huggingface",
                stream="metrics",
                event_key=f"hf:eval:{repo_id}:{entry_key}:{dataset_id or ''}:{task_id or ''}",
                artifact_key=f"hf:{repo_type}:{repo_id}",
                occurred_at=occurred,
                authority="platform",
                ownership="unknown",
                facts=facts,
            )
        )
    return observations


async def _get_payload(
    client: httpx.AsyncClient,
    api_path: str,
    params: dict[str, Any] | None,
    gaps: common.GapSet,
) -> dict[str, Any] | None:
    try:
        response = await client.get(api_path, params=params)
    except httpx.TimeoutException:
        gaps.add("timeout")
        return None
    except httpx.TransportError:
        gaps.add("upstream_error")
        return None
    remaining, _ = _rate_limit(response)
    if remaining == 0:
        gaps.add("rate_limited")
        return None
    if response.status_code == 403:
        gaps.add("denied")
        return None
    if response.status_code == 401:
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
    if not isinstance(payload, dict):
        gaps.add("schema_drift")
        return None
    return payload


async def collect(
    locator: str,
    token: str | None = None,
    *,
    since: float | None = None,
    until: float | None = None,
    client: httpx.AsyncClient | None = None,
) -> dict[str, Any]:
    repo_id, repo_type, requested_revision = parse_locator(locator)
    ceil = until if until is not None else common.now_utc().timestamp()
    gaps = common.GapSet()
    owns_client = client is None
    if client is None:
        client = common.make_client(base_url=BASE_URL)
    try:
        authenticated_name: str | None = None
        if token is not None:
            authenticated_name = await _authenticated_name(client, token, gaps)
        api_path = f"/api/{_REPO_TYPES[repo_type]}/{repo_id}"
        payload = await _get_payload(client, api_path, None, gaps)
        if payload is None:
            return {"observations": [], "gaps": gaps}
        head = requested_revision or payload.get("sha")
        if not isinstance(head, str) or not head:
            gaps.add("missing_field")
        observations = (
            await _versions(
                client, repo_id, repo_type, head, since, ceil, authenticated_name, gaps
            )
            if isinstance(head, str)
            else []
        )
        eval_payload = await _get_payload(
            client, api_path, {"expand": ["evalResults"]}, gaps
        )
        if eval_payload is not None:
            observations.extend(
                await _metrics(
                    repo_id,
                    repo_type,
                    head if isinstance(head, str) else None,
                    eval_payload,
                    gaps,
                )
            )
    finally:
        if owns_client:
            await client.aclose()
    return {"observations": observations, "gaps": gaps}
