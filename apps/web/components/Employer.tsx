'use client'

import Link from 'next/link'
import {useState} from 'react'
import {ArrowLeft, ArrowRight, BriefcaseBusiness, Plus, Users} from 'lucide-react'
import {alias, api, date, explain, label, useRead, useTask} from '../lib/api'
import type {Entry, Role, User} from '../lib/types'
import {Brand, CopyButton, Loading, Notice, SignOut, Status} from './Common'
import RoleEditor, {type Requirement} from './RoleEditor'
import ApplicationDetail from './ApplicationDetail'
import {
  AssistantPanel,
  CohortPanel,
  ComparePanel,
  FilterBar,
  type AppliedFilter,
} from './EmployerInsights'
import styles from './application.module.css'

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

function Shell({user, children}: {user: User; children: React.ReactNode}) {
  return (
    <div className="work">
      <a className="skip" href="#main">
        Skip to content
      </a>
      <aside className="workSide">
        <Brand />
        <nav className="workNav" aria-label="Hiring console">
          <Link href="/work/roles" aria-current="page">
            <BriefcaseBusiness aria-hidden="true" />
            Roles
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

function InvitationCode({issued}: {issued: Issued}) {
  return (
    <section className="panel inviteResult" aria-live="polite">
      <p className="eyebrow">Invitation created</p>
      <h2>Share this code once</h2>
      <p className="lede">
        The code is shown only now and is not stored in plain text. It expires on{' '}
        {date(issued.expires)}. Send the candidate the invite link or the code.
      </p>
      <code className="codeBox">{issued.code}</code>
      <div className="copyRow">
        <CopyButton value={issued.code} text="Copy code" />
        <CopyButton value={inviteLink(issued.code)} text="Copy invite link" />
        <Link className="button secondary" href={`/work/roles/${issued.role.id}`}>
          Open role
        </Link>
      </div>
      <p className="roleMeta" style={{marginTop: 12}}>
        Published as version {issued.role.version} of {issued.role.title}.
      </p>
    </section>
  )
}

function Roles({user}: {user: User}) {
  const roles = useRead<Role[]>('/roles')

  return (
    <Shell user={user}>
      <div className="workspace">
        <header className="sectionHead">
          <div>
            <p className="eyebrow">Hiring console</p>
            <h1 className="pageTitle">Roles</h1>
            <p className="lede">
              Define a fixed skill rubric for each role, then invite candidates
              with a one-time link. Every role keeps its own published version,
              so a rubric change never rewrites an earlier decision.
            </p>
          </div>
          <Link className="button" href="/work/roles/new">
            <Plus aria-hidden="true" />
            Create role
          </Link>
        </header>

        {roles.error ? (
          <>
            <Notice error={roles.error} />
            <button className="button secondary" onClick={roles.refresh}>
              Retry
            </button>
          </>
        ) : roles.data === undefined ? (
          <Loading />
        ) : roles.data.length === 0 ? (
          <div className="panel empty">
            <h2>No roles yet</h2>
            <p className="lede">
              Create a role from a job description to start evaluating blind
              candidates against a published rubric.
            </p>
            <Link className="button" href="/work/roles/new">
              <Plus aria-hidden="true" />
              Create role
            </Link>
          </div>
        ) : (
          <ul className="roleList">
            {roles.data.map((role) => (
              <li key={role.id} className="roleRow">
                <Link className="roleLink" href={`/work/roles/${role.id}`}>
                  <span className="roleName">{role.title}</span>
                  <span className="roleMeta">
                    Version {role.version} · {role.requirements.length} skills ·
                    cutoff {role.cutoff === null ? 'not set' : role.cutoff} ·
                    created {date(role.created)}
                  </span>
                </Link>
                <ArrowRight aria-hidden="true" />
              </li>
            ))}
          </ul>
        )}
      </div>
    </Shell>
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

  return (
    <Shell user={user}>
      <div className="workspace flush">
        <div className="editorHead">
          <Link className="backLink" href="/work/roles">
            <ArrowLeft aria-hidden="true" />
            Roles
          </Link>
          {failure ? <Notice error={failure} /> : null}
          {issued ? <InvitationCode issued={issued} /> : null}
          <p className="roleMeta">
            Skills the description leaves unstated start at level 2. Adjust every
            target and weight before publishing.
          </p>
        </div>
        <RoleEditor onExtract={extract} onPublish={publish} />
      </div>
    </Shell>
  )
}

function RoleDetail({id, user}: {id: string; user: User}) {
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

  return (
    <Shell user={user}>
      <div className="workspace">
        <Link className="backLink" href="/work/roles">
          <ArrowLeft aria-hidden="true" />
          Roles
        </Link>

        {roles.error ? (
          <Notice error={roles.error} />
        ) : roles.data === undefined ? (
          <Loading />
        ) : !role ? (
          <div className="panel empty">
            <h2>Role unavailable</h2>
            <p className="lede">
              This role is not in your workspace, or it is no longer active.
            </p>
            <Link className="button secondary" href="/work/roles">
              Back to roles
            </Link>
          </div>
        ) : (
          <>
            <section className="panel">
              <p className="eyebrow">Hiring console · role version {role.version}</p>
              <h1 className="pageTitle">{role.title}</h1>
              <p className="lede">
                Published {date(role.created)} · cutoff{' '}
                {role.cutoff === null ? 'not set' : role.cutoff}
              </p>
              <div className="panelActions">
                <button
                  className="button"
                  onClick={createInvitation}
                  disabled={busy}
                >
                  <Plus aria-hidden="true" />
                  {busy ? 'Creating…' : 'Create invitation'}
                </button>
              </div>
              {error ? <Notice error={error} /> : null}
              {issued ? <div style={{marginTop: 16}}><InvitationCode issued={issued} /></div> : null}

              <h2 className="sectionTitle">Rubric</h2>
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
            </section>

            <section className="panel">
              <AssistantPanel
                roleId={id}
                applied={filter}
                onApply={(value) => {
                  setFilter(value)
                  roster.refresh()
                }}
                onClear={() => setFilter(null)}
              />
            </section>

            <section className="panel">
              <CohortPanel roleId={id} />
            </section>

            <section>
              <header className="sectionHead">
                <div>
                  <p className="eyebrow">Blind candidate pipeline</p>
                  <h2 className="pageTitle" style={{fontSize: 24, lineHeight: '30px'}}>
                    <Users aria-hidden="true" style={{verticalAlign: '-4px', marginRight: 8}} />
                    Candidates
                  </h2>
                  <p className="lede">
                    Evaluate blind candidates by verified engineering depth
                    instead of résumés or college names. Only shared evidence
                    appears here; identity stays hidden until a candidate
                    chooses to disclose it.
                  </p>
                </div>
              </header>

              {roster.error ? (
                <>
                  <Notice error={roster.error} />
                  <button className="button secondary" onClick={roster.refresh}>
                    Retry
                  </button>
                </>
              ) : roster.data === undefined ? (
                <Loading />
              ) : roster.data.length === 0 ? (
                <p className="emptyNote">
                  No candidates yet. A candidate appears here after they accept
                  an invitation and share a card with this role.
                </p>
              ) : (
                <>
                  {filter ? (
                    <FilterBar
                      applied={filter}
                      shown={visibleRoster?.length ?? 0}
                      total={roster.data.length}
                      onClear={() => setFilter(null)}
                    />
                  ) : null}
                  {visibleRoster && visibleRoster.length === 0 ? (
                    <p className="emptyNote">
                      No disclosed candidates match the assistant filter. Clear
                      the filter to see the full pipeline.
                    </p>
                  ) : (
                    <ul className="roster">
                      {(visibleRoster ?? roster.data).map((entry) => (
                        <li key={entry.alias} className="rosterRow clickable">
                          <Link
                            href={`/work/roles/${id}/applications/${entry.alias}`}
                            className={styles.rosterLink}
                          >
                            <span className="alias">{alias(entry.alias)}</span>
                            <span className="roleMeta">
                              Updated {date(entry.shared)} · expires {date(entry.expires)}
                            </span>
                          </Link>
                          <Status value={entry.stage} />
                          <div className="metric">
                            <span className="metricValue">
                              {entry.score === null
                                ? `${num(entry.points_low)}–${num(entry.points_high)}`
                                : num(entry.score)}
                            </span>
                            <span className="metricLabel">
                              {entry.score === null ? 'possible points' : 'score'}
                            </span>
                          </div>
                          <div className="metric">
                            <span className="metricValue">{num(entry.coverage)}%</span>
                            <span className="metricLabel">evidence coverage</span>
                          </div>
                          <div className="metric">
                            <span className="metricValue">
                              {entry.strength
                                ? `${label(entry.strength.skill)} · L${entry.strength.level}`
                                : 'Not established'}
                            </span>
                            <span className="metricLabel">strongest evidence</span>
                          </div>
                        </li>
                      ))}
                    </ul>
                  )}
                </>
              )}
            </section>

            {roster.data && roster.data.length > 0 ? (
              <section className="panel">
                <ComparePanel
                  roleId={id}
                  entries={roster.data}
                  requirements={role.requirements}
                />
              </section>
            ) : null}
          </>
        )}
      </div>
    </Shell>
  )
}

export default function Employer({user, path}: {user: User; path: string[]}) {
  const section = path[0] === 'work' && path[1] === 'roles' ? path[2] : undefined
  if (section === 'new') return <NewRole user={user} />
  if (section && path[3] === 'applications' && path[4])
    return (
      <Shell user={user}>
        <ApplicationDetail roleId={section} aliasId={path[4]} />
      </Shell>
    )
  if (section) return <RoleDetail id={section} user={user} />
  return <Roles user={user} />
}
