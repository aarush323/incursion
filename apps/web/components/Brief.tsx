"use client";

import { useEffect, useState } from "react";
import type { CSSProperties } from "react";
import {
  Check,
  CircleAlert,
  LoaderCircle,
  Share2,
  ShieldCheck,
} from "lucide-react";
import { api, label, time, useTask } from "../lib/api";
import { Notice } from "./Common";

export type BriefCitation = {
  ordinal: number;
  kind: string;
  skill: string;
  action: string;
  result: string;
  independent: boolean;
  support: string;
  conflict: string | null;
};

export type BriefSummaryEntry = {
  ordinal: number;
  skill: string;
  reason: string;
};

export type BriefConflict = { ordinal: number; code: string };

export type BriefData = {
  id: string;
  analysis_id: string;
  verdict: string;
  summary: BriefSummaryEntry[];
  conflicts: BriefConflict[];
  gaps: string[];
  limitations: string[];
  next_steps: string[];
  citations: BriefCitation[];
  shared: boolean;
  shared_at: string | null;
  created: string;
  updated: string;
  narrative_en?: string;
  narrative_hi?: string;
  investigation_notes?: string;
};

export type BriefEnvelope = {
  state: "none" | "ready" | "disabled" | "unresolved";
  disclosure_version: string;
  disclosure: string;
  review_available: boolean;
  brief: BriefData | null;
};

const verdictTone = (value: string) =>
  value === "supported" ? "green" : value === "conflicting" ? "red" : "amber";

export const NARRATIVE_LANGUAGES = [
  { code: "en", name: "English" },
  { code: "hi", name: "हिन्दी" },
] as const;

/* One owner for the plain-English title of every server code, so the
   candidate, reviewer and employer views never word the same fact
   differently. */

export const FINDING_TITLES: Record<string, string> = {
  cp_burst_ac_rate: "Rapid-fire coding submissions",
  cp_rating_spike: "Sudden competitive rating jump",
  cp_difficulty_cliff: "Difficulty jump without intermediate history",
  duplicate_delivery: "Same revision submitted across multiple PRs",
  unmodified_fork: "Forked repositories with no original changes",
  bulk_code_dump: "Single-commit bulk code upload",
  commit_burst_farming: "Micro-commit burst pattern",
  trivial_self_merged_prs: "Self-merged trivial pull requests",
  commit_timestamp_skew: "Commit author vs. committer date mismatch",
  ml_unverified_metric_jump: "Self-reported ML metric without training lineage",
  cross_platform_contradiction: "Cross-platform performance discrepancy",
  self_report_only: "Self-reported data only (unverified)",
  padding_contradiction: "Claimed active time exceeds recorded activity",
  idle_fraction: "High idle time during claimed work session",
  repeated_trace: "Identical workflow repeated across tasks",
  interval_regularity: "Fixed-interval automated event timing",
  attribution_conflict: "Conflicting authorship records for one change",
  conflicting_evidence: "Conflicting merge states for one change",
  claim_contradicted: "Claim contradicted by collected records",
  invalid_proof: "Credential or release proof failed verification",
  credential_holder_mismatch: "Credential holder does not match the recipient",
  uncertain_order: "Order of events could not be established",
  assessed_failure: "Assessed task failed the rubric",
  level_zero: "Assessed task failed the rubric",
  sparse_evidence: "Too little evidence to endorse a skill",
  duplicate_event: "Duplicate record collected",
  review_required: "Needs a human review decision",
  invalid_claim: "Claim could not be checked as written",
  invalid_record: "Some records were invalid and dropped",
  schema_drift: "Unexpected data shape from the source",
};

