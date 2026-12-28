'use client'
import { useState } from 'react'
import { api, label, sourceName, time, useRead, useTask } from '../lib/api'
import type { Card, Invitation, Projection, Report } from '../lib/types'
import { createHolder, present, storeDisclosures } from '../lib/wallet'
import { CopyButton, Dialog, Loading, Notice, Status } from './Common'

type Preview = { preview_id: string; digest: string; projection: Projection }
type IdentityRequest = {
  id: string
  card_id: string
  fields: string[]
  role: string
  organization: string
  purpose: string
  status: string
  expires: string
}
type Challenge = { audience: string; nonce: string; fields: string[] }

function toggle(list: string[], field: string) {
  return list.includes(field)
    ? list.filter((item) => item !== field)
    : [...list, field]
}

function Summary({ projection: p }: { projection: Projection }) {
  const a = p.assessment
  return (
    <>
      <p>
        <strong>
          {p.audience === 'public'
            ? 'Anyone with this link'
            : p.organization + ' · ' + p.role + ' · v' + p.version}
        </strong>
      </p>
      <p className="fm-note">
        {p.synthetic ? 'Synthetic evidence' : 'Collected evidence'} ·{' '}
        {p.partial ? 'Partial coverage' : 'Collection complete'} ·{' '}
        <Status value={p.status} />
      </p>
      <ul className="plainList">
        {p.skills.map((s) => (
          <li key={s.skill}>
            {label(s.skill)} · level {s.level} · {s.basis} ·{' '}
            {s.independent_count} independent units
            <br />
            <span className="fm-note">
              {s.sources
                .map((t) =>
                  [sourceName(t.source), label(t.stream), label(t.authority)].join(' / '),
                )
                .join(', ')}
            </span>
          </li>
        ))}
      </ul>
      {!p.skills.length && <p>Status only. No skills are endorsed.</p>}
      {a && (
        <>
          <p>
            Role coverage {a.coverage}% ·{' '}
            {a.score === null
              ? 'Range ' + a.points_low + '–' + a.points_high
              : 'Score ' + a.score}{' '}
            / 100 · Cutoff {label(a.cutoff_state)}
          </p>
          {a.strength && (
            <p>
              Strength · {label(a.strength.skill)} at level {a.strength.level}
            </p>
          )}
          {a.rows.map((row) => (
            <p key={row.skill} className="fm-note">
              {label(row.skill)} · {row.required ? 'Required' : 'Optional'} ·
              Target {row.target} · Weight {row.weight}% ·{' '}
              {row.points === null ? 'Unknown' : row.points + ' points'}
            </p>
          ))}
        </>
      )}
      <p className="fm-note">
        Expires {time(new Date(p.expires * 1000).toISOString())}
      </p>
    </>
  )
}

