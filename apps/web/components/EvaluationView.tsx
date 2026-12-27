'use client'

import {useCallback, useEffect, useState} from 'react'
import {
  Activity,
  CircleAlert,
  FlaskConical,
  RefreshCw,
  ShieldCheck,
} from 'lucide-react'
import {ApiError, api, time} from '../lib/api'
import {Brand} from './Common'

const PATH = '/public/evaluation'

type ClassKey = 'genuine' | 'padded' | 'scripted'
type DispositionKey = 'clear' | 'review' | 'flagged' | 'insufficient'

type MetricKey =
  | 'decision_coverage'
  | 'selective_accuracy'
  | 'false_positive_rate'
  | 'flag_precision'
  | 'escape_rate'
  | 'review_burden'

type Rate = {
  numerator: number | null
  denominator: number | null
  rate: number | null
  wilson: [number, number] | null
}

type Matrix = Record<string, Record<string, number>>

type MetricSpec = {
  key: MetricKey
  title: string
  hint: string
  denominator: string
}

type Report = {
  profileCount: number | null
  classCounts: Record<string, number>
  manifestDigest: string | null
  policy: Record<string, string>
  holdout: {
    metrics: Record<MetricKey, Rate>
    matrix: Matrix
    submitted: number | null
    dispositions: Record<string, number>
  }
  baseline: {
    name: string
    definition: string
    thresholdSeconds: number | null
    metrics: Record<MetricKey, Rate>
    matrix: Matrix
  }
  challenge: {case: string; expected: string; disposition: string}[]
  checkedAt: string | null
}

const CLASSES: ClassKey[] = ['genuine', 'padded', 'scripted']
const DISPOSITIONS: DispositionKey[] = [
  'clear',
  'review',
  'flagged',
  'insufficient',
]

const CLASS_LABEL: Record<ClassKey, string> = {
  genuine: 'Genuine work',
  padded: 'Padded work',
  scripted: 'Scripted work',
}

const DISPOSITION_LABEL: Record<DispositionKey, string> = {
  clear: 'Clear',
  review: 'Review',
  flagged: 'Flagged',
  insufficient: 'Insufficient evidence',
}

const METRICS: MetricSpec[] = [
  {
    key: 'decision_coverage',
    title: 'Decision coverage',
    hint: 'Profiles the pipeline resolved on its own, as clear or flagged, without a human reviewer.',
    denominator: 'of all profiles',
  },
  {
    key: 'selective_accuracy',
    title: 'Selective accuracy',
    hint: 'Automatically decided profiles that reached the correct disposition.',
    denominator: 'of automatically decided',
  },
  {
    key: 'false_positive_rate',
    title: 'False positive rate',
    hint: 'Genuine profiles the pipeline flagged.',
    denominator: 'of genuine profiles',
  },
  {
    key: 'flag_precision',
    title: 'Flag precision',
    hint: 'Flagged profiles that were genuinely padded or scripted.',
    denominator: 'of flagged profiles',
  },
  {
    key: 'escape_rate',
    title: 'Escape rate',
    hint: 'Padded or scripted profiles the pipeline cleared.',
    denominator: 'of manipulated profiles',
  },
  {
    key: 'review_burden',
    title: 'Review burden',
    hint: 'Profiles routed to a human reviewer.',
    denominator: 'of all profiles',
  },
]

const METRIC_KEYS = METRICS.map((metric) => metric.key)

