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

export function humanTime(option, S, withYear = false) {
  const t = parseLocal(option);
  const h = t.getUTCHours(), m = String(t.getUTCMinutes()).padStart(2, "0");
  const h12 = h % 12 === 0 ? 12 : h % 12;
  const time = S["time.clock"] === "24h" ? `${h}:${m}` : `${h12}:${m} ${h < 12 ? S["time.am"] : S["time.pm"]}`;
  return fmt(S[withYear ? "time.pattern_year" : "time.pattern"], { wd: S["time.days"][t.getUTCDay()], mon: S["time.months"][t.getUTCMonth()],
    d: t.getUTCDate(), y: t.getUTCFullYear(), time });
}

// ---- time zones (beta 0.4) -----------------------------------------------------------------
// A plan keeps the IANA time zone it was made in (plan.tz), so the invite can say which zone its
// times are in and the calendar file means the same instant on every device. Mirrors s2r/invite.py.
export const APP_VERSION = "0.5.1";
export const ZONE = /^(?:UTC|[A-Za-z]+(?:\/[A-Za-z0-9_+-]+){1,2})$/;
const offsetFormats = new Map();
// UTC offset in minutes of zone `tz` at instant `ms`.
export function zoneOffset(tz, ms) {
  let f = offsetFormats.get(tz);
  if (!f) { f = new Intl.DateTimeFormat("en-US", { timeZone: tz, timeZoneName: "longOffset" }); offsetFormats.set(tz, f); }
  const name = f.formatToParts(new Date(ms)).find((x) => x.type === "timeZoneName").value; // "GMT-06:00", "GMT"
  const m = /GMT([+-])(\d{1,2})(?::?(\d{2}))?/.exec(name);
  return m ? (m[1] === "-" ? -1 : 1) * (Number(m[2]) * 60 + Number(m[3] || 0)) : 0;
}
export function validZone(tz) {
  if (typeof tz !== "string" || tz.length > 64 || !ZONE.test(tz)) return false;
  try { zoneOffset(tz, 0); return true; } catch { return false; }
}
// The plan's zone if this device knows it, otherwise this device's own zone (older plans have none).
export const safeZone = (tz) => (validZone(tz) ? tz : deviceZone());
export function deviceZone() {
  try { const z = Intl.DateTimeFormat().resolvedOptions().timeZone; return validZone(z) ? z : "UTC"; } catch { return "UTC"; }
}
// Wall-clock time in zone `tz` -> instant (ms). Like Python's zoneinfo with fold=0: a repeated hour
// takes the earlier offset, and a skipped hour is read with the offset from before the change.
export function zoneInstant(option, tz) {
  const wall = parseLocal(option).getTime();
  const before = zoneOffset(tz, wall - 86400000), after = zoneOffset(tz, wall + 86400000);
  const msB = wall - before * 60000, msA = wall - after * 60000;
  if (zoneOffset(tz, msB) === before) return msB;
  if (zoneOffset(tz, msA) === after) return msA;
  return msB;
}
export function offsetLabel(min) {
  if (!min) return "UTC";
  const a = Math.abs(min);
  return `UTC${min < 0 ? "-" : "+"}${Math.floor(a / 60)}${a % 60 ? ":" + String(a % 60).padStart(2, "0") : ""}`;
}
// "Chicago (UTC-6)"; offsets differ only when the options fall on both sides of a clock change.
export function zoneLabel(tz, options, S) {
  const offs = [...new Set(options.map((o) => offsetLabel(zoneOffset(tz, zoneInstant(o, tz)))))].join(" / ");
  return zoneCity(tz, S) ? fmt(S["time.zone"], { city: zoneCity(tz, S), offset: offs }) : offs;
}
// The city part of an IANA zone, in the language of S when the strings file names it
// ("city.New_York": "Nueva York"); otherwise the IANA name with spaces. Beta 0.5.
export function zoneCity(tz, S) {
  if (!tz.includes("/") || tz.startsWith("Etc/")) return "";
  const seg = tz.split("/").pop();
  return S[`city.${seg}`] || seg.replace(/_/g, " ");
}
// Characters as people count them for limits (code points, the same as JSON Schema and Python),
// so an emoji counts once, not twice. Beta 0.5.
export const clen = (s) => [...String(s)].length;
// The date a plan happened, for its keepsake: the latest time option already past, else the first. Beta 0.5.
export function happenedDate(plan, now = Date.now()) {
  const tz = safeZone(plan.tz);
  const past = plan.options.filter((o) => zoneInstant(o, tz) <= now).sort();
  return (past.length ? past[past.length - 1] : [...plan.options].sort()[0]).slice(0, 10);
}
// Two plans are the same shared plan when everything a share link carries (except names) matches.
// Used to notice a link that was already saved, without putting any id in the link. Beta 0.5.
export const planKey = (p) => JSON.stringify([p.title, p.offline_step, [...p.options].sort(), p.duration_minutes, p.tz || "", p.place || ""]);
// A name list with the same name twice, ignoring case and accents composition ("Ana", "ANA"). Beta 0.5.
export function hasDuplicateName(names) {
  const seen = new Set(names.map((n) => n.normalize("NFC").toLowerCase()));
  return seen.size !== names.length;
}

