// SPDX-License-Identifier: MIT
// Contributor: Grok (Grokbot). Pure logic for the web UI, shared with the Node tests.
// Mirrors s2r/invite.py and the JSON Schemas; tests check both sides agree.

export const STEP_WORDS = { in_person: "in person", phone_call: "a phone call" };
const DAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const OPTION = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$/;

function parseLocal(option) {
  const [d, t] = option.split("T");
  const [y, mo, da] = d.split("-").map(Number);
  const [h, mi] = t.split(":").map(Number);
  return new Date(Date.UTC(y, mo - 1, da, h, mi)); // treated as floating local time
}

export function humanTime(option) {
  const t = parseLocal(option);
  const h = t.getUTCHours(), m = String(t.getUTCMinutes()).padStart(2, "0");
  const h12 = h % 12 === 0 ? 12 : h % 12;
  return `${DAYS[t.getUTCDay()]} ${MONTHS[t.getUTCMonth()]} ${t.getUTCDate()}, ${h12}:${m} ${h < 12 ? "AM" : "PM"}`;
}

export function inviteText(plan) {
  const lines = [`Want to get together? ${plan.title}, ${STEP_WORDS[plan.offline_step]}.`];
  if (plan.place) lines.push(`Where: ${plan.place}`);
  if (plan.options.length === 1) {
    lines.push(`When: ${humanTime(plan.options[0])} (${plan.duration_minutes} min)`);
  } else {
    lines.push(`Any of these work? (${plan.duration_minutes} min)`);
    plan.options.forEach((o, i) => lines.push(`  ${i + 1}. ${humanTime(o)}`));
  }
  lines.push("Reply with what works for you.");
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

// iOS Messages expects sms:NUMBER&body=...; Android and RFC 5724 use sms:NUMBER?body=...
export function smsLink(digits, body, platform = "android") {
  if (platform !== "ios" && platform !== "android") throw new Error("platform must be ios or android");
  return `sms:${digits}${platform === "ios" ? "&" : "?"}body=${encodeURIComponent(body)}`;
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

export function planErrors(p) {
  const e = [];
  const keys = ["id", "title", "offline_step", "place", "options", "duration_minutes", "status", "created", "note"];
  for (const k of ["id", "title", "offline_step", "options", "duration_minutes", "status", "created"])
    if (!(k in p)) e.push(`'${k}' is required`);
  for (const k of only(p, keys)) e.push(`unknown field '${k}'`);
  if ("id" in p && !/^[a-f0-9]{12}$/.test(p.id)) e.push("id: bad format");
  if ("title" in p && !(typeof p.title === "string" && p.title.length >= 1 && p.title.length <= 120)) e.push("title: 1-120 characters");
  if ("offline_step" in p && !(p.offline_step in STEP_WORDS)) e.push("offline_step: in_person or phone_call");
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
  for (const k of only(r, ["id", "plan_id", "date", "noticed", "carry_forward", "next_offline_step"])) e.push(`unknown field '${k}'`);
  if ("next_offline_step" in r && !(typeof r.next_offline_step === "string" && r.next_offline_step.trim().length >= 1 && r.next_offline_step.length <= 200))
    e.push("next_offline_step: required, 1-200 characters");
  for (const k of ["noticed", "carry_forward"]) if (k in r && !(typeof r[k] === "string" && r[k].length <= 2000)) e.push(`${k}: up to 2000 characters`);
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
