'use client'

import Link from 'next/link'
import {useState} from 'react'
import {
  ArrowLeft,
  Check,
  Eye,
  History,
  KeyRound,
  Send,
  StickyNote,
  UserRound,
} from 'lucide-react'
import {alias, api, date, label, sourceName, time, useRead, useTask} from '../lib/api'
import type {Entry, Projection} from '../lib/types'
import {Dialog, Loading, Notice, Status} from './Common'
import MatchMap from './MatchMap'
import {NARRATIVE_LANGUAGES, limitationTitle} from './Brief'
import styles from './application.module.css'

type Detail = Entry & {
  projection: Projection
  token: string
  handle: string
  role: string
  role_version: number
  organization: string
  allowed_actions: string[]
}
type DecisionBody = {action: string; reason: string}
type FeedbackBody = {text: string; read: boolean; skill_ids: string[]}
type EventRow = {
  id: string
  created: string
  kind: string
  actor: string
  body: string | DecisionBody | FeedbackBody
}
type NoteRow = {id: string; created: string; actor: string; body: string; mine: boolean}
type RevealState = {
  available_fields: string[]
  request: {id: string; fields: string[]; purpose: string; status: string; expires: string} | null
}
type Identity = {fields: Record<string, string>; expires: string; assurance: string}
type Preview = {preview_id: string; digest: string; body: string; skill_ids: string[]}

const REASON_LABEL: Record<string, string> = {
  role_evidence: 'Role evidence',
  interview: 'Interview',
  additional_evidence: 'Additional evidence',
  correction: 'Correction',
  position_closed: 'Position closed',
}
const PURPOSE_LABEL: Record<string, string> = {
  interview_coordination: 'Interview coordination',
  credential_check: 'Credential check',
}
const FIELD_LABEL: Record<string, string> = {name: 'Full name', college: 'College'}
const ACTION_LABEL: Record<string, string> = {
  approve: 'Approve',
  waitlist: 'Waitlist',
  reject: 'Reject',
  reopen: 'Reopen',
}
const AUTHORITY_LABEL: Record<string, string> = {
  platform: 'platform record',
  mirror: 'mirrored record',
  self_report: 'self-reported',
  issuer: 'issuer-verified',
  session: 'session log',
}

const num = (value: number) =>
  Number.isInteger(value) ? String(value) : value.toFixed(1)

const isDecision = (event: EventRow): event is EventRow & {body: DecisionBody} =>
  event.kind === 'decision' && typeof event.body === 'object' && 'action' in event.body
const isFeedback = (event: EventRow): event is EventRow & {body: FeedbackBody} =>
  event.kind === 'feedback' && typeof event.body === 'object' && 'text' in event.body

function CandidateSummary({app}: {app: Detail}) {
  const summary = app.projection.summary
  const [language, setLanguage] = useState<'en' | 'hi'>('en')
  const narratives = NARRATIVE_LANGUAGES.map((entry) => ({
    code: entry.code,
    name: entry.name,
    text:
      (entry.code === 'en' ? summary?.narrative_en : summary?.narrative_hi)?.trim() ??
      '',
  })).filter((entry) => entry.text.length > 0)
  const active = narratives.find((entry) => entry.code === language) ?? narratives[0]
  if (!active) return null
  const limitations = summary?.limitations ?? []

  return (
    <section
      aria-label="Candidate summary"
      style={{
        margin: '0 0 16px',
        padding: '16px 18px',
        border: '1px solid var(--hairline)',
        borderLeft: '3px solid var(--blue)',
        borderRadius: 'var(--radius)',
        background: 'var(--paper)',
      }}
    >
      <div className="row spread">
        <h2 className="sectionTitle" style={{margin: 0}}>
          Candidate summary
        </h2>
        {narratives.length > 1 ? (
          <div className="row" role="group" aria-label="Summary language">
            {narratives.map((entry) => (
              <button
                key={entry.code}
                type="button"
                className={entry.code === active.code ? 'button' : 'button secondary'}
                aria-pressed={entry.code === active.code}
                onClick={() => setLanguage(entry.code)}
              >
                {entry.name}
              </button>
            ))}
          </div>
        ) : null}
      </div>
      <p
        lang={active.code}
        style={{margin: '10px 0 0', fontSize: 15, lineHeight: '24px'}}
      >
        {active.text}
      </p>
      {limitations.length > 0 ? (
        <p
          style={{
            margin: '10px 0 0',
            color: 'var(--ink-soft)',
            fontSize: 13,
            lineHeight: '18px',
          }}
        >
          Stated limitations: {limitations.map(limitationTitle).join(' · ')}
        </p>
      ) : null}
    </section>
  )
}

