"use client";

import { useMemo } from "react";
import type { CSSProperties } from "react";
import { sourceName } from "../lib/api";

type RawEvent = {
  source: string;
  stream: string;
  occurred_at: string | null;
  authority?: string;
  ownership?: string;
  facts?: Record<string, unknown>;
};

type SkillRow = {
  name: string;
  level: number;
  independent_count: number;
};

type UnitRow = {
  skill: string;
  family: string;
  independent: boolean;
};

export default function EvidenceVisuals({
  events,
  units,
  skills,
  independentUnits,
}: {
  events: RawEvent[];
  units: UnitRow[];
  skills?: SkillRow[];
  independentUnits?: number;
}) {
  const analytics = useMemo(() => {
    let cfTotal = 0;
    let cfSubs = 0;
    let cfAccepted = 0;
    let cfContests = 0;
    let cfMaxDiff = 0;
    const diffBuckets = { "800–1100": 0, "1200–1500": 0, "1600–1900": 0, "2000+": 0 };

    let ghTotal = 0;
    let ghRepos = 0;
    let ghForks = 0;
    let ghPrs = 0;
    let ghMerged = 0;
    let ghReviews = 0;
    let ghChecks = 0;
    let ghChecksPass = 0;

    const months = new Map<string, { cf: number; gh: number; other: number; total: number }>();

    for (const ev of events) {
      const f = ev.facts ?? {};
      if (ev.source === "codeforces") {
        cfTotal += 1;
        if (ev.stream === "submissions") {
          cfSubs += 1;
          const ok = f.verdict === "accepted" || f.verdict === "OK" || f.accepted === true;
          if (ok) {
            cfAccepted += 1;
            const d = Number(f.difficulty ?? f.rating ?? 0);
            if (Number.isFinite(d) && d > 0) {
              cfMaxDiff = Math.max(cfMaxDiff, d);
              if (d < 1200) diffBuckets["800–1100"] += 1;
              else if (d < 1600) diffBuckets["1200–1500"] += 1;
              else if (d < 2000) diffBuckets["1600–1900"] += 1;
              else diffBuckets["2000+"] += 1;
            }
          }
        } else if (ev.stream === "ratings") {
          cfContests += 1;
        }
      } else if (ev.source === "github") {
        ghTotal += 1;
        if (ev.stream === "projects") {
          ghRepos += 1;
          if (f.fork === true || f.is_fork === true) ghForks += 1;
        } else if (ev.stream === "changes") {
          ghPrs += 1;
          if (f.state === "merged" || f.merged === true) ghMerged += 1;
        } else if (ev.stream === "reviews") {
          ghReviews += 1;
        } else if (ev.stream === "checks") {
          ghChecks += 1;
          if (f.result === "pass" || f.conclusion === "success" || f.passed === true) {
            ghChecksPass += 1;
          }
        }
      }

      if (ev.occurred_at && ev.occurred_at.length >= 7) {
        const ym = ev.occurred_at.slice(0, 7);
        const cur = months.get(ym) ?? { cf: 0, gh: 0, other: 0, total: 0 };
        cur.total += 1;
        if (ev.source === "codeforces") cur.cf += 1;
        else if (ev.source === "github") cur.gh += 1;
        else cur.other += 1;
        months.set(ym, cur);
      }
    }

    const timeline = [...months.entries()]
      .sort(([a], [b]) => a.localeCompare(b))
      .slice(-14);
    const maxMonth = Math.max(1, ...timeline.map(([, v]) => v.total));
    const maxDiffBucket = Math.max(1, ...Object.values(diffBuckets));

    return {
      cf: { total: cfTotal, subs: cfSubs, accepted: cfAccepted, contests: cfContests, maxDiff: cfMaxDiff, diffBuckets, maxDiffBucket },
      gh: { total: ghTotal, repos: ghRepos, forks: ghForks, prs: ghPrs, merged: ghMerged, reviews: ghReviews, checks: ghChecks, checksPass: ghChecksPass },
      timeline,
      maxMonth,
      totalEvents: events.length,
      independentCount: independentUnits ?? units.filter((u) => u.independent).length,
      sources: [...new Set(events.map((e) => e.source))],
    };
  }, [events, units, independentUnits]);

  if (analytics.totalEvents === 0) return null;

  const cfRate = analytics.cf.subs > 0 ? Math.round((analytics.cf.accepted / analytics.cf.subs) * 100) : 0;
  const ghCiRate = analytics.gh.checks > 0 ? Math.round((analytics.gh.checksPass / analytics.gh.checks) * 100) : 0;

  return (
    <section aria-label="Evidence telemetry and activity cadence" style={SECTION}>
      <div style={TOP_GRID}>
        {/* Card 1: Verified Skill Depth */}
        {skills && skills.length > 0 ? (
          <div style={CARD}>
            <div style={CARD_HEAD}>
              <h3 style={H3}>Verified Skill Depth</h3>
              <span style={META}>{analytics.independentCount} independent units</span>
            </div>
            <div style={STACK}>
              {skills.map((sk) => {
                const pct = Math.min(100, Math.max(12, sk.level * 25));
                return (
                  <div key={sk.name} style={{ display: "flex", flexDirection: "column", gap: 6 }}>
                    <div style={{ display: "flex", justifyContent: "space-between", alignItems: "baseline" }}>
                      <span style={{ fontSize: 14, fontWeight: 600, color: "var(--ink)" }}>{sk.name}</span>
                      <span style={{ fontSize: 12.5, color: "var(--ink-soft)", fontVariantNumeric: "tabular-nums" }}>
                        <strong style={{ color: "var(--blue)" }}>L{sk.level}</strong>/4 · {sk.independent_count} units
                      </span>
                    </div>
                    <div style={TRACK}>
                      <div style={{ width: `${pct}%`, height: "100%", background: "var(--blue)", borderRadius: 999 }} />
                    </div>
                  </div>
                );
              })}
            </div>
          </div>
        ) : null}

        {/* Card 2: Codeforces Telemetry + Difficulty Distribution */}
        {analytics.cf.total > 0 ? (
          <div style={CARD}>
            <div style={CARD_HEAD}>
              <h3 style={H3}>Codeforces Telemetry</h3>
              <span style={META}>{analytics.cf.total} records</span>
            </div>
            <div style={KPI_PAIR}>
              <div>
                <div style={BIG_NUM}>{cfRate}%</div>
                <div style={KPI_LBL}>
                  Accepted ({analytics.cf.accepted}/{analytics.cf.subs})
                </div>
              </div>
              <div>
                <div style={BIG_NUM}>{analytics.cf.maxDiff || "—"}</div>
                <div style={KPI_LBL}>
                  Peak problem · {analytics.cf.contests} contests
                </div>
              </div>
            </div>
            <div style={{ marginTop: 6 }}>
              <div style={MINI_LABEL}>Accepted problems by difficulty tier</div>
              <div style={TIER_LIST}>
                {Object.entries(analytics.cf.diffBuckets).map(([tier, count]) => (
                  <div key={tier} style={TIER_ROW}>
                    <span style={TIER_KEY}>{tier}</span>
                    <div style={TRACK}>
                      <div
                        style={{
                          width: `${count > 0 ? Math.max(6, Math.round((count / analytics.cf.maxDiffBucket) * 100)) : 0}%`,
                          height: "100%",
                          background: "var(--blue)",
                          borderRadius: 999,
                        }}
                      />
                    </div>
                    <span style={TIER_VAL}>{count}</span>
                  </div>
                ))}
              </div>
            </div>
          </div>
        ) : null}

        {/* Card 3: GitHub Engineering Telemetry */}
        {analytics.gh.total > 0 ? (
          <div style={CARD}>
            <div style={CARD_HEAD}>
              <h3 style={H3}>GitHub Telemetry</h3>
              <span style={META}>{analytics.gh.total} records</span>
            </div>
            <div style={KPI_PAIR}>
              <div>
                <div style={BIG_NUM}>{analytics.gh.merged}</div>
                <div style={KPI_LBL}>
                  Merged PRs (of {analytics.gh.prs})
                </div>
              </div>
              <div>
                <div style={BIG_NUM}>{ghCiRate}%</div>
                <div style={KPI_LBL}>
                  CI pass ({analytics.gh.checksPass}/{analytics.gh.checks})
                </div>
              </div>
            </div>
            <div style={STAT_ROWS}>
              <div style={STAT_ROW}>
                <span>Repositories scanned</span>
                <strong>{analytics.gh.repos} ({analytics.gh.forks} forks)</strong>
              </div>
              <div style={STAT_ROW}>
                <span>Peer code reviews</span>
                <strong>{analytics.gh.reviews}</strong>
              </div>
              <div style={STAT_ROW}>
                <span>CI test runs verified</span>
                <strong>{analytics.gh.checks}</strong>
              </div>
            </div>
          </div>
        ) : null}
      </div>

      {/* Full-width Monthly Activity Cadence Chart */}
      {analytics.timeline.length > 1 ? (
        <div style={CARD}>
          <div style={CARD_HEAD}>
            <div>
              <h3 style={H3}>Monthly Activity Cadence Across Platforms</h3>
              <p style={SUB}>
                Real timestamped activity volume ({analytics.sources.map(sourceName).join(" + ")}). Peak burst months are highlighted in terracotta.
              </p>
            </div>
            <div style={LEGEND}>
              <span style={LEGEND_ITEM}>
                <span style={{ ...DOT, background: "var(--blue)" }} /> Codeforces
              </span>
              <span style={LEGEND_ITEM}>
                <span style={{ ...DOT, background: "var(--ink)" }} /> GitHub
              </span>
              <span style={LEGEND_ITEM}>
                <span style={{ ...DOT, background: "var(--accent)" }} /> Peak burst
              </span>
            </div>
          </div>

          <div style={CHART_AREA}>
            {analytics.timeline.map(([ym, bucket]) => {
              const totalPct = Math.max(6, Math.round((bucket.total / analytics.maxMonth) * 100));
              const isSpike = bucket.total >= analytics.maxMonth * 0.85 && bucket.total >= 50;
              const cfShare = bucket.total > 0 ? Math.round((bucket.cf / bucket.total) * 100) : 0;
              return (
                <div
                  key={ym}
                  style={BAR_COL}
                  title={`${ym}: ${bucket.total} total (${bucket.cf} Codeforces, ${bucket.gh} GitHub)`}
                >
                  <span style={BAR_NUM}>{bucket.total}</span>
                  <div style={BAR_SHELL}>
                    <div
                      style={{
                        width: "100%",
                        height: `${totalPct}%`,
                        display: "flex",
                        flexDirection: "column",
                        justifyContent: "flex-end",
                        borderRadius: "4px 4px 0 0",
                        overflow: "hidden",
                      }}
                    >
                      {isSpike ? (
                        <div style={{ width: "100%", height: "100%", background: "var(--accent)" }} />
                      ) : (
                        <>
                          {bucket.gh > 0 ? (
                            <div style={{ width: "100%", height: `${100 - cfShare}%`, background: "var(--ink)" }} />
                          ) : null}
                          {bucket.cf > 0 ? (
                            <div style={{ width: "100%", height: `${cfShare}%`, background: "var(--blue)" }} />
                          ) : null}
                        </>
                      )}
                    </div>
                  </div>
                  <span style={BAR_LBL}>{ym}</span>
                </div>
              );
            })}
          </div>
        </div>
      ) : null}
    </section>
  );
}

