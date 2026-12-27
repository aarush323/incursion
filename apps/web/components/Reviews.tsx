"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { Check, CircleAlert, ListChecks } from "lucide-react";
import {
  ApiError,
  api,
  explain,
  time,
  useRead,
  useTask,
} from "../lib/api";
import type { Finding, User } from "../lib/types";
import { Brand, Loading, Notice, SignOut, Status } from "./Common";
import { BriefView, findingArea, findingTitle } from "./Brief";
import type { BriefData } from "./Brief";
import Scoreboard from "./Scoreboard";

type ReviewNode = { id: string; kind: string; label: string };
type ReviewFinding = Finding & { rule?: string; uncertainty?: string };
type ReviewItem = {
  id: string;
  created: string;
  disposition: string;
  findings: ReviewFinding[];
  nodes: ReviewNode[];
};

const DECISIONS = [
  { value: "clear:corroborated", label: "Clear — corroborated" },
  {
    value: "clear:authorized_automation",
    label: "Clear — authorized automation",
  },
  {
    value: "flagged:duplicate_delivery",
    label: "Flagged — duplicate delivery",
  },
  {
    value: "flagged:conflicting_evidence",
    label: "Flagged — conflicting evidence",
  },
  {
    value: "insufficient:insufficient",
    label: "Insufficient — needs more evidence",
  },
] as const;

const NODE_KINDS: Record<string, string> = {
  observation: "Collected record",
  work_unit: "Work unit",
  session: "Work session",
  task: "Task",
  revision: "Revision",
  change: "Change record",
  artifact: "Artifact",
  check: "Automated check",
  release: "Release",
  claim: "Claim",
  skill: "Skill",
};

const nodeKind = (kind: string) => NODE_KINDS[kind] ?? kind;

function evidenceNames(item: ReviewItem): Map<string, string> {
  const names = new Map<string, string>();
  const counters = new Map<string, number>();
  for (const node of item.nodes) {
    const next = (counters.get(node.kind) ?? 0) + 1;
    counters.set(node.kind, next);
    names.set(node.id, `${node.label} ${next}`);
  }
  let extra = 0;
  for (const finding of item.findings) {
    for (const id of finding.evidence_ids) {
      if (!names.has(id)) {
        extra += 1;
        names.set(id, `Evidence record ${extra}`);
      }
    }
  }
  return names;
}

type ReviewBrief = { state: string; brief: BriefData };
type SummaryState =
  "loading" | "unclaimed" | "missing" | "closed" | "ready" | "error";

function CaseBrief({ reviewId }: { reviewId: string }) {
  const [state, setState] = useState<SummaryState>("loading");
  const [brief, setBrief] = useState<BriefData | null>(null);
  const [message, setMessage] = useState("");
  const [round, setRound] = useState(0);
  const claimed = useRef(false);
  const { run, busy, error } = useTask();

  useEffect(() => {
    let alive = true;
    setState((current) => (current === "ready" ? current : "loading"));
    setMessage("");
    const recheck = () => setRound((value) => value + 1);
    window.addEventListener("focus", recheck);
    (async () => {
      try {
        const response = await api<ReviewBrief>(`/reviews/${reviewId}/brief`);
        if (!alive) return;
        setBrief(response.brief);
        setState("ready");
      } catch (failure) {
        if (!alive) return;
        if (failure instanceof ApiError && failure.status === 404) {
          if (claimed.current) {
            setState("missing");
            setMessage("No summary was shared for this case.");
          } else {
            setState("unclaimed");
          }
        } else if (failure instanceof ApiError && failure.status === 410) {
          setState("closed");
          setMessage(failure.message);
        } else {
          setState("error");
          setMessage(explain(failure));
        }
      }
    })();
    return () => {
      alive = false;
      window.removeEventListener("focus", recheck);
    };
  }, [reviewId, round]);

  const claim = () =>
    run(async () => {
      await api(`/reviews/${reviewId}/claim`, undefined, "POST");
      claimed.current = true;
      try {
        const response = await api<ReviewBrief>(`/reviews/${reviewId}/brief`);
        setBrief(response.brief);
        setState("ready");
      } catch (failure) {
        if (failure instanceof ApiError && failure.status === 404) {
          setState("missing");
          setMessage("No summary was shared for this case.");
        } else if (failure instanceof ApiError && failure.status === 410) {
          setState("closed");
          setMessage(failure.message);
        } else {
          throw failure;
        }
      }
    });

  if (state === "loading") {
    return (
      <div className="evidenceGroup">
        <h3>Reviewer summary</h3>
        <p className="loading" role="status">
          Checking for a shared summary…
        </p>
      </div>
    );
  }

  if (state === "ready" && brief) {
    return (
      <div className="evidenceGroup">
        <BriefView brief={brief} />
      </div>
    );
  }

  if (state === "missing" || state === "closed") {
    return (
      <div className="evidenceGroup">
        <h3>Reviewer summary</h3>
        <p className="emptyNote">
          {message ||
            (state === "closed"
              ? "This case is closed."
              : "No summary was shared for this case.")}
        </p>
      </div>
    );
  }

  if (state === "error") {
    return (
      <div className="evidenceGroup">
        <h3>Reviewer summary</h3>
        <Notice error={message} />
        <button
          className="button secondary"
          onClick={() => setRound((value) => value + 1)}
        >
          Retry
        </button>
      </div>
    );
  }

  return (
    <div className="evidenceGroup">
      <h3>Reviewer summary</h3>
      <p className="emptyNote">
        Claim this case to see whether the candidate shared a summary. Claiming
        assigns the case to you.
      </p>
      <button className="button secondary" onClick={claim} disabled={busy}>
        <Check aria-hidden="true" />
        {busy ? "Claiming…" : "Claim case"}
      </button>
      {error ? <Notice error={error} /> : null}
    </div>
  );
}

