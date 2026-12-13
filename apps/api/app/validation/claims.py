"""Atomic claim resolution (docs/02-analysis.md predicate resolution).

Every assertion is untrusted. A claim resolves to supported, contradicted,
conflicting or insufficient against typed observations only. Numeric claims
compute 100 x (before - after) / before with decimal arithmetic; exact
percentages use half the last displayed digit as rounding tolerance and are
never rounded before comparison. A missing source never refutes.
"""

from __future__ import annotations

import hashlib
from collections import defaultdict
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any, Iterable

from . import contracts as c
from .contracts import Snapshot
from .units import Unit, _unit_id

MATERIALLY_ADVERSE = frozenset(
    {
        "holds_credential",
        "merged_change",
        "published_release",
        "achieved_result",
        "improved_metric",
        "implemented_cache",
        "trained_model",
    }
)
CONSEQUENTIAL = MATERIALLY_ADVERSE

SUPPORTED = "supported"
CONTRADICTED = "contradicted"
CONFLICTING = "conflicting"
INSUFFICIENT = "insufficient"


@dataclass(frozen=True)
class ClaimResult:
    claim_id: str | None
    predicate: str
    label: str
    reason: str
    positive_ids: tuple[str, ...]
    opposing_ids: tuple[str, ...]
    review_required: bool
    invalid: bool = False

    @property
    def evidence_ids(self) -> tuple[str, ...]:
        return tuple(sorted(set(self.positive_ids) | set(self.opposing_ids)))


def _claim_key(raw: dict[str, Any]) -> str:
    digest = hashlib.sha256(
        _canonical_bytes(raw), usedforsecurity=True
    ).hexdigest()[:16]
    return f"claim:{raw.get('predicate', 'unknown')}:{digest}"


def _canonical_bytes(raw: dict[str, Any]) -> bytes:
    import json

    return json.dumps(raw, sort_keys=True, separators=(",", ":"), default=str).encode(
        "utf-8"
    )


def _ids(observations: Iterable[c.Observation]) -> tuple[str, ...]:
    return tuple(sorted(o.id for o in observations))


def _resolve_result(
    claim: dict[str, Any],
    positive: list[c.Observation],
    opposing: list[c.Observation],
    reason_supported: str,
    reason_contradicted: str,
    reason_insufficient: str,
    *,
    conflicting: bool = False,
    ambiguous: bool = False,
) -> ClaimResult:
    predicate = str(claim["predicate"])
    claim_id = claim.get("id")
    if not isinstance(claim_id, str):
        claim_id = None
    if conflicting:
        return ClaimResult(
            claim_id=claim_id,
            predicate=predicate,
            label=CONFLICTING,
            reason="comparable positive and contrary evidence",
            positive_ids=_ids(positive),
            opposing_ids=_ids(opposing),
            review_required=True,
        )
    if opposing:
        return ClaimResult(
            claim_id=claim_id,
            predicate=predicate,
            label=CONTRADICTED,
            reason=reason_contradicted,
            positive_ids=_ids(positive),
            opposing_ids=_ids(opposing),
            review_required=predicate in MATERIALLY_ADVERSE,
        )
    if positive:
        return ClaimResult(
            claim_id=claim_id,
            predicate=predicate,
            label=SUPPORTED,
            reason=reason_supported,
            positive_ids=_ids(positive),
            opposing_ids=(),
            review_required=False,
        )
    return ClaimResult(
        claim_id=claim_id,
        predicate=predicate,
        label=INSUFFICIENT,
        reason=reason_insufficient,
        positive_ids=(),
        opposing_ids=(),
        review_required=ambiguous and predicate in CONSEQUENTIAL,
    )


# --------------------------------------------------------------------------
# Numeric metric math (docs/02 atomic investigation example).
# --------------------------------------------------------------------------


