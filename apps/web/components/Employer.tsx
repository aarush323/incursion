'use client'

import Link from 'next/link'
import {useState} from 'react'
import {ArrowLeft, ArrowRight, Plus} from 'lucide-react'
import {alias, api, date, explain, label, useRead, useTask} from '../lib/api'
import type {Entry, Role, User} from '../lib/types'
import {CopyButton, Loading, Notice, Status} from './Common'
import {AppShell} from './Shell'
import RoleEditor, {type Requirement} from './RoleEditor'
import ApplicationDetail from './ApplicationDetail'
import {
  AssistantPanel,
  CohortPanel,
  ComparePanel,
  FilterBar,
  type AppliedFilter,
} from './EmployerInsights'

type ExtractRow = {
  skill: string
  target: number | null
  weight: number
  required: boolean
  locked?: boolean
}

type Invitation = {code: string; expires: string}
type Issued = Invitation & {role: Role}

const num = (value: number) =>
  Number.isInteger(value) ? String(value) : value.toFixed(1)

function inviteLink(code: string) {
  return typeof window === 'undefined' ? '' : `${window.location.origin}/invite#${code}`
}

function employerShell(user: User, children: React.ReactNode) {
  return (
    <AppShell
      user={user}
      context="Hiring console"
      nav={[{href: '/work/roles', label: 'Roles', current: true}]}
    >
      {children}
    </AppShell>
  )
}

function InvitationCode({issued}: {issued: Issued}) {
  return (
    <div className="fm-card pad" aria-live="polite" style={{marginBottom: 16}}>
      <h3 className="card-title">Invitation created — share this code once</h3>
      <p className="note">
        Shown only now; not stored in plain text. It expires {date(issued.expires)} and works once.
      </p>
      <code className="fm-code">{issued.code}</code>
      <div className="fm-inline-actions">
        <CopyButton value={issued.code} text="Copy code" />
        <CopyButton value={inviteLink(issued.code)} text="Copy invite link" />
        <Link className="fm-btn secondary sm" href={`/work/roles/${issued.role.id}`}>
          Open role
        </Link>
      </div>
      <p className="note" style={{marginTop: 10}}>
        Published as version {issued.role.version} of {issued.role.title}.
      </p>
    </div>
  )
}

function Roles({user}: {user: User}) {
  const roles = useRead<Role[]>('/roles')

  return employerShell(
    user,
    <>
      <div className="fm-page-head">
        <div>
          <h1>Roles</h1>
          <p className="fm-lede">
            A fixed skill rubric per role, with a one-time invite link. A new rubric publishes a new
            version and never rewrites earlier decisions.
          </p>
        </div>
        <div className="fm-head-actions">
          <Link className="fm-btn primary" href="/work/roles/new">
            <Plus aria-hidden="true" size={15} />
            Create role
          </Link>
        </div>
      </div>

      {roles.error ? (
        <>
          <Notice error={roles.error} />
          <button className="fm-btn secondary" onClick={roles.refresh}>
            Retry
          </button>
        </>
      ) : roles.data === undefined ? (
        <Loading />
      ) : roles.data.length === 0 ? (
        <div className="fm-card pad">
          <h3 className="card-title">No roles yet</h3>
          <p className="note">
            Create a role from a job description to evaluate blind candidates against a published
            rubric.
          </p>
          <div className="fm-inline-actions">
            <Link className="fm-btn primary" href="/work/roles/new">
              <Plus aria-hidden="true" size={15} />
              Create role
            </Link>
          </div>
        </div>
      ) : (
        <div className="fm-card">
          {roles.data.map((role) => (
            <div key={role.id} className="fm-rowitem clickable">
              <div className="fm-rowmain">
                <span className="fm-rowtitle">
                  <Link href={`/work/roles/${role.id}`}>{role.title}</Link>
                </span>
                <span className="fm-rowspec">
                  <span>Version {role.version}</span>
                  <span className="dot">·</span>
                  <span>{role.requirements.length} skills</span>
                  <span className="dot">·</span>
                  <span>cutoff {role.cutoff === null ? 'not set' : role.cutoff}</span>
                  <span className="dot">·</span>
                  <span>created {date(role.created)}</span>
                </span>
              </div>
              <div className="fm-rowend">
                <Link
                  className="fm-btn ghost sm"
                  href={`/work/roles/${role.id}`}
                  aria-label={`Open ${role.title}`}
                >
                  Open <ArrowRight aria-hidden="true" size={14} />
                </Link>
              </div>
            </div>
          ))}
        </div>
      )}
    </>,
  )
}

