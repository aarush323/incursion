"use client";

import Link from "next/link";
import { useState } from "react";
import { Check, CircleAlert, Filter, ShieldQuestion, X } from "lucide-react";
import { alias, api, label, useRead, useTask } from "../lib/api";
import type { Entry, Requirement } from "../lib/types";
import { Loading, Notice, Status } from "./Common";
import styles from "./employerInsights.module.css";

type Predicate = {
  skill: string;
  min_level: number | null;
  status: "any" | "demonstrated" | "unknown";
};

type SearchPlan = {
  intent: "list" | "compare" | "summarize" | "explain";
  skills: Predicate[];
  join: "all" | "any";
  min_coverage: number | null;
  cutoff_state: "any" | "meets" | "below";
  sort: "points_low" | "coverage" | { skill: string } | null;
  direction: "desc" | "asc";
  aliases?: string[];
};

type AssistantAnswer = {
  inference?: "model" | "disabled" | "unresolved" | "local";
} & (
  | { state: "clarify" }
  | { state: "refused" }
  | { state: "suppressed" }
  | { state: "ok"; rows: Entry[]; plan: { state: string; plan?: SearchPlan } }
);

type Analytics =
  | { state: "suppressed" }
  | {
      state: "ok";
      count: number;
      coverage: number;
      skills: { skill: string; observed: number }[];
    };

export type AppliedFilter = { aliases: string[]; summary: string };

const num = (value: number) =>
  Number.isInteger(value) ? String(value) : value.toFixed(1);

function scoreText(entry: Entry): string {
  return entry.score === null
    ? `${num(entry.points_low)}–${num(entry.points_high)} possible`
    : `${num(entry.score)} points`;
}

function sortText(sort: SearchPlan["sort"]): string {
  if (sort === null || sort === "points_low") return "confirmed points";
  if (sort === "coverage") return "evidence coverage";
  return `${label(sort.skill)} level`;
}

function planChips(plan: SearchPlan): string[] {
  const chips = plan.skills.map((predicate) => {
    const level =
      predicate.min_level === null ? "" : ` level ${predicate.min_level}+`;
    const status = predicate.status === "any" ? "any status" : predicate.status;
    return `${label(predicate.skill)} · ${status}${level}`;
  });
  if (plan.skills.length > 1)
    chips.push(plan.join === "all" ? "all must match" : "any skill may match");
  if (plan.min_coverage !== null)
    chips.push(`coverage ≥ ${plan.min_coverage}%`);
  if (plan.cutoff_state === "meets") chips.push("meets cutoff");
  if (plan.cutoff_state === "below") chips.push("below cutoff");
  if (plan.aliases) chips.push(`${plan.aliases.length} selected`);
  chips.push(
    `order: ${sortText(plan.sort)} ${plan.direction === "asc" ? "ascending" : "descending"}`,
  );
  return chips;
}

const EXAMPLES = [
  "Show candidates with demonstrated SQL and automated testing, sort by coverage",
  "Who has unknown automated testing evidence?",
  "Coverage above 60 and meets cutoff",
];

function answerStatus(answer: AssistantAnswer | null): string {
  if (!answer) return "";
  if (answer.state === "ok")
    return `${answer.rows.length} matching applications returned.`;
  if (answer.state === "clarify")
    return "More detail is needed before this question can be answered.";
  if (answer.state === "refused") return "This question cannot be answered.";
  return "The result is suppressed to protect the cohort.";
}

export function FilterBar({
  applied,
  shown,
  total,
  onClear,
}: {
  applied: AppliedFilter;
  shown: number;
  total: number;
  onClear: () => void;
}) {
  return (
    <div className="fm-card pad" role="status" style={{ padding: "12px 16px" }}>
      <div style={{ display: "flex", alignItems: "center", gap: 12, flexWrap: "wrap" }}>
        <Filter aria-hidden="true" size={16} />
        <p className="note" style={{ flex: 1, minWidth: 200, color: "var(--ink)" }}>
          <strong>Assistant filter.</strong> {applied.summary}. Showing {shown} of {total} disclosed
          applications.
        </p>
        <button type="button" className="fm-btn secondary sm" onClick={onClear}>
          <X aria-hidden="true" size={14} />
          Clear filter
        </button>
      </div>
    </div>
  );
}