def _tolerance(claimed: Any) -> Decimal | None:
    """Half the last displayed digit of the claimed percentage."""
    if isinstance(claimed, bool) or claimed is None:
        return None
    if isinstance(claimed, int):
        return Decimal("0.5")
    if isinstance(claimed, Decimal):
        text = format(claimed, "f")
    elif isinstance(claimed, float):
        text = repr(claimed)
    else:
        text = str(claimed).strip()
    text = text.removesuffix("%").strip()
    if not text:
        return None
    try:
        Decimal(text)
    except InvalidOperation:
        return None
    decimals = len(text.split(".")[1]) if "." in text else 0
    return Decimal("0.5") * (Decimal("0.1") ** decimals)


def _to_decimal(value: Any) -> Decimal | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        return Decimal(str(value))
    except InvalidOperation:
        return None


def _percent_change(baseline: Decimal, observed: Decimal, direction: str) -> Decimal:
    if direction == "decreased":
        return Decimal(100) * (baseline - observed) / baseline
    return Decimal(100) * (observed - baseline) / baseline


def _comparable(benchmark: c.Observation) -> bool:
    facts = benchmark.facts
    return (
        isinstance(facts.get("baseline_workload_ref"), str)
        and isinstance(facts.get("observed_workload_ref"), str)
        and facts["baseline_workload_ref"] == facts["observed_workload_ref"]
        and isinstance(facts.get("baseline_environment_ref"), str)
        and isinstance(facts.get("observed_environment_ref"), str)
        and facts["baseline_environment_ref"] == facts["observed_environment_ref"]
    )


def _benchmarks_matching(
    snapshot: Snapshot, claim: dict[str, Any]
) -> list[c.Observation]:
    metric = claim.get("metric")
    unit = claim.get("unit")
    statistic = claim.get("statistic")
    out: list[c.Observation] = []
    for obs in snapshot.observations:
        if obs.stream != "benchmarks" or obs.origin == "import":
            continue
        if metric is not None and obs.facts.get("metric") != metric:
            continue
        if unit is not None and obs.facts.get("unit") != unit:
            continue
        if statistic is not None and obs.facts.get("statistic") != statistic:
            continue
        out.append(obs)
    return out


def _resolve_improved_metric(
    claim: dict[str, Any], snapshot: Snapshot
) -> ClaimResult:
    predicate = "improved_metric"
    claim_id = claim.get("id") if isinstance(claim.get("id"), str) else None
    metric = claim.get("metric")
    if metric not in c.BENCHMARK_METRICS:
        return ClaimResult(
            claim_id,
            predicate,
            INSUFFICIENT,
            "numeric claims require a supported metric (latency, throughput, accuracy, loss)",
            (),
            (),
            False,
        )
    direction = claim.get("direction")
    if direction not in ("decreased", "increased"):
        if metric in ("latency", "loss"):
            direction = "decreased"
        else:
            direction = "increased"
    benchmarks = _benchmarks_matching(snapshot, claim)
    comparable = [b for b in benchmarks if _comparable(b)]
    if not comparable:
        return ClaimResult(
            claim_id,
            predicate,
            INSUFFICIENT,
            "no comparable benchmark pair with matching workload and environment",
            (),
            (),
            False,
        )

    claimed_reduction = _to_decimal(claim.get("claimed_reduction"))
    before = _to_decimal(claim.get("before"))
    after = _to_decimal(claim.get("after"))
    tolerance = _tolerance(claim.get("claimed_reduction"))

    positive: list[c.Observation] = []
    opposing: list[c.Observation] = []
    for bench in comparable:
        baseline = _to_decimal(bench.facts.get("baseline"))
        observed = _to_decimal(bench.facts.get("observed"))
        if baseline is None or observed is None:
            continue
        if baseline == 0:
            continue  # positive baseline required; a zero baseline is unresolved
        actual = _percent_change(baseline, observed, direction)
        matched = False
        if claimed_reduction is not None and tolerance is not None:
            matched = abs(actual - claimed_reduction) <= tolerance
        elif before is not None and after is not None:
            if baseline == before and observed == after:
                matched = True
            elif (
                baseline == before and observed != after
            ) or (baseline != before and observed == after):
                matched = False
            else:
                continue
        else:
            continue
        (positive if matched else opposing).append(bench)

    if positive and opposing:
        return ClaimResult(
            claim_id,
            predicate,
            CONFLICTING,
            "comparable benchmark pairs both support and contradict the claimed change",
            _ids(positive),
            _ids(opposing),
            True,
        )
    if positive:
        return ClaimResult(
            claim_id,
            predicate,
            SUPPORTED,
            "a comparable benchmark pair reproduces the claimed change within rounding tolerance",
            _ids(positive),
            (),
            False,
        )
    if opposing:
        return ClaimResult(
            claim_id,
            predicate,
            CONTRADICTED,
            "a comparable benchmark pair does not reproduce the claimed change",
            (),
            _ids(opposing),
            True,
        )
    return ClaimResult(
        claim_id,
        predicate,
        INSUFFICIENT,
        "benchmark pairs exist but the claim lacks a numeric before/after or percentage to check",
        (),
        (),
        False,
    )


