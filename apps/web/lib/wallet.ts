// Browser wallet: non-extractable holder keys, encrypted disclosures,
// independent blind-token verification and audience-bound presentations.
// IndexedDB is only touched inside functions so this module is SSR-safe.

import * as jose from "jose";

const DB_NAME = "fieldmark-wallet";
const DB_VERSION = 1;
const STORE = "cards";

const ISSUER_ID = "fieldmark";
const ISSUER_ALG = "EdDSA";
const ISSUER_TYP = "sd-jwt";
const HOLDER_ALG = "ES256";
const KB_TYP = "kb+jwt";
const SD_ALG = "sha-256";
const CLOCK_SKEW_SECONDS = 300;

const REQUIRED_CLAIMS = ["exp", "iat", "jti", "card_id", "projection"] as const;

const encoder = new TextEncoder();
const decoder = new TextDecoder();

export class WalletError extends Error {
  constructor(message: string) {
    super(message);
    this.name = "WalletError";
  }
}

export interface VerifiedCardPayload {
  iss: string;
  iat: number;
  exp: number;
  jti: string;
  card_id: string;
  projection: Record<string, unknown>;
  cnf: { jwk: JsonWebKey };
  _sd: string[];
  _sd_alg: string;
}

export interface VerifiedCard {
  header: { alg: string; typ: string; kid: string };
  payload: VerifiedCardPayload;
}

interface EncryptedDisclosure {
  iv: string;
  ct: string;
}

interface CardRecord {
  cardId: string;
  holderKey: CryptoKey;
  wrapKey: CryptoKey;
  holderPublicJwk: JsonWebKey;
  disclosures?: Record<string, EncryptedDisclosure>;
}

function b64url(bytes: Uint8Array): string {
  return jose.base64url.encode(bytes);
}

function unb64url(value: string): Uint8Array {
  return jose.base64url.decode(value);
}

async function openDb(): Promise<IDBDatabase> {
  return new Promise((resolve, reject) => {
    const request = indexedDB.open(DB_NAME, DB_VERSION);
    request.onupgradeneeded = () => {
      if (!request.result.objectStoreNames.contains(STORE)) {
        request.result.createObjectStore(STORE);
      }
    };
    request.onsuccess = () => resolve(request.result);
    request.onerror = () => reject(new WalletError("wallet storage unavailable"));
  });
}

async function readRecord(cardId: string): Promise<CardRecord | undefined> {
  const db = await openDb();
  try {
    return await new Promise((resolve, reject) => {
      const tx = db.transaction(STORE, "readonly");
      const request = tx.objectStore(STORE).get(cardId);
      request.onsuccess = () => resolve(request.result as CardRecord | undefined);
      request.onerror = () => reject(new WalletError("wallet read failed"));
    });
  } finally {
    db.close();
  }
}

async function writeRecord(record: CardRecord): Promise<void> {
  const db = await openDb();
  try {
    await new Promise<void>((resolve, reject) => {
      const tx = db.transaction(STORE, "readwrite");
      tx.objectStore(STORE).put(record, record.cardId);
      tx.oncomplete = () => resolve();
      tx.onerror = () => reject(new WalletError("wallet write failed"));
    });
  } finally {
    db.close();
  }
}

function decodeJson(value: string, what: string): unknown {
  try {
    return JSON.parse(value);
  } catch {
    throw new WalletError(`invalid JSON in ${what}`);
  }
}

function decodeTokenPayload(token: string): Record<string, unknown> {
  const parts = token.split(".");
  if (parts.length !== 3 || parts.some((p) => p.length === 0)) {
    throw new WalletError("token is not a compact JWT");
  }
  const payload = decodeJson(decoder.decode(unb64url(parts[1])), "token payload");
  if (payload === null || typeof payload !== "object" || Array.isArray(payload)) {
    throw new WalletError("token payload must be an object");
  }
  return payload as Record<string, unknown>;
}

function requireNonEmptyString(value: unknown, name: string): string {
  if (typeof value !== "string" || value.length === 0) {
    throw new WalletError(`'${name}' must be a non-empty string`);
  }
  return value;
}

