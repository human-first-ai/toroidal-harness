// SPDX-License-Identifier: MIT
// Contributor: Grok (Grokbot). Beta 0.4: the woven-thread keepsake.
// When a plan is marked "It happened", a small piece of thread art is made from it: deterministic
// (the same keepsake always draws the same picture), private (kept on this device, encrypted with the
// lock, included in backups, wiped by erase) and never counted or scored.
// Beta 0.5 (privacy): links and signatures no longer carry how many people were there ("threads"),
// and each keepsake gets its own signing key, so one person's keepsakes cannot be linked together by
// a shared public key. Older v1 links and signatures are still read.
// Beta 0.5.1: 0.4 keepsakes are re-dated from their plan (date_was keeps the signed date).
// Optional co-signing: each keepsake can get an ECDSA P-256 key (WebCrypto). A keepsake travels by a
// link the person sends themselves; the other device signs it and sends a reply link back, so both
// copies hold both signatures. No blockchain, no server, no public record. The note is never signed
// or shared. Mirrors s2r/keepsake.py.
import { b64urlEncode, b64urlDecode, packJSON, unpackJSON } from "./share.mjs";

const HEX12 = /^[a-f0-9]{12}$/, DATE = /^\d{4}-\d{2}-\d{2}$/, B64 = /^[A-Za-z0-9_-]+$/;
export function keepsakeErrors(k) {
  const e = [];
  if (typeof k !== "object" || k === null || Array.isArray(k)) return ["(root): not an object"];
  for (const f of ["id", "date", "title", "kind"]) if (!(f in k)) e.push(`'${f}' is required`);
  for (const f of Object.keys(k)) if (!["id", "plan_id", "date", "date_was", "title", "kind", "threads", "note", "sigs"].includes(f)) e.push(`unknown field '${f}'`);
  if ("id" in k && !(typeof k.id === "string" && HEX12.test(k.id))) e.push("id: bad format");
  if ("plan_id" in k && !(typeof k.plan_id === "string" && HEX12.test(k.plan_id))) e.push("plan_id: bad format");
  if ("date" in k && !(typeof k.date === "string" && DATE.test(k.date))) e.push("date: YYYY-MM-DD");
  if ("date_was" in k && !(typeof k.date_was === "string" && DATE.test(k.date_was))) e.push("date_was: YYYY-MM-DD");
  if ("title" in k && !(typeof k.title === "string" && [...k.title].length >= 1 && [...k.title].length <= 120)) e.push("title: 1-120 characters");
  if ("kind" in k && !["in_person", "phone_call"].includes(k.kind)) e.push("kind: in_person or phone_call");
  if ("threads" in k && !(Number.isInteger(k.threads) && k.threads >= 1 && k.threads <= 7)) e.push("threads: 1-7");
  if ("note" in k && !(typeof k.note === "string" && [...k.note].length <= 500)) e.push("note: up to 500 characters");
  if ("sigs" in k && !(Array.isArray(k.sigs) && k.sigs.length >= 1 && k.sigs.length <= 2 && k.sigs.every((s) =>
    s && typeof s === "object" && Object.keys(s).length === 2 && typeof s.pub === "string" && s.pub.length === 87 && B64.test(s.pub)
    && typeof s.sig === "string" && s.sig.length === 86 && B64.test(s.sig))))
    e.push("sigs: 1-2 signatures {pub, sig}");
  return e;
}

// A keepsake for a plan that happened, dated with the plan's own date (beta 0.5). It no longer
// records how many people were there; "threads" is still accepted in older records.
export function keepsakeFor(plan, id, date) {
  return { id, plan_id: plan.id, date, title: plan.title, kind: plan.offline_step };
}

// ---- the art: a deterministic pattern from the keepsake's own fields -------------------------
export const PALETTE = [["amber", "#B9792B"], ["teal", "#2F7F86"], ["slate", "#3E4C59"], ["rose", "#B4566A"],
  ["moss", "#5E7D3A"], ["sky", "#3F7FBF"], ["plum", "#7A4E8C"], ["sand", "#A88B5E"]];
