# SPDX-License-Identifier: MIT
# Contributor: Grok (Grokbot), 2026-12-08. Beta 0.4 "what's in my hands" reflection and the optional
# writing timer, in headless Chrome:
# 1. The two optional questions are saved with the reflection; nothing about the timer is stored.
# 2. Timer (10 or 20 minutes, Playwright's fake clock): counts down, stop works, "time is up" is
#    announced without moving focus away from someone who is writing, and it stops on save,
#    lock and erase.
# 3. Encrypted at rest when the passphrase lock is on (checked by decrypting in Python), and
#    "Erase everything" removes it.
# 4. Translation: every new string comes from the strings files (pseudo-locale), Spanish at 320 px
#    has no sideways scroll, clipped text or small tap targets, and axe-core finds no WCAG A/AA
#    violations in English or Spanish, desktop or phone. The Spanish text needs native review [VERIFY].
# Run: (cd apps/screen-to-room/tests && npm ci) && python3 apps/screen-to-room/tests/reflect_browser_test.py
import json
import pathlib
import sys
import threading

from playwright.sync_api import sync_playwright

APP = pathlib.Path(__file__).resolve().parents[1]
REPO = APP.parents[1]
sys.path.insert(0, str(APP))
from s2r import vault  # noqa: E402
from s2r.server import make_server  # noqa: E402

AXE = APP / "tests" / "node_modules" / "axe-core" / "axe.min.js"
if not AXE.exists():
    sys.exit("axe-core missing: run `npm ci` in apps/screen-to-room/tests")
TAGS = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"]
EN = json.loads((APP / "web/i18n/en.json").read_text(encoding="utf-8"))
ES = json.loads((APP / "web/i18n/es.json").read_text(encoding="utf-8"))
SHOT = REPO / "screenshots-out"
SHOT.mkdir(exist_ok=True)
PASS = "a long test passphrase"
OUTSIDE = "The bus was late and it rained"
MINE = "Leave ten minutes earlier"
USER = ["Lake walk", "Lago", OUTSIDE, MINE, "Same walk next month"]
checks, info, errs, reqs, scans = {}, {}, [], [], {}


def ok(name, cond, detail=None):
    checks[name] = bool(cond)
    if detail is not None:
        info[name] = detail


def ready(pg):
    pg.wait_for_function("() => document.querySelector('#node-status').dataset.ok !== undefined")


def open_reflection(pg, title="Lake walk"):
    pg.fill("input[name=title]", title)
    pg.fill("input[name=when1]", "2026-12-18T09:30")
    pg.click("#plan-form button[type=submit]")
    pg.wait_for_selector("#invite-panel:not([hidden])")
    pg.click("#plans li:last-child button >> nth=1")  # "It happened"
    pg.wait_for_selector("#reflect-panel:not([hidden])")


def fill_answers(pg):
    pg.fill("textarea[name=outside]", OUTSIDE)
    pg.fill("textarea[name=mine]", MINE)
    pg.fill("input[name=next]", "Same walk next month")


def save_reflection(pg):
    pg.click("#reflect-form button[type=submit]")
    pg.wait_for_selector("#reflect-panel[hidden]", state="attached")
    pg.evaluate("window.__saved()")


def store(pg):
    return pg.evaluate("localStorage.getItem('s2r.v1')")


def timer_state(pg):
    return pg.evaluate("""() => ({ display: document.querySelector('#timer-display').textContent,
      status: document.querySelector('#timer-status').textContent,
      stop: !document.querySelector('#timer-stop').hidden,
      start: !document.querySelector('#timer-10').hidden && !document.querySelector('#timer-20').hidden,
      focus: document.activeElement.id || document.activeElement.name || document.activeElement.tagName })""")


def axe(pg, label):
    res = pg.evaluate("""async (tags) => { const r = await axe.run(document, { runOnly: { type: 'tag', values: tags }, resultTypes: ['violations'] });
      return { v: r.violations.map(v => ({ id: v.id, nodes: v.nodes.map(n => n.target.join(' ')).slice(0, 4) })), p: r.passes.length }; }""", TAGS)
    scans[label] = {"violations": len(res["v"]), "rules_passed": res["p"]}
    ok(f"axe_{label}", not res["v"], res["v"] or None)


def pseudo():
    def wrap(k, v):
        if k in ("time.clock", "list.sep"):
            return v
        return [f"⟦{x}⟧" for x in v] if isinstance(v, list) else f"⟦{v}⟧"
    out = {k: wrap(k, v) for k, v in EN.items() if k != "_meta"}
    out["_meta"] = dict(EN["_meta"], language="es")
    return json.dumps(out, ensure_ascii=False)


