'use client'

import { useState } from 'react'
import { api, date, explain, label, useRead } from '../lib/api'
import { Loading, Notice } from './Common'

type Message = {
  id: string
  created: string
  role: string
  organization: string
  text: string
  skill_ids: string[]
  read: boolean
}

export default function FeedbackInbox() {
  const inbox = useRead<Message[]>('/me/inbox')
  const [marking, setMarking] = useState<string | null>(null)
  const [error, setError] = useState('')
  const [open, setOpen] = useState<string | null>(null)

  const mark = async (id: string) => {
    if (marking) return
    setMarking(id)
    setError('')
    try {
      await api(`/inbox/${id}/read`, {})
      inbox.refresh()
    } catch (problem) {
      setError(explain(problem))
    } finally {
      setMarking(null)
    }
  }

  const unread = inbox.data?.filter((message) => !message.read).length ?? 0

  return (
    <section className="fm-section" aria-labelledby="feedback-inbox-title">
      <div className="fm-section-head">
        <h2 id="feedback-inbox-title">
          Feedback
          {inbox.data !== undefined && unread > 0 ? (
            <span className="fm-count">{unread} unread</span>
          ) : null}
        </h2>
      </div>
      {error ? <Notice error={error} /> : null}
      {inbox.error ? (
        <>
          <Notice error={inbox.error} />
          <button className="fm-btn secondary sm" onClick={inbox.refresh}>
            Retry
          </button>
        </>
      ) : inbox.data === undefined ? (
        <Loading />
      ) : inbox.data.length === 0 ? (
        <div className="fm-card pad">
          <p className="note">
            No feedback yet. When an employer deliberately sends you feedback, it appears here.
          </p>
        </div>
      ) : (
        <div className="fm-card">
          {inbox.data.map((message) => {
            const expanded = open === message.id
            return (
              <div key={message.id}>
                <div className="fm-rowitem">
                  <div className="fm-rowmain">
                    <span className="fm-rowtitle">
                      {message.read ? '' : 'New feedback from '}
                      {message.organization} · {message.role}
                    </span>
                    <span className="fm-rowspec">
                      <span>{date(message.created)}</span>
                      {message.skill_ids.length > 0 ? (
                        <>
                          <span className="dot">·</span>
                          <span>{message.skill_ids.map(label).join(', ')}</span>
                        </>
                      ) : null}
                    </span>
                  </div>
                  <div className="fm-rowend">
                    {message.read ? null : (
                      <span className="fm-chip skill">New</span>
                    )}
                    <button
                      type="button"
                      className="fm-btn secondary sm"
                      aria-expanded={expanded}
                      onClick={() => setOpen(expanded ? null : message.id)}
                    >
                      {expanded ? 'Hide feedback' : 'Read feedback'}
                    </button>
                  </div>
                </div>
                {expanded ? (
                  <div className="fm-feedback-body">
                    <p>{message.text}</p>
                    {message.read ? null : (
                      <button
                        type="button"
                        className="fm-btn secondary sm"
                        style={{ marginTop: 10 }}
                        onClick={() => mark(message.id)}
                        disabled={marking !== null}
                      >
                        {marking === message.id ? 'Marking…' : 'Mark as read'}
                      </button>
                    )}
                  </div>
                ) : null}
              </div>
            )
          })}
        </div>
      )}
    </section>
  )
}
