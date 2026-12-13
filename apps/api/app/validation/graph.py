"""Evidence graph projection (docs/02-analysis.md records table).

Pure in-memory projection over one snapshot. Node ids are prefixed opaque
references; labels are generic kinds, never names, handles or raw source
values. Edges are unique by (src, dst, kind) and carry their basis
observation id.
"""

from __future__ import annotations

from typing import Any

from . import contracts as c
from .claims import ClaimResult, _claim_key
from .snapshot import Snapshot
from .units import Unit


def _node(kind: str, ref: str, label: str | None = None) -> dict[str, str]:
    return {"id": f"{kind}:{ref}", "kind": kind, "label": label or kind.capitalize()}


def _session_nodes(snapshot: Snapshot, nodes: dict[str, dict[str, str]]) -> None:
    for obs in snapshot.observations:
        if obs.stream not in ("sessions", "workflow", "activity"):
            continue
        session_ref = obs.facts.get("session_ref")
        if isinstance(session_ref, str) and session_ref:
            nodes[f"session:{session_ref}"] = _node("session", session_ref, "Session")


def _task_nodes(snapshot: Snapshot, nodes: dict[str, dict[str, str]]) -> None:
    for obs in snapshot.observations:
        if obs.stream not in ("workflow", "activity"):
            continue
        task_ref = obs.facts.get("task_ref")
        if isinstance(task_ref, str) and task_ref:
            nodes[f"task:{task_ref}"] = _node("task", task_ref, "Task")


def _revision_nodes(snapshot: Snapshot, nodes: dict[str, dict[str, str]]) -> None:
    for obs in snapshot.observations:
        if obs.stream not in (
            "workflow",
            "commits",
            "checks",
            "revision_membership",
            "versions",
            "metrics",
        ):
            continue
        for key in ("revision_ref",):
            ref = obs.facts.get(key)
            if isinstance(ref, str) and ref:
                nodes[f"revision:{ref}"] = _node("revision", ref, "Revision")
        if obs.stream == "commits":
            for parent in obs.facts.get("parent_refs") or []:
                if isinstance(parent, str) and parent:
                    nodes[f"revision:{parent}"] = _node("revision", parent, "Revision")


def _forge_nodes(snapshot: Snapshot, nodes: dict[str, dict[str, str]]) -> None:
    for obs in snapshot.observations:
        if obs.stream == "changes":
            change_ref = obs.facts.get("change_ref")
            if isinstance(change_ref, str) and change_ref:
                nodes[f"change:{change_ref}"] = _node("change", change_ref, "Change")
            for key in ("base_ref", "head_ref", "merge_ref"):
                ref = obs.facts.get(key)
                if isinstance(ref, str) and ref:
                    nodes[f"revision:{ref}"] = _node("revision", ref, "Revision")
            for key in ("destination_ref", "source_ref"):
                ref = obs.facts.get(key)
                if isinstance(ref, str) and ref:
                    nodes[f"artifact:{ref}"] = _node("artifact", ref, "Artifact")
        elif obs.stream == "reviews":
            change_ref = obs.facts.get("change_ref")
            if isinstance(change_ref, str) and change_ref:
                nodes[f"change:{change_ref}"] = _node("change", change_ref, "Change")
        elif obs.stream == "checks":
            nodes[f"check:{obs.event_ref}"] = _node("check", obs.event_ref, "Check")
        elif obs.stream == "projects":
            if obs.artifact_ref:
                nodes[f"artifact:{obs.artifact_ref}"] = _node(
                    "artifact", obs.artifact_ref, "Repository"
                )
            parent_ref = obs.facts.get("parent_ref")
            if isinstance(parent_ref, str) and parent_ref:
                nodes[f"artifact:{parent_ref}"] = _node("artifact", parent_ref, "Repository")


def _other_nodes(snapshot: Snapshot, nodes: dict[str, dict[str, str]]) -> None:
    for obs in snapshot.observations:
        if obs.stream == "submissions":
            problem_ref = obs.facts.get("problem_ref")
            if isinstance(problem_ref, str) and problem_ref:
                nodes[f"artifact:{problem_ref}"] = _node("artifact", problem_ref, "Problem")
        elif obs.stream == "releases":
            version_ref = obs.facts.get("version_ref")
            if isinstance(version_ref, str) and version_ref:
                nodes[f"release:{version_ref}"] = _node("release", version_ref, "Release")
        elif obs.stream == "versions":
            parent_ref = obs.facts.get("parent_ref")
            if isinstance(parent_ref, str) and parent_ref:
                nodes[f"artifact:{parent_ref}"] = _node("artifact", parent_ref, "Artifact")


def _work_unit_nodes(units: list[Unit], nodes: dict[str, dict[str, str]]) -> None:
    for unit in units:
        nodes[unit.id] = _node("work_unit", unit.id, "Work unit")


