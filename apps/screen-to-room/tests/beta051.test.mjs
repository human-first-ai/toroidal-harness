// SPDX-License-Identifier: MIT
// Contributor: Grok (Grokbot), 2026-12-08. Beta 0.5.1 browser modules, run in Node: calendar-file
// time zones with yearly DST rules, beta 0.4 keepsakes re-dated from their plan without breaking their
// signatures, and the keepsake picture staying the same after a re-date.
import { test } from "node:test";
import assert from "node:assert/strict";
import { vtimezone, zoneTransitions, APP_VERSION } from "../web/core.mjs";
import { newKeepsakeKey, signKeepsake, keepsakeMessage, sigForm, verifySig, redate, seedOf, weave, keepsakeErrors, askFragment, fragmentToAsk } from "../web/keepsake.mjs";

const lines = (tz, y) => vtimezone(tz, y);
const rrules = (l) => l.filter((x) => x.startsWith("RRULE:"));

test("version is 0.5.1", () => assert.equal(APP_VERSION, "0.5.1"));

test("vtimezone: US zone gets two yearly rules (2nd Sunday of March, 1st Sunday of November)", () => {
  const l = lines("America/Chicago", 2026);
  assert.deepEqual(rrules(l), ["RRULE:FREQ=YEARLY;BYMONTH=3;BYDAY=2SU", "RRULE:FREQ=YEARLY;BYMONTH=11;BYDAY=1SU"]);
  assert.ok(l.includes("DTSTART:20250309T020000") && l.includes("DTSTART:20251102T020000"));
  assert.ok(l.includes("TZOFFSETFROM:-0600") && l.includes("TZOFFSETTO:-0500"));
  assert.equal(l[0], "BEGIN:VTIMEZONE"); assert.equal(l.at(-1), "END:VTIMEZONE");
});

test("vtimezone: Europe uses the last Sunday; the southern hemisphere has its rules the other way round", () => {
  assert.deepEqual(rrules(lines("Europe/Madrid", 2027)), ["RRULE:FREQ=YEARLY;BYMONTH=3;BYDAY=-1SU", "RRULE:FREQ=YEARLY;BYMONTH=10;BYDAY=-1SU"]);
  const syd = lines("Australia/Sydney", 2026);
  assert.deepEqual(rrules(syd), ["RRULE:FREQ=YEARLY;BYMONTH=4;BYDAY=1SU", "RRULE:FREQ=YEARLY;BYMONTH=10;BYDAY=1SU"]);
  assert.ok(syd.includes("BEGIN:STANDARD") && syd.includes("BEGIN:DAYLIGHT"));
});

test("vtimezone: every rule lands on the real clock change for the next five years", () => {
  for (const tz of ["America/Chicago", "America/New_York", "Europe/London", "Europe/Madrid", "Australia/Sydney", "America/Mexico_City"]) {
    const l = lines(tz, 2026);
    if (!rrules(l).length) continue;
    for (let y = 2025; y <= 2031; y++) assert.equal(zoneTransitions(tz, y).length, rrules(l).length, `${tz} ${y}`);
  }
});

test("vtimezone: a zone without clock changes gets one fixed observance and no rule", () => {
  for (const tz of ["UTC", "America/Phoenix", "Asia/Tokyo", "America/Mexico_City"]) {
    const l = lines(tz, 2026);
    assert.equal(rrules(l).length, 0, tz);
    assert.equal(l.filter((x) => x.startsWith("BEGIN:STANDARD") || x.startsWith("BEGIN:DAYLIGHT")).length, 1, tz);
  }
});

test("vtimezone: a zone whose changes follow no single rule falls back to the real changes", () => {
  const l = lines("Africa/Casablanca", 2026);
  assert.equal(rrules(l).length, 0);
  const n = [2025, 2026, 2027].reduce((a, y) => a + zoneTransitions("Africa/Casablanca", y).length, 0);
  assert.equal(l.filter((x) => x.startsWith("DTSTART:") && x !== "DTSTART:19700101T000000").length, n);
});