// "Ana", "Ana and Ben", "Ana, Ben and Cara" (separators from the strings file).
export function joinNames(names, S) {
  if (names.length <= 1) return names.join("");
  return names.slice(0, -1).join(S["list.sep"]) + S["list.and"] + names[names.length - 1];
}

// "Ana, Ben ,, Cara" -> ["Ana", "Ben", "Cara"]. Validation happens in planErrors.
export function parsePeople(text) {
  return String(text || "").split(/[,;\n]/).map((s) => s.trim().normalize("NFC")).filter(Boolean);
}

export function inviteText(plan, S, tz = safeZone(plan.tz)) {
  const people = plan.people || [];
  const group = people.length > 1;
  const one = plan.options.length === 1;
  const lines = [];
  // Beta 0.5: a plan that already happened gets a plain summary, not "Want to get together?".
  const done = plan.status === "happened";
  if (people.length && !done) lines.push(fmt(S["invite.hello"], { names: joinNames(people, S) }));
  const ask = done ? "invite.recap" : plan.offline_step === "phone_call" ? "invite.ask_call" : "invite.ask";
  lines.push(fmt(S[ask], { title: plan.title, step: S[`step.${plan.offline_step}`] }));
  if (done && people.length) lines.push(fmt(S["invite.recap_with"], { names: joinNames(people, S) }));
  if (plan.place) lines.push(fmt(S["invite.where"], { place: plan.place }));
  if (one) {
    lines.push(fmt(S["invite.when"], { time: humanTime(plan.options[0], S, true), minutes: plan.duration_minutes }));
  } else {
    lines.push(fmt(S[group ? "invite.any_group" : "invite.any"], { minutes: plan.duration_minutes }));
    plan.options.forEach((o, i) => lines.push(`  ${i + 1}. ${humanTime(o, S, true)}`));
  }
  lines.push(fmt(S["invite.zone"], { zone: zoneLabel(tz, plan.options, S) }));
  if (!done) lines.push(S[one ? (group ? "invite.reply_one_group" : "invite.reply_one") : (group ? "invite.reply_group" : "invite.reply")]);
  return lines.join("\n");
}

// RFC 5545 section 3.1: fold lines longer than 75 octets (CRLF + space), never splitting a character.
// Beta 0.5: never splitting an escape like "\," either (valid, but some calendar apps misread it).
export function fold(line) {
  const enc = new TextEncoder();
  const out = [];
  let cur = "";
  for (const ch of line.match(/\\.|[\s\S]/gu) || []) {
    const limit = out.length ? 74 : 75;
    if (enc.encode(cur + ch).length > limit) { out.push(cur); cur = ch; } else cur += ch;
  }
  out.push(cur);
  return out.join("\r\n ");
}

