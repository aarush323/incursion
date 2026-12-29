"use client";

import { useMemo } from "react";
import type { CSSProperties } from "react";
import { findingArea, findingTitle } from "./Brief";

export type ForensicFinding = {
  rule?: string;
  code: string;
  reason: string;
  evidence_ids: string[];
  severity: string;
  alternative?: string;
};

export type ForensicEvent = {
  id: string;
  source: string;
  stream: string;
  occurred_at: string | null;
  facts?: Record<string, unknown>;
};

function penaltyFor(severity: string): number {
  if (severity === "high") return 25;
  if (severity === "medium") return 12;
  if (severity === "low") return 5;
  return 8;
}

function fmtUtc(iso: string | null): string {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso.slice(0, 16);
  return d.toLocaleString("en-IN", {
    day: "2-digit",
    month: "short",
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
    hour12: false,
  });
}

function fmtGap(sec: number): string {
  if (sec < 60) return `${Math.round(sec)}s`;
  const m = Math.floor(sec / 60);
  const s = Math.round(sec % 60);
  return s > 0 ? `${m}m ${s}s` : `${m}m`;
}

function BurstEvidence({ matched }: { matched: ForensicEvent[] }) {
  const rows = useMemo(() => {
    const dated = matched
      .filter((e) => e.occurred_at)
      .map((e) => ({
        e,
        ts: new Date(e.occurred_at as string).getTime(),
      }))
      .filter((x) => Number.isFinite(x.ts))
      .sort((a, b) => a.ts - b.ts);

    const pairs: {
      at: string;
      gapSec: number;
      difficulty: string;
      mode: string;
    }[] = [];
    for (let i = 1; i < dated.length; i++) {
      const gapSec = (dated[i].ts - dated[i - 1].ts) / 1000;
      if (gapSec >= 0 && gapSec <= 300) {
        const facts = dated[i].e.facts ?? {};
        pairs.push({
          at: fmtUtc(dated[i].e.occurred_at),
          gapSec,
          difficulty: facts.difficulty ? String(facts.difficulty) : "Unrated",
          mode: String(facts.participant_kind ?? "practice"),
        });
      }
    }
    pairs.sort((a, b) => a.gapSec - b.gapSec);
    return {
      totalFlagged: matched.length,
      burstPairs: pairs.length,
      fastest: pairs.slice(0, 5),
      medianGap:
        pairs.length > 0
          ? pairs[Math.floor(pairs.length / 2)].gapSec
          : null,
    };
  }, [matched]);

  if (rows.fastest.length === 0) {
    return (
      <p style={EMPTY_PROOF}>
        {matched.length} rapid-fire accepted submissions matched this rule.
      </p>
    );
  }

  return (
    <div style={PROOF_BOX}>
      <div style={PROOF_HEAD}>
        <span style={PROOF_LABEL}>Fastest consecutive accepted solves (threshold ≤ 5m)</span>
        <span style={PROOF_STAT}>
          {rows.totalFlagged} flagged · median gap{" "}
          <strong>{rows.medianGap !== null ? fmtGap(rows.medianGap) : "—"}</strong>
        </span>
      </div>
      <div style={{ overflowX: "auto" }}>
      <table style={TABLE}>
        <thead>
          <tr>
            <th style={TH}>Timestamp</th>
            <th style={TH}>Gap</th>
            <th style={TH}>Difficulty</th>
            <th style={TH}>Context</th>
            <th style={TH}>Speed vs 5m limit</th>
          </tr>
        </thead>
        <tbody>
          {rows.fastest.map((r, idx) => {
            const pct = Math.max(4, Math.min(100, Math.round((r.gapSec / 300) * 100)));
            return (
              <tr key={`${r.at}-${idx}`}>
                <td style={TD_MONO}>{r.at}</td>
                <td style={{ ...TD_MONO, color: "var(--red)", fontWeight: 600 }}>
                  {fmtGap(r.gapSec)}
                </td>
                <td style={TD}>{r.difficulty}</td>
                <td style={TD}>{r.mode}</td>
                <td style={TD}>
                  <div style={MINI_TRACK}>
                    <div style={{ width: `${pct}%`, height: "100%", background: "var(--accent)", borderRadius: 999 }} />
                  </div>
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
      </div>
    </div>
  );
}

function DuplicateEvidence({ matched }: { matched: ForensicEvent[] }) {
  const sorted = useMemo(
    () =>
      [...matched].sort((a, b) =>
        (a.occurred_at ?? "").localeCompare(b.occurred_at ?? ""),
      ),
    [matched],
  );

  const deltaSec = useMemo(() => {
    if (sorted.length < 2 || !sorted[0].occurred_at || !sorted[1].occurred_at)
      return null;
    const t0 = new Date(sorted[0].occurred_at).getTime();
    const t1 = new Date(sorted[1].occurred_at).getTime();
    if (!Number.isFinite(t0) || !Number.isFinite(t1)) return null;
    return Math.abs(t1 - t0) / 1000;
  }, [sorted]);

  return (
    <div style={PROOF_BOX}>
      <div style={PROOF_HEAD}>
        <span style={PROOF_LABEL}>Identical revision submitted across separate PRs</span>
        {deltaSec !== null ? (
          <span style={PROOF_STAT}>
            Submitted <strong>{fmtGap(deltaSec)} apart</strong>
          </span>
        ) : null}
      </div>
      <div style={{ overflowX: "auto" }}>
      <table style={TABLE}>
        <thead>
          <tr>
            <th style={TH}>Submitted</th>
            <th style={TH}>State</th>
            <th style={TH}>Diff size</th>
            <th style={TH}>Files</th>
            <th style={TH}>Revision fingerprint</th>
          </tr>
        </thead>
        <tbody>
          {sorted.slice(0, 4).map((ev, idx) => {
            const f = ev.facts ?? {};
            const add = f.additions !== undefined ? `+${f.additions}` : "—";
            const del = f.deletions !== undefined ? `−${f.deletions}` : "";
            const rev = typeof f.head_ref === "string" ? f.head_ref.slice(0, 8) : "—";
            return (
              <tr key={`${ev.id}-${idx}`}>
                <td style={TD_MONO}>{fmtUtc(ev.occurred_at)}</td>
                <td style={TD}>{String(f.state ?? "recorded")}</td>
                <td style={TD_MONO}>
                  <span style={{ color: "var(--green)" }}>{add}</span>{" "}
                  <span style={{ color: "var(--red)" }}>{del}</span>
                </td>
                <td style={TD_MONO}>{String(f.changed_files ?? "—")}</td>
                <td style={{ ...TD_MONO, color: "var(--blue)", fontWeight: 600 }}>{rev}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
      </div>
    </div>
  );
}

function ForkEvidence({
  matched,
  allEvents,
}: {
  matched: ForensicEvent[];
  allEvents: ForensicEvent[];
}) {
  const totalRepos = allEvents.filter(
    (e) => e.source === "github" && e.stream === "projects",
  ).length;
  const untouchedForks = matched.length;
  const originalRepos = Math.max(0, totalRepos - untouchedForks);
  const forkPct = totalRepos > 0 ? Math.round((untouchedForks / totalRepos) * 100) : 100;

  return (
    <div style={PROOF_BOX}>
      <div style={PROOF_HEAD}>
        <span style={PROOF_LABEL}>Repository ownership breakdown (GitHub)</span>
        <span style={PROOF_STAT}>
          <strong>{untouchedForks}</strong> untouched forks ({forkPct}% of {totalRepos || untouchedForks} repos)
        </span>
      </div>
      <div style={{ display: "flex", height: 10, borderRadius: 999, overflow: "hidden", background: "var(--wash)", gap: 2, marginTop: 6 }}>
        {originalRepos > 0 ? (
          <div
            style={{ width: `${100 - forkPct}%`, background: "var(--blue)" }}
            title={`${originalRepos} original repositories`}
          />
        ) : null}
        <div
          style={{ width: `${Math.max(6, forkPct)}%`, background: "var(--amber)" }}
          title={`${untouchedForks} untouched forks`}
        />
      </div>
      <div style={{ display: "flex", justifyContent: "space-between", fontSize: 12, color: "var(--ink-soft)", marginTop: 8 }}>
        <span>
          <strong style={{ color: "var(--ink)" }}>{originalRepos}</strong> original repositories with attributed activity
        </span>
        <span>
          <strong style={{ color: "var(--amber)" }}>{untouchedForks}</strong> forked repos with 0 attributed commits or PRs
        </span>
      </div>
    </div>
  );
}

function GenericEvidence({ matched }: { matched: ForensicEvent[] }) {
  return (
    <div style={PROOF_BOX}>
      <div style={PROOF_HEAD}>
        <span style={PROOF_LABEL}>Matched source records</span>
        <span style={PROOF_STAT}>{matched.length} observations</span>
      </div>
      <div style={{ overflowX: "auto" }}>
      <table style={TABLE}>
        <thead>
          <tr>
            <th style={TH}>Source</th>
            <th style={TH}>Stream</th>
            <th style={TH}>Timestamp</th>
          </tr>
        </thead>
        <tbody>
          {matched.slice(0, 4).map((ev, idx) => (
            <tr key={`${ev.id}-${idx}`}>
              <td style={TD}>{ev.source}</td>
              <td style={TD}>{ev.stream}</td>
              <td style={TD_MONO}>{fmtUtc(ev.occurred_at)}</td>
            </tr>
          ))}
        </tbody>
      </table>
      </div>
    </div>
  );
}

export default function ForensicFlags({
  findings,
  events,
}: {
  findings: ForensicFinding[];
  events: ForensicEvent[];
}) {
  const byId = useMemo(() => {
    const map = new Map<string, ForensicEvent>();
    for (const ev of events) {
      if (ev.id) map.set(String(ev.id), ev);
    }
    return map;
  }, [events]);

  const totalDeducted = findings.reduce(
    (sum, f) => sum + penaltyFor(f.severity),
    0,
  );
  const remaining = Math.max(0, 100 - totalDeducted);

  if (findings.length === 0) {
    return (
      <section aria-label="Integrity and red flag evidence" style={PANEL}>
        <div style={TOP_HEAD}>
          <h3 style={H3}>Integrity &amp; Red Flag Audit</h3>
          <span style={{ fontSize: 13, fontWeight: 600, color: "var(--green)" }}>
            100 / 100 · No red flags detected across connected platforms
          </span>
        </div>
      </section>
    );
  }

  return (
    <section aria-label="Integrity and red flag evidence" style={PANEL}>
      <div style={TOP_HEAD}>
        <div>
          <h3 style={H3}>Why the Authenticity Score Was Lowered</h3>
          <p style={SUB}>
            Each red flag below is backed by extracted source records and deducts deterministically from a 100-point authenticity baseline.
          </p>
        </div>
        <div style={WATERFALL_SUMMARY}>
          <span>100 base</span>
          <span style={{ color: "var(--red)", fontWeight: 700 }}>
            −{totalDeducted} pts
          </span>
          <span style={{ color: "var(--ink)", fontWeight: 700 }}>
            = {remaining} / 100
          </span>
        </div>
      </div>

      {/* Full-width score deduction bar */}
      <div style={WATERFALL_BAR} aria-label="Score deduction breakdown">
        {remaining > 0 ? (
          <div
            style={{ width: `${remaining}%`, background: "var(--green)" }}
            title={`Remaining authenticity: ${remaining}/100`}
          />
        ) : null}
        {findings.map((f, idx) => {
          const pts = penaltyFor(f.severity);
          return (
            <div
              key={`${f.code}-wf-${idx}`}
              style={{
                width: `${pts}%`,
                background: f.severity === "high" ? "var(--red)" : "var(--amber)",
              }}
              title={`${findingTitle(f.code)}: −${pts} pts`}
            />
          );
        })}
      </div>

      {/* Full-width per-flag forensic rows with REAL extracted evidence visuals */}
      <div style={FLAG_LIST}>
        {findings.map((finding, idx) => {
          const pts = penaltyFor(finding.severity);
          const matched = finding.evidence_ids
            .map((id) => byId.get(String(id)))
            .filter((e): e is ForensicEvent => Boolean(e));
          const isHigh = finding.severity === "high";

          return (
            <article key={`${finding.code}-${idx}`} style={FLAG_ROW}>
              <div style={FLAG_EXPLAIN}>
                <div style={FLAG_META_ROW}>
                  <span style={PLATFORM_TAG}>{findingArea(finding.code)}</span>
                  <span
                    style={{
                      ...PTS_TAG,
                      color: isHigh ? "var(--red)" : "var(--amber)",
                      background: isHigh
                        ? "rgba(162, 46, 31, 0.08)"
                        : "rgba(138, 90, 18, 0.1)",
                    }}
                  >
                    −{pts} pts · {finding.severity}
                  </span>
                </div>
                <h4 style={FLAG_TITLE}>{findingTitle(finding.code)}</h4>
                <p style={FLAG_REASON}>{finding.reason}</p>
                {finding.alternative ? (
                  <p style={FLAG_ALT}>
                    <strong>Alternative to consider:</strong> {finding.alternative}
                  </p>
                ) : null}
              </div>

              <div style={FLAG_PROOF}>
                {finding.code === "cp_burst_ac_rate" ? (
                  <BurstEvidence matched={matched} />
                ) : finding.code === "duplicate_delivery" ? (
                  <DuplicateEvidence matched={matched} />
                ) : finding.code === "unmodified_fork" ? (
                  <ForkEvidence matched={matched} allEvents={events} />
                ) : (
                  <GenericEvidence matched={matched} />
                )}
              </div>
            </article>
          );
        })}
      </div>
    </section>
  );
}

const PANEL: CSSProperties = {
  padding: "24px 28px",
  borderRadius: "var(--radius-card)",
  background: "var(--white)",
  border: "1px solid var(--hairline)",
  boxShadow: "var(--shadow-card)",
  display: "flex",
  flexDirection: "column",
  gap: 18,
};

const TOP_HEAD: CSSProperties = {
  display: "flex",
  flexWrap: "wrap",
  alignItems: "flex-start",
  justifyContent: "space-between",
  gap: 12,
};

const H3: CSSProperties = {
  margin: 0,
  fontSize: 17,
  lineHeight: "24px",
  fontWeight: 600,
  color: "var(--ink)",
};

const SUB: CSSProperties = {
  margin: "4px 0 0",
  fontSize: 13,
  lineHeight: "19px",
  color: "var(--ink-soft)",
};

const WATERFALL_SUMMARY: CSSProperties = {
  display: "inline-flex",
  alignItems: "center",
  gap: 8,
  fontSize: 13,
  color: "var(--ink-soft)",
  fontVariantNumeric: "tabular-nums",
};

const WATERFALL_BAR: CSSProperties = {
  display: "flex",
  height: 9,
  borderRadius: 999,
  overflow: "hidden",
  background: "var(--wash)",
  gap: 2,
};

const FLAG_LIST: CSSProperties = {
  display: "flex",
  flexDirection: "column",
};

const FLAG_ROW: CSSProperties = {
  display: "grid",
  gridTemplateColumns: "minmax(260px, 0.9fr) minmax(360px, 1.35fr)",
  gap: 24,
  padding: "20px 0",
  borderTop: "1px solid var(--hairline)",
  alignItems: "start",
};

const FLAG_EXPLAIN: CSSProperties = {
  display: "flex",
  flexDirection: "column",
  gap: 6,
  minWidth: 0,
};

const FLAG_META_ROW: CSSProperties = {
  display: "flex",
  alignItems: "center",
  gap: 8,
  flexWrap: "wrap",
};

const PLATFORM_TAG: CSSProperties = {
  fontSize: 11,
  fontWeight: 700,
  letterSpacing: "0.07em",
  textTransform: "uppercase",
  color: "var(--ink-soft)",
};

const PTS_TAG: CSSProperties = {
  display: "inline-flex",
  alignItems: "center",
  padding: "2px 8px",
  borderRadius: 999,
  fontSize: 11,
  fontWeight: 700,
  textTransform: "capitalize",
  fontVariantNumeric: "tabular-nums",
};

const FLAG_TITLE: CSSProperties = {
  margin: "2px 0 0",
  fontSize: 16,
  lineHeight: "22px",
  fontWeight: 600,
  color: "var(--ink)",
};

const FLAG_REASON: CSSProperties = {
  margin: 0,
  fontSize: 14,
  lineHeight: "21px",
  color: "var(--ink)",
};

const FLAG_ALT: CSSProperties = {
  margin: "4px 0 0",
  fontSize: 12.5,
  lineHeight: "18px",
  color: "var(--ink-soft)",
};

const FLAG_PROOF: CSSProperties = {
  minWidth: 0,
};

const PROOF_BOX: CSSProperties = {
  padding: "12px 14px",
  borderRadius: 10,
  background: "var(--paper)",
  border: "1px solid var(--hairline)",
};

const PROOF_HEAD: CSSProperties = {
  display: "flex",
  flexWrap: "wrap",
  alignItems: "center",
  justifyContent: "space-between",
  gap: 8,
  marginBottom: 8,
};

const PROOF_LABEL: CSSProperties = {
  fontSize: 11,
  fontWeight: 700,
  letterSpacing: "0.06em",
  textTransform: "uppercase",
  color: "var(--ink-soft)",
};

const PROOF_STAT: CSSProperties = {
  fontSize: 12,
  color: "var(--ink-soft)",
  fontVariantNumeric: "tabular-nums",
};

const TABLE: CSSProperties = {
  width: "100%",
  borderCollapse: "collapse",
  fontSize: 12.5,
};

const TH: CSSProperties = {
  textAlign: "left",
  padding: "6px 8px 6px 0",
  borderBottom: "1px solid var(--hairline)",
  fontSize: 11,
  fontWeight: 600,
  color: "var(--ink-soft)",
};

const TD: CSSProperties = {
  padding: "6px 8px 6px 0",
  borderBottom: "1px solid rgba(226, 230, 227, 0.55)",
  color: "var(--ink)",
};

const TD_MONO: CSSProperties = {
  ...TD,
  fontFamily: "var(--mono)",
  fontSize: 12,
  fontVariantNumeric: "tabular-nums",
};

const MINI_TRACK: CSSProperties = {
  width: "100%",
  minWidth: 64,
  height: 6,
  borderRadius: 999,
  background: "var(--wash)",
  overflow: "hidden",
};

const EMPTY_PROOF: CSSProperties = {
  margin: 0,
  fontSize: 13,
  color: "var(--ink-soft)",
};
