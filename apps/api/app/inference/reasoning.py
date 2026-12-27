"""One consented evidence brief with a bounded forensic tool loop.

Tool results are sanitized packet projections held only in memory; model
output and tool traces are never checkpointed or persisted.
"""

import asyncio
import logging
from collections import Counter
from dataclasses import dataclass, field
from typing import Any, Literal, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.runtime import Runtime

from ..validation.contracts import SKILL_IDS as EVIDENCE_SKILLS
from .client import (
    _BRIEF_SCHEMA,
    BRIEF_CLAIM_LABELS,
    BRIEF_FINDING_SEVERITIES,
    BRIEF_KINDS,
    BRIEF_RULE_FAMILIES,
    BRIEF_SUPPORTS,
    BRIEF_SYSTEM,
    BriefResult,
    OpenRouterClient,
    _strict_json,
    brief_request,
    validate_brief_response,
)
from .jev import JevClient

MAX_TOOL_STEPS = 3
_FINAL_ATTEMPTS = 3
_TOOL_NAMES = (
    "inspect_signals",
    "inspect_platform_summary",
    "cross_check_anomalies",
    "ask_jev_triage",
)
_ACTION_KEYS = {"action", "tool", "args"}
_ARG_KEYS = {"skill", "signal", "outcome"}
_FINAL_BRIEF_KEYS = set(_BRIEF_SCHEMA["required"])
_SKILL_ARGS = ("none", *EVIDENCE_SKILLS)
_SIGNAL_ARGS = ("none", *BRIEF_RULE_FAMILIES)
_OUTCOME_ARGS = ("none", *BRIEF_SUPPORTS)
_PLATFORM_KINDS = tuple(kind for kind in BRIEF_KINDS if kind != "finding")
_PLATFORM_KIND_SET = frozenset(
    {"rings", "forge", "cp", "ml", "release", "assessment"}
)
_EVIDENCE_TO_JEV_SKILL = {
    "debugging": "python",
    "automated_testing": "testing",
    "backend_delivery": "python",
    "caching": "caching",
    "sql": "sql",
    "algorithms": "graphs",
    "ml_experimentation": "ml",
    "reproducibility": "python",
    "collaboration": "python",
    "release_engineering": "python",
}
_FAMILY_TO_JEV_SIGNAL = {
    "integrity": "check",
    "rings": "workflow",
    "forge": "change",
    "cp": "submission",
    "ml": "model",
    "cross_platform": "workflow",
    "claim": "review",
    "assessment": "check",
}
_FAMILY_TO_EVIDENCE_SKILL = {
    "integrity": "reproducibility",
    "rings": "debugging",
    "forge": "backend_delivery",
    "cp": "algorithms",
    "ml": "ml_experimentation",
    "cross_platform": "backend_delivery",
    "claim": "backend_delivery",
    "assessment": "automated_testing",
}

INVESTIGATION_SYSTEM = (
    "You are the forensic investigation planner. Return exactly one JSON object "
    "with action, tool and args. Each turn choose one action: call_tool with "
    "tool inspect_signals, inspect_platform_summary, cross_check_anomalies or "
    "ask_jev_triage to inspect the sanitized packet or request a closed Jev "
    "triage decision, or finalize when ready to write the reviewer brief. Set "
    "all args to none for inspect_signals, inspect_platform_summary, "
    "cross_check_anomalies and finalize. For ask_jev_triage, args.skill is a "
    "packet skill or none, args.signal is a rule family or none, and "
    "args.outcome is a support value or none. You may call at most 3 tools "
    "total. When the packet has findings, anomalies, conflicts, multiple "
    "sources or an active review, call at least one useful tool before "
    "finalizing; after each tool result choose the next useful tool or "
    "finalize when ready. Use only listed actions, tools and enums. Never "
    "include prose, hidden reasoning, names, usernames, URLs, emails, "
    "identifiers, credentials, provider details or hiring advice."
)
_INVESTIGATION_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["action", "tool", "args"],
    "properties": {
        "action": {"type": "string", "enum": ["call_tool", "finalize"]},
        "tool": {"type": "string", "enum": [*_TOOL_NAMES, "none"]},
        "args": {
            "type": "object",
            "additionalProperties": False,
            "required": ["skill", "signal", "outcome"],
            "properties": {
                "skill": {"type": "string", "enum": list(_SKILL_ARGS)},
                "signal": {"type": "string", "enum": list(_SIGNAL_ARGS)},
                "outcome": {"type": "string", "enum": list(_OUTCOME_ARGS)},
            },
        },
    },
}


