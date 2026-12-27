"use client";

import type { CSSProperties } from "react";

export type ScoreFinding = { severity: string };
export type ScoreSkill = { level: number; independent_count: number };

export function computeSkillScore(skills: ScoreSkill[]): number | null {
  if (skills.length === 0) return null;
  const sum = skills.reduce(
    (acc, s) => acc + Math.min(4, Math.max(0, s.level)) * 25,
    0,
  );
  return Math.round(sum / skills.length);
}

export function computeAuthenticityScore(findings: ScoreFinding[]): number {
  let penalty = 0;
  for (const f of findings) {
    if (f.severity === "high") penalty += 25;
    else if (f.severity === "medium") penalty += 12;
    else if (f.severity === "low") penalty += 5;
    else penalty += 8;
  }
  return Math.max(0, Math.min(100, 100 - penalty));
}

function ScoreDial({
  value,
  label,
  sublabel,
  color,
}: {
  value: number | null;
  label: string;
  sublabel: string;
  color: string;
}) {
  const size = 80;
  const stroke = 5.5;
  const r = (size - stroke) / 2;
  const c = 2 * Math.PI * r;
  const pct = value === null ? 0 : Math.max(0, Math.min(100, value));
  const offset = c - (pct / 100) * c;

  return (
    <div style={DIAL}>
      <div style={{ position: "relative", width: size, height: size, flex: "0 0 auto" }}>
        <svg width={size} height={size} viewBox={`0 0 ${size} ${size}`} aria-hidden="true">
          <circle
            cx={size / 2}
            cy={size / 2}
            r={r}
            fill="none"
            stroke="var(--hairline)"
            strokeWidth={stroke}
          />
          <circle
            cx={size / 2}
            cy={size / 2}
            r={r}
            fill="none"
            stroke={color}
            strokeWidth={stroke}
            strokeLinecap="round"
            strokeDasharray={c}
            strokeDashoffset={offset}
            transform={`rotate(-90 ${size / 2} ${size / 2})`}
          />
        </svg>
        <div style={DIAL_CENTER}>
          <span style={DIAL_NUM}>{value === null ? "—" : value}</span>
        </div>
      </div>
      <div style={{ minWidth: 0 }}>
        <div style={DIAL_LABEL}>{label}</div>
        <div style={DIAL_SUB}>{sublabel}</div>
      </div>
    </div>
  );
}

export default function Scoreboard({
  disposition,
  skills,
  findings,
  sources,
  records,
  independentUnits,
}: {
  disposition: string;
  skills?: ScoreSkill[];
  findings: ScoreFinding[];
  sources?: string[];
  records?: number;
  independentUnits?: number;
}) {
  const skillScore = skills ? computeSkillScore(skills) : null;
  const authScore = computeAuthenticityScore(findings);
  const highCount = findings.filter((f) => f.severity === "high").length;
  const medCount = findings.filter((f) => f.severity === "medium").length;

  const authColor =
    authScore >= 80
      ? "var(--green)"
      : authScore >= 50
        ? "var(--amber)"
        : "var(--red)";

  const statusMeta =
    disposition === "clear" && findings.length === 0
      ? {
          kicker: "Verified clear",
          color: "var(--green)",
          lead:
            skillScore !== null
              ? `Strong verified proof of work, `
              : `Clean authenticity record, `,
          emphasis: "no anomalies detected.",
        }
      : disposition === "flagged" || highCount > 0
        ? {
            kicker: "Flagged for human review",
            color: "var(--red)",
            lead:
              skillScore !== null
                ? `Strong technical output, `
                : `${findings.length} integrity flag${findings.length === 1 ? "" : "s"} found — `,
            emphasis:
              skillScore !== null
                ? `but ${findings.length} flag${findings.length === 1 ? "" : "s"} require live verification.`
                : "verify authorship live.",
          }
        : {
            kicker: "Review recommended",
            color: "var(--amber)",
            lead: `${findings.length} item${findings.length === 1 ? "" : "s"} found, `,
            emphasis: "confirmation recommended.",
          };

  const flagSummary =
    findings.length === 0
      ? "Clean record"
      : [
          highCount > 0 ? `${highCount} high` : null,
          medCount > 0 ? `${medCount} medium` : null,
          findings.length - highCount - medCount > 0
            ? `${findings.length - highCount - medCount} low`
            : null,
        ]
          .filter(Boolean)
          .join(" · ");

  const metaParts = [
    sources && sources.length > 0 ? sources.join(" & ") : null,
    records !== undefined ? `${records.toLocaleString()} records` : null,
    independentUnits !== undefined && independentUnits > 0
      ? `${independentUnits.toLocaleString()} verified units`
      : null,
  ].filter(Boolean);

  return (
    <section aria-label="Executive score and verdict" style={CARD}>
      <div style={LEFT}>
        <span style={{ ...KICKER, color: statusMeta.color }}>
          <span style={{ ...RULE, background: statusMeta.color }} aria-hidden="true" />
          {statusMeta.kicker}
        </span>
        <h3 style={HEADLINE}>
          {statusMeta.lead}
          <em style={EMPHASIS}>{statusMeta.emphasis}</em>
        </h3>
        {metaParts.length > 0 ? (
          <p style={META}>{metaParts.join("  ·  ")}</p>
        ) : null}
      </div>

      <div style={DIALS}>
        {skills !== undefined ? (
          <ScoreDial
            value={skillScore}
            label="Skill depth"
            sublabel={
              skills.length > 0
                ? `${skills.length} verified skill${skills.length === 1 ? "" : "s"}`
                : "None yet"
            }
            color="var(--blue)"
          />
        ) : null}
        {skills !== undefined ? <div style={DIVIDER} aria-hidden="true" /> : null}
        <ScoreDial
          value={authScore}
          label="Authenticity"
          sublabel={flagSummary}
          color={authColor}
        />
      </div>
    </section>
  );
}

