// SPDX-License-Identifier: MIT
// Contributor: Grok (Grokbot). Web UI for Screen-to-Room. localStorage only.
// Beta 0.2: the store can be passphrase-encrypted (vault.mjs). The decrypted data lives only in
// memory (`state`); every save re-encrypts it with a fresh IV while the lock is on.
// Beta 0.3: every visible string comes from i18n/<lang>.json (no hard-coded UI text), and a plan
// can name up to 6 people; a group text hand-off takes up to 6 numbers, then purges them.
// Beta 0.4: time zone and year in invites, one calendar file per option, undo, per-field errors,
// focus and announcements after every change, an encrypted backup file, share-a-plan links, and
// woven-thread keepsakes with optional co-signing. Still no network calls: links carry their data
// in the fragment (after "#"), which browsers never send to a server.
// Beta 0.5: fixes from beta round 2. A link stays in the address bar until the person decides (so a
// reload or the lock screen does not lose it); a plan already saved is recognised; keepsakes carry the
// plan's date; each keepsake gets its own signing key; links can be locked with a passphrase; a damaged
// backup is told apart from a wrong passphrase; backup screens show no counts; a "new version" notice.
import { inviteText, ics, humanTime, TransientGroup, manifestErrors, planErrors, planFieldErrors, reflectionErrors, newId,
  detectPlatform, parsePeople, joinNames, fileSlug, safeZone, deviceZone, zoneInstant, zoneOffset, zoneLabel,
  clen, happenedDate, planKey } from "./core.mjs";
import * as vault from "./vault.mjs";
import { pickLanguage, loadStrings, fmt } from "./i18n.mjs";
import { planToFragment, fragmentToPlan, backupData, backupFileName, checkBackup, backupPreview, mergeById,
  lockFragment, unlockFragment } from "./share.mjs";
import { keepsakeErrors, keepsakeFor, weave, newKeepsakeKey, signKeepsake, verifySig, askFragment, fragmentToAsk,
  replyFragment, fragmentToReply } from "./keepsake.mjs";

const KEY = "s2r.v1";
const LANG_KEY = "s2r.lang";
const CLOCK_KEY = "s2r.clock"; // "auto" | "12h" | "24h": a display preference, kept when everything else is erased
const $ = (s) => document.querySelector(s);
let S = null; // active strings
const t = (key, vars) => fmt(S[key] ?? key, vars);
// Values given as arrays are lists of string keys, translated and joined at render time.
const resolve = (vars = {}) => Object.fromEntries(Object.entries(vars).map(([k, v]) => [k, Array.isArray(v) ? v.map((x) => t(x)).join(S["list.sep"]) : v]));

let current = null; // id of the plan shown in the invite / reflect panels
let state = empty(); // decrypted store, in memory only
let vkey = null;     // derived key while the passphrase lock is on and unlocked
let saving = Promise.resolve();
let pending = null;  // what an opened link would add, until the person confirms or dismisses it
let openKeepsakeId = null;
let restoreData = null; // a decrypted backup waiting for "merge" or "replace"

function sample() {
  return [
    { id: "a1b2c3d4e5f6", title: t("sample.coffee"), offline_step: "in_person", place: t("sample.park"),
      options: ["2026-12-12T09:30", "2026-12-13T10:00"], duration_minutes: 60, status: "planned", created: "2026-12-07" },
    { id: "0f9e8d7c6b5a", title: t("sample.call"), offline_step: "phone_call", options: ["2026-12-09T19:00"],
      duration_minutes: 30, status: "happened", created: "2026-12-05" },
  ];
}
const LINK_RE = /^(p1|s1|k1|k2)\./;