const STYLE = `
.evPaper{background:var(--white);border:1px solid var(--hairline);border-radius:var(--radius);overflow:hidden}
.evBand{height:clamp(72px,9vw,124px);background:url('/himalaya.png') center 55% / cover}
.evBody{padding:24px}
.evGrid{display:grid;grid-template-columns:repeat(auto-fit,minmax(210px,1fr));gap:12px;margin-top:18px}
.evCard{display:flex;flex-direction:column;gap:6px;padding:14px 16px;border:1px solid var(--hairline);border-radius:var(--radius);background:var(--paper)}
.evCardLabel{font-size:12px;line-height:16px;letter-spacing:.06em;text-transform:uppercase;color:var(--ink-soft)}
.evCardValue{font:400 34px/1.1 var(--serif);font-variant-numeric:tabular-nums;color:var(--ink)}
.evCardCounts{font-size:13px;line-height:18px;color:var(--ink);font-variant-numeric:tabular-nums}
.evCardHint{font-size:12px;line-height:17px;color:var(--ink-soft)}
.evScroll{overflow-x:auto;margin-top:12px}
.evTable{width:100%;border-collapse:collapse;font-size:14px;line-height:20px}
.evTable caption{text-align:left;color:var(--ink-soft);font-size:13px;line-height:18px;padding-bottom:8px}
.evTable th,.evTable td{padding:9px 12px;border-bottom:1px solid var(--hairline);text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap}
.evTable th:first-child,.evTable td:first-child{text-align:left;white-space:normal}
.evTable thead th{border-bottom:1px solid var(--line);color:var(--ink-soft);font-size:12px;line-height:16px;letter-spacing:.06em;text-transform:uppercase;font-weight:600}
.evTable tbody th{font-weight:600}
.evTable tfoot td,.evTable tfoot th{border-top:1px solid var(--line);border-bottom:0;font-weight:600}
.evNote{color:var(--ink-soft);font-size:13px;line-height:19px}
.evSection{margin-top:28px}
.evSection:first-child{margin-top:0}
.evSectionTitle{font-size:18px;line-height:26px;font-weight:600;margin:0 0 8px}
.evFacts{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:12px;margin-top:18px}
.evFact{display:flex;flex-direction:column;gap:2px;padding:12px 14px;border:1px solid var(--hairline);border-radius:var(--radius);background:var(--paper)}
.evFactLabel{color:var(--ink-soft);font-size:12px;line-height:16px;letter-spacing:.06em;text-transform:uppercase}
.evFactValue{font-weight:600;font-variant-numeric:tabular-nums;word-break:break-word}
.evDigest{font-family:var(--mono);font-size:11px;line-height:16px;color:var(--ink-soft);word-break:break-all}
@media (max-width:560px){
  .evBody{padding:18px 14px}
  .evGrid{grid-template-columns:1fr}
}
@media print{
  .evPaper{border-color:#999}
  .evBand{height:64px}
}
`

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

function num(value: unknown): number | null {
  return typeof value === 'number' && Number.isFinite(value) ? value : null
}

function text(value: unknown): string | null {
  return typeof value === 'string' && value.length > 0 ? value : null
}

function readInterval(value: unknown, scale: number): [number, number] | null {
  if (!Array.isArray(value) || value.length < 2) return null
  const low = num(value[0])
  const high = num(value[1])
  if (low === null || high === null) return null
  return [low * scale, high * scale]
}

/**
 * Accepts the published `{numerator, denominator, rate, wilson_interval}` shape
 * and close variants of it, so a differently shaped build still renders honestly
 * instead of showing blanks.
 */
function readRate(value: unknown): Rate {
  const blank: Rate = {
    numerator: null,
    denominator: null,
    rate: null,
    wilson: null,
  }
  if (typeof value === 'number') {
    return Number.isFinite(value)
      ? {...blank, rate: value > 1 ? value / 100 : value}
      : blank
  }
  if (!isRecord(value)) return blank
  const denominator =
    num(value.denominator) ?? num(value.total) ?? num(value.denominator_count)
  const numerator =
    num(value.numerator) ??
    num(value.count) ??
    (denominator !== null ? num(value.value) : null)
  let rate = num(value.rate) ?? num(value.percent) ?? num(value.percentage)
  if (rate === null && numerator !== null && denominator) {
    rate = numerator / denominator
  }
  if (rate === null) return {...blank, numerator, denominator}
  const scale = rate > 1 ? 0.01 : 1
  return {
    numerator,
    denominator,
    rate: rate * scale,
    wilson: readInterval(
      value.wilson_interval ?? value.wilson ?? value.interval ?? value.confidence_interval,
      scale,
    ),
  }
}