function NewRole({user}: {user: User}) {
  const [issued, setIssued] = useState<Issued | null>(null)
  const [failure, setFailure] = useState('')

  const extract = async (jd: string): Promise<Requirement[]> => {
    setFailure('')
    try {
      const rows = await api<ExtractRow[]>('/roles/extract', {jd})
      return rows.map((row) => ({
        skill: row.skill,
        target: Number.isInteger(row.target) ? (row.target as number) : 2,
        weight: row.weight,
        required: row.required === true,
        locked: false,
      }))
    } catch (error) {
      setFailure(explain(error))
      throw error
    }
  }

  const publish = async (role: {
    title: string
    requirements: Requirement[]
    cutoff: number | null
  }) => {
    setFailure('')
    let created: Role
    try {
      created = await api<Role>('/roles', role)
    } catch (error) {
      setFailure(explain(error))
      throw error
    }
    try {
      const invitation = await api<Invitation>(`/roles/${created.id}/invite`, {})
      setIssued({...invitation, role: created})
    } catch (error) {
      setFailure(
        `Role published, but the invitation could not be created: ${explain(
          error,
        )} Create one from the role page.`,
      )
    }
  }

  return employerShell(
    user,
    <>
      <div className="fm-crumbs">
        <Link href="/work/roles">Roles</Link>
        <span className="sep">/</span>
        <span className="here">New role</span>
      </div>
      {failure ? <Notice error={failure} /> : null}
      {issued ? <InvitationCode issued={issued} /> : null}
      <RoleEditor onExtract={extract} onPublish={publish} />
    </>,
  )
}

type RoleTab = 'candidates' | 'insights' | 'settings'

