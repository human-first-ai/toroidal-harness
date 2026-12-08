// SPDX-License-Identifier: MIT
// Contributor: Grok (Grokbot). Beta 0.3 Node tests: translation helpers and group plans.
// node --test apps/screen-to-room/tests/groups_i18n.test.mjs
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { TransientGroup, smsGroupLink, joinNames, parsePeople, planErrors, inviteText, humanTime, pctEncode, MAX_PEOPLE } from "../web/core.mjs";
import { pickLanguage, fmt, merge, loadStrings, SUPPORTED } from "../web/i18n.mjs";
import { passphraseIssues } from "../web/vault.mjs";

const rd = (l) => JSON.parse(readFileSync(new URL(`../web/i18n/${l}.json`, import.meta.url), "utf8"));
const EN = rd("en"), ES = merge(EN, rd("es"));
const PLAN = { id: "a1b2c3d4e5f6", title: "Cena", offline_step: "in_person", options: ["2026-12-18T18:30", "2026-12-19T09:05"],
  duration_minutes: 90, status: "planned", created: "2026-12-08" };

test("language choice: saved, then browser, then English", () => {
  assert.deepEqual(SUPPORTED, ["en", "es"]);
  assert.equal(pickLanguage("es", ["en-US"]), "es");
  assert.equal(pickLanguage(null, ["fr-FR", "es-MX", "en"]), "es");
  assert.equal(pickLanguage("de", ["de-DE"]), "en");
  assert.equal(pickLanguage(undefined, []), "en");
});

test("fmt is single-pass and leaves unknown placeholders", () => {
  assert.equal(fmt("{a} {b} {c}", { a: "{b}", b: 2 }), "{b} 2 {c}");
});

test("missing Spanish keys fall back to English; loadStrings merges", async () => {
  const m = merge({ a: "A", b: "B", _meta: { language: "en" } }, { a: "Á", _meta: { language: "es" } });
  assert.deepEqual(m, { a: "Á", b: "B", _meta: { language: "es" } });
  const files = { "i18n/en.json": EN, "i18n/es.json": rd("es") };
  const S = await loadStrings("es", async (u) => ({ json: async () => files[u] }));
  assert.equal(S["plan.save"], "Guardar plan");
  assert.equal(S._meta.language, "es");
});

test("Spanish times use 24h and Spanish day/month names", () => {
  assert.equal(humanTime("2026-12-18T18:30", ES), "vie 18 dic, 18:30");
  assert.equal(humanTime("2026-12-20T00:05", ES), "dom 20 dic, 0:05");
  assert.equal(humanTime("2026-12-18T18:30", EN), "Fri Dec 18, 6:30 PM");
});

test("joinNames and parsePeople", () => {
  assert.equal(joinNames(["Ana"], EN), "Ana");
  assert.equal(joinNames(["Ana", "Ben"], ES), "Ana y Ben");
  assert.equal(joinNames(["Ana", "Ben", "Cara"], EN), "Ana, Ben and Cara");
  assert.deepEqual(parsePeople(" Ana, Ben ,, ;Cara\n"), ["Ana", "Ben", "Cara"]);
});

test("group invite text: greeting, plural wording, both languages", () => {
  const g = { ...PLAN, people: ["Ana", "Ben"] };
  assert.equal(inviteText(g, ES).split("\n")[0], "¡Hola, Ana y Ben!");
  assert.match(inviteText(g, ES), /¿Les viene bien/);
  assert.match(inviteText(g, EN), /^Hi Ana and Ben!\n/);
  assert.match(inviteText({ ...PLAN, people: ["Ana"] }, ES), /¿Te viene bien/);
  assert.ok(!inviteText(PLAN, EN).includes("Hi"));
});

test("people: cap at 6, unique, no numbers or emails", () => {
  assert.equal(MAX_PEOPLE, 6);
  const ok = (people) => planErrors({ ...PLAN, people }).length === 0;
  assert.ok(ok(["Ana", "Ben", "Cara", "Dee", "Eli", "Fay"]));
  assert.ok(!ok(["Ana", "Ben", "Cara", "Dee", "Eli", "Fay", "Gus"]));
  assert.ok(!ok(["Ana", "Ana"]));
  assert.ok(!ok(["555-0101"]) && !ok(["ana@example.org"]) && !ok([]) && !ok([" Ana"]));
  assert.ok(ok(["🌻".repeat(40)]) && !ok(["🌻".repeat(41)]));
});

test("TransientGroup: cap, codes, purge, never serialised", () => {
  const code = (fn) => { try { fn(); } catch (e) { return e.code; } return null; };
  assert.equal(code(() => TransientGroup.parse(Array(7).fill("555-0101").join(","))), "too_many");
  assert.equal(code(() => TransientGroup.parse("  ")), "none");
  assert.equal(code(() => TransientGroup.parse("555-0101, nope")), "bad_number");
  assert.equal(code(() => new TransientGroup(["555-0101"], 30)), "ttl");
  const g = TransientGroup.parse("555-0101; 555-0102, +1 555 0103");
  assert.equal(g.size, 3);
  assert.throws(() => JSON.stringify({ g }));
  const link = g.handOff("hi", "android");
  assert.equal(link, "sms:5550101,5550102,+15550103?body=hi");
  assert.ok(g.purged);
  assert.equal(code(() => g.handOff("again")), "purged");
  assert.ok(!JSON.stringify(Object.entries(g)).includes("0101"));
});

test("group link formats per platform", () => {
  const body = "¡Hola! 🍝\nA & B";
  assert.equal(smsGroupLink(["1", "2"], body, "android"), `sms:1,2?body=${pctEncode(body)}`);
  assert.equal(smsGroupLink(["1", "+2"], body, "ios"), `sms:/open?addresses=1,%2B2&body=${pctEncode(body)}`);
  assert.equal(smsGroupLink(["1"], body, "ios"), `sms:1&body=${pctEncode(body)}`);
  assert.equal(pctEncode("¡Hola!'()*"), "%C2%A1Hola%21%27%28%29%2A");
  assert.equal(decodeURIComponent(smsGroupLink(["1", "2"], body, "ios").split("body=")[1]), body);
  assert.throws(() => smsGroupLink(["1", "2"], body, "windows"));
});

test("passphrase issues are codes for the UI to translate", () => {
  assert.deepEqual(passphraseIssues("short", "shirt"), ["too_short", "mismatch"]);
  assert.deepEqual(passphraseIssues("long enough", "long enough"), []);
});
