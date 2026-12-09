// SPDX-License-Identifier: MIT
// Contributor: Grok (Grokbot), 2026-12-08. Beta 0.5 browser modules, run in Node: the key check and
// failure reasons, locked share links, count-free keepsakes, code-point lengths, duplicate names,
// translated city names, the recap invite, and calendar folding that keeps escapes whole.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import * as v from "../web/vault.mjs";
import { lockFragment, unlockFragment, planToFragment, fragmentToPlan, backupFileName } from "../web/share.mjs";
import { keepsakeFor, keepsakeErrors, weave, newKeepsakeKey, signKeepsake, verifySig, askFragment, fragmentToAsk } from "../web/keepsake.mjs";
import { clen, hasDuplicateName, parsePeople, planFieldErrors, zoneLabel, zoneCity, inviteText, fold, happenedDate, planKey, APP_VERSION } from "../web/core.mjs";

const EN = JSON.parse(readFileSync(new URL("../web/i18n/en.json", import.meta.url)));
const ES = { ...EN, ...JSON.parse(readFileSync(new URL("../web/i18n/es.json", import.meta.url))) };
const PLAN = { id: "a1b2c3d4e5f6", title: "Cena", offline_step: "in_person", options: ["2026-12-18T18:30", "2026-12-19T18:30"],
  duration_minutes: 60, status: "planned", created: "2026-12-08", tz: "America/Chicago", people: ["Ana", "Beto"] };
const FAST = v.MIN_ITERATIONS;

test("envelope: a wrong passphrase, damaged data and older envelopes give different reasons", async () => {
  const env = await v.seal({ a: 1 }, await v.newKey("correct horse battery", FAST));
  const why = async (e, pw = "correct horse battery") => { try { await v.open(e, pw); return "opened"; } catch (x) { return v.failure(x); } };
  assert.equal(await why(env), "opened");
  assert.equal(await why(env, "not it at all"), "wrong");
  const ct = Uint8Array.from(atob(env.ciphertext), (c) => c.charCodeAt(0)); ct[1] ^= 1;
  assert.equal(await why({ ...env, ciphertext: btoa(String.fromCharCode(...ct)) }), "damaged");
  const { check, ...old } = env;
  assert.equal(check.length, 40); // 28 bytes in base64
  assert.equal(await why(old, "not it at all"), "wrong_or_damaged");
  assert.equal(await why({ ...env, extra: 1 }), "unreadable");
  assert.equal(v.failure(new Error("x")), "damaged");
});

test("locked share link: opens only with its passphrase, hides the plan", async () => {
  const p1 = planToFragment(PLAN, { includeNames: true, tz: "America/Chicago" });
  const s1 = await lockFragment(p1, "share passphrase");
  assert.ok(s1.startsWith("s1."));
  assert.notEqual(await lockFragment(p1, "share passphrase"), s1, "fresh salt and IV every time");
  assert.ok(!atob(s1.slice(3).replace(/-/g, "+").replace(/_/g, "/")).includes("Ana"));
  assert.equal(await unlockFragment(s1, "share passphrase"), p1);
  assert.equal(await unlockFragment("#" + s1, "share passphrase"), p1);
  assert.deepEqual(fragmentToPlan(await unlockFragment(s1, "share passphrase")).people, ["Ana", "Beto"]);
  await assert.rejects(unlockFragment(s1, "share passphrasE"), (e) => e instanceof v.VaultError);
  await assert.rejects(unlockFragment("s1.AAAA", "share passphrase"), /not a locked link/);
  await assert.rejects(lockFragment("k1.abc", "share passphrase"), /not a plan link/);
  assert.throws(() => fragmentToPlan(s1));
});

