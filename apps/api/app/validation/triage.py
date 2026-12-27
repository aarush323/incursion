"""Disposition triage (docs/02-analysis.md predicate resolution and triage).

Computes disposition in the documented order: reviewer-confirmed claim
contradiction or a directly verifiable invalid proof flags the affected
record; a demonstrable duplicate-delivery inconsistency flags and opens a
review; materially uncertain, sparse or unresolved conflicting cases go to
review; remaining supported evidence is clear. A flag is an evidence
state, never a finding of intent.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass, field
from typing import Any

from . import contracts as c
from .claims import (
    CONFLICTING,
    CONTRADICTED,
    INSUFFICIENT,
    ClaimResult,
)
from .signals import Signal
from .snapshot import Snapshot
from .units import Unit

FAMILY_CODES = frozenset(
    {c.INTERVAL_REGULARITY, c.REPEATED_TRACE, c.IDLE_FRACTION}
)

# GitHub/GitLab Anti-LARP findings: severity, uncertainty and a benign
# alternative explanation. A finding is an evidence state, never intent.
GITHUB_LARP_FINDINGS: dict[str, tuple[str, str, str]] = {
    c.COMMIT_BURST_FARMING: (
        "high",
        "medium",
        (
            "incremental edits, formatting sweeps or an automated sync running "
            "under the same account can also produce many tiny or rapid commits"
        ),
    ),
    c.BULK_CODE_DUMP: (
        "high",
        "medium",
        (
            "importing an existing project, scaffolding a template or migrating "
            "one's own code can legitimately create a large initial commit "
            "without pull requests or CI"
        ),
    ),
    c.TRIVIAL_SELF_MERGED_PRS: (
        "medium",
        "medium",
        (
            "maintainers often self-merge small documentation or follow-up fixes "
            "in their own repositories without external review"
        ),
    ),
    c.UNMODIFIED_FORK: (
        "medium",
        "medium",
        (
            "a fork may be kept only to propose upstream changes or bookmark a "
            "project; original work may exist outside this snapshot"
        ),
    ),
    c.COMMIT_TIMESTAMP_SKEW: (
        "medium",
        "medium",
        (
            "Rebasing or cherry-picking an old branch can also separate author "
            "and committer dates"
        ),
    ),
    c.CP_RATING_SPIKE: (
        "high",
        "medium",
        (
            "an experienced programmer on a new account or calibration contests "
            "can also produce a rapid rating increase"
        ),
    ),
    c.CP_BURST_AC_RATE: (
        "high",
        "medium",
        (
            "batch-submitting pre-solved solutions during virtual/practice "
            "contests can also produce rapid accepted submissions"
        ),
    ),
    c.CP_DIFFICULTY_CLIFF: (
        "medium",
        "medium",
        (
            "solving problems primarily on another judge or practicing from "
            "editorials can also skip the usual difficulty progression"
        ),
    ),
    c.ML_UNVERIFIED_METRIC_JUMP: (
        "medium",
        "medium",
        (
            "fine-tuning or an evaluation script run outside the tracked hub can "
            "also produce a high reported metric without tracked training lineage"
        ),
    ),
    c.CROSS_PLATFORM_CONTRADICTION: (
        "high",
        "medium",
        (
            "independently verified results on another platform, a newer account "
            "or private contest history may not be present in this snapshot"
        ),
    ),
    c.SELF_REPORT_ONLY: (
        "medium",
        "medium",
        (
            "self-reported details may be genuine but lack an independently "
            "connected platform, session or issuer source in this snapshot"
        ),
    ),
}

LARP_CODE_ALIASES: dict[str, tuple[str, ...]] = {
    c.SELF_REPORT_ONLY: (c.CROSS_PLATFORM_CONTRADICTION,),
}


@dataclass
class Finding:
    rule: str
    code: str
    reason: str
    evidence_ids: tuple[str, ...]
    severity: str
    uncertainty: str
    alternative: str


@dataclass
class ReviewCase:
    code: str
    reason: str
    evidence_ids: tuple[str, ...]
    severity: str


@dataclass
class Triage:
    disposition: str
    findings: list[Finding] = field(default_factory=list)
    review_cases: list[ReviewCase] = field(default_factory=list)
    flagged: bool = False
    state: str = "ready"

    @property
    def review_required(self) -> bool:
        return bool(self.review_cases)


def _finding(
    code: str,
    reason: str,
    evidence_ids: tuple[str, ...] = (),
    severity: str = "low",
    uncertainty: str = "low",
    alternative: str = "the observation may have a benign explanation",
) -> Finding:
    return Finding(
        rule=f"{c.DETECTION_VERSION}:{code}",
        code=code,
        reason=reason,
        evidence_ids=tuple(sorted(set(evidence_ids))),
        severity=severity,
        uncertainty=uncertainty,
        alternative=alternative,
    )


def _attribution_conflicts(snapshot: Snapshot, triage: Triage) -> None:
    by_change: dict[str, list[c.Observation]] = defaultdict(list)
    for obs in snapshot.observations:
        if obs.stream != "changes":
            continue
        ref = obs.facts.get("change_ref")
        if isinstance(ref, str):
            by_change[ref].append(obs)
    for change_ref, changes in sorted(by_change.items()):
        authors = {o.facts.get("candidate_author") for o in changes}
        states = {o.facts.get("state") for o in changes}
        ids = tuple(sorted(o.id for o in changes))
        if len(changes) > 1 and True in authors and False in authors:
            triage.findings.append(
                _finding(
                    c.ATTRIBUTION_CONFLICT,
                    f"change {change_ref} carries conflicting authorship records",
                    ids,
                    severity="high",
                    uncertainty="low",
                    alternative="a rebase or import may duplicate records; both revisions remain visible",
                )
            )
        if len(changes) > 1 and "merged" in states and "closed" in states:
            triage.findings.append(
                _finding(
                    c.CONFLICTING_EVIDENCE,
                    f"change {change_ref} carries conflicting merge states",
                    ids,
                    severity="medium",
                    uncertainty="medium",
                    alternative="the records may come from different collection times",
                )
            )


def _proof_findings(snapshot: Snapshot, triage: Triage) -> None:
    for obs in snapshot.observations:
        if obs.stream == "credentials" and obs.facts.get("proof") == "invalid":
            triage.findings.append(
                _finding(
                    c.INVALID_PROOF,
                    "a credential proof is directly verifiable as invalid",
                    (obs.id,),
                    severity="high",
                    uncertainty="low",
                    alternative="the proof format may be unsupported by this issuer",
                )
            )
            triage.flagged = True
        if obs.stream == "credentials" and obs.facts.get("holder") == "mismatch":
            triage.findings.append(
                _finding(
                    c.CREDENTIAL_HOLDER_MISMATCH,
                    "credential recipient binding does not match the holder",
                    (obs.id,),
                    severity="high",
                    uncertainty="low",
                    alternative="a name collision can produce a mismatch",
                )
            )
            triage.flagged = True
        if obs.stream == "releases" and obs.facts.get("attestation") == "invalid":
            triage.findings.append(
                _finding(
                    c.INVALID_PROOF,
                    "release provenance attestation is invalid",
                    (obs.id,),
                    severity="high",
                    uncertainty="low",
                    alternative="the attestation may target a different revision",
                )
            )
            triage.flagged = True


def _signal_findings(signals: list[Signal], triage: Triage) -> None:
    by_code: dict[str, Signal] = {s.code: s for s in signals}
    if c.DUPLICATE_DELIVERY in by_code:
        signal = by_code[c.DUPLICATE_DELIVERY]
        triage.findings.append(
            _finding(
                c.DUPLICATE_DELIVERY,
                signal.detail,
                signal.evidence_ids,
                severity="high",
                uncertainty="low",
                alternative=(
                    "the same output may be legitimately re-delivered across tasks; "
                    "interpretation of intent requires human review"
                ),
            )
        )
        triage.flagged = True
        triage.review_cases.append(
            ReviewCase(
                code=c.DUPLICATE_DELIVERY,
                reason=signal.detail,
                evidence_ids=signal.evidence_ids,
                severity="high",
            )
        )
    if c.PADDING_CONTRADICTION in by_code:
        signal = by_code[c.PADDING_CONTRADICTION]
        triage.findings.append(
            _finding(
                c.PADDING_CONTRADICTION,
                signal.detail,
                signal.evidence_ids,
                severity="high",
                uncertainty="medium",
                alternative="activity between recorded events may fall outside the window",
            )
        )
    family_hits = [s for s in signals if s.code in FAMILY_CODES]
    for signal in family_hits:
        triage.findings.append(
            _finding(
                signal.code,
                signal.detail,
                signal.evidence_ids,
                severity="low",
                uncertainty="medium",
                alternative=(
                    "scheduled jobs, accessibility macros or background automation "
                    "can produce regular activity"
                ),
            )
        )
    # Two independent signal families plus a concrete inconsistency -> review.
    if len({s.code for s in family_hits}) >= 2 and c.PADDING_CONTRADICTION in by_code:
        evidence = tuple(
            sorted({oid for s in family_hits for oid in s.evidence_ids})
        )
        triage.review_cases.append(
            ReviewCase(
                code=c.REVIEW_REQUIRED,
                reason=(
                    "two independent regularity signal families plus a claimed "
                    "versus observed active-time contradiction"
                ),
                evidence_ids=evidence,
                severity="medium",
            )
        )
    if len({s.code for s in family_hits}) >= 2 and c.DUPLICATE_DELIVERY in by_code:
        triage.review_cases.append(
            ReviewCase(
                code=c.REVIEW_REQUIRED,
                reason=(
                    "repeated traces accompany a duplicate-delivery inconsistency; "
                    "a human must interpret intent"
                ),
                evidence_ids=tuple(sorted({oid for s in family_hits for oid in s.evidence_ids})),
                severity="high",
            )
        )
    larp_signals = [s for s in signals if s.code in GITHUB_LARP_FINDINGS]
    for signal in larp_signals:
        for code in (signal.code, *LARP_CODE_ALIASES.get(signal.code, ())):
            severity, uncertainty, alternative = GITHUB_LARP_FINDINGS[code]
            triage.findings.append(
                _finding(
                    code,
                    signal.detail,
                    signal.evidence_ids,
                    severity=severity,
                    uncertainty=uncertainty,
                    alternative=alternative,
                )
            )
            triage.review_cases.append(
                ReviewCase(
                    code=code,
                    reason=signal.detail,
                    evidence_ids=signal.evidence_ids,
                    severity=severity,
                )
            )
    # Two or more independent GitHub/GitLab LARP signals together flag the
    # snapshot and always open a review case.
    if len(larp_signals) >= 2:
        triage.flagged = True
        triage.review_cases.append(
            ReviewCase(
                code=c.REVIEW_REQUIRED,
                reason=(
                    "multiple independent GitHub activity anomaly signals observed "
                    "together: " + ", ".join(sorted(s.code for s in larp_signals))
                ),
                evidence_ids=tuple(
                    sorted({oid for s in larp_signals for oid in s.evidence_ids})
                ),
                severity="high",
            )
        )


def _claim_findings(results: list[ClaimResult], triage: Triage) -> None:
    for result in results:
        label = result.label
        subject = result.predicate or "unknown"
        if result.invalid:
            triage.findings.append(
                _finding(
                    c.INVALID_CLAIM,
                    f"claim for {subject} is malformed: {result.reason}",
                    severity="low",
                    uncertainty="low",
                    alternative="the candidate can re-author a structured claim",
                )
            )
        elif label == CONTRADICTED:
            triage.findings.append(
                _finding(
                    c.CLAIM_CONTRADICTED,
                    f"{subject} claim contradicted by authoritative records: {result.reason}",
                    result.evidence_ids,
                    severity="high",
                    uncertainty="low",
                    alternative="a rebase, import or later correction may explain the record",
                )
            )
            triage.flagged = True
            if result.review_required:
                triage.review_cases.append(
                    ReviewCase(
                        code=c.CLAIM_CONTRADICTED,
                        reason=result.reason,
                        evidence_ids=result.evidence_ids,
                        severity="high",
                    )
                )
        elif label == CONFLICTING:
            triage.findings.append(
                _finding(
                    c.CONFLICTING_EVIDENCE,
                    f"{subject} claim has comparable supporting and contrary evidence",
                    result.evidence_ids,
                    severity="medium",
                    uncertainty="medium",
                    alternative="the conflicting records may target different scopes",
                )
            )
            triage.review_cases.append(
                ReviewCase(
                    code=c.CONFLICTING_EVIDENCE,
                    reason=result.reason,
                    evidence_ids=result.evidence_ids,
                    severity="medium",
                )
            )
        elif label == INSUFFICIENT and result.review_required:
            triage.review_cases.append(
                ReviewCase(
                    code=c.REVIEW_REQUIRED,
                    reason=f"consequential ambiguity for {subject}: {result.reason}",
                    evidence_ids=result.evidence_ids,
                    severity="medium",
                )
            )


def _sparse_check(
    units: list[Unit], results: list[ClaimResult], triage: Triage
) -> None:
    useful = any(u.action for u in units) or any(
        r.label in ("supported", "contradicted", "conflicting") for r in results
    )
    if useful:
        return
    triage.state = "insufficient"
    triage.findings.append(
        _finding(
            c.SPARSE_EVIDENCE,
            "no attributable, relevant evidence exists in the snapshot; no skill endorsement is produced",
            severity="medium",
            uncertainty="low",
            alternative="additional consented sources may provide evidence",
        )
    )
    triage.review_cases.append(
        ReviewCase(
            code=c.SPARSE_EVIDENCE,
            reason="sparse required evidence; a human decides whether to request additional sources",
            evidence_ids=(),
            severity="medium",
        )
    )


def _level_zero_findings(units: list[Unit], triage: Triage) -> None:
    for unit in units:
        if unit.level_zero:
            triage.findings.append(
                _finding(
                    c.LEVEL_ZERO,
                    f"skill {unit.skill}: a directly assessed task explicitly failed the rubric",
                    unit.evidence_ids,
                    severity="low",
                    uncertainty="low",
                    alternative="a later passing assessment supersedes this result",
                )
            )


def triage(
    snapshot: Snapshot,
    signals: list[Signal],
    units: list[Unit],
    claim_results: list[ClaimResult],
    uncertain_tasks: list[tuple[str, tuple[str, ...]]] | None = None,
) -> Triage:
    result = Triage(disposition="clear")
    for gap in snapshot.gaps:
        result.findings.append(
            Finding(
                rule=f"{c.RULES_VERSION}:ingest",
                code=gap.code,
                reason=gap.reason,
                evidence_ids=(),
                severity="low",
                uncertainty="low",
                alternative="the record was dropped and cannot support evidence",
            )
        )
    for task_ref, evidence in uncertain_tasks or []:
        result.findings.append(
            _finding(
                c.UNCERTAIN_ORDER,
                f"task {task_ref}: tied timestamps without sequence information; "
                "event order unknown, no recovery inferred",
                evidence,
                severity="low",
                uncertainty="medium",
                alternative="events may still describe a genuine fail-edit-pass recovery",
            )
        )
    _attribution_conflicts(snapshot, result)
    _proof_findings(snapshot, result)
    _signal_findings(signals, result)
    _claim_findings(claim_results, result)
    _level_zero_findings(units, result)
    _sparse_check(units, claim_results, result)

    if result.flagged:
        result.disposition = "flagged"
    elif result.review_required:
        result.disposition = "review"

    result.findings.sort(
        key=lambda f: (-c.SEVERITY_RANK[f.severity], f.code, f.evidence_ids)
    )
    result.review_cases.sort(key=lambda r: (-c.SEVERITY_RANK[r.severity], r.code))
    return result