function VerifiedSkills({app}: {app: Detail}) {
  const skills = app.projection.skills ?? []
  if (skills.length === 0) return null

  return (
    <section aria-label="Verified skills" style={{margin: '0 0 16px'}}>
      <h2 className="sectionTitle" style={{marginTop: 0}}>
        Verified skills
      </h2>
      <ul className={styles.feed}>
        {skills.map((proof) => (
          <li key={proof.skill} className={styles.feedRow}>
            <div className={styles.feedHead}>
              <span className={styles.skillName}>{label(proof.skill)}</span>
              <span>Level {proof.level} of 4</span>
              <span>
                {proof.independent_count} independent work unit
                {proof.independent_count === 1 ? '' : 's'}
              </span>
            </div>
            <p className={styles.feedBody}>Evidence for this level: {proof.basis}</p>
            {proof.sources.length > 0 ? (
              <span className={styles.chips} style={{marginTop: 8}}>
                {proof.sources.map((entry, index) => (
                  <span
                    key={`${entry.source}-${entry.stream}-${index}`}
                    className={styles.chip}
                  >
                    {sourceName(entry.source)} · {label(entry.stream)} ·{' '}
                    {AUTHORITY_LABEL[entry.authority] ?? label(entry.authority)}
                  </span>
                ))}
              </span>
            ) : null}
          </li>
        ))}
      </ul>
    </section>
  )
}

function Overview({app}: {app: Detail}) {
  const rows = app.projection.assessment?.rows ?? []
  const matchRows = rows.map((row) => ({
    skill: row.skill,
    target: row.target,
    weight: row.weight,
    level: row.level,
    points: row.points ?? 0,
  }))
  return (
    <>
      <CandidateSummary app={app} />
      <VerifiedSkills app={app} />

      <div className="factGrid">
        <div className="fact">
          <span className="factLabel">Score</span>
          <span className="factValue">
            {app.score === null
              ? `${num(app.points_low)}–${num(app.points_high)}`
              : num(app.score)}
          </span>
        </div>
        <div className="fact">
          <span className="factLabel">Coverage</span>
          <span className="factValue">{num(app.coverage)}%</span>
        </div>
        <div className="fact">
          <span className="factLabel">Strongest evidence</span>
          <span className="factValue">
            {app.strength
              ? `${label(app.strength.skill)} · L${app.strength.level}`
              : 'Not established'}
          </span>
        </div>
        <div className="fact">
          <span className="factLabel">Cutoff</span>
          <span className="factValue">{label(app.cutoff_state)}</span>
        </div>
      </div>

      {matchRows.length > 0 ? (
        <>
          <h2 className="sectionTitle">Match map</h2>
          <MatchMap rows={matchRows} />
        </>
      ) : null}

      <h2 className="sectionTitle">Skill results</h2>
      <div className={`${styles.skillGrid} ${styles.skillHead}`}>
        <span>Skill</span>
        <span>Target</span>
        <span>Weight</span>
        <span>Level</span>
        <span>Points</span>
      </div>
      {rows.length === 0 ? (
        <p className="emptyNote">No shared skill results on this card.</p>
      ) : (
        rows.map((row) => (
          <div key={row.skill} className={styles.skillGrid}>
            <span className={styles.skillName}>{label(row.skill)}</span>
            <span>{row.target}</span>
            <span>{row.weight}%</span>
            <span>{row.level === null ? 'Unknown' : `L${row.level}`}</span>
            <span>{row.points === null ? '—' : num(row.points)}</span>
          </div>
        ))
      )}
    </>
  )
}