const SECTION: CSSProperties = {
  display: "flex",
  flexDirection: "column",
  gap: 18,
};

const TOP_GRID: CSSProperties = {
  display: "grid",
  gridTemplateColumns: "repeat(auto-fit, minmax(290px, 1fr))",
  gap: 18,
};

const CARD: CSSProperties = {
  padding: "22px 24px",
  borderRadius: "var(--radius-card)",
  background: "var(--white)",
  border: "1px solid var(--hairline)",
  boxShadow: "var(--shadow-card)",
  display: "flex",
  flexDirection: "column",
  gap: 16,
};

const CARD_HEAD: CSSProperties = {
  display: "flex",
  flexWrap: "wrap",
  alignItems: "baseline",
  justifyContent: "space-between",
  gap: 8,
};

const H3: CSSProperties = {
  margin: 0,
  fontSize: 16,
  lineHeight: "22px",
  fontWeight: 600,
  color: "var(--ink)",
};

const SUB: CSSProperties = {
  margin: "4px 0 0",
  fontSize: 13,
  color: "var(--ink-soft)",
};

const META: CSSProperties = {
  fontSize: 12,
  color: "var(--ink-soft)",
  fontVariantNumeric: "tabular-nums",
};

const STACK: CSSProperties = {
  display: "flex",
  flexDirection: "column",
  gap: 16,
};

