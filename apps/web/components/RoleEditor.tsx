"use client";

import { useMemo, useRef, useState } from "react";
import {
  Check,
  CircleAlert,
  FileText,
  ListChecks,
  Loader2,
  Lock,
  LockOpen,
  Plus,
  RefreshCw,
  Search,
  SlidersHorizontal,
  Sparkles,
  Trash2,
} from "lucide-react";
import { api } from "../lib/api";
import styles from "./editor.module.css";

export type Requirement = {
  skill: string;
  target: number;
  weight: number;
  required: boolean;
  locked: boolean;
};

export type RoleEditorProps = {
  onPublish: (role: {
    title: string;
    requirements: Requirement[];
    cutoff: number | null;
  }) => Promise<void>;
  onExtract: (jd: string) => Promise<Requirement[]>;
};

type RowDraft = {
  skill: string;
  target: number;
  weight: string;
  required: boolean;
  locked: boolean;
};

type ExtractState = {
  status: "idle" | "loading" | "ready" | "error";
  message: string;
};

type PrioritySource = "model" | "disabled" | "unresolved";

type PriorityItem = {
  skill: string;
  priority: number | null;
};

type PriorityState =
  | { status: "idle" }
  | { status: "loading" }
  | { status: "error" }
  | {
      status: "ready";
      source: PrioritySource;
      items: PriorityItem[];
    };

type PriorityResponse = {
  inference: PrioritySource;
  priorities: Array<number | null>;
};

type WeightRow = {
  skill: string;
  priority: number;
  weight: number;
  locked: boolean;
  reason: string;
};

type WeightSuggestionState =
  | { status: "idle" }
  | { status: "loading" }
  | { status: "error" }
  | {
      status: "ready";
      jd: string;
      signature: string;
      rowSignature: string;
      rows: WeightRow[];
      current: Array<{ skill: string; current: number | null }>;
    }
  | {
      status: "stuck";
      jd: string;
      signature: string;
      rowSignature: string;
      unresolved: string[];
    }
  | {
      status: "invalid";
      jd: string;
      signature: string;
      rowSignature: string;
      error: string;
    };

const PRIORITY_OPTIONS: ReadonlyArray<{ value: number; label: string }> = [
  { value: 5, label: "Core" },
  { value: 3, label: "Important" },
  { value: 1, label: "Supporting" },
];

const CANONICAL_ORDER: readonly string[] = [
  "debugging",
  "automated_testing",
  "backend_delivery",
  "caching",
  "sql",
  "algorithms",
  "ml_experimentation",
  "reproducibility",
  "collaboration",
  "release_engineering",
];

const CANONICAL_SKILLS: ReadonlyArray<{ id: string; label: string }> = [
  { id: "debugging", label: "Debugging" },
  { id: "automated_testing", label: "Automated testing" },
  { id: "backend_delivery", label: "Backend delivery" },
  { id: "caching", label: "Caching" },
  { id: "sql", label: "SQL" },
  { id: "algorithms", label: "Algorithms" },
  { id: "ml_experimentation", label: "ML experimentation" },
  { id: "reproducibility", label: "Reproducibility" },
  { id: "collaboration", label: "Collaboration" },
  { id: "release_engineering", label: "Release engineering" },
];

const SKILL_LABELS: Record<string, string> = Object.fromEntries(
  CANONICAL_SKILLS.map((s) => [s.id, s.label]),
);

const TARGET_LEVELS = [1, 2, 3, 4];

function skillIndex(skill: string): number {
  const i = CANONICAL_ORDER.indexOf(skill);
  return i === -1 ? Number.MAX_SAFE_INTEGER : i;
}

function labelFor(skill: string): string {
  return SKILL_LABELS[skill] ?? skill;
}

function parseWeight(raw: string): number | null {
  const trimmed = raw.trim();
  if (!/^\d{1,3}$/.test(trimmed)) return null;
  const n = Number(trimmed);
  return n >= 1 && n <= 100 ? n : null;
}

function parseCutoff(raw: string): number | null {
  const trimmed = raw.trim();
  if (!/^\d{1,3}$/.test(trimmed)) return null;
  const n = Number(trimmed);
  return n >= 0 && n <= 100 ? n : null;
}

function priorityLabel(priority: number | null): string {
  if (priority === 5) return "Core";
  if (priority === 3) return "Important";
  if (priority === 1) return "Supporting";
  return "Unclear";
}

function prioritySourceLabel(source: PrioritySource): string {
  if (source === "model")
    return "Jev via OpenRouter labeled each skill from standardized cues only. Review or change any label below.";
  if (source === "disabled")
    return "Inference is off. Cue-based labels from necessity, frequency and proficiency are shown for review.";
  return "The model was unavailable. Cue-based labels from necessity, frequency and proficiency are shown for review.";
}

function weightSourceLabel(source: PrioritySource): string {
  if (source === "model")
    return "Priorities labeled by Jev via OpenRouter from standardized cues only.";
  if (source === "disabled") return "Cue-based priorities — inference is off.";
  return "Cue-based priorities — the model was unavailable.";
}

function isPriorityResponse(value: unknown): value is PriorityResponse {
  if (typeof value !== "object" || value === null) return false;
  const record = value as { inference?: unknown; priorities?: unknown };
  if (
    record.inference !== "model" &&
    record.inference !== "disabled" &&
    record.inference !== "unresolved"
  ) {
    return false;
  }
  return (
    Array.isArray(record.priorities) &&
    record.priorities.every(
      (item) => item === null || item === 5 || item === 3 || item === 1,
    )
  );
}