function DecisionPanel({
  aliasId,
  app,
  onDecided,
}: {
  aliasId: string
  app: Detail
  onDecided: () => void
}) {
  const {run, busy, error} = useTask()
  const [action, setAction] = useState('')
  const [reason, setReason] = useState('role_evidence')
  const [confirming, setConfirming] = useState(false)
  const [receipt, setReceipt] = useState('')

  const decide = () =>
    run(async () => {
      await api(`/applications/${aliasId}/decisions`, {
        action,
        reason,
        revision: app.revision,
      })
      setReceipt(`${ACTION_LABEL[action]} · ${REASON_LABEL[reason]}`)
      setConfirming(false)
      onDecided()
    })

  return (
    <>
      <h2 className="sectionTitle">Decision</h2>
      <p className="lede">
        Manual and reversible. A decision changes the application stage and is
        recorded with actor and time. It never releases identity.
      </p>
      <div className={styles.actionRow}>
        <label className="field">
          Reason
          <select value={reason} onChange={(event) => setReason(event.target.value)}>
            {Object.entries(REASON_LABEL).map(([value, text]) => (
              <option key={value} value={value}>
                {text}
              </option>
            ))}
          </select>
          <span className="fieldHint">
            Stored with the decision and shown in the history.
          </span>
        </label>
        <div className={styles.actionButtons} role="group" aria-label="Decision actions">
          {app.allowed_actions.map((next) => (
            <button
              key={next}
              className="button secondary"
              disabled={busy}
              onClick={() => {
                setAction(next)
                setReceipt('')
                setConfirming(true)
              }}
            >
              {ACTION_LABEL[next]}
            </button>
          ))}
        </div>
      </div>
      {receipt ? (
        <p className={styles.receipt} aria-live="polite">
          <Check aria-hidden="true" />
          Decision recorded: {receipt}. History below shows actor and time.
        </p>
      ) : null}
      {error ? <Notice error={error} /> : null}

      {confirming ? (
        <Dialog title="Confirm decision" close={() => setConfirming(false)}>
          <p className={styles.confirmBody}>
            Record {ACTION_LABEL[action].toLowerCase()} for application{' '}
            {alias(aliasId)} in {app.role}, with reason “{REASON_LABEL[reason]}”?
            The candidate sees the updated stage only; internal notes stay
            private.
          </p>
          <div className="panelActions">
            <button className="button" onClick={decide} disabled={busy}>
              {busy ? 'Recording…' : 'Record decision'}
            </button>
            <button
              className="button secondary"
              onClick={() => setConfirming(false)}
              disabled={busy}
            >
              Cancel
            </button>
          </div>
        </Dialog>
      ) : null}
    </>
  )
}

function HistoryPanel({
  events,
  error,
  refresh,
}: {
  events: EventRow[] | undefined
  error: string | undefined
  refresh: () => void
}) {
  const decisions = events?.filter(isDecision) ?? []
  return (
    <>
      <h2 className="sectionTitle" style={{marginTop: 0}}>
        <History aria-hidden="true" style={{verticalAlign: '-3px', marginRight: 8}} />
        Decision history
      </h2>
      {error ? (
        <>
          <Notice error={error} />
          <button className="button secondary" onClick={refresh}>
            Retry
          </button>
        </>
      ) : events === undefined ? (
        <Loading />
      ) : decisions.length === 0 ? (
        <p className="emptyNote">
          No decisions recorded yet. Every decision is appended here with the
          acting workspace member and time.
        </p>
      ) : (
        <ul className={styles.feed}>
          {decisions.map((event) => (
            <li key={event.id} className={styles.feedRow}>
              <div className={styles.feedHead}>
                <span className={`${styles.badge} ${styles[event.body.action]}`}>
                  {ACTION_LABEL[event.body.action] ?? label(event.body.action)}
                </span>
                <span>{REASON_LABEL[event.body.reason] ?? event.body.reason}</span>
                <span>
                  {event.actor} · {time(event.created)}
                </span>
              </div>
            </li>
          ))}
        </ul>
      )}
    </>
  )
}

