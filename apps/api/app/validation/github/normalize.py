"""GitHub / GitLab normalization (docs/02a-github.md).

Selects the latest observation per logical event by collected_at (tie-break
by observation ID) and detects same-event conflicts that require review.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

from .. import contracts as c
from ..snapshot import Snapshot

FORGE_SOURCES = frozenset({"github", "gitlab"})


@dataclass(frozen=True)
class Conflict:
    change_ref: str
    reason: str
    evidence_ids: tuple[str, ...]


def select_latest(
    snapshot: Snapshot, streams: Iterable[str]
) -> list[c.Observation]:
    """Latest observation per (stream, event_ref); collected_at then id."""
    allowed = set(streams)
    by_key: dict[tuple[str, str], c.Observation] = {}
    for obs in snapshot.observations:
        if obs.source not in FORGE_SOURCES or obs.stream not in allowed:
            continue
        key = (obs.stream, obs.event_ref)
        current = by_key.get(key)
        if current is None:
            by_key[key] = obs
            continue
        current_time = current.collected_at
        obs_time = obs.collected_at
        pick = current
        if obs_time is not None and (current_time is None or obs_time > current_time):
            pick = obs
        elif obs_time is not None and current_time is not None and obs_time == current_time:
            pick = max(current, obs, key=lambda o: o.id)
        by_key[key] = pick
    return sorted(by_key.values(), key=lambda o: o.id)


def detect_conflicts(snapshot: Snapshot) -> list[Conflict]:
    """Same logical change with conflicting destination or author requires review.

    Forge changes are keyed by their stable ``change_ref`` (the same logical
    change can be re-collected under different observation ``event_ref``s);
    records without a change_ref fall back to the event id.
    """
    by_event: dict[tuple[str, str], list[c.Observation]] = {}
    for obs in snapshot.observations:
        if obs.source not in FORGE_SOURCES or obs.stream != "changes":
            continue
        change_ref = obs.facts.get("change_ref")
        key = (
            obs.stream,
            change_ref if isinstance(change_ref, str) and change_ref else obs.event_ref,
        )
        by_event.setdefault(key, []).append(obs)

    conflicts: list[Conflict] = []
    for (_, _), variants in sorted(by_event.items()):
        if len(variants) < 2:
            continue
        destinations = {
            o.facts.get("destination_ref") for o in variants
        } - {None}
        authors = {o.facts.get("candidate_author") for o in variants} - {None}
        change_ref = next(
            (o.facts.get("change_ref") for o in variants if o.facts.get("change_ref")),
            None,
        )
        evidence = tuple(sorted(o.id for o in variants))
        if len(destinations) > 1:
            conflicts.append(
                Conflict(
                    change_ref=str(change_ref or "unknown"),
                    reason="the same change event carries conflicting destination repositories",
                    evidence_ids=evidence,
                )
            )
        if len(authors) > 1:
            conflicts.append(
                Conflict(
                    change_ref=str(change_ref or "unknown"),
                    reason="the same change event carries conflicting authorship records",
                    evidence_ids=evidence,
                )
            )
    conflicts.sort(key=lambda c: (c.change_ref, c.reason))
    return conflicts
