// SPDX-License-Identifier: MIT
// Contributor: Grok (Grokbot). Pure logic for the web UI, shared with the Node tests.
// Mirrors s2r/invite.py and the JSON Schemas; tests check both sides agree.
// Beta 0.3: every user-facing word comes from a strings object `S` (web/i18n/<lang>.json).
import { fmt } from "./i18n.mjs";

export const KINDS = ["in_person", "phone_call"];
export const MAX_PEOPLE = 6;
const OPTION = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$/;

function parseLocal(option) {
  const [d, t] = option.split("T");
  const [y, mo, da] = d.split("-").map(Number);
  const [h, mi] = t.split(":").map(Number);
  return new Date(Date.UTC(y, mo - 1, da, h, mi)); // treated as floating local time
}

export function humanTime(option, S) {
  const t = parseLocal(option);
  const h = t.getUTCHours(), m = String(t.getUTCMinutes()).padStart(2, "0");
  const h12 = h % 12 === 0 ? 12 : h % 12;
  const time = S["time.clock"] === "24h" ? `${h}:${m}` : `${h12}:${m} ${h < 12 ? S["time.am"] : S["time.pm"]}`;
  return fmt(S["time.pattern"], { wd: S["time.days"][t.getUTCDay()], mon: S["time.months"][t.getUTCMonth()], d: t.getUTCDate(), time });
}

// "Ana", "Ana and Ben", "Ana, Ben and Cara" (separators from the strings file).
export function joinNames(names, S) {
  if (names.length <= 1) return names.join("");
  return names.slice(0, -1).join(S["list.sep"]) + S["list.and"] + names[names.length - 1];
}

// "Ana, Ben ,, Cara" -> ["Ana", "Ben", "Cara"]. Validation happens in planErrors.
export function parsePeople(text) {
  return String(text || "").split(/[,;\n]/).map((s) => s.trim()).filter(Boolean);
}

export function inviteText(plan, S) {
  const people = plan.people || [];
  const group = people.length > 1;
  const lines = [];
  if (people.length) lines.push(fmt(S["invite.hello"], { names: joinNames(people, S) }));
  lines.push(fmt(S["invite.ask"], { title: plan.title, step: S[`step.${plan.offline_step}`] }));
  if (plan.place) lines.push(fmt(S["invite.where"], { place: plan.place }));
  if (plan.options.length === 1) {
    lines.push(fmt(S["invite.when"], { time: humanTime(plan.options[0], S), minutes: plan.duration_minutes }));
  } else {
    lines.push(fmt(S[group ? "invite.any_group" : "invite.any"], { minutes: plan.duration_minutes }));
    plan.options.forEach((o, i) => lines.push(`  ${i + 1}. ${humanTime(o, S)}`));
  }
  lines.push(S[group ? "invite.reply_group" : "invite.reply"]);
  return lines.join("\n");
}

// RFC 5545 section 3.1: fold lines longer than 75 octets (CRLF + space), never splitting a character.
export function fold(line) {
  const enc = new TextEncoder();
  const out = [];
  let cur = "";
  for (const ch of line) {
    const limit = out.length ? 74 : 75;
    if (enc.encode(cur + ch).length > limit) { out.push(cur); cur = ch; } else cur += ch;
  }
  out.push(cur);
  return out.join("\r\n ");
}

const icsEscape = (s) => s.replace(/\\/g, "\\\\").replace(/;/g, "\\;").replace(/,/g, "\\,").replace(/\n/g, "\\n");
const icsTime = (d) => d.toISOString().replace(/[-:]/g, "").slice(0, 15);

// Local wall-clock time in this browser's time zone -> a Date (an instant).
function localInstant(option) {
  const [d, t] = option.split("T");
  const [y, mo, da] = d.split("-").map(Number);
  const [h, mi] = t.split(":").map(Number);
  return new Date(y, mo - 1, da, h, mi);
}