@dataclass
class BriefRun:
    client: OpenRouterClient
    packet: dict
    request: dict | None = None
    response: dict | None = None
    status: int | None = None
    retry_delay: float = 0.5
    result: BriefResult = field(default_factory=lambda: BriefResult("unresolved"))
    trace: list[dict[str, Any]] = field(default_factory=list)
    jev_client: JevClient | None = None
    last_error: str = ""


class BriefState(TypedDict, total=False):
    phase: Literal[
        "starting",
        "prepared",
        "tool_call",
        "tool_result",
        "received",
        "invalid",
        "finished",
    ]
    attempt: int
    tool_steps: int
    tool: str
    tool_args: dict[str, str]


def _ordered_counts(
    counts: Counter[str], order: tuple[str, ...]
) -> dict[str, int]:
    return {key: counts[key] for key in order if counts[key]}


def _inspect_signals(request: dict[str, Any]) -> dict[str, Any]:
    findings = [
        {
            "code": entry["code"],
            "severity": entry["severity"],
            "rule_family": entry["rule_family"],
            "evidence_count": entry["evidence_count"],
        }
        for entry in request["findings"]
    ]
    families = Counter(entry["rule_family"] for entry in request["findings"])
    severities = Counter(entry["severity"] for entry in request["findings"])
    conflict_codes = list(
        dict.fromkeys(entry["code"] for entry in request["conflicts"])
    )
    return {
        "findings": findings,
        "finding_count": len(findings),
        "counts_by_family": _ordered_counts(families, BRIEF_RULE_FAMILIES),
        "counts_by_severity": _ordered_counts(
            severities, BRIEF_FINDING_SEVERITIES
        ),
        "signals": list(request["signals"]),
        "conflict_codes": conflict_codes,
    }


def _inspect_platform_summary(request: dict[str, Any]) -> dict[str, Any]:
    normal = [item for item in request["items"] if item["kind"] != "finding"]
    sources = []
    for kind in _PLATFORM_KINDS:
        rows = [item for item in normal if item["kind"] == kind]
        if not rows:
            continue
        skills = Counter(item["skill"] for item in rows)
        supports = Counter(item["support"] for item in rows)
        sources.append(
            {
                "source": kind,
                "units": len(rows),
                "by_skill": _ordered_counts(skills, EVIDENCE_SKILLS),
                "by_support": _ordered_counts(supports, BRIEF_SUPPORTS),
                "independent": sum(1 for item in rows if item["independent"]),
            }
        )
    claims = Counter(claim["label"] for claim in request["claims"])
    findings = Counter(entry["rule_family"] for entry in request["findings"])
    return {
        "sources": sources,
        "independent_count": sum(
            1 for item in request["items"] if item["independent"]
        ),
        "claim_verdicts": _ordered_counts(claims, BRIEF_CLAIM_LABELS),
        "findings_by_family": _ordered_counts(findings, BRIEF_RULE_FAMILIES),
        "gaps": list(request["gaps"]),
        "skills": list(request["skills"]),
        "signals": list(request["signals"]),
    }