function Case({
  item,
  index,
  onDone,
}: {
  item: ReviewItem;
  index: number;
  onDone: () => void;
}) {
  const [decision, setDecision] = useState("");
  const [selected, setSelected] = useState<string[]>([]);
  const { run, busy, error } = useTask();

  const names = useMemo(() => evidenceNames(item), [item]);

  const cited = useMemo(() => {
    const groups = new Map<string, string[]>();
    for (const finding of item.findings) {
      for (const id of finding.evidence_ids) {
        const codes = groups.get(id) ?? [];
        if (!codes.includes(finding.code)) codes.push(finding.code);
        groups.set(id, codes);
      }
    }
    return groups;
  }, [item]);

  const related = useMemo(() => {
    const seen = new Set(cited.keys());
    return item.nodes.filter((node) => !seen.has(node.id));
  }, [item, cited]);

  const toggle = (id: string) =>
    setSelected((current) =>
      current.includes(id)
        ? current.filter((entry) => entry !== id)
        : [...current, id],
    );

  const citedSelected = selected.some((id) => cited.has(id));
  const canSubmit =
    decision !== "" &&
    selected.length > 0 &&
    (cited.size === 0 || citedSelected);

  const submit = () =>
    run(async () => {
      const [outcome, reason] = decision.split(":");
      await api(`/reviews/${item.id}/decision`, {
        outcome,
        reason,
        evidence_ids: selected,
      });
      onDone();
    });

  return (
    <li className="reviewCase">
      <header className="caseHead">
        <div>
          <h2>Candidate Review #{index + 1}</h2>
          <p>Blind ID {item.id.slice(0, 8).toUpperCase()} · {time(item.created)}</p>
        </div>
      </header>

      <Scoreboard
        disposition={item.disposition}
        findings={item.findings}
      />

      <CaseBrief reviewId={item.id} />

      {item.findings.length === 0 ? (
        <p className="emptyNote">
          No findings were recorded. Choose any related record that supports the
          decision.
        </p>
      ) : (
        <ul className="findingList">
          {item.findings.map((finding, position) => (
            <li key={`${finding.code}-${position}`} className="finding">
              <div className="findingHead">
                <span className="findingCode">{findingTitle(finding.code)}</span>
                <span style={{ fontSize: 11, fontWeight: 600, color: "var(--ink-soft)", padding: "2px 8px", border: "1px solid var(--hairline)", borderRadius: 999 }}>
                  {findingArea(finding.code)}
                </span>
                <Status value={finding.severity} />
              </div>
              <p className="findingReason">{finding.reason}</p>
              {finding.alternative ? (
                <p className="findingAlt">
                  Alternative to weigh: {finding.alternative}
                </p>
              ) : null}
            </li>
          ))}
        </ul>
      )}

      <div className="evidenceGroup">
        <h3>Cited evidence</h3>
        {cited.size === 0 ? (
          <p className="emptyNote">
            No evidence was cited by the findings. Use a related record below.
          </p>
        ) : (
          [...cited.entries()].map(([id, codes]) => (
            <label key={id} className="check">
              <input
                type="checkbox"
                checked={selected.includes(id)}
                onChange={() => toggle(id)}
              />
              <span className="checkText">
                <span>{names.get(id) ?? "Evidence record"}</span>
                <span className="checkHint">
                  Cited by {codes.map(findingTitle).join(", ")}
                </span>
              </span>
            </label>
          ))
        )}
      </div>

      {related.length > 0 ? (
        <details className="evidenceGroup">
          <summary>Related records ({related.length})</summary>
          {related.map((node) => (
            <label key={node.id} className="check">
              <input
                type="checkbox"
                checked={selected.includes(node.id)}
                onChange={() => toggle(node.id)}
              />
              <span className="checkText">
                <span>{names.get(node.id)}</span>
                <span className="checkHint">{nodeKind(node.kind)}</span>
              </span>
            </label>
          ))}
        </details>
      ) : null}

      <div className="decisionRow">
        <label className="field">
          Recorded decision
          <select
            value={decision}
            onChange={(event) => setDecision(event.target.value)}
          >
            <option value="">Choose an outcome</option>
            {DECISIONS.map((option) => (
              <option key={option.value} value={option.value}>
                {option.label}
              </option>
            ))}
          </select>
          <span className="fieldHint">
            The outcome and reason are stored together with your account and
            time.
          </span>
        </label>
        <button
          className="button"
          onClick={submit}
          disabled={busy || !canSubmit}
        >
          <Check aria-hidden="true" />
          {busy ? "Recording…" : "Record decision"}
        </button>
      </div>

      {cited.size > 0 && selected.length > 0 && !citedSelected ? (
        <p className="notice" role="alert">
          <CircleAlert aria-hidden="true" size={14} /> Select at least one cited
          evidence item.
        </p>
      ) : null}
      {error ? <Notice error={error} /> : null}
    </li>
  );
}