const KPI_PAIR: CSSProperties = {
  display: "grid",
  gridTemplateColumns: "1fr 1fr",
  gap: 16,
  paddingBottom: 14,
  borderBottom: "1px solid var(--hairline)",
};

const BIG_NUM: CSSProperties = {
  fontFamily: "var(--serif)",
  fontSize: 34,
  lineHeight: "34px",
  color: "var(--ink)",
  fontVariantNumeric: "tabular-nums",
};

const KPI_LBL: CSSProperties = {
  marginTop: 4,
  fontSize: 12,
  color: "var(--ink-soft)",
};

const MINI_LABEL: CSSProperties = {
  fontSize: 11,
  fontWeight: 600,
  textTransform: "uppercase",
  letterSpacing: "0.06em",
  color: "var(--ink-soft)",
  marginBottom: 8,
};

const TIER_LIST: CSSProperties = {
  display: "flex",
  flexDirection: "column",
  gap: 8,
};

const TIER_ROW: CSSProperties = {
  display: "grid",
  gridTemplateColumns: "74px 1fr 32px",
  alignItems: "center",
  gap: 10,
};

const TIER_KEY: CSSProperties = {
  fontSize: 12,
  color: "var(--ink-soft)",
  fontVariantNumeric: "tabular-nums",
};