test("keepsakes: no people count anywhere, art the same however many came", async () => {
  const k = keepsakeFor(PLAN, "0a1b2c3d4e5f", "2026-12-18");
  assert.equal("threads" in k, false);
  assert.deepEqual(keepsakeErrors(k), []);
  assert.deepEqual(weave(keepsakeFor({ ...PLAN, people: ["a"] }, k.id, k.date)), weave(k));
  const key = await newKeepsakeKey(), other = await newKeepsakeKey();
  assert.notEqual(key.pub, other.pub, "a new key for every keepsake");
  const s = await signKeepsake(k, key);
  const frag = askFragment(k, s);
  const o = JSON.parse(Buffer.from(frag.slice(3), "base64url").toString());
  assert.deepEqual(Object.keys(o).sort(), ["d", "id", "k", "pub", "sig", "t", "v"]);
  assert.equal(o.v, 2);
  const back = fragmentToAsk(frag);
  assert.equal("threads" in back.keepsake, false);
  assert.ok(await verifySig(back.keepsake, back.sig));
});

test("lengths count characters, not UTF-16 units", () => {
  assert.equal(clen("🍝🍝"), 2);
  assert.equal("🍝".length, 2);
  assert.deepEqual(planFieldErrors({ ...PLAN, title: "🍝".repeat(120) }), {});
  assert.ok(planFieldErrors({ ...PLAN, title: "🍝".repeat(121) }).title);
});

test("duplicate names ignore case and accent composition", () => {
  assert.ok(hasDuplicateName(["Ana", "ana"]));
  assert.ok(hasDuplicateName(["José", "Jose\u0301"]));
  assert.ok(!hasDuplicateName(["Ana", "Ann"]));
  assert.deepEqual(parsePeople("Jose\u0301, Ana"), ["José", "Ana"]);
  assert.ok(planFieldErrors({ ...PLAN, people: ["Ana", "ANA"] }).people);
});

test("city names in the app's language; no doubled brackets", () => {
  assert.equal(zoneCity("America/New_York", ES), "Nueva York");
  assert.equal(zoneCity("America/New_York", EN), "New York");
  assert.equal(zoneCity("America/Argentina/Buenos_Aires", ES), "Buenos Aires");
  assert.equal(zoneCity("Etc/GMT+5", ES), "");
  assert.equal(zoneLabel("America/New_York", ["2026-12-12T09:30"], ES), "Nueva York (UTC-5)");
  const val = ES["link.your_time_value"].replace("{times}", "x").replace("{zone}", zoneLabel("Europe/Madrid", ["2026-12-12T09:30"], ES));
  assert.ok(!val.includes("((") && !val.includes("))"), val);
});

test("a plan that happened gets a recap, not an invitation", () => {
  const text = inviteText({ ...PLAN, status: "happened" }, EN);
  assert.ok(!text.includes("Want to get together"), text);
  assert.ok(text.startsWith("Cena, in person: it happened."), text);
  assert.ok(!text.includes(EN["invite.reply_group"]));
  assert.ok(inviteText(PLAN, ES).includes("Avísenme cuál les queda mejor."));
});

test("dates and duplicates", () => {
  assert.equal(happenedDate(PLAN, Date.UTC(2026, 11, 21)), "2026-12-19");
  assert.equal(happenedDate(PLAN, Date.UTC(2026, 11, 20)), "2026-12-18", "18:30 in Chicago on the 19th has not come yet");
  assert.equal(happenedDate(PLAN, Date.UTC(2026, 11, 1)), "2026-12-18");
  assert.equal(planKey(PLAN), planKey({ ...PLAN, id: "ffffffffffff", people: undefined, options: [...PLAN.options].reverse() }));
  assert.notEqual(planKey(PLAN), planKey({ ...PLAN, duration_minutes: 90 }));
});

test("calendar folding never ends a line inside an escape", () => {
  const line = "DESCRIPTION:" + "a".repeat(62) + "\\,b" + "\\n".repeat(60);
  const parts = fold(line).split("\r\n ");
  for (const p of parts) assert.ok(!/(^|[^\\])(\\\\)*\\$/.test(p), p);
  assert.equal(parts.join(""), line);
});

test("version 0.5 and translated file words", () => {
  assert.match(APP_VERSION, /^0\.5\.\d+$/);
  assert.equal(backupFileName("2026-12-08", ES["file.backup_word"]), "copia-2026-12-08.json");
  assert.equal(backupFileName("2026-12-08"), "backup-2026-12-08.json");
});
