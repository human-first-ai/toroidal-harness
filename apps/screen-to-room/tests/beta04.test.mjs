// SPDX-License-Identifier: MIT
// Contributor: Grok (Grokbot), 2026-12-08. Beta 0.4 Node tests: form errors, time zones, calendar
// files, share links, backups and keepsakes. node --test apps/screen-to-room/tests/beta04.test.mjs
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { planFieldErrors, fileSlug, inviteText, ics, zoneLabel, zoneInstant, validZone, APP_VERSION } from "../web/core.mjs";
import { merge } from "../web/i18n.mjs";
import { planToFragment, fragmentToPlan, checkBackup, backupPreview, mergeById, backupData, backupFileName, MAX_FRAGMENT } from "../web/share.mjs";
import { keepsakeErrors, keepsakeFor, weave, newDeviceKey, signKeepsake, verifySig, askFragment, fragmentToAsk, replyFragment, fragmentToReply } from "../web/keepsake.mjs";

const rd = (l) => JSON.parse(readFileSync(new URL(`../web/i18n/${l}.json`, import.meta.url), "utf8"));
const EN = rd("en"), ES = merge(EN, rd("es"));
const PLAN = { id: "a1b2c3d4e5f6", title: "Cena", offline_step: "in_person", options: ["2026-12-18T18:30", "2026-12-19T09:05"],
  duration_minutes: 90, status: "planned", created: "2026-12-08", tz: "America/Chicago", people: ["Ana", "Beto"] };
const NOW = new Date(Date.UTC(2026, 11, 8, 12));

test("each form field gets its own message", () => {
  assert.deepEqual(planFieldErrors({ ...PLAN }), {});
  const e = planFieldErrors({ title: "x".repeat(121), options: [], duration_minutes: 5, place: "p".repeat(121), people: ["a@b.c"] });
  assert.deepEqual(Object.keys(e).sort(), ["duration_minutes", "options", "people", "place", "title"]);
  assert.deepEqual(e.title, ["err.title_long", { count: 121, max: 120 }]);
  assert.equal(planFieldErrors({ ...PLAN, title: "" }).title[0], "err.title_empty");
  for (const [people, key] of [[["555 0101 22"], "err.people_number"], [["Ana", "Ana"], "err.people_dup"], [["a".repeat(41)], "err.people_long"],
    [["1", "2", "3", "4", "5", "6", "7"], "err.people_many"]])
    assert.equal(planFieldErrors({ ...PLAN, people }).people[0], key);
  for (const [k] of Object.values(e)) assert.ok(EN[k] && ES[k], k);
});

test("file names drop accents and never come out empty", () => {
  assert.equal(fileSlug("Café con Ñandú"), "cafe-con-nandu");
  assert.equal(fileSlug("🍝"), "plan");
  assert.equal(fileSlug("x".repeat(99)).length, 60);
});

test("invites carry the year and the time zone; one option closes differently", () => {
  const one = { ...PLAN, options: ["2026-12-18T18:30"] };
  const en = inviteText(one, EN), es = inviteText(one, ES);
  assert.match(en, /2026/);
  assert.match(en, /Time zone: Chicago \(UTC-6\)/);
  assert.match(es, /Zona horaria: Chicago \(UTC-6\)/);
  assert.ok(en.endsWith(EN["invite.reply_one_group"]) && es.endsWith(ES["invite.reply_one_group"]));
  assert.ok(inviteText({ ...one, people: undefined }, EN).endsWith(EN["invite.reply_one"]));
  assert.ok(inviteText(PLAN, EN).endsWith(EN["invite.reply_group"]));
  assert.ok(inviteText({ ...PLAN, offline_step: "phone_call" }, ES).split("\n")[1] === "¿Hablamos? Cena, por teléfono.");
  assert.equal(zoneLabel("Asia/Kolkata", ["2026-12-18T18:30"], EN), "Kolkata (UTC+5:30)");
});

