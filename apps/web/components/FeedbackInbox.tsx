'use client'

import {useState} from 'react'
import {Inbox} from 'lucide-react'
import {api, date, explain, label, useRead} from '../lib/api'
import {Loading, Notice} from './Common'
import styles from './application.module.css'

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
    <section className={styles.inbox} aria-labelledby="feedback-inbox-title">
      <header className={styles.inboxHead}>
        <h2 id="feedback-inbox-title">
          <Inbox aria-hidden="true" />
          Feedback inbox
        </h2>
        {inbox.data !== undefined ? (
          unread > 0 ? (
            <span className={styles.inboxCount} aria-label={`${unread} unread`}>
              {unread} unread
            </span>
          ) : null
        ) : null}
      </header>
      <p className="lede" style={{margin: 0}}>
        Feedback employers have sent to you. Notes they keep about your
        application are private and never appear here.
      </p>

      {error ? <Notice error={error} /> : null}

      {inbox.error ? (
        <>
          <Notice error={inbox.error} />
          <button className="button secondary" onClick={inbox.refresh}>
            Retry
          </button>
        </>
      ) : inbox.data === undefined ? (
        <Loading />
      ) : inbox.data.length === 0 ? (
        <p className="emptyNote">
          No feedback yet. When an employer deliberately sends you feedback, it
          appears here.
        </p>
      ) : (
        <ul className={styles.messageList}>
          {inbox.data.map((message) => (
            <li
              key={message.id}
              className={message.read ? styles.messageRow : `${styles.messageRow} ${styles.unread}`}
            >
              <div className={styles.messageHead}>
                <span className={styles.messageFrom}>
                  {message.organization} · {message.role}
                </span>
                {message.read ? null : (
                  <span className={styles.inboxCount} aria-label="Unread">
                    New
                  </span>
                )}
              </div>
              <p className={styles.messageText}>{message.text}</p>
              <div className={styles.messageFoot}>
                <span className={styles.messageDate}>{date(message.created)}</span>
                {message.skill_ids.length > 0 ? (
                  <span className={styles.chips}>
                    {message.skill_ids.map((skill) => (
                      <span key={skill} className={styles.chip}>
                        {label(skill)}
                      </span>
                    ))}
                  </span>
                ) : null}
                {message.read ? null : (
                  <button
                    className={styles.markRead}
                    onClick={() => mark(message.id)}
                    disabled={marking !== null}
                  >
                    {marking === message.id ? 'Marking…' : 'Mark as read'}
                  </button>
                )}
              </div>
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}
