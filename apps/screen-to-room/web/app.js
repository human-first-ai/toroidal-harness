// SPDX-License-Identifier: MIT
// Contributor: Grok (Grokbot). Web UI for the Screen-to-Room alpha. localStorage only.
import { inviteText, ics, humanTime, TransientContact, manifestErrors, planErrors, reflectionErrors, newId, STEP_WORDS, detectPlatform } from "./core.mjs";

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

function load() {
  try {
    const d = JSON.parse(localStorage.getItem(KEY) || "null");
    if (d && d.version === 1 && Array.isArray(d.plans) && Array.isArray(d.reflections)) {
      const plans = d.plans.filter((p) => planErrors(p).length === 0);
      const reflections = d.reflections.filter((r) => reflectionErrors(r).length === 0);
      return { version: 1, plans, reflections };
    }
  } catch { /* fall through */ }
  return { version: 1, plans: [], reflections: [] };
}
function save(d) { localStorage.setItem(KEY, JSON.stringify(d)); }
const today = () => new Date().toLocaleDateString("en-CA");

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
  p.status = status; save(d); render();
  if (status === "happened") openReflect(id);
}

function openInvite(id) {
  const p = load().plans.find((x) => x.id === id);
  current = id;
  $("#invite-text").value = inviteText(p);
  $("#sms-status").textContent = "";
  $("#invite-panel").hidden = false;
  $("#invite-panel").scrollIntoView({ behavior: "smooth" });
}

function openReflect(id) {
  current = id;
  $("#reflect-panel").hidden = false;
  $("#reflect-form").reset();
  $("#reflect-panel").scrollIntoView({ behavior: "smooth" });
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
  const d = load(); d.plans.push(plan); save(d);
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
  const d = load(); d.reflections.push(r); save(d);
  $("#reflect-panel").hidden = true; render();
});

$("#load-sample").addEventListener("click", () => {
  const d = load();
  for (const p of SAMPLE.plans) if (!d.plans.some((x) => x.id === p.id)) d.plans.push(p);
  save(d); render();
});

$("#wipe").addEventListener("click", () => {
  if (!window.confirm("Erase all plans and reflections stored in this browser?")) return;
  localStorage.removeItem(KEY);
  $("#invite-panel").hidden = true; $("#reflect-panel").hidden = true; render();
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

render();
checkNode();
