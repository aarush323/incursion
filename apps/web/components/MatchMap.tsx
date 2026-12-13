'use client';

import { Info, Target } from 'lucide-react';
import styles from './editor.module.css';

export type MatchMapRow = {
  skill: string;
  target: number;
  weight: number;
  level: number | null;
  points: number;
};

export type MatchMapProps = {
  rows: MatchMapRow[];
  onSelect?: (skill: string) => void;
};

const CANONICAL_ORDER: readonly string[] = [
  'debugging',
  'automated_testing',
  'backend_delivery',
  'caching',
  'sql',
  'algorithms',
  'ml_experimentation',
  'reproducibility',
  'collaboration',
  'release_engineering',
];

const SKILL_LABELS: Record<string, string> = {
  debugging: 'Debugging',
  automated_testing: 'Automated testing',
  backend_delivery: 'Backend delivery',
  caching: 'Caching',
  sql: 'SQL',
  algorithms: 'Algorithms',
  ml_experimentation: 'ML experimentation',
  reproducibility: 'Reproducibility',
  collaboration: 'Collaboration',
  release_engineering: 'Release engineering',
};

const AXIS = [0, 1, 2, 3, 4];

function skillIndex(skill: string): number {
  const i = CANONICAL_ORDER.indexOf(skill);
  return i === -1 ? Number.MAX_SAFE_INTEGER : i;
}

function labelFor(skill: string): string {
  return SKILL_LABELS[skill] ?? skill;
}

function fmt(n: number): string {
  const rounded = Math.round(n * 10) / 10;
  return rounded.toFixed(1);
}

function clamp04(n: number): number {
  return Math.min(Math.max(n, 0), 4);
}

function lanePct(level: number): string {
  return `${(clamp04(level) / 4) * 100}%`;
}

function Lane({
  target,
  level,
  muted = false,
}: {
  target: number;
  level: number | null;
  muted?: boolean;
}) {
  const tp = lanePct(target);
  const connector =
    level === null
      ? null
      : {
          left: lanePct(Math.min(target, level)),
          width: `calc(${lanePct(Math.max(target, level))} - ${lanePct(
            Math.min(target, level),
          )})`,
        };
  return (
    <span className={styles.mmLane} aria-hidden="true">
      <span className={styles.mmTrack} />
      {AXIS.map((t) => (
        <span key={t} className={styles.mmTick} style={{ left: lanePct(t) }}>
          <span className={styles.mmTickMark} />
          <span className={styles.mmTickLabel}>{t}</span>
        </span>
      ))}
      <span
        className={
          muted ? `${styles.mmDiamond} ${styles.mmMuted}` : styles.mmDiamond
        }
        style={{ left: tp }}
      />
      {level !== null && connector !== null && (
        <>
          <span
            className={styles.mmConnector}
            style={{ left: connector.left, width: connector.width }}
          />
          <span className={styles.mmDot} style={{ left: lanePct(level) }} />
        </>
      )}
    </span>
  );
}