function NotesPanel({aliasId}: {aliasId: string}) {
  const notes = useRead<NoteRow[]>(`/applications/${aliasId}/notes`)
  const [draft, setDraft] = useState('')
  const {run, busy, error} = useTask()

  const add = () =>
    run(async () => {
      await api(`/applications/${aliasId}/notes`, {body: draft})
      setDraft('')
      notes.refresh()
    })
  const remove = (id: string) =>
    run(async () => {
      await api(`/notes/${id}`, undefined, 'DELETE')
      notes.refresh()
    })

  return (
    <>
      <h2 className="sectionTitle" style={{marginTop: 0}}>
        <StickyNote aria-hidden="true" style={{verticalAlign: '-3px', marginRight: 8}} />
        Private notes
      </h2>
      <p className="lede">
        Visible only to your hiring workspace. Never sent to the candidate,
        scoring, exports or reports. You can delete only your own notes.
      </p>
      <div className={styles.composer} style={{marginTop: 12}}>
        <label className="field">
          Add a note
          <textarea
            rows={3}
            maxLength={2000}
            value={draft}
            onChange={(event) => setDraft(event.target.value)}
          />
        </label>
        <div>
          <button
            className="button secondary"
            onClick={add}
            disabled={busy || !draft.trim()}
          >
            {busy ? 'Saving…' : 'Add note'}
          </button>
        </div>
      </div>
      {error ? <Notice error={error} /> : null}

      {notes.error ? (
        <>
          <Notice error={notes.error} />
          <button className="button secondary" onClick={notes.refresh}>
            Retry
          </button>
        </>
      ) : notes.data === undefined ? (
        <Loading />
      ) : notes.data.length === 0 ? (
        <p className="emptyNote">No notes yet.</p>
      ) : (
        <ul className={styles.feed} style={{marginTop: 12}}>
          {notes.data.map((note) => (
            <li key={note.id} className={styles.feedRow}>
              <div className={styles.feedHead}>
                <span>{note.actor}</span>
                <span>{time(note.created)}</span>
                {note.mine ? (
                  <button
                    className={styles.markRead}
                    onClick={() => remove(note.id)}
                    disabled={busy}
                  >
                    Delete
                  </button>
                ) : null}
              </div>
              <p className={styles.feedBody}>{note.body}</p>
            </li>
          ))}
        </ul>
      )}
    </>
  )
}

function FeedbackPanel({
  aliasId,
  app,
  events,
  refreshEvents,
}: {
  aliasId: string
  app: Detail
  events: EventRow[] | undefined
  refreshEvents: () => void
}) {
  const [draft, setDraft] = useState('')
  const [skillIds, setSkillIds] = useState<string[]>([])
  const [preview, setPreview] = useState<Preview | null>(null)
  const [sent, setSent] = useState('')
  const {run, busy, error} = useTask()

  const skills = app.projection.skills ?? []
  const toggle = (skill: string) =>
    setSkillIds((value) =>
      value.includes(skill) ? value.filter((item) => item !== skill) : [...value, skill],
    )

  const previewIt = () =>
    run(async () => {
      const value = await api<Preview>(`/applications/${aliasId}/feedback/preview`, {
        body: draft,
        skill_ids: skillIds,
      })
      setPreview(value)
    })

  const send = () =>
    run(async () => {
      if (!preview) return
      await api(`/applications/${aliasId}/feedback`, {
        preview_id: preview.preview_id,
        digest: preview.digest,
      })
      setSent('Feedback delivered to the candidate inbox.')
      setPreview(null)
      setDraft('')
      setSkillIds([])
      refreshEvents()
    })

  const delivered = events?.filter(isFeedback) ?? []

  return (
    <>
      <h2 className="sectionTitle" style={{marginTop: 0}}>
        <Send aria-hidden="true" style={{verticalAlign: '-3px', marginRight: 8}} />
        Feedback
      </h2>
      <p className="lede">
        Preview exactly what the candidate will see, then deliberately send it
        to their inbox. Previews expire after 10 minutes. Sending is one-way and
        separate from any decision.
      </p>

      <div className={styles.composer} style={{marginTop: 12}}>
        <label className="field">
          Message to the candidate
          <textarea
            rows={4}
            maxLength={2000}
            value={draft}
            onChange={(event) => setDraft(event.target.value)}
          />
        </label>
        {skills.length > 0 ? (
          <div>
            <span className="fieldHint">Reference shared skills (optional)</span>
            <ul className={styles.skillPicks} style={{marginTop: 8}}>
              {skills.map((proof) => (
                <li key={proof.skill}>
                  <label className="check" style={{minHeight: 36, padding: 0}}>
                    <input
                      type="checkbox"
                      checked={skillIds.includes(proof.skill)}
                      onChange={() => toggle(proof.skill)}
                    />
                    <span className="checkText">
                      <span>{label(proof.skill)}</span>
                    </span>
                  </label>
                </li>
              ))}
            </ul>
          </div>
        ) : null}
        <div>
          <button
            className="button secondary"
            onClick={previewIt}
            disabled={busy || !draft.trim()}
          >
            {busy ? 'Preparing…' : 'Preview feedback'}
          </button>
        </div>
      </div>

      {sent ? (
        <p className={styles.receipt} aria-live="polite">
          <Check aria-hidden="true" />
          {sent}
        </p>
      ) : null}
      {error ? <Notice error={error} /> : null}

      {preview ? (
        <Dialog title="Feedback preview" close={() => setPreview(null)}>
          <div className={styles.previewBox}>
            <p className={styles.previewLabel}>The candidate sees exactly this</p>
            <p className={styles.previewText}>{preview.body}</p>
            {preview.skill_ids.length > 0 ? (
              <span className={styles.chips}>
                {preview.skill_ids.map((skill) => (
                  <span key={skill} className={styles.chip}>
                    {label(skill)}
                  </span>
                ))}
              </span>
            ) : null}
          </div>
          <div className="panelActions">
            <button className="button" onClick={send} disabled={busy}>
              <Send aria-hidden="true" />
              {busy ? 'Sending…' : 'Send feedback'}
            </button>
            <button
              className="button secondary"
              onClick={() => setPreview(null)}
              disabled={busy}
            >
              Edit
            </button>
          </div>
        </Dialog>
      ) : null}

      <h3 className="sectionTitle">Sent feedback</h3>
      {delivered.length === 0 ? (
        <p className="emptyNote">
          Nothing sent yet. Feedback appears here after an explicit send.
        </p>
      ) : (
        <ul className={styles.feed}>
          {delivered.map((event) => (
            <li key={event.id} className={styles.feedRow}>
              <div className={styles.feedHead}>
                <span>{event.actor}</span>
                <span>{time(event.created)}</span>
              </div>
              <p className={styles.feedBody}>{event.body.text}</p>
              {event.body.skill_ids.length > 0 ? (
                <span className={styles.chips} style={{marginTop: 8}}>
                  {event.body.skill_ids.map((skill) => (
                    <span key={skill} className={styles.chip}>
                      {label(skill)}
                    </span>
                  ))}
                </span>
              ) : null}
            </li>
          ))}
        </ul>
      )}
    </>
  )
}

