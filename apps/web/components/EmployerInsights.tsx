"use client";

import Link from "next/link";
import { useState } from "react";
import {
  ChartColumn,
  Check,
  CircleAlert,
  Filter,
  Search,
  ShieldQuestion,
  Table2,
  X,
} from "lucide-react";
import { alias, api, date, label, useRead, useTask } from "../lib/api";
import type { Entry, Requirement } from "../lib/types";
import { Loading, Meter, Notice, Status } from "./Common";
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
    <div className={styles.filterBar} role="status">
      <Filter aria-hidden="true" className={styles.filterIcon} />
      <p className={styles.filterText}>
        <strong>Assistant filter.</strong> {applied.summary}. Showing {shown} of{" "}
        {total} disclosed applications.
      </p>
      <button type="button" className="button secondary" onClick={onClear}>
        <X aria-hidden="true" />
        Clear filter
      </button>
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
    <>
      <p className="eyebrow">Read-only assistant</p>
      <h2 className="sectionTitle" style={{ marginTop: 4 }}>
        <Search
          aria-hidden="true"
          style={{ verticalAlign: "-3px", marginRight: 8 }}
        />
        Ask about this role’s evidence
      </h2>
      <p className="lede">
        Ask a question about skills, evidence depth, coverage, cutoff or order.
        The server applies its local filter grammar to applications that
        authorized search and group matching. The question is not sent to a
        language model and never changes a stage, grant or decision.
      </p>

      <form className={styles.askForm} onSubmit={submit}>
        <label className="field">
          Question
          <input
            value={question}
            onChange={(event) => setQuestion(event.target.value)}
            maxLength={1000}
            placeholder="Show candidates with demonstrated SQL and automated testing"
            aria-describedby="assistant-hint"
          />
          <span className="fieldHint" id="assistant-hint">
            Use role skills, “demonstrated” or “unknown”, a coverage percentage,
            a cutoff state, or an explicit sort. Keep it under 1,000 characters.
          </span>
        </label>
        <label className="check">
          <input
            type="checkbox"
            checked={assist}
            disabled={busy}
            onChange={(event) => setAssist(event.target.checked)}
          />
          <span className="checkText">
            Use DeepSeek Flash via OpenRouter for mixed evidence filters
            <span className="fieldHint">
              For “demonstrated SQL and unknown debugging”, only skill and
              evidence labels are sent. The question and applications stay
              private.
            </span>
          </span>
        </label>
        <div className={styles.askActions}>
          <button
            className="button"
            type="submit"
            disabled={busy || !question.trim()}
          >
            <Search aria-hidden="true" />
            {busy ? "Searching…" : "Ask"}
          </button>
          {applied ? (
            <button
              type="button"
              className="button secondary"
              onClick={onClear}
            >
              <X aria-hidden="true" />
              Clear filter
            </button>
          ) : null}
        </div>
      </form>

      <div className={styles.examples}>
        <span className={styles.examplesLabel}>Examples</span>
        <div className={styles.exampleRow}>
          {EXAMPLES.map((example) => (
            <button
              key={example}
              type="button"
              className={`secondary ${styles.example}`}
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
      </div>

      {error ? <Notice error={error} /> : null}
      {applied ? (
        <div className={styles.filterBar}>
          <Filter aria-hidden="true" className={styles.filterIcon} />
          <p className={styles.filterText}>
            <strong>Filter applied.</strong> {applied.summary}. The roster below
            shows only these results.
          </p>
          <button type="button" className="button secondary" onClick={onClear}>
            <X aria-hidden="true" />
            Clear filter
          </button>
        </div>
      ) : null}

      <div className={styles.answer} aria-busy={busy}>
        {answer?.inference === "model" && (
          <p className={styles.hint}>
            DeepSeek checked how the evidence labels apply to the requested
            skills.
          </p>
        )}
        {(answer?.inference === "disabled" ||
          answer?.inference === "unresolved") && (
          <p className={styles.hint}>
            {answer.inference === "disabled"
              ? "Model assistance is off."
              : "The model could not resolve the filters."}{" "}
            Ask about one evidence status at a time.
          </p>
        )}
        <p className="srOnly" role="status">
          {answerStatus(answer)}
        </p>
        {answer === null ? (
          <p className={styles.hint}>
            Results are computed on the server from currently authorized
            applications. A result is suppressed when the cohort or its
            remainder is too small.
          </p>
        ) : answer.state === "clarify" ? (
          <div className={`${styles.stateNote} ${styles.clarify}`}>
            <CircleAlert aria-hidden="true" />
            <div>
              <strong>More detail needed.</strong>
              <p>
                Name a role skill, an evidence status, a coverage threshold or a
                cutoff state. For example, “demonstrated SQL and automated
                testing, coverage above 60, meets cutoff”.
              </p>
            </div>
          </div>
        ) : answer.state === "refused" ? (
          <div className={`${styles.stateNote} ${styles.refused}`}>
            <ShieldQuestion aria-hidden="true" />
            <div>
              <strong>This question cannot be answered.</strong>
              <p>
                The assistant filters only by role skills, evidence depth,
                coverage, cutoff and order. It will not filter by identity,
                demographics, institutions, compensation, prestige, private
                notes or hidden evidence, and it never recommends or records a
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
                Multi-person search is available only when at least five
                distinct current applications have authorized it, and a filtered
                group or its remainder must stay at five or more. No matching
                total, count or alias is shown. Broaden the question or review
                the disclosed roster manually.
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
                    className="button secondary"
                    onClick={() =>
                      onApply({
                        aliases: answer.rows.map((row) => row.alias),
                        summary: plan
                          ? planChips(plan).join(" · ")
                          : "assistant result",
                      })
                    }
                  >
                    <Filter aria-hidden="true" />
                    Apply to roster
                  </button>
                )}
                <button
                  type="button"
                  className="button secondary"
                  onClick={onClear}
                  disabled={!applied}
                >
                  <X aria-hidden="true" />
                  Clear filter
                </button>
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

            <ul className={styles.resultList}>
              {answer.rows.map((row) => (
                <li key={row.alias} className={styles.resultRow}>
                  <Link
                    href={`/work/roles/${roleId}/applications/${row.alias}`}
                    className={styles.resultAlias}
                  >
                    {alias(row.alias)}
                  </Link>
                  <Status value={row.stage} />
                  <span className={styles.resultMetric}>
                    <strong>
                      {row.score === null
                        ? `${num(row.points_low)}–${num(row.points_high)}`
                        : num(row.score)}
                    </strong>{" "}
                    {row.score === null ? "possible points" : "points"}
                  </span>
                  <span className={styles.resultMetric}>
                    <strong>{num(row.coverage)}%</strong> coverage
                  </span>
                  <span className={styles.resultMetric}>
                    <strong>{label(row.cutoff_state)}</strong> cutoff
                  </span>
                </li>
              ))}
            </ul>

            <p className={styles.footNote}>
              Computed at this revision from currently authorized search and
              group-matching approvals. Applying a filter changes only this
              view; decisions stay manual in each application.
            </p>
          </>
        )}
      </div>
    </>
  );
}