export function AssistantPanel({
  roleId,
  applied,
  onApply,
  onClear,
}: {
  roleId: string;
  applied: AppliedFilter | null;
  onApply: (value: AppliedFilter) => void;
  onClear: () => void;
}) {
  const [question, setQuestion] = useState("");
  const [assist, setAssist] = useState(false);
  const [answer, setAnswer] = useState<AssistantAnswer | null>(null);
  const { run, busy, error } = useTask();

  const ask = (text: string) =>
    run(async () => {
      const value = await api<AssistantAnswer>(`/roles/${roleId}/assistant`, {
        question: text,
        assist,
      });
      setAnswer(value);
    });

  const submit = (event: React.FormEvent) => {
    event.preventDefault();
    const text = question.trim();
    if (text) void ask(text);
  };

  const plan = answer && answer.state === "ok" ? answer.plan.plan : undefined;

  return (
    <div>
      <form onSubmit={submit}>
        <div className="fm-filterbar">
          <label className="srOnly" htmlFor="assistant-question">
            Filter candidates by evidence
          </label>
          <input
            id="assistant-question"
            value={question}
            onChange={(event) => setQuestion(event.target.value)}
            maxLength={1000}
            placeholder="e.g. demonstrated SQL, unknown debugging"
            aria-describedby="assistant-hint"
          />
          <button
            type="submit"
            className="fm-btn primary"
            disabled={busy || !question.trim()}
          >
            {busy ? "Filtering…" : "Filter"}
          </button>
          {applied ? (
            <button type="button" className="fm-btn secondary" onClick={onClear}>
              <X aria-hidden="true" size={14} />
              Clear filter
            </button>
          ) : null}
        </div>
      </form>
      <p className="fm-filter-hint" id="assistant-hint">
        Filters this list only · private · never changes a stage. Use role skills, “demonstrated” or
        “unknown”, a coverage percentage, a cutoff state, or an explicit sort.
      </p>

      <div className="fm-examples">
        <span>Try</span>
        {EXAMPLES.map((example) => (
          <button
            key={example}
            type="button"
            className="fm-example-btn"
            disabled={busy}
            onClick={() => {
              setQuestion(example);
              void ask(example);
            }}
          >
            {example}
          </button>
        ))}
      </div>

      <details style={{ marginTop: 10 }}>
        <summary className="note" style={{ cursor: "pointer" }}>
          Assistant options
        </summary>
        <label className="fm-checkline" style={{ marginTop: 8 }}>
          <input
            type="checkbox"
            checked={assist}
            disabled={busy}
            onChange={(event) => setAssist(event.target.checked)}
          />
          <span>
            Use DeepSeek Flash via OpenRouter for mixed evidence filters. For “demonstrated SQL and
            unknown debugging”, only skill and evidence labels are sent; the question and
            applications stay private.
          </span>
        </label>
      </details>

      {error ? <Notice error={error} /> : null}
      {applied ? (
        <p className="fm-filter-hint" role="status">
          <strong>Filter applied.</strong> {applied.summary}. The roster below shows only these
          results.
        </p>
      ) : null}

      <div className="fm-answer" aria-busy={busy}>
        {answer?.inference === "model" && (
          <p className="fm-filter-hint">
            The model checked how the evidence labels apply to the requested skills.
          </p>
        )}
        {(answer?.inference === "disabled" || answer?.inference === "unresolved") && (
          <p className="fm-filter-hint">
            {answer.inference === "disabled"
              ? "Model assistance is off."
              : "The model could not resolve the filters."}{" "}
            Ask about one evidence status at a time.
          </p>
        )}
        <p className="srOnly" role="status">
          {answerStatus(answer)}
        </p>
        {answer === null ? null : answer.state === "clarify" ? (
          <div className={`${styles.stateNote} ${styles.clarify}`}>
            <CircleAlert aria-hidden="true" />
            <div>
              <strong>More detail needed.</strong>
              <p>
                Name a role skill, an evidence status, a coverage threshold or a cutoff state. For
                example, “demonstrated SQL and automated testing, coverage above 60, meets cutoff”.
              </p>
            </div>
          </div>
        ) : answer.state === "refused" ? (
          <div className={`${styles.stateNote} ${styles.refused}`}>
            <ShieldQuestion aria-hidden="true" />
            <div>
              <strong>This question cannot be answered.</strong>
              <p>
                The assistant filters only by role skills, evidence depth, coverage, cutoff and
                order. It will not filter by identity, demographics, institutions, compensation,
                prestige, private notes or hidden evidence, and it never recommends or records a
                hiring decision. Rephrase using evidence criteria.
              </p>
            </div>
          </div>
        ) : answer.state === "suppressed" ? (
          <div className={`${styles.stateNote} ${styles.suppressed}`}>
            <ShieldQuestion aria-hidden="true" />
            <div>
              <strong>Result suppressed to protect the cohort.</strong>
              <p>
                Multi-person search is available only when at least five distinct current
                applications have authorized it, and a filtered group or its remainder must stay at
                five or more. No matching total, count or alias is shown. Broaden the question or
                review the disclosed roster manually.
              </p>
            </div>
          </div>
        ) : (
          <>
            <div className={styles.resultHead}>
              <div>
                <strong>{answer.rows.length} matching applications</strong>
                <p className={styles.hint}>
                  Ordered by{" "}
                  {plan
                    ? `${sortText(plan.sort)} ${
                        plan.direction === "asc" ? "ascending" : "descending"
                      }`
                    : "the role default"}
                  .
                </p>
              </div>
              <div className={styles.answerActions}>
                {applied ? (
                  <span className={styles.applied}>
                    <Check aria-hidden="true" />
                    Applied to roster
                  </span>
                ) : (
                  <button
                    type="button"
                    className="fm-btn secondary sm"
                    onClick={() =>
                      onApply({
                        aliases: answer.rows.map((row) => row.alias),
                        summary: plan ? planChips(plan).join(" · ") : "assistant result",
                      })
                    }
                  >
                    <Filter aria-hidden="true" size={14} />
                    Apply to roster
                  </button>
                )}
              </div>
            </div>

            {plan ? (
              <ul className={styles.chips} aria-label="Active search plan">
                {planChips(plan).map((chip) => (
                  <li key={chip} className={styles.chip}>
                    {chip}
                  </li>
                ))}
              </ul>
            ) : null}

            <ul className="fm-answer-list">
              {answer.rows.map((row) => (
                <li key={row.alias} className="fm-answer-row">
                  <Link href={`/work/roles/${roleId}/applications/${row.alias}`}>
                    {alias(row.alias)}
                  </Link>
                  <Status value={row.stage} />
                  <span className="fm-answer-meta">
                    <strong>
                      {row.score === null
                        ? `${num(row.points_low)}–${num(row.points_high)}`
                        : num(row.score)}
                    </strong>{" "}
                    {row.score === null ? "possible points" : "points"}
                  </span>
                  <span className="fm-answer-meta">
                    <strong>{num(row.coverage)}%</strong> coverage
                  </span>
                  <span className="fm-answer-meta">
                    <strong>{label(row.cutoff_state)}</strong> cutoff
                  </span>
                </li>
              ))}
            </ul>

            <p className="note">
              Computed at this revision from currently authorized search and group-matching
              approvals. Applying a filter changes only this view; decisions stay manual in each
              application.
            </p>
          </>
        )}
      </div>
    </div>
  );
}

