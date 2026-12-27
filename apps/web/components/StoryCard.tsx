'use client'

import {useEffect, useId, useState} from 'react'
import {QrCode, ShieldCheck, TriangleAlert} from 'lucide-react'
import {QRCodeSVG} from 'qrcode.react'
import {date} from '../lib/api'
import {shortRef, skillName, type Locale} from './verifyCopy'

export type StoryCardSkill = {
  skill: string
  level: number
  independent_count: number
  basis?: string
}

export type StoryCardStrength = {skill: string; level: number} | null

export type StoryCardProps = {
  /** Disclosed skills on the card. Accepts the projection proof list directly. */
  skills: StoryCardSkill[]
  /** The strongest disclosed skill, or null when the card discloses none. */
  strength: StoryCardStrength
  narrative_en?: string
  narrative_hi?: string
  locale: Locale
  synthetic: boolean
  limitations?: string[]
  /** The card handle that the verification link resolves. */
  handle: string
  issuedAt: string | number
}

const COPY: Record<
  Locale,
  {
    title: string
    subtitle: string
    summary: string
    otherLanguage: string
    strongest: string
    workUnits: string
    skills: string
    level: string
    limitations: string
    synthetic: string
    issued: string
    reference: string
    link: string
    qrLabel: string
    verify: string
    verifyHelp: string
    noSummary: string
    noSkills: string
  }
> = {
  en: {
    title: 'Proof of work',
    subtitle: 'A signed record of what this person has actually done',
    summary: 'Summary',
    otherLanguage: 'Same summary in हिन्दी',
    strongest: 'Strongest skill',
    workUnits: 'independent work units',
    skills: 'Skills on this card',
    level: 'Level {level} of 4',
    limitations: 'Limitations',
    synthetic: 'Synthetic demonstration data — not a real person.',
    issued: 'Issued',
    reference: 'Reference',
    link: 'Verification link',
    qrLabel: 'QR code linking to the live verification page',
    verify: 'Scan to verify this card',
    verifyHelp:
      'Anyone can open this link and check the signature. It shows work, never identity.',
    noSummary: 'No summary was included with this card.',
    noSkills: 'No skills were disclosed on this card.',
  },
  hi: {
    title: 'कार्य का प्रमाण',
    subtitle: 'इस व्यक्ति ने वास्तव में क्या किया, इसका साइन किया हुआ रिकॉर्ड',
    summary: 'सारांश',
    otherLanguage: 'वही सारांश English में',
    strongest: 'सबसे मजबूत कौशल',
    workUnits: 'स्वतंत्र कार्य इकाइयाँ',
    skills: 'इस कार्ड पर कौशल',
    level: 'स्तर {level} / 4',
    limitations: 'सीमाएँ',
    synthetic: 'सिंथेटिक प्रदर्शन डेटा — यह कोई वास्तविक व्यक्ति नहीं है।',
    issued: 'जारी तिथि',
    reference: 'संदर्भ',
    link: 'सत्यापन लिंक',
    qrLabel: 'लाइव सत्यापन पृष्ठ का QR कोड',
    verify: 'इस कार्ड को सत्यापित करने के लिए स्कैन करें',
    verifyHelp:
      'कोई भी यह लिंक खोलकर हस्ताक्षर जाँच सकता है। यह काम दिखाता है, पहचान नहीं।',
    noSummary: 'इस कार्ड के साथ कोई सारांश शामिल नहीं था।',
    noSkills: 'इस कार्ड पर कोई कौशल साझा नहीं किया गया।',
  },
}