export function ShareDialog({
  id,
  applications,
  close,
  issued,
}: {
  id: string
  applications: Invitation[]
  close: () => void
  issued: (message: string) => void
}) {
  const { data, error: loadError } = useRead<Report>('/analyses/' + id)
  const [skills, setSkills] = useState<string[]>([])
  const [recipient, setRecipient] = useState('')
  const [days, setDays] = useState(30)
  const [search, setSearch] = useState(false)
  const [cohort, setCohort] = useState(false)
  const [identity, setIdentity] = useState({ name: '', college: '' })
  const [preview, setPreview] = useState<Preview>()
  const { busy, error, run, setError } = useTask()
  const hidden = Object.fromEntries(
    Object.entries(identity).filter(([, value]) => recipient && value.trim()),
  )
  const publish = () =>
    run(async () => {
      if (!preview) return
      const holder_public_jwk = await createHolder(preview.preview_id)
      const result = await api<Card & { disclosures: Record<string, string>; reused?: boolean }>(
        '/cards',
        {
          preview_id: preview.preview_id,
          digest: preview.digest,
          holder_public_jwk,
          identity: hidden,
        },
      )
      if (Object.keys(hidden).length) {
        try {
          if (result.reused) throw new Error()
          await storeDisclosures(result.id, result.disclosures)
        } catch {
          issued(
            'Card shared, but the private fields could not be saved. Revoke the card and issue it again to enable identity requests.',
          )
          return
        }
      }
      issued(recipient ? 'Shared with the selected employer.' : 'Public link created.')
    })
  return (
    <Dialog
      title={preview ? 'Confirm your share' : 'Share a proof card'}
      close={() => {
        if (!busy) close()
      }}
    >
      {!data ? (
        <Loading error={loadError} />
      ) : preview ? (
        <div className="stack">
          <Summary projection={preview.projection} />
          {recipient && (
            <>
              <p>
                Skill search {search ? 'on' : 'off'} · Cohort analytics {cohort ? 'on' : 'off'}.
                This replaces any previous share for this application.
              </p>
              {Object.keys(hidden).length > 0 && (
                <p>
                  The employer can request {Object.keys(hidden).join(' and ')}. Values stay hidden
                  until you approve a request on this device.
                </p>
              )}
            </>
          )}
          <p className="fm-note">
            Recipients can save a copy. Revoking ends future online access.
          </p>
          <div className="row">
            <button className="button" disabled={busy} onClick={publish}>
              {recipient ? 'Share with employer' : 'Create public link'}
            </button>
            <button
              className="secondary"
              disabled={busy}
              onClick={() => {
                setPreview(undefined)
                setError('')
              }}
            >
              Edit selection
            </button>
          </div>
        </div>
      ) : (
        <form
          className="stack"
          onSubmit={(event) => {
            event.preventDefault()
            run(async () =>
              setPreview(
                await api<Preview>('/cards/preview', {
                  analysis_id: id,
                  skills,
                  days,
                  application_id: recipient || null,
                  search_allowed: !!recipient && search,
                  cohort_allowed: !!recipient && cohort,
                }),
              ),
            )
          }}
        >
          <fieldset
            disabled={busy}
            style={{ border: 0, padding: 0, margin: 0, minWidth: 0 }}
            className="stack"
          >
            {data.report.disposition === 'clear' ? (
              <div>
                {Object.entries(data.report.skills).map(([skill, info]) => (
                  <label className="check" key={skill}>
                    <input
                      type="checkbox"
                      checked={skills.includes(skill)}
                      onChange={() => setSkills(toggle(skills, skill))}
                    />
                    {label(skill)} · Level {info.level}
                  </label>
                ))}
              </div>
            ) : (
              <p>Evidence marked {label(data.report.disposition)}. Only its status can be shared.</p>
            )}
            <label>
              Audience
              <select
                value={recipient}
                onChange={(e) => {
                  setRecipient(e.target.value)
                  setSearch(false)
                  setCohort(false)
                  setIdentity({ name: '', college: '' })
                }}
              >
                <option value="">Public link</option>
                {applications.map((a) => (
                  <option key={a.application_id} value={a.application_id}>
                    {a.organization} · {a.title} · v{a.version}
                  </option>
                ))}
              </select>
            </label>
            <label>
              Days of access, limited by evidence consent
              <input
                required
                type="number"
                min={1}
                max={90}
                value={days || ''}
                onChange={(e) => setDays(Number(e.target.value))}
              />
            </label>
            {recipient && (
              <div>
                <label className="check">
                  <input
                    type="checkbox"
                    checked={search}
                    onChange={(e) => setSearch(e.target.checked)}
                  />
                  Allow skill search for this role
                </label>
                <label className="check">
                  <input
                    type="checkbox"
                    checked={cohort}
                    onChange={(e) => setCohort(e.target.checked)}
                  />
                  Include in cohort analytics
                </label>
                <p className="fm-note">
                  Optional self-reported fields go to the issuer for signing. Your encrypted
                  wallet stays in this browser; clearing it requires reissuing the card.
                </p>
                {(['name', 'college'] as const).map((key) => (
                  <label key={key}>
                    {label(key)} (optional)
                    <input
                      autoComplete="off"
                      maxLength={120}
                      value={identity[key]}
                      onChange={(e) => setIdentity({ ...identity, [key]: e.target.value })}
                    />
                  </label>
                ))}
              </div>
            )}
            <button className="button" disabled={data.report.disposition === 'clear' && !skills.length}>
              Preview card
            </button>
          </fieldset>
        </form>
      )}
      <Notice error={error} />
    </Dialog>
  )
}

