// Wallet tests: independent verification, key binding, encrypted disclosures,
// presentation assembly and negatives. Node-only; uses fake-indexeddb and the
// disposable static vector (apps/api/tests/vectors/trust_v1.json).
import "fake-indexeddb/auto";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { dirname, resolve } from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";

import * as jose from "jose";

import {
  createHolder,
  getHolderPublicJwk,
  present,
  storeDisclosures,
  verifyCard,
} from "./wallet";

const vector = JSON.parse(
  readFileSync(
    resolve(dirname(fileURLToPath(import.meta.url)), "../../../apps/api/tests/vectors/trust_v1.json"),
    "utf8",
  ),
) as {
  token: string;
  disclosures: Record<string, string>;
  presentation: string;
  audience: string;
  nonce: string;
  issuer_jwk: jose.JWK;
  issuer_private_pem: string;
  holder_jwk: jose.JWK;
  holder_private_jwk: jose.JWK;
  iat: number;
  exp: number;
};

const DB_NAME = "fieldmark-wallet";
const DB_VERSION = 1;
const STORE = "cards";

const vectorNow = new Date((vector.iat + 60) * 1000);

const encoder = new TextEncoder();
const decoder = new TextDecoder();
const b64url = (bytes: Uint8Array) => jose.base64url.encode(bytes);

async function clearWallet(): Promise<void> {
  const db = await new Promise<IDBDatabase>((resolveDb, reject) => {
    const request = indexedDB.open(DB_NAME, DB_VERSION);
    request.onupgradeneeded = () => {
      if (!request.result.objectStoreNames.contains(STORE)) request.result.createObjectStore(STORE);
    };
    request.onsuccess = () => resolveDb(request.result);
    request.onerror = () => reject(request.error);
  });
  await new Promise<void>((resolveTx, reject) => {
    const tx = db.transaction(STORE, "readwrite");
    tx.objectStore(STORE).clear();
    tx.oncomplete = () => resolveTx();
    tx.onerror = () => reject(tx.error);
  });
  db.close();
}

function decodeSegment(segment: string): string {
  return decoder.decode(jose.base64url.decode(segment));
}

function mutatePayload(token: string, mutate: (payload: Record<string, unknown>) => void): string {
  const [header, payload, signature] = token.split(".");
  const obj = JSON.parse(decodeSegment(payload)) as Record<string, unknown>;
  mutate(obj);
  return [header, b64url(encoder.encode(JSON.stringify(obj))), signature].join(".");
}

async function signCrafted(
  payload: Record<string, unknown>,
  header: jose.JWTHeaderParameters,
): Promise<string> {
  const key = await jose.importPKCS8(vector.issuer_private_pem, "EdDSA");
  return new jose.SignJWT(payload).setProtectedHeader(header).sign(key);
}

async function seedVectorHolder(cardId: string, fields: Record<string, string>): Promise<void> {
  const holderKey = await jose.importJWK(vector.holder_private_jwk, "ES256");
  const wrapKey = await crypto.subtle.generateKey({ name: "AES-GCM", length: 256 }, false, [
    "encrypt",
    "decrypt",
  ]);
  const disclosures: Record<string, { iv: string; ct: string }> = {};
  for (const [field, value] of Object.entries(fields)) {
    const iv = crypto.getRandomValues(new Uint8Array(12));
    const ct = await crypto.subtle.encrypt({ name: "AES-GCM", iv }, wrapKey, encoder.encode(value));
    disclosures[field] = { iv: b64url(iv), ct: b64url(new Uint8Array(ct)) };
  }
  const db = await new Promise<IDBDatabase>((resolveDb, reject) => {
    const request = indexedDB.open(DB_NAME, DB_VERSION);
    request.onupgradeneeded = () => {
      if (!request.result.objectStoreNames.contains(STORE)) request.result.createObjectStore(STORE);
    };
    request.onsuccess = () => resolveDb(request.result);
    request.onerror = () => reject(request.error);
  });
  await new Promise<void>((resolveTx, reject) => {
    const tx = db.transaction(STORE, "readwrite");
    tx.objectStore(STORE).put(
      { cardId, holderKey, wrapKey, holderPublicJwk: vector.holder_jwk, disclosures },
      cardId,
    );
    tx.oncomplete = () => resolveTx();
    tx.onerror = () => reject(tx.error);
  });
  db.close();
}

async function expectReject(fn: () => Promise<unknown>, label: string): Promise<void> {
  try {
    await fn();
    assert.fail(`accepted: ${label}`);
  } catch (error) {
    assert.ok(error instanceof Error, `unexpected throw: ${label}`);
  }
}

test.beforeEach(clearWallet);

test("verifyCard accepts the vector blind token", async () => {
  const card = await verifyCard(vector.token, vector.issuer_jwk as JsonWebKey, vectorNow);
  assert.equal(card.header.alg, "EdDSA");
  assert.equal(card.header.typ, "sd-jwt");
  assert.equal(card.payload.card_id, "card-vector-001");
  assert.equal(card.payload.iss, "fieldmark");
  assert.equal(card.payload._sd.length, 2);
  assert.equal(card.payload.projection.synthetic, true);
  assert.ok(!("name" in card.payload) && !("college" in card.payload));
});