const icsEscape = (s) => s.replace(/\\/g, "\\\\").replace(/;/g, "\\;").replace(/,/g, "\\,").replace(/\n/g, "\\n");
const icsTime = (d) => d.toISOString().replace(/[-:]/g, "").slice(0, 15);
const pad = (n) => String(n).padStart(2, "0");
// Instant `ms` as wall-clock time at UTC offset `off` minutes: YYYYMMDDTHHMMSS.
function wallStamp(ms, off) {
  const d = new Date(ms + off * 60000);
  return `${d.getUTCFullYear()}${pad(d.getUTCMonth() + 1)}${pad(d.getUTCDate())}T${pad(d.getUTCHours())}${pad(d.getUTCMinutes())}${pad(d.getUTCSeconds())}`;
}
const icsOffset = (m) => `${m < 0 ? "-" : "+"}${pad(Math.floor(Math.abs(m) / 60))}${pad(Math.abs(m) % 60)}`;

// Clock changes in zone `tz` during `year`, to the minute: [{ at (ms), from, to (offset minutes) }].
export function zoneTransitions(tz, year) {
  const out = [], day = 86400000, end = Date.UTC(year + 1, 0, 1);
  let prev = zoneOffset(tz, Date.UTC(year, 0, 1));
  for (let t = Date.UTC(year, 0, 1); t < end; t += day) {
    const next = Math.min(t + day, end), o = zoneOffset(tz, next);
    if (o === prev) continue;
    let lo = t, hi = next;
    while (hi - lo > 60000) { const mid = lo + Math.floor((hi - lo) / 120000) * 60000; if (zoneOffset(tz, mid) === prev) lo = mid; else hi = mid; }
    out.push({ at: hi, from: prev, to: o });
    prev = o;
  }
  return out;
}

// A yearly rule for one clock change, from its local (wall-clock) start: month, weekday and which
// one in the month ("2SU" = second Sunday, "-1SU" = last Sunday). Beta 0.5.1.
const WD = ["SU", "MO", "TU", "WE", "TH", "FR", "SA"];
function ruleOf(stamp) {
  const y = +stamp.slice(0, 4), m = +stamp.slice(4, 6), d = +stamp.slice(6, 8);
  const dim = new Date(Date.UTC(y, m, 0)).getUTCDate(), wd = new Date(Date.UTC(y, m - 1, d)).getUTCDay();
  return { month: m, day: `${d > dim - 7 ? -1 : Math.ceil(d / 7)}${WD[wd]}`, time: stamp.slice(9) };
}
// The local date in `year` that a rule names, as YYYYMMDD.
function ruleDate(rule, year) {
  const n = parseInt(rule.day, 10), wd = WD.indexOf(rule.day.slice(-2)), m = rule.month;
  const dim = new Date(Date.UTC(year, m, 0)).getUTCDate();
  let d;
  if (n > 0) { const first = new Date(Date.UTC(year, m - 1, 1)).getUTCDay(); d = 1 + ((wd - first + 7) % 7) + (n - 1) * 7; }
  else { const last = new Date(Date.UTC(year, m - 1, dim)).getUTCDay(); d = dim - ((last - wd + 7) % 7); }
  return `${year}${pad(m)}${pad(d)}`;
}
// RFC 5545 VTIMEZONE. Beta 0.5.1: when the zone's clock changes follow the same yearly rule (checked
// against the real changes from the year before the event to five years after), each change is one
// observance with an RRULE, starting the year before, so a calendar app gets every year right. If the
// changes do not follow one rule, it falls back to the actual changes from the year before the event to
// the year after. A zone with no changes gets one fixed observance.
export function vtimezone(tz, year) {
  const years = [year - 1, year, year + 1, year + 2, year + 3, year + 4, year + 5], all = years.map((y) => zoneTransitions(tz, y));
  const lines = ["BEGIN:VTIMEZONE", `TZID:${tz}`];
  const kind = (x) => (x.to > x.from ? "DAYLIGHT" : "STANDARD");
  const block = (x, extra = []) => [`BEGIN:${kind(x)}`, `DTSTART:${wallStamp(x.at, x.from)}`, ...extra,
    `TZOFFSETFROM:${icsOffset(x.from)}`, `TZOFFSETTO:${icsOffset(x.to)}`, `END:${kind(x)}`];
  if (all.every((tr) => tr.length === 0)) {
    const o = zoneOffset(tz, Date.UTC(year, 0, 1));
    lines.push("BEGIN:STANDARD", "DTSTART:19700101T000000", `TZOFFSETFROM:${icsOffset(o)}`, `TZOFFSETTO:${icsOffset(o)}`, "END:STANDARD", "END:VTIMEZONE");
    return lines;
  }
  const base = all[0], rules = base.map((x) => ruleOf(wallStamp(x.at, x.from)));
  const same = base.length > 0 && all.every((tr, i) => tr.length === base.length && tr.every((x, j) => {
    const r = rules[j];
    return x.from === base[j].from && x.to === base[j].to && wallStamp(x.at, x.from) === `${ruleDate(r, years[i])}T${r.time}`;
  }));
  if (same) {
    base.forEach((x, j) => lines.push(...block(x, [`RRULE:FREQ=YEARLY;BYMONTH=${rules[j].month};BYDAY=${rules[j].day}`])));
  } else {
    const first = zoneOffset(tz, Date.UTC(year - 1, 0, 1)), tr = [...all[0], ...all[1], ...all[2]];
    const k0 = tr.length && tr[0].to < tr[0].from ? "DAYLIGHT" : "STANDARD";
    lines.push(`BEGIN:${k0}`, "DTSTART:19700101T000000", `TZOFFSETFROM:${icsOffset(first)}`, `TZOFFSETTO:${icsOffset(first)}`, `END:${k0}`);
    for (const x of tr) lines.push(...block(x));
  }
  lines.push("END:VTIMEZONE");
  return lines;
}

