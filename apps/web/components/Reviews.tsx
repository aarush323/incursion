'use client'

import {useEffect, useMemo, useRef, useState} from 'react'
import {Check, CircleAlert} from 'lucide-react'
import {ApiError, api, explain, time, useRead, useTask} from '../lib/api'
import type {Finding, User} from '../lib/types'
import {Loading, Notice, Status} from './Common'
import {BriefView, findingArea, findingTitle} from './Brief'
import type {BriefData} from './Brief'
import Scoreboard from './Scoreboard'
import {AppShell} from './Shell'

type ReviewNode = {id: string; kind: string; label: string}
type ReviewFinding = Finding & {rule?: string; uncertainty?: string}
type ReviewItem = {
  id: string
  created: string
  disposition: string
  findings: ReviewFinding[]
  nodes: ReviewNode[]
}

const OUTCOMES = [
  {
    value: 'clear',
    label: 'Clear',
    reasons: [
      {value: 'corroborated', label: 'Independent follow-up work supports it'},
      {value: 'authorized_automation', label: 'Authorised automation'},
    ],
  },
  {
    value: 'flagged',
    label: 'Flagged',
    reasons: [
      {value: 'duplicate_delivery', label: 'Duplicate delivery across sources'},
      {value: 'conflicting_evidence', label: 'Conflicting evidence sources'},
    ],
  },
  {
    value: 'insufficient',
    label: 'Insufficient',
    reasons: [{value: 'insufficient', label: 'Needs more evidence'}],
  },
] as const

const NODE_KINDS: Record<string, string> = {
  observation: 'Collected record',
  work_unit: 'Work unit',
  session: 'Work session',
  task: 'Task',
  revision: 'Revision',
  change: 'Change record',
  artifact: 'Artifact',
  check: 'Automated check',
  release: 'Release',
  claim: 'Claim',
  skill: 'Skill',
}

const nodeKind = (kind: string) => NODE_KINDS[kind] ?? kind

function evidenceNames(item: ReviewItem): Map<string, string> {
  const names = new Map<string, string>()
  const counters = new Map<string, number>()
  for (const node of item.nodes) {
    const next = (counters.get(node.kind) ?? 0) + 1
    counters.set(node.kind, next)
    names.set(node.id, `${node.label} ${next}`)
  }
  let extra = 0
  for (const finding of item.findings) {
    for (const id of finding.evidence_ids) {
      if (!names.has(id)) {
        extra += 1
        names.set(id, `Evidence record ${extra}`)
      }
    }
  }
  return names
}

type ReviewBrief = {state: string; brief: BriefData}
type SummaryState = 'loading' | 'unclaimed' | 'missing' | 'closed' | 'ready' | 'error'