function RoleDetail({id, user, tab}: {id: string; user: User; tab: RoleTab}) {
  const roles = useRead<Role[]>('/roles')
  const roster = useRead<Entry[]>(`/roles/${id}/applications`)
  const [issued, setIssued] = useState<Issued | null>(null)
  const [filter, setFilter] = useState<AppliedFilter | null>(null)
  const {run, busy, error} = useTask()
  const role = roles.data?.find((item) => item.id === id)
  const visibleRoster = roster.data?.filter(
    (entry) => !filter || filter.aliases.includes(entry.alias),
  )

  const createInvitation = () =>
    run(async () => {
      const invitation = await api<Invitation>(`/roles/${id}/invite`, {})
      if (role) setIssued({...invitation, role})
    })

  const base = `/work/roles/${id}`
  const totalWeight = role
    ? role.requirements.reduce((sum, item) => sum + item.weight, 0)
    : 0
  const requiredCount = role ? role.requirements.filter((item) => item.required).length : 0

  return employerShell(
    user,
    <>
      <div className="fm-crumbs">
        <Link href="/work/roles">Roles</Link>
        <span className="sep">/</span>
        {tab === 'candidates' ? (
          <span className="here">{role?.title ?? 'Role'}</span>
        ) : (
          <>
            <Link href={base}>{role?.title ?? 'Role'}</Link>
            <span className="sep">/</span>
            <span className="here">{tab === 'insights' ? 'Insights' : 'Role settings'}</span>
          </>
        )}
      </div>

      {roles.error ? (
        <Notice error={roles.error} />
      ) : roles.data === undefined ? (
        <Loading />
      ) : !role ? (
        <div className="fm-card pad">
          <h3 className="card-title">Role unavailable</h3>
          <p className="note">
            This role is not in your workspace, or it is no longer active.
          </p>
          <div className="fm-inline-actions">
            <Link className="fm-btn secondary" href="/work/roles">
              Back to roles
            </Link>
          </div>
        </div>
      ) : (
        <>
          <div className="fm-page-head">
            <div>
              <h1>{role.title}</h1>
              <div className="fm-meta">
                <span>Version {role.version}</span>
                <span className="dot" />
                <span>Published {date(role.created)}</span>
                <span className="dot" />
                <span>Cutoff {role.cutoff === null ? 'not set' : role.cutoff}</span>
                <span className="dot" />
                <span>
                  {roster.data === undefined
                    ? 'Candidates loading'
                    : `${roster.data.length} candidate${roster.data.length === 1 ? '' : 's'}`}
                </span>
              </div>
            </div>
            {tab !== 'insights' ? (
              <div className="fm-head-actions">
                <button
                  type="button"
                  className="fm-btn primary"
                  onClick={createInvitation}
                  disabled={busy}
                >
                  <Plus aria-hidden="true" size={15} />
                  {busy ? 'Creating…' : 'Invite candidate'}
                </button>
              </div>
            ) : null}
          </div>

          {error ? <Notice error={error} /> : null}
          {issued ? <InvitationCode issued={issued} /> : null}

          <nav className="fm-tabs" aria-label="Role views">
            <Link
              href={base}
              className={'fm-tab' + (tab === 'candidates' ? ' active' : '')}
              aria-current={tab === 'candidates' ? 'page' : undefined}
            >
              Candidates
              {roster.data ? <span className="n">{roster.data.length}</span> : null}
            </Link>
            <Link
              href={`${base}/insights`}
              className={'fm-tab' + (tab === 'insights' ? ' active' : '')}
              aria-current={tab === 'insights' ? 'page' : undefined}
            >
              Insights
            </Link>
            <Link
              href={`${base}/settings`}
              className={'fm-tab' + (tab === 'settings' ? ' active' : '')}
              aria-current={tab === 'settings' ? 'page' : undefined}
            >
              Role settings
            </Link>
          </nav>

          {tab === 'candidates' ? (
            <>
              <div className="fm-card pad" style={{marginBottom: 14}}>
                <AssistantPanel
                  roleId={id}
                  applied={filter}
                  onApply={(value) => {
                    setFilter(value)
                    roster.refresh()
                  }}
                  onClear={() => setFilter(null)}
                />
              </div>

              {roster.error ? (
                <>
                  <Notice error={roster.error} />
                  <button className="fm-btn secondary" onClick={roster.refresh}>
                    Retry
                  </button>
                </>
              ) : roster.data === undefined ? (
                <Loading />
              ) : roster.data.length === 0 ? (
                <div className="fm-card pad">
                  <p className="note">
                    No candidates yet. A candidate appears here after they accept an invitation and
                    share a card with this role.
                  </p>
                </div>
              ) : (
                <>
                  {filter ? (
                    <div style={{marginBottom: 12}}>
                      <FilterBar
                        applied={filter}
                        shown={visibleRoster?.length ?? 0}
                        total={roster.data.length}
                        onClear={() => setFilter(null)}
                      />
                    </div>
                  ) : null}
                  {visibleRoster && visibleRoster.length === 0 ? (
                    <div className="fm-card pad">
                      <p className="note">
                        No candidates match the assistant filter. Clear the filter to see the full
                        pipeline.
                      </p>
                    </div>
                  ) : (
                    <div className="fm-card">
                      <div className="fm-tablewrap">
                        <table className="tbl cand-table">
                          <thead>
                            <tr>
                              <th>Candidate</th>
                              <th>Stage</th>
                              <th className="num">Points</th>
                              <th className="num fm-hide-sm">Coverage</th>
                              <th className="fm-hide-sm">Strongest evidence</th>
                              <th style={{width: 44}}>
                                <span className="srOnly">Open</span>
                              </th>
                            </tr>
                          </thead>
                          <tbody>
                            {(visibleRoster ?? roster.data).map((entry) => (
                              <tr key={entry.alias}>
                                <td className="aliascell">
                                  <Link
                                    className="aliasbtn"
                                    href={`${base}/applications/${entry.alias}`}
                                  >
                                    {alias(entry.alias)}
                                  </Link>
                                  <span className="cand-sub">Shared {date(entry.shared)}</span>
                                </td>
                                <td>
                                  <Status value={entry.stage} />
                                </td>
                                <td className="num scorecell">
                                  {entry.score === null ? (
                                    <>
                                      <strong>
                                        {num(entry.points_low)}–{num(entry.points_high)}
                                      </strong>
                                      <small>possible range</small>
                                    </>
                                  ) : (
                                    <>
                                      <strong>{num(entry.score)}</strong>
                                      <small>of 100</small>
                                    </>
                                  )}
                                </td>
                                <td className="num fm-hide-sm">{num(entry.coverage)}%</td>
                                <td className="fm-hide-sm">
                                  {entry.strength
                                    ? `${label(entry.strength.skill)} · L${entry.strength.level}`
                                    : 'Not established'}
                                </td>
                                <td>
                                  <Link
                                    className="aliasbtn"
                                    href={`${base}/applications/${entry.alias}`}
                                    aria-label={`Open ${alias(entry.alias)}`}
                                  >
                                    ›
                                  </Link>
                                </td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    </div>
                  )}
                  <p className="fm-note" style={{marginTop: 12}}>
                    Identities stay hidden until candidates choose to share them.
                  </p>
                </>
              )}
            </>
          ) : null}

          {tab === 'insights' ? (
            <div className="fm-cols">
              <div className="fm-stack">
                <div className="fm-card pad">
                  <CohortPanel roleId={id} />
                </div>
                <div className="fm-card pad">
                  <ComparePanel
                    roleId={id}
                    entries={roster.data ?? []}
                    requirements={role.requirements}
                  />
                </div>
              </div>
              <aside className="fm-stack">
                <div className="fm-card pad">
                  <h3 className="card-title">Reading these numbers</h3>
                  <p className="note">
                    Coverage is the scored share of the rubric. Partial records show a range;
                    unknown is never zero.
                  </p>
                </div>
                <div className="fm-card pad">
                  <h3 className="card-title">Cohort size</h3>
                  <div className="fm-kv">
                    <span>Shared a card</span>
                    <strong>{roster.data?.length ?? '—'}</strong>
                  </div>
                  <div className="fm-kv">
                    <span>Shortlist cutoff</span>
                    <strong>{role.cutoff === null ? 'Not set' : role.cutoff}</strong>
                  </div>
                  <div className="fm-kv">
                    <span>Rubric version</span>
                    <strong>v{role.version}</strong>
                  </div>
                </div>
              </aside>
            </div>
          ) : null}

          {tab === 'settings' ? (
            <div className="fm-cols even">
              <div className="fm-stack">
                <div className="fm-card">
                  <div style={{padding: '18px 20px 10px'}}>
                    <h3 className="card-title" style={{marginBottom: 2}}>
                      Rubric
                    </h3>
                    <p className="note">Target is what the role asks for. Weights total 100.</p>
                  </div>
                  <div className="fm-tablewrap">
                    <table className="tbl">
                      <thead>
                        <tr>
                          <th>Skill</th>
                          <th className="num">Target</th>
                          <th className="num">Weight</th>
                          <th>Requirement</th>
                        </tr>
                      </thead>
                      <tbody>
                        {role.requirements.map((requirement) => (
                          <tr key={requirement.skill}>
                            <td>
                              <strong>{label(requirement.skill)}</strong>
                            </td>
                            <td className="num">Level {requirement.target}</td>
                            <td className="num">{requirement.weight}%</td>
                            <td>{requirement.required ? 'Required' : 'Optional'}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                  <div className="fm-totalline">
                    <span>
                      <strong>Total weight {totalWeight}%</strong>
                    </span>
                    <span>
                      {requiredCount} required · {role.requirements.length - requiredCount} optional
                    </span>
                  </div>
                </div>
                <div className="callout">
                  <strong>Rubrics are fixed after publishing.</strong> To change skills, weights or
                  cutoff, create a new role. Existing invitations and proof cards stay on version{' '}
                  {role.version}.
                </div>
              </div>
              <aside className="fm-stack">
                <div className="fm-card pad">
                  <h3 className="card-title">Invitations</h3>
                  <div className="fm-kv">
                    <span>Link expiry</span>
                    <strong>7 days</strong>
                  </div>
                  <div className="fm-kv">
                    <span>Single use</span>
                    <strong>Yes</strong>
                  </div>
                  <div className="fm-kv">
                    <span>Shared cards</span>
                    <strong>{roster.data?.length ?? '—'}</strong>
                  </div>
                  <button
                    type="button"
                    className="fm-btn primary"
                    style={{marginTop: 12}}
                    onClick={createInvitation}
                    disabled={busy}
                  >
                    <Plus aria-hidden="true" size={15} />
                    {busy ? 'Creating…' : 'Invite candidate'}
                  </button>
                </div>
                <div className="fm-card pad">
                  <h3 className="card-title">Scoring</h3>
                  <div className="fm-kv">
                    <span>Shortlist cutoff</span>
                    <strong>{role.cutoff === null ? 'Not set' : role.cutoff}</strong>
                  </div>
                  <div className="fm-kv">
                    <span>Partial results</span>
                    <strong>Range shown</strong>
                  </div>
                  <div className="fm-kv">
                    <span>Unknown skills</span>
                    <strong>Never zero</strong>
                  </div>
                </div>
                <div className="fm-card pad">
                  <h3 className="card-title">Assistant filters</h3>
                  <p className="note">
                    Read only skill labels and evidence states — never names or notes.
                  </p>
                </div>
              </aside>
            </div>
          ) : null}
        </>
      )}
    </>,
  )
}

export default function Employer({user, path}: {user: User; path: string[]}) {
  const section = path[0] === 'work' && path[1] === 'roles' ? path[2] : undefined
  if (section === 'new') return <NewRole user={user} />
  if (section && path[3] === 'applications' && path[4])
    return employerShell(user, <ApplicationDetail roleId={section} aliasId={path[4]} />)
  if (section)
    return (
      <RoleDetail
        key={section}
        id={section}
        user={user}
        tab={path[3] === 'insights' ? 'insights' : path[3] === 'settings' ? 'settings' : 'candidates'}
      />
    )
  return <Roles user={user} />
}
