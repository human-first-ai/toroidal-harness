// SPDX-License-Identifier: MIT
// Contributor: Grok (Grokbot). Web UI for Screen-to-Room. localStorage only.
// Beta 0.2: the store can be passphrase-encrypted (vault.mjs). The decrypted data lives only in
// memory (`state`); every save re-encrypts it with a fresh IV while the lock is on.
import { inviteText, ics, humanTime, TransientContact, manifestErrors, planErrors, reflectionErrors, newId, STEP_WORDS, detectPlatform } from "./core.mjs";
import * as vault from "./vault.mjs";

const KEY = "s2r.v1";
const $ = (s) => document.querySelector(s);
const SAMPLE = {
  version: 1,
  plans: [
    { id: "a1b2c3d4e5f6", title: "Coffee and a walk", offline_step: "in_person", place: "The park by the library [sample]",
      options: ["2026-12-12T09:30", "2026-12-13T10:00"], duration_minutes: 60, status: "planned", created: "2026-12-07" },
    { id: "0f9e8d7c6b5a", title: "Catch-up call", offline_step: "phone_call", options: ["2026-12-09T19:00"],
      duration_minutes: 30, status: "happened", created: "2026-12-05" },
  ],
  reflections: [],
};
let current = null; // id of the plan shown in the invite / reflect panels
let state = empty(); // decrypted store, in memory only
let vkey = null;     // derived key while the passphrase lock is on and unlocked
let saving = Promise.resolve();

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
  }).catch((e) => { $("#protect-status").textContent = "Could not save: " + e.message; });
  return saving;
}
window.__saved = () => saving; // lets tests wait for the last write
const today = () => new Date().toLocaleDateString("en-CA");
const motion = () => (matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth");
function showPanel(sel) {
  const panel = $(sel);
  panel.hidden = false;
  panel.scrollIntoView({ behavior: motion() });
  panel.querySelector("h2").focus({ preventScroll: true });
}

function render() {
  const d = load();
  const list = $("#plans");
  list.replaceChildren();
  if (!d.plans.length) {
    const li = document.createElement("li"); li.className = "hint"; li.textContent = "No plans yet."; list.append(li);
  }
  const reflected = new Set(d.reflections.map((r) => r.plan_id));
  for (const p of d.plans) {
    const li = document.createElement("li");
    li.dataset.id = p.id;
    const t = document.createElement("div"); t.className = "title"; t.textContent = p.title;
    const m = document.createElement("div"); m.className = "meta";
    const status = { planned: "Planned", happened: "Happened", not_this_time: "Not this time" }[p.status];
    m.textContent = `${status} · ${STEP_WORDS[p.offline_step]} · ${p.options.map(humanTime).join(" / ")}${p.place ? " · " + p.place : ""}${reflected.has(p.id) ? " · reflected" : ""}`;
    const row = document.createElement("div"); row.className = "row";
    const btn = (label, fn, cls) => { const b = document.createElement("button"); b.type = "button"; b.textContent = label; if (cls) b.className = cls; b.addEventListener("click", fn); row.append(b); };
    btn("Invite", () => openInvite(p.id));
    if (p.status === "planned") {
      btn("It happened", () => setStatus(p.id, "happened"), "secondary");
      btn("Not this time", () => setStatus(p.id, "not_this_time"), "secondary");
    }
    if (p.status === "happened") btn("Reflect", () => openReflect(p.id), "secondary");
    li.append(t, m, row);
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
  $("#invite-text").value = inviteText(p);
  $("#sms-status").textContent = "";
  showPanel("#invite-panel");
}

function openReflect(id) {
  current = id;
  $("#reflect-form").reset();
  showPanel("#reflect-panel");
}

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
  const errs = planErrors(plan);
  $("#plan-error").textContent = errs.length ? "Please check: " + errs.join("; ") : "";
  if (errs.length) return;
  const d = load(); d.plans.push(plan); save();
  ev.target.reset(); render(); openInvite(plan.id);
});

