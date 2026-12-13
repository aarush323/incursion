"""Envelope parsing and snapshot construction for analysis-v1.

Turns raw observation dicts into typed :class:`~contracts.Observation`
records. Drop events missing required keys, timestamps or with unknown
vocabulary into recorded gaps (invalid_record / schema_drift), per
docs/01-collection.md and docs/02-analysis.md.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Iterable

from . import contracts as c
from .contracts import Gap, Observation, Snapshot  # noqa: F401  (re-export)

__all__ = ["Gap", "Observation", "Snapshot", "build_snapshot", "by_stream", "order_events", "parse_observation"]


def _parse_time(value: Any, field: str, obs_id: str) -> datetime:
    if not isinstance(value, str) or not value:
        raise c.InvalidObservation(
            c.INVALID_RECORD, f"{field} must be a non-empty ISO-8601 string", obs_id
        )
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise c.InvalidObservation(
            c.INVALID_RECORD, f"{field} is not a parseable RFC3339 time", obs_id
        ) from exc
    if parsed.tzinfo is None:
        # Collection guarantees offset-aware UTC; reject naive timestamps
        # instead of guessing a zone (docs/01-collection.md section 2).
        raise c.InvalidObservation(
            c.INVALID_RECORD, f"{field} is a naive timestamp", obs_id
        )
    return parsed.astimezone(timezone.utc)


def parse_observation(raw: dict[str, Any]) -> c.Observation:
    """Validate one envelope dict. Raises InvalidObservation on failure."""
    if not isinstance(raw, dict):
        raise c.InvalidObservation(c.INVALID_RECORD, "observation is not an object")
    obs_id = raw.get("id")
    oid = obs_id if isinstance(obs_id, str) else None
    missing = [
        key
        for key in ("id", "source", "stream", "event_ref", "authority", "ownership", "facts")
        if key not in raw
    ]
    if missing:
        raise c.InvalidObservation(
            c.INVALID_RECORD, f"missing required keys: {', '.join(sorted(missing))}", oid
        )
    if not isinstance(obs_id, str) or not obs_id:
        raise c.InvalidObservation(c.INVALID_RECORD, "id must be a non-empty string")
    source = raw["source"]
    stream = raw["stream"]
    if source not in c.SOURCES:
        raise c.InvalidObservation(
            c.SCHEMA_DRIFT, f"unknown source {source!r}", obs_id
        )
    if stream not in c.STREAMS:
        raise c.InvalidObservation(
            c.SCHEMA_DRIFT, f"unknown stream {stream!r}", obs_id
        )
    authority = raw["authority"]
    if authority not in c.AUTHORITIES:
        raise c.InvalidObservation(
            c.SCHEMA_DRIFT, f"unknown authority {authority!r}", obs_id
        )
    ownership = raw["ownership"]
    if ownership not in c.OWNERSHIPS:
        raise c.InvalidObservation(
            c.SCHEMA_DRIFT, f"unknown ownership {ownership!r}", obs_id
        )
    facts = raw["facts"]
    if not isinstance(facts, dict):
        raise c.InvalidObservation(c.INVALID_RECORD, "facts must be an object", obs_id)

    time_kind = raw.get("time_kind")
    if time_kind is not None and time_kind not in c.TIME_KINDS:
        raise c.InvalidObservation(
            c.SCHEMA_DRIFT, f"unknown time_kind {time_kind!r}", obs_id
        )
    origin = raw.get("origin")
    if origin is not None and origin not in c.ORIGINS:
        raise c.InvalidObservation(
            c.SCHEMA_DRIFT, f"unknown origin {origin!r}", obs_id
        )

    occurred_raw = raw.get("occurred_at")
    occurred_at: datetime | None = None
    if occurred_raw is not None:
        occurred_at = _parse_time(occurred_raw, "occurred_at", obs_id)
    if occurred_at is None and time_kind != "snapshot":
        raise c.InvalidObservation(
            c.INVALID_RECORD,
            "occurred_at required for event observations",
            obs_id,
        )
    collected_at: datetime | None = None
    if raw.get("collected_at") is not None:
        collected_at = _parse_time(raw["collected_at"], "collected_at", obs_id)

    event_ref = raw["event_ref"]
    if not isinstance(event_ref, str) or not event_ref:
        raise c.InvalidObservation(
            c.INVALID_RECORD, "event_ref must be a non-empty string", obs_id
        )

    required_facts = c.REQUIRED_FACTS.get(stream, frozenset())
    missing_facts = sorted(required_facts - facts.keys())
    if missing_facts:
        raise c.InvalidObservation(
            c.INVALID_RECORD,
            f"facts missing required keys: {', '.join(missing_facts)}",
            obs_id,
        )

    schema_version = raw.get("schema_version")
    if schema_version is not None and (
        not isinstance(schema_version, int) or isinstance(schema_version, bool)
    ):
        raise c.InvalidObservation(
            c.SCHEMA_DRIFT, "schema_version must be an integer", obs_id
        )

    sequence = facts.get("sequence")
    if sequence is not None and (
        not isinstance(sequence, int) or isinstance(sequence, bool)
    ):
        raise c.InvalidObservation(
            c.SCHEMA_DRIFT, "facts.sequence must be an integer", obs_id
        )

    def _opt_str(key: str) -> str | None:
        value = raw.get(key)
        if value is None:
            return None
        if not isinstance(value, str):
            raise c.InvalidObservation(
                c.SCHEMA_DRIFT, f"{key} must be a string or null", obs_id
            )
        return value

    return c.Observation(
        id=obs_id,
        source=source,
        stream=stream,
        event_ref=event_ref,
        artifact_ref=_opt_str("artifact_ref"),
        revision=_opt_str("revision"),
        occurred_at=occurred_at,
        collected_at=collected_at,
        time_kind=time_kind,
        origin=origin,
        authority=authority,
        ownership=ownership,
        schema_version=schema_version,
        facts=facts,
        sequence=sequence,
    )


def build_snapshot(observations: Iterable[dict[str, Any]]) -> c.Snapshot:
    """Validate all envelopes into a snapshot; invalid ones become gaps."""
    snapshot = c.Snapshot()
    seen_ids: set[str] = set()
    for raw in observations:
        parsed: c.Observation
        try:
            parsed = parse_observation(raw)
        except c.InvalidObservation as exc:
            snapshot.gaps.append(
                c.Gap(code=exc.code, reason=exc.reason, observation_id=exc.observation_id)
            )
            continue
        if parsed.id in seen_ids:
            snapshot.gaps.append(
                c.Gap(
                    code=c.DUPLICATE_EVENT,
                    reason="duplicate observation id; later record ignored",
                    observation_id=parsed.id,
                )
            )
            continue
        seen_ids.add(parsed.id)
        snapshot.observations.append(parsed)
        snapshot.by_id[parsed.id] = parsed
    snapshot.observations.sort(key=lambda o: (o.occurred_at is None, o.occurred_at, o.id))
    return snapshot


def by_stream(snapshot: c.Snapshot, stream: str) -> list[c.Observation]:
    return [o for o in snapshot.observations if o.stream == stream]


def order_events(events: Iterable[c.Observation]) -> tuple[list[c.Observation], bool]:
    """Order events by (occurred_at, sequence, id).

    Returns the ordered list and an ``uncertain`` flag: true when any pair of
    events shares a timestamp without sequence information (docs/02:
    a tied timestamp without sequence information gives unknown order).
    """
    ordered = sorted(
        events,
        key=lambda o: (
            o.occurred_at is None,
            o.occurred_at or datetime.min.replace(tzinfo=timezone.utc),
            o.sequence is None,
            o.sequence if o.sequence is not None else -1,
            o.id,
        ),
    )
    uncertain = False
    for left, right in zip(ordered, ordered[1:]):
        if left.occurred_at is None or right.occurred_at is None:
            continue
        if left.occurred_at == right.occurred_at:
            if left.sequence is None or right.sequence is None:
                uncertain = True
    return ordered, uncertain
