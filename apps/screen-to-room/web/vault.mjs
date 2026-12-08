// SPDX-License-Identifier: MIT
// Contributor: Grok (Grokbot). Beta 0.2: optional passphrase encryption at rest for the local store.
// PBKDF2-HMAC-SHA256 (600,000 rounds, 16-byte random salt) -> AES-256-GCM (12-byte random IV per
// save) via WebCrypto. The key is non-extractable. Same envelope format as s2r/vault.py, so a store
// encrypted here opens in the Python CLI and the other way round. There is no recovery: a forgotten
// passphrase means the data cannot be decrypted.
export const FORMAT = "s2r-envelope-1";
export const KDF = "PBKDF2-HMAC-SHA256";
export const CIPHER = "AES-256-GCM";
export const DEFAULT_ITERATIONS = 600000;
export const MIN_ITERATIONS = 100000;
export const MAX_ITERATIONS = 10000000;
export const MIN_PASSPHRASE = 8;
const AAD = new TextEncoder().encode("screen-to-room store v1");
const KEYS = ["cipher", "ciphertext", "format", "iterations", "iv", "kdf", "salt"];

const b64 = (u8) => { let s = ""; for (const b of u8) s += String.fromCharCode(b); return btoa(s); };
const unb64 = (s) => Uint8Array.from(atob(s), (c) => c.charCodeAt(0));
const utf8 = (s) => new TextEncoder().encode(s.normalize("NFC"));

export class VaultError extends Error {}

export function isEnvelope(x) {
  return !!x && typeof x === "object" && !Array.isArray(x) && x.format === FORMAT;
}

// Codes for the UI to translate: "too_short", "mismatch".
export function passphraseIssues(p, confirm) {
  const e = [];
  if (typeof p !== "string" || [...p].length < MIN_PASSPHRASE) e.push("too_short");
  if (confirm !== undefined && p !== confirm) e.push("mismatch");
  return e;
}

// English messages for the same checks (CLI and tests).
export function passphraseErrors(p, confirm) {
  const words = { too_short: `use at least ${MIN_PASSPHRASE} characters`, mismatch: "the two passphrases do not match" };
  return passphraseIssues(p, confirm).map((c) => words[c]);
}

export async function deriveKey(passphrase, salt, iterations = DEFAULT_ITERATIONS) {
  if (!Number.isInteger(iterations) || iterations < MIN_ITERATIONS || iterations > MAX_ITERATIONS)
    throw new VaultError("unsupported key-derivation settings");
  if (!(salt instanceof Uint8Array) || salt.length !== 16) throw new VaultError("bad salt");
  const base = await crypto.subtle.importKey("raw", utf8(passphrase), "PBKDF2", false, ["deriveKey"]);
  const key = await crypto.subtle.deriveKey({ name: "PBKDF2", hash: "SHA-256", salt, iterations }, base,
    { name: "AES-GCM", length: 256 }, false, ["encrypt", "decrypt"]);
  return { key, salt, iterations };
}

// A new key with a fresh random salt (used when the lock is turned on).
export async function newKey(passphrase, iterations = DEFAULT_ITERATIONS) {
  return deriveKey(passphrase, crypto.getRandomValues(new Uint8Array(16)), iterations);
}

export async function seal(obj, k) {
  const iv = crypto.getRandomValues(new Uint8Array(12));
  const pt = new TextEncoder().encode(JSON.stringify(obj));
  const ct = new Uint8Array(await crypto.subtle.encrypt({ name: "AES-GCM", iv, additionalData: AAD }, k.key, pt));
  return { format: FORMAT, kdf: KDF, iterations: k.iterations, salt: b64(k.salt), cipher: CIPHER, iv: b64(iv), ciphertext: b64(ct) };
}

// Returns { data, key }. Throws VaultError on a wrong passphrase, tampering or an unknown format.
export async function open(env, passphrase) {
  if (!isEnvelope(env) || Object.keys(env).sort().join() !== KEYS.join() || env.kdf !== KDF || env.cipher !== CIPHER)
    throw new VaultError("unrecognised encrypted store");
  let salt, iv, ct;
  try { salt = unb64(env.salt); iv = unb64(env.iv); ct = unb64(env.ciphertext); }
  catch { throw new VaultError("unrecognised encrypted store"); }
  if (iv.length !== 12 || ct.length < 16) throw new VaultError("unrecognised encrypted store");
  const k = await deriveKey(passphrase, salt, env.iterations);
  let pt;
  try { pt = await crypto.subtle.decrypt({ name: "AES-GCM", iv, additionalData: AAD }, k.key, ct); }
  catch { throw new VaultError("wrong passphrase or damaged data"); }
  return { data: JSON.parse(new TextDecoder().decode(pt)), key: k };
}