export function CohortPanel({ roleId }: { roleId: string }) {
  const analytics = useRead<Analytics>(`/roles/${roleId}/analytics`);
  const data = analytics.data;

  return (
    <>
      <div className="fm-section-head" style={{ marginBottom: 4 }}>
        <h2 style={{ fontSize: 20 }}>Cohort coverage</h2>
      </div>
      <p className="note" style={{ marginBottom: 14 }}>
        Share of opted-in candidates with evidence for each skill. Small groups stay hidden.
      </p>

      {analytics.error ? (
        <>
          <Notice error={analytics.error} />
          <button className="fm-btn secondary sm" onClick={analytics.refresh}>
            Retry
          </button>
        </>
      ) : data === undefined ? (
        <Loading />
      ) : data.state === "suppressed" ? (
        <div className="callout" role="status">
          <strong>Cohort analytics suppressed.</strong> Aggregate coverage is shown only when at
          least five distinct applications have authorized group matching. No counts or requirement
          breakdowns are available below that threshold. Review disclosed applications individually
          or invite more candidates.
        </div>
      ) : (
        <>
          <div
            className="fm-stats"
            style={{ gridTemplateColumns: "repeat(2, minmax(0, 1fr))", marginBottom: 16 }}
          >
            <div className="fm-stat">
              <div className="fm-stat-v">{data.count}</div>
              <div className="fm-stat-l">Authorized cohort</div>
            </div>
            <div className="fm-stat">
              <div className="fm-stat-v">{num(data.coverage)}%</div>
              <div className="fm-stat-l">Average coverage</div>
            </div>
          </div>

          <div
            className="fm-bars"
            role="img"
            aria-label={
              "Cohort coverage: " +
              data.skills
                .map((item) => `${label(item.skill)} ${item.observed} of ${data.count}`)
                .join(", ")
            }
          >
            {data.skills.map((item) => {
              const share =
                data.count > 0 ? Math.round((item.observed / data.count) * 100) : 0;
              return (
                <div key={item.skill} className="fm-bar-row">
                  <span>{label(item.skill)}</span>
                  <span className="fm-bar-track">
                    <span className="fm-bar-fill" style={{ width: `${share}%` }} />
                  </span>
                  <span className="fm-bar-val">
                    {item.observed} of {data.count}
                  </span>
                </div>
              );
            })}
          </div>

          <p className="note" style={{ marginTop: 14 }}>
            A requirement with no observation stays unknown; it is never inferred. Counts include
            only applications that authorized group matching, and groups below the threshold are
            suppressed automatically.
          </p>
        </>
      )}
    </>
  );
}