export function seedOf(k) {
  let h = 0x811c9dc5; // FNV-1a over the UTF-8 bytes
  // A re-dated keepsake keeps its picture (seeded with the date it was made with). Beta 0.5.1.
  for (const b of new TextEncoder().encode(`${k.id}|${k.title}|${k.date_was || k.date}|${k.kind}`)) h = Math.imul(h ^ b, 0x01000193) >>> 0;
  return h;
}
function rng(seed) { // mulberry32
  let a = seed >>> 0;
  return () => { a = (a + 0x6d2b79f5) >>> 0; let t = a; t = Math.imul(t ^ (t >>> 15), t | 1); t ^= t + Math.imul(t ^ (t >>> 7), t | 61); return ((t ^ (t >>> 14)) >>> 0) / 4294967296; };
}
const n1 = (x) => (Math.round(x * 10) / 10).toFixed(1);
// -> { colors: [3 colour names], paths: [{ d, stroke, width, dash }] } in a 120 x 120 box.
export function weave(k) {
  const r = rng(seedOf(k));
  const pool = PALETTE.slice(), colors = [];
  for (let i = 0; i < 3; i++) colors.push(pool.splice(Math.floor(r() * pool.length), 1)[0]);
  const paths = [];
  const warp = 5; // fixed: the picture says nothing about how many people were there (beta 0.5)
  for (let i = 0; i < warp; i++) {
    const x = 14 + (i * 92) / (warp - 1), a = (r() - 0.5) * 18;
    paths.push({ d: `M${n1(x)} 8C${n1(x + a)} 40 ${n1(x - a)} 80 ${n1(x)} 112`, stroke: colors[i % 2 === 0 ? 0 : 2][1], width: "3.0", dash: "" });
  }
  for (let j = 0; j < 6; j++) {
    const y = 17 + j * 17, amp = (2 + r() * 7) * (j % 2 ? -1 : 1);
    paths.push({ d: `M6 ${n1(y)}Q33 ${n1(y - amp)} 60 ${n1(y)}T114 ${n1(y)}`, stroke: colors[1][1], width: "4.0", dash: k.kind === "phone_call" ? "7 4" : "" });
  }
  return { colors: colors.map((c) => c[0]), paths };
}

// ---- co-signing -----------------------------------------------------------------------------
const ALG = { name: "ECDSA", namedCurve: "P-256" }, SIGN = { name: "ECDSA", hash: "SHA-256" };
// v2 (beta 0.5) signs the shared fields with no count; v1 (beta 0.4) also signed "threads".
export function keepsakeMessage(k, version = 2) {
  if (version === 1) return new TextEncoder().encode("screen-to-room keepsake v1\n" + JSON.stringify([k.id, k.title, k.date, k.kind, k.threads]));
  return new TextEncoder().encode("screen-to-room keepsake v2\n" + JSON.stringify([k.id, k.title, k.date, k.kind]));
}
// A signing key: the private part as a JWK (kept inside the store, so the lock encrypts it).
// Beta 0.5: one key per keepsake (newKeepsakeKey), never one key for the whole device.
export const newKeepsakeKey = () => newDeviceKey();
export async function newDeviceKey() {
  const kp = await crypto.subtle.generateKey(ALG, true, ["sign", "verify"]);
  const { kty, crv, x, y, d } = await crypto.subtle.exportKey("jwk", kp.privateKey);
  return { pub: b64urlEncode(new Uint8Array(await crypto.subtle.exportKey("raw", kp.publicKey))), jwk: { kty, crv, x, y, d } };
}
export async function signKeepsake(k, device) {
  const key = await crypto.subtle.importKey("jwk", device.jwk, ALG, false, ["sign"]);
  return { pub: device.pub, sig: b64urlEncode(new Uint8Array(await crypto.subtle.sign(SIGN, key, keepsakeMessage(k)))) };
}
// Which signed form a signature covers: { version, date } or null. Beta 0.5.1: a keepsake re-dated from
// its plan keeps the date its signatures were made with in "date_was", so they still check.
export async function sigForm(k, s) {
  try {
    const key = await crypto.subtle.importKey("raw", b64urlDecode(s.pub), ALG, false, ["verify"]);
    const sig = b64urlDecode(s.sig);
    const dates = [k.date, ...(k.date_was && k.date_was !== k.date ? [k.date_was] : [])];
    for (const version of Number.isInteger(k.threads) ? [2, 1] : [2]) {
      for (const date of dates) if (await crypto.subtle.verify(SIGN, key, sig, keepsakeMessage({ ...k, date }, version))) return { version, date };
    }
    return null;
  } catch { return null; }
}
export const verifySig = async (k, s) => (await sigForm(k, s)) !== null;
// Beta 0.5.1: a keepsake made in beta 0.4 (it still has "threads") was dated the day it was marked. It
// takes its plan's date once; the old date stays in "date_was" for its signatures. Returns true if changed.
export function redate(k, plan, date) {
  if (!Number.isInteger(k.threads) || "date_was" in k || !plan || plan.status !== "happened" || date === k.date) return false;
  k.date_was = k.date; k.date = date;
  return true;
}