const CARD: CSSProperties = {
  display: "flex",
  flexWrap: "wrap",
  alignItems: "center",
  justifyContent: "space-between",
  gap: 28,
  padding: "24px 28px",
  borderRadius: "var(--radius-card)",
  background: "var(--white)",
  border: "1px solid var(--hairline)",
  boxShadow: "var(--shadow-card)",
};

const LEFT: CSSProperties = {
  display: "flex",
  flexDirection: "column",
  gap: 8,
  flex: "1 1 340px",
  minWidth: 0,
};

const KICKER: CSSProperties = {
  display: "inline-flex",
  alignItems: "center",
  gap: 10,
  fontSize: 11,
  lineHeight: "14px",
  fontWeight: 600,
  letterSpacing: "0.1em",
  textTransform: "uppercase",
};

const RULE: CSSProperties = {
  display: "inline-block",
  width: 22,
  height: 1.5,
};

const HEADLINE: CSSProperties = {
  margin: 0,
  fontFamily: "var(--sans)",
  fontSize: 22,
  lineHeight: "30px",
  fontWeight: 600,
  color: "var(--ink)",
  letterSpacing: "-0.02em",
};

const EMPHASIS: CSSProperties = {
  fontFamily: "var(--serif)",
  fontStyle: "italic",
  fontWeight: 400,
  fontSize: 26,
  letterSpacing: "-0.005em",
  color: "var(--blue)",
};

const META: CSSProperties = {
  margin: "2px 0 0",
  fontSize: 13,
  lineHeight: "18px",
  color: "var(--ink-soft)",
  fontVariantNumeric: "tabular-nums",
};

const DIALS: CSSProperties = {
  display: "flex",
  flexWrap: "wrap",
  alignItems: "center",
  gap: 22,
};

const DIVIDER: CSSProperties = {
  width: 1,
  height: 52,
  background: "var(--hairline)",
};

const DIAL: CSSProperties = {
  display: "flex",
  alignItems: "center",
  gap: 14,
};

const DIAL_CENTER: CSSProperties = {
  position: "absolute",
  inset: 0,
  display: "flex",
  alignItems: "center",
  justifyContent: "center",
  fontVariantNumeric: "tabular-nums",
};

const DIAL_NUM: CSSProperties = {
  fontFamily: "var(--serif)",
  fontSize: 28,
  lineHeight: "28px",
  fontWeight: 400,
  color: "var(--ink)",
};

const DIAL_LABEL: CSSProperties = {
  fontSize: 13,
  lineHeight: "18px",
  fontWeight: 600,
  color: "var(--ink)",
};

const DIAL_SUB: CSSProperties = {
  fontSize: 12,
  lineHeight: "16px",
  color: "var(--ink-soft)",
  marginTop: 2,
};
