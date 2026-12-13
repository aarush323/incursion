'use client'

import Link from 'next/link'
import { useEffect, useState } from 'react'
import { api } from '../lib/api'
import { Brand, Notice } from './Common'
import VerifyReport from './VerifyReport'
import {
  COPY,
  type Locale,
  type KeySet,
  type PublicPayload,
  parseImportedToken,
  verifyToken,
  downloadBlindFile,
  tamperToken,
} from './verifyCopy'
import s from './verify.module.css'

type Receipt = { token: string; checked_at: string }
type Verified = { payload: PublicPayload; receipt: Receipt }
type Result = Verified | 'invalid' | 'unavailable' | 'tampered'

async function check(
  handle: string | undefined,
  file: string,
  modified: boolean,
): Promise<Result> {
  const keys = await api<KeySet>('/public/keys')
  const read = (id: string) =>
    api<Receipt>('/public/cards/' + encodeURIComponent(id))
  const online = handle ? await read(handle) : null
  const original = online?.token ?? file
  const result = await verifyToken(
    modified ? tamperToken(original) : original,
    keys,
    handle,
  )
  if (!result.payload)
    return modified && result.reason === 'signature' ? 'tampered' : 'invalid'
  const receipt = online ?? (await read(result.payload.card_id))
  if (receipt.token !== result.token) return 'invalid'
  return { payload: result.payload, receipt }
}

export default function Verify({ handle }: { handle?: string }) {
  const [locale, setLocale] = useState<Locale>('en')
  const copy = COPY[locale]
  const [file, setFile] = useState('')
  const [modified, setModified] = useState(false)
  const [round, setRound] = useState(0)
  const [result, setResult] = useState<Result>()
  const [badFile, setBadFile] = useState(false)
  const ready = !!(handle || file)
  useEffect(() => {
    if (!ready) return
    let alive = true
    let timer: number
    const retry = () => {
      setResult(undefined)
      setRound((x) => x + 1)
    }
    const focus = () => retry()
    window.addEventListener('focus', focus)
    check(handle, file, modified)
      .then((value) => {
        if (!alive) return
        setResult(value)
        if (typeof value === 'object') {
          timer = window.setTimeout(
            retry,
            Math.max(1, Math.min(60000, value.payload.exp * 1000 - Date.now())),
          )
        }
      })
      .catch(() => {
        if (alive) setResult('unavailable')
      })
    return () => {
      alive = false
      clearTimeout(timer)
      window.removeEventListener('focus', focus)
    }
  }, [handle, file, modified, round, ready])
  const demo = typeof result === 'object' && result.payload.projection.synthetic
  return (
    <div className="publicPage" lang={locale}>
      <header className={'publicHead ' + s.controls}>
        <Brand />
        <div className="row">
          {handle && <Link href="/verify">{copy.verifyFileLink}</Link>}
          <Link href="/login">{copy.signIn}</Link>
        </div>
      </header>
      <main className="publicMain">
        {!handle && (
          <section className={'panel ' + s.controls}>
            <h1>{copy.importTitle}</h1>
            <p>{copy.importLede}</p>
            <input
              aria-label={copy.importChoose}
              type="file"
              accept=".json,.jwt,.sd-jwt,.txt"
              onChange={async (e) => {
                const selected = e.target.files?.[0]
                if (!selected) return
                setFile('')
                setBadFile(false)
                setModified(false)
                setResult(undefined)
                try {
                  if (selected.size > 128000) throw new Error()
                  setFile(parseImportedToken(await selected.text()))
                } catch {
                  setBadFile(true)
                }
              }}
            />
            {badFile && <Notice error={copy.importBadFile} />}
          </section>
        )}
        {ready &&
          (!result ? (
            <p role="status">{copy.loading}</p>
          ) : typeof result === 'string' ? (
            <section className="panel">
              <h2>{copy.failTitle}</h2>
              <Notice
                error={
                  result === 'tampered'
                    ? copy.tamperFailed
                    : result === 'invalid'
                      ? copy.failSignature
                      : copy.failStatus
                }
              />
              {!modified && (
                <button
                  className="secondary"
                  onClick={() => {
                    setResult(undefined)
                    setRound((x) => x + 1)
                  }}
                >
                  {copy.retry}
                </button>
              )}
            </section>
          ) : (
            <VerifyReport
              payload={result.payload}
              locale={locale}
              onlineActive
              checkedAt={result.receipt.checked_at}
              qrTarget={location.origin + '/verify/' + result.payload.card_id}
              mode={handle ? 'page' : 'file'}
              onLocale={setLocale}
              onPrint={() => window.print()}
              onDownload={() =>
                downloadBlindFile(
                  result.receipt.token,
                  result.payload.card_id,
                  result.payload.iss,
                  result.receipt.checked_at,
                )
              }
            />
          ))}
        {(demo || modified) && (
          <section className={'panel ' + s.controls}>
            <h2>{copy.tamperTitle}</h2>
            <p>{copy.tamperExplain}</p>
            <button
              className="secondary"
              onClick={() => {
                setResult(undefined)
                setModified(!modified)
              }}
            >
              {modified ? copy.tamperRestore : copy.tamperCorrupt}
            </button>
          </section>
        )}
      </main>
    </div>
  )
}
