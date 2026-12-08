// SPDX-License-Identifier: MIT
// Contributor: Grok (Grokbot). Node tests for the browser logic: node --test apps/screen-to-room/tests/core.test.mjs
import test from "node:test";
import assert from "node:assert/strict";
import { TransientContact, humanTime, newId, manifestErrors } from "../web/core.mjs";

test("transient contact: TTL must be 0", () => {
  assert.throws(() => new TransientContact("555-0123", 30));
});

test("transient contact: purged at hand-off and never serialised", () => {
  const c = new TransientContact("555-0123");
  assert.throws(() => JSON.stringify({ c }));
  const link = c.handOff("hi");
  assert.equal(link, "sms:5550123?&body=hi");
  assert.equal(c.purged, true);
  assert.throws(() => c.handOff("again"));
  assert.ok(!JSON.stringify(Object.entries(c)).includes("0123"));
});

test("transient contact: rejects non-numbers", () => {
  for (const bad of ["hello", "", "12"]) assert.throws(() => new TransientContact(bad));
});

test("humanTime formats noon and midnight", () => {
  assert.equal(humanTime("2026-12-15T12:00"), "Tue Dec 15, 12:00 PM");
  assert.equal(humanTime("2026-12-16T00:05"), "Wed Dec 16, 12:05 AM");
});

test("newId is 12 hex characters", () => {
  assert.match(newId(), /^[a-f0-9]{12}$/);
});

test("manifest check rejects the spec's old lane labels", () => {
  const m = { node_id: "x", domain_lane: "old_lane_label", privacy_policy: { raw_text_retention: "local_only_never_uploaded", transient_contact_ttl_seconds: 0, dp_sigma: 1.2 }, scoring_or_ranking_enabled: false, screen_to_room_rule: "r" };
  assert.ok(manifestErrors(m).length > 0);
  assert.deepEqual(manifestErrors({ ...m, domain_lane: "community_service" }), []);
});
