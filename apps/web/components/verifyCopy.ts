// Bilingual copy and shared helpers for the public verification surface.
// Everything runs in this browser; imported files never leave the device and
// never supply trust anchors. The issuer key set comes only from /public/keys.

import { label } from '../lib/api'
import type { Projection, Proof } from '../lib/types'
import {
  verifyCard as walletVerifyCard,
  type VerifiedCard,
} from '../lib/wallet'

export type Locale = 'en' | 'hi'

export type FailReason = 'signature' | 'handle' | 'audience' | 'schema'

export interface Check {
  kind: 'ok' | 'bad'
  token: string
  payload?: PublicPayload
  reason?: FailReason
}

export interface PublicPayload {
  iss: string
  iat: number
  exp: number
  jti: string
  card_id: string
  projection: Projection
  fields: string[]
}

export interface KeySet {
  issuer: string
  keys: JsonWebKey[]
}

export const DEMO_ISSUER = 'fieldmark-demo'

/* ---------------------------------- Copy */

export interface Copy {
  demoBadge: string
  issueRef: string
  workRecord: string
  issuer: string
  issued: string
  validUntil: string
  signatureVerified: string
  onlineActive: string
  onlineUnconfirmed: string
  checkedLine: string
  evidenceTitle: string
  noSkills: string
  level: string
  observations: string
  noSource: string
  limitsTitle: string
  limitSynthetic: string
  limitPartial: string
  limitStatus: string
  limitNoIdentity: string
  limitExpiry: string
  fieldsTitle: string
  fieldsNone: string
  fieldsList: string
  footNote: string
  printNote: string
  print: string
  download: string
  qrLabel: string
  verifyOnline: string
  openPublicPage: string
  tamperTitle: string
  tamperExplain: string
  tamperCorrupt: string
  tamperRestore: string
  tamperFailed: string
  tamperRestored: string
  importTitle: string
  importLede: string
  importChoose: string
  importAnother: string
  importBadFile: string
  fileChecks: string
  fileSigVerified: string
  failTitle: string
  failSignature: string
  failHandle: string
  failAudience: string
  failSchema: string
  failStatus: string
  retry: string
  retryKeys: string
  loading: string
  verifyFileLink: string
  signIn: string
  noHandleTitle: string
  noHandleLede: string
}