function Request({
  request: r,
  card,
  refresh,
}: {
  request: IdentityRequest
  card: Card
  refresh: () => void
}) {
  const [fields, setFields] = useState<string[]>([])
  const { busy, run, error, setError } = useTask()
  const path = '/reveal-requests/' + r.id
  const pending = r.status === 'pending'
  function approve() {
    run(async () => {
      const challenge = await api<Challenge>(path + '/challenge', { fields })
      let presentation: string
      try {
        presentation = await present(card.id, card.token, fields, challenge.audience, challenge.nonce)
      } catch {
        setError(
          'Open the browser used to issue this card. If the wallet was cleared, revoke and reissue the card.',
        )
        return
      }
      await api(path + '/present', { nonce: challenge.nonce, presentation })
      refresh()
    })
  }
  return (
    <div className="fm-card pad" style={{ marginBottom: 14 }}>
      <h3 className="card-title">
        {r.organization} · {r.role}
      </h3>
      <p className="fm-note">
        {label(r.purpose)} · {label(r.status)} until {time(r.expires)}
      </p>
      {pending ? (
        <>
          <p className="note" style={{ marginTop: 8 }}>
            Choose the fields this employer may see for up to 24 hours. They can copy what they see.
          </p>
          <div style={{ marginTop: 8 }}>
            {r.fields.map((field) => (
              <label key={field} className="fm-checkline" style={{ padding: '4px 0' }}>
                <input
                  type="checkbox"
                  disabled={busy}
                  checked={fields.includes(field)}
                  onChange={() => setFields(toggle(fields, field))}
                />
                <span>{label(field)}</span>
              </label>
            ))}
          </div>
        </>
      ) : (
        <p className="note" style={{ marginTop: 8 }}>
          Shared fields · {r.fields.map(label).join(', ')}
        </p>
      )}
      <div className="fm-inline-actions">
        {pending && (
          <button className="fm-btn primary sm" onClick={approve} disabled={!fields.length || busy}>
            Approve selected fields
          </button>
        )}
        <button
          className="fm-btn secondary sm"
          disabled={busy}
          onClick={() =>
            run(async () => {
              await api(path, undefined, 'DELETE')
              refresh()
            })
          }
        >
          {pending ? 'Deny request' : 'Revoke identity access'}
        </button>
      </div>
      <Notice error={error} />
    </div>
  )
}