function CaseBrief({reviewId}: {reviewId: string}) {
  const [state, setState] = useState<SummaryState>('loading')
  const [brief, setBrief] = useState<BriefData | null>(null)
  const [message, setMessage] = useState('')
  const [round, setRound] = useState(0)
  const claimed = useRef(false)
  const {run, busy, error} = useTask()

  useEffect(() => {
    let alive = true
    setState((current) => (current === 'ready' ? current : 'loading'))
    setMessage('')
    const recheck = () => setRound((value) => value + 1)
    window.addEventListener('focus', recheck)
    ;(async () => {
      try {
        const response = await api<ReviewBrief>(`/reviews/${reviewId}/brief`)
        if (!alive) return
        setBrief(response.brief)
        setState('ready')
      } catch (failure) {
        if (!alive) return
        if (failure instanceof ApiError && failure.status === 404) {
          if (claimed.current) {
            setState('missing')
            setMessage('No summary was shared for this case.')
          } else {
            setState('unclaimed')
          }
        } else if (failure instanceof ApiError && failure.status === 410) {
          setState('closed')
          setMessage(failure.message)
        } else {
          setState('error')
          setMessage(explain(failure))
        }
      }
    })()
    return () => {
      alive = false
      window.removeEventListener('focus', recheck)
    }
  }, [reviewId, round])

  const claim = () =>
    run(async () => {
      await api(`/reviews/${reviewId}/claim`, undefined, 'POST')
      claimed.current = true
      try {
        const response = await api<ReviewBrief>(`/reviews/${reviewId}/brief`)
        setBrief(response.brief)
        setState('ready')
      } catch (failure) {
        if (failure instanceof ApiError && failure.status === 404) {
          setState('missing')
          setMessage('No summary was shared for this case.')
        } else if (failure instanceof ApiError && failure.status === 410) {
          setState('closed')
          setMessage(failure.message)
        } else {
          throw failure
        }
      }
    })

  return (
    <div className="fm-card pad">
      <h3 style={{fontSize: 14, fontWeight: 600, marginBottom: 8}}>Reviewer summary</h3>
      {state === 'loading' ? (
        <p className="note" role="status">
          Checking for a shared summary…
        </p>
      ) : state === 'ready' && brief ? (
        <BriefView brief={brief} />
      ) : state === 'missing' || state === 'closed' ? (
        <p className="note">
          {message ||
            (state === 'closed'
              ? 'This case is closed.'
              : 'No summary was shared for this case.')}
        </p>
      ) : state === 'error' ? (
        <>
          <Notice error={message} />
          <button
            type="button"
            className="fm-btn secondary sm"
            onClick={() => setRound((value) => value + 1)}
          >
            Retry
          </button>
        </>
      ) : (
        <>
          <p className="note" style={{marginBottom: 10}}>
            Claiming assigns the case to you and shows whether the candidate shared a summary.
          </p>
          <button type="button" className="fm-btn secondary" onClick={claim} disabled={busy}>
            <Check aria-hidden="true" size={15} />
            {busy ? 'Claiming…' : 'Claim case'}
          </button>
          {error ? <Notice error={error} /> : null}
        </>
      )}
    </div>
  )
}

