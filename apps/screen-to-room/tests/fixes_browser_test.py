# SPDX-License-Identifier: MIT
# Contributor: Grok (Grokbot), 2026-12-08. Beta 0.4 fixes from beta round 1 (Tier 1), in headless Chrome:
# per-plan button names, undo with focus and announcements, one calendar file per option with the
# plan's time zone, the growing invite box, the title warning, per-field errors linked to their
# inputs, focus-ring and border contrast, the 200% zoom layout, plain wording, the language kept
# after erase, and the writing timer (off until started, pause/resume, coarse announcements only).
# axe-core scans the new states in English and Spanish. The Spanish text needs native review [VERIFY].
# Run: (cd apps/screen-to-room/tests && npm ci) && python3 apps/screen-to-room/tests/fixes_browser_test.py
import json
import pathlib
import re
import sys
import threading

from playwright.sync_api import sync_playwright

APP = pathlib.Path(__file__).resolve().parents[1]
REPO = APP.parents[1]
sys.path.insert(0, str(APP))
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
checks, info, errs, reqs, scans, dialogs = {}, {}, [], [], {}, []
DIALOG = {"accept": True}


def ok(name, cond, detail=None):
    checks[name] = bool(cond)
    if detail is not None:
        info[name] = detail


def fmt(s, **kw):
    return re.sub(r"\{(\w+)\}", lambda m: str(kw.get(m.group(1), m.group(0))), s)


def ready(pg):
    pg.wait_for_function("() => document.querySelector('#node-status').dataset.ok !== undefined")


def axe(pg, label):
    res = pg.evaluate("""async (tags) => { const r = await axe.run(document, { runOnly: { type: 'tag', values: tags }, resultTypes: ['violations'] });
      return { v: r.violations.map(v => ({ id: v.id, nodes: v.nodes.map(n => n.target.join(' ')).slice(0, 4) })), p: r.passes.length }; }""", TAGS)
    scans[label] = {"violations": len(res["v"]), "rules_passed": res["p"]}
    ok(f"axe_{label}", not res["v"], res["v"] or None)


def on_dialog(d):
    dialogs.append(d.message)
    d.accept() if DIALOG["accept"] else d.dismiss()


def new_page(b, clock=False, **kw):
    kw.setdefault("timezone_id", "America/Chicago")
    ctx = b.new_context(service_workers="block", accept_downloads=True, **kw)
    ctx.add_init_script(path=str(AXE))  # test harness only; the app's CSP is unchanged
    pg = ctx.new_page()
    pg.on("console", lambda m: errs.append((m.type, m.text)) if m.type in ("error", "warning") else None)
    pg.on("pageerror", lambda e: errs.append(("pageerror", str(e))))
    pg.on("request", lambda r: reqs.append(r.url))
    pg.on("dialog", on_dialog)
    if clock:
        pg.clock.install()
    return ctx, pg


def store(pg):
    pg.evaluate("window.__saved()")
    return json.loads(pg.evaluate("localStorage.getItem('s2r.v1')") or "null")


def active(pg):
    return pg.evaluate("document.activeElement.id || document.activeElement.name || document.activeElement.tagName")


def plan(pg, title, whens=("2026-12-18T18:30",), people=""):
    pg.fill("input[name=title]", title)
    for i, w in enumerate(whens, 1):
        pg.fill(f"input[name=when{i}]", w)
    pg.fill("input[name=people]", people)
    pg.click("#plan-form button[type=submit]")


def lum(rgb):
    c = [int(x) / 255 for x in re.findall(r"\d+", rgb)[:3]]
    c = [x / 12.92 if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4 for x in c]
    return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]


def contrast(a, b):
    la, lb = lum(a), lum(b)
    return round((max(la, lb) + 0.05) / (min(la, lb) + 0.05), 2)


httpd = make_server(0)
port = httpd.server_address[1]
threading.Thread(target=httpd.serve_forever, daemon=True).start()
URL = f"http://127.0.0.1:{port}/"
PHONE = dict(viewport={"width": 320, "height": 640}, device_scale_factor=2, is_mobile=True, has_touch=True)