function requireInteger(value: unknown, name: string): number {
  if (typeof value !== "number" || !Number.isInteger(value)) {
    throw new WalletError(`'${name}' must be an integer`);
  }
  return value;
}

export async function verifyCard(
  token: string,
  issuerJwk: JsonWebKey,
  currentDate: Date = new Date(),
  issuer: string = ISSUER_ID,
): Promise<VerifiedCard> {
  if (token.includes("~")) {
    throw new WalletError("presentations must go through verify_presentation, not verifyCard");
  }
  if (issuerJwk.kty !== "OKP" || issuerJwk.crv !== "Ed25519" || typeof issuerJwk.x !== "string") {
    throw new WalletError("issuer key must be an OKP/Ed25519 public JWK");
  }
  const key = await jose.importJWK(issuerJwk, "EdDSA");
  let result;
  try {
    result = await jose.jwtVerify(token, key, {
      algorithms: [ISSUER_ALG],
      issuer,
      clockTolerance: CLOCK_SKEW_SECONDS,
      currentDate,
    });
  } catch (error) {
    throw new WalletError(`token verification failed: ${error instanceof Error ? error.message : String(error)}`);
  }
  const header = result.protectedHeader as { alg?: string; typ?: string; kid?: string; crit?: string[] };
  if (header.alg !== ISSUER_ALG) throw new WalletError(`token alg must be ${ISSUER_ALG}`);
  if (header.typ !== ISSUER_TYP) throw new WalletError(`token typ must be ${ISSUER_TYP}`);
  if (header.crit) throw new WalletError("critical headers are not permitted");
  const kid = requireNonEmptyString(header.kid, "kid");
  const issuerKid = (issuerJwk as { kid?: string }).kid;
  if (typeof issuerKid === "string" && issuerKid !== kid) {
    throw new WalletError("token kid does not match the issuer key");
  }

  const payload = result.payload as Record<string, unknown>;
  for (const name of REQUIRED_CLAIMS) {
    if (!(name in payload)) throw new WalletError(`payload is missing required claim '${name}'`);
  }
  const iat = requireInteger(payload.iat, "iat");
  const exp = requireInteger(payload.exp, "exp");
  if (iat > Math.floor(currentDate.getTime() / 1000) + CLOCK_SKEW_SECONDS) {
    throw new WalletError("token is future-dated");
  }
  if (exp <= iat) throw new WalletError("exp must be after iat");
  requireNonEmptyString(payload.jti, "jti");
  requireNonEmptyString(payload.card_id, "card_id");
  if (typeof payload.projection !== "object" || payload.projection === null || Array.isArray(payload.projection)) {
    throw new WalletError("projection must be an object");
  }
  if (payload._sd_alg !== SD_ALG) throw new WalletError(`_sd_alg must be ${SD_ALG}`);
  const blindOnly = Array.isArray(payload.fields) && payload.fields.length === 0 && !("_sd" in payload);
  const digests = blindOnly ? [] : payload._sd;
  if (!Array.isArray(digests) || (!blindOnly && digests.length === 0)) {
    throw new WalletError("_sd must be a non-empty array");
  }
  const seen = new Set<string>();
  for (const digest of digests) {
    if (typeof digest !== "string" || digest.length !== 43 || !/^[A-Za-z0-9_-]+$/.test(digest)) {
      throw new WalletError("malformed disclosure digest in _sd");
    }
    if (seen.has(digest)) throw new WalletError(`duplicate disclosure digest '${digest}' in _sd`);
    seen.add(digest);
  }
  const cnf = payload.cnf as { jwk?: JsonWebKey } | undefined;
  const holder = cnf?.jwk;
  if (!holder || holder.kty !== "EC" || holder.crv !== "P-256" || typeof holder.x !== "string" || typeof holder.y !== "string") {
    throw new WalletError("cnf.jwk must be an EC/P-256 public key");
  }

  return {
    header: { alg: header.alg, typ: header.typ, kid },
    payload: {...payload, _sd: digests} as unknown as VerifiedCardPayload,
  };
}