function readMetrics(value: unknown): Record<MetricKey, Rate> {
  const source = isRecord(value) ? value : {}
  const metrics = {} as Record<MetricKey, Rate>
  for (const key of METRIC_KEYS) {
    metrics[key] = readRate(source[key])
  }
  return metrics
}

function readMatrix(value: unknown): Matrix {
  const matrix: Matrix = {}
  if (!isRecord(value)) return matrix
  for (const [classKey, row] of Object.entries(value)) {
    const counts: Record<string, number> = {}
    if (isRecord(row)) {
      for (const [disposition, count] of Object.entries(row)) {
        const parsed = num(count)
        if (parsed !== null) counts[disposition] = parsed
      }
    }
    matrix[classKey] = counts
  }
  return matrix
}

function readCounts(value: unknown): Record<string, number> {
  const counts: Record<string, number> = {}
  if (!isRecord(value)) return counts
  for (const [key, count] of Object.entries(value)) {
    const parsed = num(count)
    if (parsed !== null) counts[key] = parsed
  }
  return counts
}

function readReport(payload: unknown): Report | null {
  if (!isRecord(payload)) return null
  const envelope = isRecord(payload.report) ? payload.report : payload
  const dataset = isRecord(envelope.dataset) ? envelope.dataset : {}
  const holdoutSource = isRecord(envelope.holdout) ? envelope.holdout : envelope
  const holdoutMetricsSource = isRecord(holdoutSource.metrics)
    ? holdoutSource.metrics
    : envelope
  const baselineSource = isRecord(envelope.baseline_comparison)
    ? envelope.baseline_comparison
    : isRecord(envelope.baseline)
      ? envelope.baseline
      : null
  const baselineMetricsSource = baselineSource && isRecord(baselineSource.metrics)
    ? baselineSource.metrics
    : baselineSource

  const policy: Record<string, string> = {}
  if (isRecord(envelope.policy)) {
    for (const [key, value] of Object.entries(envelope.policy)) {
      const parsed = text(value)
      if (parsed) policy[key] = parsed
    }
  }

  const challenge: Report['challenge'] = []
  if (Array.isArray(envelope.challenge)) {
    for (const entry of envelope.challenge) {
      if (!isRecord(entry)) continue
      const name = text(entry.case) ?? text(entry.name)
      if (!name) continue
      challenge.push({
        case: name,
        expected: text(entry.expected_route) ?? text(entry.expected) ?? '',
        disposition: text(entry.disposition) ?? text(entry.route) ?? '',
      })
    }
  }

  const submitted =
    num(
      isRecord(holdoutMetricsSource)
        ? (holdoutMetricsSource.submitted ?? holdoutMetricsSource.total)
        : null,
    ) ??
    num(dataset.profile_count) ??
    num(dataset.total_profiles)

  return {
    profileCount:
      num(dataset.profile_count) ??
      num(dataset.total_profiles) ??
      num(dataset.profiles) ??
      submitted,
    classCounts: readCounts(
      dataset.class_counts ?? dataset.classes ?? dataset.label_counts,
    ),
    manifestDigest:
      text(dataset.manifest_digest) ?? text(dataset.manifest) ?? null,
    policy,
    holdout: {
      metrics: readMetrics(holdoutMetricsSource),
      matrix: readMatrix(
        holdoutSource.confusion_matrix ?? holdoutSource.matrix ?? envelope.confusion_matrix,
      ),
      submitted,
      dispositions: readCounts(
        isRecord(holdoutMetricsSource) ? holdoutMetricsSource.dispositions : null,
      ),
    },
    baseline: {
      name:
        (baselineSource ? text(baselineSource.name) : null) ??
        policy.baseline ??
        'elapsed-time-only',
      definition: baselineSource ? text(baselineSource.definition) ?? '' : '',
      thresholdSeconds: baselineSource
        ? num(baselineSource.threshold_seconds) ?? num(baselineSource.threshold)
        : null,
      metrics: readMetrics(baselineMetricsSource),
      matrix: readMatrix(
        baselineSource
          ? baselineSource.confusion_matrix ?? baselineSource.matrix
          : null,
      ),
    },
    challenge,
    checkedAt: text(payload.checked_at) ?? text(envelope.checked_at),
  }
}