with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox"])

    # ---- 1. plan list: names, undo, focus and announcements ------------------------------------
    ctx, pg = new_page(b, viewport={"width": 1100, "height": 900})
    pg.goto(URL)
    ready(pg)
    node = pg.inner_text("#node-status")
    ok("plain_wording_device_rules", "never saved" in node and "kept" not in node and " s)" not in node, node)
    ok("notices_on_load_are_not_live_regions", pg.get_attribute("#node-status", "role") is None
       and pg.get_attribute("#offline-status", "role") is None)
    pg.click("#load-sample")
    ok("load_sample_is_announced", pg.inner_text("#plans-status") == EN["data.sample_loaded"], pg.inner_text("#plans-status"))
    btns = pg.evaluate("""() => [...document.querySelectorAll('#plans button')].map(b => ({ text: b.textContent, name: b.getAttribute('aria-label'),
      title: b.closest('li').querySelector('h3').textContent }))""")
    names = [x["name"] for x in btns]
    ok("plan_buttons_have_unique_names_with_the_plan_title", len(names) == len(set(names)) and all(x["title"] in x["name"] for x in btns), names)
    ok("plan_button_names_start_with_the_visible_label", all(x["name"].startswith(x["text"]) for x in btns))
    ok("plan_titles_are_headings", pg.locator("#plans li h3").count() == 2)

    coffee = "Coffee and a walk"
    pg.click(f"#plans button[aria-label='Not this time: {coffee}']")
    ok("not_this_time_keeps_focus_on_the_plan", active(pg) == "plan-a1b2c3d4e5f6", active(pg))
    ok("not_this_time_is_announced_with_undo_hint", pg.inner_text("#plans-status") == fmt(EN["status.now_not_this_time"], title=coffee))
    ok("undo_button_offered", pg.locator(f"#plans button[aria-label='Back to planned: {coffee}']").count() == 1)
    pg.click(f"#plans button[aria-label='Back to planned: {coffee}']")
    ok("undo_returns_to_planned", store(pg)["plans"][0]["status"] == "planned" and active(pg) == "plan-a1b2c3d4e5f6"
       and pg.inner_text("#plans-status") == fmt(EN["status.now_planned"], title=coffee))
    # A plan whose times are all still ahead asks first; saying no changes nothing.
    DIALOG["accept"] = False
    pg.click(f"#plans button[aria-label='It happened: {coffee}']")
    ok("future_plan_asks_before_it_happened", dialogs[-1:] == [EN["status.future_confirm"]] and store(pg)["plans"][0]["status"] == "planned"
       and not [k for k in store(pg).get("keepsakes", []) if k["plan_id"] == "a1b2c3d4e5f6"])  # the "happened" sample has its own (beta 0.5)
    DIALOG["accept"] = True
    pg.click(f"#plans button[aria-label='It happened: {coffee}']")
    pg.wait_for_selector("#reflect-panel:not([hidden])")
    st = store(pg)
    ok("it_happened_weaves_one_keepsake", st["plans"][0]["status"] == "happened"
       and len([k for k in st["keepsakes"] if k["plan_id"] == "a1b2c3d4e5f6"]) == 1 and active(pg) == "h-reflect"
       and pg.inner_text("#plans-status") == fmt(EN["status.now_happened"], title=coffee))
    pg.click(f"#plans button[aria-label='Back to planned: {coffee}']")
    ok("undo_happened_removes_its_keepsake", not [k for k in store(pg)["keepsakes"] if k["plan_id"] == "a1b2c3d4e5f6"] and store(pg)["plans"][0]["status"] == "planned")

    # ---- 2. invite: one calendar file per option, time zone, growing box -----------------------
    pg.click(f"#plans button[aria-label='Invite: {coffee}']")
    text = pg.input_value("#invite-text")
    ok("invite_has_year_and_time_zone", "1. Sat Dec 12, 2026, 9:30 AM" in text and "\nTime zone: Chicago (UTC-6)\n" in text, text)
    ok("one_calendar_button_per_option", pg.locator("#ics-row button.ics").count() == 2 and pg.is_visible("#ics-hint")
       and pg.inner_text("#download-ics-2") == fmt(EN["invite.ics_option"], n=2, time="Sun Dec 13, 10:00 AM"))
    files = {}
    for sel in ("#download-ics", "#download-ics-2"):
        with pg.expect_download() as dl:
            pg.click(sel)
        files[dl.value.suggested_filename] = pathlib.Path(dl.value.path()).read_text()
    f1, f2 = files.get("coffee-and-a-walk-option-1.ics", ""), files.get("coffee-and-a-walk-option-2.ics", "")
    ok("calendar_files_named_per_option", set(files) == {"coffee-and-a-walk-option-1.ics", "coffee-and-a-walk-option-2.ics"}, sorted(files))
    ok("calendar_files_carry_each_option_in_the_plan_zone", "DTSTART;TZID=America/Chicago:20261212T093000" in f1
       and "DTSTART;TZID=America/Chicago:20261213T100000" in f2 and "UID:a1b2c3d4e5f6-0@" in f1 and "UID:a1b2c3d4e5f6-1@" in f2)
    ok("calendar_file_has_vtimezone_description_and_prodid", all(x in f1 for x in ("BEGIN:VTIMEZONE", "TZID:America/Chicago", "DESCRIPTION:",
       "PRODID:-//human-first-ai//screen-to-room 0.5//EN")) and "ATTENDEE" not in f1)
    try:
        import icalendar
        import datetime as dt
        ev = list(icalendar.Calendar.from_ical(f1).walk("VEVENT"))[0]
        ok("calendar_file_parses_to_the_right_instant", ev.decoded("DTSTART").astimezone(dt.timezone.utc)
           == dt.datetime(2026, 12, 12, 15, 30, tzinfo=dt.timezone.utc))
    except ImportError:
        info["calendar_file_parses_to_the_right_instant"] = "icalendar not installed: skipped"
    plan(pg, "Long dinner plan for everyone", ("2026-12-18T18:30", "2026-12-19T18:00", "2026-12-20T12:00"), "Ana, Ben, Cara, Dee, Eli, Fay")
    pg.wait_for_selector("#invite-panel:not([hidden])")
    grow = pg.evaluate("() => { const t = document.querySelector('#invite-text'); return [t.scrollHeight, t.clientHeight]; }")
    ok("invite_box_grows_to_fit", grow[0] <= grow[1] + 2, grow)
    pg.screenshot(path=str(SHOT / "s2r_fixes_invite_multi_option.png"), full_page=True)
    plan(pg, "Café con Ñandú")
    pg.wait_for_selector("#invite-panel:not([hidden])")
    with pg.expect_download() as dl:
        pg.click("#download-ics")
    ok("accented_title_gives_a_readable_file_name", dl.value.suggested_filename == "cafe-con-nandu.ics", dl.value.suggested_filename)
    ok("one_option_invite_has_one_option_closing", pg.input_value("#invite-text").endswith("\n" + EN["invite.reply_one"]))

    # ---- 3. form: title warning, per-field errors linked and focused ---------------------------
    before = len(store(pg)["plans"])
    long = "A very long title " * 8  # 144 characters
    pg.fill("input[name=title]", long)
    ok("long_title_is_not_cut_off", len(pg.input_value("input[name=title]")) == len(long))
    ok("long_title_warns_while_typing", fmt(EN["plan.title_over"], count=len(long), max=120) == pg.inner_text("#title-count")
       and pg.inner_text("#plan-error") == fmt(EN["plan.title_over"], count=len(long), max=120), pg.inner_text("#title-count"))
    pg.fill("input[name=when1]", "2026-12-18T18:30")
    pg.click("#plan-form button[type=submit]")
    ok("long_title_error_is_on_the_field", pg.inner_text("#err-title") == fmt(EN["err.title_long"], count=len(long.strip()), max=120)
       and pg.get_attribute("input[name=title]", "aria-invalid") == "true" and "err-title" in pg.get_attribute("input[name=title]", "aria-describedby")
       and active(pg) == "title" and len(store(pg)["plans"]) == before)
    axe(pg, "en_desktop_form_errors")
    unlinked = pg.evaluate("""() => [...document.querySelectorAll('[id^="err-"]')].map((e) => e.id).filter((id) =>
        document.querySelectorAll(`input[aria-describedby~="${id}"], textarea[aria-describedby~="${id}"]`).length !== 1)""")
    ok("every_field_error_is_linked_to_exactly_one_field", unlinked == [], unlinked)
    pg.fill("input[name=title]", "Walk")
    pg.fill("input[name=when1]", "")
    pg.click("#plan-form button[type=submit]")
    ok("missing_time_error_linked_and_focused", pg.inner_text("#err-when1") == EN["err.when_missing"] and active(pg) == "when1"
       and pg.get_attribute("input[name=when1]", "aria-invalid") == "true" and pg.get_attribute("input[name=title]", "aria-invalid") is None)
    pg.click("input[name=when1]")
    pg.keyboard.type("12")  # month only: the browser reports it as incomplete, not empty
    pg.click("#plan-form button[type=submit]")
    ok("half_typed_date_says_incomplete", pg.inner_text("#err-when1") == EN["err.when_incomplete"], pg.inner_text("#err-when1"))
    pg.fill("input[name=when1]", "2026-12-18T18:30")
    pg.fill("input[name=minutes]", "5")
    pg.fill("input[name=people]", "Ana, ana@example.org")
    pg.click("#plan-form button[type=submit]")
    ok("several_errors_each_under_its_field_first_one_focused", pg.inner_text("#err-minutes") == EN["err.minutes"]
       and pg.inner_text("#err-people") == EN["err.people_email"] and active(pg) == "people"  # people comes first in the form
       and pg.inner_text("#plan-error") == EN["plan.fix"], [pg.inner_text("#err-minutes"), pg.inner_text("#err-people"), active(pg)])
    pg.fill("input[name=minutes]", "60"); pg.fill("input[name=people]", "")
    pg.click("#plan-form button[type=submit]")
    pg.wait_for_selector("#invite-panel:not([hidden])")
    ok("fixed_form_saves_and_clears_errors", len(store(pg)["plans"]) == before + 1 and pg.inner_text("#err-minutes") == ""
       and pg.get_attribute("input[name=minutes]", "aria-invalid") is None)

    # ---- 4. contrast of the focus ring and the field borders (M4) --------------------------------
    pg.focus("input[name=place]")
    ring = pg.evaluate("getComputedStyle(document.querySelector('input[name=place]')).outlineColor")
    border = pg.evaluate("getComputedStyle(document.querySelector('input[name=place]')).borderTopColor")
    page_bg = pg.evaluate("getComputedStyle(document.body).backgroundColor")
    ok("focus_ring_contrast_at_least_3_to_1", min(contrast(ring, "rgb(255,255,255)"), contrast(ring, page_bg)) >= 3,
       {"ring": ring, "white": contrast(ring, "rgb(255,255,255)"), "page": contrast(ring, page_bg)})
    ok("field_border_contrast_at_least_3_to_1", contrast(border, "rgb(255,255,255)") >= 3, {"border": border, "white": contrast(border, "rgb(255,255,255)")})

    # ---- 5. reflection error linked; unlock with an empty passphrase -------------------------------
    pg.click("#plans li:last-child button >> nth=1")  # "It happened" (asks: the time is ahead)
    pg.wait_for_selector("#reflect-panel:not([hidden])")
    pg.click("#reflect-form button[type=submit]")
    ok("reflection_error_linked_and_focused", pg.inner_text("#reflect-error") == EN["reflect.error"] and active(pg) == "next"
       and pg.get_attribute("input[name=next]", "aria-invalid") == "true")
    pg.fill("input[name=pass1]", PASS); pg.fill("input[name=pass2]", PASS)
    pg.click("#protect-form button[type=submit]")
    pg.wait_for_selector("#protect-on:not([hidden])", timeout=30000)
    pg.reload()
    pg.wait_for_selector("#lock-panel:not([hidden])")
    pg.click("#unlock-form button[type=submit]")
    ok("empty_passphrase_says_type_it", pg.inner_text("#unlock-error") == EN["lock.empty"]
       and pg.get_attribute("input[name=passphrase]", "aria-invalid") == "true")
    # ---- 6. erase keeps the language and says it cannot be undone ----------------------------------
    pg.select_option("#lang-select", "es")
    pg.wait_for_function("() => document.documentElement.lang === 'es'")
    pg.click("#forgot summary")  # beta 0.5: erase sits behind "Forgot your passphrase?"
    pg.click("#wipe-locked")
    pg.evaluate("window.__saved()")
    ok("erase_confirm_says_it_cannot_be_undone_and_backups_stay", dialogs[-1] == ES["data.erase_confirm"], dialogs[-1])
    ok("erase_keeps_only_the_language", pg.evaluate("Object.keys(localStorage)") == ["s2r.lang"]
       and pg.evaluate("document.documentElement.lang") == "es" and pg.inner_text("#protect-status") == ES["data.erased"])
    ctx.close()

    # ---- 7. 200% zoom: a 195 px wide viewport (H4) ---------------------------------------------------
    for lang in ("en", "es"):
        ctx, pg = new_page(b, viewport={"width": 195, "height": 600}, locale="en-US" if lang == "en" else "es-ES")
        pg.goto(URL)
        ready(pg)
        wide = pg.evaluate("""() => { const w = document.documentElement.clientWidth;
          return { scroll: document.documentElement.scrollWidth, w,
                   over: [...document.querySelectorAll('#plan-form input, #plan-form button')].filter(e => e.getBoundingClientRect().right > w + 0.5).map(e => e.name || e.type) }; }""")
        ok(f"{lang}_zoom_200_time_fields_fit", wide["scroll"] <= wide["w"] and not wide["over"], wide)
        pg.screenshot(path=str(SHOT / f"s2r_fixes_{lang}_zoom200.png"), full_page=True)
        ctx.close()

    # ---- 8. writing timer: off until started, pause/resume, coarse announcements ---------------------
    ctx, pg = new_page(b, clock=True, viewport={"width": 1100, "height": 900})
    pg.goto(URL)
    ready(pg)
    plan(pg, "Lake walk", ("2026-12-01T09:30",))
    pg.wait_for_selector("#invite-panel:not([hidden])")
    pg.click("#plans li:last-child button >> nth=1")
    pg.wait_for_selector("#reflect-panel:not([hidden])")
    off = pg.evaluate("() => ({ display: document.querySelector('#timer-display').textContent, pause: document.querySelector('#timer-pause').hidden, live: document.querySelector('#timer-display').getAttribute('aria-live') })")
    ok("timer_off_until_started_and_display_not_live", off == {"display": "", "pause": True, "live": "off"}, off)
    pg.evaluate("""() => { window.__said = []; new MutationObserver(() => { const t = document.querySelector('#timer-status').textContent; if (t) window.__said.push(t); })
      .observe(document.querySelector('#timer-status'), { childList: true, characterData: true, subtree: true }); }""")
    pg.click("#timer-10")
    pg.clock.run_for(120_000)
    pg.click("#timer-pause")
    frozen = pg.inner_text("#timer-display")
    pg.clock.run_for(180_000)
    ok("timer_pause_freezes_the_time", pg.inner_text("#timer-display") == frozen == fmt(EN["timer.left"], time="8:00")
       and active(pg) == "timer-resume", frozen)
    pg.click("#timer-resume")
    ok("timer_resume_continues", active(pg) == "timer-pause")
    pg.clock.run_for(480_000)
    said = pg.evaluate("window.__said")
    want = [fmt(EN["timer.started"], minutes=10), fmt(EN["timer.paused"], time="8:00"), EN["timer.resumed"], EN["timer.five_left"], EN["timer.one_left"], EN["timer.done"]]
    ok("timer_announces_only_coarse_steps", said == want, said)
    axe(pg, "en_desktop_timer_done")
    ctx.close()

    # ---- 9. axe-core on the new states, English and Spanish, desktop and phone ------------------------
    for lang in ("en", "es"):
        for prefix, prof in (("desktop", dict(viewport={"width": 1100, "height": 900})), ("phone", PHONE)):
            ctx, pg = new_page(b, locale="en-US" if lang == "en" else "es-ES", **prof)
            pg.goto(URL)
            ready(pg)
            pg.click("#load-sample")
            pg.click("#plan-form button[type=submit]")  # empty form: per-field errors
            axe(pg, f"{lang}_{prefix}_field_errors")
            pg.click("#plans li:first-child button >> nth=2")  # "Not this time": the undo button appears
            axe(pg, f"{lang}_{prefix}_plans_with_undo")
            pg.click("#plans li:first-child button >> nth=0")  # invite: two calendar buttons
            axe(pg, f"{lang}_{prefix}_invite_two_calendar_files")
            pg.screenshot(path=str(SHOT / f"s2r_fixes_{lang}_{prefix}_invite.png"), full_page=True)
            ctx.close()
    b.close()

httpd.shutdown()
external = [u for u in reqs if not u.startswith(f"http://127.0.0.1:{port}/") and not u.startswith(("blob:", "data:"))]
ok("no_external_requests", not external, external)
unexpected = [e for e in errs if "Service Worker registration blocked" not in e[1]]
ok("no_console_errors", not unexpected, unexpected)
out = {"axe_tags": TAGS, "scans": scans, "checks": checks, "passed": sum(checks.values()), "total": len(checks), "info": info,
       "screenshots": sorted(str(f) for f in SHOT.glob("s2r_fixes_*.png"))}
print(json.dumps(out, indent=1, ensure_ascii=False))
sys.exit(0 if all(checks.values()) else 1)