export const COPY: Record<Locale, Copy> = {
  en: {
    demoBadge: 'Synthetic demo',
    issueRef: 'Issue ref',
    workRecord: 'Work record',
    issuer: 'Issuer',
    issued: 'Issued',
    validUntil: 'Valid until',
    signatureVerified: 'Signature verified',
    onlineActive: 'Active',
    onlineUnconfirmed: 'Current status could not be confirmed',
    checkedLine: 'Checked against the issuer service on {time}.',
    evidenceTitle: 'Approved evidence',
    noSkills: 'No skills were disclosed in this work record.',
    level: 'Level {level}',
    observations: 'Independent work units · {count}',
    noSource: 'No source listed',
    limitsTitle: 'Limits',
    limitSynthetic: 'Synthetic workspace data — this is not a real person.',
    limitPartial:
      'Partial evidence: some requested skills had no permitted evidence.',
    limitStatus: 'Assessment status: {status}.',
    limitNoIdentity:
      'Identity fields are not included in this public work record.',
    limitExpiry: 'This share expires on {date}.',
    fieldsTitle: 'Disclosable fields',
    fieldsNone: 'No identity fields are attached to this card.',
    fieldsList: 'Attached: {fields}',
    footNote:
      'Checked against the issuer key on {time}. Levels are evidence depth, not career seniority. This page confirms the signed card, not the person’s identity.',
    printNote:
      'Compare ref {ref}: the QR on this print opens the live verification page. Both must show the same reference. The PDF is a copy; only the online page re-checks the signature.',
    print: 'Print or save as PDF',
    download: 'Download blind file',
    qrLabel: 'QR code linking to the live verification page',
    verifyOnline: 'Verify online',
    openPublicPage: 'Open public page',
    tamperTitle: 'Demo: integrity check',
    tamperExplain:
      'One byte of the signed payload is changed in a local copy while the original signature is kept. The same verifier then runs and must reject the copy. The original file is never modified.',
    tamperCorrupt: 'Corrupt one byte (demo)',
    tamperRestore: 'Restore original',
    tamperFailed:
      'The modified copy failed verification, as expected. No claims are shown for it.',
    tamperRestored: 'The original token was restored and verified again.',
    importTitle: 'Verify a signed blind file',
    importLede:
      'Choose a Fieldmark blind file (JSON or raw token) saved from a work record. It is verified in this browser only — nothing is uploaded, and keys embedded in the file are never trusted.',
    importChoose: 'Choose blind file',
    importAnother: 'Verify another file',
    importBadFile: 'This file is not a Fieldmark blind work record.',
    fileChecks: 'File checks',
    fileSigVerified: 'Signature verified against the issuer key',
    failTitle: 'Work record unavailable',
    failSignature:
      'This work record failed its integrity check. Its content was not shown.',
    failHandle: 'The signed card does not match this link.',
    failAudience:
      'This card is bound to a specific audience and is not public.',
    failSchema:
      'This work record has an unexpected structure. Its content was not shown.',
    failStatus:
      'The issuer service cannot confirm this card is currently active.',
    retry: 'Retry',
    retryKeys: 'Retry issuer key',
    loading: 'Checking this work record…',
    verifyFileLink: 'Verify a file',
    signIn: 'Sign in',
    noHandleTitle: 'Verify a work record',
    noHandleLede:
      'Choose a signed blind file to check in this browser, or open the full verification link a candidate or issuer shared with you.',
  },
  hi: {
    demoBadge: 'सिंथेटिक डेमो',
    issueRef: 'जारी संदर्भ',
    workRecord: 'कार्य अभिलेख',
    issuer: 'जारीकर्ता',
    issued: 'जारी तिथि',
    validUntil: 'मान्य तिथि तक',
    signatureVerified: 'हस्ताक्षर सत्यापित',
    onlineActive: 'सक्रिय',
    onlineUnconfirmed: 'वर्तमान स्थिति की पुष्टि नहीं हो सकी',
    checkedLine: 'जारीकर्ता सेवा से {time} पर जाँचा गया।',
    evidenceTitle: 'स्वीकृत प्रमाण',
    noSkills: 'इस पासपोर्ट में कोई स्किल साझा नहीं की गई है।',
    level: 'स्तर {level}',
    observations: '{count} स्वतंत्र अवलोकन',
    noSource: 'कोई स्रोत सूचीबद्ध नहीं',
    limitsTitle: 'सीमाएँ',
    limitSynthetic: 'सिंथेटिक कार्यक्षेत्र डेटा — यह कोई वास्तविक व्यक्ति नहीं है।',
    limitPartial: 'आंशिक प्रमाण: कुछ अनुरोधित स्किलों के लिए अनुमत प्रमाण नहीं मिले।',
    limitStatus: 'मूल्यांकन स्थिति: {status}।',
    limitNoIdentity: 'इस सार्वजनिक पासपोर्ट में पहचान के विवरण शामिल नहीं हैं।',
    limitExpiry: 'यह साझाकरण {date} को समाप्त होगा।',
    fieldsTitle: 'प्रकट किए जा सकने वाले फ़ील्ड',
    fieldsNone: 'इस कार्ड से कोई पहचान फ़ील्ड संलग्न नहीं है।',
    fieldsList: 'संलग्न: {fields}',
    footNote:
      'जारीकर्ता कुंजी से {time} पर जाँचा गया। स्तर प्रमाण की गहराई है, करियर वरिष्ठता नहीं। यह पृष्ठ हस्ताक्षरित कार्ड की पुष्टि करता है, व्यक्ति की पहचान नहीं।',
    printNote:
      'संदर्भ {ref} की तुलना करें: इस प्रिंट का QR लाइव सत्यापन पृष्ठ खोलता है। दोनों पर संदर्भ समान होना चाहिए। PDF केवल एक कॉपी है; केवल ऑनलाइन पृष्ठ हस्ताक्षर की दोबारा जाँच करता है।',
    print: 'प्रिंट या PDF सहेजें',
    download: 'ब्लाइंड फ़ाइल डाउनलोड करें',
    qrLabel: 'लाइव सत्यापन पृष्ठ का QR कोड',
    verifyOnline: 'ऑनलाइन सत्यापित करें',
    openPublicPage: 'सार्वजनिक पृष्ठ खोलें',
    tamperTitle: 'डेमो: अखंडता जाँच',
    tamperExplain:
      'साइन किए गए पेलोड का एक बाइट एक स्थानीय कॉपी में बदला जाता है जबकि मूल हस्ताक्षर बना रहता है। फिर वही सत्यापनकर्ता चलता है और उसे कॉपी को अस्वीकार करना चाहिए। मूल फ़ाइल कभी बदली नहीं जाती।',
    tamperCorrupt: 'एक बाइट बदलें (डेमो)',
    tamperRestore: 'मूल फ़ाइल वापस लाएँ',
    tamperFailed:
      'अपेक्षा के अनुसार संशोधित कॉपी सत्यापन में विफल रही। इसके लिए कोई दावा नहीं दिखाया गया।',
    tamperRestored: 'मूल टोकन बहाल किया गया और दोबारा सत्यापित हुआ।',
    importTitle: 'एक साइन की गई ब्लाइंड फ़ाइल सत्यापित करें',
    importLede:
      'पासपोर्ट से सहेजी गई फ़ील्डमार्क ब्लाइंड फ़ाइल (JSON या raw टोकन) चुनें। सत्यापन केवल इसी ब्राउज़र में होता है — कुछ भी अपलोड नहीं होता, और फ़ाइल में मौजूद कुंजियों पर कभी भरोसा नहीं किया जाता।',
    importChoose: 'ब्लाइंड फ़ाइल चुनें',
    importAnother: 'दूसरी फ़ाइल सत्यापित करें',
    importBadFile: 'यह फ़ाइल फ़ील्डमार्क ब्लाइंड पासपोर्ट नहीं है।',
    fileChecks: 'फ़ाइल जाँच',
    fileSigVerified: 'जारीकर्ता कुंजी से हस्ताक्षर सत्यापित',
    failTitle: 'पासपोर्ट उपलब्ध नहीं',
    failSignature: 'यह पासपोर्ट अखंडता जाँच में विफल रहा। इसकी सामग्री नहीं दिखाई गई।',
    failHandle: 'साइन किया गया कार्ड इस लिंक से मेल नहीं खाता।',
    failAudience: 'यह कार्ड एक विशिष्ट दर्शक के लिए है और सार्वजनिक नहीं है।',
    failSchema: 'इस पासपोर्ट की संरचना अप्रत्याशित है। इसकी सामग्री नहीं दिखाई गई।',
    failStatus: 'जारीकर्ता सेवा अभी इस कार्ड के सक्रिय होने की पुष्टि नहीं कर सकती।',
    retry: 'पुनः प्रयास करें',
    retryKeys: 'जारीकर्ता कुंजी पुनः प्रयास करें',
    loading: 'इस पासपोर्ट की जाँच हो रही है…',
    verifyFileLink: 'फ़ाइल सत्यापित करें',
    signIn: 'साइन इन करें',
    noHandleTitle: 'पासपोर्ट सत्यापित करें',
    noHandleLede:
      'इस ब्राउज़र में जाँचने के लिए एक साइन की गई ब्लाइंड फ़ाइल चुनें, या किसी उम्मीदवार या जारीकर्ता द्वारा साझा किया गया पूरा सत्यापन लिंक खोलें।',
  },
}

