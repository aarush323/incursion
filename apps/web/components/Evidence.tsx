"use client";

import Brief, { findingArea, findingTitle } from "./Brief";
import Scoreboard from "./Scoreboard";
import EvidenceVisuals from "./EvidenceVisuals";
import ForensicFlags from "./ForensicFlags";

import { useEffect, useMemo, useRef, useState } from "react";
import {
  ArrowLeft,
  ArrowRight,
  CircleAlert,
  FileSearch,
  Plus,
  Share2,
  ShieldCheck,
  Trash2,
  Upload,
  X,
} from "lucide-react";
import {
  api,
  date,
  label,
  sourceName,
  time,
  useRead,
  useTask,
} from "../lib/api";
import type { Observation, User } from "../lib/types";
import { Dialog, Loading, Meter, Notice, Status } from "./Common";
import styles from "./Evidence.module.css";

/* ---------------------------------- Types ---------------------------------- */

type ScopeGrant = { scope_id: string; expires_at: string };
type BatchStarted = { batch_id: string };
type SourceProgress = {
  source: string;
  state: string;
  count: number;
  gaps: string[];
};
type BatchStatus = {
  id: string;
  status: string;
  progress: SourceProgress[];
  revision: number;
  analysis_id: string | null;
  scope_id: string;
};
type HistoryEntry = {
  batch_id: string;
  scope_id: string;
  expires: string;
  created: string;
  status: string;
  progress: SourceProgress[];
  analysis_id: string | null;
  disposition: string | null;
  skills: string[];
};
type IntakeSuggestion = { source: string; target_id: string };
type IntakeResult = {
  suggestions: IntakeSuggestion[];
  tags: string[];
  warnings: string[];
  claim_drafts: { predicate?: string }[];
  proposed_counts?: Record<string, number>;
};
type TargetEntry = {
  key: string;
  source: string;
  locator: string;
  label?: string;
};

type ReportSkill = {
  level: number;
  evidence_ids: string[];
  independent_count: number;
  reason: string;
  next_anchor?: unknown;
};
type ClaimVerdict = {
  id: string | null;
  predicate: string;
  label: string;
  reason: string;
  evidence_ids: string[];
  positive_ids: string[];
  opposing_ids: string[];
  review_required: boolean;
};
type WorkUnit = {
  id: string;
  skill: string;
  family: string;
  kind: string;
  evidence_ids: string[];
  action: boolean;
  result: boolean;
  independent: boolean;
  independent_kind: string | null;
  note: string;
};
type GraphNode = { id: string; kind: string; label: string };
type GraphEdge = { src: string; dst: string; kind: string; basis: string };
type GapInfo = { code: string; reason: string; observation_id?: string };
type FindingInfo = {
  rule: string;
  code: string;
  reason: string;
  evidence_ids: string[];
  severity: string;
  uncertainty?: string;
  alternative?: string;
};
type ReportBody = {
  disposition: string;
  state?: string;
  skills: Record<string, ReportSkill>;
  findings: FindingInfo[];
  claims: ClaimVerdict[];
  units: WorkUnit[];
  nodes: GraphNode[];
  edges: GraphEdge[];
  gaps: GapInfo[];
  review: {
    required: boolean;
    cases: {
      code: string;
      reason: string;
      evidence_ids: string[];
      severity: string;
    }[];
  };
  manifest: { digest: string; counts: Record<string, number> };
};
type AnalysisDetail = {
  id: string;
  created: string;
  scope_id: string;
  revision: number;
  batch_id: string;
  batch_revision: number;
  inference_allowed: boolean;
  report: ReportBody;
  events: Observed[];
};
type AnalysisActivity = {
  brief: string;
  relevance: string;
  skills: string[];
  counts: Record<string, Record<string, number>>;
};
type Observed = Observation & {
  event_ref?: string;
  artifact_ref?: string;
  collected_at?: string;
  time_kind?: string;
  origin?: string;
  schema_version?: number;
};

type View =
  | { name: "history" }
  | { name: "collect" }
  | { name: "progress"; batchId: string }
  | { name: "detail"; analysisId: string };

/* ---------------------------------- Vocabulary ---------------------------------- */

const FIXTURE_SOURCES = [
  "rings",
  "github",
  "codeforces",
  "huggingface",
] as const;
const LIVE_SOURCES = [
  "github",
  "gitlab",
  "codeforces",
  "atcoder",
  "kaggle",
  "huggingface",
  "pypi",
  "leetcode",
  "codechef",
] as const;

const EXAMPLES = [
  {
    key: "summit",
    name: "Release recovery",
    hint: "A failed test, then an edit and a passing rerun in the same session",
  },
  {
    key: "terrace",
    name: "Extended session",
    hint: "Long sessions with idle time and spaced activity",
  },
  {
    key: "ridge",
    name: "Repeated deliveries",
    hint: "One workflow repeated across tasks, counted as separate deliveries",
  },
] as const;

const SOURCE_STREAMS: Record<string, string[]> = {
  rings: ["sessions", "workflow"],
  github: ["projects", "commits", "changes", "reviews", "checks"],
  gitlab: ["projects", "commits", "changes", "reviews", "checks"],
  codeforces: ["submissions"],
  atcoder: ["submissions"],
  kaggle: ["versions", "metrics"],
  huggingface: ["versions", "metrics"],
  pypi: ["releases"],
  leetcode: ["counts"],
  codechef: ["counts"],
};

const RINGS_NOTE =
  "Rings sessions record duration, active and idle time, completed tasks and workflow transitions (edit, run, test) with pass or fail results. Keystrokes, clipboard contents, commands, screenshots, file paths, chat and titles are never collected.";

const CLAIM_OPTIONS = [
  {
    predicate: "recovered_failure",
    label: "Recovered from a failure",
    hint: "Same-task failure, then an edit and a passing rerun",
  },
  {
    predicate: "authored_change",
    label: "Authored a change",
    hint: "A change attributed to you",
  },
  {
    predicate: "reviewed_change",
    label: "Reviewed a change",
    hint: "A review you wrote on a change",
  },
  {
    predicate: "merged_change",
    label: "Merged a change",
    hint: "A change that was merged",
  },
  {
    predicate: "published_release",
    label: "Published a release",
    hint: "A platform release record",
  },
  {
    predicate: "solved_problem",
    label: "Solved a problem",
    hint: "An accepted submission for a problem",
  },
  {
    predicate: "implemented_cache",
    label: "Implemented a cache",
    hint: "A cache path backed by evidence",
  },
  {
    predicate: "distributed_operation",
    label: "Built a distributed operation",
    hint: "Multiple cooperating nodes",
  },
  {
    predicate: "improved_metric",
    label: "Improved a measured metric",
    hint: "A comparable benchmark pair",
  },
  {
    predicate: "trained_model",
    label: "Trained a model",
    hint: "A training-marked version attributed to you",
  },
  {
    predicate: "achieved_result",
    label: "Achieved a result",
    hint: "An organizer-confirmed result",
  },
  {
    predicate: "holds_credential",
    label: "Holds a credential",
    hint: "An issuer-verified credential",
  },
] as const;

const DECISION_SKILLS = [
  "redis",
  "python",
  "sql",
  "testing",
  "caching",
  "graphs",
  "ml",
] as const;

const SKILL_LABELS: Record<string, string> = {
  redis: "Redis",
  python: "Python",
  sql: "SQL",
  testing: "Testing",
  caching: "Caching",
  graphs: "Graphs",
  ml: "Machine learning",
};

