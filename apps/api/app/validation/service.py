"""Validation service: orchestrates analysis-v1 over one frozen snapshot.

Pure functions, no database or network. ``analyze`` is the public entry
point: it validates envelopes, derives work units and skills, resolves
claims, runs detection signals, builds the graph projection and computes
the disposition. Deterministic: replaying the same inputs yields the same
output byte for byte (all lists are sorted with canonical tie-breaks).
"""

from __future__ import annotations

import hashlib
import json
from typing import Any

from . import contracts as c
from .claims import ClaimResult, build_claim_units, resolve_claims
from .github.report import build_github_report
from .graph import build_graph
from .signals import compute_signals
from .skills import SkillResult, compute_skills
from .snapshot import Snapshot, build_snapshot
from .triage import Finding, ReviewCase, triage
from .units import Unit, build_assessment_units, build_event_units, build_rings_units


def _canonical_json(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), default=str)


def _manifest_digest(
    observations: list[dict[str, Any]],
    claims: list[dict[str, Any]] | None,
) -> str:
    payload = {
        "rules": {
            "analysis": c.RULES_VERSION,
            "detection": c.DETECTION_VERSION,
            "github": c.GITHUB_VERSION,
            "skill_dictionary": list(c.SKILL_IDS),
            "predicates": list(c.PREDICATES),
        },
        "observation_digests": sorted(
            hashlib.sha256(_canonical_json(o).encode("utf-8")).hexdigest()
            for o in observations
        ),
        "claim_digests": sorted(
            hashlib.sha256(_canonical_json(cl).encode("utf-8")).hexdigest()
            for cl in (claims or [])
        ),
    }
    return hashlib.sha256(_canonical_json(payload).encode("utf-8")).hexdigest()


def _serialize_skills(skills: dict[str, SkillResult]) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for skill_id in c.SKILL_IDS:
        result = skills.get(skill_id)
        if result is None:
            continue
        entry: dict[str, Any] = {
            "level": result.level,
            "evidence_ids": list(result.evidence_ids),
            "independent_count": result.independent_count,
            "reason": result.reason,
            "next_anchor": result.next_anchor,
        }
        if result.level == 0:
            entry["level_zero_reviewed"] = result.level_zero_reviewed
        out[skill_id] = entry
    return out


def _serialize_units(units: list[Unit]) -> list[dict[str, Any]]:
    return [
        {
            "id": u.id,
            "skill": u.skill,
            "family": u.family,
            "kind": u.kind,
            "evidence_ids": list(u.evidence_ids),
            "action": u.action,
            "result": u.result,
            "independent": u.independent,
            "independent_kind": u.independent_kind,
            "note": u.note,
        }
        for u in sorted(units, key=lambda u: u.id)
    ]


def _serialize_claims(results: list[ClaimResult]) -> list[dict[str, Any]]:
    return [
        {
            "id": r.claim_id,
            "predicate": r.predicate,
            "label": r.label,
            "reason": r.reason,
            "evidence_ids": list(r.evidence_ids),
            "positive_ids": list(r.positive_ids),
            "opposing_ids": list(r.opposing_ids),
            "review_required": r.review_required,
        }
        for r in results
    ]


def _serialize_gaps(snapshot: Snapshot) -> list[dict[str, Any]]:
    return [
        {"code": g.code, "reason": g.reason, "observation_id": g.observation_id}
        for g in snapshot.gaps
    ]


def analyze(
    observations: list[dict[str, Any]],
    claims: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Analyze one frozen consented batch revision (docs/02-analysis.md).

    ``observations``: Module 01 envelopes (docs/01-collection.md).
    ``claims``: optional candidate-confirmed atomic claims.
    """
    snapshot = build_snapshot(observations)
    rings_units, uncertain_tasks = build_rings_units(snapshot)
    event_units = build_event_units(snapshot)
    assessment_units = build_assessment_units(snapshot)
    claim_results = resolve_claims(claims or [], snapshot, rings_units, assessment_units)
    claim_units = build_claim_units(claim_results, snapshot, assessment_units)
    units = event_units + claim_units
    skills = compute_skills(units)
    signals = compute_signals(snapshot)
    result = triage(snapshot, signals, units, claim_results, uncertain_tasks)
    nodes, edges = build_graph(snapshot, units, claim_results, claims or [])

    reach: dict[str, Any] = {}
    github_report = build_github_report(snapshot)
    if github_report:
        reach["github"] = github_report["report"]
        for conflict in github_report["conflicts"]:
            result.findings.append(
                Finding(
                    rule=f"{c.GITHUB_VERSION}:normalize",
                    code=c.ATTRIBUTION_CONFLICT,
                    reason=(
                        f"change {conflict['change_ref']}: {conflict['reason']}"
                    ),
                    evidence_ids=tuple(conflict["evidence_ids"]),
                    severity="high",
                    uncertainty="low",
                    alternative="duplicate collection records may disagree; keep both visible",
                )
            )
            result.flagged = True
            result.review_cases.append(
                ReviewCase(
                    code=c.ATTRIBUTION_CONFLICT,
                    reason=conflict["reason"],
                    evidence_ids=tuple(conflict["evidence_ids"]),
                    severity="high",
                )
            )
        result.findings.sort(
            key=lambda f: (-c.SEVERITY_RANK[f.severity], f.code, f.evidence_ids)
        )
        result.review_cases.sort(
            key=lambda r: (-c.SEVERITY_RANK[r.severity], r.code)
        )
        if result.flagged:
            result.disposition = "flagged"
        elif result.review_cases:
            result.disposition = "review"

    return {
        "disposition": result.disposition,
        "state": result.state,
        "skills": _serialize_skills(skills),
        "findings": [
            {
                "rule": f.rule,
                "code": f.code,
                "reason": f.reason,
                "evidence_ids": list(f.evidence_ids),
                "severity": f.severity,
                "uncertainty": f.uncertainty,
                "alternative": f.alternative,
            }
            for f in result.findings
        ],
        "claims": _serialize_claims(claim_results),
        "units": _serialize_units(units),
        "nodes": nodes,
        "edges": edges,
        "gaps": _serialize_gaps(snapshot),
        "reach": reach,
        "review": {
            "required": result.review_required,
            "cases": [
                {
                    "code": case.code,
                    "reason": case.reason,
                    "evidence_ids": list(case.evidence_ids),
                    "severity": case.severity,
                }
                for case in result.review_cases
            ],
        },
        "manifest": {
            "digest": _manifest_digest(observations, claims),
            "rules": {
                "analysis": c.RULES_VERSION,
                "detection": c.DETECTION_VERSION,
                "github": c.GITHUB_VERSION,
            },
            "counts": {
                "observations": len(snapshot.observations),
                "invalid_records": len(snapshot.gaps),
                "claims": len(claim_results),
                "units": len(units),
            },
        },
    }