// Times are written in UTC (...Z) so every calendar app reads the same instant.
export function ics(plan, optionIndex = 0, now = new Date()) {
  const start = localInstant(plan.options[optionIndex]);
  const end = new Date(start.getTime() + plan.duration_minutes * 60000);
  const lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//human-first-ai//screen-to-room 0.1//EN",
    "BEGIN:VEVENT", `UID:${plan.id}-${optionIndex}@screen-to-room.invalid`,
    `DTSTAMP:${icsTime(now)}Z`, `DTSTART:${icsTime(start)}Z`, `DTEND:${icsTime(end)}Z`,
    `SUMMARY:${icsEscape(plan.title)}`];
  if (plan.place) lines.push(`LOCATION:${icsEscape(plan.place)}`);
  lines.push("END:VEVENT", "END:VCALENDAR");
  return lines.map(fold).join("\r\n") + "\r\n";
}

// Strict RFC 3986 percent-encoding (also !'()*), byte-for-byte the same as Python's quote(safe="").
export const pctEncode = (s) => encodeURIComponent(s).replace(/[!'()*]/g, (c) => "%" + c.charCodeAt(0).toString(16).toUpperCase());

// iOS Messages expects sms:NUMBER&body=...; Android and RFC 5724 use sms:NUMBER?body=...
export function smsLink(digits, body, platform = "android") {
  if (platform !== "ios" && platform !== "android") throw new Error("platform must be ios or android");
  return `sms:${digits}${platform === "ios" ? "&" : "?"}body=${pctEncode(body)}`;
}

// Several recipients (beta 0.3). Android / RFC 5724: sms:N1,N2?body=...  iOS Messages:
// sms:/open?addresses=N1,N2&body=...  One recipient uses smsLink. Real phones: [VERIFY].
export function smsGroupLink(list, body, platform = "android") {
  if (list.length === 1) return smsLink(list[0], body, platform);
  if (platform !== "ios" && platform !== "android") throw new Error("platform must be ios or android");
  const enc = pctEncode(body);
  return platform === "ios"
    ? `sms:/open?addresses=${list.map(pctEncode).join(",")}&body=${enc}`
    : `sms:${list.join(",")}?body=${enc}`;
}

// iPhone, iPod, iPad, and iPadOS (which reports as a Mac with touch).
export function detectPlatform(userAgent = "", maxTouchPoints = 0) {
  if (/iPhone|iPad|iPod/.test(userAgent)) return "ios";
  if (/Macintosh/.test(userAgent) && maxTouchPoints > 1) return "ios";
  return "android";
}

// One phone number, one hand-off, then purged (TTL 0). Never stored.
export class TransientContact {
  #digits;
  constructor(number, ttlSeconds = 0) {
    if (ttlSeconds !== 0) throw new Error("transient contacts must have TTL 0");
    if (!/^\+?[0-9][0-9 ().-]{5,20}$/.test(String(number).trim())) throw new Error("that does not look like a phone number");
    this.#digits = String(number).replace(/[^0-9+]/g, "");
  }
  get purged() { return this.#digits === null; }
  handOff(body, platform = "android") {
    if (this.#digits === null) throw new Error("already handed off and purged");
    const link = smsLink(this.#digits, body, platform);
    this.#digits = null;
    return link;
  }
  toJSON() { throw new Error("transient contacts cannot be serialised"); }
}

const PHONE = /^\+?[0-9][0-9 ().-]{5,20}$/;
function coded(message, code) { const e = new Error(message); e.code = code; return e; }

// Up to 6 phone numbers for one group hand-off, then all purged (TTL 0). Never stored.
export class TransientGroup {
  #list; #size;
  static parse(text, ttlSeconds = 0) {
    return new TransientGroup(String(text || "").split(/[,;\n]/).map((s) => s.trim()).filter(Boolean), ttlSeconds);
  }
  constructor(numbers, ttlSeconds = 0) {
    if (ttlSeconds !== 0) throw coded("transient contacts must have TTL 0", "ttl");
    if (!numbers.length) throw coded("type at least one phone number", "none");
    if (numbers.length > MAX_PEOPLE) throw coded(`up to ${MAX_PEOPLE} numbers at a time`, "too_many");
    if (!numbers.every((n) => PHONE.test(String(n).trim()))) throw coded("that does not look like a phone number", "bad_number");
    this.#list = numbers.map((n) => String(n).replace(/[^0-9+]/g, ""));
    this.#size = this.#list.length;
  }
  get size() { return this.#size; }
  get purged() { return this.#list === null; }
  handOff(body, platform = "android") {
    if (this.#list === null) throw coded("already handed off and purged", "purged");
    const link = smsGroupLink(this.#list, body, platform);
    this.#list.fill(""); this.#list = null; // TTL 0: purge at hand-off
    return link;
  }
  toJSON() { throw new Error("transient contacts cannot be serialised"); }
}

// ---- validation (same rules as the JSON Schemas) ------------------------------------------
const LANES = ["personal_edge", "community_service", "care_referral", "open_research"];
const only = (obj, keys) => Object.keys(obj).filter((k) => !keys.includes(k));
const isInt = (v) => Number.isInteger(v);

export function manifestErrors(m) {
  const e = [];
  if (typeof m !== "object" || m === null || Array.isArray(m)) return ["(root): not an object"];
  for (const k of ["node_id", "domain_lane", "privacy_policy", "scoring_or_ranking_enabled", "screen_to_room_rule"])
    if (!(k in m)) e.push(`(root): '${k}' is required`);
  for (const k of only(m, ["node_id", "domain_lane", "privacy_policy", "scoring_or_ranking_enabled", "screen_to_room_rule"]))
    e.push(`(root): unknown field '${k}'`);
  if ("node_id" in m && !(typeof m.node_id === "string" && /^[a-z0-9]+(-[a-z0-9]+)*$/.test(m.node_id) && m.node_id.length <= 64))
    e.push("node_id: bad format");
  if ("domain_lane" in m && !LANES.includes(m.domain_lane)) e.push("domain_lane: unknown lane");
  if ("scoring_or_ranking_enabled" in m && m.scoring_or_ranking_enabled !== false) e.push("scoring_or_ranking_enabled: must be false");
  if ("screen_to_room_rule" in m && !(typeof m.screen_to_room_rule === "string" && m.screen_to_room_rule.length >= 1))
    e.push("screen_to_room_rule: must be a non-empty string");
  const p = m.privacy_policy;
  if ("privacy_policy" in m) {
    if (typeof p !== "object" || p === null || Array.isArray(p)) e.push("privacy_policy: not an object");
    else {
      for (const k of ["raw_text_retention", "transient_contact_ttl_seconds", "dp_sigma"])
        if (!(k in p)) e.push(`privacy_policy: '${k}' is required`);
      for (const k of only(p, ["raw_text_retention", "transient_contact_ttl_seconds", "dp_sigma"]))
        e.push(`privacy_policy: unknown field '${k}'`);
      if ("raw_text_retention" in p && p.raw_text_retention !== "local_only_never_uploaded")
        e.push("privacy_policy/raw_text_retention: must be local_only_never_uploaded");
      const ttl = p.transient_contact_ttl_seconds;
      if ("transient_contact_ttl_seconds" in p && !(isInt(ttl) && ttl >= 0 && ttl <= 300))
        e.push("privacy_policy/transient_contact_ttl_seconds: integer 0-300");
      if (m.domain_lane === "community_service" && "transient_contact_ttl_seconds" in p && ttl !== 0)
        e.push("privacy_policy/transient_contact_ttl_seconds: community_service requires 0");
      if ("dp_sigma" in p && !(typeof p.dp_sigma === "number" && p.dp_sigma >= 1.0)) e.push("privacy_policy/dp_sigma: must be >= 1.0");
    }
  }
  return e;
}

// A first name or nickname: 1-40 characters, trimmed, one line, no run of 3+ digits (so a phone
// number cannot be stored as a "name") and no "@" (no email addresses). Same as plan.schema.json.
const PERSON = /^(?![\s\S]*[\n\r])(?!.*[0-9]{3})(?!.*@)\S(?:.*\S)?$/u;
const personOk = (n) => typeof n === "string" && PERSON.test(n) && [...n].length <= 40;

export function planErrors(p) {
  const e = [];
  const keys = ["id", "title", "offline_step", "place", "people", "options", "duration_minutes", "status", "created", "note"];
  for (const k of ["id", "title", "offline_step", "options", "duration_minutes", "status", "created"])
    if (!(k in p)) e.push(`'${k}' is required`);
  for (const k of only(p, keys)) e.push(`unknown field '${k}'`);
  if ("id" in p && !/^[a-f0-9]{12}$/.test(p.id)) e.push("id: bad format");
  if ("title" in p && !(typeof p.title === "string" && p.title.length >= 1 && p.title.length <= 120)) e.push("title: 1-120 characters");
  if ("offline_step" in p && !KINDS.includes(p.offline_step)) e.push("offline_step: in_person or phone_call");
  if ("people" in p && !(Array.isArray(p.people) && p.people.length >= 1 && p.people.length <= MAX_PEOPLE
      && p.people.every(personOk) && new Set(p.people).size === p.people.length))
    e.push(`people: 1-${MAX_PEOPLE} different first names or nicknames`);
  if ("place" in p && !(typeof p.place === "string" && p.place.length <= 120)) e.push("place: up to 120 characters");
  if ("options" in p && !(Array.isArray(p.options) && p.options.length >= 1 && p.options.length <= 3 && p.options.every((o) => typeof o === "string" && OPTION.test(o))))
    e.push("options: 1-3 times as YYYY-MM-DDTHH:MM");
  if ("duration_minutes" in p && !(isInt(p.duration_minutes) && p.duration_minutes >= 15 && p.duration_minutes <= 480)) e.push("duration_minutes: 15-480");
  if ("status" in p && !["planned", "happened", "not_this_time"].includes(p.status)) e.push("status: unknown");
  if ("created" in p && !/^\d{4}-\d{2}-\d{2}$/.test(p.created)) e.push("created: YYYY-MM-DD");
  if ("note" in p && !(typeof p.note === "string" && p.note.length <= 1000)) e.push("note: up to 1000 characters");
  return e;
}

export function reflectionErrors(r) {
  const e = [];
  for (const k of ["id", "plan_id", "date", "noticed", "next_offline_step"]) if (!(k in r)) e.push(`'${k}' is required`);
  for (const k of only(r, ["id", "plan_id", "date", "noticed", "carry_forward", "outside_control", "in_my_hands", "next_offline_step"])) e.push(`unknown field '${k}'`);
  if ("next_offline_step" in r && !(typeof r.next_offline_step === "string" && r.next_offline_step.trim().length >= 1 && r.next_offline_step.length <= 200))
    e.push("next_offline_step: required, 1-200 characters");
  for (const k of ["noticed", "carry_forward", "outside_control"]) if (k in r && !(typeof r[k] === "string" && r[k].length <= 2000)) e.push(`${k}: up to 2000 characters`);
  if ("in_my_hands" in r && !(typeof r.in_my_hands === "string" && r.in_my_hands.length <= 500)) e.push("in_my_hands: up to 500 characters");
  if ("id" in r && !/^[a-f0-9]{12}$/.test(r.id)) e.push("id: bad format");
  if ("plan_id" in r && !/^[a-f0-9]{12}$/.test(r.plan_id)) e.push("plan_id: bad format");
  if ("date" in r && !/^\d{4}-\d{2}-\d{2}$/.test(r.date)) e.push("date: YYYY-MM-DD");
  return e;
}

export function newId() {
  const b = new Uint8Array(6);
  globalThis.crypto.getRandomValues(b);
  return Array.from(b, (x) => x.toString(16).padStart(2, "0")).join("");
}