type WeightResponse =
  | { state: "ready"; rows: WeightRow[] }
  | { state: "stuck"; rows: null; unresolved: string[] }
  | { state: "invalid"; rows: null; error: string };

function isWeightRow(value: unknown): value is WeightRow {
  if (typeof value !== "object" || value === null) return false;
  const row = value as Partial<WeightRow>;
  return (
    typeof row.skill === "string" &&
    (row.priority === 5 || row.priority === 3 || row.priority === 1) &&
    typeof row.weight === "number" &&
    Number.isInteger(row.weight) &&
    row.weight >= 1 &&
    row.weight <= 100 &&
    typeof row.locked === "boolean" &&
    typeof row.reason === "string"
  );
}

function isWeightResponse(value: unknown): value is WeightResponse {
  if (typeof value !== "object" || value === null) return false;
  const record = value as Record<string, unknown>;
  if (record.state === "ready") {
    return Array.isArray(record.rows) && record.rows.every(isWeightRow);
  }
  if (record.state === "stuck") {
    return (
      Array.isArray(record.unresolved) &&
      record.unresolved.every((skill) => typeof skill === "string")
    );
  }
  if (record.state === "invalid") {
    return typeof record.error === "string";
  }
  return false;
}

function formatSignature(
  items: Array<{ skill: string; priority: number | null }>,
) {
  return items.map((item) => `${item.skill}:${item.priority ?? "?"}`).join("|");
}

function rowSnapshot(rows: RowDraft[]): string {
  return rows
    .map(
      (row) =>
        `${row.skill}:${parseWeight(row.weight) ?? "?"}:${row.locked ? 1 : 0}`,
    )
    .join("|");
}

function rebalanceRows(rows: RowDraft[]): RowDraft[] {
  const parsed = rows.map((r) => parseWeight(r.weight));
  const unlocked = rows
    .map((r, i) => (r.locked ? -1 : i))
    .filter((i) => i >= 0);
  const n = unlocked.length;
  const lockedSum = rows.reduce(
    (s, r, i) => s + (r.locked ? (parsed[i] ?? 0) : 0),
    0,
  );
  const available = 100 - lockedSum;
  if (n === 0) return rows;
  if (available < n || unlocked.some((i) => parsed[i] === null)) return rows;
  const currentTotal = parsed.reduce<number>((s, w) => s + (w ?? 0), 0);
  if (currentTotal === 100) return rows;
  const weightSum = unlocked.reduce((s, i) => s + (parsed[i] ?? 0), 0);
  const remaining = available - n;
  const alloc = unlocked.map((i) => {
    const share =
      weightSum === 0 ? 0 : (remaining * (parsed[i] ?? 0)) / weightSum;
    return { i, get: 1 + Math.floor(share), frac: share - Math.floor(share) };
  });
  let leftover = available - alloc.reduce((s, a) => s + a.get, 0);
  alloc.sort(
    (a, b) =>
      b.frac - a.frac ||
      skillIndex(rows[a.i].skill) - skillIndex(rows[b.i].skill),
  );
  for (const a of alloc) {
    if (leftover <= 0) break;
    a.get += 1;
    leftover -= 1;
  }
  const next = rows.map((r) => ({ ...r }));
  for (const a of alloc) next[a.i] = { ...next[a.i], weight: String(a.get) };
  return next;
}