function Case({item, onDone}: {item: ReviewItem; onDone: () => void}) {
  const [outcome, setOutcome] = useState('')
  const [reason, setReason] = useState('')
  const [selected, setSelected] = useState<string[]>([])
  const {run, busy, error} = useTask()

  const names = useMemo(() => evidenceNames(item), [item])

  const cited = useMemo(() => {
    const groups = new Map<string, string[]>()
    for (const finding of item.findings) {
      for (const id of finding.evidence_ids) {
        const codes = groups.get(id) ?? []
        if (!codes.includes(finding.code)) codes.push(finding.code)
        groups.set(id, codes)
      }
    }
    return groups
  }, [item])

  const related = useMemo(() => {
    const seen = new Set(cited.keys())
    return item.nodes.filter((node) => !seen.has(node.id))
  }, [item, cited])

  const toggle = (id: string) =>
    setSelected((current) =>
      current.includes(id) ? current.filter((entry) => entry !== id) : [...current, id],
    )

  const citedSelected = selected.some((id) => cited.has(id))
  const canSubmit =
    outcome !== '' && reason !== '' && selected.length > 0 && (cited.size === 0 || citedSelected)
  const reasons = OUTCOMES.find((entry) => entry.value === outcome)?.reasons ?? []

  const submit = () =>
    run(async () => {
      await api(`/reviews/${item.id}/decision`, {
        outcome,
        reason,
        evidence_ids: selected,
      })
      onDone()
    })

  const code = `FM-${item.id.slice(0, 4).toUpperCase()}`

  return (
    <div className="fm-stack">
      <div className="fm-card pad">
        <div className="fm-case-head">
          <h2>{code}</h2>
          {item.findings.map((finding, position) => (
            <Status key={`${finding.code}-${position}`} value={finding.severity} />
          ))}
        </div>
        <p className="note">
          Blind ID {item.id.slice(0, 8).toUpperCase()} · shared {time(item.created)}
        </p>
        <hr className="hr" />
        <Scoreboard disposition={item.disposition} findings={item.findings} />
      </div>

      <CaseBrief reviewId={item.id} />

      <div className="fm-card">
        <div className="fm-card pad" style={{borderBottom: '1px solid var(--line)'}}>
          <h3 style={{fontSize: 14, fontWeight: 600, marginBottom: 2}}>
            Why a person needs to decide
          </h3>
          <p className="note">
            {item.findings.length === 0
              ? 'No findings were recorded. Choose any related record that supports the decision.'
              : 'The checks flagged the points below; read them before recording an outcome.'}
          </p>
        </div>
        {item.findings.length > 0 ? (
          <div className="checklist">
            {item.findings.map((finding, position) => (
              <div key={`${finding.code}-${position}`} className="checkrow static">
                <div style={{flex: 1, minWidth: 0}}>
                  <div className="opt-title">
                    {findingTitle(finding.code)}{' '}
                    <span className="fm-opt-aside">{findingArea(finding.code)}</span>
                  </div>
                  <div className="opt-sub">{finding.reason}</div>
                  {finding.alternative ? (
                    <div className="opt-sub">Alternative to weigh: {finding.alternative}</div>
                  ) : null}
                </div>
              </div>
            ))}
          </div>
        ) : null}
      </div>

      <div className="fm-card">
        <div className="fm-card pad" style={{borderBottom: '1px solid var(--line)'}}>
          <h3 style={{fontSize: 14, fontWeight: 600}}>Evidence to rely on</h3>
          <p className="note">Pick at least one cited record to support the decision.</p>
        </div>
        <div className="checklist">
          {cited.size === 0 ? (
            <div className="checkrow static">
              <span className="opt-sub">
                No evidence was cited by the findings. Use a related record below.
              </span>
            </div>
          ) : (
            [...cited.entries()].map(([id, codes]) => (
              <label key={id} className="checkrow">
                <input
                  type="checkbox"
                  checked={selected.includes(id)}
                  onChange={() => toggle(id)}
                />
                <span>
                  <span className="opt-title">{names.get(id) ?? 'Evidence record'}</span>
                  <span className="opt-sub">
                    Cited by {codes.map(findingTitle).join(', ')}
                  </span>
                </span>
              </label>
            ))
          )}
        </div>
        {related.length > 0 ? (
          <details style={{borderTop: '1px solid var(--line)'}}>
            <summary
              style={{
                cursor: 'pointer',
                padding: '11px 16px',
                fontSize: 12.5,
                fontWeight: 600,
              }}
            >
              Related records ({related.length})
            </summary>
            <div className="checklist">
              {related.map((node) => (
                <label key={node.id} className="checkrow">
                  <input
                    type="checkbox"
                    checked={selected.includes(node.id)}
                    onChange={() => toggle(node.id)}
                  />
                  <span>
                    <span className="opt-title">{names.get(node.id)}</span>
                    <span className="opt-sub">{nodeKind(node.kind)}</span>
                  </span>
                </label>
              ))}
            </div>
          </details>
        ) : null}
      </div>

      <div className="fm-card pad">
        <h3 style={{fontSize: 14, fontWeight: 600, marginBottom: 10}}>Your decision</h3>
        <div className="fm-stack" style={{gap: 12}}>
          <div className="radio-row" role="radiogroup" aria-label="Outcome">
            {OUTCOMES.map((option) => (
              <label key={option.value} className="radio-pill">
                <input
                  type="radio"
                  name={`outcome-${item.id}`}
                  value={option.value}
                  checked={outcome === option.value}
                  onChange={() => {
                    setOutcome(option.value)
                    setReason(option.reasons[0].value)
                  }}
                />
                <span>{option.label}</span>
              </label>
            ))}
          </div>
          <label className="field" style={{margin: 0}}>
            Reason
            <select
              value={reason}
              disabled={outcome === ''}
              onChange={(event) => setReason(event.target.value)}
            >
              <option value="">{outcome === '' ? 'Choose an outcome first' : 'Choose a reason'}</option>
              {reasons.map((option) => (
                <option key={option.value} value={option.value}>
                  {option.label}
                </option>
              ))}
            </select>
          </label>
          <div style={{display: 'flex', alignItems: 'center', gap: 12, flexWrap: 'wrap'}}>
            <button
              type="button"
              className="fm-btn primary"
              onClick={submit}
              disabled={busy || !canSubmit}
            >
              <Check aria-hidden="true" size={15} />
              {busy ? 'Recording…' : 'Record decision'}
            </button>
            <span className="note">
              Stored with your account and time. Shown to the employer as a status; never changes
              the card.
            </span>
          </div>
        </div>
        {cited.size > 0 && selected.length > 0 && !citedSelected ? (
          <p className="notice" role="alert" style={{marginTop: 10}}>
            <CircleAlert aria-hidden="true" size={14} /> Select at least one cited evidence item.
          </p>
        ) : null}
        {error ? <Notice error={error} /> : null}
      </div>
    </div>
  )
}

