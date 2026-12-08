// SPDX-License-Identifier: MIT
// Contributor: Grok (Grokbot). Web UI for Screen-to-Room. localStorage only.
// Beta 0.2: the store can be passphrase-encrypted (vault.mjs). The decrypted data lives only in
// memory (`state`); every save re-encrypts it with a fresh IV while the lock is on.
// Beta 0.3: every visible string comes from i18n/<lang>.json (no hard-coded UI text), and a plan
// can name up to 6 people; a group text hand-off takes up to 6 numbers, then purges them.
import { inviteText, ics, humanTime, TransientGroup, manifestErrors, planErrors, reflectionErrors, newId, detectPlatform, parsePeople, joinNames } from "./core.mjs";
import * as vault from "./vault.mjs";
import { pickLanguage, loadStrings, fmt } from "./i18n.mjs";

const KEY = "s2r.v1";
const LANG_KEY = "s2r.lang";
const $ = (s) => document.querySelector(s);
let S = null; // active strings
const t = (key, vars) => fmt(S[key] ?? key, vars);
// Values given as arrays are lists of string keys, translated and joined at render time.
const resolve = (vars = {}) => Object.fromEntries(Object.entries(vars).map(([k, v]) => [k, Array.isArray(v) ? v.map((x) => t(x)).join(S["list.sep"]) : v]));

let current = null; // id of the plan shown in the invite / reflect panels
let state = empty(); // decrypted store, in memory only
let vkey = null;     // derived key while the passphrase lock is on and unlocked
let saving = Promise.resolve();

function sample() {
  return [
    { id: "a1b2c3d4e5f6", title: t("sample.coffee"), offline_step: "in_person", place: t("sample.park"),
      options: ["2026-12-12T09:30", "2026-12-13T10:00"], duration_minutes: 60, status: "planned", created: "2026-12-07" },
    { id: "0f9e8d7c6b5a", title: t("sample.call"), offline_step: "phone_call", options: ["2026-12-09T19:00"],
      duration_minutes: 30, status: "happened", created: "2026-12-05" },
  ];
}