$("#copy-invite").addEventListener("click", async () => {
  try { await navigator.clipboard.writeText($("#invite-text").value); $("#sms-status").textContent = "Copied."; }
  catch { $("#invite-text").select(); $("#sms-status").textContent = "Select and copy the text above."; }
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
  let contact;
  try { contact = new TransientContact(input.value); }
  catch (e) { $("#sms-status").textContent = e.message; return; }
  finally { input.value = ""; } // the field is cleared whatever happens
  let link = contact.handOff($("#invite-text").value, detectPlatform(navigator.userAgent, navigator.maxTouchPoints));
  $("#sms-status").textContent = contact.purged ? "Opening your messages app. The number has been cleared." : "";
  window.__lastHandOff = { purged: contact.purged, scheme: link.split(":")[0] }; // for tests; no number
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
  const errs = reflectionErrors(r);
  $("#reflect-error").textContent = errs.length ? "Please add the next offline step." : "";
  if (errs.length) return;
  const d = load(); d.reflections.push(r); save();
  $("#reflect-panel").hidden = true; render();
  // The focused form just disappeared: put focus somewhere sensible and say what happened.
  $("#h-plans").focus();
  $("#plans-status").textContent = "Reflection saved. Next offline step: " + r.next_offline_step;
});

$("#load-sample").addEventListener("click", () => {
  const d = load();
  for (const p of SAMPLE.plans) if (!d.plans.some((x) => x.id === p.id)) d.plans.push(p);
  save(); render();
});

function eraseAll() {
  if (!window.confirm("Erase all plans and reflections stored in this browser?")) return;
  const fromLock = !$("#lock-panel").hidden;
  localStorage.removeItem(KEY);
  saving = saving.then(() => localStorage.removeItem(KEY)); // also after any write still queued
  state = empty(); vkey = null; current = null;
  $("#invite-text").value = "";
  $("#invite-panel").hidden = true; $("#reflect-panel").hidden = true;
  showApp();
  $("#protect-status").textContent = "Everything stored in this browser was erased.";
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
  btn.disabled = true; $("#unlock-error").textContent = ""; btn.textContent = "Unlocking…";
  try {
    const { data, key } = await vault.open(readRaw(), input.value);
    state = clean(data); vkey = key; input.value = "";
    showApp();
    $("#protect-status").textContent = "Unlocked.";
    $("#h-plan").focus();
  } catch (e) {
    $("#unlock-error").textContent = e instanceof vault.VaultError && e.message.startsWith("wrong")
      ? "That passphrase did not unlock your data. Try again." : "This data could not be read: " + e.message;
    input.focus();
  } finally { btn.disabled = false; btn.textContent = "Unlock"; }
});

$("#protect-form").addEventListener("submit", async (ev) => {
  ev.preventDefault();
  const f = ev.target.elements, btn = ev.target.querySelector("button");
  const errs = vault.passphraseErrors(f.pass1.value, f.pass2.value);
  $("#protect-error").textContent = errs.length ? "Please check: " + errs.join("; ") : "";
  if (errs.length) { f.pass1.focus(); return; }
  btn.disabled = true;
  try {
    vkey = await vault.newKey(f.pass1.value);
    f.pass1.value = ""; f.pass2.value = "";
    await save();
    showApp();
    $("#protect-status").textContent = "Passphrase lock is on. Your data is now encrypted in this browser.";
    $("#lock-now").focus();
  } finally { btn.disabled = false; }
});

$("#protect-remove").addEventListener("click", async () => {
  if (!window.confirm("Turn off the passphrase lock and store your data unencrypted in this browser?")) return;
  vkey = null;
  await save();
  showApp();
  $("#protect-status").textContent = "Passphrase lock is off. Your data is stored unencrypted in this browser.";
  $("#protect-form").elements.pass1.focus();
});

$("#lock-now").addEventListener("click", async () => {
  await saving;
  state = empty(); vkey = null; current = null;
  $("#invite-text").value = ""; $("#invite-panel").hidden = true; $("#reflect-panel").hidden = true;
  $("#protect-status").textContent = "";
  render();
  showLock();
});

async function checkNode() {
  const el = $("#node-status");
  try {
    const m = await (await fetch("node.manifest.json", { cache: "no-store" })).json();
    const errs = manifestErrors(m);
    el.textContent = errs.length
      ? "This device's rules failed their check: " + errs.join("; ")
      : `Device rules checked: no scoring or ranking, notes stay on this device, phone numbers cleared right after use (kept ${m.privacy_policy.transient_contact_ttl_seconds} s).`;
    el.dataset.ok = String(!errs.length);
  } catch {
    el.textContent = "Could not read this device's rules. Start the app with: python3 apps/screen-to-room/s2r.py serve";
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
    $("#offline-status").textContent = "Saved for offline use: this page also opens without a connection.";
  } catch {
    $("#offline-status").textContent = "";
  }
}

start();
checkNode();
registerOffline();