// A beta 0.4 keepsake: dated the day it was marked, signed under v1 (with "threads").
async function oldKeepsake() {
  const k = { id: "c0ffee000001", plan_id: "a1b2c3d4e5f6", date: "2025-12-20", title: "Cena", kind: "in_person", threads: 3 };
  const key = await newKeepsakeKey();
  const priv = await crypto.subtle.importKey("jwk", key.jwk, { name: "ECDSA", namedCurve: "P-256" }, false, ["sign"]);
  const raw = new Uint8Array(await crypto.subtle.sign({ name: "ECDSA", hash: "SHA-256" }, priv, keepsakeMessage(k, 1)));
  k.sigs = [{ pub: key.pub, sig: Buffer.from(raw).toString("base64url") }];
  return k;
}
const HAPPENED = { id: "a1b2c3d4e5f6", status: "happened" };

test("redate: a 0.4 keepsake takes its plan's date, keeps the old one, and its v1 signature still checks", async () => {
  const k = await oldKeepsake(), seed = seedOf(k), art = JSON.stringify(weave(k));
  assert.equal(redate(k, HAPPENED, "2025-12-06"), true);
  assert.deepEqual([k.date, k.date_was], ["2025-12-06", "2025-12-20"]);
  assert.deepEqual(keepsakeErrors(k), []);
  assert.equal(await verifySig(k, k.sigs[0]), true);
  assert.deepEqual(await sigForm(k, k.sigs[0]), { version: 1, date: "2025-12-20" });
  assert.equal(await verifySig({ ...k, date_was: undefined }, k.sigs[0]), false); // date_was is what makes it check
  assert.equal(seedOf(k), seed); assert.equal(JSON.stringify(weave(k)), art); // same picture
  assert.equal(redate(k, HAPPENED, "2025-12-01"), false); // once only
});

test("redate: leaves 0.5 keepsakes, unhappened plans and already-right dates alone", async () => {
  const k = await oldKeepsake();
  assert.equal(redate({ ...k, threads: undefined }, HAPPENED, "2025-12-06"), false);
  assert.equal(redate({ ...k }, { ...HAPPENED, status: "planned" }, "2025-12-06"), false);
  assert.equal(redate({ ...k }, null, "2025-12-06"), false);
  assert.equal(redate({ ...k }, HAPPENED, "2025-12-20"), false);
});

test("co-sign ask for a re-dated 0.4 keepsake carries the signed date (v1), so the other side can check it", async () => {
  const k = await oldKeepsake();
  redate(k, HAPPENED, "2025-12-06");
  const f = await sigForm(k, k.sigs[0]);
  const ask = fragmentToAsk(askFragment({ ...k, date: f.date }, k.sigs[0], f.version === 1));
  assert.equal(ask.keepsake.date, "2025-12-20");
  assert.equal(await verifySig(ask.keepsake, ask.sig), true);
});

test("a 0.5 keepsake signed with its date still verifies (v2) and is not affected by date_was", async () => {
  const k = { id: "c0ffee000002", plan_id: "a1b2c3d4e5f6", date: "2025-12-06", title: "Cena", kind: "in_person" };
  const s = await signKeepsake(k, await newKeepsakeKey());
  assert.deepEqual(await sigForm(k, s), { version: 2, date: "2025-12-06" });
  assert.equal(await verifySig({ ...k, date: "2025-12-07" }, s), false);
});

test("vtimezone: a rule that holds for three years but breaks later is not used (falls back to the real changes)", () => {
  for (const [tz, y] of [["Asia/Jerusalem", 2025], ["America/Santiago", 2026], ["Africa/Cairo", 2026]]) {
    const l = lines(tz, y);
    assert.equal(rrules(l).length, 0, `${tz} ${y}`);
    const n = [y - 1, y, y + 1].reduce((a, yy) => a + zoneTransitions(tz, yy).length, 0);
    assert.equal(l.filter((x) => x.startsWith("DTSTART:") && x !== "DTSTART:19700101T000000").length, n, `${tz} ${y}`);
  }
});