function caseCode(item: ReviewItem) {
  return `FM-${item.id.slice(0, 4).toUpperCase()}`
}

function reviewLabel(item: ReviewItem) {
  const areas = [...new Set(item.findings.map((finding) => findingArea(finding.code)))]
  return areas.length > 0 ? areas.join(' · ') : 'No findings'
}

export default function Reviews({user}: {user: User}) {
  const reviews = useRead<ReviewItem[]>('/reviews')
  const [flash, setFlash] = useState('')
  const [chosen, setChosen] = useState<string | null>(null)

  const items = reviews.data ?? []
  const active = items.find((item) => item.id === chosen) ?? items[0]

  const done = () => {
    setFlash('Decision recorded. The next case is loading.')
    setChosen(null)
    reviews.refresh()
  }

  return (
    <AppShell
      user={user}
      context="Review desk"
      nav={[{href: '/work/reviews', label: 'Reviews', current: true}]}
    >
      <div className="fm-page-head">
        <div>
          <h1>Reviews</h1>
          <p className="fm-lede">Cases the automated checks couldn’t settle.</p>
        </div>
        {reviews.data ? (
          <div className="fm-head-actions">
            <Status value={items.length === 0 ? 'clear' : 'queued'} />
            {items.length > 0 ? (
              <span className="note">
                {items.length} open {items.length === 1 ? 'case' : 'cases'}
              </span>
            ) : null}
          </div>
        ) : null}
      </div>

      {flash ? (
        <p className="fm-card pad" role="status" style={{marginBottom: 14}}>
          <Check aria-hidden="true" size={15} /> {flash}
        </p>
      ) : null}

      {reviews.error ? (
        <>
          <Notice error={reviews.error} />
          <div className="fm-inline-actions">
            <button type="button" className="fm-btn secondary" onClick={reviews.refresh}>
              Retry
            </button>
          </div>
        </>
      ) : reviews.data === undefined ? (
        <Loading />
      ) : items.length === 0 ? (
        <div className="fm-card pad">
          <h3 className="card-title">No open cases</h3>
          <p className="note">
            A case appears here when automated checks need a recorded decision.
          </p>
        </div>
      ) : (
        <div className="fm-cols rev">
          <div className="fm-card fm-queue" aria-label="Open cases">
            {items.map((item) => {
              const on = active?.id === item.id
              return (
                <button
                  key={item.id}
                  type="button"
                  className={'fm-qitem' + (on ? ' on' : '')}
                  aria-current={on ? 'true' : undefined}
                  onClick={() => setChosen(item.id)}
                >
                  <span className="fm-qtitle">
                    <span className="fm-qid">{caseCode(item)}</span>
                    <span className="fm-tag">{reviewLabel(item)}</span>
                  </span>
                  <span className="fm-qsub">
                    Opened {time(item.created)} · {item.nodes.length} records
                  </span>
                </button>
              )
            })}
          </div>
          {active ? <Case key={active.id} item={active} onDone={done} /> : null}
        </div>
      )}
    </AppShell>
  )
}