# --------------------------------------------------------------------------
# Predicate resolvers.
# --------------------------------------------------------------------------


def _changes(snapshot: Snapshot) -> list[c.Observation]:
    return [o for o in snapshot.observations if o.stream == "changes"]


def _resolve_authored_change(claim: dict[str, Any], snapshot: Snapshot) -> ClaimResult:
    change_ref = claim.get("change_ref")
    artifact_ref = claim.get("artifact_ref")
    matching: list[c.Observation] = []
    for change in _changes(snapshot):
        if isinstance(change_ref, str) and change.facts.get("change_ref") == change_ref:
            matching.append(change)
        elif isinstance(artifact_ref, str) and (
            change.artifact_ref == artifact_ref
            or change.facts.get("destination_ref") == artifact_ref
        ):
            matching.append(change)
    if not isinstance(change_ref, str) and not isinstance(artifact_ref, str):
        matching = [c for c in _changes(snapshot) if _true(c.facts.get("candidate_author"))]
    if not matching:
        return _resolve_result(
            claim, [], [], "", "", "no matching change observation",
        )
    positive = [c for c in matching if _true(c.facts.get("candidate_author"))]
    opposing = [c for c in matching if c.facts.get("candidate_author") is False]
    ambiguous = bool(matching) and not positive and not opposing
    return _resolve_result(
        claim,
        positive,
        opposing,
        "an attributed change exists for the referenced scope",
        "an authoritative change record attributes this work to another actor",
        "change attribution is unknown",
        ambiguous=ambiguous,
    )


def _resolve_reviewed_change(claim: dict[str, Any], snapshot: Snapshot) -> ClaimResult:
    change_ref = claim.get("change_ref")
    reviews = [
        o for o in snapshot.observations if o.stream == "reviews"
    ]
    if isinstance(change_ref, str):
        reviews = [r for r in reviews if r.facts.get("change_ref") == change_ref]
    positive = [r for r in reviews if _true(r.facts.get("candidate_reviewer"))]
    opposing: list[c.Observation] = []
    return _resolve_result(
        claim,
        positive,
        opposing,
        "a candidate review exists on the referenced change",
        "",
        "no candidate review observed for the referenced change",
    )


def _resolve_merged_change(claim: dict[str, Any], snapshot: Snapshot) -> ClaimResult:
    change_ref = claim.get("change_ref")
    matching: list[c.Observation] = []
    for change in _changes(snapshot):
        if not isinstance(change_ref, str):
            if change.facts.get("state") == "merged":
                matching.append(change)
        elif change.facts.get("change_ref") == change_ref:
            matching.append(change)
    if not matching:
        return _resolve_result(claim, [], [], "", "", "no matching change observation")
    positive = [c for c in matching if c.facts.get("state") == "merged"]
    opposing = [c for c in matching if c.facts.get("state") == "closed"]
    ambiguous = bool(matching) and not positive and not opposing
    return _resolve_result(
        claim,
        positive,
        opposing,
        "the referenced change is merged",
        "the referenced change is closed without a merge",
        "the referenced change is still open",
        ambiguous=ambiguous,
    )