export function CohortPanel({ roleId }: { roleId: string }) {
  const analytics = useRead<Analytics>(`/roles/${roleId}/analytics`);
  const data = analytics.data;

  return (
    <>
      <p className="eyebrow">Cohort analytics</p>
      <h2 className="sectionTitle" style={{ marginTop: 4 }}>
        <ChartColumn
          aria-hidden="true"
          style={{ verticalAlign: "-3px", marginRight: 8 }}
        />
        What the cohort shows
      </h2>
      <p className="lede">
        Aggregates cover only applications that separately authorized group
        matching. Small groups are suppressed before any number is shown.
      </p>

      {analytics.error ? (
        <>
          <Notice error={analytics.error} />
          <button className="button secondary" onClick={analytics.refresh}>
            Retry
          </button>
        </>
      ) : data === undefined ? (
        <Loading />
      ) : data.state === "suppressed" ? (
        <div
          className={`${styles.stateNote} ${styles.suppressed}`}
          role="status"
        >
          <ShieldQuestion aria-hidden="true" />
          <div>
            <strong>Cohort analytics suppressed.</strong>
            <p>
              Aggregate coverage is shown only when at least five distinct
              applications have authorized group matching. No counts or
              requirement breakdowns are available below that threshold. Review
              disclosed applications individually or invite more candidates.
            </p>
          </div>
        </div>
      ) : (
        <>
          <div className="factGrid">
            <div className="fact">
              <span className="factLabel">Authorized cohort</span>
              <span className="factValue">{data.count} applications</span>
            </div>
            <div className="fact">
              <span className="factLabel">Average coverage</span>
              <span className="factValue">{num(data.coverage)}%</span>
            </div>
          </div>

          <ul
            className={styles.analyticsList}
            aria-label="Applications with observed evidence by requirement"
          >
            {data.skills.map((item) => {
              const share =
                data.count > 0
                  ? Math.round((item.observed / data.count) * 100)
                  : 0;
              return (
                <li key={item.skill} className={styles.analyticsRow}>
                  <span className={styles.analyticsName}>
                    {label(item.skill)}
                  </span>
                  <span className={styles.bar} aria-hidden="true">
                    <span
                      className={styles.barFill}
                      style={{ width: `${share}%` }}
                    />
                  </span>
                  <span className={styles.analyticsCount}>
                    {item.observed} of {data.count} observed
                  </span>
                </li>
              );
            })}
          </ul>

          <p className={styles.footNote}>
            A requirement with no observation stays unknown; it is never
            inferred. Counts include only applications that authorized group
            matching, and groups below the threshold are suppressed
            automatically.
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
      <p className="eyebrow">Manual comparison</p>
      <h2 className="sectionTitle" style={{ marginTop: 4 }}>
        <Table2
          aria-hidden="true"
          style={{ verticalAlign: "-3px", marginRight: 8 }}
        />
        Compare disclosed applications
      </h2>
      <p className="lede">
        Choose two or three applications from the disclosed roster. The
        comparison uses only shared evidence, never identity, notes or hidden
        data, and it never changes a stage.
      </p>

      {entries.length === 0 ? (
        <p className="emptyNote">
          No disclosed applications are available to compare yet.
        </p>
      ) : (
        <fieldset className={styles.picker}>
          <legend className={styles.pickerLegend}>
            Select two or three applications
          </legend>
          <ul className={styles.pickList}>
            {entries.map((entry) => {
              const checked = selected.includes(entry.alias);
              return (
                <li key={entry.alias}>
                  <label className="check">
                    <input
                      type="checkbox"
                      checked={checked}
                      disabled={!checked && selected.length >= 3}
                      onChange={() => toggle(entry.alias)}
                    />
                    <span className="checkText">
                      <span>{alias(entry.alias)}</span>
                      <span className="checkHint">
                        {scoreText(entry)} · {num(entry.coverage)}% coverage ·
                        updated {date(entry.shared)}
                      </span>
                    </span>
                  </label>
                </li>
              );
            })}
          </ul>
        </fieldset>
      )}

      <div className={styles.compareActions}>
        <span className={styles.hint} role="status">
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
          className="button secondary"
          onClick={() => setSelected([])}
          disabled={selected.length === 0}
        >
          <X aria-hidden="true" />
          Clear selection
        </button>
      </div>

      {chosen.length >= 2 ? (
        <div className={styles.compareGrid}>
          {chosen.map((entry) => (
            <article className={styles.compareCard} key={entry.alias}>
              <header className={styles.compareHead}>
                <div>
                  <h3 className={styles.compareName}>{alias(entry.alias)}</h3>
                  <Status value={entry.stage} />
                </div>
                <Link
                  className={styles.compareLink}
                  href={`/work/roles/${roleId}/applications/${entry.alias}`}
                >
                  Open application
                </Link>
              </header>
              <div className={styles.compareMetrics}>
                <span>
                  <strong>{scoreText(entry)}</strong>
                </span>
                <span>
                  <strong>{num(entry.coverage)}%</strong> coverage
                </span>
                <span>
                  <strong>{label(entry.cutoff_state)}</strong> cutoff
                </span>
              </div>
              <p className={styles.hint}>
                Strongest evidence:{" "}
                {entry.strength
                  ? `${label(entry.strength.skill)} · L${entry.strength.level}`
                  : "not established"}
                .
              </p>
              <ul className={styles.compareSkills}>
                {requirements.map((requirement) => {
                  const row = entry.rows.find(
                    (item) => item.skill === requirement.skill,
                  );
                  return (
                    <li key={requirement.skill} className={styles.compareSkill}>
                      <span className={styles.compareSkillName}>
                        {label(requirement.skill)}
                      </span>
                      <span className={styles.compareMeta}>
                        Target {requirement.target} · {requirement.weight}%
                      </span>
                      <span className={styles.compareLevel}>
                        {row?.level === null || row?.level === undefined ? (
                          <span className={styles.unknown}>Unknown</span>
                        ) : (
                          <>
                            <Meter level={row.level} /> L{row.level}
                          </>
                        )}
                      </span>
                      <span className={styles.compareMeta}>
                        {row?.points === null || row?.points === undefined
                          ? "—"
                          : `${num(row.points)} pts`}
                      </span>
                    </li>
                  );
                })}
              </ul>
            </article>
          ))}
        </div>
      ) : (
        <p className={styles.hint} style={{ marginTop: 12 }}>
          Select at least two disclosed applications to see a side-by-side
          comparison.
        </p>
      )}

      <p className={styles.footNote}>
        Levels are evidence depth, not career seniority. A missing skill row
        stays unknown. This view is display-only.
      </p>
    </>
  );
}