const TIER_VAL: CSSProperties = {
  fontSize: 12,
  fontWeight: 600,
  color: "var(--ink)",
  textAlign: "right",
  fontVariantNumeric: "tabular-nums",
};

const TRACK: CSSProperties = {
  height: 7,
  borderRadius: 999,
  background: "var(--wash)",
  overflow: "hidden",
};

const STAT_ROWS: CSSProperties = {
  display: "flex",
  flexDirection: "column",
  gap: 8,
};

const STAT_ROW: CSSProperties = {
  display: "flex",
  justifyContent: "space-between",
  fontSize: 13,
  color: "var(--ink-soft)",
  paddingTop: 6,
  borderTop: "1px solid rgba(226, 230, 227, 0.55)",
};

const LEGEND: CSSProperties = {
  display: "inline-flex",
  alignItems: "center",
  gap: 14,
  fontSize: 12,
  color: "var(--ink-soft)",
};

const LEGEND_ITEM: CSSProperties = {
  display: "inline-flex",
  alignItems: "center",
  gap: 6,
};

const DOT: CSSProperties = {
  width: 8,
  height: 8,
  borderRadius: 999,
};

const CHART_AREA: CSSProperties = {
  display: "grid",
  gridAutoFlow: "column",
  gridAutoColumns: "minmax(0, 1fr)",
  gap: 10,
  height: 170,
  alignItems: "end",
  paddingTop: 10,
};

const BAR_COL: CSSProperties = {
  display: "flex",
  flexDirection: "column",
  alignItems: "center",
  height: "100%",
  gap: 6,
};

const BAR_NUM: CSSProperties = {
  fontSize: 11,
  fontWeight: 600,
  color: "var(--ink-soft)",
  fontVariantNumeric: "tabular-nums",
};

const BAR_SHELL: CSSProperties = {
  flex: 1,
  width: "100%",
  maxWidth: 38,
  display: "flex",
  alignItems: "flex-end",
  background: "var(--wash)",
  borderRadius: 4,
  overflow: "hidden",
};

const BAR_LBL: CSSProperties = {
  fontSize: 11,
  color: "var(--ink-soft)",
  fontVariantNumeric: "tabular-nums",
};