def _resolve_published_release(
    claim: dict[str, Any], snapshot: Snapshot
) -> ClaimResult:
    version_ref = claim.get("version_ref")
    releases = [o for o in snapshot.observations if o.stream == "releases"]
    if isinstance(version_ref, str):
        releases = [
            r for r in releases if r.facts.get("version_ref") == version_ref
        ]
    if not releases:
        return _resolve_result(
            claim, [], [], "", "", "no release observation for the referenced version"
        )
    positive = [r for r in releases if r.facts.get("attestation") != "invalid"]
    opposing = [r for r in releases if r.facts.get("attestation") == "invalid"]
    return _resolve_result(
        claim,
        positive,
        opposing,
        "a platform release record exists for the referenced version",
        "the release provenance attestation is invalid",
        "no release observation for the referenced version",
    )


def _resolve_recovered_failure(
    claim: dict[str, Any], snapshot: Snapshot, rings_units: list[Unit]
) -> ClaimResult:
    task_ref = claim.get("task_ref")
    if isinstance(task_ref, str):
        matching = [u for u in rings_units if u.family == task_ref]
    else:
        matching = rings_units
    if not matching:
        workflow = [
            o
            for o in snapshot.observations
            if o.stream == "workflow"
            and (not isinstance(task_ref, str) or o.facts.get("task_ref") == task_ref)
        ]
        had_fail = any(o.facts.get("result") == "fail" for o in workflow)
        reason = (
            "the task shows a failure but no edit followed by a passing rerun"
            if had_fail
            else "no fail-edit-pass recovery observed for the referenced task"
        )
        return _resolve_result(claim, [], [], "", "", reason, ambiguous=had_fail)
    evidence = [
        snapshot.by_id[oid] for u in matching for oid in u.evidence_ids if oid in snapshot.by_id
    ]
    return _resolve_result(
        claim,
        evidence,
        [],
        "a same-task failure, edit and passing rerun is observed",
        "",
        "no recovery observed",
    )


def _resolve_solved_problem(claim: dict[str, Any], snapshot: Snapshot) -> ClaimResult:
    problem_ref = claim.get("problem_ref")
    event_ref = claim.get("event_ref") or claim.get("submission_ref")
    submissions = [
        o
        for o in snapshot.observations
        if o.stream == "submissions" and o.origin != "import"
    ]
    if isinstance(problem_ref, str):
        submissions = [
            s for s in submissions if s.facts.get("problem_ref") == problem_ref
        ]
    if isinstance(event_ref, str):
        targeted = [s for s in submissions if s.event_ref == event_ref]
        if targeted:
            verdict = targeted[0].facts.get("verdict")
            if verdict == "accepted":
                return _resolve_result(
                    claim, targeted, [], "the referenced submission is accepted", "", ""
                )
            return _resolve_result(
                claim,
                [],
                targeted,
                "",
                f"the referenced submission verdict is {verdict}, not accepted",
                "",
            )
    positive = [s for s in submissions if s.facts.get("verdict") == "accepted"]
    if positive:
        return _resolve_result(
            claim,
            positive,
            [],
            "an accepted submission exists for the referenced problem",
            "",
            "",
        )
    return _resolve_result(
        claim,
        [],
        [],
        "",
        "",
        "only non-accepted attempts observed; a non-final or missing verdict cannot support a solve",
    )


def _resolve_implemented_cache(
    claim: dict[str, Any], snapshot: Snapshot, assessment_units: list[Unit]
) -> ClaimResult:
    caching = [u for u in assessment_units if u.skill == "caching"]
    if not caching:
        return _resolve_result(
            claim,
            [],
            [],
            "",
            "",
            "no typed assessment or cache-path evidence observed; a latency change alone cannot establish a cache path",
        )
    positive_units = [u for u in caching if u.result and not u.level_zero]
    negative_units = [u for u in caching if u.level_zero]
    positive = [
        snapshot.by_id[oid] for u in positive_units for oid in u.evidence_ids if oid in snapshot.by_id
    ]
    opposing = [
        snapshot.by_id[oid] for u in negative_units for oid in u.evidence_ids if oid in snapshot.by_id
    ]
    return _resolve_result(
        claim,
        positive,
        opposing,
        "a typed assessment records an implemented cache path",
        "a reviewed assessment explicitly failed the cache criterion",
        "no cache-path evidence observed",
    )