const GAP_LABELS: Record<string, string> = {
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
};

const TERMINAL = new Set(["complete", "partial", "failed", "empty", "denied"]);
const ACTIVE_STATES = new Set(["queued", "running"]);

const WARNING_LABELS: Record<string, string> = {
  ocr_unavailable:
    "Text recognition was unavailable for part of this document.",
  qr_payload_ignored: "The QR code was ignored; only visible links were read.",
  issuer_unrecognized: "An issuer on the document could not be recognised.",
  issuer_ambiguous: "More than one issuer matched the document.",
  platform_ambiguous: "More than one platform matched the document.",
  platform_unrecognized: "A platform on the document could not be recognised.",
  counts_inconsistent: "The counts read from the image were inconsistent.",
  counts_not_detected: "No solved counts could be read from the image.",
  counts_unsupported_source: "Solved counts are not supported for this source.",
};

const warningLabel = (code: string) =>
  WARNING_LABELS[code] ?? "Something in this document needs your attention.";

const exampleName = (key: string) =>
  EXAMPLES.find((entry) => entry.key === key)?.name ?? key;

const gapLabel = (code: string) => GAP_LABELS[code] ?? label(code);

const skillLabel = (skill: string) => SKILL_LABELS[skill] ?? label(skill);

const verdictTone = (value: string) =>
  value === "supported"
    ? "green"
    : value === "contradicted" || value === "conflicting"
      ? "red"
      : "amber";

const severityTone = (value: string) =>
  value === "high" ? "red" : value === "medium" ? "amber" : "blue";

const DISPOSITION_LABELS: Record<string, string> = {
  clear: "Clear",
  review: "Needs review",
  flagged: "Flagged",
};

const DISPOSITION_TONE: Record<string, string> = {
  clear: "kpiGreen",
  review: "kpiAmber",
  flagged: "kpiRed",
};

const RECORD_PREVIEW = 50;

const isUuid = (value: string) =>
  /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(value);

function displayFact(value: unknown): string {
  if (value === null || value === undefined) return "Unknown";
  if (typeof value === "boolean") return value ? "Yes" : "No";
  if (typeof value === "number") return String(value);
  if (typeof value === "string") return isUuid(value) ? "Recorded" : value;
  if (Array.isArray(value)) return value.map(displayFact).join(", ");
  return "Recorded";
}

/* ---------------------------------- Evidence paths ---------------------------------- */

type PathStep = { id: string; title: string; meta: string; edge?: string };

function edgeGroups(report: ReportBody) {
  const out = new Map<string, GraphEdge[]>();
  const into = new Map<string, GraphEdge[]>();
  for (const edge of report.edges) {
    const from = out.get(edge.src) ?? [];
    from.push(edge);
    out.set(edge.src, from);
    const to = into.get(edge.dst) ?? [];
    to.push(edge);
    into.set(edge.dst, to);
  }
  return { out, into };
}

function claimPaths(
  report: ReportBody,
  claim: ClaimVerdict,
  events: Observed[],
): PathStep[][] {
  const byId = new Map(events.map((event) => [event.id, event]));
  const { out, into } = edgeGroups(report);
  const paths: PathStep[][] = [];
  for (const id of claim.evidence_ids) {
    const obs = byId.get(id);
    const describes = (into.get(`observation:${id}`) ?? []).filter(
      (edge) => edge.kind === "DESCRIBES",
    );
    const unitIds = describes.map((edge) => edge.src);
    const supported = unitIds
      .map((unitId) => {
        const edge = (out.get(unitId) ?? []).find(
          (candidate) =>
            (candidate.kind === "SUPPORTS" ||
              candidate.kind === "CONTRADICTS") &&
            candidate.dst.startsWith("claim:"),
        );
        return { unitId, kind: edge?.kind.toLowerCase() };
      })
      .filter((entry) => entry.kind !== undefined);
    const kindFor = (unitId: string) =>
      supported.find((e) => e.unitId === unitId)?.kind;
    if (supported.length === 0) {
      const direct = claim.positive_ids.includes(id)
        ? "supports"
        : claim.opposing_ids.includes(id)
          ? "contradicts"
          : "observed";
      paths.push([
        {
          id: `obs-${id}`,
          title: obs
            ? `${sourceName(obs.source)} · ${label(obs.stream)}`
            : "Collected record",
          meta: obs?.occurred_at ? time(obs.occurred_at) : "",
          edge: direct,
        },
        {
          id: `claim-${claim.id ?? claim.predicate}`,
          title: "Claim",
          meta: claim.reason,
        },
      ]);
      continue;
    }
    for (const { unitId, kind } of supported) {
      const unit = report.units.find((candidate) => candidate.id === unitId);
      paths.push([
        {
          id: `obs-${id}`,
          title: obs
            ? `${sourceName(obs.source)} · ${label(obs.stream)}`
            : "Collected record",
          meta: obs?.occurred_at ? time(obs.occurred_at) : "",
          edge: "describes",
        },
        {
          id: `unit-${unitId}`,
          title: unit ? `${label(unit.kind)} work unit` : "Work unit",
          meta: unit?.note ?? "",
          edge: kindFor(unitId),
        },
        {
          id: `claim-${claim.id ?? claim.predicate}`,
          title: "Claim",
          meta: claim.reason,
        },
      ]);
    }
  }
  return paths;
}

function skillPaths(
  report: ReportBody,
  skill: string,
  info: ReportSkill,
  events: Observed[],
): PathStep[][] {
  const byId = new Map(events.map((event) => [event.id, event]));
  const { out, into } = edgeGroups(report);
  const demonstrates = (into.get(`skill:${skill}`) ?? []).filter(
    (edge) => edge.kind === "DEMONSTRATES",
  );
  const paths: PathStep[][] = [];
  const covered = new Set<string>();
  for (const edge of demonstrates) {
    const unit = report.units.find((candidate) => candidate.id === edge.src);
    const describes = (out.get(edge.src) ?? [])
      .filter((candidate) => candidate.kind === "DESCRIBES")
      .map((candidate) => candidate.dst.replace(/^observation:/, ""));
    for (const id of describes.length
      ? describes
      : (unit?.evidence_ids ?? [])) {
      covered.add(id);
      const obs = byId.get(id);
      paths.push([
        {
          id: `obs-${id}`,
          title: obs
            ? `${sourceName(obs.source)} · ${label(obs.stream)}`
            : "Collected record",
          meta: obs?.occurred_at ? time(obs.occurred_at) : "",
          edge: "describes",
        },
        {
          id: `unit-${edge.src}`,
          title: unit ? `${label(unit.kind)} work unit` : "Work unit",
          meta: unit?.note ?? "",
          edge: "demonstrates",
        },
        { id: `skill-${skill}`, title: "Skill", meta: skillLabel(skill) },
      ]);
    }
  }
  for (const id of info.evidence_ids) {
    if (covered.has(id)) continue;
    const obs = byId.get(id);
    paths.push([
      {
        id: `obs-${id}`,
        title: obs
          ? `${sourceName(obs.source)} · ${label(obs.stream)}`
          : "Collected record",
        meta: obs?.occurred_at ? time(obs.occurred_at) : "",
        edge: "observed",
      },
      { id: `skill-${skill}`, title: "Skill", meta: skillLabel(skill) },
    ]);
  }
  return paths;
}