export default function MatchMap({ rows, onSelect }: MatchMapProps) {
  const sorted = [...rows].sort(
    (a, b) =>
      b.weight - a.weight ||
      skillIndex(a.skill) - skillIndex(b.skill) ||
      a.skill.localeCompare(b.skill),
  );
  const known = sorted.filter((r) => r.level !== null);
  const unknown = sorted.filter((r) => r.level === null);

  const points = known.reduce((s, r) => s + r.points, 0);
  const coverage = known.reduce((s, r) => s + r.weight, 0);
  const complete = coverage >= 100;

  if (sorted.length === 0) {
    return (
      <div className={styles.mmRoot}>
        <p className={styles.mmEmpty}>
          <Target size={16} aria-hidden="true" />
          No requirements to map on this role version.
        </p>
      </div>
    );
  }

  return (
    <div className={styles.mmRoot}>
      <header className={styles.mmHeader}>
        <div className={styles.mmMetric}>
          <span className={styles.mmMetricValue}>{fmt(points)}</span>
          <span className={styles.mmMetricLabel}>confirmed points</span>
        </div>
        <div className={styles.mmMetric}>
          <span className={styles.mmMetricValue}>{coverage}%</span>
          <span className={styles.mmMetricLabel}>evidence coverage</span>
        </div>
        <div className={styles.mmRange}>
          <span className={styles.mmRangeValue}>
            {complete
              ? `Complete · ${fmt(points)} / 100`
              : `Possible range ${fmt(points)}–${fmt(
                  points + (100 - coverage),
                )} / 100`}
          </span>
          {!complete && (
            <span className={styles.mmRangeNote}>
              Unknowns could add up to {100 - coverage} points. This bound is
              not a confidence interval.
            </span>
          )}
        </div>
      </header>

      <div className={styles.mmLegend}>
        <span className={styles.mmLegendItem}>
          <span className={styles.mmDiamondStatic} aria-hidden="true" />
          JD target
        </span>
        <span className={styles.mmLegendItem}>
          <span className={styles.mmDotStatic} aria-hidden="true" />
          Demonstrated level
        </span>
        <span className={styles.mmLegendItem}>Axis: evidence depth 0–4</span>
        {onSelect !== undefined && (
          <span className={styles.mmLegendItem}>
            Select a requirement to open its evidence.
          </span>
        )}
      </div>

      <ul className={styles.mmRows}>
        {known.map((row) => {
          const label = labelFor(row.skill);
          const aria = `${label} — target level ${row.target}, demonstrated level ${row.level}, weight ${row.weight}, ${fmt(
            row.points,
          )} points${onSelect ? '. Select for evidence details.' : ''}`;
          const content = (
            <>
              <span className={styles.mmMeta}>
                <span className={styles.mmName}>{label}</span>
                <span className={styles.mmSub}>
                  Weight {row.weight} · Target {row.target}
                </span>
              </span>
              <Lane target={row.target} level={row.level} />
              <span className={styles.mmContribution}>
                +{fmt(row.points)}
              </span>
            </>
          );
          return (
            <li key={row.skill} className={styles.mmRowItem}>
              {onSelect ? (
                <button
                  type="button"
                  className={styles.mmRowBtn}
                  aria-label={aria}
                  aria-haspopup="dialog"
                  onClick={() => onSelect(row.skill)}
                >
                  {content}
                </button>
              ) : (
                <div className={styles.mmRow}>{content}</div>
              )}
            </li>
          );
        })}
      </ul>

      {unknown.length > 0 && (
        <div className={styles.mmUnknownSection}>
          <h3 className={styles.mmSectionTitle}>No demonstrated level</h3>
          <p className={styles.mmSectionNote}>
            No permitted, attributable evidence for these requirements. No
            points are shown and none are assumed.
          </p>
          <ul className={styles.mmRows}>
            {unknown.map((row) => {
              const label = labelFor(row.skill);
              const aria = `${label} — target level ${row.target}, no demonstrated level, weight ${row.weight}${
                onSelect ? '. Select for evidence details.' : ''
              }`;
              const content = (
                <>
                  <span className={styles.mmMeta}>
                    <span className={styles.mmName}>{label}</span>
                    <span className={styles.mmSub}>
                      Weight {row.weight} · Target {row.target}
                    </span>
                  </span>
                  <Lane target={row.target} level={null} muted />
                  <span className={styles.mmUnknownBadge}>Unknown</span>
                </>
              );
              return (
                <li key={row.skill} className={styles.mmRowItem}>
                  {onSelect ? (
                    <button
                      type="button"
                      className={styles.mmRowBtn}
                      aria-label={aria}
                      aria-haspopup="dialog"
                      onClick={() => onSelect(row.skill)}
                    >
                      {content}
                    </button>
                  ) : (
                    <div className={styles.mmRow}>{content}</div>
                  )}
                </li>
              );
            })}
          </ul>
        </div>
      )}

      <p className={styles.mmFootnote}>
        <Info size={14} aria-hidden="true" />
        Levels are evidence depth, not career seniority. Contribution is weight
        × attainment.
      </p>

      <table className={styles.srOnly}>
        <caption>Match map data</caption>
        <thead>
          <tr>
            <th scope="col">Skill</th>
            <th scope="col">Weight</th>
            <th scope="col">Target level</th>
            <th scope="col">Demonstrated level</th>
            <th scope="col">Points</th>
          </tr>
        </thead>
        <tbody>
          {sorted.map((row) => (
            <tr key={row.skill}>
              <td>{labelFor(row.skill)}</td>
              <td>{row.weight}</td>
              <td>{row.target}</td>
              <td>{row.level === null ? 'No demonstrated level' : row.level}</td>
              <td>{row.level === null ? '—' : fmt(row.points)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