function empty() { return { version: 1, plans: [], reflections: [] }; }
function clean(d) {
  if (d && d.version === 1 && Array.isArray(d.plans) && Array.isArray(d.reflections)) {
    return { version: 1, plans: d.plans.filter((p) => planErrors(p).length === 0),
      reflections: d.reflections.filter((r) => reflectionErrors(r).length === 0) };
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
const today = () => new Date().toLocaleDateString("en-CA"); // ISO date for the record, not shown
const motion = () => (matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth");
function showPanel(sel) {
  const panel = $(sel);
  panel.hidden = false;
  panel.scrollIntoView({ behavior: motion() });
  panel.querySelector("h2").focus({ preventScroll: true });
}

// ---- strings ------------------------------------------------------------------------------
// A message element remembers its key, so switching language re-renders it.
function say(sel, key, vars) {
  const el = $(sel);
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
}
async function setLanguage(lang) {
  S = await loadStrings(lang);
  applyStrings();
  render();
  if (current && !$("#invite-panel").hidden) $("#invite-text").value = inviteText(load().plans.find((x) => x.id === current), S);
}
$("#lang-select").addEventListener("change", async (ev) => {
  localStorage.setItem(LANG_KEY, ev.target.value); // a preference, not personal data; erased with everything
  await setLanguage(ev.target.value);
});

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
    const title = document.createElement("div"); title.className = "title"; title.textContent = p.title;
    const m = document.createElement("div"); m.className = "meta";
    const parts = [t(`status.${p.status}`), t(`step.${p.offline_step}`), p.options.map((o) => humanTime(o, S)).join(" / ")];
    if (p.place) parts.push(p.place);
    if (p.people) parts.push(t("plans.with", { names: joinNames(p.people, S) }));
    if (reflected.has(p.id)) parts.push(t("plans.reflected"));
    m.textContent = parts.join(" · ");
    const row = document.createElement("div"); row.className = "row";
    const btn = (key, fn, cls) => { const b = document.createElement("button"); b.type = "button"; b.textContent = t(key); if (cls) b.className = cls; b.addEventListener("click", fn); row.append(b); };
    btn("btn.invite", () => openInvite(p.id));
    if (p.status === "planned") {
      btn("btn.happened", () => setStatus(p.id, "happened"), "secondary");
      btn("btn.not_this_time", () => setStatus(p.id, "not_this_time"), "secondary");
    }
    if (p.status === "happened") btn("btn.reflect", () => openReflect(p.id), "secondary");
    li.append(title, m, row);
    list.append(li);
  }
}

function setStatus(id, status) {
  const d = load();
  const p = d.plans.find((x) => x.id === id);
  p.status = status; save(); render();
  if (status === "happened") openReflect(id);
}

function openInvite(id) {
  const p = load().plans.find((x) => x.id === id);
  current = id;
  $("#invite-text").value = inviteText(p, S);
  say("#sms-status", null);
  showPanel("#invite-panel");
}

function openReflect(id) {
  current = id;
  $("#reflect-form").reset();
  stopTimer(null);
  showPanel("#reflect-panel");
}

// ---- optional writing timer: nothing about it is stored ------------------------------------
let timer = null; // { end, id }
function timerShow(running) {
  $("#timer-10").hidden = running; $("#timer-20").hidden = running; $("#timer-stop").hidden = !running;
}
function timerTick() {
  const left = Math.max(0, Math.ceil((timer.end - Date.now()) / 1000));
  say("#timer-display", "timer.left", { time: `${Math.floor(left / 60)}:${String(left % 60).padStart(2, "0")}` });
  if (left === 0) stopTimer("timer.done");
}
function startTimer(minutes) {
  stopTimer(null);
  timer = { end: Date.now() + minutes * 60000, id: setInterval(() => timerTick(), 1000) };
  timerShow(true);
  say("#timer-status", "timer.started", { minutes });
  timerTick();
  $("#timer-stop").focus();
}
function stopTimer(key) {
  const wasRunning = !!timer;
  if (timer) { clearInterval(timer.id); timer = null; }
  timerShow(false);
  say("#timer-display", null);
  say("#timer-status", key);
  if (wasRunning && key === "timer.stopped") $("#timer-10").focus({ preventScroll: true }); // the stop button just vanished; "done" never moves focus while someone is writing
}
$("#timer-10").addEventListener("click", () => startTimer(10));
$("#timer-20").addEventListener("click", () => startTimer(20));
$("#timer-stop").addEventListener("click", () => stopTimer("timer.stopped"));

const ERROR_KEYS = ["title", "options", "duration_minutes", "place", "people"];
$("#plan-form").addEventListener("submit", (ev) => {
  ev.preventDefault();
  const f = new FormData(ev.target);
  const plan = {
    id: newId(), title: String(f.get("title") || "").trim(), offline_step: f.get("kind"),
    options: ["when1", "when2", "when3"].map((k) => String(f.get(k) || "")).filter(Boolean).map((v) => v.slice(0, 16)),
    duration_minutes: Number(f.get("minutes")), status: "planned", created: today(),
  };
  const place = String(f.get("place") || "").trim();
  if (place) plan.place = place;
  const people = parsePeople(f.get("people"));
  if (people.length) plan.people = people;
  const errs = planErrors(plan);
  const keys = [...new Set(errs.map((e) => e.split(/[: ]/)[0].replace(/'/g, "")))].map((k) => (ERROR_KEYS.includes(k) ? `err.${k}` : "err.other"));
  say("#plan-error", errs.length ? "plan.error" : null, { list: keys });
  if (errs.length) return;
  const d = load(); d.plans.push(plan); save();
  ev.target.reset(); render(); openInvite(plan.id);
});

$("#copy-invite").addEventListener("click", async () => {
  try { await navigator.clipboard.writeText($("#invite-text").value); say("#sms-status", "invite.copied"); }
  catch { $("#invite-text").select(); say("#sms-status", "invite.copy_manual"); }
});

$("#download-ics").addEventListener("click", () => {
  const p = load().plans.find((x) => x.id === current);
  const url = URL.createObjectURL(new Blob([ics(p)], { type: "text/calendar" }));
  const a = document.createElement("a");
  a.href = url; a.download = `${p.title.replace(/[^a-z0-9]+/gi, "-").toLowerCase() || "plan"}.ics`;
  document.body.append(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
});

$("#sms-form").addEventListener("submit", (ev) => {
  ev.preventDefault();
  const input = ev.target.elements.phone;
  let group;
  try { group = TransientGroup.parse(input.value); }
  catch (e) { say("#sms-status", ["none", "too_many"].includes(e.code) ? `sms.${e.code}` : "sms.bad_number"); return; }
  finally { input.value = ""; } // the field is cleared whatever happens
  const link = group.handOff($("#invite-text").value, detectPlatform(navigator.userAgent, navigator.maxTouchPoints));
  if (group.purged) say("#sms-status", group.size > 1 ? "sms.opening_group" : "sms.opening", { count: group.size });
  window.__lastHandOff = { purged: group.purged, scheme: link.split(":")[0], recipients: group.size }; // for tests; no numbers
  // Hand the link to the OS with a temporary anchor, then drop every reference to it.
  const a = document.createElement("a");
  a.href = link; a.rel = "noreferrer"; a.target = "_blank";
  document.body.append(a); a.click(); a.remove();
  a.removeAttribute("href");
});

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
  say("#reflect-error", errs.length ? "reflect.error" : null);
  if (errs.length) return;
  const d = load(); d.reflections.push(r); save();
  stopTimer(null);
  $("#reflect-panel").hidden = true; render();
  // The focused form just disappeared: put focus somewhere sensible and say what happened.
  $("#h-plans").focus();
  say("#plans-status", "reflect.saved", { step: r.next_offline_step });
});

$("#load-sample").addEventListener("click", () => {
  const d = load();
  for (const p of sample()) if (!d.plans.some((x) => x.id === p.id)) d.plans.push(p);
  save(); render();
});

function eraseAll() {
  if (!window.confirm(t("data.erase_confirm"))) return;
  const fromLock = !$("#lock-panel").hidden;
  localStorage.removeItem(KEY);
  localStorage.removeItem(LANG_KEY);
  saving = saving.then(() => localStorage.removeItem(KEY)); // also after any write still queued
  state = empty(); vkey = null; current = null;
  $("#invite-text").value = "";
  $("#invite-panel").hidden = true; $("#reflect-panel").hidden = true; stopTimer(null);
  showApp();
  say("#protect-status", "data.erased");
  if (fromLock) $("#h-plan").focus();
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
  $("#unlock-form").elements.passphrase.focus();
}

$("#unlock-form").addEventListener("submit", async (ev) => {
  ev.preventDefault();
  const input = ev.target.elements.passphrase, btn = ev.target.querySelector("button");
  btn.disabled = true; say("#unlock-error", null); btn.textContent = t("lock.unlocking");
  try {
    const { data, key } = await vault.open(readRaw(), input.value);
    state = clean(data); vkey = key; input.value = "";
    showApp();
    say("#protect-status", "protect.unlocked");
    $("#h-plan").focus();
  } catch (e) {
    say("#unlock-error", e instanceof vault.VaultError && e.message.startsWith("wrong") ? "lock.wrong" : "lock.unreadable");
    input.focus();
  } finally { btn.disabled = false; btn.textContent = t("lock.unlock"); }
});

$("#protect-form").addEventListener("submit", async (ev) => {
  ev.preventDefault();
  const f = ev.target.elements, btn = ev.target.querySelector("button");
  const issues = vault.passphraseIssues(f.pass1.value, f.pass2.value);
  say("#protect-error", issues.length ? "plan.error" : null, { list: issues.map((i) => `protect.${i}`) });
  if (issues.length) { f.pass1.focus(); return; }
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
  state = empty(); vkey = null; current = null;
  $("#invite-text").value = ""; $("#invite-panel").hidden = true; $("#reflect-panel").hidden = true; stopTimer(null);
  say("#protect-status", null);
  render();
  showLock();
});

async function checkNode() {
  const el = $("#node-status");
  delete el.dataset.i18n;
  try {
    const m = await (await fetch("node.manifest.json", { cache: "no-store" })).json();
    const errs = manifestErrors(m);
    if (errs.length) say("#node-status", "node.failed", { errors: errs.join("; ") });
    else say("#node-status", "node.ok", { ttl: m.privacy_policy.transient_contact_ttl_seconds });
    el.dataset.ok = String(!errs.length);
  } catch {
    say("#node-status", "node.unreadable");
    el.dataset.ok = "false";
  }
}

function start() {
  const raw = readRaw();
  if (vault.isEnvelope(raw)) showLock();
  else { state = clean(raw); showApp(); }
}

// Offline support (beta 0.2): cache the app so it opens with no connection. Data stays in localStorage.
async function registerOffline() {
  if (!("serviceWorker" in navigator) || !window.isSecureContext) return;
  try {
    await navigator.serviceWorker.register("sw.js");
    await navigator.serviceWorker.ready;
    say("#offline-status", "offline.ready");
  } catch {
    say("#offline-status", null);
  }
}

S = await loadStrings(pickLanguage(localStorage.getItem(LANG_KEY), navigator.languages || [navigator.language]));
applyStrings();
start();
checkNode();
registerOffline();