function PathChain({ steps }: { steps: PathStep[] }) {
  return (
    <ol className={styles.pathList} aria-label="Evidence path">
      {steps.map((step, index) => (
        <li key={step.id} className={styles.pathStep}>
          <span className={styles.pathStepTitle}>{step.title}</span>
          <span className={styles.pathStepMeta}>{step.meta}</span>
          {step.edge ? (
            <span
              className={
                styles.pathEdge +
                (step.edge === "contradicts" ? ` ${styles.contradicts}` : "")
              }
            >
              <ArrowRight aria-hidden="true" size={12} />
              {step.edge}
            </span>
          ) : null}
        </li>
      ))}
    </ol>
  );
}

/* ---------------------------------- Intake ---------------------------------- */

function CollectView({
  user,
  onBack,
  onStarted,
}: {
  user: User;
  onBack: () => void;
  onStarted: (batchId: string) => void;
}) {
  const synthetic = user.synthetic;
  const [picked, setPicked] = useState<Record<string, string>>({});
  const [targets, setTargets] = useState<TargetEntry[]>([]);
  const [manualSource, setManualSource] = useState<string>("github");
  const [manualLocator, setManualLocator] = useState("");
  const [days, setDays] = useState(90);
  const [expiresDays, setExpiresDays] = useState(30);
  const [consent, setConsent] = useState(false);
  const [inferenceAllowed, setInferenceAllowed] = useState(true);
  const [summaryAllowed, setSummaryAllowed] = useState(true);
  const [claims, setClaims] = useState<string[]>([]);
  const [file, setFile] = useState<File | null>(null);
  const [kind, setKind] = useState<"resume" | "certificate" | "cp_image">(
    "resume",
  );
  const [intake, setIntake] = useState<IntakeResult | null>(null);
  const [intakePicked, setIntakePicked] = useState<string[]>([]);
  const { run, busy, error } = useTask();

  const pickedSuggestions = (intake?.suggestions ?? []).filter((item) =>
    intakePicked.includes(item.target_id),
  );
  const usedSources = new Set([
    ...targets.map((entry) => entry.source),
    ...pickedSuggestions.map((item) => item.source),
  ]);

  const fixtureTargets = Object.entries(picked).map(([source, example]) => ({
    source,
    locator: example,
  }));
  const liveTargets = [
    ...targets.map((entry) => ({
      source: entry.source,
      locator: entry.locator,
    })),
    ...pickedSuggestions.map((item) => ({
      source: item.source,
      locator: `intake:${item.target_id}`,
    })),
  ];
  const selectedSources = synthetic
    ? fixtureTargets.map((entry) => entry.source)
    : liveTargets.map((entry) => entry.source);
  const ringsSelected = selectedSources.includes("rings");
  const ready =
    consent && (synthetic ? fixtureTargets.length > 0 : liveTargets.length > 0);

  const toggleSource = (source: string) => {
    setConsent(false);
    setPicked((current) => {
      const next = { ...current };
      if (next[source]) delete next[source];
      else next[source] = "summit";
      return next;
    });
  };

  const setExample = (source: string, example: string) => {
    setConsent(false);
    setPicked((current) => ({ ...current, [source]: example }));
  };

  const toggleClaim = (predicate: string) =>
    setClaims((current) =>
      current.includes(predicate)
        ? current.filter((entry) => entry !== predicate)
        : [...current, predicate],
    );

  const addManual = () => {
    const locator = manualLocator.trim();
    if (!locator || usedSources.has(manualSource)) return;
    setConsent(false);
    setTargets((current) => [
      ...current,
      { key: crypto.randomUUID(), source: manualSource, locator },
    ]);
    setManualLocator("");
  };

  const removeTarget = (key: string) => {
    setConsent(false);
    setTargets((current) => current.filter((entry) => entry.key !== key));
  };

  const toggleSuggestion = (targetId: string) => {
    setConsent(false);
    setIntakePicked((current) =>
      current.includes(targetId)
        ? current.filter((entry) => entry !== targetId)
        : [...current, targetId],
    );
  };

  const scan = () =>
    run(async () => {
      if (!file) return;
      const form = new FormData();
      form.append("file", file);
      form.append("kind", kind);
      const result = await api<IntakeResult>("/collection/intake", form);
      const seen = new Set<string>();
      const suggestions = result.suggestions.filter(
        (item) => !seen.has(item.source) && seen.add(item.source),
      );
      setIntake({ ...result, suggestions });
      setIntakePicked(suggestions.map((item) => item.target_id));
      setConsent(false);
    });

  const start = () =>
    run(async () => {
      const payload = {
        targets: synthetic ? fixtureTargets : liveTargets,
        days: Math.min(3650, Math.max(1, days)),
        expires_days: Math.min(365, Math.max(1, expiresDays)),
        inference_allowed: inferenceAllowed,
      };
      const grant = await api<ScopeGrant>("/collection/scopes", payload);
      const started = await api<BatchStarted>("/collection/batches", {
        scope_id: grant.scope_id,
        claims,
        skills: inferenceAllowed ? [...DECISION_SKILLS] : [],
        summary_disclosure: summaryAllowed ? "brief-v1" : null,
      });
      onStarted(started.batch_id);
    });

  const acceptFor = kind === "resume" ? ".pdf" : ".pdf,.png,.jpg,.jpeg";

  const consentRows = synthetic
    ? fixtureTargets.map((entry) => ({
        source: entry.source,
        streams: SOURCE_STREAMS[entry.source] ?? [],
        note: entry.source === "rings" ? exampleName(entry.locator) : undefined,
      }))
    : liveTargets.map((entry) => ({
        source: entry.source,
        streams: SOURCE_STREAMS[entry.source] ?? [],
        note: undefined,
      }));

  return (
    <div className={styles.evRoot}>
      <header className={styles.evHead}>
        <div>
          <p className="eyebrow">Candidate evidence</p>
          <h2>Add evidence</h2>
          <p>
            Choose the sources to collect. Nothing is read until you authorise
            this collection, and withdrawal deletes what was collected.
          </p>
        </div>
        <div className={styles.evActions}>
          <button className="button secondary" onClick={onBack}>
            <ArrowLeft aria-hidden="true" />
            Back to history
          </button>
        </div>
      </header>

      {synthetic ? (
        <div className={`${styles.modeNote} ${styles.synthetic}`}>
          <CircleAlert aria-hidden="true" />
          <span>
            <strong>Synthetic workspace</strong>
            Sources here are generated examples. No provider is contacted and
            nothing leaves this workspace.
          </span>
        </div>
      ) : (
        <div className={styles.modeNote}>
          <ShieldCheck aria-hidden="true" />
          <span>
            <strong>Live sources</strong>
            Only public data you authorise is read, for the window and retention
            shown below. Rings import is unsupported for live accounts until the
            export format is available.
          </span>
        </div>
      )}

      {synthetic ? (
        <section>
          <header className={styles.evHead}>
            <div>
              <h2>Choose synthetic sources</h2>
              <p>Each source yields one synthetic activity set.</p>
            </div>
          </header>
          <div className={styles.sourceGrid}>
            {FIXTURE_SOURCES.map((source) => (
              <div
                key={source}
                className={
                  styles.sourceCard +
                  (picked[source] ? ` ${styles.selected}` : "")
                }
              >
                <div className={styles.sourceTop}>
                  <label>
                    <input
                      type="checkbox"
                      checked={Boolean(picked[source])}
                      onChange={() => toggleSource(source)}
                    />
                    {sourceName(source)}
                  </label>
                  <p className={styles.streamsNote}>
                    Streams:{" "}
                    {(SOURCE_STREAMS[source] ?? []).map(label).join(", ")}
                  </p>
                </div>
                {source === "rings" ? (
                  <p className={styles.ringsNote}>
                    <strong>Rings consent:</strong> {RINGS_NOTE}
                  </p>
                ) : null}
                <div className={styles.exampleRow}>
                  <select
                    aria-label={`${sourceName(source)} example`}
                    value={picked[source] ?? "summit"}
                    disabled={!picked[source]}
                    onChange={(event) => setExample(source, event.target.value)}
                  >
                    {EXAMPLES.map((example) => (
                      <option key={example.key} value={example.key}>
                        {example.name}
                      </option>
                    ))}
                  </select>
                  {picked[source] ? (
                    <p className={styles.exampleHint}>
                      {
                        EXAMPLES.find((entry) => entry.key === picked[source])
                          ?.hint
                      }
                    </p>
                  ) : null}
                </div>
              </div>
            ))}
          </div>
        </section>
      ) : (
        <section>
          <header className={styles.evHead}>
            <div>
              <h2>Choose live sources</h2>
              <p>
                Upload a document to detect sources, or enter a public profile.
                Suggested targets are stored only until you start or cancel.
              </p>
            </div>
          </header>

          <div className="panel">
            <div className={styles.uploadRow}>
              <label>
                Document kind
                <select
                  value={kind}
                  onChange={(event) =>
                    setKind(
                      event.target.value as
                        "resume" | "certificate" | "cp_image",
                    )
                  }
                >
                  <option value="resume">Résumé (PDF)</option>
                  <option value="certificate">
                    Certificate (PDF or image)
                  </option>
                  <option value="cp_image">
                    Competitive programming screenshot
                  </option>
                </select>
              </label>
              <label>
                File
                <input
                  type="file"
                  accept={acceptFor}
                  onChange={(event) => setFile(event.target.files?.[0] ?? null)}
                />
              </label>
              <button
                className="button secondary"
                disabled={busy || !file}
                onClick={scan}
              >
                <Upload aria-hidden="true" />
                Upload and scan
              </button>
            </div>
            {intake ? (
              <>
                {intake.warnings.length > 0 ? (
                  <p className={styles.warnNote} style={{ marginTop: 12 }}>
                    {intake.warnings.map((warning) => (
                      <span key={warning}>{warningLabel(warning)} </span>
                    ))}
                  </p>
                ) : null}
                {intake.proposed_counts ? (
                  <p className={styles.countNote} style={{ marginTop: 12 }}>
                    Parsed counts, for your confirmation only:{" "}
                    <strong>
                      {Object.entries(intake.proposed_counts)
                        .map(([key, value]) => `${label(key)} ${value}`)
                        .join(", ")}
                    </strong>{" "}
                    — a screenshot never verifies an account.
                  </p>
                ) : null}
                {intake.suggestions.length > 0 ? (
                  <>
                    <h2 style={{ marginTop: 16 }}>Detected sources</h2>
                    {intake.suggestions.map((item) => (
                      <div key={item.source} className={styles.suggestionRow}>
                        <input
                          type="checkbox"
                          id={`suggest-${item.source}`}
                          checked={intakePicked.includes(item.target_id)}
                          onChange={() => toggleSuggestion(item.target_id)}
                        />
                        <label htmlFor={`suggest-${item.source}`}>
                          {sourceName(item.source)} · detected from your
                          document
                        </label>
                      </div>
                    ))}
                  </>
                ) : (
                  <p className={styles.countNote} style={{ marginTop: 12 }}>
                    No supported sources detected. You can still add one
                    manually.
                  </p>
                )}
                {intake.claim_drafts.length > 0 ? (
                  <p className={styles.countNote} style={{ marginTop: 12 }}>
                    Proposed claims from the document:{" "}
                    {intake.claim_drafts
                      .map((draft) => draft.predicate)
                      .filter((predicate): predicate is string =>
                        Boolean(predicate),
                      )
                      .map(
                        (predicate) =>
                          PREDICATE_LABELS[predicate] ?? label(predicate),
                      )
                      .join(", ")}
                    . Select matching claims below to have them checked.
                  </p>
                ) : null}
              </>
            ) : null}
          </div>

          <div className="panel" style={{ marginTop: 12 }}>
            <div className={styles.manualRow}>
              <label>
                Source
                <select
                  value={manualSource}
                  onChange={(event) => setManualSource(event.target.value)}
                >
                  {LIVE_SOURCES.map((source) => (
                    <option
                      key={source}
                      value={source}
                      disabled={usedSources.has(source)}
                    >
                      {sourceName(source)}
                    </option>
                  ))}
                </select>
              </label>
              <label>
                {manualSource === "leetcode" || manualSource === "codechef"
                  ? "Solved count (self-reported)"
                  : "Public profile or repository"}
                <input
                  type={
                    manualSource === "leetcode" || manualSource === "codechef"
                      ? "number"
                      : "text"
                  }
                  min={
                    manualSource === "leetcode" || manualSource === "codechef"
                      ? 0
                      : undefined
                  }
                  value={manualLocator}
                  placeholder={
                    manualSource === "leetcode" || manualSource === "codechef"
                      ? "e.g. 120"
                      : "profile or repository locator"
                  }
                  onChange={(event) => setManualLocator(event.target.value)}
                />
              </label>
              <button
                className="button secondary"
                disabled={
                  !manualLocator.trim() || usedSources.has(manualSource)
                }
                onClick={addManual}
              >
                <Plus aria-hidden="true" />
                Add source
              </button>
            </div>
            {targets.length > 0 ? (
              <ul className={styles.targetList} style={{ marginTop: 12 }}>
                {targets.map((entry) => (
                  <li key={entry.key} className={styles.targetRow}>
                    <span>
                      <span className={styles.targetName}>
                        {sourceName(entry.source)}
                      </span>{" "}
                      <span className={styles.targetMeta}>
                        {entry.source === "leetcode" ||
                        entry.source === "codechef"
                          ? `${entry.locator} solved · self-reported`
                          : entry.locator}
                      </span>
                    </span>
                    <button
                      className="icon"
                      aria-label={`Remove ${sourceName(entry.source)}`}
                      onClick={() => removeTarget(entry.key)}
                    >
                      <X size={16} />
                    </button>
                  </li>
                ))}
              </ul>
            ) : null}
          </div>
        </section>
      )}

      <section>
        <header className={styles.evHead}>
          <div>
            <h2>Claims to check</h2>
            <p>
              Optional. Each selected claim is checked against the collected
              evidence and shown as supported, contradicted, conflicting or
              insufficient — never assumed true.
            </p>
          </div>
        </header>
        <div className="panel">
          <div className={styles.claimsBox}>
            {CLAIM_OPTIONS.map((option) => (
              <label key={option.predicate} className={styles.claimCheck}>
                <input
                  type="checkbox"
                  checked={claims.includes(option.predicate)}
                  onChange={() => toggleClaim(option.predicate)}
                />
                <span className={styles.claimCheckText}>
                  <span>{option.label}</span>
                  <span className={styles.claimCheckHint}>{option.hint}</span>
                </span>
              </label>
            ))}
          </div>
        </div>
      </section>

      <section>
        <header className={styles.evHead}>
          <div>
            <h2>Window and retention</h2>
            <p>
              The window limits what is collected; retention limits how long
              Fieldmark keeps it. Withdrawal deletes it sooner.
            </p>
          </div>
        </header>
        <div className={styles.numRow}>
          <label>
            Collect activity from the last (days)
            <input
              type="number"
              min={1}
              max={3650}
              value={days}
              onChange={(event) => {
                setConsent(false);
                setDays(Number(event.target.value));
              }}
            />
          </label>
          <label>
            Keep the collection for (days)
            <input
              type="number"
              min={1}
              max={365}
              value={expiresDays}
              onChange={(event) => {
                setConsent(false);
                setExpiresDays(Number(event.target.value));
              }}
            />
          </label>
        </div>
      </section>

      <section>
        <div className={styles.consentBox}>
          <h2 style={{ margin: 0, fontSize: 18, lineHeight: "26px" }}>
            What this collection reads
          </h2>
          {consentRows.length > 0 ? (
            <ul className={styles.consentList}>
              {consentRows.map((row) => (
                <li key={row.source}>
                  <span className={styles.consentSource}>
                    {sourceName(row.source)}
                  </span>
                  <span className={styles.consentStreams}>
                    streams: {(row.streams ?? []).map(label).join(", ")}
                    {row.note ? ` · example: ${row.note}` : ""}
                  </span>
                </li>
              ))}
            </ul>
          ) : (
            <p className={styles.sectionNote}>
              Choose at least one source to see its disclosure here.
            </p>
          )}
          {ringsSelected ? (
            <p className={styles.ringsNote}>
              <strong>Rings consent:</strong> {RINGS_NOTE}
            </p>
          ) : null}
          <label className={styles.consentCheck}>
            <input
              type="checkbox"
              checked={consent}
              onChange={(event) => setConsent(event.target.checked)}
            />
            <span>
              I authorise Fieldmark to collect the sources listed above for the
              chosen window and retention. I can withdraw this consent at any
              time; withdrawal deletes the collected evidence and any shares
              issued from it. This authorization also runs skill-relevance
              checks and a cited brief. DeepSeek Flash generates the brief
              through OpenRouter. Fieldmark sends the model only closed
              vocabulary values and numbered facts derived from the collected
              records, never raw records, identifiers, free text, sources or
              account details. The model selects cited facts and reason codes.
              Fieldmark checks every citation before showing the summary. You
              can withdraw reviewer sharing at any time. Relevance checks send
              only the skill, signal and outcome to Jev through OpenRouter and
              never change claims, scores or verdicts.
            </span>
          </label>
          <p className={styles.sectionNote}>
            Fieldmark’s LangGraph agent runs on the sanitized evidence facts
            from this collection — never your identity, raw records or
            credentials — using Jev and an OpenRouter LLM to check skill
            relevance and write the English &amp; Hindi skill summary. Both
            steps are on by default; clear either box to turn it off for this
            collection.
          </p>
          <label className={styles.consentCheck}>
            <input
              type="checkbox"
              checked={inferenceAllowed}
              onChange={(event) => setInferenceAllowed(event.target.checked)}
            />
            <span>
              AI skill-relevance checks (Jev through OpenRouter). Sends
              sanitized evidence facts only, never identity, raw text or
              credentials.
            </span>
          </label>
          <label className={styles.consentCheck}>
            <input
              type="checkbox"
              checked={summaryAllowed}
              onChange={(event) => setSummaryAllowed(event.target.checked)}
            />
            <span>
              AI plain-language English &amp; Hindi skill summary and reviewer
              brief (OpenRouter LLM), generated from sanitized evidence facts
              only.
            </span>
          </label>
        </div>
      </section>

      {error ? <Notice error={error} /> : null}

      <div className={styles.evActions}>
        <button className="button" disabled={busy || !ready} onClick={start}>
          {busy ? "Starting…" : "Start collection"}
          <ArrowRight aria-hidden="true" />
        </button>
        <button className="secondary" onClick={onBack}>
          Cancel
        </button>
      </div>
    </div>
  );
}