/* ---------------------------------- Localization helpers */

const SKILL_HI: Record<string, string> = {
  debugging: 'डिबगिंग',
  automated_testing: 'स्वचालित परीक्षण',
  backend_delivery: 'बैकएंड डिलीवरी',
  caching: 'कैशिंग',
  sql: 'SQL',
  algorithms: 'एल्गोरिदम',
  ml_experimentation: 'ML प्रयोग',
  reproducibility: 'पुनरुत्पादनीयता',
  collaboration: 'सहयोग',
  release_engineering: 'रिलीज़ इंजीनियरिंग',
}

export function skillName(locale: Locale, key: string): string {
  return locale === 'hi' ? (SKILL_HI[key] ?? label(key)) : label(key)
}

export function fieldName(locale: Locale, key: string): string {
  if (locale === 'hi')
    return key === 'name' ? 'नाम' : key === 'college' ? 'कॉलेज' : key
  return key === 'name' ? 'Name' : key === 'college' ? 'College' : key
}

const STATUS_HI: Record<string, string> = {
  clear: 'समर्थित',
  flagged: 'चिह्नित',
  review: 'समीक्षा में',
  partial: 'आंशिक',
  pending: 'लंबित',
}

export function dispositionLabel(locale: Locale, status: string): string {
  if (locale === 'hi') return STATUS_HI[status] ?? status
  return label(status)
}