export default function Sharing({
  id,
  close,
  applications,
  refresh,
}: {
  id: string | null
  close: () => void
  applications: Invitation[]
  refresh: () => void
}) {
  const cards = useRead<Card[]>('/cards')
  const requests = useRead<IdentityRequest[]>('/me/requests')
  const { busy, run, error } = useTask()
  const [message, setMessage] = useState('')
  const [revoking, setRevoking] = useState<Card>()
  const [details, setDetails] = useState<Card>()
  function reload() {
    cards.refresh()
    requests.refresh()
    refresh()
  }
  const now = Date.now()
  const activeCount = cards.data?.filter((card) => new Date(card.expires).getTime() > now).length ?? 0
  return (
    <>
      {id && (
        <ShareDialog
          key={id}
          id={id}
          applications={applications}
          close={close}
          issued={(msg) => {
            setMessage(msg)
            close()
            reload()
          }}
        />
      )}
      <section className="fm-section" aria-labelledby="proof-cards-title">
        <div className="fm-section-head">
          <h2 id="proof-cards-title">
            Proof cards {cards.data ? <span className="fm-count">{activeCount} active</span> : null}
          </h2>
        </div>
        {message ? (
          <p role="status" className="note" style={{ marginBottom: 8 }}>
            {message}
          </p>
        ) : null}
        <Notice error={cards.error || requests.error || error} />

        {requests.data?.map((request) => {
          const card = cards.data?.find((item) => item.id === request.card_id)
          return card ? (
            <Request key={request.id} card={card} request={request} refresh={reload} />
          ) : null
        })}

        {cards.error ? (
          <button className="fm-btn secondary sm" onClick={cards.refresh}>
            Retry cards
          </button>
        ) : cards.data === undefined ? (
          <Loading />
        ) : cards.data.length === 0 ? (
          <div className="fm-card pad">
            <p className="note">
              No proof cards yet. Open an evidence report and choose Share a proof card.
            </p>
          </div>
        ) : (
          <div className="fm-card">
            {cards.data.map((card) => {
              const url = '/verify/' + card.handle
              const expired = new Date(card.expires).getTime() <= now
              const skills = card.projection.skills.map((s) => label(s.skill)).join(', ')
              return (
                <div className="fm-rowitem" key={card.id}>
                  <div className="fm-rowmain">
                    <span className="fm-rowtitle">
                      {card.application_id
                        ? `${card.projection.role} · ${card.projection.organization}`
                        : 'Public blind link'}
                    </span>
                    <span className="fm-rowspec">
                      <span>
                        {card.application_id
                          ? `Shared ${new Date(card.created).toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric', timeZone: 'Asia/Kolkata' })}`
                          : 'Anyone with the link'}
                      </span>
                      <span className="dot">·</span>
                      <span>{skills || label(card.projection.status)}</span>
                      <span className="dot">·</span>
                      <span>until {time(card.expires)}</span>
                    </span>
                  </div>
                  <div className="fm-rowend">
                    <Status value={expired ? 'expired' : 'active'} />
                    <a className="fm-btn secondary sm" href={url} target="_blank" rel="noreferrer">
                      Open link
                    </a>
                    <button type="button" className="fm-btn ghost sm" onClick={() => setDetails(card)}>
                      Details
                    </button>
                  </div>
                </div>
              )
            })}
          </div>
        )}
      </section>

      {details && (
        <Dialog title="Proof card details" close={() => setDetails(undefined)}>
          <div className="stack">
            <Summary projection={details.projection} />
            <div className="row">
              <CopyButton value={location.origin + '/verify/' + details.handle} text="Copy link" />
              <a className="secondary" href={'/verify/' + details.handle} target="_blank" rel="noreferrer">
                Open link
              </a>
            </div>
            <div>
              <button
                type="button"
                className="secondary"
                disabled={busy}
                onClick={() => {
                  setRevoking(details)
                  setDetails(undefined)
                }}
              >
                Revoke share
              </button>
            </div>
          </div>
        </Dialog>
      )}

      {revoking && (
        <Dialog title="End access to this card?" close={() => setRevoking(undefined)}>
          <p>
            This ends online access and any identity grants. Copies already saved remain with
            recipients.
          </p>
          <div className="row" style={{ marginTop: 12 }}>
            <button
              className="button"
              disabled={busy}
              onClick={() =>
                run(async () => {
                  await api('/cards/' + revoking.id, undefined, 'DELETE')
                  setRevoking(undefined)
                  setMessage('Share revoked.')
                  reload()
                })
              }
            >
              Confirm revocation
            </button>
            <button className="secondary" disabled={busy} onClick={() => setRevoking(undefined)}>
              Keep card
            </button>
          </div>
        </Dialog>
      )}
    </>
  )
}