LEAKS_JS = """(user) => {
  const strip = (s) => { let prev; s = String(s); for (const u of user) s = s.split(u).join('');
    do { prev = s; s = s.replace(/⟦[^⟦⟧]*⟧/g, ''); } while (s !== prev); return s; };
  const bad = (s) => /\\p{L}/u.test(strip(s));
  const out = [];
  const visible = (el) => el && el.offsetParent !== null && !el.closest('[hidden]');
  const w = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  for (let n; (n = w.nextNode());) {
    const el = n.parentElement;
    if (!n.textContent.trim() || !visible(el) || el.closest('#lang-select') || el.tagName === 'SCRIPT') continue;
    if (bad(n.textContent)) out.push(['text', el.tagName, n.textContent.trim().slice(0, 60)]);
  }
  for (const el of document.querySelectorAll('[placeholder], [aria-label], [title]')) {
    if (!visible(el)) continue;
    for (const a of ['placeholder', 'aria-label', 'title']) if (el.hasAttribute(a) && bad(el.getAttribute(a))) out.push([a, el.tagName, el.getAttribute(a)]);
  }
  return out; }"""

CLIPPED_JS = """() => { const out = [];
  for (const el of document.querySelectorAll('button, label, legend, h1, h2, h3, p, li, select, .tag')) {
    if (el.offsetParent === null || el.closest('[hidden]')) continue;
    if (el.scrollWidth > el.clientWidth + 1) out.push(`${el.tagName} "${el.textContent.trim().slice(0, 30)}" ${el.scrollWidth}>${el.clientWidth}`);
  } return out; }"""
SMALL_JS = """() => { const out = [];
  for (const el of document.querySelectorAll('#reflect-panel button, #reflect-panel input, #reflect-panel textarea')) {
    if (el.closest('[hidden]') || el.offsetParent === null) continue;
    const r = el.getBoundingClientRect();
    if (r.width < 44 || r.height < 44) out.push(`${el.tagName} "${(el.textContent || '').trim().slice(0, 20)}" ${Math.round(r.width)}x${Math.round(r.height)}`);
  } return out; }"""

httpd = make_server(0)
port = httpd.server_address[1]
threading.Thread(target=httpd.serve_forever, daemon=True).start()
URL = f"http://127.0.0.1:{port}/"
PHONE = dict(viewport={"width": 320, "height": 640}, device_scale_factor=2, is_mobile=True, has_touch=True,
             user_agent="Mozilla/5.0 (Linux; Android 15; Pixel 9) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Mobile Safari/537.36")


def new_page(b, clock=False, **kw):
    ctx = b.new_context(timezone_id="America/Chicago", service_workers="block", **kw)
    pg = ctx.new_page()
    pg.on("console", lambda m: errs.append((m.type, m.text)) if m.type in ("error", "warning") else None)
    pg.on("pageerror", lambda e: errs.append(("pageerror", str(e))))
    pg.on("request", lambda r: reqs.append(r.url))
    pg.on("dialog", lambda d: d.accept())
    if clock:
        pg.clock.install()
    return ctx, pg