export async function createHolder(cardId: string): Promise<JsonWebKey> {
  requireNonEmptyString(cardId, "cardId");
  const existing = await readRecord(cardId);
  if (existing) return existing.holderPublicJwk;
  const pair = await crypto.subtle.generateKey(
    { name: "ECDSA", namedCurve: "P-256" },
    false,
    ["sign", "verify"],
  );
  const wrapKey = await crypto.subtle.generateKey({ name: "AES-GCM", length: 256 }, false, [
    "encrypt",
    "decrypt",
  ]);
  const holderPublicJwk = await crypto.subtle.exportKey("jwk", pair.publicKey);
  await writeRecord({
    cardId,
    holderKey: pair.privateKey,
    wrapKey,
    holderPublicJwk,
    disclosures: {},
  });
  return holderPublicJwk;
}

export async function getHolderPublicJwk(cardId: string): Promise<JsonWebKey> {
  const record = await readRecord(cardId);
  if (!record) throw new WalletError(`no holder key for card '${cardId}'`);
  return record.holderPublicJwk;
}

export async function storeDisclosures(
  cardId: string,
  disclosures: Record<string, string>,
): Promise<void> {
  const record = await readRecord(cardId);
  if (!record) throw new WalletError(`no holder key for card '${cardId}'`);
  const stored = record.disclosures ?? {};
  for (const [field, value] of Object.entries(disclosures)) {
    if (field.length === 0 || value.length === 0) {
      throw new WalletError("disclosure fields and values must be non-empty");
    }
    const iv = crypto.getRandomValues(new Uint8Array(12));
    const ct = await crypto.subtle.encrypt(
      { name: "AES-GCM", iv },
      record.wrapKey,
      encoder.encode(value),
    );
    stored[field] = { iv: b64url(iv), ct: b64url(new Uint8Array(ct)) };
  }
  record.disclosures = stored;
  await writeRecord(record);
}

async function decryptDisclosure(record: CardRecord, field: string): Promise<string> {
  const entry = record.disclosures?.[field];
  if (!entry) throw new WalletError(`no stored disclosure for field '${field}'`);
  const iv = new Uint8Array(unb64url(entry.iv));
  const ct = new Uint8Array(unb64url(entry.ct));
  const plain = await crypto.subtle.decrypt({ name: "AES-GCM", iv }, record.wrapKey, ct);
  return decoder.decode(plain);
}

export async function present(
  cardId: string,
  token: string,
  fields: string[],
  audience: string,
  nonce: string,
): Promise<string> {
  requireNonEmptyString(cardId, "cardId");
  requireNonEmptyString(audience, "audience");
  requireNonEmptyString(nonce, "nonce");
  if (!Array.isArray(fields) || fields.length === 0) {
    throw new WalletError("fields must be a non-empty array");
  }
  const record = await readRecord(cardId);
  if (!record) throw new WalletError(`no holder key for card '${cardId}'`);

  const payload = decodeTokenPayload(token);
  const holder = (payload.cnf as { jwk?: JsonWebKey } | undefined)?.jwk;
  if (
    !holder ||
    holder.x !== record.holderPublicJwk.x ||
    holder.y !== record.holderPublicJwk.y
  ) {
    throw new WalletError("token is not bound to this wallet's holder key");
  }

  const disclosures: string[] = [];
  for (const field of fields) {
    if (typeof field !== "string" || field.length === 0) {
      throw new WalletError("field names must be non-empty strings");
    }
    disclosures.push(await decryptDisclosure(record, field));
  }

  const presentationWithoutKb = [token, ...disclosures, ""].join("~");
  const sdHash = b64url(
    new Uint8Array(await crypto.subtle.digest("SHA-256", encoder.encode(presentationWithoutKb))),
  );
  const kbJwt = await new jose.SignJWT({
    aud: audience,
    nonce,
    iat: Math.floor(Date.now() / 1000),
    sd_hash: sdHash,
  })
    .setProtectedHeader({ alg: HOLDER_ALG, typ: KB_TYP })
    .sign(record.holderKey);
  return `${presentationWithoutKb}${kbJwt}`;
}