function percent(value: number | null): string {
  if (value === null) return '—'
  const scaled = Math.round(value * 1000) / 10
  return `${scaled.toFixed(1).replace(/\.0$/, '')}%`
}

function counts(rate: Rate, denominator: string): string {
  if (rate.numerator === null || rate.denominator === null) return '—'
  return `${rate.numerator} of ${rate.denominator} ${denominator}`
}

function MatrixTable({
  title,
  matrix,
  caption,
}: {
  title: string
  matrix: Matrix
  caption: string
}) {
  const classRows = CLASSES.filter((key) => matrix[key])
  if (classRows.length === 0) return null
  const columnTotals: Record<string, number> = {}
  for (const disposition of DISPOSITIONS) columnTotals[disposition] = 0
  let rowTotal = 0
  for (const classKey of classRows) {
    for (const disposition of DISPOSITIONS) {
      columnTotals[disposition] += matrix[classKey][disposition] ?? 0
    }
    rowTotal += DISPOSITIONS.reduce(
      (sum, disposition) => sum + (matrix[classKey][disposition] ?? 0),
      0,
    )
  }
  return (
    <section className="evSection" aria-label={title}>
      <h2 className="evSectionTitle">{title}</h2>
      <div className="evScroll">
        <table className="evTable">
          <caption>{caption}</caption>
          <thead>
            <tr>
              <th scope="col">True class</th>
              {DISPOSITIONS.map((disposition) => (
                <th key={disposition} scope="col">
                  {DISPOSITION_LABEL[disposition]}
                </th>
              ))}
              <th scope="col">Total</th>
            </tr>
          </thead>
          <tbody>
            {classRows.map((classKey) => {
              const total = DISPOSITIONS.reduce(
                (sum, disposition) => sum + (matrix[classKey][disposition] ?? 0),
                0,
              )
              return (
                <tr key={classKey}>
                  <th scope="row">{CLASS_LABEL[classKey]}</th>
                  {DISPOSITIONS.map((disposition) => (
                    <td key={disposition}>{matrix[classKey][disposition] ?? 0}</td>
                  ))}
                  <td>{total}</td>
                </tr>
              )
            })}
          </tbody>
          <tfoot>
            <tr>
              <th scope="row">Total</th>
              {DISPOSITIONS.map((disposition) => (
                <td key={disposition}>{columnTotals[disposition]}</td>
              ))}
              <td>{rowTotal}</td>
            </tr>
          </tfoot>
        </table>
      </div>
    </section>
  )
}

function MetricCard({spec, rate}: {spec: MetricSpec; rate: Rate}) {
  return (
    <div className="evCard">
      <span className="evCardLabel">{spec.title}</span>
      <span className="evCardValue">{percent(rate.rate)}</span>
      <span className="evCardCounts">{counts(rate, spec.denominator)}</span>
      {rate.wilson ? (
        <span className="evCardCounts">
          95% interval {percent(rate.wilson[0])}–{percent(rate.wilson[1])}
        </span>
      ) : null}
      <span className="evCardHint">{spec.hint}</span>
    </div>
  )
}

function MetricRow({
  spec,
  ours,
  theirs,
}: {
  spec: MetricSpec
  ours: Rate
  theirs: Rate
}) {
  return (
    <tr>
      <th scope="row">
        {spec.title}
        <span className="evNote" style={{ display: 'block' }}>
          {spec.hint}
        </span>
      </th>
      <td>
        {percent(ours.rate)}
        <span className="evNote" style={{ display: 'block' }}>
          {counts(ours, spec.denominator)}
        </span>
      </td>
      <td>
        {percent(theirs.rate)}
        <span className="evNote" style={{ display: 'block' }}>
          {counts(theirs, spec.denominator)}
        </span>
      </td>
    </tr>
  )
}