with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox"])

    # ---- 1 + 2. answers saved, timer behaviour (English, desktop, fake clock) -----------------
    ctx, pg = new_page(b, clock=True, locale="en-US", viewport={"width": 1000, "height": 900})
    pg.goto(URL)
    ready(pg)
    open_reflection(pg)
    ok("hands_questions_shown", pg.inner_text("fieldset.hands legend") == EN["hands.legend"]
       and EN["hands.outside"] in pg.inner_text("fieldset.hands") and EN["hands.mine"] in pg.inner_text("fieldset.hands"))
    s0 = timer_state(pg)
    ok("timer_idle_shows_two_start_buttons_only", s0["start"] and not s0["stop"] and s0["display"] == "", s0)
    before = store(pg)
    pg.click("#timer-10")
    s1 = timer_state(pg)
    ok("timer_10_starts_at_10_00_and_focus_moves_to_pause", s1["display"] == "10:00 left" and s1["stop"] and not s1["start"]
       and s1["focus"] == "timer-pause" and s1["status"] == "Timer started: 10 minutes. Write freely.", s1)
    pg.clock.run_for(60_000)
    ok("timer_counts_down", timer_state(pg)["display"] == "9:00 left", timer_state(pg)["display"])
    pg.focus("textarea[name=mine]")
    pg.keyboard.type("writing while the timer runs")
    ok("timer_stores_nothing", store(pg) == before, [before, store(pg)])
    pg.clock.run_for(540_000)
    s2 = timer_state(pg)
    ok("time_up_announced_without_moving_focus", s2["status"] == EN["timer.done"] and s2["display"] == "0:00 left"
       and s2["start"] and not s2["stop"] and s2["focus"] == "mine", s2)
    pg.clock.run_for(5_000)
    ok("timer_really_stopped_after_time_up", timer_state(pg)["display"] == "0:00 left")  # beta 0.5: it rests at 0:00
    pg.click("#timer-20")
    ok("timer_20_starts_at_20_00", timer_state(pg)["display"] == "20:00 left")
    pg.click("#timer-stop")
    s3 = timer_state(pg)
    ok("stop_announces_and_returns_focus_to_start", s3["status"] == EN["timer.stopped"] and s3["display"] == ""
       and s3["focus"] == "timer-10", s3)
    pg.click("#timer-10")
    fill_answers(pg)
    save_reflection(pg)
    data = json.loads(store(pg))
    r = data["reflections"][-1]
    ok("answers_saved_with_reflection", r.get("outside_control") == OUTSIDE and r.get("in_my_hands") == MINE, r)
    ok("reflection_has_no_timer_or_score_fields", set(r) == {"id", "plan_id", "date", "noticed", "outside_control",
                                                             "in_my_hands", "next_offline_step"}, sorted(r))
    ok("saving_stops_the_timer", timer_state(pg)["display"] == "" and not timer_state(pg)["stop"])
    pg.click("#plans li:last-child button >> nth=1")
    pg.wait_for_selector("#reflect-panel:not([hidden])")
    ok("reopened_reflection_starts_blank", pg.input_value("textarea[name=outside]") == "" and pg.input_value("textarea[name=mine]") == "")
    pg.click("#timer-10")
    pg.click("#wipe")
    pg.evaluate("window.__saved()")
    ok("erase_stops_timer_and_removes_answers", pg.evaluate("localStorage.length") == 0 and timer_state(pg)["display"] == ""
       and pg.is_hidden("#reflect-panel"))
    ctx.close()

    # ---- 3. encrypted at rest, then erased ---------------------------------------------------
    ctx, pg = new_page(b, locale="en-US", viewport={"width": 1000, "height": 900})
    pg.goto(URL)
    ready(pg)
    pg.fill("input[name=pass1]", PASS)
    pg.fill("input[name=pass2]", PASS)
    pg.click("#protect-form button[type=submit]")
    pg.wait_for_selector("#protect-on:not([hidden])", timeout=30000)
    open_reflection(pg)
    pg.click("#timer-10")
    fill_answers(pg)
    save_reflection(pg)
    raw = store(pg)
    env = json.loads(raw)
    ok("answers_not_in_storage_as_plaintext", vault.is_envelope(env) and OUTSIDE not in raw and MINE not in raw
       and "outside_control" not in raw and "in_my_hands" not in raw)
    dec, _ = vault.open_envelope(env, PASS)
    ok("answers_decrypt_in_python", dec["reflections"][-1]["outside_control"] == OUTSIDE
       and dec["reflections"][-1]["in_my_hands"] == MINE)
    pg.click("#plans li:last-child button >> nth=1")
    pg.wait_for_selector("#reflect-panel:not([hidden])")
    pg.click("#timer-10")
    pg.click("#lock-now")
    pg.wait_for_selector("#lock-panel:not([hidden])")
    ok("locking_stops_timer", timer_state(pg)["display"] == "" and pg.is_hidden("#reflect-panel"))
    pg.fill("input[name=passphrase]", PASS)
    pg.click("#unlock-form button[type=submit]")
    pg.wait_for_selector("#app-sections:not([hidden])", timeout=30000)
    ok("unlocked_plan_still_marked_reflected", EN["plans.reflected"] in pg.inner_text("#plans"))
    pg.reload()
    pg.wait_for_selector("#lock-panel:not([hidden])")
    pg.click("#forgot summary")  # beta 0.5: erase sits behind "Forgot your passphrase?"
    pg.click("#wipe-locked")
    pg.wait_for_selector("#app-sections:not([hidden])")
    pg.evaluate("window.__saved()")
    ok("erase_from_lock_screen_removes_encrypted_answers", pg.evaluate("localStorage.length") == 0)
    ctx.close()

    # ---- 4a. pseudo-locale: no hard-coded strings in the new UI ------------------------------
    ctx, pg = new_page(b, clock=True, locale="es-ES", viewport={"width": 1000, "height": 900})
    ctx.route("**/i18n/es.json", lambda rt: rt.fulfill(status=200, content_type="application/json; charset=utf-8", body=pseudo()))
    pg.goto(URL)
    ready(pg)
    found = {}
    open_reflection(pg, "Lago")
    ok("pseudo_locale_active", pg.inner_text("fieldset.hands legend").startswith("⟦"))
    found["reflect_open"] = pg.evaluate(LEAKS_JS, USER)
    pg.click("#timer-10")
    found["timer_running"] = pg.evaluate(LEAKS_JS, USER)
    pg.click("#timer-stop")
    found["timer_stopped"] = pg.evaluate(LEAKS_JS, USER)
    pg.click("#timer-20")
    pg.clock.run_for(1_200_000)
    found["timer_done"] = pg.evaluate(LEAKS_JS, USER)
    fill_answers(pg)
    save_reflection(pg)
    found["reflection_saved"] = pg.evaluate(LEAKS_JS, USER)
    bad = {k: v for k, v in found.items() if v}
    ok("pseudo_locale_no_hard_coded_strings_in_5_states", not bad and len(found) == 5, bad or sorted(found))
    ctx.close()

    # ---- 4b. Spanish on a 320 px phone -------------------------------------------------------
    ctx, pg = new_page(b, clock=True, locale="es-MX", **PHONE)
    pg.goto(URL)
    ready(pg)
    open_reflection(pg, "Lago")
    ok("es_hands_and_timer_strings", pg.inner_text("fieldset.hands legend") == ES["hands.legend"]
       and pg.inner_text("fieldset.timer legend") == ES["timer.legend"])
    lay = {"reflect_open": {"w": pg.evaluate("document.documentElement.scrollWidth"), "clipped": pg.evaluate(CLIPPED_JS), "small": pg.evaluate(SMALL_JS)}}
    pg.tap("#timer-10")
    ok("es_timer_running_text", timer_state(pg)["display"] == "Quedan 10:00"
       and timer_state(pg)["status"] == "Temporizador en marcha: 10 minutos. Escribe libremente.", timer_state(pg))
    lay["timer_running"] = {"w": pg.evaluate("document.documentElement.scrollWidth"), "clipped": pg.evaluate(CLIPPED_JS), "small": pg.evaluate(SMALL_JS)}
    pg.locator("fieldset.timer").screenshot(path=str(SHOT / "s2r_es_320_writing_timer.png"))
    pg.screenshot(path=str(SHOT / "s2r_es_320_reflect_hands.png"), full_page=True)
    ok("es_320_no_horizontal_scroll", all(v["w"] <= 320 for v in lay.values()), {k: v["w"] for k, v in lay.items()})
    ok("es_320_no_clipped_text", not any(v["clipped"] for v in lay.values()), {k: v["clipped"] for k, v in lay.items() if v["clipped"]} or None)
    ok("es_320_tap_targets_at_least_44px", not any(v["small"] for v in lay.values()), {k: v["small"] for k, v in lay.items() if v["small"]} or None)
    ctx.close()

    # ---- 4c. axe-core, English and Spanish, desktop and phone ---------------------------------
    for lang in ("en", "es"):
        for prefix, prof in (("desktop", dict(viewport={"width": 1100, "height": 900})), ("phone", PHONE)):
            ctx, pg = new_page(b, clock=True, locale="en-US" if lang == "en" else "es-ES", **prof)
            ctx.add_init_script(path=str(AXE))  # test harness only; the app's CSP is unchanged
            pg.goto(URL)
            ready(pg)
            open_reflection(pg)
            pg.click("#timer-10")
            axe(pg, f"{lang}_{prefix}_timer_running")
            pg.clock.run_for(600_000)
            axe(pg, f"{lang}_{prefix}_time_up")
            ok(f"{lang}_{prefix}_html_lang", pg.evaluate("document.documentElement.lang") == lang)
            ctx.close()
    b.close()

httpd.shutdown()
external = [u for u in reqs if not u.startswith(f"http://127.0.0.1:{port}/") and not u.startswith(("blob:", "data:"))]
ok("no_external_requests", not external, external)
unexpected = [e for e in errs if "Service Worker registration blocked" not in e[1]]
ok("no_console_errors", not unexpected, unexpected)
out = {"axe_tags": TAGS, "scans": scans, "checks": checks, "passed": sum(checks.values()), "total": len(checks), "info": info,
       "screenshots": sorted(str(f) for f in SHOT.glob("s2r_es_320_*reflect*.png")) + sorted(str(f) for f in SHOT.glob("s2r_es_320_writing_timer.png"))}
print(json.dumps(out, indent=1, ensure_ascii=False))
sys.exit(0 if all(checks.values()) else 1)