export function statusTone(value: string): 'green' | 'red' | 'amber' | 'blue' {
  if (
    [
      'clear',
      'complete',
      'approved',
      'supported',
      'active',
      'verified',
      'pass',
    ].includes(value)
  )
    return 'green'
  if (['flagged', 'failed', 'rejected', 'contradicted'].includes(value))
    return 'red'
  if (
    ['pending', 'partial', 'review', 'waitlisted', 'incomplete'].includes(value)
  )
    return 'amber'
  return 'blue'
}

/* ---------------------------------- Token helpers */

function decodeSegment(value: string): Uint8Array {
  const normalized = value.replace(/-/g, '+').replace(/_/g, '/')
  const padded = normalized + '='.repeat((4 - (normalized.length % 4)) % 4)
  const binary = atob(padded)
  const bytes = new Uint8Array(new ArrayBuffer(binary.length))
  for (let i = 0; i < binary.length; i += 1) bytes[i] = binary.charCodeAt(i)
  return bytes
}

function encodeSegment(bytes: Uint8Array): string {
  let binary = ''
  for (const byte of bytes) binary += String.fromCharCode(byte)
  return btoa(binary).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '')
}

export function shortRef(cardId: string): string {
  return `FM-${cardId.slice(0, 8).toUpperCase()}`
}

/** Change one real signed payload byte, keeping header and signature intact. */
export function tamperToken(token: string): string {
  const parts = token.split('.')
  if (parts.length !== 3 || parts.some((part) => part.length === 0)) {
    throw new Error('This passport token is malformed.')
  }
  const payload = decodeSegment(parts[1])
  if (payload.length === 0) throw new Error('This passport payload is empty.')
  const changed = new Uint8Array(payload)
  const index = Math.floor(payload.length / 2)
  changed[index] ^= 0x01
  return `${parts[0]}.${encodeSegment(changed)}.${parts[2]}`
}