const PREDICATE_LABELS: Record<string, string> = Object.fromEntries(
  CLAIM_OPTIONS.map((option) => [option.predicate, option.label]),
);

/* ---------------------------------- Progress ---------------------------------- */

function ProgressView({
  batchId,
  onBack,
  onDone,
}: {
  batchId: string;
  onBack: () => void;
  onDone: (analysisId: string | null) => void;
}) {
  const batch = useRead<BatchStatus>(`/collection/batches/${batchId}`, 2000);
  const finished = useRef(false);
  const status = batch.data?.status;
  const terminal = status !== undefined && TERMINAL.has(status);
  const analysisId = batch.data?.analysis_id ?? null;

  useEffect(() => {
    if (terminal && !finished.current) {
      finished.current = true;
      onDone(analysisId);
    }
  }, [terminal, analysisId, onDone]);

  const progress = batch.data?.progress ?? [];
  const total = progress.reduce((sum, row) => sum + row.count, 0);
  const running = progress.filter(
    (row) =>
      row.state === "queued" ||
      row.state === "running" ||
      row.state === "deferred",
  ).length;

  return (
    <div className={styles.evRoot}>
      <header className={styles.evHead}>
        <div>
          <p className="eyebrow">Candidate evidence</p>
          <h2>Collection in progress</h2>
          <p>
            Records appear as each source finishes. Progress shows actual
            counts, never guessed percentages.
          </p>
        </div>
        <div className={styles.evActions}>
          <button className="button secondary" onClick={onBack}>
            <ArrowLeft aria-hidden="true" />
            Back to history
          </button>
        </div>
      </header>

      {batch.error ? (
        <>
          <Notice error={batch.error} />
          <div className={styles.evActions}>
            <button className="button secondary" onClick={onBack}>
              Back to history
            </button>
          </div>
        </>
      ) : batch.data === undefined ? (
        <Loading />
      ) : (
        <>
          <p role="status">
            {terminal
              ? `Collection finished with ${total} records.`
              : running > 0
                ? `Collecting from ${running} source${running === 1 ? "" : "s"}…`
                : "Waiting for the collection service…"}
          </p>
          <ul className={styles.progressList}>
            {progress.map((row) => (
              <li key={row.source} className={styles.progressRow}>
                <span className={styles.progressSource}>
                  <strong>{sourceName(row.source)}</strong>
                  <span>
                    {(SOURCE_STREAMS[row.source] ?? []).map(label).join(", ")}
                  </span>
                </span>
                <Status value={row.state} />
                <span className={styles.progressCount}>
                  {row.count} records
                </span>
                {row.gaps.length > 0 ? (
                  <span className={styles.gapList}>
                    {row.gaps.map((gap) => (
                      <span key={gap} className={styles.gapChip}>
                        {gapLabel(gap)}
                      </span>
                    ))}
                  </span>
                ) : (
                  <span />
                )}
              </li>
            ))}
          </ul>
          {batch.data.status === "deferred" ? (
            <p className={styles.sectionNote}>
              Retry scheduled by the service.
            </p>
          ) : null}
          {terminal ? (
            <p className={styles.sectionNote}>
              Opening the collection history…
            </p>
          ) : null}
        </>
      )}
    </div>
  );
}

