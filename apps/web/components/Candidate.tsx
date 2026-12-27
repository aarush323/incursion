'use client'

import Evidence from './Evidence'
import Sharing from './Sharing'
import FeedbackInbox from './FeedbackInbox'
import Link from 'next/link'
import { useEffect, useRef, useState } from 'react'
import { ArrowRight, FileBadge, ShieldCheck, UserRound } from 'lucide-react'
import { api, date, explain, label, useRead, useTask } from '../lib/api'
import type { Invitation, Role, User } from '../lib/types'
import { Brand, Dialog, Loading, Notice, SignOut, Status } from './Common'

type Preview = Role & { organization: string }
type Accepted = Preview & { application_id: string }

function Shell({
  user,
  current,
  children,
}: {
  user: User
  current?: 'passport'
  children: React.ReactNode
}) {
  return (
    <div className="work">
      <a className="skip" href="#main">
        Skip to content
      </a>
      <aside className="workSide">
        <Brand />
        <nav className="workNav" aria-label="Candidate workspace">
          <Link
            href="/passport"
            aria-current={current === 'passport' ? 'page' : undefined}
          >
            <FileBadge aria-hidden="true" />
            Work record
          </Link>
          <Link href="/verify">
            <ShieldCheck aria-hidden="true" />
            Verify a record
          </Link>
        </nav>
        <div className="workSideFoot">
          <SignOut user={user} />
        </div>
      </aside>
      <main className="workMain" id="main">
        {children}
      </main>
    </div>
  )
}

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
    <Shell user={user}>
      <div className="workspace">
        <header>
          <p className="eyebrow">
            <UserRound aria-hidden="true" size={16} />
            Private hiring invitation
          </p>
          <h1 className="pageTitle">Preview the request</h1>
          <p className="lede">
            Read the role and the employer before deciding. Accepting creates a
            private application and shares no evidence by itself.
          </p>
        </header>

        {!code ? (
          <div className="panel empty">
            <h2>Invitation link incomplete</h2>
            <p className="lede">
              This page has no invitation code. Open the full link the employer
              sent, or ask them to create a new invitation.
            </p>
            <Link className="button secondary" href="/passport">
              Go to your work record
            </Link>
          </div>
        ) : previewError ? (
          <>
            <Notice error={previewError} />
            <button
              className="button secondary"
              onClick={() => setRound((value) => value + 1)}
            >
              Retry preview
            </button>
          </>
        ) : preview === undefined ? (
          <Loading />
        ) : (
          <section className="panel">
            <p className="eyebrow">{preview.organization}</p>
            <h2 style={{ fontSize: 24, lineHeight: '30px' }}>
              {preview.title}
            </h2>

            <div className="factGrid">
              <div className="fact">
                <span className="factLabel">Employer</span>
                <span className="factValue">{preview.organization}</span>
              </div>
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
            <p className="lede">
              An assessment against these skills. Unknown evidence is shown as
              unknown, never scored as zero.
            </p>
            <RequirementList role={preview} />

            <h2 className="sectionTitle">What accepting does</h2>
            <ul className="plainList">
              <li>
                Creates a private application you can see in your workspace.
              </li>
              <li>Shares no evidence, profile, source or identity.</li>
              <li>
                Does not upload anything. If you later choose to share a card,
                you will preview the exact fields first.
              </li>
              <li>
                Allows this employer to see only the evidence you deliberately
                share with its role.
              </li>
            </ul>

            {error ? <Notice error={error} /> : null}

            <div className="panelActions">
              <button className="button" disabled={busy} onClick={accept}>
                {busy ? 'Accepting…' : 'Accept invitation'}
                <ArrowRight aria-hidden="true" />
              </button>
              <Link className="secondary" href="/passport">
                Not now
              </Link>
            </div>
          </section>
        )}
      </div>
    </Shell>
  )
}