const FINDING_AREA_GROUPS: Record<string, string[]> = {
  "Record integrity": [
    "invalid_record",
    "schema_drift",
    "sparse_evidence",
    "uncertain_order",
    "conflicting_evidence",
    "invalid_proof",
    "attribution_conflict",
    "credential_holder_mismatch",
    "review_required",
    "duplicate_event",
  ],
  "Work session records": [
    "interval_regularity",
    "repeated_trace",
    "idle_fraction",
    "padding_contradiction",
    "duplicate_delivery",
  ],
  "GitHub / GitLab": [
    "commit_burst_farming",
    "bulk_code_dump",
    "trivial_self_merged_prs",
    "unmodified_fork",
    "commit_timestamp_skew",
  ],
  "Competitive programming": [
    "cp_rating_spike",
    "cp_burst_ac_rate",
    "cp_difficulty_cliff",
  ],
  "Machine learning": ["ml_unverified_metric_jump"],
  "Cross-platform": ["cross_platform_contradiction", "self_report_only"],
  "Candidate claim": ["claim_contradicted", "invalid_claim"],
  Assessment: ["level_zero", "assessed_failure"],
};

const FINDING_AREAS: Record<string, string> = Object.fromEntries(
  Object.entries(FINDING_AREA_GROUPS).flatMap(([area, codes]) =>
    codes.map((code) => [code, area]),
  ),
);

const EVIDENCE_AREAS: Record<string, string> = {
  rings: "Work session records",
  forge: "GitHub / GitLab",
  cp: "Competitive programming",
  ml: "Machine learning",
  release: "Package registry",
  assessment: "Assessment",
  claim: "Candidate claim",
  finding: "Integrity finding",
};

const REASON_TITLES: Record<string, string> = {
  recovered_failure_observed: "Fixed a failing test and verified the rerun",
  change_merged: "Authored merged pull request",
  tests_passed: "Automated test suite passed",
  problem_accepted: "Accepted algorithmic problem solution",
  review_contributed: "Contributed peer code review",
  release_published: "Published verified package release",
  experiment_linked: "Linked ML experiment",
  partial_evidence: "Partial supporting evidence",
  reproducible_inputs: "Versioned inputs and method recorded",
  assessment_passed: "Assessed task passed",
  cache_path_observed: "Cache implementation observed",
};

const GAP_TITLES: Record<string, string> = {
  missing_field: "A requested field was missing",
  invalid_record: "Some records were invalid and dropped",
  schema_drift: "Unexpected data shape from the source",
  truncated: "The source page was cut short",
  cursor_stalled: "Paging from the source stalled",
  count_mismatch: "The source reported a different count",
  private: "Private data was skipped",
  denied: "The source denied access",
  unavailable: "The source was unavailable",
  rate_limited: "The source rate-limited this collection",
  timeout: "The source did not respond in time",
  upstream_error: "The source returned an error",
  unsupported: "This source is not supported here",
  duplicate_event: "Duplicate records were collected",
  sparse_evidence: "Very little relevant evidence was collected",
  insufficient_evidence: "Not enough evidence to draw a conclusion",
};

const LIMITATION_TITLES: Record<string, string> = {
  review_open: "A human review is still open",
  conflicts_present: "Conflicting evidence is present",
  gaps_present: "Some sources could not be read",
  no_independent_confirmation: "No independent confirmation was found",
  partial_collection: "The collection finished only partially",
  insufficient_claim: "A claim could not be checked",
  sparse_evidence: "Very little relevant evidence was collected",
  repeated_trace: "The same workflow was repeated across tasks",
  regular_interval_pattern: "Events arrived at fixed intervals",
  low_active_fraction: "Little active time inside the recorded sessions",
};

const NEXT_STEP_TITLES: Record<string, string> = {
  await_reviewer: "Wait for the human review decision",
  resolve_conflict: "Resolve the conflicting evidence",
  request_additional_source: "Ask the candidate for another source",
  collect_missing_stream: "Collect the missing data stream",
  confirm_attribution: "Confirm who authored the work",
  provide_comparable_baseline: "Ask for a comparable baseline",
  request_independent_review: "Ask for an independent review",
  confirm_event_order: "Confirm the order of events",
  review_assessed_failure: "Review the assessed task that failed",
  none: "No further step is required",
};

const SUPPORT_TITLES: Record<string, string> = {
  supporting: "Supporting",
  partial: "Partial support",
  insufficient: "Not enough evidence",
  contradicting: "Contradicting",
  conflicting: "Conflicting",
};

