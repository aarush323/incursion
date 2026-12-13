"use client";

import { useEffect, useState } from "react";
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

function citationLine(citation: BriefCitation) {
  const parts = [
    `Evidence ${citation.ordinal}`,
    label(citation.kind),
    `action ${citation.action}`,
    `result ${citation.result}`,
    label(citation.support),
  ];
  if (citation.conflict) parts.push(label(citation.conflict));
  if (citation.independent) parts.push("independent");
  return parts.join(" · ");
}

function CodeList({ title, values }: { title: string; values: string[] }) {
  if (values.length === 0) return null;
  return (
    <div className="evidenceGroup">
      <h3>{title}</h3>
      <ul className="plainList">
        {values.map((value) => (
          <li key={value}>{label(value)}</li>
        ))}
      </ul>
    </div>
  );
}

export function BriefView({ brief }: { brief: BriefData }) {
  const citations = new Map(
    brief.citations.map((citation) => [citation.ordinal, citation]),
  );

  return (
    <section aria-label="Reviewer summary">
      <header className="row spread">
        <div>
          <h2 style={{ margin: 0, fontSize: 18, lineHeight: "26px" }}>
            Reviewer summary
          </h2>
          <p style={{ margin: "4px 0 0", color: "var(--ink-soft)" }}>
            A cited brief of the validated evidence. It describes observed work
            and does not score, rank or endorse you.
          </p>
        </div>
        <span className={`status ${verdictTone(brief.verdict)}`}>
          {label(brief.verdict)}
        </span>
      </header>

      <p
        style={{
          margin: "10px 0 0",
          color: "var(--ink-soft)",
          fontSize: 13,
          lineHeight: "18px",
        }}
      >
        Generated {time(brief.created)} ·{" "}
        {brief.shared
          ? "Shared with the assigned reviewer"
          : "Private to you until you share it"}
      </p>

      {brief.summary.length === 0 ? (
        <p className="emptyNote">
          No work item was cited in this summary. Review the limitations and the
          underlying evidence.
        </p>
      ) : (
        <ol className="plainList" style={{ marginTop: 16 }}>
          {brief.summary.map((entry) => {
            const citation = citations.get(entry.ordinal);
            return (
              <li key={entry.ordinal}>
                <strong>{label(entry.skill)}</strong> — {label(entry.reason)}
                {citation ? (
                  <span
                    style={{
                      display: "block",
                      marginTop: 2,
                      color: "var(--ink-soft)",
                      fontSize: 12,
                      lineHeight: "17px",
                    }}
                  >
                    {citationLine(citation)}
                  </span>
                ) : null}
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
                  {label(conflict.code)} — evidence {conflict.ordinal}
                  {citation ? (
                    <span
                      style={{
                        display: "block",
                        color: "var(--ink-soft)",
                        fontSize: 12,
                        lineHeight: "17px",
                      }}
                    >
                      {citationLine(citation)}
                    </span>
                  ) : null}
                </li>
              );
            })}
          </ul>
        </div>
      ) : null}

      <CodeList title="Gaps" values={brief.gaps} />
      <CodeList title="Limitations" values={brief.limitations} />
      <CodeList title="Next verification steps" values={brief.next_steps} />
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
      <div className="stack">
        <section className="panel">
          <BriefView brief={data.brief} />
        </section>
        <section className="panel">
          <div className="row spread">
            <div>
              <h2 style={{ margin: 0, fontSize: 18, lineHeight: "26px" }}>
                Reviewer sharing
              </h2>
              <p style={{ margin: "4px 0 0", color: "var(--ink-soft)" }}>
                Only this validated summary is shared. The reviewer must claim
                the case before reading it, and you can withdraw sharing at any
                time.
              </p>
            </div>
            <Share2 aria-hidden="true" size={18} />
          </div>
          <label className="check">
            <input
              type="checkbox"
              checked={data.brief.shared}
              disabled={busy || !data.review_available}
              onChange={toggleShare}
            />
            <span className="checkText">
              <span>Share this summary with the assigned reviewer</span>
              <span className="checkHint">
                {data.review_available
                  ? data.brief.shared
                    ? "Shared. Withdrawing removes reviewer access immediately."
                    : "The summary stays private until you share it."
                  : "No review case exists for this analysis, so there is nothing to share."}
              </span>
            </span>
          </label>
          {taskError ? <Notice error={taskError} /> : null}
        </section>
      </div>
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