def _cross_check_anomalies(request: dict[str, Any]) -> dict[str, Any]:
    normal = [item for item in request["items"] if item["kind"] != "finding"]
    platform_skills = sorted(
        {
            item["skill"]
            for item in normal
            if item["kind"] in _PLATFORM_KIND_SET
            and item["support"] in ("supporting", "partial")
        },
        key=EVIDENCE_SKILLS.index,
    )
    claim_skills = sorted(
        {
            item["skill"]
            for item in normal
            if item["kind"] == "claim"
            and item["support"] in ("supporting", "partial")
        },
        key=EVIDENCE_SKILLS.index,
    )
    by_family = {
        family: sorted(
            {
                entry["code"]
                for entry in request["findings"]
                if entry["rule_family"] == family
            }
        )
        for family in BRIEF_RULE_FAMILIES
    }
    named_codes = {
        entry["code"] for entry in request["findings"]
    } | set(request["signals"])
    conflicting = sorted(
        {
            claim["predicate"]
            for claim in request["claims"]
            if claim["label"] == "conflicting"
        }
    )
    contradicted = sorted(
        {
            claim["predicate"]
            for claim in request["claims"]
            if claim["label"] == "contradicted"
        }
    )
    insufficient = sorted(
        {
            claim["predicate"]
            for claim in request["claims"]
            if claim["label"] == "insufficient"
        }
    )
    unverified_metrics = sorted(
        {
            claim["predicate"]
            for claim in request["claims"]
            if claim["predicate"] == "improved_metric"
            and claim["label"] != "supported"
        }
    )
    cross_platform_codes = by_family["cross_platform"]
    checks = [
        {
            "check": "self_report_vs_platform",
            "detected": "self_report_only" in named_codes,
            "platform_backed_skills": platform_skills,
            "claim_only_skills": claim_skills,
            "finding_codes": [
                code
                for code in cross_platform_codes
                if code in ("self_report_only", "cross_platform_contradiction")
            ],
        },
        {
            "check": "conflicting_claims",
            "detected": bool(conflicting or contradicted),
            "conflicting_predicates": conflicting,
            "contradicted_predicates": contradicted,
            "insufficient_predicates": insufficient,
        },
        {
            "check": "unverified_metrics",
            "detected": bool(by_family["ml"] or unverified_metrics),
            "finding_codes": by_family["ml"],
            "claim_predicates": unverified_metrics,
        },
        {
            "check": "rating_anomalies",
            "detected": bool(by_family["cp"]),
            "finding_codes": by_family["cp"],
        },
        {
            "check": "commit_anomalies",
            "detected": bool(by_family["forge"]),
            "finding_codes": by_family["forge"],
        },
    ]
    return {
        "checks": checks,
        "platform_backed_skills": platform_skills,
        "claim_only_skills": claim_skills,
        "conflicting_claim_predicates": conflicting,
        "contradicted_claim_predicates": contradicted,
        "unverified_metric_predicates": unverified_metrics,
        "cp_anomaly_codes": by_family["cp"],
        "forge_anomaly_codes": by_family["forge"],
        "ml_anomaly_codes": by_family["ml"],
        "cross_platform_anomaly_codes": cross_platform_codes,
        "self_report_only_detected": "self_report_only" in named_codes,
        "cross_platform_contradiction_detected": (
            "cross_platform_contradiction" in named_codes
        ),
    }


def _closed_arg(
    value: object, allowed: tuple[str, ...]
) -> str:
    if value == "none":
        return "none"
    return value if isinstance(value, str) and value in allowed else "none"


def _jev_outcome(rule_family: str, support: str) -> str:
    if support == "supporting":
        return {
            "cp": "accepted",
            "forge": "merged",
            "assessment": "passed",
            "integrity": "passed",
            "claim": "reviewed",
        }.get(rule_family, "observed")
    if support == "partial":
        return "observed"
    if support == "insufficient":
        return "unknown"
    return "failed"


def _triage_state(
    request: dict[str, Any], args: dict[str, str]
) -> tuple[str, str, str] | None:
    skill = args.get("skill")
    if skill not in EVIDENCE_SKILLS:
        skill = request["skills"][0] if request["skills"] else None
    normal = [item for item in request["items"] if item["kind"] != "finding"]
    if skill is None:
        skill = next(
            (
                item["skill"]
                for item in normal
                if item["skill"] in EVIDENCE_SKILLS
            ),
            None,
        )
    if skill is None:
        for entry in request["findings"]:
            inferred = _FAMILY_TO_EVIDENCE_SKILL.get(entry["rule_family"])
            if inferred:
                skill = inferred
                break
    if skill is None:
        return None
    family = args.get("signal")
    if family not in BRIEF_RULE_FAMILIES:
        family = None
    if family is None:
        family = next(
            (
                entry["rule_family"]
                for entry in request["findings"]
                if entry["rule_family"] in BRIEF_RULE_FAMILIES
            ),
            None,
        )
    if family is None:
        for item in normal:
            if item["skill"] != skill:
                continue
            if item["kind"] in BRIEF_RULE_FAMILIES:
                family = item["kind"]
                break
            if item["kind"] == "release":
                family = "assessment"
                break
    if family is None:
        family = "integrity"
    support = args.get("outcome")
    if support not in BRIEF_SUPPORTS:
        matches = [item["support"] for item in normal if item["skill"] == skill]
        if matches:
            support = matches[0]
        elif request["conflicts"]:
            support = "conflicting"
        elif request["findings"]:
            support = "partial"
        else:
            support = "insufficient"
    return skill, family, support