def build_graph(
    snapshot: Snapshot,
    units: list[Unit],
    claim_results: list[ClaimResult],
    claims_raw: list[dict[str, Any]] | None,
) -> tuple[list[dict[str, str]], list[dict[str, str]]]:
    nodes: dict[str, dict[str, str]] = {}
    for obs in snapshot.observations:
        nodes[f"observation:{obs.id}"] = _node("observation", obs.id, "Observation")
    _session_nodes(snapshot, nodes)
    _task_nodes(snapshot, nodes)
    _revision_nodes(snapshot, nodes)
    _forge_nodes(snapshot, nodes)
    _other_nodes(snapshot, nodes)
    _work_unit_nodes(units, nodes)

    edges: set[tuple[str, str, str, str]] = set()

    def add(src: str, dst: str, kind: str, basis: str) -> None:
        if kind not in c.EDGE_KINDS:
            return
        if src not in nodes or dst not in nodes:
            return
        edges.add((src, dst, kind, basis))

    for obs in snapshot.observations:
        if obs.stream == "workflow":
            session_ref = obs.facts.get("session_ref")
            task_ref = obs.facts.get("task_ref")
            if isinstance(session_ref, str) and isinstance(task_ref, str):
                add(f"session:{session_ref}", f"task:{task_ref}", "CONTAINS", obs.id)
            revision_ref = obs.facts.get("revision_ref")
            if isinstance(task_ref, str) and isinstance(revision_ref, str):
                add(f"task:{task_ref}", f"revision:{revision_ref}", "PRODUCED", obs.id)
        elif obs.stream == "revision_membership":
            change_ref = obs.facts.get("change_ref")
            revision_ref = obs.facts.get("revision_ref")
            relation = obs.facts.get("relation")
            if (
                isinstance(change_ref, str)
                and isinstance(revision_ref, str)
                and relation in ("included", "squash")
            ):
                add(
                    f"revision:{revision_ref}",
                    f"change:{change_ref}",
                    "INCLUDED_IN",
                    obs.id,
                )
        elif obs.stream == "checks":
            revision_ref = obs.facts.get("revision_ref")
            if isinstance(revision_ref, str):
                add(f"check:{obs.event_ref}", f"revision:{revision_ref}", "TESTED", obs.id)
        elif obs.stream == "changes":
            change_ref = obs.facts.get("change_ref")
            if not isinstance(change_ref, str) or obs.facts.get("state") != "merged":
                continue
            target = obs.facts.get("merge_ref") or obs.facts.get("destination_ref")
            if isinstance(target, str):
                add(
                    f"change:{change_ref}",
                    f"artifact:{target}",
                    "ACCEPTED_BY",
                    obs.id,
                )
        elif obs.stream == "commits":
            revision_ref = obs.facts.get("revision_ref")
            if not isinstance(revision_ref, str):
                continue
            for parent in obs.facts.get("parent_refs") or []:
                if isinstance(parent, str):
                    add(
                        f"revision:{revision_ref}",
                        f"revision:{parent}",
                        "DERIVED_FROM",
                        obs.id,
                    )
        elif obs.stream == "projects":
            if not obs.artifact_ref:
                continue
            parent_ref = obs.facts.get("parent_ref")
            if isinstance(parent_ref, str):
                add(
                    f"artifact:{obs.artifact_ref}",
                    f"artifact:{parent_ref}",
                    "DERIVED_FROM",
                    obs.id,
                )
        elif obs.stream == "versions":
            revision_ref = obs.facts.get("revision_ref")
            parent_ref = obs.facts.get("parent_ref")
            if isinstance(revision_ref, str) and isinstance(parent_ref, str):
                add(
                    f"revision:{revision_ref}",
                    f"artifact:{parent_ref}",
                    "DERIVED_FROM",
                    obs.id,
                )

    for unit in units:
        for oid in unit.evidence_ids:
            add(f"observation:{oid}", unit.id, "DESCRIBES", oid)

    raw_by_index = [
        raw
        for raw in (claims_raw or [])
        if isinstance(raw, dict) and raw.get("predicate") in c.PREDICATES
    ]
    for index, result in enumerate(claim_results):
        if index < len(raw_by_index):
            node_id = _claim_key(raw_by_index[index])
        else:
            node_id = f"claim:{result.claim_id or 'unnamed'}:{index}:{result.predicate}"
        nodes[node_id] = _node("claim", node_id, "Claim")
        for unit in units:
            unit_oids = set(unit.evidence_ids)
            positive_overlap = set(result.positive_ids) & unit_oids
            opposing_overlap = set(result.opposing_ids) & unit_oids
            if positive_overlap:
                add(unit.id, node_id, "SUPPORTS", sorted(positive_overlap)[0])
            if opposing_overlap:
                add(unit.id, node_id, "CONTRADICTS", sorted(opposing_overlap)[0])

    for unit in units:
        if not unit.action:
            continue
        skill_id = f"skill:{unit.skill}"
        nodes[skill_id] = _node("skill", unit.skill, unit.skill)
        add(unit.id, skill_id, "DEMONSTRATES", unit.evidence_ids[0] if unit.evidence_ids else unit.id)

    node_list = sorted(nodes.values(), key=lambda n: n["id"])
    edge_list = [
        {"src": src, "dst": dst, "kind": kind, "basis": basis}
        for src, dst, kind, basis in sorted(edges)
    ]
    return node_list, edge_list