def _resolve_distributed_operation(claim: dict[str, Any]) -> ClaimResult:
    claim_id = claim.get("id") if isinstance(claim.get("id"), str) else None
    return ClaimResult(
        claim_id,
        "distributed_operation",
        INSUFFICIENT,
        "no observation type establishes multiple cooperating nodes; "
        "benchmark environment refs alone cannot prove distribution",
        (),
        (),
        False,
    )


def _resolve_trained_model(claim: dict[str, Any], snapshot: Snapshot) -> ClaimResult:
    refs = {claim.get(k) for k in ("version_ref", "revision_ref") if isinstance(claim.get(k), str)}
    versions = [
        o
        for o in snapshot.observations
        if o.stream == "versions" and o.origin != "import"
    ]
    if refs:
        versions = [
            v
            for v in versions
            if v.facts.get("revision_ref") in refs
        ]
    positive = [
        v
        for v in versions
        if _true(v.facts.get("training_marker"))
        and _true(v.facts.get("candidate_author"))
    ]
    opposing = [
        v
        for v in versions
        if _true(v.facts.get("training_marker"))
        and v.facts.get("candidate_author") is False
    ]
    ambiguous = bool(versions) and not positive and not opposing
    return _resolve_result(
        claim,
        positive,
        opposing,
        "a training-marked version is attributed to the candidate",
        "an authoritative version record attributes the training run to another actor",
        "no attributed training-marked version observed",
        ambiguous=ambiguous,
    )


def _resolve_achieved_result(claim: dict[str, Any], snapshot: Snapshot) -> ClaimResult:
    claimed_outcome = claim.get("outcome")
    results = [o for o in snapshot.observations if o.stream == "results"]
    if not results:
        return _resolve_result(claim, [], [], "", "", "no hackathon result observed")
    confirmed = [r for r in results if _true(r.facts.get("organizer_confirmed"))]
    if claimed_outcome in ("winner", "finalist"):
        positive = [
            r for r in confirmed if r.facts.get("outcome") == claimed_outcome
        ]
        opposing = [
            r
            for r in confirmed
            if r.facts.get("outcome") in c.HACKATHON_OUTCOMES
            and r.facts.get("outcome") != claimed_outcome
        ]
        if positive:
            return _resolve_result(
                claim,
                positive,
                opposing if opposing else [],
                f"organizer-confirmed {claimed_outcome} result",
                "an organizer-confirmed result differs from the claim",
                "",
                conflicting=bool(positive and opposing),
            )
        return _resolve_result(
            claim,
            [],
            [],
            "",
            "",
            "the listing alone yields submitted; an organizer-confirmed result is required for this outcome",
        )
    if claimed_outcome == "submitted":
        positive = [r for r in results if r.facts.get("outcome") == "submitted"]
        return _resolve_result(
            claim,
            positive,
            [],
            "a submission listing exists",
            "",
            "no submission listing observed",
        )
    return _resolve_result(
        claim, [], [], "", "", "claim must state an outcome (submitted, finalist, winner)"
    )


def _resolve_holds_credential(claim: dict[str, Any], snapshot: Snapshot) -> ClaimResult:
    issuer = claim.get("issuer")
    credentials = [o for o in snapshot.observations if o.stream == "credentials"]
    if isinstance(issuer, str):
        credentials = [c for c in credentials if c.facts.get("issuer") == issuer]
    if not credentials:
        return _resolve_result(claim, [], [], "", "", "no credential observation found")
    positive = [
        c
        for c in credentials
        if c.facts.get("record") == "found"
        and c.facts.get("holder") == "bound"
        and c.facts.get("validity") == "current"
        and c.facts.get("proof") == "valid"
    ]
    opposing = [
        c
        for c in credentials
        if c.facts.get("record") == "absent"
        or c.facts.get("proof") == "invalid"
        or c.facts.get("validity") in ("expired", "revoked")
        or c.facts.get("holder") == "mismatch"
    ]
    ambiguous = bool(credentials) and not positive and not opposing
    if positive and opposing:
        return ClaimResult(
            claim.get("id") if isinstance(claim.get("id"), str) else None,
            "holds_credential",
            CONFLICTING,
            "one issuer record validates the credential while another refutes it",
            _ids(positive),
            _ids(opposing),
            True,
        )
    return _resolve_result(
        claim,
        positive,
        opposing,
        "issuer record, recipient binding, currency and proof all check out",
        "an authoritative issuer record refutes the credential",
        "issuer verification is unavailable or unchecked",
        ambiguous=ambiguous,
    )