async def _ask_jev_triage(
    run: BriefRun, args: dict[str, str]
) -> dict[str, Any]:
    assert run.request is not None
    state = _triage_state(run.request, args)
    if state is None:
        return {
            "skill": "none",
            "rule_family": "none",
            "support": "none",
            "state": "unresolved",
            "decision": None,
        }
    skill, family, support = state
    triple = (
        _EVIDENCE_TO_JEV_SKILL[skill],
        _FAMILY_TO_JEV_SIGNAL[family],
        _jev_outcome(family, support),
    )
    try:
        if run.jev_client is None:
            async with JevClient(timeout=8.0) as jev:
                outcome = await jev.decide(*triple)
        else:
            outcome = await run.jev_client.decide(*triple)
    except Exception as error:  # noqa: BLE001 - contain and sanitize any provider failure
        logger.warning("Jev triage unavailable: %s", type(error).__name__)
        outcome = None
    result_state = "unresolved"
    decision = None
    if outcome is not None:
        if outcome.state in ("disabled", "unresolved", "ok"):
            result_state = outcome.state
        if result_state == "ok" and outcome.decision in (
            "related",
            "unrelated",
            "unknown",
        ):
            decision = outcome.decision
        elif result_state == "ok":
            result_state = "unresolved"
    return {
        "skill": skill,
        "rule_family": family,
        "support": support,
        "state": result_state,
        "decision": decision,
    }


def _tool_catalog() -> list[dict[str, Any]]:
    fixed_args = {"skill": ["none"], "signal": ["none"], "outcome": ["none"]}
    return [
        {
            "tool": "inspect_signals",
            "purpose": (
                "Return all deterministic findings with code, severity, "
                "rule_family and evidence_count, plus counts by family and "
                "severity and the conflict codes."
            ),
            "accepted_args": fixed_args,
        },
        {
            "tool": "inspect_platform_summary",
            "purpose": (
                "Return per-source unit counts by skill and support, "
                "independent confirmation counts, claim verdict counts, "
                "findings by family, gaps, skills and signals."
            ),
            "accepted_args": fixed_args,
        },
        {
            "tool": "cross_check_anomalies",
            "purpose": (
                "Return cross-platform discrepancy checks: self-report-only "
                "versus platform-backed skills, conflicting or contradicted "
                "claims, unverified metrics, rating anomalies and commit "
                "anomalies."
            ),
            "accepted_args": fixed_args,
        },
        {
            "tool": "ask_jev_triage",
            "purpose": (
                "Return one closed relevance decision (related, unrelated or "
                "unknown) for a sanitized evidence skill, rule family and "
                "support state."
            ),
            "accepted_args": {
                "skill": list(_SKILL_ARGS),
                "signal": list(_SIGNAL_ARGS),
                "outcome": list(_OUTCOME_ARGS),
            },
        },
    ]


async def _execute_tool(
    run: BriefRun, tool: str, args: dict[str, str]
) -> dict[str, Any]:
    assert run.request is not None
    if tool == "inspect_signals":
        return _inspect_signals(run.request)
    if tool == "inspect_platform_summary":
        return _inspect_platform_summary(run.request)
    if tool == "cross_check_anomalies":
        return _cross_check_anomalies(run.request)
    return await _ask_jev_triage(run, args)


def _needs_investigation(request: dict[str, Any]) -> bool:
    kinds = {
        item["kind"] for item in request["items"] if item["kind"] != "finding"
    }
    if (
        request["conflicts"]
        or request["findings"]
        or request["signals"]
        or request["gaps"]
        or request["review_required"]
        or request["disposition"] != "clear"
        or any(claim["label"] != "supported" for claim in request["claims"])
    ):
        return True
    return len(kinds) > 1