// One calendar file per time option (beta 0.4). Times carry the plan's own time zone (TZID plus a
// VTIMEZONE), so every calendar app reads the same instant; DESCRIPTION holds the invite text.
export function ics(plan, optionIndex = 0, now = new Date(), { tz = safeZone(plan.tz), description = "" } = {}) {
  const option = plan.options[optionIndex];
  const start = zoneInstant(option, tz);
  const end = start + plan.duration_minutes * 60000;
  const lines = ["BEGIN:VCALENDAR", "VERSION:2.0", `PRODID:-//human-first-ai//screen-to-room ${APP_VERSION.split(".").slice(0, 2).join(".")}//EN`,
    "CALSCALE:GREGORIAN", ...vtimezone(tz, Number(option.slice(0, 4))),
    "BEGIN:VEVENT", `UID:${plan.id}-${optionIndex}@screen-to-room.invalid`,
    `DTSTAMP:${icsTime(now)}Z`, `DTSTART;TZID=${tz}:${wallStamp(start, zoneOffset(tz, start))}`,
    `DTEND;TZID=${tz}:${wallStamp(end, zoneOffset(tz, end))}`, `SUMMARY:${icsEscape(plan.title)}`];
  if (plan.place) lines.push(`LOCATION:${icsEscape(plan.place)}`);
  if (description) lines.push(`DESCRIPTION:${icsEscape(description)}`);
  lines.push("END:VEVENT", "END:VCALENDAR");
  return lines.map(fold).join("\r\n") + "\r\n";
}