/* ---------------------------------- Detail ---------------------------------- */

const OPAQUE_FACT = /_refs?$/;

function Facts({ facts }: { facts: Record<string, unknown> }) {
  const rows = Object.entries(facts).filter(([key]) => !OPAQUE_FACT.test(key));
  if (rows.length === 0) {
    return (
      <p className={styles.sectionNote}>
        No displayable fields were recorded for this item.
      </p>
    );
  }
  return (
    <div className={styles.facts}>
      {rows.map(([key, value]) => (
        <span key={key} className={styles.factRow}>
          <span className={styles.factKey}>{label(key)}</span>
          <span className={styles.factVal}>{displayFact(value)}</span>
        </span>
      ))}
    </div>
  );
}

function Ledger({ events }: { events: Observed[] }) {
  return (
    <ul className={styles.ledger}>
      {events.map((event) => (
        <li key={event.id} className={styles.ledgerRow}>
          <div className={styles.ledgerHead}>
            <span className={styles.ledgerSource}>
              {sourceName(event.source)}
            </span>
            <span className={styles.ledgerMeta}>{label(event.stream)}</span>
            <span className={styles.ledgerTag}>{label(event.authority)}</span>
            {event.time_kind === "snapshot" ? (
              <span className={styles.ledgerTag}>snapshot</span>
            ) : null}
            <span className={styles.ledgerMeta}>
              {event.occurred_at ? time(event.occurred_at) : "No event time"}
            </span>
          </div>
          <Facts facts={event.facts} />
        </li>
      ))}
    </ul>
  );
}

