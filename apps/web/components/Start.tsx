'use client'
import Link from 'next/link'
import {
  ArrowRight,
  ArrowUpRight,
  ShieldCheck,
  BriefcaseBusiness,
  UserRound,
} from 'lucide-react'
import { api, useTask } from '../lib/api'
import { home } from '../lib/routes'
import type { User } from '../lib/types'
import { Brand, Notice } from './Common'
export function Start({
  login,
  invite,
  user,
  synthetic,
}: {
  login?: string
  invite: boolean
  user?: User
  synthetic: boolean
}) {
  const { run, error, busy } = useTask()
  return (
    <main className="start">
      <header className="landingHead">
        <Brand />
        <div className="row">
          {synthetic && <span className="demo">Synthetic workspace</span>}
          <Link
            className="secondary"
            href={user ? home(user) : login ? '/' : '/login'}
          >
            {user ? 'Workspace' : login ? 'Back' : 'Sign in'} <ArrowUpRight />
          </Link>
        </div>
      </header>
      <section className="hero">
        <div className="intro">
          {login ? (
            <form
              className="stack"
              onSubmit={(e) => {
                e.preventDefault()
                const form = new FormData(e.currentTarget)
                run(async () => {
                  const actor = await api<User>(
                    '/auth/login',
                    Object.fromEntries(form),
                  )
                  location.replace(
                    invite && actor.kind === 'candidate'
                      ? '/invite' + location.hash
                      : home(actor),
                  )
                })
              }}
            >
              <div className="eyebrow">
                <UserRound size={16} />
                {invite
                  ? 'Private invitation'
                  : login === 'employer'
                    ? 'Hiring console'
                    : login === 'candidate'
                      ? 'Candidate workspace'
                      : 'Secure workspace'}
              </div>
              <h1>Welcome back.</h1>
              <p>
                {invite
                  ? 'Sign in to preview your invitation before sharing any evidence.'
                  : 'Sign in with your Fieldmark account.'}
              </p>
              <label>
                Email address
                <input
                  required
                  type="email"
                  autoComplete="username"
                  name="email"
                />
              </label>
              <label>
                Password
                <input
                  required
                  minLength={8}
                  autoComplete="current-password"
                  type="password"
                  name="password"
                />
              </label>
              <Notice error={error} />
              <button disabled={busy} className="primary">
                {busy ? 'Signing in…' : 'Sign in'}
                <ArrowRight />
              </button>
            </form>
          ) : (
            <>
              <div className="eyebrow">
                <span className="rule" /> Verified proof of work
              </div>
              <h1>
                Hire by real work,
                <br />
                <em>not résumé claims.</em>
              </h1>
              <p>
                Turn real coding sessions, commits, and problem-solving into a
                tamper-evident work record. Candidates stay blind until they
                choose to reveal their name and college to an employer.
              </p>
              <div className="heroActions">
                <Link
                  className="primary"
                  href={user ? home(user) : '/login/candidate'}
                >
                  {user ? 'Open workspace' : 'Build my work record'}
                  <ArrowRight />
                </Link>
                {!user && (
                  <Link className="textLink" href="/login/employer">
                    <BriefcaseBusiness />
                    Open hiring console
                  </Link>
                )}
              </div>
            </>
          )}
        </div>
      </section>
      <footer className="landingFoot">
        <span className="row">
          <ShieldCheck size={18} /> Identity stays private until you choose to
          share it.
        </span>
        <span className="row">
          <Link className="textLink" href="/evaluation">
            Benchmark &amp; evaluation <ArrowUpRight />
          </Link>
          <Link className="textLink" href="/verify">
            Verify a record <ArrowUpRight />
          </Link>
        </span>
      </footer>
    </main>
  )
}