export function ComparePanel({
  roleId,
  entries,
  requirements,
}: {
  roleId: string;
  entries: Entry[];
  requirements: Requirement[];
}) {
  const [selected, setSelected] = useState<string[]>([]);
  const chosen = entries.filter((entry) => selected.includes(entry.alias));

  const toggle = (aliasId: string) =>
    setSelected((value) =>
      value.includes(aliasId)
        ? value.filter((item) => item !== aliasId)
        : value.length >= 3
          ? value
          : [...value, aliasId],
    );

  return (
    <>
      <div className="fm-section-head" style={{ marginBottom: 10 }}>
        <h2 style={{ fontSize: 20 }}>Compare candidates</h2>
        <Link className="fm-linkbtn" href={`/work/roles/${roleId}`}>
          Change selection
        </Link>
      </div>

      {entries.length === 0 ? (
        <p className="note">No disclosed applications are available to compare yet.</p>
      ) : (
        <fieldset style={{ border: 0, padding: 0, margin: "0 0 12px", minWidth: 0 }}>
          <legend className="note" style={{ marginBottom: 6 }}>
            Select two or three applications
          </legend>
          <div style={{ display: "flex", flexWrap: "wrap", gap: "6px 18px" }}>
            {entries.map((entry) => {
              const checked = selected.includes(entry.alias);
              return (
                <label key={entry.alias} className="fm-checkline">
                  <input
                    type="checkbox"
                    checked={checked}
                    disabled={!checked && selected.length >= 3}
                    onChange={() => toggle(entry.alias)}
                  />
                  <span>
                    <strong>{alias(entry.alias)}</strong>{" "}
                    <span className="note">
                      {scoreText(entry)} · {num(entry.coverage)}% coverage
                    </span>
                  </span>
                </label>
              );
            })}
          </div>
        </fieldset>
      )}

      <div
        style={{
          display: "flex",
          alignItems: "center",
          justifyContent: "space-between",
          gap: 12,
          flexWrap: "wrap",
          marginBottom: 12,
        }}
      >
        <span className="note" role="status">
          {selected.length === 0
            ? "No applications selected."
            : selected.length === 1
              ? "1 selected — choose one or two more."
              : selected.length === 3
                ? "3 selected. Uncheck one to swap."
                : `${selected.length} selected.`}
        </span>
        <button
          type="button"
          className="fm-btn secondary sm"
          onClick={() => setSelected([])}
          disabled={selected.length === 0}
        >
          <X aria-hidden="true" size={14} />
          Clear selection
        </button>
      </div>

      {chosen.length >= 2 ? (
        <div className="fm-tablewrap">
          <table className="tbl">
            <thead>
              <tr>
                <th>Requirement</th>
                {chosen.map((entry) => (
                  <th key={entry.alias}>
                    <Link href={`/work/roles/${roleId}/applications/${entry.alias}`}>
                      {alias(entry.alias)}
                    </Link>
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {requirements.map((requirement) => (
                <tr key={requirement.skill}>
                  <td>
                    <strong>{label(requirement.skill)}</strong>
                    <span className="cand-sub">
                      Target {requirement.target} · {requirement.weight}%
                    </span>
                  </td>
                  {chosen.map((entry) => {
                    const row = entry.rows.find((item) => item.skill === requirement.skill);
                    return (
                      <td key={entry.alias}>
                        {row?.level === null || row?.level === undefined
                          ? "Unknown"
                          : `${"Level " + row.level} · ${
                              row.points === null || row.points === undefined
                                ? "—"
                                : num(row.points) + " pts"
                            }`}
                      </td>
                    );
                  })}
                </tr>
              ))}
              <tr>
                <td>
                  <strong>Confirmed points</strong>
                </td>
                {chosen.map((entry) => (
                  <td key={entry.alias}>
                    <strong>{scoreText(entry)}</strong>
                  </td>
                ))}
              </tr>
              <tr>
                <td>
                  <strong>Coverage</strong>
                </td>
                {chosen.map((entry) => (
                  <td key={entry.alias}>{num(entry.coverage)}%</td>
                ))}
              </tr>
              <tr>
                <td>
                  <strong>Cutoff</strong>
                </td>
                {chosen.map((entry) => (
                  <td key={entry.alias}>{label(entry.cutoff_state)}</td>
                ))}
              </tr>
              <tr>
                <td>
                  <strong>Stage</strong>
                </td>
                {chosen.map((entry) => (
                  <td key={entry.alias}>
                    <Status value={entry.stage} />
                  </td>
                ))}
              </tr>
            </tbody>
          </table>
        </div>
      ) : (
        <p className="note">
          Select at least two disclosed applications to see a side-by-side comparison.
        </p>
      )}

      <p className="note" style={{ marginTop: 12 }}>
        Levels are evidence depth, not career seniority. A missing skill row stays unknown. This
        view is display-only and never changes a stage.
      </p>
    </>
  );
}