function empty() { return { version: 1, plans: [], reflections: [], keepsakes: [] }; }
// Signing keys (web only) are kept inside the store, so the passphrase lock encrypts them, and they
// never go into a backup file. Beta 0.5: one key per keepsake in `keys` ({keepsake id: key}), so two
// keepsakes cannot be linked by a shared public key. `device` (beta 0.4) is kept only to recognise
// signatures made with it; it never signs anything new.
const deviceOk = (x) => !!x && typeof x.pub === "string" && x.pub.length === 87 && !!x.jwk && typeof x.jwk.d === "string";
function myPubs(d) {
  const pubs = new Set(Object.values(d.keys || {}).map((k) => k.pub));
  if (d.device) pubs.add(d.device.pub);
  return pubs;
}
async function keyFor(d, id) {
  d.keys = d.keys || {};
  if (!d.keys[id]) d.keys[id] = await newKeepsakeKey();
  return d.keys[id];
}
function clean(d) {
  if (d && d.version === 1 && Array.isArray(d.plans) && Array.isArray(d.reflections)) {
    const out = { version: 1, plans: d.plans.filter((p) => planErrors(p).length === 0),
      reflections: d.reflections.filter((r) => reflectionErrors(r).length === 0),
      keepsakes: (Array.isArray(d.keepsakes) ? d.keepsakes : []).filter((k) => keepsakeErrors(k).length === 0) };
    if (deviceOk(d.device)) out.device = d.device;
    if (d.keys && typeof d.keys === "object" && !Array.isArray(d.keys)) {
      const keys = Object.entries(d.keys).filter(([id, k]) => /^[0-9a-f]{12}$/.test(id) && deviceOk(k));
      if (keys.length) out.keys = Object.fromEntries(keys);
    }
    return out;
  }
  return empty();
}
function readRaw() { try { return JSON.parse(localStorage.getItem(KEY) || "null"); } catch { return null; } }
const load = () => state;
// Writes are queued so they land in order; each one writes the latest state.
function save() {
  saving = saving.then(async () => {
    localStorage.setItem(KEY, JSON.stringify(vkey ? await vault.seal(state, vkey) : state));
  }).catch((e) => { say("#protect-status", "protect.save_failed", { error: e.message }); });
  return saving;
}
window.__saved = () => saving; // lets tests wait for the last write
const today = () => new Date().toLocaleDateString("en-CA"); // ISO date for the record
const motion = () => (matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth");
function showPanel(sel) {
  const panel = $(sel);
  panel.hidden = false;
  panel.scrollIntoView({ behavior: motion() });
  panel.querySelector("h2").focus({ preventScroll: true });
}
const linkBase = () => location.origin + location.pathname;
function humanDate(iso) {
  const [y, m, d] = iso.split("-").map(Number);
  return t("date.pattern", { y, mon: S["time.months"][m - 1], d });
}
function download(name, text, type) {
  const url = URL.createObjectURL(new Blob([text], { type }));
  const a = document.createElement("a");
  a.href = url; a.download = name;
  document.body.append(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
async function copyField(sel, statusSel, okKey) {
  try { await navigator.clipboard.writeText($(sel).value); say(statusSel, okKey); }
  catch { $(sel).select(); say(statusSel, "invite.copy_manual"); }
}

// ---- strings ------------------------------------------------------------------------------
// A message element remembers its key, so switching language re-renders it.
function say(sel, key, vars) {
  const el = typeof sel === "string" ? $(sel) : sel;
  if (!key) { delete el.dataset.msg; delete el.dataset.vars; el.textContent = ""; return; }
  el.dataset.msg = key; el.dataset.vars = JSON.stringify(vars || {});
  el.textContent = t(key, resolve(vars));
}
function applyStrings() {
  document.documentElement.lang = S._meta.language;
  for (const el of document.querySelectorAll("[data-i18n]")) el.textContent = t(el.dataset.i18n);
  for (const el of document.querySelectorAll("[data-i18n-placeholder]")) el.placeholder = t(el.dataset.i18nPlaceholder);
  for (const el of document.querySelectorAll("[data-i18n-aria-label]")) el.setAttribute("aria-label", t(el.dataset.i18nAriaLabel));
  for (const el of document.querySelectorAll("[data-msg]")) el.textContent = t(el.dataset.msg, resolve(JSON.parse(el.dataset.vars || "{}")));
  $("#lang-select").value = S._meta.language;
  $('link[rel="manifest"]').setAttribute("href", S._meta.language === "es" ? "manifest.es.webmanifest" : "manifest.webmanifest");
  $("#clock-select").value = clockPref();
  for (const t2 of document.querySelectorAll(".pass-toggle")) t2.textContent = t("pass.show");
  updatePreviews();
}
// 12- or 24-hour times: the person's choice, or (Automatic) what this device's locale uses.
function clockPref() { const v = localStorage.getItem(CLOCK_KEY); return ["12h", "24h"].includes(v) ? v : "auto"; }
function applyClock() {
  const pref = clockPref();
  if (pref !== "auto") { S["time.clock"] = pref; return; }
  // The app's language with this device's region: Spanish in the US is 12-hour, Spanish in Spain 24-hour.
  const region = (/^[a-z]{2,3}[-_]([A-Z]{2}|\d{3})\b/.exec(navigator.language || "") || [])[1];
  if (!region) return; // no region: keep the language's default
  try {
    const hc = new Intl.DateTimeFormat(`${S._meta.language}-${region}`, { hour: "numeric" }).resolvedOptions().hourCycle;
    if (hc) S["time.clock"] = hc === "h11" || hc === "h12" ? "12h" : "24h";
  } catch { /* keep the language's default */ }
}
async function getStrings(lang) { S = await loadStrings(lang); applyClock(); }
async function setLanguage(lang) {
  await getStrings(lang);
  applyStrings();
  render();
  if (current && !$("#invite-panel").hidden) fillInvite(load().plans.find((x) => x.id === current));
  if (openKeepsakeId && !$("#keepsake-panel").hidden) fillKeepsake(openKeepsakeId);
  if (pending && !$("#link-panel").hidden) renderLink();
}
$("#lang-select").addEventListener("change", async (ev) => {
  localStorage.setItem(LANG_KEY, ev.target.value); // a preference, not personal data; kept when everything else is erased
  await setLanguage(ev.target.value);
});
$("#clock-select").addEventListener("change", async (ev) => {
  localStorage.setItem(CLOCK_KEY, ev.target.value);
  await setLanguage(S._meta.language);
});

// ---- per-field errors (beta 0.4) ------------------------------------------------------------
// The message sits right under its field and is linked to it with aria-describedby (in the HTML).
function fieldError(input, errSel, key, vars) {
  if (key) { input.setAttribute("aria-invalid", "true"); say(errSel, key, vars); }
  else { input.removeAttribute("aria-invalid"); say(errSel, null); }
}

// ---- plans --------------------------------------------------------------------------------
function render() {
  const d = load();
  const list = $("#plans");
  list.replaceChildren();
  if (!d.plans.length) {
    const li = document.createElement("li"); li.className = "hint"; li.textContent = t("plans.empty"); list.append(li);
  }
  const reflected = new Set(d.reflections.map((r) => r.plan_id));
  for (const p of d.plans) {
    const li = document.createElement("li");
    li.dataset.id = p.id;
    // The title is a heading: screen-reader users can jump between plans, and focus can land on it.
    const title = document.createElement("h3"); title.className = "title"; title.id = `plan-${p.id}`; title.tabIndex = -1; title.textContent = p.title;
    const m = document.createElement("div"); m.className = "meta";
    const parts = [t(`status.${p.status}`), t(`step.${p.offline_step}`), p.options.map((o) => humanTime(o, S)).join(" / ")];
    if (p.place) parts.push(p.place);
    if (p.people) parts.push(t("plans.with", { names: joinNames(p.people, S) }));
    if (reflected.has(p.id)) parts.push(t("plans.reflected"));
    m.textContent = parts.join(" · ");
    const row = document.createElement("div"); row.className = "row";
    // Every button says which plan it is for ("Invite: Coffee and a walk"), starting with its visible label.
    const btn = (key, fn, cls) => {
      const b = document.createElement("button"); b.type = "button"; b.textContent = t(key);
      b.setAttribute("aria-label", t("btn.named", { action: t(key), title: p.title }));
      if (cls) b.className = cls; b.addEventListener("click", fn); row.append(b);
    };
    btn("btn.invite", () => openInvite(p.id));
    if (p.status === "planned") {
      btn("btn.happened", () => setStatus(p.id, "happened"), "secondary");
      btn("btn.not_this_time", () => setStatus(p.id, "not_this_time"), "secondary");
    }
    if (p.status === "happened") btn("btn.reflect", () => openReflect(p.id), "secondary");
    if (p.status !== "planned") btn("btn.back", () => setStatus(p.id, "planned"), "secondary");
    btn("btn.delete", () => deletePlan(p.id), "secondary");
    li.append(title, m, row);
    list.append(li);
  }
  renderLoom();
}

// Beta 0.5: delete one plan (for example a duplicate), with "Undo delete" until the next change.
let lastDeleted = null; // { plan, index, reflections, keepsakes }
function deletePlan(id) {
  const d = load();
  const index = d.plans.findIndex((x) => x.id === id);
  if (index < 0) return;
  const plan = d.plans[index];
  lastDeleted = { plan, index, reflections: d.reflections.filter((r) => r.plan_id === id), keepsakes: d.keepsakes.filter((k) => k.plan_id === id) };
  d.plans.splice(index, 1);
  d.reflections = d.reflections.filter((r) => r.plan_id !== id);
  d.keepsakes = d.keepsakes.filter((k) => k.plan_id !== id);
  if (current === id) { current = null; $("#invite-panel").hidden = true; $("#reflect-panel").hidden = true; stopTimer(null); }
  if (openKeepsakeId && !d.keepsakes.some((k) => k.id === openKeepsakeId)) { $("#keepsake-panel").hidden = true; openKeepsakeId = null; }
  save(); render();
  say("#plans-status", "status.deleted", { title: plan.title });
  $("#undo-delete").hidden = false;
  $("#undo-delete").focus();
}
$("#undo-delete").addEventListener("click", () => {
  if (!lastDeleted) return;
  const d = load(), { plan, index, reflections, keepsakes } = lastDeleted;
  lastDeleted = null; $("#undo-delete").hidden = true;
  if (!d.plans.some((x) => x.id === plan.id)) {
    d.plans.splice(Math.min(index, d.plans.length), 0, plan);
    d.reflections.push(...reflections); d.keepsakes.push(...keepsakes);
  }
  save(); render();
  say("#plans-status", "status.restored", { title: plan.title });
  focusPlan(plan.id);
});
function clearUndo() { lastDeleted = null; $("#undo-delete").hidden = true; }

function focusPlan(id) {
  const h = document.getElementById(`plan-${id}`);
  if (h) h.focus();
}

// "It happened", "Not this time", and the undo ("Back to planned"). Every change is announced, and
// focus goes to the plan it changed (or to the reflection form, which "It happened" opens).
function setStatus(id, status) {
  const d = load();
  const p = d.plans.find((x) => x.id === id);
  const ks = d.keepsakes.find((k) => k.plan_id === id);
  if (status === "happened" && p.options.every((o) => zoneInstant(o, safeZone(p.tz)) > Date.now()) && !window.confirm(t("status.future_confirm"))) return;
  if (status === "planned" && ks && (ks.note || ks.sigs) && !window.confirm(t("status.keepsake_confirm"))) return;
  p.status = status; clearUndo();
  // The keepsake carries the plan's date (the latest option already past), not the day it was marked.
  if (status === "happened" && !ks) d.keepsakes.push(keepsakeFor(p, newId(), happenedDate(p)));
  if (status === "planned") {
    d.keepsakes = d.keepsakes.filter((k) => k.plan_id !== id);
    if (ks && openKeepsakeId === ks.id) { $("#keepsake-panel").hidden = true; openKeepsakeId = null; }
  }
  save(); render();
  say("#plans-status", `status.now_${status}`, { title: p.title });
  if (status === "happened") openReflect(id);
  else focusPlan(id);
}

function fillInvite(p) {
  const box = $("#invite-text");
  box.value = inviteText(p, S);
  growInvite();
  const row = $("#ics-row");
  for (const b of row.querySelectorAll("button.ics")) b.remove();
  p.options.forEach((o, i) => {
    const b = document.createElement("button");
    b.type = "button"; b.className = "ics"; b.id = i ? `download-ics-${i + 1}` : "download-ics";
    b.textContent = p.options.length > 1 ? t("invite.ics_option", { n: i + 1, time: humanTime(o, S) }) : t("invite.ics");
    b.addEventListener("click", () => downloadIcs(p.id, i));
    row.append(b);
  });
  $("#ics-hint").hidden = p.options.length < 2;
}
// The invite box grows to fit its text, so nothing is hidden behind a scroll bar.
function growInvite() {
  const box = $("#invite-text");
  if (box.offsetParent === null) return;
  box.style.height = "auto";
  box.style.height = `${box.scrollHeight + 2}px`;
}
window.addEventListener("resize", growInvite);

function openInvite(id) {
  const p = load().plans.find((x) => x.id === id);
  current = id;
  say("#sms-status", null);
  $("#share-out").hidden = true; $("#share-names").checked = false; say("#share-status", null);
  $("#share-lock").checked = false; $("#share-lock-fields").hidden = true; $("#share-pass").value = "";
  fieldError($("#share-pass"), "#err-share-pass", null);
  showPanel("#invite-panel");
  fillInvite(p);
}

function openReflect(id) {
  current = id;
  $("#reflect-form").reset();
  fieldError($("#reflect-form").elements.next, "#reflect-error", null);
  stopTimer(null);
  showPanel("#reflect-panel");
}

function downloadIcs(id, i) {
  const p = load().plans.find((x) => x.id === id);
  const name = `${fileSlug(p.title)}${p.options.length > 1 ? `-${t("file.option", { n: i + 1 })}` : ""}.ics`;
  // Each file describes only its own time option.
  download(name, ics(p, i, new Date(), { description: inviteText({ ...p, options: [p.options[i]] }, S) }), "text/calendar");
}

// ---- optional writing timer: off until started, can pause, nothing about it is stored ---------
// The display is role="timer" with aria-live="off"; spoken updates come only at start, pause,
// resume, 5 minutes left, 1 minute left and the end, never every second.
let timer = null; // { end, id, total, said, paused, left }
const mmss = (s) => `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
function timerShow(mode) { // "idle" | "running" | "paused"
  $("#timer-10").hidden = mode !== "idle"; $("#timer-20").hidden = mode !== "idle";
  $("#timer-pause").hidden = mode !== "running"; $("#timer-resume").hidden = mode !== "paused";
  $("#timer-stop").hidden = mode === "idle";
}
const remaining = () => (timer.paused ? timer.left : Math.max(0, timer.end - Date.now()));
function timerTick() {
  const left = Math.ceil(remaining() / 1000);
  say("#timer-display", "timer.left", { time: mmss(left) });
  for (const [at, key] of [[300, "timer.five_left"], [60, "timer.one_left"]])
    if (left <= at && left > 0 && timer.total > at && !timer.said.has(key)) { timer.said.add(key); say("#timer-status", key); }
  if (left === 0) stopTimer("timer.done");
}
function startTimer(minutes) {
  stopTimer(null);
  timer = { end: Date.now() + minutes * 60000, id: setInterval(() => timerTick(), 1000), total: minutes * 60, said: new Set(), paused: false };
  timerShow("running");
  say("#timer-status", "timer.started", { minutes });
  timerTick();
  $("#timer-pause").focus(); // the next likely action; Stop sits after it
}
function pauseTimer() {
  if (!timer || timer.paused) return;
  timer.left = remaining(); timer.paused = true; clearInterval(timer.id);
  timerShow("paused");
  say("#timer-status", "timer.paused", { time: mmss(Math.ceil(timer.left / 1000)) });
  $("#timer-resume").focus();
}
function resumeTimer() {
  if (!timer || !timer.paused) return;
  timer.end = Date.now() + timer.left; timer.paused = false; timer.id = setInterval(() => timerTick(), 1000);
  timerShow("running");
  say("#timer-status", "timer.resumed");
  $("#timer-pause").focus();
}
function stopTimer(key) {
  const wasRunning = !!timer;
  // Was focus on a timer button that is about to disappear?
  const onTimer = ["timer-pause", "timer-resume", "timer-stop"].includes(document.activeElement && document.activeElement.id);
  if (timer) { clearInterval(timer.id); timer = null; }
  timerShow("idle");
  if (key === "timer.done") say("#timer-display", "timer.left", { time: mmss(0) }); // it ends at 0:00 instead of vanishing
  else say("#timer-display", null);
  say("#timer-status", key);
  // Focus moves only off a timer button that vanished; someone writing in a field keeps their place.
  if (wasRunning && (key === "timer.stopped" || onTimer)) $("#timer-10").focus({ preventScroll: true });
}
$("#timer-10").addEventListener("click", () => startTimer(10));
$("#timer-20").addEventListener("click", () => startTimer(20));
$("#timer-pause").addEventListener("click", pauseTimer);
$("#timer-resume").addEventListener("click", resumeTimer);
$("#timer-stop").addEventListener("click", () => stopTimer("timer.stopped"));

// ---- the plan form ----------------------------------------------------------------------------
const FIELDS = { title: ["title", "#err-title"], options: ["when1", "#err-when1"], duration_minutes: ["minutes", "#err-minutes"],
  place: ["place", "#err-place"], people: ["people", "#err-people"] };
const ALL_FIELDS = [["title", "#err-title"], ["when1", "#err-when1"], ["when2", "#err-when2"], ["when3", "#err-when3"],
  ["minutes", "#err-minutes"], ["place", "#err-place"], ["people", "#err-people"]];
const TITLE_MAX = 120;
// A title is never cut off silently: a counter appears near the limit, and a warning once it is over.
let titleOver = false;
function titleCount() {
  const n = clen($("#plan-form").elements.title.value); // emoji count as one character
  say("#title-count", n > TITLE_MAX ? "plan.title_over" : n >= TITLE_MAX - 20 ? "plan.title_count" : null, { count: n, max: TITLE_MAX });
  $("#title-count").classList.toggle("over", n > TITLE_MAX);
  if (n > TITLE_MAX && !titleOver) say("#plan-error", "plan.title_over", { count: n, max: TITLE_MAX });
  if (n <= TITLE_MAX && titleOver && $("#plan-error").dataset.msg === "plan.title_over") say("#plan-error", null);
  titleOver = n > TITLE_MAX;
}
$("#plan-form").elements.title.addEventListener("input", titleCount);
// Under each date and time field, the chosen time written out in the app's language and clock.
function updatePreviews() {
  for (const k of ["when1", "when2", "when3"]) {
    const v = $("#plan-form").elements[k].value;
    $(`#${k}-preview`).textContent = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}/.test(v) ? humanTime(v.slice(0, 16), S, true) : "";
  }
}
for (const k of ["when1", "when2", "when3"]) $("#plan-form").elements[k].addEventListener("input", updatePreviews);

$("#plan-form").addEventListener("submit", (ev) => {
  ev.preventDefault();
  const form = ev.target, els = form.elements;
  const f = new FormData(form);
  for (const [name, sel] of ALL_FIELDS) fieldError(els[name], sel, null);
  const plan = {
    id: newId(), title: String(f.get("title") || "").trim(), offline_step: f.get("kind"),
    options: ["when1", "when2", "when3"].map((k) => String(f.get(k) || "")).filter(Boolean).map((v) => v.slice(0, 16)),
    duration_minutes: Number(f.get("minutes")), status: "planned", created: today(), tz: deviceZone(),
  };
  const place = String(f.get("place") || "").trim();
  if (place) plan.place = place;
  const people = parsePeople(f.get("people"));
  if (people.length) plan.people = people;
  const bad = [];
  // A half-typed date reads as empty; say that it is incomplete rather than missing.
  for (const k of ["when1", "when2", "when3"]) if (els[k].validity.badInput) { fieldError(els[k], `#err-${k}`, "err.when_incomplete"); bad.push(els[k]); }
  for (const [field, [key, vars]] of Object.entries(planFieldErrors(plan))) {
    const [name, sel] = FIELDS[field];
    if (bad.includes(els[name])) continue;
    fieldError(els[name], sel, key, vars); bad.push(els[name]);
  }
  if (!bad.length && planErrors(plan).length) { say("#plan-error", "err.other"); return; }
  if (bad.length) {
    const order = Array.from(els);
    bad.sort((a, b) => order.indexOf(a) - order.indexOf(b));
    say("#plan-error", "plan.fix");
    bad[0].focus();
    return;
  }
  say("#plan-error", null);
  const d = load();
  if (!d.plans.length) requestPersist();
  d.plans.push(plan); save(); clearUndo();
  form.reset(); titleCount(); updatePreviews(); render(); openInvite(plan.id);
});

$("#copy-invite").addEventListener("click", () => copyField("#invite-text", "#sms-status", "invite.copied"));

$("#sms-form").addEventListener("submit", (ev) => {
  ev.preventDefault();
  const input = ev.target.elements.phone;
  let group;
  try { group = TransientGroup.parse(input.value); }
  catch (e) { say("#sms-status", ["none", "too_many"].includes(e.code) ? `sms.${e.code}` : "sms.bad_number"); return; }
  finally { input.value = ""; } // the field is cleared whatever happens
  const link = group.handOff($("#invite-text").value, detectPlatform(navigator.userAgent, navigator.maxTouchPoints));
  if (group.purged) say("#sms-status", group.size > 1 ? "sms.opening_group" : "sms.opening", { count: group.size });
  // On a computer there is often no messages app: copy the invite as well, and say so.
  if (isDesktop()) {
    navigator.clipboard.writeText($("#invite-text").value).then(() => say("#sms-status", "sms.desktop"),
      () => say("#sms-status", "sms.desktop_manual"));
  }
  window.__lastHandOff = { purged: group.purged, scheme: link.split(":")[0], recipients: group.size }; // for tests; no numbers
  // Hand the link to the OS with a temporary anchor, then drop every reference to it.
  const a = document.createElement("a");
  a.href = link; a.rel = "noreferrer"; a.target = "_blank";
  document.body.append(a); a.click(); a.remove();
  a.removeAttribute("href");
});

function isDesktop() {
  return !/Android|iPhone|iPad|iPod|Mobile/i.test(navigator.userAgent) && !(navigator.maxTouchPoints > 1);
}

// ---- share a plan as a link (beta 0.4) -----------------------------------------------------------
$("#share-lock").addEventListener("change", (ev) => {
  $("#share-lock-fields").hidden = !ev.target.checked;
  if (!ev.target.checked) { $("#share-pass").value = ""; fieldError($("#share-pass"), "#err-share-pass", null); }
});
$("#share-make").addEventListener("click", async () => {
  const p = load().plans.find((x) => x.id === current);
  const names = $("#share-names").checked && !!(p.people && p.people.length);
  let frag = planToFragment(p, { includeNames: names, tz: safeZone(p.tz) });
  const locked = $("#share-lock").checked, pass = $("#share-pass");
  if (locked) {
    const issues = vault.passphraseIssues(pass.value, pass.value);
    fieldError(pass, "#err-share-pass", issues.includes("too_short") ? "protect.too_short" : null);
    if (issues.length) { pass.focus(); return; }
    $("#share-make").disabled = true; say("#share-status", "share.locking");
    try { frag = await lockFragment(frag, pass.value); } finally { $("#share-make").disabled = false; }
    pass.value = ""; resetToggles($("#share-lock-fields"));
  }
  $("#share-url").value = `${linkBase()}#${frag}`;
  $("#share-out").hidden = false;
  say("#share-status", locked ? "share.made_locked" : names ? "share.made_names" : "share.made");
  $("#share-url").focus(); $("#share-url").select();
});
$("#share-copy").addEventListener("click", () => copyField("#share-url", "#share-status", "share.copied"));

$("#reflect-form").addEventListener("submit", (ev) => {
  ev.preventDefault();
  const f = new FormData(ev.target);
  const r = { id: newId(), plan_id: current, date: today(), noticed: String(f.get("noticed") || ""),
    next_offline_step: String(f.get("next") || "").trim() };
  const carry = String(f.get("carry") || "").trim();
  if (carry) r.carry_forward = carry;
  const outside = String(f.get("outside") || "").trim();
  if (outside) r.outside_control = outside;
  const mine = String(f.get("mine") || "").trim();
  if (mine) r.in_my_hands = mine;
  const errs = reflectionErrors(r);
  fieldError(ev.target.elements.next, "#reflect-error", errs.length ? "reflect.error" : null);
  if (errs.length) { ev.target.elements.next.focus(); return; }
  const d = load(); d.reflections.push(r); save();
  stopTimer(null);
  $("#reflect-panel").hidden = true; render();
  // The focused form just disappeared: put focus somewhere sensible and say what happened.
  $("#h-plans").focus();
  say("#plans-status", "reflect.saved", { step: r.next_offline_step });
});

$("#load-sample").addEventListener("click", () => {
  const d = load();
  for (const p of sample()) {
    if (d.plans.some((x) => x.id === p.id)) continue;
    d.plans.push(p);
    if (p.status === "happened" && !d.keepsakes.some((k) => k.plan_id === p.id)) d.keepsakes.push(keepsakeFor(p, newId(), happenedDate(p)));
  }
  save(); render();
  say("#plans-status", "data.sample_loaded");
});

// ---- the loom and keepsakes (beta 0.4) -------------------------------------------------------------
const SVG = "http://www.w3.org/2000/svg";
let svgSeq = 0;
// The thread art as inline SVG (no style attributes, so the CSP stays strict). With `label`, it is an
// image named by its alt text and described by `descId`; without, it is decoration (aria-hidden).
function threadArt(k, label, descId) {
  const art = weave(k);
  const svg = document.createElementNS(SVG, "svg");
  svg.setAttribute("viewBox", "0 0 120 120"); svg.setAttribute("class", "weave");
  if (label) {
    const id = `art-${++svgSeq}`;
    svg.setAttribute("role", "img"); svg.setAttribute("aria-labelledby", id);
    if (descId) svg.setAttribute("aria-describedby", descId);
    const title = document.createElementNS(SVG, "title"); title.id = id; title.textContent = label; svg.append(title);
  } else { svg.setAttribute("aria-hidden", "true"); svg.setAttribute("focusable", "false"); }
  const bg = document.createElementNS(SVG, "rect");
  for (const [a, v] of [["width", "120"], ["height", "120"], ["rx", "10"], ["fill", "#FBF7F0"]]) bg.setAttribute(a, v);
  svg.append(bg);
  for (const p of art.paths) {
    const path = document.createElementNS(SVG, "path");
    for (const [a, v] of [["d", p.d], ["stroke", p.stroke], ["stroke-width", p.width], ["fill", "none"], ["stroke-linecap", "round"]]) path.setAttribute(a, v);
    if (p.dash) path.setAttribute("stroke-dasharray", p.dash);
    svg.append(path);
  }
  return svg;
}
const artAlt = (k) => t("keepsake.alt", { title: k.title, date: humanDate(k.date) });
const artDesc = (k) => t(`keepsake.desc_${k.kind}`, { colors: joinNames(weave(k).colors.map((c) => t(`color.${c}`)), S), date: humanDate(k.date) });

// A visual only: the keepsakes in date order, with no numbers of any kind.
function renderLoom() {
  const ul = $("#loom");
  ul.replaceChildren();
  const ks = [...load().keepsakes].sort((a, b) => (a.date < b.date ? -1 : a.date > b.date ? 1 : 0));
  if (!ks.length) { const li = document.createElement("li"); li.className = "hint"; li.textContent = t("loom.empty"); ul.append(li); }
  for (const k of ks) {
    const li = document.createElement("li");
    const b = document.createElement("button");
    b.type = "button"; b.className = "thread"; b.dataset.id = k.id;
    b.setAttribute("aria-label", t("loom.open", { title: k.title, date: humanDate(k.date) }));
    const cap = document.createElement("span"); cap.className = "caption"; cap.textContent = k.title;
    b.append(threadArt(k, null), cap);
    b.addEventListener("click", () => openKeepsake(k.id));
    li.append(b); ul.append(li);
  }
}
function fillKeepsake(id) {
  const k = load().keepsakes.find((x) => x.id === id);
  const fig = $("#keepsake-figure");
  fig.replaceChildren();
  const desc = document.createElement("p"); desc.id = "keepsake-desc"; desc.className = "hint"; desc.textContent = artDesc(k);
  const cap = document.createElement("figcaption"); cap.textContent = t("keepsake.caption", { title: k.title, date: humanDate(k.date) });
  fig.append(threadArt(k, artAlt(k), "keepsake-desc"), cap, desc);
  const pubs = myPubs(load()), sigs = k.sigs || [];
  const mine = sigs.some((s) => pubs.has(s.pub));
  say("#keepsake-sigs", sigs.length >= 2 ? "keepsake.both" : mine ? "keepsake.waiting" : "keepsake.unsigned");
  $("#cosign-make").hidden = sigs.length >= 2;
  // A copy I signed for someone else (my signature is not the first): the reply link can be shown again.
  $("#reply-again").hidden = !(sigs.length >= 2 && !pubs.has(sigs[0].pub) && sigs.slice(1).some((s) => pubs.has(s.pub)));
}
function openKeepsake(id) {
  openKeepsakeId = id;
  const k = load().keepsakes.find((x) => x.id === id);
  $("#note-form").elements.note.value = k.note || "";
  $("#cosign-out").hidden = true; $("#reply-again-out").hidden = true; say("#keepsake-status", null);
  fillKeepsake(id);
  showPanel("#keepsake-panel");
}
$("#note-form").addEventListener("submit", (ev) => {
  ev.preventDefault();
  const k = load().keepsakes.find((x) => x.id === openKeepsakeId);
  const note = ev.target.elements.note.value.trim().slice(0, 500);
  if (note) k.note = note; else delete k.note;
  save();
  say("#keepsake-status", "keepsake.note_saved");
});
$("#cosign-make").addEventListener("click", async () => {
  const d = load();
  const k = d.keepsakes.find((x) => x.id === openKeepsakeId);
  const pubs = myPubs(d);
  let mine = (k.sigs || []).find((s) => pubs.has(s.pub));
  // A key for this keepsake only, made when someone first chooses to co-sign it.
  if (!mine) { mine = await signKeepsake(k, await keyFor(d, k.id)); k.sigs = [...(k.sigs || []), mine].slice(0, 2); }
  await save();
  $("#cosign-url").value = `${linkBase()}#${askFragment(k, mine)}`;
  $("#cosign-out").hidden = false;
  fillKeepsake(k.id);
  say("#keepsake-status", "keepsake.link_ready");
  $("#cosign-url").focus(); $("#cosign-url").select();
});
$("#cosign-copy").addEventListener("click", () => copyField("#cosign-url", "#keepsake-status", "share.copied"));
$("#reply-again").addEventListener("click", () => {
  const d = load(), k = d.keepsakes.find((x) => x.id === openKeepsakeId), pubs = myPubs(d);
  const mine = (k.sigs || []).slice(1).find((s) => pubs.has(s.pub));
  if (!mine) return;
  $("#reply-again-url").value = `${linkBase()}#${replyFragment(k.id, mine)}`;
  $("#reply-again-out").hidden = false;
  say("#keepsake-status", "keepsake.reply_shown");
  $("#reply-again-url").focus(); $("#reply-again-url").select();
});
$("#reply-again-copy").addEventListener("click", () => copyField("#reply-again-url", "#keepsake-status", "share.copied"));
$("#keepsake-close").addEventListener("click", () => {
  const id = openKeepsakeId;
  $("#keepsake-panel").hidden = true; openKeepsakeId = null;
  const b = document.querySelector(`#loom button[data-id="${id}"]`);
  (b || $("#h-loom")).focus();
});

// ---- links: a shared plan, a co-sign request, a co-sign reply ---------------------------------------
// Beta 0.5: the link stays in the address bar until the person decides (save, don't save, sign, close),
// so a reload shows the same preview again, and a link opened while the app is locked waits for the
// unlock. Links that cannot be used are removed at once. Nothing is saved unless the person confirms.
function clearFragment() {
  if (LINK_RE.test(location.hash.slice(1))) history.replaceState(null, "", location.pathname + location.search);
}
function linkMode(mode) { // "preview" | "locked" | "message" | "done"
  $("#link-actions").hidden = mode !== "preview";
  $("#link-pass-form").hidden = mode !== "locked";
  $("#link-close").hidden = mode === "preview";
  if (mode !== "done") $("#link-reply").hidden = true;
}
function linkMessage(key) {
  pending = null; clearFragment();
  $("#link-body").replaceChildren(); say("#link-intro", null); say("#link-note", null);
  linkMode("message");
  say("#link-status", key);
  showPanel("#link-panel");
}
async function handleFragment() {
  const frag = location.hash.slice(1);
  if (!LINK_RE.test(frag)) return;
  if (!$("#lock-panel").hidden) { say("#lock-link", "link.waiting_locked"); $("#lock-link").hidden = false; return; }
  try {
    if (frag.startsWith("s1.")) pending = { type: "locked", frag };
    else if (frag.startsWith("p1.")) pending = { type: "plan", plan: fragmentToPlan(frag) };
    else if (frag.startsWith("k1.")) {
      const ask = fragmentToAsk(frag);
      if (!(await verifySig(ask.keepsake, ask.sig))) return linkMessage("link.bad_sig");
      if (load().keepsakes.some((k) => k.id === ask.keepsake.id)) return linkMessage("link.already");
      pending = { type: "ask", ...ask };
    } else {
      const reply = fragmentToReply(frag);
      const k = load().keepsakes.find((x) => x.id === reply.id);
      if (!k) return linkMessage("link.no_keepsake");
      const sigs = k.sigs || [];
      if (sigs.some((s) => s.pub === reply.sig.pub)) return linkMessage("link.sig_already");
      if (!(await verifySig(k, reply.sig))) return linkMessage("link.bad_sig");
      if (sigs.length >= 2) return linkMessage("link.full"); // a third person never replaces a signature
      pending = { type: "reply", id: k.id, sig: reply.sig };
    }
  } catch { return linkMessage("link.bad"); }
  renderLink();
  showPanel("#link-panel");
}
function row(dl, labelKey, value) {
  const dt = document.createElement("dt"); dt.textContent = t(labelKey);
  const dd = document.createElement("dd"); dd.textContent = value;
  dl.append(dt, dd);
}
const isSaved = (plan) => load().plans.some((x) => planKey(x) === planKey(plan));
function renderLink() {
  const body = $("#link-body");
  body.replaceChildren();
  say("#link-status", null); say("#link-note", null);
  if (pending.type === "locked") {
    say("#link-intro", "link.locked_intro");
    linkMode("locked");
    fieldError($("#link-pass-form").elements.pass, "#err-link-pass", null);
    return;
  }
  linkMode("preview");
  if (pending.type === "plan") {
    const p = pending.plan, dl = document.createElement("dl");
    const saved = isSaved(p);
    say("#link-intro", saved ? "link.already_plan" : "link.plan_intro");
    say("#link-note", pending.locked ? "link.readable_locked" : "link.readable");
    row(dl, "link.what", p.title);
    row(dl, "link.how", t(`step.${p.offline_step}`));
    if (p.place) row(dl, "link.where", p.place);
    if (p.people) row(dl, "link.who", joinNames(p.people, S));
    row(dl, "link.when", p.options.map((o) => humanTime(o, S, true)).join(" / "));
    row(dl, "link.zone", zoneLabel(safeZone(p.tz), p.options, S));
    const here = deviceZone();
    if (safeZone(p.tz) !== here) {
      // The same moments on this device's clock.
      const local = p.options.map((o) => { const ms = zoneInstant(o, safeZone(p.tz)); return new Date(ms + zoneOffset(here, ms) * 60000).toISOString().slice(0, 16); });
      row(dl, "link.your_time", t("link.your_time_value", { times: local.map((o) => humanTime(o, S, true)).join(" / "), zone: zoneLabel(here, local, S) }));
    }
    row(dl, "link.minutes", t("link.minutes_value", { minutes: p.duration_minutes }));
    body.append(dl);
    say("#link-accept", "link.save_plan");
    if (saved) linkMode("message");
  } else {
    const k = pending.type === "ask" ? pending.keepsake : load().keepsakes.find((x) => x.id === pending.id);
    say("#link-intro", pending.type === "ask" ? "link.keepsake_intro" : "link.reply_intro", { title: k.title });
    const fig = document.createElement("figure");
    const desc = document.createElement("p"); desc.id = "link-desc"; desc.className = "hint"; desc.textContent = artDesc(k);
    const cap = document.createElement("figcaption"); cap.textContent = t("keepsake.caption", { title: k.title, date: humanDate(k.date) });
    fig.append(threadArt(k, artAlt(k), "link-desc"), cap, desc);
    body.append(fig);
    say("#link-accept", pending.type === "ask" ? "link.sign" : "link.add_sig");
  }
}
$("#link-pass-form").addEventListener("submit", async (ev) => {
  ev.preventDefault();
  if (!pending || pending.type !== "locked") return;
  const input = ev.target.elements.pass, btn = ev.target.querySelector("button");
  if (!input.value) { fieldError(input, "#err-link-pass", "link.pass_empty"); input.focus(); return; }
  btn.disabled = true;
  try {
    let plan;
    try { plan = fragmentToPlan(await unlockFragment(pending.frag, input.value)); }
    catch { fieldError(input, "#err-link-pass", "link.wrong_pass"); input.focus(); return; }
    input.value = "";
    pending = { type: "plan", plan, locked: true };
    renderLink();
    $("#h-link").focus();
  } finally { btn.disabled = false; }
});
$("#link-accept").addEventListener("click", async () => {
  if (!pending) return;
  const d = load();
  if (pending.type === "plan") {
    if (isSaved(pending.plan)) { renderLink(); return; }
    const p = { id: newId(), ...pending.plan, status: "planned", created: today() };
    if (planErrors(p).length) return linkMessage("link.bad");
    d.plans.push(p); pending = null; clearFragment(); clearUndo(); save(); render();
    $("#link-panel").hidden = true;
    say("#plans-status", "link.saved_plan", { title: p.title });
    focusPlan(p.id);
  } else if (pending.type === "ask") {
    const mine = await signKeepsake(pending.keepsake, await keyFor(d, pending.keepsake.id));
    const k = { ...pending.keepsake, sigs: [pending.sig, mine] };
    d.keepsakes.push(k); pending = null; clearFragment(); await save(); render();
    linkMode("done");
    $("#link-reply-url").value = `${linkBase()}#${replyFragment(k.id, mine)}`;
    $("#link-reply").hidden = false;
    say("#link-status", "link.signed");
    $("#link-reply-url").focus(); $("#link-reply-url").select();
  } else {
    const k = d.keepsakes.find((x) => x.id === pending.id);
    const sigs = k.sigs || [];
    if (sigs.length >= 2) return linkMessage("link.full");
    k.sigs = [...sigs, pending.sig];
    pending = null; clearFragment(); await save(); render();
    $("#link-panel").hidden = true;
    openKeepsake(k.id);
    say("#keepsake-status", "link.sig_added");
  }
});
$("#link-dismiss").addEventListener("click", () => {
  pending = null; clearFragment();
  $("#link-panel").hidden = true;
  say("#plans-status", "link.dismissed");
  $("#h-plan").focus();
});
$("#link-close").addEventListener("click", () => {
  pending = null; clearFragment();
  $("#link-panel").hidden = true;
  $("#h-plan").focus();
});
$("#link-reply-copy").addEventListener("click", () => copyField("#link-reply-url", "#link-status", "share.copied"));
window.addEventListener("hashchange", () => { handleFragment(); });

// ---- backup file (beta 0.4) -------------------------------------------------------------------------
// Ask the browser to keep this data (it decides; Firefox may ask the person). Only after an action.
async function requestPersist() {
  try { if (navigator.storage && navigator.storage.persist) await navigator.storage.persist(); } catch { /* not offered here */ }
  showStorage();
}
async function showStorage() {
  try {
    if (!navigator.storage || !navigator.storage.persisted) { say("#storage-status", null); return; }
    say("#storage-status", (await navigator.storage.persisted()) ? "storage.persisted" : "storage.not_persisted");
  } catch { say("#storage-status", null); }
}
$("#backup-form").addEventListener("submit", async (ev) => {
  ev.preventDefault();
  const f = ev.target.elements, btn = ev.target.querySelector("button");
  const issues = vault.passphraseIssues(f.pass1.value, f.pass2.value);
  fieldError(f.pass1, "#err-backup1", issues.includes("too_short") ? "protect.too_short" : null);
  fieldError(f.pass2, "#err-backup2", !issues.includes("too_short") && issues.includes("mismatch") ? "protect.mismatch" : null);
  say("#backup-error", issues.length ? "plan.fix" : null);
  if (issues.length) { (issues.includes("too_short") ? f.pass1 : f.pass2).focus(); return; }
  btn.disabled = true;
  try {
    requestPersist();
    const env = await vault.seal(backupData(load()), await vault.newKey(f.pass1.value));
    f.pass1.value = ""; f.pass2.value = "";
    const name = backupFileName(today(), t("file.backup_word"));
    download(name, JSON.stringify(env), "application/json");
    say("#backup-status", "backup.saved", { file: name });
    $("#backup-status").focus(); // the fields were just cleared: land on what happened
  } finally { btn.disabled = false; }
});
$("#restore-form").addEventListener("submit", async (ev) => {
  ev.preventDefault();
  const f = ev.target.elements, btn = ev.target.querySelector("button");
  const file = f.file.files[0];
  // Each error shows under its field and is also announced (role="alert" on #restore-error).
  const fail = (input, sel, key) => { fieldError(input, sel, key); say("#restore-error", key); input.focus(); };
  fieldError(f.file, "#err-restore-file", null); fieldError(f.pass, "#err-restore-pass", null); say("#restore-error", null);
  say("#backup-status", null); $("#restore-preview").hidden = true; restoreData = null;
  if (!f.pass.value) fieldError(f.pass, "#err-restore-pass", "backup.pass_empty");
  if (!file) return fail(f.file, "#err-restore-file", "backup.no_file");
  if (!f.pass.value) return fail(f.pass, "#err-restore-pass", "backup.pass_empty");
  btn.disabled = true;
  try {
    let env;
    try { env = JSON.parse(await file.text()); } catch { env = null; }
    if (!vault.isEnvelope(env)) return fail(f.file, "#err-restore-file", "backup.unreadable");
    let data;
    try { ({ data } = await vault.open(env, f.pass.value)); }
    catch (e) {
      // A wrong passphrase and a damaged file are different problems with different fixes.
      const why = vault.failure(e);
      if (why === "wrong") return fail(f.pass, "#err-restore-pass", "backup.wrong");
      if (why === "wrong_or_damaged") return fail(f.pass, "#err-restore-pass", "backup.wrong_or_damaged");
      return fail(f.file, "#err-restore-file", why === "damaged" ? "backup.damaged" : "backup.unreadable");
    }
    try { restoreData = checkBackup(data); } catch { return fail(f.file, "#err-restore-file", "backup.unreadable"); }
    f.pass.value = ""; resetToggles(ev.target);
    // What kinds of things are in it, and whether any of it is new here. No numbers.
    const pv = backupPreview(load(), restoreData);
    const kinds = ["plans", "reflections", "keepsakes"].filter((c) => pv[c].total > 0);
    const fresh = kinds.some((c) => pv[c].fresh > 0);
    say("#restore-summary", !kinds.length ? "backup.preview_empty" : fresh ? "backup.preview_new" : "backup.preview_same",
      { kinds: kinds.map((c) => `backup.kind_${c}`) });
    $("#restore-preview").hidden = false;
    $("#restore-summary").focus();
  } finally { btn.disabled = false; }
});
function restoreDone(key, vars) {
  restoreData = null;
  $("#restore-preview").hidden = true; $("#restore-form").reset();
  say("#backup-status", key, vars);
  $("#restore-form").elements.file.focus();
}
$("#restore-merge").addEventListener("click", () => {
  if (!restoreData) return;
  const { data, added } = mergeById(load(), restoreData);
  state = data; save(); clearUndo(); render();
  restoreDone(added ? "backup.merged" : "backup.merged_none");
});
$("#restore-replace").addEventListener("click", () => {
  if (!restoreData) return;
  if (!window.confirm(t("backup.replace_confirm"))) { say("#backup-status", "backup.cancelled"); return; }
  const { device, keys } = state; // signing keys never travel in a backup, so they stay
  state = { ...restoreData };
  if (device) state.device = device;
  if (keys) state.keys = keys;
  clearUndo();
  current = null; $("#invite-panel").hidden = true; $("#reflect-panel").hidden = true; $("#keepsake-panel").hidden = true;
  save(); render();
  restoreDone("backup.replaced");
});
$("#restore-cancel").addEventListener("click", () => restoreDone("backup.cancelled"));

// ---- erase ------------------------------------------------------------------------------------------
function hidePanels() {
  $("#invite-text").value = "";
  for (const sel of ["#invite-panel", "#reflect-panel", "#keepsake-panel", "#link-panel", "#restore-preview", "#share-out", "#cosign-out"]) $(sel).hidden = true;
  stopTimer(null);
  pending = null; restoreData = null; openKeepsakeId = null; current = null;
  clearUndo();
}
function eraseAll() {
  if (!window.confirm(t("data.erase_confirm"))) return;
  const fromLock = !$("#lock-panel").hidden;
  localStorage.removeItem(KEY); // the language choice (s2r.lang) is kept: it is a preference, not personal data
  saving = saving.then(() => localStorage.removeItem(KEY)); // also after any write still queued
  state = empty(); vkey = null;
  hidePanels();
  showApp();
  say("#protect-status", "data.erased");
  if (fromLock) { $("#forgot").open = false; $("#h-plan").focus(); }
  handleFragment(); // a link that was waiting behind the lock can now be previewed
}
$("#wipe").addEventListener("click", eraseAll);
$("#wipe-locked").addEventListener("click", eraseAll);

// ---- passphrase lock ----------------------------------------------------------------------
function showApp() {
  $("#lock-panel").hidden = true;
  $("#app-sections").hidden = false;
  $("#protect-off").hidden = !!vkey;
  $("#protect-on").hidden = !vkey;
  render();
}
function showLock() {
  $("#app-sections").hidden = true;
  $("#lock-panel").hidden = false;
  const waiting = LINK_RE.test(location.hash.slice(1));
  say("#lock-link", waiting ? "link.waiting_locked" : null); $("#lock-link").hidden = !waiting;
  $("#unlock-form").elements.passphrase.focus();
}

$("#unlock-form").addEventListener("submit", async (ev) => {
  ev.preventDefault();
  const input = ev.target.elements.passphrase, btn = ev.target.querySelector("button");
  if (!input.value) { fieldError(input, "#unlock-error", "lock.empty"); input.focus(); return; }
  btn.disabled = true; fieldError(input, "#unlock-error", null); btn.textContent = t("lock.unlocking");
  try {
    const { data, key } = await vault.open(readRaw(), input.value);
    state = clean(data); vkey = key; input.value = ""; resetToggles(ev.target);
    say("#lock-link", null); $("#lock-link").hidden = true;
    showApp();
    say("#protect-status", "protect.unlocked");
    $("#h-plan").focus();
    handleFragment();
  } catch (e) {
    const why = vault.failure(e);
    fieldError(input, "#unlock-error", why === "wrong" ? "lock.wrong" : why === "wrong_or_damaged" ? "lock.wrong_or_damaged" : why === "damaged" ? "lock.damaged" : "lock.unreadable");
    input.focus();
  } finally { btn.disabled = false; btn.textContent = t("lock.unlock"); }
});

$("#protect-form").addEventListener("submit", async (ev) => {
  ev.preventDefault();
  const f = ev.target.elements, btn = ev.target.querySelector("button");
  const issues = vault.passphraseIssues(f.pass1.value, f.pass2.value);
  fieldError(f.pass1, "#err-pass1", issues.includes("too_short") ? "protect.too_short" : null);
  fieldError(f.pass2, "#err-pass2", !issues.includes("too_short") && issues.includes("mismatch") ? "protect.mismatch" : null);
  say("#protect-error", issues.length ? "plan.fix" : null);
  if (issues.length) { (issues.includes("too_short") ? f.pass1 : f.pass2).focus(); return; }
  btn.disabled = true;
  try {
    vkey = await vault.newKey(f.pass1.value);
    f.pass1.value = ""; f.pass2.value = "";
    await save();
    showApp();
    say("#protect-status", "protect.on_done");
    $("#lock-now").focus();
  } finally { btn.disabled = false; }
});

$("#protect-remove").addEventListener("click", async () => {
  if (!window.confirm(t("protect.off_confirm"))) return;
  vkey = null;
  await save();
  showApp();
  say("#protect-status", "protect.off_done");
  $("#protect-form").elements.pass1.focus();
});

$("#lock-now").addEventListener("click", async () => {
  await saving;
  state = empty(); vkey = null;
  hidePanels();
  say("#protect-status", null);
  render();
  showLock();
});

// ---- show / hide passphrase (beta 0.5) ----------------------------------------------------------
// A toggle button after each passphrase field. It is reset to hidden whenever its form is used.
function resetToggles(scope) {
  for (const b of scope.querySelectorAll(".pass-toggle")) {
    b.setAttribute("aria-pressed", "false");
    b.previousElementSibling.querySelector("input").type = "password";
  }
}
for (const input of document.querySelectorAll('input[type="password"]')) {
  const label = input.closest("label");
  const b = document.createElement("button");
  b.type = "button"; b.className = "secondary pass-toggle"; b.setAttribute("aria-pressed", "false");
  b.addEventListener("click", () => {
    const show = b.getAttribute("aria-pressed") !== "true";
    b.setAttribute("aria-pressed", String(show));
    input.type = show ? "text" : "password";
  });
  label.after(b);
}
document.addEventListener("submit", (ev) => { setTimeout(() => { if (!ev.target.isConnected) return; resetToggles(ev.target); }, 0); }, true);

async function checkNode() {
  const el = $("#node-status");
  delete el.dataset.i18n;
  try {
    const m = await (await fetch("node.manifest.json", { cache: "no-store" })).json();
    const errs = manifestErrors(m);
    const ttl = errs.length ? 0 : m.privacy_policy.transient_contact_ttl_seconds;
    if (errs.length) say("#node-status", "node.failed", { errors: errs.join("; ") });
    else say("#node-status", ttl === 0 ? "node.ok" : "node.ok_ttl", { ttl });
    el.dataset.ok = String(!errs.length);
  } catch {
    say("#node-status", "node.unreadable");
    el.dataset.ok = "false";
  }
}

function start() {
  const raw = readRaw();
  if (vault.isEnvelope(raw)) showLock();
  else { state = clean(raw); showApp(); handleFragment(); }
  showStorage();
}

// Offline support (beta 0.2): cache the app so it opens with no connection. Data stays in localStorage.
// Beta 0.5: when a new version's worker takes over a page that already had one, show a calm notice
// with a Reload button instead of quietly running old code.
async function registerOffline() {
  if (!("serviceWorker" in navigator) || !window.isSecureContext) return;
  try {
    // A change from one worker to another is an update; the very first worker taking over is not.
    let known = navigator.serviceWorker.controller;
    navigator.serviceWorker.addEventListener("controllerchange", () => {
      if (known) $("#update-notice").hidden = false;
      known = navigator.serviceWorker.controller;
    });
    await navigator.serviceWorker.register("sw.js", { updateViaCache: "none" });
    await navigator.serviceWorker.ready;
    say("#offline-status", "offline.ready");
  } catch {
    say("#offline-status", null);
  }
}
$("#update-reload").addEventListener("click", () => location.reload());

await getStrings(pickLanguage(localStorage.getItem(LANG_KEY), navigator.languages || [navigator.language]));
applyStrings();
start();
checkNode();
registerOffline();