test("verifyCard rejects a tampered payload byte", async () => {
  const tampered = mutatePayload(vector.token, (p) => {
    const projection = p.projection as { skills: { score: number }[] };
    projection.skills[0].score = 1;
  });
  await expectReject(() => verifyCard(tampered, vector.issuer_jwk as JsonWebKey, vectorNow), "tampered payload");
});

test("verifyCard rejects an expired token", async () => {
  const expired = new Date((vector.exp + 3600) * 1000);
  await expectReject(() => verifyCard(vector.token, vector.issuer_jwk as JsonWebKey, expired), "expired");
});

test("verifyCard rejects a future-dated token", async () => {
  const future = new Date((vector.iat - 600) * 1000);
  await expectReject(() => verifyCard(vector.token, vector.issuer_jwk as JsonWebKey, future), "future iat");
});

test("verifyCard rejects a mismatched kid", async () => {
  const wrongKey = { ...vector.issuer_jwk, kid: "wrong-kid" } as JsonWebKey;
  await expectReject(() => verifyCard(vector.token, wrongKey, vectorNow), "mismatched kid");
});

test("verifyCard rejects wrong issuer key", async () => {
  const { publicKey } = await jose.generateKeyPair("EdDSA");
  const other = await jose.exportJWK(publicKey);
  other.kid = vector.issuer_jwk.kid as string;
  await expectReject(() => verifyCard(vector.token, other as JsonWebKey, vectorNow), "wrong key");
});

test("verifyCard rejects a token missing required claims", async () => {
  const header = { alg: "EdDSA", typ: "sd-jwt", kid: vector.issuer_jwk.kid };
  const base = JSON.parse(decodeSegment(vector.token.split(".")[1])) as Record<string, unknown>;
  delete base.card_id;
  const crafted = await signCrafted(base, header);
  await expectReject(() => verifyCard(crafted, vector.issuer_jwk as JsonWebKey, vectorNow), "missing card_id");
});

test("verifyCard rejects wrong _sd_alg", async () => {
  const header = { alg: "EdDSA", typ: "sd-jwt", kid: vector.issuer_jwk.kid };
  const base = JSON.parse(decodeSegment(vector.token.split(".")[1])) as Record<string, unknown>;
  base._sd_alg = "sha-512";
  const crafted = await signCrafted(base, header);
  await expectReject(() => verifyCard(crafted, vector.issuer_jwk as JsonWebKey, vectorNow), "_sd_alg");
});

test("verifyCard rejects duplicate disclosure digests", async () => {
  const header = { alg: "EdDSA", typ: "sd-jwt", kid: vector.issuer_jwk.kid };
  const base = JSON.parse(decodeSegment(vector.token.split(".")[1])) as Record<string, unknown>;
  (base._sd as string[]).push((base._sd as string[])[0]);
  const crafted = await signCrafted(base, header);
  await expectReject(() => verifyCard(crafted, vector.issuer_jwk as JsonWebKey, vectorNow), "duplicate digest");
});

test("verifyCard rejects a crit header", async () => {
  // jose refuses to sign crit headers, so assemble the compact JWT by hand
  // with a valid Ed25519 signature; the wallet's own crit check must reject it.
  const privateKey = await jose.importPKCS8(vector.issuer_private_pem, "EdDSA", { extractable: true });
  const signingKey = await crypto.subtle.importKey(
    "jwk",
    await jose.exportJWK(privateKey),
    { name: "Ed25519" },
    false,
    ["sign"],
  );
  const header = b64url(
    encoder.encode(
      JSON.stringify({ alg: "EdDSA", typ: "sd-jwt", kid: vector.issuer_jwk.kid, crit: ["exp"] }),
    ),
  );
  const payload = vector.token.split(".")[1];
  const signature = await crypto.subtle.sign(
    { name: "Ed25519" },
    signingKey,
    encoder.encode(`${header}.${payload}`),
  );
  const crafted = `${header}.${payload}.${b64url(new Uint8Array(signature))}`;
  await expectReject(() => verifyCard(crafted, vector.issuer_jwk as JsonWebKey, vectorNow), "crit header");
});

test("verifyCard rejects an alg=none token", async () => {
  const [header, payload] = vector.token.split(".");
  const headerObj = JSON.parse(decodeSegment(header)) as Record<string, unknown>;
  headerObj.alg = "none";
  const crafted = [b64url(encoder.encode(JSON.stringify(headerObj))), payload, ""].join(".");
  await expectReject(() => verifyCard(crafted, vector.issuer_jwk as JsonWebKey, vectorNow), "alg none");
});

test("verifyCard rejects a presentation string", async () => {
  await expectReject(() => verifyCard(vector.presentation, vector.issuer_jwk as JsonWebKey, vectorNow), "presentation");
});

