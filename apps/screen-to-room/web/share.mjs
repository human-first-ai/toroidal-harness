// SPDX-License-Identifier: MIT
// Contributor: Grok (Grokbot). Beta 0.4: two ways to move data with no server.
// 1. Share-a-plan link: the plan travels inside the link's fragment (after "#"), which browsers never
//    send to a server. No names unless the sender opts in. The recipient sees a preview first; nothing
//    is saved until they confirm. The plan's time zone travels with it.
// 2. Backup file: an s2r-envelope-1 (the same encryption as the passphrase lock) around the store
//    { version, plans, reflections, keepsakes }. Import previews, then merges by id or replaces.
// Mirrors s2r/share.py; tests check both sides produce and accept the same bytes.
import { planErrors, reflectionErrors, ZONE } from "./core.mjs";
import { keepsakeErrors } from "./keepsake.mjs";

const te = new TextEncoder();
export function b64urlEncode(bytes) {
  let s = "";
  for (const b of bytes) s += String.fromCharCode(b);
  return btoa(s).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}
export function b64urlDecode(text) {
  if (!/^[A-Za-z0-9_-]*$/.test(text)) throw new Error("not base64url");
  const s = atob(text.replace(/-/g, "+").replace(/_/g, "/") + "=".repeat((4 - (text.length % 4)) % 4));
  return Uint8Array.from(s, (c) => c.charCodeAt(0));
}
// Compact JSON in a fixed key order, so JavaScript and Python produce byte-identical links.
export const packJSON = (obj) => b64urlEncode(te.encode(JSON.stringify(obj)));
export function unpackJSON(text) {
  const obj = JSON.parse(new TextDecoder("utf-8", { fatal: true }).decode(b64urlDecode(text)));
  if (typeof obj !== "object" || obj === null || Array.isArray(obj)) throw new Error("not an object");
  return obj;
}

export const PLAN_PREFIX = "p1.";
export const MAX_FRAGMENT = 8000;

// The fragment (without "#") for a plan. `tz` is the zone its times are in.
export function planToFragment(plan, { includeNames = false, tz } = {}) {
  const o = { v: 1, t: plan.title, k: plan.offline_step, o: plan.options, m: plan.duration_minutes, z: tz };
  if (plan.place) o.pl = plan.place;
  if (includeNames && plan.people && plan.people.length) o.n = plan.people;
  return PLAN_PREFIX + packJSON(o);
}

// Fragment -> the shared fields of a plan (no id, status or dates: the recipient's copy gets its own).
export function fragmentToPlan(fragment) {
  const frag = String(fragment || "").replace(/^#/, "");
  if (!frag.startsWith(PLAN_PREFIX) || frag.length > MAX_FRAGMENT) throw new Error("not a plan link");
  const o = unpackJSON(frag.slice(PLAN_PREFIX.length));
  const allowed = ["v", "t", "k", "o", "m", "z", "pl", "n"];
  if (o.v !== 1 || Object.keys(o).some((k) => !allowed.includes(k))) throw new Error("unknown plan link version or field");
  if (!(typeof o.z === "string" && o.z.length <= 64 && ZONE.test(o.z))) throw new Error("bad time zone");
  const shared = { title: o.t, offline_step: o.k, options: o.o, duration_minutes: o.m, tz: o.z };
  if ("pl" in o) shared.place = o.pl;
  if ("n" in o) shared.people = o.n;
  const errs = planErrors({ id: "000000000000", status: "planned", created: "2000-01-01", ...shared });
  if (errs.length) throw new Error(`bad plan: ${errs.join("; ")}`);
  return shared;
}

// ---- backup file ----------------------------------------------------------------------------
export const COLLECTIONS = ["plans", "reflections", "keepsakes"];
const CHECKS = { plans: planErrors, reflections: reflectionErrors, keepsakes: keepsakeErrors };

export function backupData(state) {
  return { version: 1, plans: state.plans, reflections: state.reflections, keepsakes: state.keepsakes || [] };
}
// Neutral on purpose: the name says nothing about what is inside.
export const backupFileName = (isoDate) => `backup-${isoDate}.json`;

// Decrypted backup -> a clean store, or an error if it is not one. Invalid records are an error, not skipped.
export function checkBackup(data) {
  if (!data || typeof data !== "object" || data.version !== 1 || !Array.isArray(data.plans) || !Array.isArray(data.reflections))
    throw new Error("not a backup");
  const extra = Object.keys(data).filter((k) => !["version", ...COLLECTIONS].includes(k));
  if (extra.length) throw new Error(`unknown field ${extra[0]}`);
  const out = { version: 1, plans: data.plans, reflections: data.reflections, keepsakes: data.keepsakes || [] };
  if (!Array.isArray(out.keepsakes)) throw new Error("not a backup");
  for (const c of COLLECTIONS) for (const r of out[c]) if (CHECKS[c](r).length) throw new Error(`bad ${c} record`);
  return out;
}

// What an import would do: how many records the backup has, and how many are new here.
export function backupPreview(local, incoming) {
  const out = {};
  for (const c of COLLECTIONS) {
    const ids = new Set((local[c] || []).map((r) => r.id));
    out[c] = { total: incoming[c].length, fresh: incoming[c].filter((r) => !ids.has(r.id)).length };
  }
  return out;
}

// Merge by id: everything here stays as it is; records from the backup whose id is new are added.
export function mergeById(local, incoming) {
  const out = { ...local };
  let added = 0;
  for (const c of COLLECTIONS) {
    const ids = new Set((local[c] || []).map((r) => r.id));
    const fresh = incoming[c].filter((r) => !ids.has(r.id));
    out[c] = [...(local[c] || []), ...fresh];
    added += fresh.length;
  }
  return { data: out, added };
}