const STYLE = `
.scCard{border:1px solid var(--hairline);border-radius:var(--radius);background:var(--white);overflow:hidden;margin:0}
.scBand{height:clamp(84px,10vw,140px);background:url('/himalaya.png') center 55% / cover}
.scHead{display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:12px;padding:18px 24px;border-bottom:1px solid var(--hairline)}
.scWordmark{font-size:18px;font-weight:650;letter-spacing:-.01em}
.scTag{font-size:12px;line-height:16px;letter-spacing:.08em;text-transform:uppercase;color:var(--ink-soft)}
.scBody{padding:24px}
.scHeadline{font:400 clamp(34px,5vw,48px)/1.05 var(--serif);margin:0;letter-spacing:-.02em}
.scMeta{display:flex;flex-wrap:wrap;gap:8px 18px;align-items:center;margin:12px 0 0;color:var(--ink-soft);font-size:14px;line-height:20px}
.scStrongest{display:inline-flex;align-items:center;gap:8px;font-weight:600;color:var(--ink)}
.scTitle{font-size:12px;line-height:16px;letter-spacing:.08em;text-transform:uppercase;color:var(--ink-soft);margin:26px 0 8px}
.scText{margin:0;font-size:15px;line-height:24px;text-wrap:pretty}
.scOther{margin:10px 0 0;font-size:14px;line-height:22px;color:var(--ink-soft)}
.scList{list-style:none;margin:0;padding:0;display:flex;flex-direction:column;gap:8px}
.scItem{display:flex;flex-wrap:wrap;gap:4px 12px;align-items:baseline;padding:10px 0;border-bottom:1px solid var(--hairline);font-size:14px;line-height:20px}
.scItem:last-child{border-bottom:0}
.scItemName{font-weight:600}
.scItemMeta{color:var(--ink-soft);font-variant-numeric:tabular-nums}
.scCallout{margin:26px 0 0;padding:14px 16px;border:1px solid var(--hairline);border-left:3px solid var(--accent);border-radius:var(--radius);background:var(--paper)}
.scCalloutTitle{display:flex;align-items:center;gap:8px;margin:0 0 8px;font-size:13px;font-weight:600;letter-spacing:.04em;text-transform:uppercase}
.scCallout ul{margin:0;padding-left:18px;color:var(--ink-soft);font-size:14px;line-height:21px}
.scCallout li{margin-bottom:4px}
.scFoot{display:flex;flex-wrap:wrap;gap:20px 32px;justify-content:space-between;align-items:flex-start;margin-top:26px;padding-top:18px;border-top:1px solid var(--hairline)}
.scQr{display:flex;flex-direction:column;gap:8px;align-items:flex-start}
.scQrBox{background:#fff;padding:8px;border:1px solid var(--hairline);border-radius:var(--radius)}
.scQrCaption{font-size:13px;line-height:18px;color:var(--ink-soft);max-width:34ch}
.scFacts{display:flex;flex-direction:column;gap:10px;margin:0;font-size:13px;line-height:19px;color:var(--ink-soft)}
.scFact{display:flex;flex-direction:column}
.scFactLabel{font-size:11px;line-height:15px;letter-spacing:.08em;text-transform:uppercase}
.scFactValue{color:var(--ink);font-weight:600;font-variant-numeric:tabular-nums;word-break:break-all}
.scNote{margin:18px 0 0;font-size:12px;line-height:18px;color:var(--ink-soft)}
@media (max-width:520px){
  .scBody{padding:18px 16px}
  .scHead{padding:16px}
}
@media print{
  @page{margin:10mm}
  .scCard{border-color:#8a8a8a;break-inside:avoid}
  .scBand{height:48px}
  .scHead{padding:0 0 10px}
  .scBody{padding:12px 0}
  .scHeadline{font-size:30px}
  .scTitle{margin:14px 0 6px}
  .scItem{padding:6px 0}
  .scCallout{margin-top:14px;padding:10px 12px}
  .scFoot{margin-top:14px;padding-top:12px;gap:16px 24px}
  .scQrBox{padding:5px}
  .scQrBox svg{width:92px;height:92px}
  .scNote{margin-top:10px}
}
`