export default function RoleEditor({ onPublish, onExtract }: RoleEditorProps) {
  const [mode, setMode] = useState<"jd" | "manual">("jd");
  const [title, setTitle] = useState("");
  const [jd, setJd] = useState("");
  const [rows, setRows] = useState<RowDraft[]>([]);
  const [cutoff, setCutoff] = useState("");
  const [skillFilter, setSkillFilter] = useState("");
  const [extract, setExtract] = useState<ExtractState>({
    status: "idle",
    message: "",
  });
  const [publishing, setPublishing] = useState(false);
  const [publishError, setPublishError] = useState<string | null>(null);
  const [published, setPublished] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [priority, setPriority] = useState<PriorityState>({ status: "idle" });
  const [resolvedPriorities, setResolvedPriorities] = useState<
    Record<string, number>
  >({});
  const [weightSuggestion, setWeightSuggestion] =
    useState<WeightSuggestionState>({ status: "idle" });
  const [extractedSkills, setExtractedSkills] = useState<string[]>([]);
  const extractRequest = useRef(0);
  const priorityRequest = useRef(0);
  const weightRequest = useRef(0);

  const priorityBySkill = useMemo(() => {
    if (priority.status !== "ready") return null;
    return new Map(priority.items.map((item) => [item.skill, item.priority]));
  }, [priority]);

  const resolvedPriorityList = useMemo(
    () =>
      rows.map((row) => ({
        skill: row.skill,
        priority:
          resolvedPriorities[row.skill] ??
          priorityBySkill?.get(row.skill) ??
          null,
      })),
    [rows, resolvedPriorities, priorityBySkill],
  );

  const rowSignature = useMemo(() => rowSnapshot(rows), [rows]);

  const missingPriorities = useMemo(
    () =>
      rows
        .map((row, i) => ({
          skill: row.skill,
          priority: resolvedPriorityList[i].priority,
        }))
        .filter((item) => item.priority === null)
        .map((item) => item.skill),
    [rows, resolvedPriorityList],
  );

  const suggestion = useMemo(() => {
    const snapshot = weightSuggestion;
    if (
      snapshot.status === "idle" ||
      snapshot.status === "loading" ||
      snapshot.status === "error"
    ) {
      return { state: snapshot.status as "idle" | "loading" | "error" };
    }
    if (
      snapshot.jd !== jd ||
      snapshot.signature !== formatSignature(resolvedPriorityList) ||
      snapshot.rowSignature !== rowSignature
    ) {
      return { state: "stale" as const };
    }
    if (snapshot.status === "stuck") {
      return { state: "stuck" as const, unresolved: snapshot.unresolved };
    }
    if (snapshot.status === "invalid") {
      return { state: "invalid" as const, error: snapshot.error };
    }
    return {
      state: "ready" as const,
      rows: snapshot.rows,
      current: snapshot.current,
    };
  }, [weightSuggestion, jd, resolvedPriorityList, rowSignature]);

  const validation = useMemo(() => {
    const problems: Array<{ id: string; text: string }> = [];
    const rowProblems: Record<number, string> = {};
    if (!title.trim()) {
      problems.push({ id: "title", text: "Give the role a title." });
    }
    if (rows.length === 0) {
      problems.push({ id: "skills", text: "Add at least one skill." });
    }
    const seen = new Set<string>();
    let allValid = true;
    let total = 0;
    rows.forEach((r, i) => {
      if (seen.has(r.skill)) {
        problems.push({
          id: `dup-${r.skill}`,
          text: `${labelFor(r.skill)} appears more than once.`,
        });
      }
      seen.add(r.skill);
      const w = parseWeight(r.weight);
      if (w === null) {
        rowProblems[i] = "Whole number from 1 to 100.";
        allValid = false;
      } else {
        total += w;
      }
    });
    const lockedSum = rows.reduce(
      (s, r) => s + (r.locked ? (parseWeight(r.weight) ?? 0) : 0),
      0,
    );
    const available = 100 - lockedSum;
    const unlockedCount = rows.filter((r) => !r.locked).length;
    if (rows.length > 0 && allValid) {
      if (total !== 100) {
        problems.push({
          id: "total",
          text:
            total < 100
              ? `${100 - total} points unallocated. Rebalance or edit weights to total exactly 100.`
              : `${total - 100} points over 100. Lower some weights.`,
        });
      }
      if (available < unlockedCount) {
        problems.push({
          id: "locked",
          text: `Locked rows keep ${lockedSum} points. Unlock rows or lower locked weights so every remaining skill can keep at least 1 point.`,
        });
      }
    }
    if (cutoff.trim() !== "") {
      if (parseCutoff(cutoff) === null) {
        problems.push({
          id: "cutoff",
          text: "Cutoff must be a whole number from 0 to 100.",
        });
      }
    }
    return {
      problems,
      rowProblems,
      total: allValid ? total : null,
      available,
      unlockedCount,
    };
  }, [rows, title, cutoff]);

  const canPublish =
    !publishing &&
    validation.problems.length === 0 &&
    Object.keys(validation.rowProblems).length === 0;

  const canRebalance =
    rows.length > 0 &&
    validation.total !== null &&
    validation.total !== 100 &&
    validation.available >= validation.unlockedCount;

  const clearPriorities = () => {
    priorityRequest.current += 1;
    setPriority({ status: "idle" });
    setResolvedPriorities({});
    setExtractedSkills([]);
  };

  const clearWeightSuggestion = () => {
    weightRequest.current += 1;
    setWeightSuggestion({ status: "idle" });
  };

  const requestWeights = async (
    jdValue: string,
    currentRows: RowDraft[],
    decisions: Array<{ skill: string; priority: number | null }>,
  ) => {
    const request = ++weightRequest.current;
    const signature = formatSignature(decisions);
    const snapshot = rowSnapshot(currentRows);
    setWeightSuggestion({ status: "loading" });
    try {
      const response = await api<unknown>("/roles/weights", {
        jd: jdValue,
        // Every row sends an explicit decision so the server never re-runs inference.
        rows: currentRows.map((row, index) => ({
          skill: row.skill,
          priority: decisions[index].priority,
          locked: row.locked,
          current: parseWeight(row.weight),
        })),
      });
      if (weightRequest.current !== request) return;
      if (!isWeightResponse(response)) {
        setWeightSuggestion({ status: "error" });
        return;
      }
      if (response.state === "stuck") {
        setWeightSuggestion({
          status: "stuck",
          jd: jdValue,
          signature,
          rowSignature: snapshot,
          unresolved: response.unresolved,
        });
        return;
      }
      if (response.state === "invalid") {
        setWeightSuggestion({
          status: "invalid",
          jd: jdValue,
          signature,
          rowSignature: snapshot,
          error: response.error,
        });
        return;
      }
      setWeightSuggestion({
        status: "ready",
        jd: jdValue,
        signature,
        rowSignature: snapshot,
        rows: response.rows,
        current: currentRows.map((row) => ({
          skill: row.skill,
          current: parseWeight(row.weight),
        })),
      });
    } catch {
      if (weightRequest.current === request) {
        setWeightSuggestion({ status: "error" });
      }
    }
  };

  const requestPriorities = async (
    jdValue: string,
    currentRows: RowDraft[],
    skills: string[],
  ) => {
    const request = ++priorityRequest.current;
    clearWeightSuggestion();
    setPriority({ status: "loading" });
    try {
      const response = await api<unknown>("/roles/priorities", { jd: jdValue });
      if (priorityRequest.current !== request) return;
      if (
        !isPriorityResponse(response) ||
        response.priorities.length !== skills.length
      ) {
        setPriority({ status: "error" });
        return;
      }
      const items = skills.map((skill, i) => ({
        skill,
        priority: response.priorities[i],
      }));
      const suggested = new Map(
        items.map((item) => [item.skill, item.priority]),
      );
      const keep = new Set(currentRows.map((row) => row.skill));
      const overrides = Object.fromEntries(
        Object.entries(resolvedPriorities).filter(([skill]) => keep.has(skill)),
      );
      setResolvedPriorities(overrides);
      setPriority({
        status: "ready",
        source: response.inference,
        items,
      });
      const decisions = currentRows.map((row) => ({
        skill: row.skill,
        priority: overrides[row.skill] ?? suggested.get(row.skill) ?? null,
      }));
      if (decisions.every((decision) => decision.priority !== null)) {
        await requestWeights(jdValue, currentRows, decisions);
      }
    } catch {
      if (priorityRequest.current === request) {
        setPriority({ status: "error" });
      }
    }
  };

  const handleBuild = async () => {
    const text = jd.trim();
    if (!text) {
      setExtract({
        status: "error",
        message: "Paste a job description first.",
      });
      return;
    }
    const request = ++extractRequest.current;
    priorityRequest.current += 1;
    setPriority({ status: "idle" });
    clearWeightSuggestion();
    setExtract({
      status: "loading",
      message: "Reading the description…",
    });
    setPublishError(null);
    setPublished(false);
    setNotice(null);
    try {
      const proposed = await onExtract(jd);
      if (extractRequest.current !== request) return;
      const locked = rows.filter((r) => r.locked);
      const lockedSkills = new Set(locked.map((r) => r.skill));
      const seen = new Set(lockedSkills);
      const incoming: RowDraft[] = [];
      for (const p of proposed) {
        if (!CANONICAL_ORDER.includes(p.skill) || seen.has(p.skill)) continue;
        seen.add(p.skill);
        incoming.push({
          skill: p.skill,
          target:
            Number.isInteger(p.target) && p.target >= 1 && p.target <= 4
              ? p.target
              : 2,
          weight: String(
            Number.isInteger(p.weight) && p.weight >= 1 && p.weight <= 100
              ? p.weight
              : 1,
          ),
          required: p.required === true,
          locked: false,
        });
      }
      if (incoming.length === 0) {
        setExtractedSkills([]);
        setExtract({
          status: "ready",
          message:
            "No new skills found in this description. Add them manually instead.",
        });
        return;
      }
      const nextRows = rebalanceRows([...locked, ...incoming]);
      setRows(nextRows);
      setExtractedSkills(incoming.map((p) => p.skill));
      setExtract({
        status: "ready",
        message:
          "Draft rubric built. Review the proposed weights, apply them, then publish.",
      });
      await requestPriorities(
        jd,
        nextRows,
        incoming.map((p) => p.skill),
      );
    } catch {
      if (extractRequest.current !== request) return;
      setExtract({
        status: "error",
        message:
          "The rubric couldn't be built from this description. Check the text and retry, or build it manually.",
      });
    }
  };

  const handleRetryPriorities = async () => {
    if (priority.status === "loading" || extractedSkills.length === 0) return;
    if (jd.trim() === "") return;
    await requestPriorities(jd, rows, extractedSkills);
  };

  const handlePreviewWeights = async () => {
    if (suggestion.state === "loading") return;
    if (rows.length === 0 || jd.trim() === "") return;
    if (missingPriorities.length > 0) return;
    await requestWeights(jd, rows, resolvedPriorityList);
  };

  const handleApplyWeights = () => {
    if (suggestion.state !== "ready") return;
    const weights = new Map(
      suggestion.rows.map((row) => [row.skill, row.weight]),
    );
    setRows((prev) =>
      prev.map((row) => {
        const weight = weights.get(row.skill);
        return weight === undefined || row.locked
          ? row
          : { ...row, weight: String(weight) };
      }),
    );
    setPublished(false);
    clearWeightSuggestion();
    setNotice(
      "Weight preview applied. Review the rubric and publish to freeze it.",
    );
  };

  const updateRow = (index: number, patch: Partial<RowDraft>) => {
    setRows((prev) =>
      prev.map((r, i) => (i === index ? { ...r, ...patch } : r)),
    );
    setPublished(false);
  };

  const addSkill = (id: string) => {
    setRows((prev) =>
      prev.some((r) => r.skill === id)
        ? prev
        : [
            ...prev,
            {
              skill: id,
              target: 2,
              weight: "1",
              required: false,
              locked: false,
            },
          ],
    );
    setPublished(false);
  };

  const removeSkill = (index: number) => {
    setRows((prev) =>
      prev[index]?.locked ? prev : prev.filter((_, i) => i !== index),
    );
    setPublished(false);
  };

  const handleRebalance = () => {
    if (!canRebalance) {
      setNotice(
        "Fix invalid weights first — every weight must be a whole number from 1 to 100.",
      );
      return;
    }
    setRows((prev) => rebalanceRows(prev));
    setNotice(null);
  };

  const choosePriority = (skill: string, value: number) => {
    setResolvedPriorities((prev) => ({ ...prev, [skill]: value }));
    setNotice(null);
  };

  const handlePublish = async () => {
    if (!canPublish) return;
    setPublishing(true);
    setPublishError(null);
    setPublished(false);
    const requirements: Requirement[] = rows.map((r) => ({
      skill: r.skill,
      target: r.target,
      weight: parseWeight(r.weight) as number,
      required: r.required,
      locked: r.locked,
    }));
    const cutoffValue =
      cutoff.trim() === "" ? null : (parseCutoff(cutoff) as number);
    try {
      await onPublish({
        title: title.trim(),
        requirements,
        cutoff: cutoffValue,
      });
      setPublished(true);
    } catch {
      setPublishError(
        "The role couldn't be published. Check your connection and try again.",
      );
    } finally {
      setPublishing(false);
    }
  };

  const filteredSkills = CANONICAL_SKILLS.filter((s) =>
    s.label.toLowerCase().includes(skillFilter.trim().toLowerCase()),
  );

  return (
    <section className={styles.reRoot} aria-labelledby="re-heading">
      <header className={styles.reHeader}>
        <div className={styles.reHeaderText}>
          <p className={styles.eyebrow}>New role</p>
          <h1 className={styles.reTitle} id="re-heading">
            Create role
          </h1>
          <p className={styles.reLead}>
            Define the skills this role is assessed against, then publish a
            fixed rubric. Weights must total exactly 100.
          </p>
        </div>
        <div
          className={styles.reSegmented}
          role="group"
          aria-label="How to build the rubric"
        >
          <button
            type="button"
            className={
              mode === "jd"
                ? `${styles.reSegBtn} ${styles.reSegBtnActive}`
                : styles.reSegBtn
            }
            aria-pressed={mode === "jd"}
            onClick={() => setMode("jd")}
          >
            From job description
          </button>
          <button
            type="button"
            className={
              mode === "manual"
                ? `${styles.reSegBtn} ${styles.reSegBtnActive}`
                : styles.reSegBtn
            }
            aria-pressed={mode === "manual"}
            onClick={() => setMode("manual")}
          >
            Manual
          </button>
        </div>
      </header>

      <div className={styles.reField}>
        <label className={styles.reLabel} htmlFor="re-title">
          Role title
        </label>
        <input
          id="re-title"
          className={styles.reInput}
          value={title}
          onChange={(e) => {
            setTitle(e.target.value);
            setPublished(false);
          }}
          placeholder="e.g. Full-stack engineer"
          autoComplete="off"
        />
        <p className={styles.reHint}>
          Private to your workspace. The title is never sent to any model.
        </p>
      </div>

      <div className={styles.reGrid}>
        <div className={styles.reSource}>
          <h2 className={styles.rePanelTitle}>
            {mode === "jd" ? (
              <>
                <FileText size={16} aria-hidden="true" /> Job description
              </>
            ) : (
              <>
                <ListChecks size={16} aria-hidden="true" /> Engineering
                dictionary
              </>
            )}
          </h2>
          {mode === "jd" ? (
            <>
              <label className={styles.reLabel} htmlFor="re-jd">
                Paste the job description
              </label>
              <textarea
                id="re-jd"
                className={styles.reTextarea}
                rows={11}
                value={jd}
                onChange={(e) => {
                  setJd(e.target.value);
                  setPublished(false);
                  extractRequest.current += 1;
                  clearPriorities();
                  clearWeightSuggestion();
                  if (extract.status !== "idle") {
                    setExtract({ status: "idle", message: "" });
                  }
                }}
                placeholder="Paste the full job description here. Only skill wording is used to propose the rubric."
              />
              <p className={styles.reAgentNote} id="re-build-note">
                <Sparkles size={14} aria-hidden="true" />
                <span>
                  <strong>Build rubric</strong> reads the description inside
                  Fieldmark, then asks Jev through OpenRouter to label each
                  skill’s importance and draft weights for review. Only
                  standardized skill, necessity, frequency and proficiency cues
                  are sent — never your job description text.
                </span>
              </p>
              <div className={styles.reSourceActions}>
                <button
                  type="button"
                  className={styles.rePrimary}
                  onClick={handleBuild}
                  disabled={extract.status === "loading" || jd.trim() === ""}
                  aria-describedby="re-build-note"
                >
                  {extract.status === "loading" ? (
                    <Loader2
                      size={16}
                      className={styles.spin}
                      aria-hidden="true"
                    />
                  ) : (
                    <Sparkles size={16} aria-hidden="true" />
                  )}
                  {extract.status === "loading" ? "Building…" : "Build rubric"}
                </button>
              </div>
              {extract.message !== "" && (
                <p
                  className={
                    extract.status === "error"
                      ? styles.reStatusError
                      : styles.reStatusOk
                  }
                  role="status"
                  aria-live="polite"
                >
                  {extract.status === "loading" ? (
                    <Loader2
                      size={14}
                      className={styles.spin}
                      aria-hidden="true"
                    />
                  ) : extract.status === "error" ? (
                    <CircleAlert size={14} aria-hidden="true" />
                  ) : (
                    <Check size={14} aria-hidden="true" />
                  )}
                  {extract.message}
                </p>
              )}
              <p className={styles.reHint}>
                Your draft stays editable. Locked rows keep their weight when
                you build again, and nothing is frozen until you publish.
              </p>
              {extract.status === "ready" && extractedSkills.length > 0 && (
                <div className={styles.rePriority}>
                  {priority.status === "loading" && (
                    <p
                      className={styles.rePriorityNote}
                      role="status"
                      aria-live="polite"
                    >
                      <Loader2
                        size={13}
                        className={styles.spin}
                        aria-hidden="true"
                      />
                      Assigning skill priorities…
                    </p>
                  )}
                  {priority.status === "error" && (
                    <>
                      <p className={styles.reStatusError} role="status">
                        <CircleAlert size={14} aria-hidden="true" /> Skill
                        priorities couldn’t be assigned. The draft is unchanged
                        and no weights were proposed.
                      </p>
                      <button
                        type="button"
                        className={styles.reSecondary}
                        onClick={handleRetryPriorities}
                      >
                        <RefreshCw size={15} aria-hidden="true" /> Retry
                        priorities
                      </button>
                    </>
                  )}
                  {priority.status === "ready" && (
                    <>
                      <p
                        className={styles.rePriorityNote}
                        role="status"
                        aria-live="polite"
                      >
                        <Sparkles size={13} aria-hidden="true" />
                        {prioritySourceLabel(priority.source)}
                      </p>
                      <div className={styles.rePriorityActions}>
                        <p className={styles.reHint}>
                          {missingPriorities.length > 0
                            ? `${missingPriorities
                                .map(labelFor)
                                .join(
                                  ", ",
                                )} ${missingPriorities.length === 1 ? "has" : "have"} no priority yet. Choose a label so weights can be proposed.`
                            : "All skills have a priority. Weights are only proposed; nothing changes until you apply."}
                        </p>
                        <button
                          type="button"
                          className={styles.reSecondary}
                          onClick={handlePreviewWeights}
                          disabled={
                            suggestion.state === "loading" ||
                            rows.length === 0 ||
                            missingPriorities.length > 0
                          }
                        >
                          {suggestion.state === "loading" ? (
                            <Loader2
                              size={15}
                              className={styles.spin}
                              aria-hidden="true"
                            />
                          ) : (
                            <SlidersHorizontal size={15} aria-hidden="true" />
                          )}
                          {suggestion.state === "loading"
                            ? "Previewing…"
                            : "Preview weights"}
                        </button>
                      </div>
                    </>
                  )}
                </div>
              )}
            </>
          ) : (
            <>
              <div className={styles.reSearch}>
                <Search
                  size={15}
                  className={styles.reSearchIcon}
                  aria-hidden="true"
                />
                <input
                  id="re-skill-search"
                  className={styles.reInput}
                  value={skillFilter}
                  onChange={(e) => setSkillFilter(e.target.value)}
                  placeholder="Search skills"
                  aria-label="Search skills"
                  autoComplete="off"
                />
              </div>
              <ul className={styles.reSkillList}>
                {filteredSkills.map((s) => {
                  const added = rows.some((r) => r.skill === s.id);
                  return (
                    <li key={s.id} className={styles.reSkillItem}>
                      <span className={styles.reSkillItemName}>{s.label}</span>
                      <button
                        type="button"
                        className={styles.reAddBtn}
                        onClick={() => addSkill(s.id)}
                        disabled={added}
                        aria-label={
                          added ? `${s.label} already added` : `Add ${s.label}`
                        }
                      >
                        <Plus size={15} aria-hidden="true" />
                        {added ? "Added" : "Add"}
                      </button>
                    </li>
                  );
                })}
              </ul>
              {filteredSkills.length === 0 && (
                <p className={styles.reHint}>
                  No skills match “{skillFilter.trim()}”.
                </p>
              )}
            </>
          )}
        </div>

        <div className={styles.reRubric}>
          <div className={styles.reRubricHead}>
            <h2 className={styles.rePanelTitle}>Skill rubric</h2>
            <p className={styles.reHint}>
              Weights are percentages and must total 100. Locked rows keep their
              weight when the rubric is rebalanced or rebuilt.
            </p>
          </div>

          {rows.length === 0 ? (
            <p className={styles.reEmpty}>
              No skills yet.{" "}
              {mode === "jd"
                ? "Build a rubric from a job description, or switch to Manual to add skills yourself."
                : "Add skills from the engineering dictionary."}
            </p>
          ) : (
            <>
              <div className={styles.reColHeads} aria-hidden="true">
                <span />
                <span>Target</span>
                <span>Weight</span>
                <span />
                <span />
                <span />
              </div>
              <ul className={styles.reRows}>
                {rows.map((row, i) => {
                  const label = labelFor(row.skill);
                  const weightError = validation.rowProblems[i];
                  const hasSuggestion = priority.status === "ready";
                  const chosenPriority = resolvedPriorityList[i].priority;
                  return (
                    <li key={row.skill} className={styles.reRow}>
                      <div className={styles.reRowSkill}>
                        <span className={styles.reSkillLabel}>{label}</span>
                        {row.locked && (
                          <span className={styles.reLockBadge}>
                            <Lock size={11} aria-hidden="true" /> Locked
                          </span>
                        )}
                      </div>
                      <label className={styles.reCell}>
                        <span className={styles.reCellLabel}>Target</span>
                        <select
                          className={styles.reSelect}
                          value={row.target}
                          onChange={(e) =>
                            updateRow(i, { target: Number(e.target.value) })
                          }
                          aria-label={`Target level for ${label}`}
                        >
                          {TARGET_LEVELS.map((l) => (
                            <option key={l} value={l}>
                              Level {l}
                            </option>
                          ))}
                        </select>
                      </label>
                      <label className={styles.reCell}>
                        <span className={styles.reCellLabel}>Weight</span>
                        <span className={styles.reWeightWrap}>
                          <input
                            type="number"
                            min={1}
                            max={100}
                            step={1}
                            inputMode="numeric"
                            className={styles.reNumber}
                            value={row.weight}
                            onChange={(e) =>
                              updateRow(i, { weight: e.target.value })
                            }
                            aria-label={`Weight percent for ${label}`}
                            aria-invalid={weightError !== undefined}
                            aria-describedby={
                              weightError !== undefined
                                ? `re-weight-error-${i}`
                                : undefined
                            }
                          />
                          <span className={styles.rePct} aria-hidden="true">
                            %
                          </span>
                        </span>
                      </label>
                      <label className={styles.reCheckWrap}>
                        <input
                          type="checkbox"
                          className={styles.reCheckbox}
                          checked={row.required}
                          onChange={(e) =>
                            updateRow(i, { required: e.target.checked })
                          }
                        />
                        <span>Required</span>
                      </label>
                      <button
                        type="button"
                        className={styles.reIconBtn}
                        aria-pressed={row.locked}
                        onClick={() => updateRow(i, { locked: !row.locked })}
                        aria-label={
                          row.locked
                            ? `Unlock ${label} weight`
                            : `Lock ${label} weight`
                        }
                        title="Keep this weight when rebalancing or rebuilding"
                      >
                        {row.locked ? (
                          <Lock size={15} aria-hidden="true" />
                        ) : (
                          <LockOpen size={15} aria-hidden="true" />
                        )}
                        <span className={styles.reIconText}>
                          {row.locked ? "Locked" : "Lock"}
                        </span>
                      </button>
                      <button
                        type="button"
                        className={styles.reIconBtn}
                        onClick={() => removeSkill(i)}
                        disabled={row.locked}
                        aria-label={`Remove ${label}`}
                        title={
                          row.locked
                            ? "Unlock this row to remove it"
                            : `Remove ${label}`
                        }
                      >
                        <Trash2 size={15} aria-hidden="true" />
                        <span className={styles.reIconText}>Remove</span>
                      </button>
                      {hasSuggestion && (
                        <div className={styles.rePriorityGroup}>
                          <span className={styles.rePriorityTag}>
                            Priority
                          </span>
                          {chosenPriority === null && (
                            <span
                              className={styles.rePriorityChip}
                              data-priority="unclear"
                            >
                              Unclear: choose one
                            </span>
                          )}
                          {PRIORITY_OPTIONS.map((option) => (
                            <button
                              key={option.value}
                              type="button"
                              className={styles.rePriorityOption}
                              data-priority={option.value}
                              aria-pressed={chosenPriority === option.value}
                              aria-label={`Set ${label} priority to ${option.label}`}
                              onClick={() =>
                                choosePriority(row.skill, option.value)
                              }
                            >
                              {option.label}
                            </button>
                          ))}
                        </div>
                      )}
                      {weightError !== undefined && (
                        <p
                          id={`re-weight-error-${i}`}
                          className={styles.reRowError}
                          role="alert"
                        >
                          {weightError}
                        </p>
                      )}
                    </li>
                  );
                })}
              </ul>
              {suggestion.state === "loading" && (
                <p className={styles.reHint} role="status" aria-live="polite">
                  <Loader2
                    size={14}
                    className={styles.spin}
                    aria-hidden="true"
                  />{" "}
                  Building weight draft…
                </p>
              )}
              {suggestion.state === "error" && (
                <div className={styles.rePreview} role="status">
                  <p className={styles.reStatusError}>
                    <CircleAlert size={14} aria-hidden="true" /> Weight preview
                    is unavailable right now. Your weights are unchanged.
                  </p>
                  <button
                    type="button"
                    className={styles.reSecondary}
                    onClick={handlePreviewWeights}
                    disabled={missingPriorities.length > 0}
                  >
                    <RefreshCw size={15} aria-hidden="true" /> Retry preview
                  </button>
                </div>
              )}
              {suggestion.state === "stuck" && (
                <div className={styles.rePreview} role="status">
                  <p className={styles.rePreviewTitle}>
                    <CircleAlert size={14} aria-hidden="true" /> Choose a
                    priority to preview weights
                  </p>
                  <p className={styles.reHint}>
                    Still unclear:{" "}
                    {suggestion.unresolved.map(labelFor).join(", ")}. Set each
                    label above; nothing changes until you apply a preview.
                  </p>
                </div>
              )}
              {suggestion.state === "invalid" && (
                <div className={styles.rePreview} role="status">
                  <p className={styles.rePreviewTitle}>
                    <CircleAlert size={14} aria-hidden="true" /> Weights can’t
                    be previewed
                  </p>
                  <p className={styles.reHint}>
                    {suggestion.error === "invalid_weights"
                      ? "The locked weights leave too few points for the remaining skills. Unlock a row or lower a locked weight."
                      : "This combination of priorities and locks cannot total 100. Adjust the rubric and try again."}
                  </p>
                </div>
              )}
              {suggestion.state === "stale" && (
                <div className={styles.rePreview} role="status">
                  <p className={styles.rePreviewTitle}>Preview out of date</p>
                  <p className={styles.reHint}>
                    {missingPriorities.length > 0
                      ? `${missingPriorities
                          .map(labelFor)
                          .join(
                            ", ",
                          )} ${missingPriorities.length === 1 ? "has" : "have"} no priority yet. Choose a label to rebuild the weight draft.`
                      : "Priorities or weights changed since this preview. Rebuild it before applying."}
                  </p>
                  <button
                    type="button"
                    className={styles.reSecondary}
                    onClick={handlePreviewWeights}
                    disabled={missingPriorities.length > 0}
                  >
                    <SlidersHorizontal size={15} aria-hidden="true" /> Review
                    updated weights
                  </button>
                </div>
              )}
              {suggestion.state === "ready" && (
                <div className={styles.rePreview}>
                  <p className={styles.rePreviewTitle}>
                    <SlidersHorizontal size={14} aria-hidden="true" /> Draft
                    weights — review before applying
                  </p>
                  <p className={styles.rePreviewSource}>
                    {priority.status === "ready"
                      ? weightSourceLabel(priority.source)
                      : "Confirmed priorities."}{" "}
                    Your rubric edits stay in the draft until you apply.
                  </p>
                  <ul className={styles.rePreviewRows}>
                    {suggestion.rows.map((item) => {
                      const prior = suggestion.current.find(
                        (row) => row.skill === item.skill,
                      );
                      const current = prior?.current ?? null;
                      return (
                        <li key={item.skill} className={styles.rePreviewRow}>
                          <span className={styles.rePreviewSkill}>
                            {labelFor(item.skill)}
                          </span>
                          <span className={styles.rePreviewChange}>
                            <span aria-hidden="true">
                              {current === null ? "—" : `${current}%`} →{" "}
                              <strong>{item.weight}%</strong>
                            </span>
                            <span className={styles.reCellLabel}>
                              Current weight {current ?? "unset"} percent,
                              proposed {item.weight} percent
                            </span>
                          </span>
                          <span className={styles.rePreviewReason}>
                            {priorityLabel(item.priority)}
                            {item.locked ? " · locked" : ""}
                          </span>
                        </li>
                      );
                    })}
                  </ul>
                  <div className={styles.rePreviewActions}>
                    <button
                      type="button"
                      className={styles.rePrimary}
                      onClick={handleApplyWeights}
                    >
                      <Check size={15} aria-hidden="true" /> Apply weights
                    </button>
                    <button
                      type="button"
                      className={styles.reSecondary}
                      onClick={clearWeightSuggestion}
                    >
                      Discard preview
                    </button>
                    <span className={styles.reTotalNote}>
                      Applying edits your draft only. Publish still freezes the
                      role.
                    </span>
                  </div>
                </div>
              )}
              <footer className={styles.reTotal}>
                <span
                  className={
                    validation.total === 100
                      ? styles.reTotalOk
                      : styles.reTotalBad
                  }
                >
                  Total {validation.total === null ? "—" : validation.total} /
                  100
                </span>
                {canRebalance && (
                  <button
                    type="button"
                    className={styles.reSecondary}
                    onClick={handleRebalance}
                  >
                    <SlidersHorizontal size={15} aria-hidden="true" /> Rebalance
                    to 100
                  </button>
                )}
                {notice !== null && (
                  <span className={styles.reTotalNote} role="status">
                    {notice}
                  </span>
                )}
              </footer>
            </>
          )}
        </div>
      </div>

      <div className={styles.rePublish}>
        <div className={styles.reField}>
          <label className={styles.reLabel} htmlFor="re-cutoff">
            Score cutoff <span className={styles.reOptional}>optional</span>
          </label>
          <input
            id="re-cutoff"
            type="number"
            min={0}
            max={100}
            step={1}
            inputMode="numeric"
            className={styles.reNumber}
            value={cutoff}
            onChange={(e) => {
              setCutoff(e.target.value);
              setPublished(false);
            }}
            placeholder="None"
            aria-describedby="re-cutoff-hint"
          />
          <p className={styles.reHint} id="re-cutoff-hint">
            A reviewer preference that highlights complete results at or above
            the cutoff. It never makes a decision for you.
          </p>
        </div>

        {validation.problems.length > 0 && (
          <div className={styles.reValidation} role="status" aria-live="polite">
            <ul className={styles.reProblemList}>
              {validation.problems.map((p) => (
                <li key={p.id} className={styles.reProblem}>
                  <CircleAlert size={14} aria-hidden="true" /> {p.text}
                </li>
              ))}
            </ul>
          </div>
        )}

        {publishError !== null && (
          <p className={styles.reStatusError} role="alert">
            {publishError}
          </p>
        )}
        {published && (
          <p className={styles.reStatusOk} role="status">
            <Check size={14} aria-hidden="true" /> Role published.
          </p>
        )}

        <button
          type="button"
          className={styles.rePublishBtn}
          onClick={handlePublish}
          disabled={!canPublish}
        >
          {publishing ? (
            <Loader2 size={16} className={styles.spin} aria-hidden="true" />
          ) : (
            <Check size={16} aria-hidden="true" />
          )}
          {publishing ? "Publishing…" : "Publish role"}
        </button>
      </div>
    </section>
  );
}
