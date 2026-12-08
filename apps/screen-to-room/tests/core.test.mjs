// SPDX-License-Identifier: MIT
// Contributor: Grok (Grokbot). Node tests for the browser logic: node --test apps/screen-to-room/tests/core.test.mjs
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { TransientContact, humanTime, newId, manifestErrors, detectPlatform, smsLink, fold } from "../web/core.mjs";

const EN = JSON.parse(readFileSync(new URL("../web/i18n/en.json", import.meta.url), "utf8"));

test("transient contact: TTL must be 0", () => {
  assert.throws(() => new TransientContact("555-0123", 30));
});

test("transient contact: purged at hand-off and never serialised", () => {
  const c = new TransientContact("555-0123");
  assert.throws(() => JSON.stringify({ c }));
  const link = c.handOff("hi");
  assert.equal(link, "sms:5550123?body=hi");
  assert.equal(c.purged, true);
  assert.throws(() => c.handOff("again"));
  assert.ok(!JSON.stringify(Object.entries(c)).includes("0123"));
});

test("transient contact: rejects non-numbers", () => {
  for (const bad of ["hello", "", "12"]) assert.throws(() => new TransientContact(bad));
});

test("humanTime formats noon and midnight", () => {
  assert.equal(humanTime("2026-12-15T12:00", EN), "Tue Dec 15, 12:00 PM");
  assert.equal(humanTime("2026-12-16T00:05", EN), "Wed Dec 16, 12:05 AM");
});

test("newId is 12 hex characters", () => {
  assert.match(newId(), /^[a-f0-9]{12}$/);
});

test("manifest check rejects the spec's old lane labels", () => {
  const m = { node_id: "x", domain_lane: "old_lane_label", privacy_policy: { raw_text_retention: "local_only_never_uploaded", transient_contact_ttl_seconds: 0, dp_sigma: 1.2 }, scoring_or_ranking_enabled: false, screen_to_room_rule: "r" };
  assert.ok(manifestErrors(m).length > 0);
  assert.deepEqual(manifestErrors({ ...m, domain_lane: "community_service" }), []);
});

test("platform detection: iPhone, iPad, iPadOS, Android, desktop", () => {
  assert.equal(detectPlatform("Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X)", 5), "ios");
  assert.equal(detectPlatform("Mozilla/5.0 (iPad; CPU OS 17_0 like Mac OS X)", 5), "ios");
  assert.equal(detectPlatform("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)", 5), "ios");
  assert.equal(detectPlatform("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)", 0), "android");
  assert.equal(detectPlatform("Mozilla/5.0 (Linux; Android 15; Pixel 9)", 5), "android");
});

test("sms link formats and body encoding (emoji, newline, &, #)", () => {
  const body = "Dinner \u{1F35D}?\nYes & no #1";
  const enc = "Dinner%20%F0%9F%8D%9D%3F%0AYes%20%26%20no%20%231";
  assert.equal(smsLink("5550123", body, "ios"), "sms:5550123&body=" + enc);
  assert.equal(smsLink("5550123", body, "android"), "sms:5550123?body=" + enc);
  assert.throws(() => smsLink("5550123", body, "desktop"));
});

test("fold keeps every line within 75 octets and unfolds to the original", () => {
  const line = "SUMMARY:" + "\u{1F35D}".repeat(40) + " tail";
  const folded = fold(line);
  for (const l of folded.split("\r\n")) assert.ok(new TextEncoder().encode(l).length <= 75);
  assert.equal(folded.replace(/\r\n /g, ""), line);
  assert.equal(fold("SHORT:1"), "SHORT:1");
});