const VERDICT_TITLES: Record<string, string> = {
  supported: "Supported by evidence",
  conflicting: "Conflicting evidence",
  insufficient: "Not enough evidence",
};

export const findingTitle = (code: string) =>
  FINDING_TITLES[code] ?? label(code);

export const findingArea = (code: string) =>
  FINDING_AREAS[code] ?? "Evidence record";

export const limitationTitle = (code: string) =>
  LIMITATION_TITLES[code] ?? label(code);

const reasonTitle = (code: string) => REASON_TITLES[code] ?? label(code);
const gapTitle = (code: string) => GAP_TITLES[code] ?? label(code);
const nextStepTitle = (code: string) => NEXT_STEP_TITLES[code] ?? label(code);

function citationTags(citation: BriefCitation): string[] {
  if (citation.conflict) {
    return ["Flagged for review", findingArea(citation.conflict)];
  }
  const area = EVIDENCE_AREAS[citation.kind] ?? label(citation.kind);
  const verified =
    citation.action === "observed" &&
    citation.result === "confirmed" &&
    citation.support === "supporting";
  const status = verified
    ? `Verified via ${area}`
    : citation.support === "contradicting" ||
        citation.support === "conflicting"
      ? "Conflicting evidence"
      : citation.action === "missing"
        ? "No record found"
        : "Action seen, result unconfirmed";
  const tags = verified ? [status] : [status, area];
  tags.push(SUPPORT_TITLES[citation.support] ?? label(citation.support));
  if (citation.independent) tags.push("Independently confirmed");
  return tags;
}

function CitationTags({ citation }: { citation: BriefCitation }) {
  return (
    <span
      style={{
        display: "flex",
        flexWrap: "wrap",
        gap: 6,
        marginTop: 6,
      }}
    >
      {citationTags(citation).map((tag) => (
        <span
          key={tag}
          style={{
            display: "inline-flex",
            alignItems: "center",
            minHeight: 22,
            padding: "2px 9px",
            border: "1px solid var(--hairline)",
            borderRadius: 999,
            background: "var(--wash)",
            color: "var(--ink-soft)",
            fontSize: 12,
            lineHeight: "16px",
          }}
        >
          {tag}
        </span>
      ))}
    </span>
  );
}

function CodeList({
  title,
  values,
  text,
}: {
  title: string;
  values: string[];
  text: (value: string) => string;
}) {
  if (values.length === 0) return null;
  return (
    <div className="evidenceGroup">
      <h3>{title}</h3>
      <ul className="plainList">
        {values.map((value) => (
          <li key={value}>{text(value)}</li>
        ))}
      </ul>
    </div>
  );
}

/* ------------------------------ Investigation notes ------------------------------ */

const noteLabels = () =>
  /\b(VERDICT|EVIDENCE|INTERVIEW CHECKS?|BENIGN ALTERNATIVES?)[\s*]*:/gi;

const noteKey = (value: string) => {
  const upper = value.toUpperCase();
  if (upper.startsWith("VERDICT")) return "verdict";
  if (upper.startsWith("EVIDENCE")) return "evidence";
  if (upper.startsWith("INTERVIEW")) return "interview";
  return "benign";
};

const BULLET_MARKER = /^\s*(?:[-*•–—]|\d+[.)])\s+/;

const stripMarks = (value: string) => value.replace(/\*\*/g, "").trim();

function splitSentences(text: string): string[] {
  if (text.includes(";")) {
    return text
      .split(";")
      .map((part) => part.trim())
      .filter(Boolean);
  }
  const parts: string[] = [];
  let start = 0;
  for (const match of text.matchAll(/([.!?])\s+(?=[A-Z])/g)) {
    const index = match.index ?? 0;
    const tail = text.slice(start, index).split(/\s/).pop() ?? "";
    if (tail.replace(/[^A-Za-z]/g, "").length < 4) continue;
    parts.push(text.slice(start, index + 1).trim());
    start = index + match[0].length;
  }
  parts.push(text.slice(start).trim());
  return parts.filter(Boolean);
}