def _validated_action(payload: object) -> dict[str, Any] | None:
    if not isinstance(payload, dict) or set(payload) != _ACTION_KEYS:
        return None
    action = payload.get("action")
    tool = payload.get("tool")
    args = payload.get("args")
    if action not in ("call_tool", "finalize"):
        return None
    if not isinstance(args, dict) or set(args) != _ARG_KEYS:
        return None
    skill = args.get("skill")
    signal = args.get("signal")
    outcome = args.get("outcome")
    if (
        skill not in _SKILL_ARGS
        or signal not in _SIGNAL_ARGS
        or outcome not in _OUTCOME_ARGS
    ):
        return None
    if action == "finalize":
        return {
            "action": "finalize",
            "tool": "none",
            "args": {"skill": "none", "signal": "none", "outcome": "none"},
        }
    if tool not in _TOOL_NAMES:
        return None
    normalized = (
        {"skill": skill, "signal": signal, "outcome": outcome}
        if tool == "ask_jev_triage"
        else {"skill": "none", "signal": "none", "outcome": "none"}
    )
    return {"action": "call_tool", "tool": tool, "args": normalized}


async def _decide(
    run: BriefRun, tool_steps: int
) -> tuple[str, dict[str, Any]]:
    assert run.request is not None
    payload = {
        "purpose": "forensic_investigation",
        "step": tool_steps + 1,
        "max_steps": MAX_TOOL_STEPS,
        "packet": run.request,
        "available_tools": _tool_catalog(),
        "tool_results": run.trace,
    }
    run.status, content = await run.client._chat(
        INVESTIGATION_SYSTEM,
        payload,
        schema_name="forensic_step",
        schema=_INVESTIGATION_SCHEMA,
    )
    if content is None:
        return "fallback", {}
    parsed = _strict_json(content)
    if parsed is None:
        return "fallback", {}
    if isinstance(parsed, dict) and set(parsed) == _FINAL_BRIEF_KEYS:
        return "brief", parsed
    action = _validated_action(parsed)
    if action is None:
        return "fallback", {}
    if action["action"] == "finalize":
        return "finalize", {}
    return "tool", action


def _final_payload(run: BriefRun) -> dict[str, Any]:
    assert run.request is not None
    if not run.trace:
        return run.request
    return {**run.request, "tool_results": run.trace}


def _final_instruction(run: BriefRun, attempt: int) -> str:
    instruction = BRIEF_SYSTEM
    if run.trace:
        instruction += (
            " The packet user message also contains tool_results, which are "
            "sanitized results from read-only checks over the same closed "
            "facts. Use them to connect anomalies across platforms and sharpen "
            "investigation_notes, but never mention tools, checks, models, "
            "providers, planning or internal steps, and cite only integers "
            "present in the original packet or counts shown in tool_results."
        )
    if attempt:
        hint = f" The previous attempt was rejected for: {run.last_error}." if run.last_error else ""
        instruction += (
            f"{hint} Recheck the numbered facts from scratch. Match every ordinal to its "
            "skill and permitted reason. Copy the complete gap, limitation and "
            "conflict sets. Include all mandatory next steps exactly once. "
            "Set the verdict from disposition, conflicts and cited support only. "
            "Always include representative items in summary when citable items exist. "
            "Only cite integers present in the packet or counts of listed entries, "
            "avoid snake_case codes or jargon in prose, keep narrative_en and "
            "narrative_hi under 1200 characters, and keep investigation_notes under 1500 characters."
        )
    return instruction


async def _synthesize(
    run: BriefRun, attempt: int, tool_steps: int
) -> dict[str, Any]:
    if attempt and run.retry_delay > 0:
        await asyncio.sleep(run.retry_delay)
    run.status, content = await run.client._chat(
        _final_instruction(run, attempt),
        _final_payload(run),
        schema_name="reviewer_brief",
        schema=_BRIEF_SCHEMA,
    )
    next_attempt = attempt + 1
    if content is None:
        run.result = BriefResult("unresolved", run.status)
        return {
            "phase": "invalid" if next_attempt < _FINAL_ATTEMPTS else "finished",
            "attempt": next_attempt,
            "tool_steps": tool_steps,
        }
    run.response = _strict_json(content)
    return {
        "phase": "received",
        "attempt": next_attempt,
        "tool_steps": tool_steps,
    }


