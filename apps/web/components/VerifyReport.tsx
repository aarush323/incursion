'use client'

import {
  CalendarDays,
  Download,
  Printer,
  ShieldAlert,
  ShieldCheck,
} from 'lucide-react'
import Link from 'next/link'
import { QRCodeSVG } from 'qrcode.react'
import { date, label, sourceName, time } from '../lib/api'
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

const SUMMARY_COPY: Record<Locale, { title: string; limits: string }> = {
  en: { title: 'Plain-language summary', limits: 'Summary limitations' },
  hi: { title: 'सरल भाषा सारांश', limits: 'सारांश की सीमाएँ' },
}

const SHEET_COPY: Record<
  Locale,
  {
    kicker: string
    confirmedTitle: string
    confirmedBody: string
    unconfirmedTitle: string
    unconfirmedBody: string
    provesTitle: string
    proves: string[]
    provesSkills: string
    provesUnits: string
    limitsTitle: string
    limitIdentity: string
    limitIdentityFields: string
    limitSeniority: string
    limitScope: string
  }
> = {
  en: {
    kicker: 'Verified proof-of-work record',
    confirmedTitle: 'Record integrity confirmed',
    confirmedBody:
      'The signature on this record matches the Fieldmark issuer key, so nothing has been altered since it was issued. Any change to the signed file fails this check.',
    unconfirmedTitle: 'Signature intact · live status unconfirmed',
    unconfirmedBody:
      'The signature is valid, but the issuer service could not confirm whether this record is still active. Treat it as a valid copy of an earlier issue.',
    provesTitle: 'What this proves',
    proves: [
      'This record is authentic: it carries a valid Fieldmark signature and has not been altered since it was issued.',
    ],
    provesSkills:
      'The listed skills were demonstrated at the stated levels, in the sources named on each card.',
    provesUnits:
      'Each level is backed by the stated number of independent work units.',
    limitsTitle: 'What this does not prove',
    limitIdentity: 'Who the person is — no identity fields are attached to this record.',
    limitIdentityFields:
      'Who the person is — attached fields are self-reported and were not checked by Fieldmark.',
    limitSeniority:
      'Career seniority, years of experience or employment history. Levels describe evidence depth only.',
    limitScope: 'Anything beyond the skills and sources listed on this record.',
  },
  hi: {
    kicker: 'सत्यापित कार्य-प्रमाण रिकॉर्ड',
    confirmedTitle: 'रिकॉर्ड की अखंडता की पुष्टि हुई',
    confirmedBody:
      'इस रिकॉर्ड का हस्ताक्षर फ़ील्डमार्क जारीकर्ता कुंजी से मेल खाता है, इसलिए जारी होने के बाद से इसे बदला नहीं गया है। हस्ताक्षरित फ़ाइल में कोई भी बदलाव इस जाँच में विफल हो जाता है।',
    unconfirmedTitle: 'हस्ताक्षर सही है · लाइव स्थिति अपुष्ट',
    unconfirmedBody:
      'हस्ताक्षर वैध है, लेकिन जारीकर्ता सेवा यह पुष्टि नहीं कर सकी कि यह रिकॉर्ड अभी सक्रिय है या नहीं। इसे पुराने जारीकरण की वैध कॉपी मानें।',
    provesTitle: 'यह क्या सिद्ध करता है',
    proves: [
      'यह रिकॉर्ड प्रामाणिक है: इस पर फ़ील्डमार्क का वैध हस्ताक्षर है और जारी होने के बाद से इसे बदला नहीं गया है।',
    ],
    provesSkills:
      'सूचीबद्ध स्किलें बताए गए स्तरों पर, प्रत्येक कार्ड पर नामित स्रोतों में प्रदर्शित की गईं।',
    provesUnits:
      'प्रत्येक स्तर बताई गई संख्या में स्वतंत्र कार्य-इकाइयों पर आधारित है।',
    limitsTitle: 'यह क्या सिद्ध नहीं करता',
    limitIdentity: 'व्यक्ति कौन है — इस रिकॉर्ड में पहचान के विवरण संलग्न नहीं हैं।',
    limitIdentityFields:
      'व्यक्ति कौन है — संलग्न विवरण स्वयं बताए गए हैं और फ़ील्डमार्क ने उन्हें जाँचा नहीं है।',
    limitSeniority:
      'करियर वरिष्ठता, अनुभव के वर्ष या रोज़गार इतिहास। स्तर केवल प्रमाण की गहराई बताते हैं।',
    limitScope: 'इस रिकॉर्ड पर सूचीबद्ध स्किलों और स्रोतों से परे कुछ भी।',
  },
}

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
  const sheet = SHEET_COPY[locale]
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

  const proves = [...sheet.proves]
  if (skills.length > 0) proves.push(sheet.provesSkills)
  if (skills.length > 0) proves.push(sheet.provesUnits)
  const doesNotProve = [
    payload.fields.length === 0 ? sheet.limitIdentity : sheet.limitIdentityFields,
    sheet.limitSeniority,
    sheet.limitScope,
  ]

  const evidenceTone = statusTone(projection.status || 'unknown')
  const headline =
    skills.length > 0 ? skillName(locale, skills[0].skill) : copy.workRecord
  const confirmed = onlineActive !== false

  const summaryCopy = SUMMARY_COPY[locale]
  const summaryNarrative = (
    locale === 'hi'
      ? projection.summary?.narrative_hi
      : projection.summary?.narrative_en
  )?.trim()
  const summaryLimits = projection.summary?.limitations ?? []

  return (
    <section className={s.credential} aria-labelledby="credential-title">
      <div className={s.band} aria-hidden="true" />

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

      <div className={confirmed ? s.integrity : `${s.integrity} ${s.unconfirmed}`}>
        {confirmed ? (
          <ShieldCheck className={s.integrityIcon} aria-hidden="true" size={20} />
        ) : (
          <ShieldAlert className={s.integrityIcon} aria-hidden="true" size={20} />
        )}
        <div>
          <p className={s.integrityTitle}>
            {confirmed ? sheet.confirmedTitle : sheet.unconfirmedTitle}
          </p>
          <p className={s.integrityBody}>
            {confirmed ? sheet.confirmedBody : sheet.unconfirmedBody}
          </p>
        </div>
      </div>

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
          <p className={s.kicker}>{sheet.kicker}</p>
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

          <div className={s.callout}>
            <div className={`${s.calloutCol} ${s.proves}`}>
              <h2 className={s.calloutTitle}>{sheet.provesTitle}</h2>
              <ul className={s.calloutList}>
                {proves.map((line) => (
                  <li key={line}>{line}</li>
                ))}
              </ul>
            </div>
            <div className={`${s.calloutCol} ${s.limits}`}>
              <h2 className={s.calloutTitle}>{sheet.limitsTitle}</h2>
              <ul className={s.calloutList}>
                {doesNotProve.map((line) => (
                  <li key={line}>{line}</li>
                ))}
              </ul>
            </div>
          </div>

          {summaryNarrative ? (
            <>
              <h2 className={s.sectionTitle}>{summaryCopy.title}</h2>
              <p className={s.proofBasis} lang={locale}>
                {summaryNarrative}
              </p>
              {summaryLimits.length > 0 ? (
                <>
                  <h3 className={s.metaLabel}>{summaryCopy.limits}</h3>
                  <ul className={s.limitsList}>
                    {summaryLimits.map((limit) => (
                      <li key={limit}>{label(limit)}</li>
                    ))}
                  </ul>
                </>
              ) : null}
            </>
          ) : null}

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
                {' · '}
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