export const ASK_PREFIX = "k1.", REPLY_PREFIX = "k2.";
const sigOk = (s) => keepsakeErrors({ id: "000000000000", date: "2000-01-01", title: "x", kind: "in_person", sigs: [s] }).length === 0;
// "Please co-sign": the shared fields (never the note, never a count) and the sender's signature.
// A keepsake signed under v1 still needs its "threads" to be checked, so only then is it sent (v1).
export function askFragment(k, sig, legacy = false) {
  if (legacy) return ASK_PREFIX + packJSON({ v: 1, id: k.id, t: k.title, d: k.date, k: k.kind, n: k.threads, pub: sig.pub, sig: sig.sig });
  return ASK_PREFIX + packJSON({ v: 2, id: k.id, t: k.title, d: k.date, k: k.kind, pub: sig.pub, sig: sig.sig });
}
export function fragmentToAsk(fragment) {
  const frag = String(fragment || "").replace(/^#/, "");
  if (!frag.startsWith(ASK_PREFIX) || frag.length > 4000) throw new Error("not a co-sign link");
  const o = unpackJSON(frag.slice(ASK_PREFIX.length));
  const keys = Object.keys(o).sort().join();
  if (!((o.v === 2 && keys === "d,id,k,pub,sig,t,v") || (o.v === 1 && keys === "d,id,k,n,pub,sig,t,v"))) throw new Error("unknown co-sign link");
  const keepsake = { id: o.id, date: o.d, title: o.t, kind: o.k };
  if (o.v === 1) keepsake.threads = o.n;
  const sig = { pub: o.pub, sig: o.sig };
  if (keepsakeErrors(keepsake).length || !sigOk(sig)) throw new Error("bad co-sign link");
  return { keepsake, sig };
}
// "Here is my signature": goes back to the person who asked.
export const replyFragment = (id, sig) => REPLY_PREFIX + packJSON({ v: 1, id, pub: sig.pub, sig: sig.sig });
export function fragmentToReply(fragment) {
  const frag = String(fragment || "").replace(/^#/, "");
  if (!frag.startsWith(REPLY_PREFIX) || frag.length > 2000) throw new Error("not a reply link");
  const o = unpackJSON(frag.slice(REPLY_PREFIX.length));
  if (o.v !== 1 || Object.keys(o).sort().join() !== "id,pub,sig,v" || !HEX12.test(o.id)) throw new Error("unknown reply link");
  const sig = { pub: o.pub, sig: o.sig };
  if (!sigOk(sig)) throw new Error("bad reply link");
  return { id: o.id, sig };
}