function IdentityPanel({aliasId}: {aliasId: string}) {
  const reveal = useRead<RevealState>(`/applications/${aliasId}/reveal-requests`)
  const [fields, setFields] = useState<string[]>([])
  const [purpose, setPurpose] = useState<'interview_coordination' | 'credential_check'>(
    'interview_coordination',
  )
  const [identity, setIdentity] = useState<Identity | null>(null)
  const {run, busy, error} = useTask()

  const request = () =>
    run(async () => {
      await api(`/applications/${aliasId}/reveal-requests`, {fields, purpose})
      reveal.refresh()
    })

  const view = () =>
    run(async () => {
      setIdentity(null)
      setIdentity(await api<Identity>(`/applications/${aliasId}/identity`))
    })

  const toggle = (field: string) =>
    setFields((value) =>
      value.includes(field) ? value.filter((item) => item !== field) : [...value, field],
    )

  return (
    <>
      <h2 className="sectionTitle" style={{marginTop: 0}}>
        <UserRound aria-hidden="true" style={{verticalAlign: '-3px', marginRight: 8}} />
        Identity disclosure
      </h2>
      <p className="lede">
        A request never reveals identity by itself. The candidate sees the
        organization, fields and purpose, then approves, narrows or denies.
        Approved fields are self-reported and expire within 24 hours.
      </p>

      {reveal.error ? (
        <>
          <Notice error={reveal.error} />
          <button className="button secondary" onClick={reveal.refresh}>
            Retry
          </button>
        </>
      ) : reveal.data === undefined ? (
        <Loading />
      ) : reveal.data.request?.status === 'approved' ? (
        <div style={{marginTop: 12}}>
          <p className={styles.identityNote} style={{marginBottom: 12}}>
            Disclosure approved for{' '}
            {reveal.data.request.fields.map((field) => FIELD_LABEL[field] ?? field).join(' and ')}{' '}
            · {PURPOSE_LABEL[reveal.data.request.purpose]} · expires{' '}
            {time(reveal.data.request.expires)}
          </p>
          <button className="button" onClick={view} disabled={busy}>
            <Eye aria-hidden="true" />
            {busy ? 'Reading…' : 'View disclosed identity'}
          </button>
          {error ? <Notice error={error} /> : null}
          {identity ? (
            <div className={styles.fieldGrid}>
              {Object.entries(identity.fields).map(([field, value]) => (
                <div className="fact" key={field}>
                  <span className="factLabel">{FIELD_LABEL[field] ?? field}</span>
                  <span className={styles.identityValue}>{value}</span>
                </div>
              ))}
            </div>
          ) : null}
          {identity ? (
            <p className={styles.identityNote}>
              Assurance: {label(identity.assurance)} · expires {time(identity.expires)}.
              Already viewed fields can be copied by your workspace.
            </p>
          ) : null}
        </div>
      ) : reveal.data.request ? (
        <div style={{marginTop: 12}}>
          <p className={styles.identityNote}>
            Request pending:{' '}
            {reveal.data.request.fields.map((field) => FIELD_LABEL[field] ?? field).join(' and ')}{' '}
            · {PURPOSE_LABEL[reveal.data.request.purpose]} · expires{' '}
            {time(reveal.data.request.expires)}. The candidate may approve, narrow
            or deny it. Nothing is released until they approve.
          </p>
        </div>
      ) : reveal.data.available_fields.length === 0 ? (
        <p className={styles.identityNote} style={{marginTop: 12}}>
          This card was issued without identity fields, so a name or college
          cannot be requested for it.
        </p>
      ) : (
        <div style={{marginTop: 12}}>
          <ul className={styles.skillPicks}>
            {reveal.data.available_fields.map((field) => (
              <li key={field}>
                <label className="check" style={{minHeight: 36, padding: 0}}>
                  <input
                    type="checkbox"
                    checked={fields.includes(field)}
                    onChange={() => toggle(field)}
                  />
                  <span className="checkText">
                    <span>{FIELD_LABEL[field] ?? field}</span>
                  </span>
                </label>
              </li>
            ))}
          </ul>
          <div className={styles.actionRow}>
            <label className="field">
              Purpose
              <select
                value={purpose}
                onChange={(event) =>
                  setPurpose(event.target.value as 'interview_coordination' | 'credential_check')
                }
              >
                {Object.entries(PURPOSE_LABEL).map(([value, text]) => (
                  <option key={value} value={value}>
                    {text}
                  </option>
                ))}
              </select>
              <span className="fieldHint">
                Shown to the candidate with the request.
              </span>
            </label>
            <div>
              <button
                className="button"
                onClick={request}
                disabled={busy || fields.length === 0}
              >
                <KeyRound aria-hidden="true" />
                {busy ? 'Requesting…' : 'Request disclosure'}
              </button>
            </div>
          </div>
          {error ? <Notice error={error} /> : null}
        </div>
      )}
    </>
  )
}