function DetailView({
  analysisId,
  onBack,
  onShare,
}: {
  analysisId: string;
  onBack: () => void;
  onShare: () => void;
}) {
  const detail = useRead<AnalysisDetail>(`/analyses/${analysisId}`);
  const report = detail.data?.report;
  const [polling, setPolling] = useState(true);
  const [showAllRecords, setShowAllRecords] = useState(false);
  const [activeTab, setActiveTab] = useState<"overview" | "proof" | "records">("overview");
  const activity = useRead<AnalysisActivity>(
    `/analyses/${analysisId}/activity`,
    polling ? 2000 : 0,
  );
  const { run: retryRun, busy: retryBusy, error: retryError } = useTask();

  useEffect(() => {
    if (!activity.data) return;
    setPolling(
      ACTIVE_STATES.has(activity.data.brief) ||
        ACTIVE_STATES.has(activity.data.relevance),
    );
  }, [activity.data]);

  const retrySuggestions = (skills: string[]) =>
    retryRun(async () => {
      const current = detail.data;
      if (!current) return;
      await api(`/collection/batches/${current.batch_id}/suggestions`, {
        revision: current.batch_revision,
        skills,
      });
      activity.refresh();
    });

  const relevance = activity.data?.relevance ?? "";
  const relevanceCounts = activity.data?.counts ?? {};
  const relevanceSkills =
    activity.data?.skills && activity.data.skills.length > 0
      ? activity.data.skills
      : Object.keys(relevanceCounts);
  const relevanceActive = ACTIVE_STATES.has(relevance);
  const relevanceReady =
    relevance === "ready" ||
    relevance === "partial" ||
    Object.keys(relevanceCounts).length > 0;
  const briefState = activity.data?.brief ?? "";
  const briefPreparing = ACTIVE_STATES.has(briefState);

  const paths = useMemo(() => {
    if (!report)
      return {
        claims: new Map<number, PathStep[][]>(),
        skills: new Map<string, PathStep[][]>(),
      };
    const claims = new Map<number, PathStep[][]>();
    report.claims.forEach((claim, index) =>
      claims.set(index, claimPaths(report, claim, detail.data?.events ?? [])),
    );
    const skills = new Map<string, PathStep[][]>();
    for (const [skill, info] of Object.entries(report.skills)) {
      skills.set(
        skill,
        skillPaths(report, skill, info, detail.data?.events ?? []),
      );
    }
    return { claims, skills };
  }, [report, detail.data]);

  const events = detail.data?.events ?? [];
  const records = report?.manifest.counts.observations ?? events.length;
  const demonstrated = report ? Object.entries(report.skills) : [];
  const sources = [...new Set(events.map((event) => event.source))];
  const independentUnits =
    demonstrated.reduce(
      (total, [, info]) => total + info.independent_count,
      0,
    ) || (report?.units.length ?? 0);
  const visibleEvents = showAllRecords
    ? events
    : events.slice(0, RECORD_PREVIEW);

  const findingsByPlatform = useMemo(() => {
    const groups = new Map<string, FindingInfo[]>();
    for (const f of report?.findings ?? []) {
      const area = findingArea(f.code);
      const list = groups.get(area) ?? [];
      list.push(f);
      groups.set(area, list);
    }
    return [...groups.entries()];
  }, [report]);

  return (
    <div className={styles.evRoot}>
      <header className={styles.evHead}>
        <div>
          <h2>Proof-of-Work Analysis</h2>
        </div>
        <div className={styles.evActions}>
          <button className="button secondary" onClick={onBack}>
            <ArrowLeft aria-hidden="true" />
            Back to history
          </button>
          {report ? (
            <button className="button" onClick={onShare}>
              <Share2 aria-hidden="true" />
              Choose skills to share
            </button>
          ) : null}
        </div>
      </header>

      {detail.error ? (
        <>
          <Notice error={detail.error} />
          <div className={styles.evActions}>
            <button className="button secondary" onClick={detail.refresh}>
              Retry
            </button>
          </div>
        </>
      ) : detail.data === undefined || !report ? (
        <Loading />
      ) : (
        <>
          <Scoreboard
            disposition={report.disposition}
            skills={demonstrated.map(([, info]) => ({
              level: info.level,
              independent_count: info.independent_count,
            }))}
            findings={report.findings}
            sources={sources.map(sourceName)}
            records={records}
            independentUnits={independentUnits}
          />

          <div className={styles.tabBar} role="tablist" aria-label="Analysis views">
            <button
              type="button"
              role="tab"
              aria-selected={activeTab === "overview"}
              className={`${styles.tabBtn} ${activeTab === "overview" ? styles.tabActive : ""}`}
              onClick={() => setActiveTab("overview")}
            >
              Executive overview
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={activeTab === "proof"}
              className={`${styles.tabBtn} ${activeTab === "proof" ? styles.tabActive : ""}`}
              onClick={() => setActiveTab("proof")}
            >
              Skills &amp; proof trails ({demonstrated.length})
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={activeTab === "records"}
              className={`${styles.tabBtn} ${activeTab === "records" ? styles.tabActive : ""}`}
              onClick={() => setActiveTab("records")}
            >
              Raw records &amp; checks ({records})
            </button>
            <span className={styles.tabMeta}>
              {time(detail.data.created)} · rev {detail.data.revision}
            </span>
          </div>

          {activeTab === "overview" ? (
            <div style={{ display: "flex", flexDirection: "column", gap: 20 }}>
              <ForensicFlags findings={report.findings} events={events} />

              <Brief
                key={`${analysisId}:${briefState}`}
                analysisId={analysisId}
                preparing={briefPreparing}
              />

              <EvidenceVisuals
                events={events}
                units={report.units}
                skills={demonstrated.map(([skill, info]) => ({
                  name: skillLabel(skill),
                  level: info.level,
                  independent_count: info.independent_count,
                }))}
                independentUnits={independentUnits}
              />
            </div>
          ) : null}

          {activeTab === "proof" ? (
            <>
              {demonstrated.length > 0 ? (
                <section aria-label="Verified skills">
                  <header className={styles.evHead}>
                    <div>
                      <h2>Verified skills &amp; proof trails</h2>
                      <p>
                        Demonstrated skills with their depth, independent
                        confirmation and the underlying proof chains.
                      </p>
                    </div>
                  </header>
                  <ul className={styles.skillGrid}>
                    {demonstrated.map(([skill, info]) => {
                      const trail = paths.skills.get(skill) ?? [];
                      return (
                        <li key={skill} className={styles.skillTile}>
                          <div className={styles.skillTop}>
                            <span className={styles.skillName}>
                              {skillLabel(skill)}
                            </span>
                            <span className={`${styles.verdict} ${styles.blue}`}>
                              Level {info.level} / 4
                            </span>
                            <Meter level={info.level} />
                          </div>
                          <p className={styles.skillUnits}>
                            {info.independent_count} independent work unit
                            {info.independent_count === 1 ? "" : "s"}
                          </p>
                          <p className={styles.claimReason}>{info.reason}</p>
                          {trail.length > 0 ? (
                            <details className={styles.fold}>
                              <summary className={styles.foldSummary}>
                                Inspect proof trail ({trail.length})
                              </summary>
                              {trail.map((steps) => (
                                <PathChain
                                  key={steps.map((step) => step.id).join(">")}
                                  steps={steps}
                                />
                              ))}
                            </details>
                          ) : null}
                        </li>
                      );
                    })}
                  </ul>
                </section>
              ) : (
                <section className="panel">
                  <h2>Verified skills</h2>
                  <p className={styles.sectionNote}>
                    No skill evidence was demonstrated by this collection. Missing
                    evidence is labelled unknown; it is never filled in.
                  </p>
                </section>
              )}

              {report.claims.length > 0 ? (
                <section aria-label="Claims">
                  <header className={styles.evHead}>
                    <div>
                      <h2>Claims</h2>
                      <p>
                        Each claim is shown as supported, contradicted, conflicting
                        or insufficient. A missing source never refutes a claim.
                      </p>
                    </div>
                  </header>
                  <ul className={styles.claimList}>
                    {report.claims.map((claim, index) => {
                      const trail = paths.claims.get(index) ?? [];
                      return (
                        <li
                          key={`${claim.predicate}-${index}`}
                          className={styles.claimCard}
                        >
                          <div className={styles.claimHead}>
                            <span className={styles.claimName}>
                              {PREDICATE_LABELS[claim.predicate] ??
                                label(claim.predicate)}
                            </span>
                            <span
                              className={`${styles.verdict} ${styles[verdictTone(claim.label)]}`}
                            >
                              {label(claim.label)}
                            </span>
                            {claim.review_required ? (
                              <span className={styles.ledgerTag}>
                                review needed
                              </span>
                            ) : null}
                          </div>
                          <p className={styles.claimReason}>{claim.reason}</p>
                          {claim.evidence_ids.length > 0 ? (
                            trail.length > 0 ? (
                              <details className={styles.fold}>
                                <summary className={styles.foldSummary}>
                                  Proof trail
                                </summary>
                                {trail.map((steps) => (
                                  <PathChain
                                    key={steps.map((step) => step.id).join(">")}
                                    steps={steps}
                                  />
                                ))}
                              </details>
                            ) : null
                          ) : (
                            <p className={styles.pathEmpty}>
                              No collected record matched this claim.
                            </p>
                          )}
                        </li>
                      );
                    })}
                  </ul>
                </section>
              ) : null}
            </>
          ) : null}

          {activeTab === "records" ? (
            <>
              {report.gaps.length > 0 ? (
                <section aria-label="Gaps">
                  <header className={styles.evHead}>
                    <div>
                      <h2>Gaps</h2>
                      <p>What the sources could not provide for this collection.</p>
                    </div>
                  </header>
                  <ul className={styles.gapList}>
                    {report.gaps.map((gap, index) => (
                      <li key={`${gap.code}-${index}`} className={styles.gapItem}>
                        <span className={styles.gapCode}>{gapLabel(gap.code)}</span>{" "}
                        — {gap.reason}
                      </li>
                    ))}
                  </ul>
                </section>
              ) : null}

              <section aria-label="Relevance suggestions">
            <header className={styles.evHead}>
              <div>
                <h2>Relevance suggestions</h2>
                <p>
                  These checks compare collected observations to the tracked
                  skills. Suggestions are informational and never change
                  claims, skill depth, scores or verdicts.
                </p>
              </div>
            </header>
            <div className="panel">
              {activity.error ? (
                <Notice error={activity.error} />
              ) : activity.data === undefined ? (
                <Loading />
              ) : relevanceActive ? (
                <p className={styles.sectionNote} role="status">
                  The relevance check is in progress.
                </p>
              ) : relevanceReady ? (
                <>
                  <p className={styles.sectionNote} role="status">
                    {relevance === "partial"
                      ? "The relevance check finished with some observations left unresolved."
                      : "The relevance check is complete."}
                  </p>
                  <details className={styles.fold}>
                    <summary className={styles.foldSummary}>
                      Inspect relevance counts ({relevanceSkills.length})
                    </summary>
                    <ul className={styles.skillList}>
                      {relevanceSkills.map((entry) => {
                        const row = relevanceCounts[entry] ?? {};
                        return (
                          <li key={entry} className={styles.skillCard}>
                            <div className={styles.skillTop}>
                              <span className={styles.skillName}>
                                {skillLabel(entry)}
                              </span>
                            </div>
                            <div className={styles.suggestCounts}>
                              <span
                                className={`${styles.verdict} ${styles.green}`}
                              >
                                {row.related ?? 0} related
                              </span>
                              <span
                                className={`${styles.verdict} ${styles.red}`}
                              >
                                {row.unrelated ?? 0} unrelated
                              </span>
                              <span
                                className={`${styles.verdict} ${styles.blue}`}
                              >
                                {row.unknown ?? 0} unknown
                              </span>
                            </div>
                          </li>
                        );
                      })}
                    </ul>
                    <p className={styles.sectionNote}>
                      Suggestions are informational only. They never change
                      claims, skill levels, scores or verdicts.
                    </p>
                  </details>
                </>
              ) : relevance === "unresolved" ? (
                <div className={styles.suggestResult} role="status">
                  <p className={styles.warnNote}>
                    No suggestion was saved, and the evidence is unchanged.
                  </p>
                  {retryError ? <Notice error={retryError} /> : null}
                  <div>
                    <button
                      className="button secondary"
                      disabled={retryBusy}
                      onClick={() => retrySuggestions(relevanceSkills)}
                    >
                      {retryBusy ? "Checking…" : "Retry relevance check"}
                    </button>
                  </div>
                </div>
              ) : relevance === "disabled" ? (
                <p className={styles.sectionNote} role="status">
                  Relevance checks are not configured in this environment.
                  Nothing was sent to a model and no result was stored.
                </p>
              ) : relevance === "not_requested" ? (
                <div className={styles.suggestResult}>
                  <p className={styles.sectionNote}>
                    No relevance check was requested for this collection.
                  </p>
                  {retryError ? <Notice error={retryError} /> : null}
                  {detail.data.inference_allowed ? (
                    <div>
                      <button
                        className="button secondary"
                        disabled={retryBusy}
                        onClick={() => retrySuggestions([...DECISION_SKILLS])}
                      >
                        {retryBusy
                          ? "Checking…"
                          : "Check relevance for the tracked skills"}
                      </button>
                    </div>
                  ) : null}
                </div>
              ) : (
                <p className={styles.sectionNote}>
                  No relevance suggestion is available for this collection.
                </p>
              )}
            </div>
          </section>

          <section aria-label="Collected records">
            <header className={styles.evHead}>
              <div>
                <h2>Collected records</h2>
                <p>
                  The typed records this analysis used. Names, handles, paths
                  and raw text are never stored.
                </p>
              </div>
            </header>
            <details className={styles.fold}>
              <summary className={styles.foldSummary}>
                Inspect raw collected records ({events.length})
              </summary>
              <Ledger events={visibleEvents} />
              {events.length > RECORD_PREVIEW && !showAllRecords ? (
                <p className={styles.recordsNote}>
                  Showing the first {RECORD_PREVIEW} of {events.length} records.
                  <button
                    className="button secondary"
                    onClick={() => setShowAllRecords(true)}
                  >
                    Show all {events.length} records
                  </button>
                </p>
              ) : null}
            </details>
          </section>
            </>
          ) : null}
        </>
      )}
    </div>
  );
}