def prepare(state: BriefState, runtime: Runtime[BriefRun]) -> dict:
    run = runtime.context
    unavailable = run.client._unavailable()
    if unavailable:
        run.result = BriefResult(unavailable)
        return {"phase": "finished", "attempt": 0, "tool_steps": 0}
    try:
        run.request = brief_request(run.packet)
    except (KeyError, TypeError, ValueError):
        return {"phase": "finished", "attempt": 0, "tool_steps": 0}
    run.trace = []
    return {"phase": "prepared", "attempt": 0, "tool_steps": 0}


async def investigate(state: BriefState, runtime: Runtime[BriefRun]) -> dict:
    run = runtime.context
    if run.request is None:
        return {"phase": "finished"}
    attempt = int(state.get("attempt", 0))
    tool_steps = int(state.get("tool_steps", 0))
    if (
        attempt > 0
        or tool_steps >= MAX_TOOL_STEPS
        or not _needs_investigation(run.request)
    ):
        return await _synthesize(run, attempt, tool_steps)
    kind, value = await _decide(run, tool_steps)
    if kind == "tool":
        return {
            "phase": "tool_call",
            "tool": value["tool"],
            "tool_args": value["args"],
            "attempt": attempt,
            "tool_steps": tool_steps,
        }
    if kind == "brief":
        run.response = value
        return {
            "phase": "received",
            "attempt": attempt + 1,
            "tool_steps": tool_steps,
        }
    return await _synthesize(run, attempt, tool_steps)


async def run_tool(state: BriefState, runtime: Runtime[BriefRun]) -> dict:
    run = runtime.context
    assert run.request is not None
    tool = state.get("tool", "none")
    tool_steps = int(state.get("tool_steps", 0))
    raw_args = state.get("tool_args") or {}
    if tool not in _TOOL_NAMES or tool_steps >= MAX_TOOL_STEPS:
        run.result = BriefResult("unresolved", run.status)
        return {"phase": "finished", "tool_steps": tool_steps}
    if tool == "ask_jev_triage":
        args = {
            "skill": _closed_arg(raw_args.get("skill"), EVIDENCE_SKILLS),
            "signal": _closed_arg(raw_args.get("signal"), BRIEF_RULE_FAMILIES),
            "outcome": _closed_arg(raw_args.get("outcome"), BRIEF_SUPPORTS),
        }
    else:
        args = {"skill": "none", "signal": "none", "outcome": "none"}
    result = await _execute_tool(run, tool, args)
    run.trace.append({"tool": tool, "args": args, "result": result})
    return {
        "phase": "tool_result",
        "tool_steps": tool_steps + 1,
        "tool": "none",
        "tool_args": {},
    }


def verify(state: BriefState, runtime: Runtime[BriefRun]) -> dict:
    run = runtime.context
    try:
        if run.response is None:
            raise ValueError("Invalid JSON")
        output = validate_brief_response(run.response, run.packet)
    except (TypeError, ValueError, KeyError, IndexError) as error:
        logger.warning("Brief rejected: %s", error)
        run.last_error = str(error)
        run.result = BriefResult("unresolved", run.status)
        return {
            "phase": "invalid" if state.get("attempt", 0) < _FINAL_ATTEMPTS else "finished"
        }
    finally:
        run.response = None
    run.result = BriefResult("ok", run.status, output)
    return {"phase": "finished"}


def route_after_prepare(state: BriefState) -> str:
    return "investigate" if state.get("phase") == "prepared" else END


def route_after_investigate(state: BriefState) -> str:
    phase = state.get("phase")
    if phase == "tool_call":
        return "run_tool"
    if phase == "received":
        return "verify"
    if phase == "invalid":
        return "investigate"
    return END


def route_after_verify(state: BriefState) -> str:
    return "investigate" if state.get("phase") == "invalid" else END


def build_reasoning_graph():
    graph = StateGraph(BriefState, context_schema=BriefRun)
    graph.add_edge(START, "prepare")
    graph.add_node(prepare)
    graph.add_node(investigate)
    graph.add_node(run_tool)
    graph.add_node(verify)
    graph.add_conditional_edges("prepare", route_after_prepare)
    graph.add_conditional_edges("investigate", route_after_investigate)
    graph.add_edge("run_tool", "investigate")
    graph.add_conditional_edges("verify", route_after_verify)
    return graph.compile(name="evidence_brief")


reasoning = build_reasoning_graph()
logger = logging.getLogger(__name__)
