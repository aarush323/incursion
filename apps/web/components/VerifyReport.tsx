'use client'

import { CalendarDays, Download, Printer, ShieldCheck } from 'lucide-react'
import Link from 'next/link'
import { QRCodeSVG } from 'qrcode.react'
import { date, sourceName, time } from '../lib/api'
import s from './verify.module.css'
import {
  COPY,
  dispositionLabel,
  fieldName,
  shortRef,
  skillName,
  statusTone,
  type Locale,
  type PublicPayload,
} from './verifyCopy'

export default function VerifyReport({
  payload,
  locale,
  onlineActive,
  checkedAt,
  qrTarget,
  mode,
  onLocale,
  onPrint,
  onDownload,
}: {
  payload: PublicPayload
  locale: Locale
  /** null when the issuer service could not confirm current status (import mode) */
  onlineActive: boolean | null
  checkedAt: string | null
  qrTarget: string | null
  mode: 'page' | 'file'
  onLocale: (locale: Locale) => void
  onPrint: () => void
  onDownload: () => void
}) {
  const copy = COPY[locale]
  const projection = payload.projection
  const skills = projection.skills
  const ref = shortRef(payload.card_id)

  const limits: string[] = []
  if (projection.synthetic) limits.push(copy.limitSynthetic)
  if (projection.partial) limits.push(copy.limitPartial)
  if (projection.status && projection.status !== 'clear') {
    limits.push(
      copy.limitStatus.replace(
        '{status}',
        dispositionLabel(locale, projection.status),
      ),
    )
  }
  limits.push(copy.limitNoIdentity)
  limits.push(
    copy.limitExpiry.replace('{date}', date(payload.exp, locale === 'hi')),
  )

  const evidenceTone = statusTone(projection.status || 'unknown')
  const headline =
    skills.length > 0 ? skillName(locale, skills[0].skill) : copy.workRecord

  return (
    <section className={s.credential} aria-labelledby="credential-title">
      <div className={s.masthead}>
        <div className={s.wordmarkRow}>
          <span className={s.wordmark}>Fieldmark</span>
          <span className={s.refRow}>
            <span className={s.refLabel}>{copy.issueRef}</span>
            <span className={s.refValue}>{ref}</span>
          </span>
          {projection.synthetic ? (
            <span className="demo">{copy.demoBadge}</span>
          ) : null}
        </div>
        <div className={s.langSwitch} role="group" aria-label="Language / भाषा">
          <button
            type="button"
            className={locale === 'en' ? s.langOn : s.langOff}
            aria-pressed={locale === 'en'}
            onClick={() => onLocale('en')}
          >
            English
          </button>
          <button
            type="button"
            className={locale === 'hi' ? s.langOn : s.langOff}
            aria-pressed={locale === 'hi'}
            onClick={() => onLocale('hi')}
          >
            हिन्दी
          </button>
        </div>
      </div>

      <div className={s.band} aria-hidden="true" />

      <div className={s.statusRow}>
        <span className="status green">
          <ShieldCheck aria-hidden="true" size={14} />
          {copy.signatureVerified}
        </span>
        {onlineActive === true ? (
          <span className="status green">{copy.onlineActive}</span>
        ) : onlineActive === false ? (
          <span className="status amber">{copy.onlineUnconfirmed}</span>
        ) : null}
        <span className={`status ${evidenceTone}`}>
          {dispositionLabel(locale, projection.status || 'unknown')}
        </span>
        {mode === 'file' ? (
          <span className="status blue">{copy.fileSigVerified}</span>
        ) : null}
      </div>

      <div className={s.grid}>
        <div className={s.main}>
          <h1 className={s.title} id="credential-title">
            {headline}
          </h1>

          <div className={s.meta}>
            <div>
              <span className={s.metaLabel}>{copy.issuer}</span>
              <span className={s.metaValue}>
                {payload.iss === 'fieldmark' || payload.iss === 'fieldmark-demo'
                  ? 'Fieldmark'
                  : payload.iss}
              </span>
            </div>
            <div>
              <span className={s.metaLabel}>{copy.issued}</span>
              <span className={s.metaValue}>
                {date(payload.iat, locale === 'hi')}
              </span>
            </div>
            <div>
              <span className={s.metaLabel}>{copy.validUntil}</span>
              <span className={s.metaValue}>
                {date(payload.exp, locale === 'hi')}
              </span>
            </div>
          </div>

          <h2 className={s.sectionTitle}>{copy.evidenceTitle}</h2>
          {skills.length === 0 ? (
            <p className={s.emptyNote}>{copy.noSkills}</p>
          ) : (
            <ul className={s.proofList}>
              {skills.map((proof, index) => (
                <li key={`${proof.skill}-${index}`} className={s.proofRow}>
                  <div className={s.proofHead}>
                    <span className={s.proofSkill}>
                      {skillName(locale, proof.skill)}
                    </span>
                    <span className="status blue">
                      {copy.level.replace('{level}', String(proof.level))}
                    </span>
                  </div>
                  <p className={s.proofBasis}>{proof.basis}</p>
                  <p className={s.proofSources}>
                    {proof.sources.length > 0
                      ? proof.sources
                          .map((source) => sourceName(source.source))
                          .join(' · ')
                      : copy.noSource}
                    {' · '}
                    {copy.observations.replace(
                      '{count}',
                      String(proof.independent_count),
                    )}
                  </p>
                </li>
              ))}
            </ul>
          )}

          <h2 className={s.sectionTitle}>{copy.fieldsTitle}</h2>
          <p className={s.fieldsLine}>
            {payload.fields.length === 0
              ? copy.fieldsNone
              : copy.fieldsList.replace(
                  '{fields}',
                  payload.fields
                    .map((field) => fieldName(locale, field))
                    .join(', '),
                )}
          </p>

          <h2 className={s.sectionTitle}>{copy.limitsTitle}</h2>
          <ul className={s.limitsList}>
            {limits.map((limit) => (
              <li key={limit}>{limit}</li>
            ))}
          </ul>

          <p className={s.footNote}>
            {copy.footNote.replace(
              '{time}',
              checkedAt ? time(checkedAt) : copy.onlineUnconfirmed,
            )}
          </p>

          <p className={s.printNote}>{copy.printNote.replace('{ref}', ref)}</p>
        </div>

        <aside className={s.side}>
          {qrTarget ? (
            <div className={s.qrBlock}>
              <div
                className={s.qrBox}
                role="img"
                aria-label={copy.qrLabel}
                title={qrTarget}
              >
                <QRCodeSVG
                  value={qrTarget}
                  size={112}
                  marginSize={2}
                  level="M"
                />
              </div>
              <p className={s.qrCaption}>
                {copy.verifyOnline}
                <span className={s.qrRef}>{ref}</span>
              </p>
              <span className="srOnly">{qrTarget}</span>
            </div>
          ) : null}

          <div className={s.actions}>
            <button
              type="button"
              className="button secondary"
              onClick={onPrint}
            >
              <Printer aria-hidden="true" size={17} />
              {copy.print}
            </button>
            <button
              type="button"
              className="button secondary"
              onClick={onDownload}
            >
              <Download aria-hidden="true" size={17} />
              {copy.download}
            </button>
            {mode === 'file' && payload.projection.audience === 'public' ? (
              <Link
                className="button secondary"
                href={`/verify/${encodeURIComponent(payload.card_id)}`}
              >
                {copy.openPublicPage}
              </Link>
            ) : null}
          </div>

          <p className={s.checkedLine}>
            <CalendarDays aria-hidden="true" size={14} />
            {checkedAt
              ? copy.checkedLine.replace('{time}', time(checkedAt))
              : copy.onlineUnconfirmed}
          </p>
        </aside>
      </div>
    </section>
  )
}