function noteItems(body: string): string[] {
  const items: string[] = [];
  for (const line of body.split(/\n+/)) {
    const trimmed = stripMarks(line);
    if (!trimmed) continue;
    if (BULLET_MARKER.test(trimmed)) {
      items.push(trimmed.replace(BULLET_MARKER, "").trim());
      continue;
    }
    items.push(...splitSentences(trimmed));
  }
  return items.filter(Boolean);
}

type ParsedNotes = {
  preamble: string;
  verdict: string;
  evidence: string[];
  interview: string[];
  benign: string[];
};

function parseNotes(notes: string): ParsedNotes | null {
  const marks: { key: string; start: number; end: number }[] = [];
  for (const match of notes.matchAll(noteLabels())) {
    const start = match.index ?? 0;
    marks.push({ key: noteKey(match[1]), start, end: start + match[0].length });
  }
  if (marks.length === 0) return null;
  const bodies: Record<string, string> = {
    verdict: "",
    evidence: "",
    interview: "",
    benign: "",
  };
  marks.forEach((mark, index) => {
    const next = marks[index + 1];
    const body = notes.slice(mark.end, next ? next.start : notes.length).trim();
    if (body) {
      bodies[mark.key] = bodies[mark.key] ? `${bodies[mark.key]}\n${body}` : body;
    }
  });
  const parsed: ParsedNotes = {
    preamble: stripMarks(notes.slice(0, marks[0].start)).replace(
      /^[#\s•*-]+/,
      "",
    ),
    verdict: stripMarks(bodies.verdict).replace(/\s*\n\s*/g, " "),
    evidence: noteItems(bodies.evidence),
    interview: noteItems(bodies.interview),
    benign: noteItems(bodies.benign),
  };
  if (
    !parsed.verdict &&
    parsed.evidence.length === 0 &&
    parsed.interview.length === 0 &&
    parsed.benign.length === 0
  ) {
    return null;
  }
  return parsed;
}

const BREAKDOWN_CARD: CSSProperties = {
  marginTop: 12,
  border: "1px solid var(--hairline)",
  borderRadius: "var(--radius)",
  background: "var(--white)",
};

const BREAKDOWN_LABEL: CSSProperties = {
  display: "block",
  margin: 0,
  color: "var(--ink-soft)",
  fontSize: 11,
  lineHeight: "14px",
  fontWeight: 600,
  letterSpacing: "0.08em",
  textTransform: "uppercase",
};

const BREAKDOWN_BLOCK: CSSProperties = {
  padding: "10px 12px",
  borderTop: "1px solid var(--hairline)",
};

const VERDICT_ACCENTS: Record<
  string,
  { border: string; color: string; background: string }
> = {
  green: {
    border: "var(--green)",
    color: "var(--green)",
    background: "rgba(31, 106, 75, 0.07)",
  },
  amber: {
    border: "var(--amber)",
    color: "var(--amber)",
    background: "rgba(138, 90, 18, 0.08)",
  },
  red: {
    border: "var(--red)",
    color: "var(--red)",
    background: "rgba(162, 46, 31, 0.07)",
  },
};

function BreakdownBlock({
  title,
  items,
  quiet = false,
}: {
  title: string;
  items: string[];
  quiet?: boolean;
}) {
  return (
    <div style={BREAKDOWN_BLOCK}>
      <h4
        style={{
          margin: "0 0 6px",
          fontSize: 13,
          lineHeight: "18px",
          fontWeight: 600,
          color: quiet ? "var(--ink-soft)" : "var(--ink)",
        }}
      >
        {title}
      </h4>
      <ul
        style={{
          margin: 0,
          paddingLeft: 18,
          fontSize: quiet ? 13 : 14,
          lineHeight: quiet ? "19px" : "20px",
          color: quiet ? "var(--ink-soft)" : "var(--ink)",
        }}
      >
        {items.map((item, index) => (
          <li key={`${index}-${item}`}>{item}</li>
        ))}
      </ul>
    </div>
  );
}

function GuidanceNote({ notes }: { notes: string }) {
  const paragraphs = notes
    .split(/\n+/)
    .map((line) => line.trim())
    .filter(Boolean);
  return (
    <div
      style={{
        marginTop: 12,
        padding: "10px 12px",
        border: "1px solid var(--hairline)",
        borderLeft: "3px solid var(--accent)",
        borderRadius: "var(--radius)",
        background: "var(--white)",
        fontSize: 14,
        lineHeight: "20px",
      }}
    >
      <strong style={{ display: "block", marginBottom: 4 }}>
        Interview &amp; review guidance
      </strong>
      {paragraphs.map((paragraph, index) => (
        <p key={index} style={{ margin: index === 0 ? 0 : "8px 0 0" }}>
          {paragraph}
        </p>
      ))}
    </div>
  );
}

function ReviewBreakdown({
  notes,
  verdict,
}: {
  notes: string;
  verdict: string;
}) {
  const parsed = parseNotes(notes);
  if (!parsed) return <GuidanceNote notes={notes} />;
  const accent = VERDICT_ACCENTS[verdictTone(verdict)] ?? VERDICT_ACCENTS.amber;
  return (
    <section
      aria-label="Authenticity and review breakdown"
      style={{ marginTop: 18, borderTop: "1px solid var(--hairline)", paddingTop: 18 }}
    >
      {parsed.verdict ? (
        <div
          style={{
            padding: "12px 16px",
            borderLeft: `3px solid ${accent.border}`,
            background: accent.background,
            borderRadius: "0 8px 8px 0",
          }}
        >
          <span style={BREAKDOWN_LABEL}>Agent Verdict</span>
          <p
            style={{
              margin: "4px 0 0",
              color: "var(--ink)",
              fontSize: 15,
              lineHeight: "22px",
              fontWeight: 600,
            }}
          >
            {parsed.verdict}
          </p>
        </div>
      ) : null}

      <div
        style={{
          display: "grid",
          gridTemplateColumns: "repeat(auto-fit, minmax(340px, 1fr))",
          gap: 28,
          marginTop: 20,
        }}
      >
        {parsed.evidence.length > 0 ? (
          <div>
            <h4 style={{ margin: "0 0 10px", fontSize: 11, textTransform: "uppercase", letterSpacing: "0.08em", color: "var(--red)", fontWeight: 700 }}>
              Key Red Flags Identified
            </h4>
            <ul style={{ margin: 0, paddingLeft: 18, fontSize: 14.5, lineHeight: "23px", color: "var(--ink)", display: "flex", flexDirection: "column", gap: 10 }}>
              {parsed.evidence.map((item, index) => (
                <li key={`${index}-${item}`}>{item}</li>
              ))}
            </ul>
          </div>
        ) : null}
        {parsed.interview.length > 0 ? (
          <div>
            <h4 style={{ margin: "0 0 10px", fontSize: 11, textTransform: "uppercase", letterSpacing: "0.08em", color: "var(--blue)", fontWeight: 700 }}>
              Live Interview Verification Playbook
            </h4>
            <ol style={{ margin: 0, paddingLeft: 20, fontSize: 14.5, lineHeight: "23px", color: "var(--ink)", display: "flex", flexDirection: "column", gap: 10 }}>
              {parsed.interview.map((item, index) => (
                <li key={`${index}-${item}`}>{item}</li>
              ))}
            </ol>
          </div>
        ) : null}
      </div>

      {parsed.benign.length > 0 ? (
        <div style={{ marginTop: 16, paddingTop: 14, borderTop: "1px solid var(--hairline)" }}>
          <span style={BREAKDOWN_LABEL}>Plausible benign explanation</span>
          <p style={{ margin: "4px 0 0", fontSize: 13, lineHeight: "20px", color: "var(--ink-soft)" }}>
            {parsed.benign.join(" ")}
          </p>
        </div>
      ) : null}
    </section>
  );
}

export function BriefView({ brief }: { brief: BriefData }) {
  const citations = new Map(
    brief.citations.map((citation) => [citation.ordinal, citation]),
  );
  const [language, setLanguage] = useState<"en" | "hi">("en");
  const narratives = NARRATIVE_LANGUAGES.map((entry) => ({
    code: entry.code,
    name: entry.name,
    text:
      (entry.code === "en" ? brief.narrative_en : brief.narrative_hi)?.trim() ??
      "",
  })).filter((entry) => entry.text.length > 0);
  const activeNarrative =
    narratives.find((entry) => entry.code === language) ?? narratives[0];
  const investigationNotes = brief.investigation_notes?.trim() ?? "";

  return (
    <section aria-label="Reviewer summary">
      <header className="row spread">
        <h2 style={{ margin: 0, fontSize: 16, lineHeight: "22px", fontWeight: 700 }}>
          Authenticity &amp; Review Summary
        </h2>
        <span style={{ color: "var(--ink-soft)", fontSize: 12 }}>
          Updated {time(brief.created)}
        </span>
      </header>

      {activeNarrative ? (
        <section
          aria-label="Plain-language summary"
          style={{ marginTop: 14 }}
        >
          <div className="row spread">
            <h3 style={{ margin: 0, fontSize: 11, lineHeight: "14px", textTransform: "uppercase", letterSpacing: "0.08em", color: "var(--ink-soft)", fontWeight: 600 }}>
              Executive summary
            </h3>
            {narratives.length > 1 ? (
              <div className="row" role="group" aria-label="Summary language">
                {narratives.map((entry) => (
                  <button
                    key={entry.code}
                    type="button"
                    className={
                      entry.code === activeNarrative.code
                        ? "button"
                        : "button secondary"
                    }
                    style={{ minHeight: 28, padding: "4px 10px", fontSize: 12 }}
                    aria-pressed={entry.code === activeNarrative.code}
                    onClick={() => setLanguage(entry.code)}
                  >
                    {entry.name}
                  </button>
                ))}
              </div>
            ) : null}
          </div>
          <p
            lang={activeNarrative.code}
            style={{ margin: "8px 0 0", fontSize: 15, lineHeight: "24px", color: "var(--ink)" }}
          >
            {activeNarrative.text}
          </p>
        </section>
      ) : null}

      {investigationNotes ? (
        <ReviewBreakdown notes={investigationNotes} verdict={brief.verdict} />
      ) : null}

      <details
        style={{
          marginTop: 14,
          padding: "10px 14px",
          border: "1px solid var(--hairline)",
          borderRadius: "var(--radius)",
          background: "var(--white)",
        }}
      >
        <summary
          style={{
            cursor: "pointer",
            fontSize: 13,
            fontWeight: 600,
            color: "var(--blue)",
          }}
        >
          Citation audit, limitations &amp; next steps ({brief.summary.length} cited · {brief.conflicts.length} conflicts · {brief.limitations.length} limitations)
        </summary>
        {brief.summary.length === 0 ? (
          <p className="emptyNote">
            No work item was cited in this summary. Review the limitations and the
            underlying evidence.
          </p>
        ) : (
          <ol className="plainList" style={{ marginTop: 12 }}>
            {brief.summary.map((entry) => {
              const citation = citations.get(entry.ordinal);
              return (
                <li key={entry.ordinal}>
                  <strong>{label(entry.skill)}</strong> —{" "}
                  {reasonTitle(entry.reason)}
                  {citation ? <CitationTags citation={citation} /> : null}
                </li>
              );
            })}
          </ol>
        )}

        {brief.conflicts.length > 0 ? (
          <div className="evidenceGroup">
            <h3>Conflicts</h3>
            <ul className="plainList">
              {brief.conflicts.map((conflict) => {
                const citation = citations.get(conflict.ordinal);
                return (
                  <li key={`${conflict.ordinal}-${conflict.code}`}>
                    {findingTitle(conflict.code)}
                    {citation ? <CitationTags citation={citation} /> : null}
                  </li>
                );
              })}
            </ul>
          </div>
        ) : null}

        <CodeList title="Gaps" values={brief.gaps} text={gapTitle} />
        <CodeList
          title="Limitations"
          values={brief.limitations}
          text={limitationTitle}
        />
        <CodeList
          title="Next verification steps"
          values={brief.next_steps}
          text={nextStepTitle}
        />
      </details>
    </section>
  );
}

function LoadingBrief() {
  return (
    <p className="loading" role="status">
      <LoaderCircle className="spin" size={18} />
      Loading summary…
    </p>
  );
}

function PreparingBrief() {
  return (
    <section className="panel">
      <h2 style={{ margin: 0, fontSize: 18, lineHeight: "26px" }}>
        Reviewer summary
      </h2>
      <p style={{ margin: "4px 0 0", color: "var(--ink-soft)" }}>
        The summary is being prepared from this analysis. It will appear here
        once every citation is checked. No hiring decision is made or implied.
      </p>
      <p className="loading" role="status">
        <LoaderCircle className="spin" size={18} />
        Preparing the summary…
      </p>
    </section>
  );
}

function Disclosure({
  value,
  reviewAvailable,
}: {
  value: string;
  reviewAvailable: boolean;
}) {
  return (
    <div
      style={{
        display: "flex",
        gap: 10,
        alignItems: "flex-start",
        padding: "12px 14px",
        border: "1px solid var(--hairline)",
        borderLeft: "3px solid var(--blue)",
        borderRadius: "var(--radius)",
        background: "var(--white)",
        fontSize: 14,
        lineHeight: "20px",
      }}
    >
      <ShieldCheck
        aria-hidden="true"
        size={17}
        style={{ flex: "0 0 auto", marginTop: 1, color: "var(--blue)" }}
      />
      <div>
        <strong style={{ display: "block", marginBottom: 2 }}>
          Separate summary consent
        </strong>
        {value}
        {!reviewAvailable ? (
          <span
            style={{
              display: "block",
              marginTop: 6,
              color: "var(--ink-soft)",
              fontSize: 12,
              lineHeight: "17px",
            }}
          >
            No review case exists for this analysis yet, so reviewer sharing is
            unavailable.
          </span>
        ) : null}
      </div>
    </div>
  );
}

export default function Brief({
  analysisId,
  preparing = false,
}: {
  analysisId: string;
  preparing?: boolean;
}) {
  const [data, setData] = useState<BriefEnvelope | null>(null);
  const [loadError, setLoadError] = useState("");
  const [consent, setConsent] = useState(false);
  const [share, setShare] = useState(false);
  const [round, setRound] = useState(0);
  const { run, busy, error: taskError } = useTask();

  useEffect(() => {
    let alive = true;
    setData(null);
    setLoadError("");
    (async () => {
      try {
        const response = await api<BriefEnvelope>(
          `/analyses/${analysisId}/brief`,
        );
        if (alive) setData(response);
      } catch (error) {
        if (alive) {
          setLoadError("Could not load the summary.");
        }
      }
    })();
    return () => {
      alive = false;
    };
  }, [analysisId, round]);

  const create = () => {
    if (!data) return;
    run(async () => {
      const response = await api<BriefEnvelope>(
        `/analyses/${analysisId}/brief`,
        {
          consent: true,
          disclosure_version: data.disclosure_version,
          share_reviewer: share && data.review_available,
        },
      );
      setData(response);
      setConsent(false);
      setShare(false);
    });
  };

  const toggleShare = () => {
    if (!data?.brief) return;
    run(async () => {
      const response = await api<BriefEnvelope>(
        `/analyses/${analysisId}/brief/share`,
        { shared: !data.brief?.shared },
      );
      setData(response);
    });
  };

  if (loadError) {
    return (
      <>
        <Notice error={loadError} />
        <div className="panelActions">
          <button
            className="button secondary"
            onClick={() => setRound((value) => value + 1)}
          >
            Retry
          </button>
        </div>
      </>
    );
  }

  if (data && data.brief) {
    return (
      <section className="panel">
        <BriefView brief={data.brief} />
        <div
          style={{
            marginTop: 18,
            paddingTop: 14,
            borderTop: "1px solid var(--hairline)",
            display: "flex",
            flexWrap: "wrap",
            alignItems: "center",
            justifyContent: "space-between",
            gap: 12,
          }}
        >
          <label className="check" style={{ margin: 0 }}>
            <input
              type="checkbox"
              checked={data.brief.shared}
              disabled={busy || !data.review_available}
              onChange={toggleShare}
            />
            <span className="checkText">
              <span style={{ fontSize: 13.5, fontWeight: 600 }}>
                Share this summary with the assigned reviewer
              </span>
              <span className="checkHint">
                {data.review_available
                  ? data.brief.shared
                    ? "Shared · withdrawing removes reviewer access immediately."
                    : "Private until shared."
                  : "No open review case to share."}
              </span>
            </span>
          </label>
          {taskError ? <Notice error={taskError} /> : null}
        </div>
      </section>
    );
  }

  if (preparing) return <PreparingBrief />;

  if (data === null) return <LoadingBrief />;

  const unavailable = data.state === "disabled" || data.state === "unresolved";
  return (
    <section className="panel">
      <div className="row spread">
        <div>
          <h2 style={{ margin: 0, fontSize: 18, lineHeight: "26px" }}>
            Reviewer summary
          </h2>
          <p style={{ margin: "4px 0 0", color: "var(--ink-soft)" }}>
            Generate a cited brief for a human reviewer. The model receives only
            closed vocabulary and numbered facts from this analysis, and the
            server validates every citation before anything is shown.
          </p>
        </div>
        <ShieldCheck aria-hidden="true" size={18} />
      </div>

      <div style={{ marginTop: 16 }}>
        <Disclosure
          value={data.disclosure}
          reviewAvailable={data.review_available}
        />
      </div>

      {unavailable ? (
        <div
          style={{
            marginTop: 12,
            padding: "10px 12px",
            border: "1px solid var(--hairline)",
            borderLeft: "3px solid var(--accent)",
            borderRadius: "var(--radius)",
            background: "var(--white)",
            fontSize: 14,
            lineHeight: "20px",
          }}
          role="status"
        >
          {data.state === "disabled"
            ? "Summary generation is not configured. Nothing was sent to a model and nothing was stored."
            : "The summary could not be validated, so it was not stored or shown. You can try again."}
        </div>
      ) : null}

      <label className="check">
        <input
          type="checkbox"
          checked={consent}
          onChange={(event) => setConsent(event.target.checked)}
        />
        <span className="checkText">
          <span>I agree to generate this one-time summary</span>
          <span className="checkHint">
            Consent applies to this analysis only. It does not change what was
            collected, shared or scored.
          </span>
        </span>
      </label>

      {data.review_available ? (
        <label className="check">
          <input
            type="checkbox"
            checked={share}
            onChange={(event) => setShare(event.target.checked)}
          />
          <span className="checkText">
            <span>
              Also share the validated summary with the assigned reviewer
            </span>
            <span className="checkHint">
              Optional and separate from summary generation. The reviewer must
              claim the case to read it.
            </span>
          </span>
        </label>
      ) : null}

      <div className="panelActions">
        <button className="button" onClick={create} disabled={busy || !consent}>
          {busy ? (
            <>
              <LoaderCircle className="spin" aria-hidden="true" />
              Generating…
            </>
          ) : (
            <>
              <Check aria-hidden="true" />
              Generate summary
            </>
          )}
        </button>
      </div>

      {!consent ? (
        <p
          style={{
            display: "flex",
            alignItems: "center",
            gap: 6,
            margin: "8px 0 0",
            color: "var(--ink-soft)",
            fontSize: 12,
            lineHeight: "17px",
          }}
        >
          <CircleAlert aria-hidden="true" size={14} />
          The disclosure above must be reviewed before you consent.
        </p>
      ) : null}
      {taskError ? <Notice error={taskError} /> : null}
    </section>
  );
}
