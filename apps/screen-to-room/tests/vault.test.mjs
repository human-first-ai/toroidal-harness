// SPDX-License-Identifier: MIT
// Contributor: Grok (Grokbot). Node tests for passphrase encryption at rest (beta 0.2):
// node --test apps/screen-to-room/tests/vault.test.mjs
import test from "node:test";
import assert from "node:assert/strict";
import * as v from "../web/vault.mjs";

const FAST = v.MIN_ITERATIONS; // the lowest accepted round count keeps the tests quick
const DATA = { version: 1, plans: [{ id: "a1b2c3d4e5f6", title: "Dinner 🍝 at ours" }], reflections: [] };

test("seal then open round-trips the data (unicode included)", async () => {
  const k = await v.newKey("correct horse battery", FAST);
  const env = await v.seal(DATA, k);
  const { data, key } = await v.open(env, "correct horse battery");
  assert.deepEqual(data, DATA);
  assert.equal(key.iterations, FAST);
});

test("envelope has the documented fields and hides the plaintext", async () => {
  const env = await v.seal(DATA, await v.newKey("correct horse battery", FAST));
  assert.deepEqual(Object.keys(env).sort(), ["check", "cipher", "ciphertext", "format", "iterations", "iv", "kdf", "salt"]); // beta 0.5: key check
  assert.equal(env.format, "s2r-envelope-1");
  assert.equal(env.kdf, "PBKDF2-HMAC-SHA256");
  assert.equal(env.cipher, "AES-256-GCM");
  assert.equal(atob(env.salt).length, 16);
  assert.equal(atob(env.iv).length, 12);
  assert.equal(atob(env.ciphertext).length, new TextEncoder().encode(JSON.stringify(DATA)).length + 16);
  assert.ok(!JSON.stringify(env).includes("Dinner"));
  assert.ok(v.isEnvelope(env) && !v.isEnvelope(DATA) && !v.isEnvelope(null) && !v.isEnvelope([]));
});

test("default key derivation uses 600,000 rounds", async () => {
  assert.equal(v.DEFAULT_ITERATIONS, 600000);
  const env = await v.seal(DATA, await v.newKey("correct horse battery"));
  assert.equal(env.iterations, 600000);
});

test("wrong passphrase is refused", async () => {
  const env = await v.seal(DATA, await v.newKey("correct horse battery", FAST));
  await assert.rejects(v.open(env, "correct horse batterY"), (e) => e instanceof v.VaultError && /wrong passphrase/.test(e.message));
});

test("tampering with ciphertext, IV, salt or round count is detected", async () => {
  const env = await v.seal(DATA, await v.newKey("correct horse battery", FAST));
  const flip = (b64) => { const u = Uint8Array.from(atob(b64), (c) => c.charCodeAt(0)); u[0] ^= 1; return btoa(String.fromCharCode(...u)); };
  for (const field of ["ciphertext", "iv", "salt"]) {
    await assert.rejects(v.open({ ...env, [field]: flip(env[field]) }, "correct horse battery"), v.VaultError, field);
  }
  await assert.rejects(v.open({ ...env, iterations: FAST + 1 }, "correct horse battery"), v.VaultError);
});

test("unknown formats and out-of-range round counts are refused", async () => {
  const env = await v.seal(DATA, await v.newKey("correct horse battery", FAST));
  await assert.rejects(v.open({ ...env, kdf: "MD5" }, "x"), /unrecognised/);
  await assert.rejects(v.open({ ...env, extra: 1 }, "x"), /unrecognised/);
  await assert.rejects(v.open({ ...env, iterations: 1000 }, "x"), /unsupported/);
  await assert.rejects(v.open({ ...env, iterations: 1e9 }, "x"), /unsupported/);
  await assert.rejects(v.newKey("x", 99999), /unsupported/);
});

test("every seal uses a fresh IV, every new key a fresh salt", async () => {
  const k = await v.newKey("correct horse battery", FAST);
  const a = await v.seal(DATA, k), b = await v.seal(DATA, k);
  assert.notEqual(a.iv, b.iv);
  assert.notEqual(a.ciphertext, b.ciphertext);
  assert.equal(a.salt, b.salt);
  const k2 = await v.newKey("correct horse battery", FAST);
  assert.notEqual((await v.seal(DATA, k2)).salt, a.salt);
});

test("passphrase is NFC-normalised (composed and decomposed forms match)", async () => {
  const env = await v.seal(DATA, await v.newKey("caf\u00e9 au lait!", FAST));
  const { data } = await v.open(env, "cafe\u0301 au lait!");
  assert.deepEqual(data, DATA);
});

test("passphrase rules: at least 8 characters and both entries match", () => {
  assert.deepEqual(v.passphraseErrors("correct horse", "correct horse"), []);
  assert.equal(v.passphraseErrors("short", "short").length, 1);
  assert.equal(v.passphraseErrors("correct horse", "correct hose").length, 1);
  assert.equal(v.passphraseErrors("🐴🐴🐴🐴🐴🐴🐴🐴").length, 0); // counts characters, not UTF-16 units
});
