'use client'

import Evidence, { type View } from './Evidence'
import Sharing, { ShareDialog } from './Sharing'
import FeedbackInbox from './FeedbackInbox'
import { AppShell } from './Shell'
import Link from 'next/link'
import { useRouter } from 'next/navigation'
import { useEffect, useRef, useState } from 'react'
import { ArrowLeft, ArrowRight, Plus } from 'lucide-react'
import { api, date, explain, label, useRead, useTask } from '../lib/api'
import type { Invitation, Role, User } from '../lib/types'
import { Dialog, Loading, Notice, Status } from './Common'

type Preview = Role & { organization: string }
type Accepted = Preview & { application_id: string }
type AnalysisEntry = {
  batch_id: string
  created: string
  expires: string
  status: string
  analysis_id: string | null
  disposition: string | null
  skills: string[]
  progress: { source: string; count: number; gaps: string[] }[]
}

const candidateNav = (current: 'home' | 'evidence' | null) => [
  { href: '/passport', label: 'Home', current: current === 'home' },
  { href: '/passport/evidence', label: 'Evidence', current: current === 'evidence' },
]

function RequirementList({ role }: { role: Role }) {
  return (
    <ul className="reqList">
      {role.requirements.map((requirement) => (
        <li key={requirement.skill} className="reqRow">
          <span className="reqName">{label(requirement.skill)}</span>
          <span>Target {requirement.target}</span>
          <span>Weight {requirement.weight}%</span>
          <span>{requirement.required ? 'Required' : 'Optional'}</span>
        </li>
      ))}
    </ul>
  )
}