def _true(value: Any) -> bool:
    return value is True


def resolve_claims(
    claims: list[dict[str, Any]] | None,
    snapshot: Snapshot,
    rings_units: list[Unit],
    assessment_units: list[Unit],
) -> list[ClaimResult]:
    if not claims:
        return []
    results: list[ClaimResult] = []
    for raw in claims:
        if not isinstance(raw, dict):
            results.append(
                ClaimResult(None, "unknown", INSUFFICIENT, "claim is not an object", (), (), False, invalid=True)
            )
            continue
        predicate = raw.get("predicate")
        if predicate not in c.PREDICATES:
            results.append(
                ClaimResult(
                    raw.get("id") if isinstance(raw.get("id"), str) else None,
                    str(predicate) if predicate else "unknown",
                    INSUFFICIENT,
                    "unknown or missing predicate",
                    (),
                    (),
                    False,
                    invalid=True,
                )
            )
            continue
        resolver = {
            "authored_change": _resolve_authored_change,
            "reviewed_change": _resolve_reviewed_change,
            "merged_change": _resolve_merged_change,
            "published_release": _resolve_published_release,
            "recovered_failure": lambda c, s: _resolve_recovered_failure(c, s, rings_units),
            "solved_problem": _resolve_solved_problem,
            "implemented_cache": lambda c, s: _resolve_implemented_cache(
                c, s, assessment_units
            ),
            "distributed_operation": lambda c, s: _resolve_distributed_operation(c),
            "improved_metric": _resolve_improved_metric,
            "trained_model": _resolve_trained_model,
            "achieved_result": _resolve_achieved_result,
            "holds_credential": _resolve_holds_credential,
        }[predicate]
        results.append(resolver(raw, snapshot))
    return results


def build_claim_units(
    results: list[ClaimResult], snapshot: Snapshot, assessment_units: list[Unit]
) -> list[Unit]:
    """Caching units derived from a supported implemented_cache claim plus
    comparable benchmark improvement evidence (never a canned verdict).

    A claim that overlaps an assessment unit's evidence is a second
    observation of the same action: it joins that unit's family instead of
    forming a new one, so it never increases skill depth on its own.
    """
    supported_cache = [
        r for r in results if r.predicate == "implemented_cache" and r.label == SUPPORTED
    ]
    if not supported_cache:
        return []
    improved: list[c.Observation] = []
    for bench in snapshot.observations:
        if bench.stream != "benchmarks" or bench.origin == "import":
            continue
        if not _comparable(bench):
            continue
        baseline = _to_decimal(bench.facts.get("baseline"))
        observed = _to_decimal(bench.facts.get("observed"))
        if baseline is None or observed is None or baseline == 0:
            continue
        metric = bench.facts.get("metric")
        if metric in ("latency", "loss") and observed < baseline:
            improved.append(bench)
        elif metric in ("throughput", "accuracy") and observed > baseline:
            improved.append(bench)
    units: list[Unit] = []
    for result in supported_cache:
        family = f"claim:{result.claim_id or 'implemented_cache'}"
        claim_evidence = set(result.positive_ids)
        for assessment in assessment_units:
            if assessment.skill != "caching":
                continue
            if claim_evidence & set(assessment.evidence_ids):
                family = assessment.family
                break
        evidence = list(result.evidence_ids) + [b.id for b in improved]
        units.append(
            Unit(
                id=_unit_id("caching", f"{family}~claim"),
                skill="caching",
                family=family,
                kind="claim",
                evidence_ids=tuple(sorted(set(evidence))),
                action=True,
                result=bool(improved),
                independent=False,
                note=(
                    "validated behavior via comparable benchmark improvement"
                    if improved
                    else "cache path assessed but no comparable benchmark pair observed"
                ),
            )
        )
    return units