function Shell({ user, children }: { user: User; children: React.ReactNode }) {
  return (
    <div className="work">
      <a className="skip" href="#main">
        Skip to content
      </a>
      <aside className="workSide">
        <Brand />
        <nav className="workNav" aria-label="Review desk">
          <a href="/work/reviews" aria-current="page">
            <ListChecks aria-hidden="true" />
            Reviews
          </a>
        </nav>
        <div className="workSideFoot">
          <SignOut user={user} />
        </div>
      </aside>
      <main className="workMain" id="main">
        {children}
      </main>
    </div>
  );
}

export default function Reviews({ user }: { user: User }) {
  const reviews = useRead<ReviewItem[]>("/reviews");
  const [flash, setFlash] = useState("");

  const done = () => {
    setFlash("Decision recorded. The next case is loading.");
    reviews.refresh();
  };

  return (
    <Shell user={user}>
      <div className="workspace">
        <header>
          <h1 className="pageTitle" style={{ margin: 0 }}>Review Queue</h1>
        </header>

        {flash ? (
          <p className="success" role="status">
            <Check aria-hidden="true" />
            {flash}
          </p>
        ) : null}

        {reviews.error ? (
          <>
            <Notice error={reviews.error} />
            <button className="button secondary" onClick={reviews.refresh}>
              Retry
            </button>
          </>
        ) : reviews.data === undefined ? (
          <Loading />
        ) : reviews.data.length === 0 ? (
          <p className="emptyNote">
            No cases are waiting. A case appears when an assessment needs a
            recorded decision.
          </p>
        ) : (
          <ul className="reviewList">
            {reviews.data.map((item, index) => (
              <Case key={item.id} item={item} index={index} onDone={done} />
            ))}
          </ul>
        )}
      </div>
    </Shell>
  );
}