// A file name from a title: accents folded to plain letters ("Café" -> "cafe"), "plan" if nothing is left.
export function fileSlug(title) {
  const s = String(title || "").normalize("NFKD").replace(/[\u0300-\u036f]/g, "").toLowerCase()
    .replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "").slice(0, 60).replace(/-+$/, "");
  return s || "plan";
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
  const keys = ["id", "title", "offline_step", "place", "people", "options", "duration_minutes", "status", "created", "note", "tz"];
  for (const k of ["id", "title", "offline_step", "options", "duration_minutes", "status", "created"])
    if (!(k in p)) e.push(`'${k}' is required`);
  for (const k of only(p, keys)) e.push(`unknown field '${k}'`);
  if ("id" in p && !/^[a-f0-9]{12}$/.test(p.id)) e.push("id: bad format");
  if ("title" in p && !(typeof p.title === "string" && clen(p.title) >= 1 && clen(p.title) <= 120)) e.push("title: 1-120 characters");
  if ("offline_step" in p && !KINDS.includes(p.offline_step)) e.push("offline_step: in_person or phone_call");
  if ("people" in p && !(Array.isArray(p.people) && p.people.length >= 1 && p.people.length <= MAX_PEOPLE
      && p.people.every(personOk) && new Set(p.people).size === p.people.length))
    e.push(`people: 1-${MAX_PEOPLE} different first names or nicknames`);
  if ("place" in p && !(typeof p.place === "string" && clen(p.place) <= 120)) e.push("place: up to 120 characters");
  if ("options" in p && !(Array.isArray(p.options) && p.options.length >= 1 && p.options.length <= 3 && p.options.every((o) => typeof o === "string" && OPTION.test(o))))
    e.push("options: 1-3 times as YYYY-MM-DDTHH:MM");
  if ("duration_minutes" in p && !(isInt(p.duration_minutes) && p.duration_minutes >= 15 && p.duration_minutes <= 480)) e.push("duration_minutes: 15-480");
  if ("status" in p && !["planned", "happened", "not_this_time"].includes(p.status)) e.push("status: unknown");
  if ("created" in p && !/^\d{4}-\d{2}-\d{2}$/.test(p.created)) e.push("created: YYYY-MM-DD");
  if ("note" in p && !(typeof p.note === "string" && clen(p.note) <= 1000)) e.push("note: up to 1000 characters");
  if ("tz" in p && !(typeof p.tz === "string" && p.tz.length <= 64 && ZONE.test(p.tz))) e.push("tz: an IANA time zone name");
  return e;
}

// Beta 0.4: one specific message per form field, as [string key, values], so the form can mark the
// field (aria-invalid), link the message to it (aria-describedby) and move focus to the first one.
export function planFieldErrors(p) {
  const e = {};
  if (!p.title) e.title = ["err.title_empty", {}];
  else if (clen(p.title) > 120) e.title = ["err.title_long", { count: clen(p.title), max: 120 }];
  if (!p.options || !p.options.length) e.options = ["err.when_missing", {}];
  if (!(isInt(p.duration_minutes) && p.duration_minutes >= 15 && p.duration_minutes <= 480)) e.duration_minutes = ["err.minutes", {}];
  if (p.place && clen(p.place) > 120) e.place = ["err.place", {}];
  const ppl = p.people || [];
  if (ppl.length > MAX_PEOPLE) e.people = ["err.people_many", {}];
  else if (ppl.some((n) => n.includes("@"))) e.people = ["err.people_email", {}];
  else if (ppl.some((n) => /[0-9]{3}/.test(n))) e.people = ["err.people_number", {}];
  else if (ppl.some((n) => [...n].length > 40)) e.people = ["err.people_long", {}];
  else if (hasDuplicateName(ppl)) e.people = ["err.people_dup", {}];
  else if (!ppl.every(personOk)) e.people = ["err.people_other", {}];
  return e;
}

export function reflectionErrors(r) {
  const e = [];
  for (const k of ["id", "plan_id", "date", "noticed", "next_offline_step"]) if (!(k in r)) e.push(`'${k}' is required`);
  for (const k of only(r, ["id", "plan_id", "date", "noticed", "carry_forward", "outside_control", "in_my_hands", "next_offline_step"])) e.push(`unknown field '${k}'`);
  if ("next_offline_step" in r && !(typeof r.next_offline_step === "string" && r.next_offline_step.trim().length >= 1 && clen(r.next_offline_step) <= 200))
    e.push("next_offline_step: required, 1-200 characters");
  for (const k of ["noticed", "carry_forward", "outside_control"]) if (k in r && !(typeof r[k] === "string" && clen(r[k]) <= 2000)) e.push(`${k}: up to 2000 characters`);
  if ("in_my_hands" in r && !(typeof r.in_my_hands === "string" && clen(r.in_my_hands) <= 500)) e.push("in_my_hands: up to 500 characters");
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
