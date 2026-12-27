"""Explicit, per-use reviewer briefs over validated evidence.

The candidate confirms a separate summary disclosure for one analysis. The
model receives only closed enums, booleans and per-request sequential
ordinals derived from that analysis. The response is checked against the
packet before anything is stored. A reviewer can read a shared brief only
after claiming the case atomically; another case is never returned.

The Brief model lives here so the existing database module stays unchanged.
Its foreign key cascades with the analysis, so revoking the underlying scope
also removes the summary through the existing batch purge.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime
from typing import Any, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException
from sqlalchemy import ForeignKey, select
from sqlalchemy.orm import Mapped, mapped_column

from ..config import settings
from ..db import (
    Analysis,
    AnalysisPlan,
    Base,
    Batch,
    DB,
    Observation,
    Review,
    Scope,
    active,
    check,
    now,
    require,
)
from ..identity import Actor, Body, allow, context
from .client import (
    BRIEF_CLAIM_LABELS,
    BRIEF_CONFIG_VERSION,
    BRIEF_CONFLICT_LIMIT,
    BRIEF_DISCLOSURE,
    BRIEF_DISCLOSURE_VERSION,
    BRIEF_FINDING_FAMILIES,
    BRIEF_FINDING_SEVERITIES,
    BRIEF_FINDING_SEVERITY_RANK,
    BRIEF_GAPS,
    BRIEF_LIMITATIONS,
    BRIEF_NEXT_STEPS,
    BRIEF_RULE_FAMILIES,
    BRIEF_SIGNALS,
    OpenRouterClient,
)
from ..validation.contracts import PREDICATES, SKILL_IDS

router = APIRouter()

UNIT_KINDS: tuple[str, ...] = (
    "rings",
    "forge",
    "cp",
    "ml",
    "release",
    "assessment",
    "claim",
)
SUPPORT_RANK = {
    "supporting": 0,
    "partial": 1,
    "insufficient": 2,
    "contradicting": 3,
}
CONFLICT_FINDINGS: dict[str, tuple[str, str]] = {
    "attribution_conflict": ("attribution_conflict", "conflicting"),
    "conflicting_evidence": ("conflicting_evidence", "conflicting"),
    "claim_contradicted": ("claim_contradicted", "contradicting"),
    "duplicate_delivery": ("duplicate_delivery", "conflicting"),
    "invalid_proof": ("invalid_proof", "conflicting"),
    "credential_holder_mismatch": ("credential_holder_mismatch", "conflicting"),
    "padding_contradiction": ("padding_contradiction", "conflicting"),
    "uncertain_order": ("uncertain_order", "conflicting"),
    "level_zero": ("assessed_failure", "contradicting"),
    "commit_burst_farming": ("commit_burst_farming", "conflicting"),
    "bulk_code_dump": ("bulk_code_dump", "conflicting"),
    "trivial_self_merged_prs": ("trivial_self_merged_prs", "conflicting"),
    "unmodified_fork": ("unmodified_fork", "conflicting"),
    "commit_timestamp_skew": ("commit_timestamp_skew", "conflicting"),
    "cp_rating_spike": ("cp_rating_spike", "conflicting"),
    "cp_burst_ac_rate": ("cp_burst_ac_rate", "conflicting"),
    "cp_difficulty_cliff": ("cp_difficulty_cliff", "conflicting"),
    "ml_unverified_metric_jump": ("ml_unverified_metric_jump", "conflicting"),
    "cross_platform_contradiction": ("cross_platform_contradiction", "contradicting"),
    "self_report_only": ("self_report_only", "conflicting"),
}
MAX_UNIT_ITEMS = 60
MAX_CONFLICT_ITEMS = BRIEF_CONFLICT_LIMIT


class Brief(Base):
    __tablename__ = "briefs"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    analysis_id: Mapped[UUID] = mapped_column(
        ForeignKey("analyses.id", ondelete="CASCADE"), unique=True
    )
    owner: Mapped[UUID] = mapped_column(ForeignKey("user.id"), index=True)
    consent_version: Mapped[str]
    consent_at: Mapped[datetime]
    shared: Mapped[bool] = mapped_column(default=False)
    shared_at: Mapped[datetime | None]
    model_config_version: Mapped[str]
    packet_digest: Mapped[str]
    output: Mapped[dict]
    created: Mapped[datetime] = mapped_column(default=now)
    updated: Mapped[datetime] = mapped_column(default=now)


class SummaryConsent(Body):
    consent: Literal[True]
    disclosure_version: str
    share_reviewer: bool = False


class ShareToggle(Body):
    shared: bool


def _packet_digest(packet: dict) -> str:
    value = json.dumps(packet, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _unit_rows(report: dict, evidence_ids: set[str]) -> list[dict[str, Any]]:
    zero_ids: set[str] = set()
    for finding in report.get("findings") or []:
        if not isinstance(finding, dict):
            continue
        if finding.get("code") == "level_zero":
            zero_ids.update(str(value) for value in finding.get("evidence_ids") or [])
    rows: list[dict[str, Any]] = []
    for raw in report.get("units") or []:
        if not isinstance(raw, dict):
            continue
        skill = raw.get("skill")
        kind = raw.get("kind")
        if skill not in SKILL_IDS or kind not in UNIT_KINDS:
            continue
        actual = {
            str(value) for value in (raw.get("evidence_ids") or [])
        } & evidence_ids
        if not actual:
            continue
        action = raw.get("action") is True
        result = raw.get("result") is True
        independent = raw.get("independent") is True
        if actual & zero_ids:
            support = "contradicting"
        elif action and result:
            support = "supporting"
        elif action or result:
            support = "partial"
        else:
            support = "insufficient"
        rows.append(
            {
                "unit_id": str(raw.get("id") or ""),
                "skill": skill,
                "kind": kind,
                "action": action,
                "result": result,
                "independent": independent,
                "support": support,
            }
        )
    return rows


def _select_units(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    groups: dict[str, list[dict[str, Any]]] = {skill: [] for skill in SKILL_IDS}
    for row in rows:
        groups[row["skill"]].append(row)
    for skill in groups:
        groups[skill].sort(
            key=lambda row: (SUPPORT_RANK[row["support"]], row["unit_id"])
        )
    selected: list[dict[str, Any]] = []
    depth = 0
    while len(selected) < MAX_UNIT_ITEMS:
        added = False
        for skill in SKILL_IDS:
            group = groups[skill]
            if depth < len(group):
                selected.append(group[depth])
                added = True
                if len(selected) == MAX_UNIT_ITEMS:
                    break
        if not added:
            break
        depth += 1
    selected.sort(
        key=lambda row: (
            SKILL_IDS.index(row["skill"]),
            SUPPORT_RANK[row["support"]],
            row["unit_id"],
        )
    )
    return selected


def _conflict_rows(
    report: dict, evidence_ids: set[str]
) -> tuple[list[dict[str, Any]], set[str]]:
    rows: list[dict[str, Any]] = []
    codes: set[str] = set()
    for finding in report.get("findings") or []:
        if not isinstance(finding, dict):
            continue
        # A timing discrepancy alone does not establish a conflict. Keep the
        # triage decision authoritative, including after a human resolution.
        if (
            finding.get("code") == "padding_contradiction"
            and report.get("disposition") == "clear"
        ):
            continue
        mapped = CONFLICT_FINDINGS.get(finding.get("code"))
        if mapped is None:
            continue
        code, support = mapped
        codes.add(finding["code"])
        actual = {
            str(value) for value in (finding.get("evidence_ids") or [])
        } & evidence_ids
        if not actual:
            continue
        rows.append(
            {
                "skill": "none",
                "kind": "finding",
                "action": "observed",
                "result": "unconfirmed",
                "independent": False,
                "support": support,
                "gap": None,
                "conflict": code,
                "affected_count": len(actual),
            }
        )
    return rows[:MAX_CONFLICT_ITEMS], codes


def _finding_codes(report: dict) -> set[str]:
    return {
        str(finding.get("code"))
        for finding in report.get("findings") or []
        if isinstance(finding, dict) and finding.get("code")
    }


def _claim_rows(report: dict) -> list[dict[str, Any]]:
    return [row for row in report.get("claims") or [] if isinstance(row, dict)]


def _finding_summaries(
    report: dict, evidence_ids: set[str]
) -> list[dict[str, Any]]:
    """Return only closed forensic facts; never reasons, refs or alternatives."""
    summaries: list[dict[str, Any]] = []
    for finding in report.get("findings") or []:
        if not isinstance(finding, dict):
            continue
        code = finding.get("code")
        if not isinstance(code, str) or code not in BRIEF_FINDING_FAMILIES:
            continue
        severity = finding.get("severity")
        if severity not in BRIEF_FINDING_SEVERITIES:
            severity = "unknown"
        raw_ids = finding.get("evidence_ids")
        count = 0
        if isinstance(raw_ids, (list, tuple, set)):
            count = len({str(value) for value in raw_ids} & evidence_ids)
        summaries.append(
            {
                "code": code,
                "severity": severity,
                "rule_family": BRIEF_FINDING_FAMILIES[code],
                "evidence_count": count,
            }
        )
    summaries.sort(
        key=lambda row: (
            BRIEF_FINDING_SEVERITY_RANK[row["severity"]],
            BRIEF_RULE_FAMILIES.index(row["rule_family"]),
            row["code"],
            -row["evidence_count"],
        )
    )
    return summaries


def _skill_summary(report: dict) -> list[dict[str, Any]]:
    raw = report.get("skills")
    if not isinstance(raw, dict):
        return []
    rows: list[dict[str, Any]] = []
    for skill in SKILL_IDS:
        info = raw.get(skill)
        if not isinstance(info, dict):
            continue
        level = info.get("level")
        independent = info.get("independent_count")
        if type(level) is not int or not 1 <= level <= 4:
            continue
        if type(independent) is not int or independent < 0:
            continue
        rows.append(
            {
                "skill": skill,
                "level": level,
                "independent_count": independent,
            }
        )
    return rows


def build_packet(
    report: dict, *, batch_state: str, evidence_ids: set[str]
) -> dict[str, Any]:
    """Derive the smallest cited packet that is still faithful to the report."""
    evidence = {str(value) for value in evidence_ids}
    findings = _finding_codes(report)
    finding_summaries = _finding_summaries(report, evidence)
    skill_summary = _skill_summary(report)
    units = _unit_rows(report, evidence)
    conflict_rows, conflict_codes = _conflict_rows(report, evidence)
    selected = _select_units(units)
    has_supporting = any(row["support"] == "supporting" for row in units)

    disposition = report.get("disposition")
    if disposition not in ("clear", "review", "flagged", "insufficient"):
        disposition = "insufficient"
    state = report.get("state")
    if conflict_codes and disposition == "clear":
        disposition = "insufficient"
    if not has_supporting and not conflict_codes:
        disposition = "insufficient"
    if state == "insufficient" and disposition == "clear":
        disposition = "insufficient"
    review_section = report.get("review") or {}
    review_required = (
        bool(review_section.get("required"))
        or disposition in ("review", "flagged")
        or bool(conflict_codes)
    )

    gaps: set[str] = set()
    for gap in report.get("gaps") or []:
        if isinstance(gap, dict):
            code = gap.get("code")
            if code in BRIEF_GAPS:
                gaps.add(code)
    if "sparse_evidence" in findings or state == "insufficient":
        gaps.add("sparse_evidence")
    if (
        not units
        or not has_supporting
        or state == "insufficient"
        or disposition == "insufficient"
    ):
        gaps.add("insufficient_evidence")

    claims = _claim_rows(report)
    insufficient_claims = [row for row in claims if row.get("label") == "insufficient"]
    has_independent = any(row["independent"] for row in units)
    signals = sorted(findings & set(BRIEF_SIGNALS), key=BRIEF_SIGNALS.index)
    claim_payloads: list[dict[str, Any]] = []
    seen_claims: set[tuple[str, str]] = set()
    for preferred in ("insufficient", "contradicted", "conflicting", "supported"):
        for row in claims:
            predicate = row.get("predicate")
            label = row.get("label")
            if label != preferred:
                continue
            if predicate not in PREDICATES or label not in BRIEF_CLAIM_LABELS:
                continue
            key = (predicate, label)
            if key in seen_claims:
                continue
            seen_claims.add(key)
            claim_payloads.append({"predicate": predicate, "label": label})
            if len(claim_payloads) == 20:
                break
        if len(claim_payloads) == 20:
            break

    limitations: set[str] = set()
    if review_required:
        limitations.add("review_open")
    if conflict_codes:
        limitations.add("conflicts_present")
    if gaps:
        limitations.add("gaps_present")
    if not has_independent:
        limitations.add("no_independent_confirmation")
    if batch_state == "partial":
        limitations.add("partial_collection")
    if insufficient_claims:
        limitations.add("insufficient_claim")
    if "sparse_evidence" in findings or state == "insufficient":
        limitations.add("sparse_evidence")
    if not has_supporting:
        limitations.add("sparse_evidence")
    if "repeated_trace" in findings:
        limitations.add("repeated_trace")
    if "interval_regularity" in findings:
        limitations.add("regular_interval_pattern")
    if "idle_fraction" in findings:
        limitations.add("low_active_fraction")

    required: set[str] = set()
    if review_required:
        required.add("await_reviewer")
    if conflict_codes:
        required.add("resolve_conflict")
    if gaps or insufficient_claims:
        required.add("request_additional_source")
    if "attribution_conflict" in findings:
        required.add("confirm_attribution")
    if "uncertain_order" in findings:
        required.add("confirm_event_order")
    if "level_zero" in findings:
        required.add("review_assessed_failure")
    if any(
        row.get("predicate") == "improved_metric" and row.get("label") == "insufficient"
        for row in insufficient_claims
    ):
        required.add("provide_comparable_baseline")
    if not has_independent:
        required.add("request_independent_review")
    if not required:
        required.add("none")

    if required == {"none"}:
        available_steps = {"none"}
    else:
        available_steps = set(required)
        if gaps:
            available_steps.add("collect_missing_stream")
        if conflict_codes:
            available_steps.add("request_additional_source")

    items: list[dict[str, Any]] = [
        {
            "kind": row["kind"],
            "skill": row["skill"],
            "action": "observed" if row["action"] else "missing",
            "result": "confirmed" if row["result"] else "unconfirmed",
            "independent": row["independent"],
            "support": row["support"],
            "gap": None,
            "conflict": None,
        }
        for row in selected
    ]
    items.extend(
        {
            "kind": row["kind"],
            "skill": row["skill"],
            "action": row["action"],
            "result": row["result"],
            "independent": row["independent"],
            "support": row["support"],
            "gap": row["gap"],
            "conflict": row["conflict"],
        }
        for row in conflict_rows
    )
    for ordinal, item in enumerate(items, 1):
        item["ordinal"] = ordinal
    finding_items = [item for item in items if item["kind"] == "finding"]
    conflicts = [
        {
            "ordinal": item["ordinal"],
            "code": item["conflict"],
            "affected_count": row["affected_count"],
        }
        for item, row in zip(finding_items, conflict_rows)
    ]
    skills = sorted({row["skill"] for row in selected}, key=SKILL_IDS.index)
    return {
        "disposition": disposition,
        "review_required": review_required,
        "partial": batch_state == "partial",
        "items": items,
        "conflicts": conflicts,
        "findings": finding_summaries,
        "gaps": sorted(gaps),
        "skills": skills,
        "skill_summary": skill_summary,
        "signals": signals,
        "claims": claim_payloads,
        "available_limitations": sorted(limitations, key=BRIEF_LIMITATIONS.index),
        "required_next_steps": sorted(required, key=BRIEF_NEXT_STEPS.index),
        "available_next_steps": sorted(available_steps, key=BRIEF_NEXT_STEPS.index),
    }


def _brief_view(row: Brief) -> dict[str, Any]:
    return {
        "id": str(row.id),
        "analysis_id": str(row.analysis_id),
        "verdict": row.output["verdict"],
        "summary": row.output["summary"],
        "conflicts": row.output["conflicts"],
        "gaps": row.output["gaps"],
        "limitations": row.output["limitations"],
        "next_steps": row.output["next_steps"],
        "citations": row.output["citations"],
        "narrative_en": row.output.get("narrative_en", ""),
        "narrative_hi": row.output.get("narrative_hi", ""),
        "investigation_notes": row.output.get("investigation_notes", ""),
        "shared": row.shared,
        "shared_at": row.shared_at,
        "created": row.created,
        "updated": row.updated,
    }


def _response(state: str, row: Brief | None, review_available: bool) -> dict[str, Any]:
    return {
        "state": state,
        "disclosure_version": BRIEF_DISCLOSURE_VERSION,
        "disclosure": BRIEF_DISCLOSURE,
        "review_available": review_available,
        "brief": _brief_view(row) if row is not None else None,
    }


async def _review_available(db, analysis_id: UUID) -> bool:
    return (
        await db.scalar(select(Review.id).where(Review.analysis_id == analysis_id))
    ) is not None


async def _candidate_analysis(db, user, aid: UUID):
    allow(user, "candidate")
    analysis = await require(db, Analysis, aid)
    check(analysis.owner == user.id, 404)
    check(not analysis.retired, 410, "This analysis was superseded")
    scope = await require(db, Scope, analysis.scope_id)
    active(scope)
    return analysis, scope


@router.get("/analyses/{aid}/brief")
async def read_brief(aid: UUID, user: Actor, db: DB):
    analysis, _ = await _candidate_analysis(db, user, aid)
    row = await db.scalar(select(Brief).where(Brief.analysis_id == analysis.id))
    review_available = await _review_available(db, analysis.id)
    if row is not None:
        state = "ready"
    elif not settings.openrouter_api_key.strip():
        state = "disabled"
    else:
        plan = await db.get(AnalysisPlan, analysis.batch_id)
        status = plan.brief if plan and plan.analysis_id == analysis.id else "none"
        state = status if status in {"disabled", "unresolved"} else "none"
    return _response(state, row, review_available)


@router.post("/analyses/{aid}/brief")
async def create_brief(aid: UUID, body: SummaryConsent, user: Actor, db: DB):
    allow(user, "candidate")
    check(
        body.disclosure_version == BRIEF_DISCLOSURE_VERSION,
        409,
        "Refresh the page and review the current disclosure",
    )
    owner = user.id
    analysis, _ = await _candidate_analysis(db, user, aid)
    review_available = await _review_available(db, analysis.id)
    if body.share_reviewer:
        check(review_available, 409, "This analysis has no review case to share")
    row = await db.scalar(
        select(Brief).where(Brief.analysis_id == analysis.id).with_for_update()
    )
    if row is not None:
        row.consent_version = BRIEF_DISCLOSURE_VERSION
        row.consent_at = now()
        row.updated = now()
        if body.share_reviewer and not row.shared:
            row.shared = True
            row.shared_at = now()
        await db.flush()
        return _response("ready", row, review_available)

    batch = await require(db, Batch, analysis.batch_id)
    check(batch.owner == owner and batch.scope_id == analysis.scope_id, 404)
    check(batch.state in ("complete", "partial"), 409, "Collection is not ready")
    await context(db, owner)
    evidence_ids = {
        str(value)
        for value in await db.scalars(
            select(Observation.data["id"].astext).where(
                Observation.batch_id == batch.id
            )
        )
    }
    packet = build_packet(
        analysis.result, batch_state=batch.state, evidence_ids=evidence_ids
    )
    digest = _packet_digest(packet)
    # Close the read so no lock or open transaction is held during the call,
    # without discarding the work already accepted.
    await db.commit()
    async with OpenRouterClient(timeout=120) as client:
        result = await client.brief(packet)
    if result.state != "ok" or result.output is None:
        # A failed provider call never stores or returns a substituted summary.
        analysis = await require(db, Analysis, aid)
        check(analysis.owner == owner, 404)
        check(not analysis.retired, 410, "This analysis was superseded")
        active(await require(db, Scope, analysis.scope_id))
        return _response(
            result.state,
            None,
            await _review_available(db, analysis.id),
        )

    # Consent, ownership and the review case are re-read after the model call.
    analysis = await require(db, Analysis, aid, lock=True)
    check(analysis.owner == owner, 404)
    check(not analysis.retired, 410, "This analysis was superseded")
    scope = await require(db, Scope, analysis.scope_id, lock=True)
    active(scope)
    review_available = await _review_available(db, analysis.id)
    if body.share_reviewer:
        check(review_available, 409, "This analysis has no review case to share")
    row = await db.scalar(
        select(Brief).where(Brief.analysis_id == analysis.id).with_for_update()
    )
    if row is not None:
        row.consent_version = BRIEF_DISCLOSURE_VERSION
        row.consent_at = now()
        row.updated = now()
        if body.share_reviewer and not row.shared:
            row.shared = True
            row.shared_at = now()
        await db.flush()
        return _response("ready", row, review_available)
    row = Brief(
        analysis_id=analysis.id,
        owner=owner,
        consent_version=BRIEF_DISCLOSURE_VERSION,
        consent_at=now(),
        shared=body.share_reviewer,
        shared_at=now() if body.share_reviewer else None,
        model_config_version=BRIEF_CONFIG_VERSION,
        packet_digest=digest,
        output=result.output,
    )
    db.add(row)
    await db.flush()
    return _response("ready", row, review_available)


@router.post("/analyses/{aid}/brief/share")
async def share_brief(aid: UUID, body: ShareToggle, user: Actor, db: DB):
    analysis, _ = await _candidate_analysis(db, user, aid)
    row = await db.scalar(
        select(Brief).where(Brief.analysis_id == analysis.id).with_for_update()
    )
    check(row is not None, 404, "Create a summary first")
    if body.shared:
        check(
            await _review_available(db, analysis.id),
            409,
            "This analysis has no review case to share",
        )
    row.shared = body.shared
    row.shared_at = now() if body.shared else None
    row.updated = now()
    await db.flush()
    return _response("ready", row, await _review_available(db, analysis.id))


@router.post("/reviews/{rid}/claim")
async def claim_review(rid: UUID, user: Actor, db: DB):
    allow(user, "reviewer")
    review = await require(db, Review, rid, lock=True)
    if review.assigned not in (None, user.id):
        raise HTTPException(404, "Not found")
    check(review.decision is None, 409, "This case is already resolved")
    analysis = await require(db, Analysis, review.analysis_id, lock=True)
    check(analysis.owner != user.id, 403, "You cannot review your own evidence")
    check(not analysis.retired, 409, "This case was superseded")
    active(await require(db, Scope, analysis.scope_id, lock=True))
    review.assigned = user.id
    await db.flush()
    return {"review_id": review.id, "analysis_id": analysis.id, "assigned": True}


@router.get("/reviews/{rid}/brief")
async def review_brief(rid: UUID, user: Actor, db: DB):
    allow(user, "reviewer")
    review = await require(db, Review, rid)
    if review.assigned != user.id:
        raise HTTPException(404, "Not found")
    analysis = await require(db, Analysis, review.analysis_id)
    check(analysis.owner != user.id, 404)
    check(
        not analysis.retired and review.decision is None,
        410,
        "This case is closed",
    )
    active(await require(db, Scope, analysis.scope_id))
    row = await db.scalar(select(Brief).where(Brief.analysis_id == analysis.id))
    if row is None or not row.shared:
        raise HTTPException(404, "No summary was shared for this case")
    return {"state": "ready", "brief": _brief_view(row)}