/** Accept a raw compact token or a JSON envelope carrying a `token` string. */
export function parseImportedToken(text: string): string {
  const raw = text.trim()
  if (/^[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+$/.test(raw)) return raw
  let parsed: unknown
  try {
    parsed = JSON.parse(raw)
  } catch {
    throw new Error('not-a-blind-file')
  }
  if (parsed !== null && typeof parsed === 'object' && !Array.isArray(parsed)) {
    const token = (parsed as Record<string, unknown>).token
    if (
      typeof token === 'string' &&
      !token.includes('~') &&
      token.split('.').length === 3 &&
      token.split('.').every((part) => part.length > 0)
    ) {
      return token
    }
  }
  throw new Error('not-a-blind-file')
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return value !== null && typeof value === 'object' && !Array.isArray(value)
}

function isString(value: unknown): value is string {
  return typeof value === 'string'
}

function isInteger(value: unknown): value is number {
  return typeof value === 'number' && Number.isInteger(value)
}

function isProof(value: unknown): value is Proof {
  if (!isRecord(value)) return false
  if (!isString(value.skill) || value.skill.length === 0) return false
  if (!isInteger(value.level)) return false
  if (!isString(value.basis)) return false
  if (!isInteger(value.independent_count)) return false
  if (!Array.isArray(value.sources)) return false
  return value.sources.every(
    (source) =>
      isRecord(source) &&
      isString(source.source) &&
      isString(source.stream) &&
      isString(source.authority),
  )
}

function isProjection(value: unknown): value is Projection {
  if (!isRecord(value)) return false
  if (value.audience !== 'public' && value.audience !== 'employer') return false
  if (typeof value.synthetic !== 'boolean') return false
  if (!Array.isArray(value.skills) || !value.skills.every(isProof)) return false
  if (!isString(value.status)) return false
  if (typeof value.partial !== 'boolean') return false
  if (!isInteger(value.expires)) return false
  return true
}

/** Narrow verified claims to the renderable public payload; throws on anything unexpected. */
export function narrowPublicPayload(
  payload: Record<string, unknown>,
): PublicPayload {
  if (!isString(payload.iss) || payload.iss.length === 0) throw new Error('iss')
  if (!isInteger(payload.iat)) throw new Error('iat')
  if (!isInteger(payload.exp)) throw new Error('exp')
  if (!isString(payload.jti) || payload.jti.length === 0) throw new Error('jti')
  if (!isString(payload.card_id) || payload.card_id.length === 0)
    throw new Error('card_id')
  if (!isProjection(payload.projection)) throw new Error('projection')
  const fields = payload.fields
  if (!Array.isArray(fields) || !fields.every(isString))
    throw new Error('fields')
  return {
    iss: payload.iss,
    iat: payload.iat,
    exp: payload.exp,
    jti: payload.jti,
    card_id: payload.card_id,
    projection: payload.projection as Projection,
    fields: fields as string[],
  }
}

export async function verifyToken(
  token: string,
  keySet: KeySet,
  expectedHandle?: string,
): Promise<Check> {
  const keys = Array.isArray(keySet.keys) ? keySet.keys : []
  if (
    keys.length === 0 ||
    typeof keySet.issuer !== 'string' ||
    keySet.issuer.length === 0
  ) {
    return { kind: 'bad', token, reason: 'signature' }
  }
  for (const jwk of keys) {
    let verified: VerifiedCard
    try {
      verified = await walletVerifyCard(token, jwk, new Date(), keySet.issuer)
    } catch {
      continue
    }
    let payload: PublicPayload
    try {
      payload = narrowPublicPayload(
        verified.payload as unknown as Record<string, unknown>,
      )
    } catch {
      return { kind: 'bad', token, reason: 'schema' }
    }
    if (expectedHandle !== undefined && payload.card_id !== expectedHandle) {
      return { kind: 'bad', token, reason: 'handle' }
    }
    if (
      !/^[A-Za-z0-9_-]{32}$/.test(payload.card_id) ||
      payload.exp <= Date.now() / 1000 ||
      payload.exp !== payload.projection.expires ||
      payload.projection.synthetic !== (keySet.issuer === DEMO_ISSUER) ||
      payload.fields.length ||
      payload.projection.audience !== 'public'
    ) {
      return { kind: 'bad', token, reason: 'audience' }
    }
    return { kind: 'ok', token, payload }
  }
  return { kind: 'bad', token, reason: 'signature' }
}

export function downloadBlindFile(
  token: string,
  cardId: string,
  issuer: string,
  checkedAt: string | null,
): void {
  const envelope: Record<string, unknown> = { token, issuer }
  if (checkedAt) envelope.checked_at = checkedAt
  const blob = new Blob([JSON.stringify(envelope, null, 2)], {
    type: 'application/json',
  })
  const url = URL.createObjectURL(blob)
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = `fieldmark-${cardId.slice(0, 8)}.json`
  document.body.appendChild(anchor)
  anchor.click()
  anchor.remove()
  URL.revokeObjectURL(url)
}