test("createHolder returns a P-256 public JWK and is idempotent", async () => {
  const first = await createHolder("card-a");
  assert.equal(first.kty, "EC");
  assert.equal(first.crv, "P-256");
  assert.ok(typeof first.x === "string" && typeof first.y === "string");
  assert.ok(!("d" in first));
  const second = await createHolder("card-a");
  assert.deepEqual(second, first);
  assert.deepEqual(await getHolderPublicJwk("card-a"), first);
  await expectReject(() => getHolderPublicJwk("missing"), "unknown card");
});

test("storeDisclosures encrypts at rest", async () => {
  await createHolder("card-b");
  await storeDisclosures("card-b", { name: "Ravi Kumar" });
  const db = await new Promise<IDBDatabase>((resolveDb, reject) => {
    const request = indexedDB.open(DB_NAME, DB_VERSION);
    request.onsuccess = () => resolveDb(request.result);
    request.onerror = () => reject(request.error);
  });
  const record = await new Promise<Record<string, unknown>>((resolveRec, reject) => {
    const tx = db.transaction(STORE, "readonly");
    const request = tx.objectStore(STORE).get("card-b");
    request.onsuccess = () => resolveRec(request.result as Record<string, unknown>);
    request.onerror = () => reject(request.error);
  });
  db.close();
  const stored = JSON.stringify(record.disclosures);
  assert.ok(!stored.includes("Ravi Kumar"), "disclosures must be encrypted at rest");
  const holderKey = record.holderKey as CryptoKey;
  assert.equal(holderKey.extractable, false);
});

test("present builds a verifiable presentation from the vector card", async () => {
  await seedVectorHolder("card-vec", { name: vector.disclosures.name, college: vector.disclosures.college });
  const presentation = await present(
    "card-vec",
    vector.token,
    ["name"],
    vector.audience,
    vector.nonce,
  );
  const parts = presentation.split("~");
  assert.equal(parts.length, 3);
  assert.equal(parts[0], vector.token);
  assert.equal(parts[1], vector.disclosures.name);

  const holderKey = await jose.importJWK(vector.holder_jwk, "ES256");
  const kb = await jose.jwtVerify(parts[2], holderKey, { algorithms: ["ES256"] });
  assert.equal(kb.protectedHeader.typ, "kb+jwt");
  assert.equal(kb.payload.aud, vector.audience);
  assert.equal(kb.payload.nonce, vector.nonce);
  const expectedHash = b64url(
    new Uint8Array(await crypto.subtle.digest("SHA-256", encoder.encode(`${parts[0]}~${parts[1]}~`))),
  );
  assert.equal(kb.payload.sd_hash, expectedHash);
  assert.ok(Math.abs((kb.payload.iat as number) - Math.floor(Date.now() / 1000)) < 300);
});

test("present rejects a token bound to a different holder key", async () => {
  await createHolder("card-c");
  await storeDisclosures("card-c", { name: vector.disclosures.name });
  await expectReject(
    () => present("card-c", vector.token, ["name"], vector.audience, vector.nonce),
    "unbound token",
  );
});

test("present rejects a field with no stored disclosure", async () => {
  await seedVectorHolder("card-vec2", { name: vector.disclosures.name });
  await expectReject(
    () => present("card-vec2", vector.token, ["college"], vector.audience, vector.nonce),
    "missing disclosure",
  );
});

test("present rejects an unknown card", async () => {
  await expectReject(
    () => present("nope", vector.token, ["name"], vector.audience, vector.nonce),
    "unknown card",
  );
});

test("present rejects empty audience or nonce", async () => {
  await seedVectorHolder("card-vec3", { name: vector.disclosures.name });
  await expectReject(() => present("card-vec3", vector.token, ["name"], "", vector.nonce), "empty audience");
  await expectReject(() => present("card-vec3", vector.token, ["name"], vector.audience, ""), "empty nonce");
});

test("wallet end-to-end: createHolder + storeDisclosures + present", async () => {
  // A card bound to this wallet's own key: craft a token via the disposable
  // vector issuer with cnf set to the wallet holder key.
  const publicJwk = await createHolder("card-full");
  await storeDisclosures("card-full", { name: vector.disclosures.name });
  const payload = JSON.parse(decodeSegment(vector.token.split(".")[1])) as Record<string, unknown>;
  payload.cnf = {
    jwk: { kty: publicJwk.kty, crv: publicJwk.crv, x: publicJwk.x, y: publicJwk.y },
  };
  const token = await signCrafted(payload, {
    alg: "EdDSA",
    typ: "sd-jwt",
    kid: vector.issuer_jwk.kid,
  });
  const presentation = await present("card-full", token, ["name"], vector.audience, vector.nonce);
  const parts = presentation.split("~");
  assert.equal(parts[0], token);
  const holderKey = await jose.importJWK(publicJwk, "ES256");
  const kb = await jose.jwtVerify(parts[2], holderKey, { algorithms: ["ES256"] });
  assert.equal(kb.payload.aud, vector.audience);
  assert.equal(kb.payload.nonce, vector.nonce);
});
