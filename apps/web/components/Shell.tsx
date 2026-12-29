'use client'
import Link from 'next/link'
import {LogOut} from 'lucide-react'
import {api, useTask} from '../lib/api'
import type {User} from '../lib/types'
import {Notice} from './Common'

const ROLE_LABEL: Record<User['kind'], string> = {
  candidate: 'Candidate',
  manager: 'Hiring manager',
  reviewer: 'Reviewer',
}
const ACCOUNT_NAME: Record<User['kind'], string> = {
  candidate: 'Personal workspace',
  manager: 'Hiring console',
  reviewer: 'Review desk',
}

export type NavItem = {href: string; label: string; current?: boolean}

export function roleNav(kind: User['kind'], current?: string): NavItem[] {
  if (kind === 'candidate') {
    return [
      {href: '/passport', label: 'Home', current: current === 'home'},
      {href: '/passport/evidence', label: 'Evidence', current: current === 'evidence'},
    ]
  }
  if (kind === 'manager') return [{href: '/work/roles', label: 'Roles', current: true}]
  return [{href: '/work/reviews', label: 'Reviews', current: true}]
}

export function AppShell({
  user,
  context,
  nav,
  children,
}: {
  user: User
  context: string
  nav: NavItem[]
  children: React.ReactNode
}) {
  const {run, busy, error} = useTask()
  return (
    <div className="fm">
      <a className="skip" href="#main">
        Skip to content
      </a>
      <header className="fm-topbar">
        <Link className="fm-brand" href="/" aria-label="Fieldmark home">
          <svg width="30" height="23" viewBox="0 0 36 28" fill="currentColor" aria-hidden="true">
            <path d="M0 25 12 4l4.5 8L9 25zM12 25 25 2l11 23h-7l-5-11-6 11z" />
          </svg>
          Fieldmark
        </Link>
        <span className="fm-ctx">{context}</span>
        <nav className="fm-nav" aria-label={context}>
          {nav.map((item) => (
            <Link
              key={item.href}
              href={item.href}
              className="fm-navlink"
              aria-current={item.current ? 'page' : undefined}
            >
              {item.label}
            </Link>
          ))}
        </nav>
        <div className="fm-account">
          <span className="fm-avatar" aria-hidden="true">
            {user.alias[0]?.toUpperCase() ?? 'F'}
          </span>
          <span className="fm-acc-text">
            <span className="fm-acc-name">{user.alias}</span>
            <span className="fm-acc-role">
              {ROLE_LABEL[user.kind]} · {ACCOUNT_NAME[user.kind]}
            </span>
          </span>
          <button
            type="button"
            className="fm-signout"
            disabled={busy}
            aria-label="Sign out"
            title="Sign out"
            onClick={() =>
              run(async () => {
                await api('/auth/logout', {})
                location.replace('/')
              })
            }
          >
            <LogOut size={17} />
          </button>
        </div>
        {error ? <div style={{flexBasis: '100%'}}><Notice error={error} /></div> : null}
      </header>
      <main className="fm-wrap" id="main">
        {children}
      </main>
    </div>
  )
}