/* ---------------------------------- History ---------------------------------- */

function HistoryView({
  entries,
  error,
  reload,
  onCollect,
  onDetail,
  onShare,
  onWithdraw,
}: {
  entries?: HistoryEntry[];
  error?: string;
  reload: () => void;
  onCollect: () => void;
  onDetail: (analysisId: string) => void;
  onShare: (analysisId: string) => void;
  onWithdraw: (scopeId: string) => void;
}) {
  const [confirm, setConfirm] = useState<string | null>(null);

  return (
    <div className={styles.evRoot}>
      <header className={styles.evHead}>
        <div>
          <p className="eyebrow">Candidate evidence</p>
          <h2>Your collections</h2>
          <p>
            Everything you have collected, with what each source provided.
            Withdrawal deletes the collection and any shares issued from it.
          </p>
        </div>
        <div className={styles.evActions}>
          <button className="button" onClick={onCollect}>
            <Plus aria-hidden="true" />
            Add evidence
          </button>
        </div>
      </header>

      {error ? (
        <>
          <Notice error={error} />
          <div className={styles.evActions}>
            <button className="button secondary" onClick={reload}>
              Retry
            </button>
          </div>
        </>
      ) : entries === undefined ? (
        <Loading />
      ) : entries.length === 0 ? (
        <section className={`panel ${styles.empty}`}>
          <h2>No collections yet</h2>
          <p>
            Add evidence from a source you authorise. Claims you select are
            checked against what is collected.
          </p>
          <button className="button" onClick={onCollect}>
            <Plus aria-hidden="true" />
            Add evidence
          </button>
        </section>
      ) : (
        <ul className={styles.histList}>
          {entries.map((entry) => {
            const records = entry.progress.reduce(
              (sum, row) => sum + row.count,
              0,
            );
            const gaps = [
              ...new Set(entry.progress.flatMap((row) => row.gaps)),
            ];
            return (
              <li key={entry.batch_id} className={styles.histCard}>
                <div className={styles.histHead}>
                  <span className={styles.histTitle}>
                    Collection {date(entry.created)}
                  </span>
                  <Status value={entry.status} />
                  {entry.disposition ? (
                    <Status value={entry.disposition} />
                  ) : null}
                  <span className={styles.histMeta}>
                    {entry.progress.length} source
                    {entry.progress.length === 1 ? "" : "s"} · {records} records
                  </span>
                  <span className={styles.histMeta}>
                    collected until {date(entry.expires)}
                  </span>
                </div>
                <div className={styles.histStats}>
                  {entry.skills.map((skill) => (
                    <span
                      key={skill}
                      className={`${styles.chip} ${styles.skill}`}
                    >
                      {skillLabel(skill)}
                    </span>
                  ))}
                  {gaps.map((gap) => (
                    <span key={gap} className={styles.chip}>
                      {gapLabel(gap)}
                    </span>
                  ))}
                </div>
                <div className={styles.histActions}>
                  {entry.analysis_id ? (
                    <>
                      <button
                        className="button secondary"
                        onClick={() => onDetail(entry.analysis_id!)}
                      >
                        <FileSearch aria-hidden="true" />
                        View evidence
                      </button>
                      <button
                        className="button"
                        onClick={() => onShare(entry.analysis_id!)}
                      >
                        <Share2 aria-hidden="true" />
                        Choose skills to share
                      </button>
                    </>
                  ) : (
                    <span className={styles.sectionNote}>
                      No analysis yet — collection has not finished.
                    </span>
                  )}
                  <button
                    className="button secondary"
                    style={{ marginLeft: "auto" }}
                    onClick={() => setConfirm(entry.scope_id)}
                  >
                    <Trash2 aria-hidden="true" />
                    Withdraw collection
                  </button>
                </div>
              </li>
            );
          })}
        </ul>
      )}

      {confirm ? (
        <Dialog title="Withdraw collection?" close={() => setConfirm(null)}>
          <p>
            This deletes every record collected for this scope and any shares
            issued from it. Recipients who already saw a share keep their copy.
            This cannot be undone.
          </p>
          <div className={styles.evActions}>
            <button
              className="button"
              onClick={() => {
                const scopeId = confirm;
                setConfirm(null);
                onWithdraw(scopeId);
              }}
            >
              <Trash2 aria-hidden="true" />
              Withdraw and delete
            </button>
            <button className="secondary" onClick={() => setConfirm(null)}>
              Cancel
            </button>
          </div>
        </Dialog>
      ) : null}
    </div>
  );
}