function InviteView({ user }: { user: User }) {
  const [code, setCode] = useState<string | null>(null)
  const [hashRead, setHashRead] = useState(false)
  const [preview, setPreview] = useState<Preview | undefined>(undefined)
  const [previewError, setPreviewError] = useState('')
  const [round, setRound] = useState(0)
  const read = useRef(false)
  const { run, busy, error } = useTask()

  useEffect(() => {
    if (read.current) return
    read.current = true
    const fragment = location.hash.replace(/^#/, '')
    let value = ''
    if (fragment) {
      if (fragment.includes('=')) {
        const params = new URLSearchParams(fragment)
        value = params.get('code') || params.get('token') || ''
      } else {
        value = fragment
      }
    }
    if (fragment) history.replaceState(null, '', location.pathname)
    setCode(value || null)
    setHashRead(true)
  }, [])

  useEffect(() => {
    if (!code) return
    if (code.length < 24 || code.length > 128) {
      setPreview(undefined)
      setPreviewError(
        'This invitation link is incomplete or malformed. Ask the employer to send it again.',
      )
      return
    }
    let alive = true
    setPreview(undefined)
    setPreviewError('')
    api<Preview>('/invitations/preview', { code })
      .then((data) => {
        if (alive) setPreview(data)
      })
      .catch((problem) => {
        if (alive) setPreviewError(explain(problem))
      })
    return () => {
      alive = false
    }
  }, [code, round])

  const accept = () =>
    run(async () => {
      if (!code) return
      await api<Accepted>('/invitations/accept', { code })
      location.replace('/passport')
    })

  if (!hashRead) return null

  return (
    <AppShell user={user} context="Candidate workspace" nav={candidateNav('home')}>
      <div className="fm-page-head">
        <div>
          <p className="eyebrow">Private hiring invitation</p>
          <h1>Preview the request</h1>
          <p className="fm-lede">
            Accepting creates a private application and shares no evidence by itself.
          </p>
        </div>
      </div>

      {!code ? (
        <div className="fm-card pad">
          <h2 className="card-title">Invitation link incomplete</h2>
          <p className="note">
            This page has no invitation code. Open the full link the employer sent, or ask them to
            create a new invitation.
          </p>
          <div style={{ marginTop: 12 }}>
            <Link className="fm-btn secondary" href="/passport">
              Go to your work record
            </Link>
          </div>
        </div>
      ) : previewError ? (
        <>
          <Notice error={previewError} />
          <button className="fm-btn secondary" onClick={() => setRound((value) => value + 1)}>
            Retry preview
          </button>
        </>
      ) : preview === undefined ? (
        <Loading />
      ) : (
        <div className="fm-card pad">
          <p className="fm-meta" style={{ marginTop: 0 }}>
            {preview.organization}
          </p>
          <h2 style={{ fontFamily: 'var(--serif)', fontWeight: 400, fontSize: 26, margin: '2px 0 8px' }}>
            {preview.title}
          </h2>

          <div className="factGrid">
            <div className="fact">
              <span className="factLabel">Role version</span>
              <span className="factValue">{preview.version}</span>
            </div>
            <div className="fact">
              <span className="factLabel">Score cutoff</span>
              <span className="factValue">
                {preview.cutoff === null ? 'Not set' : preview.cutoff}
              </span>
            </div>
            <div className="fact">
              <span className="factLabel">Role published</span>
              <span className="factValue">{date(preview.created)}</span>
            </div>
          </div>

          <h2 className="sectionTitle">What this employer is asking for</h2>
          <p className="fm-lede">
            Unknown evidence is shown as unknown, never scored as zero.
          </p>
          <RequirementList role={preview} />

          <h2 className="sectionTitle">What accepting does</h2>
          <ul className="plainList">
            <li>Creates a private application you can see in your workspace.</li>
            <li>Shares no evidence, profile, source or identity.</li>
            <li>Sends nothing until you choose to share a proof card.</li>
          </ul>

          {error ? <Notice error={error} /> : null}

          <div className="panelActions" style={{ marginTop: 16 }}>
            <button className="fm-btn primary" disabled={busy} onClick={accept}>
              {busy ? 'Accepting…' : 'Accept invitation'}
              <ArrowRight aria-hidden="true" size={15} />
            </button>
            <Link className="fm-btn secondary" href="/passport">
              Not now
            </Link>
          </div>
        </div>
      )}
    </AppShell>
  )
}

function Home({
  user,
  onNavigate,
}: {
  user: User
  onNavigate: (href: string) => void
}) {
  const [shareId, setShareId] = useState<string | null>(null)
  const [withdrawing, setWithdrawing] = useState<Invitation | null>(null)
  const applications = useRead<Invitation[]>('/me/applications')
  const analyses = useRead<AnalysisEntry[]>('/analyses')
  const { run, busy, error, setError } = useTask()

  const latest = analyses.data?.find((entry) => entry.analysis_id) ?? analyses.data?.[0]
  const latestDone = latest?.analysis_id ? latest : undefined
  const latestSkills = [...new Set(latest?.skills ?? [])].map(label)
  const latestGaps = [
    ...new Set((latest?.progress ?? []).flatMap((row) => row.gaps)),
  ]

  const openWithdraw = (application: Invitation) => {
    setError('')
    setWithdrawing(application)
  }
  const closeWithdraw = () => {
    setError('')
    setWithdrawing(null)
  }
  const withdraw = () =>
    run(async () => {
      if (!withdrawing) return
      await api('/applications/' + withdrawing.application_id + '/withdraw', {})
      setWithdrawing(null)
      applications.refresh()
    })

  return (
    <AppShell user={user} context="Candidate workspace" nav={candidateNav('home')}>
      <div className="fm-page-head">
        <div>
          <h1>Your work record</h1>
          <p className="fm-lede">Your evidence, proof cards and applications.</p>
        </div>
      </div>

      <section aria-label="Next step">
        {analyses.data === undefined ? (
          analyses.error ? (
            <>
              <Notice error={analyses.error} />
              <button className="fm-btn secondary" onClick={analyses.refresh}>
                Retry
              </button>
            </>
          ) : (
            <Loading />
          )
        ) : latestDone ? (
          <div className="fm-nextstep">
            <div>
              <div className="ns-label">Next step</div>
              <h2>Your evidence report is ready</h2>
              <p>
                {date(latestDone.created)} collection · {latestSkills.length} skill
                {latestSkills.length === 1 ? '' : 's'} shown
                {latestGaps.length ? ` · ${latestGaps.length} gap${latestGaps.length === 1 ? '' : 's'}` : ''}
              </p>
            </div>
            <div className="fm-ns-actions">
              <Link className="fm-btn primary" href={`/passport/evidence/reports/${latestDone.analysis_id}`}>
                View report
              </Link>
              <button
                type="button"
                className="fm-btn secondary"
                onClick={() => setShareId(latestDone.analysis_id)}
              >
                Share a proof card
              </button>
            </div>
          </div>
        ) : latest ? (
          <div className="fm-nextstep">
            <div>
              <div className="ns-label">Next step</div>
              <h2>Your collection is still running</h2>
              <p>{date(latest.created)} collection · {label(latest.status)}</p>
            </div>
            <div className="fm-ns-actions">
              <Link className="fm-btn primary" href={`/passport/evidence/runs/${latest.batch_id}`}>
                Check progress
              </Link>
            </div>
          </div>
        ) : (
          <div className="fm-nextstep">
            <div>
              <div className="ns-label">Next step</div>
              <h2>Add your first evidence</h2>
              <p>Choose sources, claims and how long Fieldmark keeps the collection.</p>
            </div>
            <div className="fm-ns-actions">
              <Link className="fm-btn primary" href="/passport/evidence/new">
                <Plus aria-hidden="true" size={15} />
                Add evidence
              </Link>
            </div>
          </div>
        )}
      </section>

      <Sharing
        id={shareId}
        close={() => setShareId(null)}
        applications={applications.data ?? []}
        refresh={applications.refresh}
      />

      <section className="fm-section" aria-labelledby="applications-title">
        <div className="fm-section-head">
          <h2 id="applications-title">
            Applications
            {applications.data ? <span className="fm-count">{applications.data.length}</span> : null}
          </h2>
        </div>
        {applications.error ? (
          <>
            <Notice error={applications.error} />
            <button className="fm-btn secondary sm" onClick={applications.refresh}>
              Retry
            </button>
          </>
        ) : applications.data === undefined ? (
          <Loading />
        ) : applications.data.length === 0 ? (
          <div className="fm-card pad">
            <p className="note">No applications yet. When you accept an invitation, the role appears here.</p>
          </div>
        ) : (
          <div className="fm-card">
            {applications.data.map((application) => (
              <div key={application.application_id} className="fm-rowitem">
                <div className="fm-rowmain">
                  <span className="fm-rowtitle">
                    {application.title} · {application.organization}
                  </span>
                  <span className="fm-rowspec">
                    <span>Accepted {date(application.created)}</span>
                    <span className="dot">·</span>
                    <span>Requirement v{application.version}</span>
                    <span className="dot">·</span>
                    <span>Search {application.search_allowed ? 'on' : 'off'}</span>
                    <span className="dot">·</span>
                    <span>Group matching {application.cohort_allowed ? 'on' : 'off'}</span>
                    <span className="dot">·</span>
                    <span>{application.requirements.length} skills</span>
                  </span>
                </div>
                <div className="fm-rowend">
                  <Status value={application.stage} />
                  {application.stage !== 'withdrawn' ? (
                    <button
                      type="button"
                      className="fm-btn ghost sm"
                      disabled={busy}
                      aria-label={`Withdraw application to ${application.title}`}
                      onClick={() => openWithdraw(application)}
                    >
                      Withdraw
                    </button>
                  ) : null}
                </div>
              </div>
            ))}
          </div>
        )}
        {applications.data && applications.data.length > 0 ? (
          <p className="fm-note" style={{ marginTop: 10 }}>
            Withdrawing ends access for this employer only.
          </p>
        ) : null}

        {withdrawing ? (
          <Dialog title="Withdraw this application" close={closeWithdraw}>
            <p>
              Withdrawing ends {withdrawing.organization}’s access to this application for “
              {withdrawing.title}”. Your work record, collected evidence and every other application
              stay as they are.
            </p>
            <div className="row" style={{ marginTop: 12 }}>
              <button className="button" onClick={withdraw} disabled={busy}>
                {busy ? 'Withdrawing…' : 'Withdraw application'}
              </button>
              <button className="secondary" onClick={closeWithdraw} disabled={busy}>
                Keep application
              </button>
            </div>
            {error ? <Notice error={error} /> : null}
          </Dialog>
        ) : null}
      </section>

      <FeedbackInbox />
    </AppShell>
  )
}

export default function Candidate({ user, path }: { user: User; path: string[] }) {
  const router = useRouter()
  if (path[0] === 'invite') return <InviteView user={user} />

  const evidence = path[0] === 'passport' && path[1] === 'evidence'
  if (!evidence) return <Home user={user} onNavigate={(href) => router.push(href)} />

  let view: View = { name: 'history' }
  if (path[2] === 'new') view = { name: 'collect' }
  else if (path[2] === 'runs' && path[3]) view = { name: 'progress', batchId: path[3] }
  else if (path[2] === 'reports' && path[3]) view = { name: 'detail', analysisId: path[3] }

  const navigate = (next: View) => {
    if (next.name === 'history') router.push('/passport/evidence')
    else if (next.name === 'collect') router.push('/passport/evidence/new')
    else if (next.name === 'progress') router.push(`/passport/evidence/runs/${next.batchId}`)
    else router.push(`/passport/evidence/reports/${next.analysisId}`)
  }

  return (
    <AppShell user={user} context="Candidate workspace" nav={candidateNav('evidence')}>
      <EvidenceWorkspace
        key={
          view.name === 'progress'
            ? `run:${view.batchId}`
            : view.name === 'detail'
              ? `report:${view.analysisId}`
              : view.name
        }
        user={user}
        view={view}
        navigate={navigate}
      />
    </AppShell>
  )
}

function EvidenceWorkspace({
  user,
  view,
  navigate,
}: {
  user: User
  view: View
  navigate: (view: View) => void
}) {
  const [shareId, setShareId] = useState<string | null>(null)
  const [message, setMessage] = useState('')
  const applications = useRead<Invitation[]>('/me/applications')
  return (
    <>
      <Evidence user={user} view={view} navigate={navigate} onShare={(id) => setShareId(id)} />
      {message ? (
        <p className="fm-card pad" role="status" style={{ marginTop: 14 }}>
          {message}
        </p>
      ) : null}
      {shareId ? (
        <ShareDialog
          key={shareId}
          id={shareId}
          applications={applications.data ?? []}
          close={() => setShareId(null)}
          issued={(msg) => {
            setMessage(msg)
            setShareId(null)
            applications.refresh()
          }}
        />
      ) : null}
    </>
  )
}