export default function StoryCard({
  skills,
  strength,
  narrative_en,
  narrative_hi,
  locale,
  synthetic,
  limitations,
  handle,
  issuedAt,
}: StoryCardProps) {
  const copy = COPY[locale]
  const [target, setTarget] = useState('')
  const titleId = useId()

  useEffect(() => {
    setTarget(`${window.location.origin}/verify/${encodeURIComponent(handle)}`)
  }, [handle])

  const headlineSkill = strength?.skill ?? skills[0]?.skill ?? ''
  const headlineLevel = strength?.level ?? skills[0]?.level ?? null
  const headline =
    skills.find((skill) => skill.skill === headlineSkill) ?? skills[0] ?? null
  const workUnits = headline?.independent_count ?? 0
  const ref = shortRef(handle)

  const primary = (locale === 'hi' ? narrative_hi : narrative_en)?.trim() ?? ''
  const secondary = (locale === 'hi' ? narrative_en : narrative_hi)?.trim() ?? ''

  return (
    <article className="scCard" aria-labelledby={titleId}>
      <style>{STYLE}</style>
      <div className="scBand" aria-hidden="true" />
      <div className="scHead">
        <span className="scWordmark">Fieldmark</span>
        <span className="scTag">{copy.title}</span>
      </div>
      <div className="scBody">
        <h2 className="scHeadline" id={titleId}>
          {headlineSkill ? skillName(locale, headlineSkill) : copy.title}
        </h2>
        <div className="scMeta">
          {headlineLevel !== null ? (
            <span className="scStrongest">
              <ShieldCheck aria-hidden="true" size={15} />
              {copy.level.replace('{level}', String(headlineLevel))}
            </span>
          ) : null}
          {headline ? (
            <span className="scItemMeta">
              {workUnits} {copy.workUnits}
            </span>
          ) : null}
          {synthetic ? (
            <span className="status amber">{copy.synthetic}</span>
          ) : null}
        </div>
        <p className="scNote" style={{ marginTop: 12 }}>
          {copy.subtitle}
        </p>

        <h3 className="scTitle">{copy.summary}</h3>
        {primary ? (
          <p className="scText" lang={locale === 'hi' ? 'hi' : 'en'}>
            {primary}
          </p>
        ) : (
          <p className="scText scOther">{copy.noSummary}</p>
        )}
        {secondary ? (
          <>
            <h4 className="scTitle" style={{ marginTop: 16 }}>
              {copy.otherLanguage}
            </h4>
            <p
              className="scOther"
              lang={locale === 'hi' ? 'en' : 'hi'}
            >
              {secondary}
            </p>
          </>
        ) : null}

        <h3 className="scTitle">{copy.skills}</h3>
        {skills.length === 0 ? (
          <p className="scOther">{copy.noSkills}</p>
        ) : (
          <ul className="scList">
            {skills.map((skill, index) => (
              <li className="scItem" key={`${skill.skill}-${index}`}>
                <span className="scItemName">
                  {skillName(locale, skill.skill)}
                </span>
                <span className="scItemMeta">
                  {copy.level.replace('{level}', String(skill.level))}
                </span>
                <span className="scItemMeta">
                  {skill.independent_count} {copy.workUnits}
                </span>
                {skill.basis ? (
                  <span className="scItemMeta">{skill.basis}</span>
                ) : null}
              </li>
            ))}
          </ul>
        )}

        {limitations && limitations.length > 0 ? (
          <section className="scCallout" aria-label={copy.limitations}>
            <h3 className="scCalloutTitle">
              <TriangleAlert aria-hidden="true" size={15} />
              {copy.limitations}
            </h3>
            <ul>
              {limitations.map((limitation) => (
                <li key={limitation}>{limitation}</li>
              ))}
            </ul>
          </section>
        ) : null}

        <div className="scFoot">
          <div className="scQr">
            <div
              className="scQrBox"
              role="img"
              aria-label={copy.qrLabel}
              title={target || undefined}
            >
              {target ? (
                <QRCodeSVG value={target} size={112} marginSize={1} level="M" />
              ) : (
                <QrCode aria-hidden="true" size={112} />
              )}
            </div>
            <p className="scQrCaption">
              <strong style={{ display: 'block', color: 'var(--ink)' }}>
                {copy.verify}
              </strong>
              {copy.verifyHelp}
            </p>
          </div>
          <dl className="scFacts">
            <div className="scFact">
              <dt className="scFactLabel">{copy.issued}</dt>
              <dd className="scFactValue" style={{ margin: 0 }}>
                {date(issuedAt, locale === 'hi')}
              </dd>
            </div>
            <div className="scFact">
              <dt className="scFactLabel">{copy.reference}</dt>
              <dd className="scFactValue" style={{ margin: 0 }}>
                {ref}
              </dd>
            </div>
            {target ? (
              <div className="scFact">
                <dt className="scFactLabel">{copy.link}</dt>
                <dd className="scFactValue" style={{ margin: 0 }}>
                  {target}
                </dd>
              </div>
            ) : null}
          </dl>
        </div>
      </div>
    </article>
  )
}