/* ---------------------------------- Root ---------------------------------- */

export default function Evidence({
  user,
  onSelect,
  refresh,
}: {
  user: User;
  onSelect: (analysisId: string | null) => void;
  refresh: () => void;
}) {
  const [view, setView] = useState<View>({ name: "history" });
  const history = useRead<HistoryEntry[]>("/analyses");
  const {
    run: withdrawRun,
    busy: withdrawBusy,
    error: withdrawError,
  } = useTask();

  const withdraw = (scopeId: string) =>
    withdrawRun(async () => {
      await api(`/collection/scopes/${scopeId}`, {}, "DELETE");
      onSelect(null);
      refresh();
      history.refresh();
    });

  if (view.name === "collect") {
    return (
      <CollectView
        user={user}
        onBack={() => setView({ name: "history" })}
        onStarted={(batchId) => setView({ name: "progress", batchId })}
      />
    );
  }

  if (view.name === "progress") {
    return (
      <ProgressView
        batchId={view.batchId}
        onBack={() => setView({ name: "history" })}
        onDone={(analysisId) => {
          history.refresh();
          refresh();
          setView(
            analysisId ? { name: "detail", analysisId } : { name: "history" },
          );
        }}
      />
    );
  }

  if (view.name === "detail") {
    return (
      <DetailView
        analysisId={view.analysisId}
        onBack={() => setView({ name: "history" })}
        onShare={() => onSelect(view.analysisId)}
      />
    );
  }

  return (
    <>
      <HistoryView
        entries={history.data}
        error={history.error}
        reload={history.refresh}
        onCollect={() => setView({ name: "collect" })}
        onDetail={(analysisId) => setView({ name: "detail", analysisId })}
        onShare={onSelect}
        onWithdraw={withdraw}
      />
      {withdrawError ? <Notice error={withdrawError} /> : null}
      <span className={styles.srOnly} aria-live="polite">
        {withdrawBusy ? "Withdrawing collection…" : ""}
      </span>
    </>
  );
}