function Workspace({ user }: { user: User }) {
  const [analysis, setAnalysis] = useState<string | null>(null)
  const [generation, setGeneration] = useState(0)
  const [withdrawing, setWithdrawing] = useState<Invitation | null>(null)
  const applications = useRead<Invitation[]>('/me/applications')
  const { run, busy, error, setError } = useTask()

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
    <Shell user={user} current="passport">
      <div className="workspace">
        <header style={{ display: 'flex', alignItems: 'baseline', justifyContent: 'space-between', gap: 12, flexWrap: 'wrap' }}>
          <h1 className="pageTitle" style={{ margin: 0 }}>{user.alias || 'Candidate Workspace'}</h1>
          <span style={{ fontSize: 13, color: 'var(--ink-soft)' }}>Verified Proof of Work</span>
        </header>

        <Evidence
          user={user}
          onSelect={setAnalysis}
          refresh={() => {
            setGeneration((v) => v + 1)
            applications.refresh()
          }}
        />
        <Sharing
          key={generation}
          id={analysis}
          close={() => setAnalysis(null)}
          applications={applications.data ?? []}
          refresh={applications.refresh}
        />
        <FeedbackInbox />

        <section>
          <header className="sectionHead">
            <h2 className="sectionTitle" style={{ marginTop: 0 }}>
              Applications
            </h2>
          </header>

          {applications.error ? (
            <>
              <Notice error={applications.error} />
              <button
                className="button secondary"
                onClick={applications.refresh}
              >
                Retry
              </button>
            </>
          ) : applications.data === undefined ? (
            <Loading />
          ) : applications.data.length === 0 ? (
            <p className="emptyNote">
              No applications yet. When you accept an invitation, the role
              appears here.
            </p>
          ) : (
            <ul className="roster">
              {applications.data.map((application) => (
                <li key={application.application_id} className="rosterRow">
                  <div>
                    <span className="alias">{application.title}</span>
                    <span className="roleMeta">
                      {application.organization} · version {application.version}{' '}
                      · published {date(application.created)}
                    </span>
                  </div>
                  <div
                    style={{
                      display: 'flex',
                      flexWrap: 'wrap',
                      alignItems: 'center',
                      gap: 8,
                    }}
                  >
                    <Status value={application.stage} />
                    {application.stage !== 'withdrawn' ? (
                      <button
                        className="button secondary"
                        disabled={busy}
                        aria-label={`Withdraw application to ${application.title}`}
                        onClick={() => openWithdraw(application)}
                      >
                        Withdraw
                      </button>
                    ) : null}
                  </div>
                  <div className="metric">
                    <span className="metricValue">
                      {application.search_allowed ? 'Allowed' : 'Off'}
                    </span>
                    <span className="metricLabel">search consent</span>
                  </div>
                  <div className="metric">
                    <span className="metricValue">
                      {application.cohort_allowed ? 'Allowed' : 'Off'}
                    </span>
                    <span className="metricLabel">cohort consent</span>
                  </div>
                  <div className="metric">
                    <span className="metricValue">
                      {application.requirements.length}
                    </span>
                    <span className="metricLabel">requested skills</span>
                  </div>
                </li>
              ))}
            </ul>
          )}

          {withdrawing ? (
            <Dialog title="Withdraw this application" close={closeWithdraw}>
              <p className="lede">
                Withdrawing ends {withdrawing.organization}’s access to this
                application for “{withdrawing.title}”. Your work record, your
                collected evidence and every other application stay as they
                are; nothing unrelated is deleted.
              </p>
              <div className="panelActions">
                <button className="button" onClick={withdraw} disabled={busy}>
                  {busy ? 'Withdrawing…' : 'Withdraw application'}
                </button>
                <button
                  className="button secondary"
                  onClick={closeWithdraw}
                  disabled={busy}
                >
                  Keep application
                </button>
              </div>
              {error ? <Notice error={error} /> : null}
            </Dialog>
          ) : null}
        </section>
      </div>
    </Shell>
  )
}

export default function Candidate({
  user,
  path,
}: {
  user: User
  path: string[]
}) {
  if (path[0] === 'invite') return <InviteView user={user} />
  return <Workspace user={user} />
}