function ReportView({report}: {report: Report}) {
  const {holdout, baseline} = report
  const submitted = holdout.submitted ?? report.profileCount
  const hasBaseline = Object.values(baseline.metrics).some(
    (rate) => rate.rate !== null,
  )
  return (
    <article className="evPaper" aria-labelledby="ev-summary">
      <div className="evBand" aria-hidden="true" />
      <div className="evBody">
        <section className="evSection" aria-labelledby="ev-summary">
          <h2 className="evSectionTitle" id="ev-summary">
            Headline metrics
          </h2>
          <p className="evNote">
            Measured over {submitted ?? 'the'}{' '}
            {submitted === 1 ? 'held-out profile' : 'held-out profiles'}. Every
            count is shown beside its percentage, and the interval is the 95%
            Wilson interval for that count.
          </p>
          <div className="evGrid">
            {METRICS.map((spec) => (
              <MetricCard key={spec.key} spec={spec} rate={holdout.metrics[spec.key]} />
            ))}
          </div>
        </section>

        <section className="evSection" aria-label="Dataset">
          <h2 className="evSectionTitle">Dataset</h2>
          <div className="evFacts">
            <div className="evFact">
              <span className="evFactLabel">Held-out profiles</span>
              <span className="evFactValue">{report.profileCount ?? '—'}</span>
            </div>
            {CLASSES.map((classKey) => (
              <div className="evFact" key={classKey}>
                <span className="evFactLabel">{CLASS_LABEL[classKey]}</span>
                <span className="evFactValue">
                  {report.classCounts[classKey] ?? '—'}
                </span>
              </div>
            ))}
            {Object.entries(report.policy)
              .filter(([key]) => key !== 'baseline')
              .map(([key, value]) => (
                <div className="evFact" key={key}>
                  <span className="evFactLabel">{key} policy</span>
                  <span className="evFactValue">{value}</span>
                </div>
              ))}
          </div>
          {report.manifestDigest ? (
            <p className="evNote">
              Manifest digest{' '}
              <span className="evDigest">{report.manifestDigest}</span>
            </p>
          ) : null}
        </section>

        <MatrixTable
          title="Confusion matrix"
          matrix={holdout.matrix}
          caption="Each held-out profile's true class against the disposition the pipeline chose. Rows are the labelled truth, columns are the decision that was actually made."
        />

        <section className="evSection" aria-label="Baseline comparison">
          <h2 className="evSectionTitle">Baseline comparison</h2>
          <p className="evNote">
            The same {submitted ?? report.profileCount ?? 'held-out'} profiles, scored
            twice: once by the Fieldmark multi-signal pipeline, and once by the{' '}
            {baseline.name} baseline{baseline.thresholdSeconds ? ` (threshold ${baseline.thresholdSeconds}s)` : ''}.
            {baseline.definition ? ` ${baseline.definition}.` : ''}
          </p>
          {hasBaseline ? (
            <div className="evScroll">
              <table className="evTable">
                <caption>
                  Fieldmark multi-signal pipeline against the {baseline.name}{' '}
                  baseline on the identical held-out set.
                </caption>
                <thead>
                  <tr>
                    <th scope="col">Metric</th>
                    <th scope="col">Fieldmark pipeline</th>
                    <th scope="col">{baseline.name} baseline</th>
                  </tr>
                </thead>
                <tbody>
                  {METRICS.map((spec) => (
                    <MetricRow
                      key={spec.key}
                      spec={spec}
                      ours={holdout.metrics[spec.key]}
                      theirs={baseline.metrics[spec.key]}
                    />
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <p className="evNote">
              No baseline measurement was published alongside this report.
            </p>
          )}
          <MatrixTable
            title="Baseline confusion matrix"
            matrix={baseline.matrix}
            caption={`The same held-out profiles, scored by the ${baseline.name} baseline alone.`}
          />
        </section>

        {report.challenge.length > 0 ? (
          <section className="evSection" aria-label="Challenge cases">
            <h2 className="evSectionTitle">Challenge cases</h2>
            <div className="evScroll">
              <table className="evTable">
                <caption>
                  Cases designed to be easy to get wrong. Each one is routed as the
                  expected route requires.
                </caption>
                <thead>
                  <tr>
                    <th scope="col">Case</th>
                    <th scope="col">Expected route</th>
                    <th scope="col">Disposition</th>
                  </tr>
                </thead>
                <tbody>
                  {report.challenge.map((entry) => (
                    <tr key={entry.case}>
                      <th scope="row">{entry.case.replace(/_/g, ' ')}</th>
                      <td>{entry.expected.replace(/_/g, ' ')}</td>
                      <td>{entry.disposition.replace(/_/g, ' ')}</td>
                    </tr>
                  ))}
              </tbody>
            </table>
          </div>
        </section>
      ) : null}

        <p className="evNote" style={{ marginTop: 28 }}>
          <ShieldCheck aria-hidden="true" size={14} /> The same analysis,
          scoring and routing code runs for synthetic and live input. Only
          aggregate counts are published here; per-profile labels stay in the
          evaluator.
          {report.checkedAt ? ` Report measured ${time(report.checkedAt)}.` : ''}
        </p>
      </div>
    </article>
  )
}

export default function EvaluationView() {
  const [report, setReport] = useState<Report | null>(null)
  const [failure, setFailure] = useState<string>('')
  const [phase, setPhase] = useState<'loading' | 'ready' | 'empty' | 'error'>(
    'loading',
  )
  const [round, setRound] = useState(0)

  const load = useCallback(async () => {
    setPhase('loading')
    setFailure('')
    try {
      const payload = await api<unknown>(PATH)
      const parsed = readReport(payload)
      if (!parsed) {
        setReport(null)
        setFailure(
          'The benchmark report was returned in a shape this page cannot read.',
        )
        setPhase('error')
        return
      }
      setReport(parsed)
      const measured = METRIC_KEYS.some(
        (key) => parsed.holdout.metrics[key].rate !== null,
      )
      setPhase(measured ? 'ready' : 'empty')
    } catch (error) {
      setReport(null)
      setFailure(
        error instanceof ApiError && error.status === 404
          ? 'This deployment does not publish a benchmark report.'
          : 'The benchmark report could not be loaded. The evaluation service may be unavailable.',
      )
      setPhase('error')
    }
  }, [])

  useEffect(() => {
    void load()
  }, [load, round])

  return (
    <div className="publicPage">
      <style>{STYLE}</style>
      <header className="publicHead">
        <Brand />
        <span className="status blue">
          <Activity aria-hidden="true" size={14} />
          Public benchmark
        </span>
      </header>
      <main className="publicMain">
        <p className="eyebrow">
          <span className="rule" aria-hidden="true" />
          RP-4 evaluation
        </p>
        <h1 className="pageTitle">Held-out benchmark</h1>
        <p className="lede">
          What the Fieldmark pipeline actually did on frozen held-out profiles:
          how often it decided on its own, how often it was right when it did,
          and how it compares against deciding on elapsed time alone.
        </p>

        {phase === 'loading' ? (
          <p className="loading" role="status" style={{ marginTop: 24 }}>
            <RefreshCw className="spin" aria-hidden="true" size={18} />
            Loading the measured holdout report…
          </p>
        ) : null}

        {phase === 'error' ? (
          <div className="panel" style={{ marginTop: 24 }} role="alert">
            <div className="row" style={{ alignItems: 'flex-start', gap: 10 }}>
              <CircleAlert aria-hidden="true" size={18} />
              <p style={{ margin: 0 }}>{failure}</p>
            </div>
            <div className="panelActions">
              <button
                type="button"
                className="button secondary"
                onClick={() => setRound((value) => value + 1)}
              >
                Try again
              </button>
            </div>
          </div>
        ) : null}

        {phase === 'empty' ? (
          <p className="emptyNote" style={{ marginTop: 24 }}>
            <FlaskConical aria-hidden="true" size={16} /> No benchmark report has
            been published for this deployment yet.
          </p>
        ) : null}

        {phase === 'ready' && report ? <ReportView report={report} /> : null}
      </main>
    </div>
  )
}