test("one calendar file per option, each with its own time zone block", () => {
  const files = PLAN.options.map((_, i) => ics(PLAN, i, NOW, { description: "hi; there" }));
  assert.match(files[0], /DTSTART;TZID=America\/Chicago:20261218T183000/);
  assert.match(files[1], /DTSTART;TZID=America\/Chicago:20261219T090500/);
  for (const f of files) {
    assert.match(f, /BEGIN:VTIMEZONE\r\nTZID:America\/Chicago/);
    assert.match(f, new RegExp(`PRODID:-//human-first-ai//screen-to-room ${APP_VERSION.split(".").slice(0, 2).join("\\.")}//EN`));
    assert.match(f, /DESCRIPTION:hi\\; there/);
  }
  assert.notEqual(files[0].match(/UID:(.*)/)[1], files[1].match(/UID:(.*)/)[1]);
  assert.equal(zoneInstant("2026-03-08T02:30", "America/Chicago"), Date.UTC(2026, 2, 8, 8, 30));
  assert.ok(validZone("Europe/Madrid") && !validZone("Mars/Base") && !validZone("../x"));
});

test("share links leave names out unless asked and refuse junk", () => {
  const f = planToFragment(PLAN, { tz: PLAN.tz });
  const back = fragmentToPlan(f);
  assert.ok(f.startsWith("p1.") && !("people" in back));
  assert.equal(back.tz, "America/Chicago");
  assert.deepEqual(fragmentToPlan(planToFragment(PLAN, { includeNames: true, tz: PLAN.tz })).people, ["Ana", "Beto"]);
  assert.ok(!Buffer.from(f.slice(3), "base64url").toString().includes("a1b2c3d4e5f6"), "the plan id stays home");
  for (const bad of ["p1.", "p1.!!", "x1." + f.slice(3), "p1." + "A".repeat(MAX_FRAGMENT)]) assert.throws(() => fragmentToPlan(bad));
});

test("backups: checked strictly, previewed, merged by id without overwriting", () => {
  const local = backupData({ plans: [PLAN], reflections: [], keepsakes: [], device: { secret: 1 } });
  assert.deepEqual(Object.keys(local).sort(), ["keepsakes", "plans", "reflections", "version"], "the device key never goes into a backup");
  assert.equal(backupFileName("2026-12-08"), "backup-2026-12-08.json");
  const incoming = { ...local, plans: [{ ...PLAN, title: "Other" }, { ...PLAN, id: "ffffffffffff" }] };
  assert.equal(backupPreview(local, incoming).plans.fresh, 1);
  const { data, added } = mergeById(local, incoming);
  assert.equal(added, 1);
  assert.deepEqual(data.plans.map((p) => p.title), ["Cena", "Cena"]);
  assert.throws(() => checkBackup({ ...local, plans: [{ ...PLAN, streak: 1 }] }));
  assert.throws(() => checkBackup({ ...local, extra: 1 }));
});

test("keepsakes: woven the same way every time, signed and checked", async () => {
  const k = keepsakeFor(PLAN, "0a1b2c3d4e5f", "2026-12-18");
  assert.equal(k.threads, undefined); // beta 0.5: no people count in keepsakes
  assert.deepEqual(keepsakeErrors(k), []);
  assert.deepEqual(weave(k), weave({ ...k }));
  assert.notDeepEqual(weave(k), weave({ ...k, id: "ffffffffffff" }));
  assert.deepEqual(weave(keepsakeFor({ ...PLAN, people: ["a", "b", "c", "d", "e", "f"] }, "0a1b2c3d4e5f", "2026-12-18")), weave(k), "the art says nothing about how many came");
  const d = await newDeviceKey();
  const s = await signKeepsake(k, d);
  assert.ok(await verifySig(k, s));
  assert.ok(await verifySig({ ...k, note: "not signed" }, s));
  assert.ok(!(await verifySig({ ...k, title: "changed" }, s)));
  const { keepsake: shared, sig } = fragmentToAsk(askFragment(k, s));
  assert.deepEqual(sig, s);
  assert.equal(shared.title, k.title);
  assert.ok(!("plan_id" in shared) && !("note" in shared));
  assert.deepEqual(fragmentToReply(replyFragment(k.id, s)), { id: k.id, sig: s });
  assert.throws(() => fragmentToReply("k2.e30"));
});