export default function ApplicationDetail({
  roleId,
  aliasId,
}: {
  roleId: string
  aliasId: string
}) {
  const detail = useRead<Detail>(`/applications/${aliasId}`)
  const events = useRead<EventRow[]>(`/applications/${aliasId}/events`)

  return (
    <div className="workspace">
      {detail.error ? (
        <>
          <Link className="backLink" href={`/work/roles/${roleId}`}>
            <ArrowLeft aria-hidden="true" />
            Applications
          </Link>
          <Notice error={detail.error} />
          <button className="button secondary" onClick={detail.refresh}>
            Retry
          </button>
        </>
      ) : detail.data === undefined ? (
        <Loading />
      ) : (
        <>
          <Link className="backLink" href={`/work/roles/${roleId}`}>
            <ArrowLeft aria-hidden="true" />
            {detail.data.role}
          </Link>

          <header className={styles.appHead}>
            <div>
              <p className="eyebrow">
                {detail.data.organization} · role version {detail.data.role_version}
              </p>
              <h1 className="pageTitle">{alias(aliasId)}</h1>
              <p className={styles.appMeta}>
                <Status value={detail.data.stage} />
                <span>Shared {date(detail.data.shared)}</span>
                <span>Card expires {date(detail.data.expires)}</span>
              </p>
            </div>
          </header>

          <section className="panel">
            <Overview app={detail.data} />
          </section>

          <section className="panel">
            <DecisionPanel
              aliasId={aliasId}
              app={detail.data}
              onDecided={() => {
                detail.refresh()
                events.refresh()
              }}
            />
          </section>

          <section className="panel">
            <HistoryPanel
              events={events.data}
              error={events.error}
              refresh={events.refresh}
            />
          </section>

          <section className="panel">
            <NotesPanel aliasId={aliasId} />
          </section>

          <section className="panel">
            <FeedbackPanel
              aliasId={aliasId}
              app={detail.data}
              events={events.data}
              refreshEvents={events.refresh}
            />
          </section>

          <section className="panel">
            <IdentityPanel aliasId={aliasId} />
          </section>
        </>
      )}
    </div>
  )
}
