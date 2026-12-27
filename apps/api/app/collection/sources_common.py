"""Shared plumbing for live collection connectors (Module 01).

Everything here is provider-agnostic: opaque reference derivation, canonical
hashing, window parsing, pacing, gap codes, HTTP client defaults and the
observation envelope. Connector-level references are deterministic UUIDv5
values so repeated collections of the same upstream record deduplicate; the
service layer re-maps them to scope-specific UUIDs before storage.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import math
import re
import time
import uuid
from datetime import datetime, timezone
from typing import Any

import httpx

REF_NAMESPACE = uuid.UUID("6f9a1c2e-8b4d-4e7f-a3d5-1c2b3e4f5a60")
_WORKFLOW_HMAC_KEY = b"incursion:collection:workflow-ref:v1"

USER_AGENT = "incursion-collection/0.1 (httpx, read-only)"
DEFAULT_TIMEOUT = httpx.Timeout(connect=10.0, read=20.0, write=10.0, pool=10.0)

GAP_CODES = frozenset(
    {
        "missing_field",
        "invalid_record",
        "schema_drift",
        "truncated",
        "cursor_stalled",
        "count_mismatch",
        "private",
        "denied",
        "unavailable",
        "rate_limited",
        "timeout",
        "upstream_error",
        "unsupported",
    }
)

PEP503_NAME = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9._-]*[A-Za-z0-9])?$")


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def iso_to_epoch(value: str) -> float:
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError(f"invalid timestamp {value!r}") from exc
    if parsed.tzinfo is None:
        raise ValueError(f"naive timestamp {value!r}; an offset is required")
    return parsed.astimezone(timezone.utc).timestamp()


def parse_window(since: str | None, until: str | None) -> tuple[float | None, float]:
    floor = iso_to_epoch(since) if since is not None else None
    if until is not None:
        ceil = min(iso_to_epoch(until), now_utc().timestamp())
    else:
        ceil = now_utc().timestamp()
    if floor is not None and ceil <= floor:
        raise ValueError("window end must be after window start")
    return floor, ceil


def format_iso(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z")


def epoch_to_iso(epoch: float) -> str:
    return format_iso(datetime.fromtimestamp(epoch, tz=timezone.utc))


def parse_iso_optional(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def ref(key: str) -> str:
    return str(uuid.uuid5(REF_NAMESPACE, key))


def workflow_ref(workflow: str) -> str:
    digest = hashlib.sha256(_WORKFLOW_HMAC_KEY + workflow.encode("utf-8")).digest()
    return str(uuid.UUID(bytes=digest[:16]))


def canonical_json(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False)


def revision_hash(*parts: str) -> str:
    return hashlib.sha256("\x1f".join(parts).encode("utf-8")).hexdigest()


def observation_id(event_ref: str, revision: str) -> str:
    return str(uuid.uuid5(REF_NAMESPACE, f"{event_ref}:{revision}"))


def finite_number(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        number = float(value)
    elif isinstance(value, str):
        try:
            number = float(value.strip())
        except ValueError:
            return None
    else:
        return None
    return number if math.isfinite(number) else None


def build_observation(
    *,
    source: str,
    stream: str,
    event_key: str,
    artifact_key: str,
    occurred_at: datetime,
    authority: str,
    ownership: str,
    facts: dict[str, Any],
    origin: str = "api",
) -> dict[str, Any]:
    event_ref = ref(event_key)
    artifact_ref = ref(artifact_key)
    occurred = format_iso(occurred_at)
    canonical_facts = canonical_json(facts)
    revision = revision_hash(canonical_facts, occurred, authority, ownership, artifact_ref, event_ref)
    return {
        "id": observation_id(event_ref, revision),
        "source": source,
        "stream": stream,
        "event_ref": event_ref,
        "artifact_ref": artifact_ref,
        "occurred_at": occurred,
        "authority": authority,
        "origin": origin,
        "ownership": ownership,
        "facts": facts,
    }


class Pacer:
    def __init__(self, interval: float) -> None:
        self._interval = interval
        self._lock = asyncio.Lock()
        self._next_at = 0.0

    async def wait(self) -> None:
        async with self._lock:
            delay = self._next_at - time.monotonic()
            if delay > 0:
                await asyncio.sleep(delay)
            self._next_at = time.monotonic() + self._interval


class GapSet:
    def __init__(self) -> None:
        self._codes: set[str] = set()

    def add(self, code: str) -> None:
        if code not in GAP_CODES:
            raise ValueError(f"unknown gap code {code!r}")
        self._codes.add(code)

    def __contains__(self, code: str) -> bool:
        return code in self._codes

    def __eq__(self, other: object) -> bool:
        return isinstance(other, GapSet) and self._codes == other._codes

    def sorted(self) -> list[str]:
        return sorted(self._codes)


def make_client(*, base_url: str | None = None, headers: dict[str, str] | None = None) -> httpx.AsyncClient:
    merged = {"User-Agent": USER_AGENT}
    if headers:
        merged.update(headers)
    # Pin the local address to IPv4: on hosts with broken IPv6 routes the
    # default happy-eyeballs path stalls for ~30s before falling back.
    return httpx.AsyncClient(
        base_url=base_url,
        headers=merged,
        timeout=DEFAULT_TIMEOUT,
        follow_redirects=False,
        transport=httpx.AsyncHTTPTransport(local_address="0.0.0.0"),
    )


async def request_json(
    client: httpx.AsyncClient,
    method: str,
    url: str,
    *,
    gaps: GapSet,
    params: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
    missing_on: tuple[int, ...] = (404,),
    denied_on: tuple[int, ...] = (401, 403),
    rate_limited_on: tuple[int, ...] = (429,),
) -> Any | None:
    try:
        response = await client.request(method, url, params=params, headers=headers)
    except httpx.TimeoutException:
        gaps.add("timeout")
        return None
    except httpx.TransportError:
        gaps.add("upstream_error")
        return None
    if response.status_code in rate_limited_on:
        gaps.add("rate_limited")
        return None
    if response.status_code in denied_on:
        gaps.add("denied")
        return None
    if response.status_code in missing_on:
        gaps.add("unavailable")
        return None
    if response.status_code >= 500:
        gaps.add("upstream_error")
        return None
    if response.status_code >= 400:
        gaps.add("denied")
        return None
    try:
        return response.json()
    except ValueError:
        gaps.add("schema_drift")
        return None
