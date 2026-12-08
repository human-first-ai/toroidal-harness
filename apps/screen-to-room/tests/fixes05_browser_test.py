# SPDX-License-Identifier: MIT
# Contributor: Grok (Grokbot), 2026-12-08. Beta 0.5 fixes from beta round 2, in headless Chrome:
# 1. Screens: "hidden" always wins (no stray buttons), a bad link shows a named Close button only,
#    keepsakes carry the plan's date, one plan can be deleted with undo, the "happened" sample has a
#    keepsake, a plan that happened gets a recap, "Open in messages" on a computer also copies the
#    text, each calendar file describes only its option, emoji count as one character.
# 2. Accessibility: show/hide passphrase, body text follows the root font size, focus after saving a
#    backup and when the timer ends (Pause gets focus at start), backup errors announced, the whole
#    date and time readable at 195 px (200% zoom), with a written-out preview under each field.
# 3. Backup screens: no counts, "nothing was changed" after cancelling, a damaged file is not called
#    a wrong passphrase.
# 4. Spanish: city names, no doubled brackets, 12-hour clock where the region uses it (and a setting),
#    Spanish file names and manifest. [VERIFY native review]
# No request leaves 127.0.0.1. Run: (cd apps/screen-to-room/tests && npm ci) && python3 apps/screen-to-room/tests/fixes05_browser_test.py
import base64
import json
import pathlib
import re
import sys
import tempfile
import threading

from playwright.sync_api import sync_playwright

APP = pathlib.Path(__file__).resolve().parents[1]
REPO = APP.parents[1]
sys.path.insert(0, str(APP))
from s2r import share  # noqa: E402
from s2r.server import make_server  # noqa: E402

AXE = APP / "tests" / "node_modules" / "axe-core" / "axe.min.js"
if not AXE.exists():
    sys.exit("axe-core missing: run `npm ci` in apps/screen-to-room/tests")
TAGS = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"]
EN = json.loads((APP / "web/i18n/en.json").read_text(encoding="utf-8"))
ES = {**EN, **json.loads((APP / "web/i18n/es.json").read_text(encoding="utf-8"))}
SHOT = REPO / "screenshots-out"
SHOT.mkdir(exist_ok=True)
TMP = pathlib.Path(tempfile.mkdtemp(prefix="s2r-fixes05-"))
BPASS = "backup passphrase 2026"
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


def new_page(b, tz="America/Chicago", **kw):
    ctx = b.new_context(service_workers="block", accept_downloads=True, timezone_id=tz, **kw)
    ctx.add_init_script(path=str(AXE))  # test harness only; the app's CSP is unchanged
    pg = ctx.new_page()
    pg.on("console", lambda m: errs.append((m.type, m.text)) if m.type in ("error", "warning") else None)
    pg.on("pageerror", lambda e: errs.append(("pageerror", str(e))))
    pg.on("request", lambda r: reqs.append(r.url))
    pg.on("dialog", on_dialog)
    return ctx, pg


def store(pg):
    pg.evaluate("window.__saved()")
    return json.loads(pg.evaluate("localStorage.getItem('s2r.v1')") or "null")


def active(pg):
    return pg.evaluate("document.activeElement.id || document.activeElement.name || document.activeElement.tagName")


def plan(pg, title, whens=("2026-12-01T18:30",), people="", place=""):
    pg.fill("input[name=title]", title)
    for i, w in enumerate(whens, 1):
        pg.fill(f"input[name=when{i}]", w)
    pg.fill("input[name=people]", people)
    pg.fill("input[name=place]", place)
    pg.click("#plan-form button[type=submit]")
    pg.wait_for_selector("#invite-panel:not([hidden])")


def plan_btn(pg, title, n):
    return pg.locator(f"#plans li:has(h3:text-is('{title}')) button").nth(n)


def keepsake_of(st, title):
    pid = next(p["id"] for p in st["plans"] if p["title"] == title)
    return [k for k in st["keepsakes"] if k["plan_id"] == pid]


def no_digits(s):
    return not re.search(r"\d", s)


def download(pg, sel):
    with pg.expect_download() as dl:
        pg.click(sel)
    return dl.value.suggested_filename, pathlib.Path(dl.value.path()).read_text()


def restore(pg, path, pw):
    pg.set_input_files("#restore-form input[name=file]", str(path))
    pg.fill("#restore-form input[name=pass]", pw)
    pg.click("#restore-form button[type=submit]")
    pg.wait_for_function("() => !document.querySelector('#restore-preview').hidden || document.querySelector('#restore-error').textContent", timeout=30000)


httpd = make_server(0)
port = httpd.server_address[1]
threading.Thread(target=httpd.serve_forever, daemon=True).start()
URL = f"http://127.0.0.1:{port}/"

with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox"])

    # ---- 1. screens (English, desktop; "now" is fixed at 8 Dec 2026, noon in Chicago) -----------------
    ctx, pg = new_page(b, viewport={"width": 1100, "height": 900}, locale="en-US", permissions=["clipboard-read", "clipboard-write"])
    pg.clock.set_fixed_time("2026-12-08T18:00:00Z")
    pg.goto(URL + "#p1.not-a-real-link")
    ready(pg)
    pg.wait_for_selector("#link-panel:not([hidden])")
    ok("bad_link_says_so", pg.inner_text("#link-status") == EN["link.bad"])
    ok("hidden_beats_flex_on_link_actions", pg.evaluate("getComputedStyle(document.querySelector('#link-actions')).display") == "none")
    ok("bad_link_offers_a_named_close_button", pg.is_visible("#link-close") and pg.inner_text("#link-close") == EN["link.close"]
       and not pg.is_visible("#link-accept") and not pg.is_visible("#link-dismiss"))
    nameless = pg.evaluate("""() => [...document.querySelectorAll('button')].filter(b => b.offsetParent !== null
      && !b.textContent.trim() && !b.getAttribute('aria-label')).map(b => b.id)""")
    ok("no_visible_nameless_buttons", nameless == [], nameless)
    ok("bad_link_leaves_the_address_bar", pg.evaluate("location.hash") == "")
    axe(pg, "en_bad_link")
    pg.screenshot(path=str(SHOT / "s2r_v05_bad_link.png"), full_page=True)
    pg.click("#link-close")
    ok("close_hides_the_panel_and_moves_focus", pg.is_hidden("#link-panel") and active(pg) == "h-plan")
    hidden_rule = pg.evaluate("""() => { const d = document.createElement('div'); d.className = 'row'; d.hidden = true; document.body.append(d);
      const v = getComputedStyle(d).display; d.remove(); return v; }""")
    ok("hidden_attribute_always_wins", hidden_rule == "none", hidden_rule)

    # Form summary wording, duplicate names, emoji counter
    pg.click("#plan-form button[type=submit]")
    ok("form_summary_does_not_say_below", pg.inner_text("#plan-error") == EN["plan.fix"])
    pg.fill("input[name=title]", "🍝" * 101)
    ok("title_counter_counts_emoji_as_one", "101" in pg.inner_text("#title-count"), pg.inner_text("#title-count"))
    pg.fill("input[name=title]", "Walk")
    pg.fill("input[name=when1]", "2026-12-01T18:30")
    pg.fill("input[name=people]", "Ana, ANA")
    pg.click("#plan-form button[type=submit]")
    ok("duplicate_names_ignore_case", pg.get_attribute("input[name=people]", "aria-invalid") == "true" and pg.inner_text("#err-people") != "")
    ok("date_preview_written_out", pg.inner_text("#when1-preview") == "Tue Dec 1, 2026, 6:30 PM", pg.inner_text("#when1-preview"))
    pg.fill("input[name=people]", "")

    # Keepsake date: the latest option already past, not the day it was marked
    plan(pg, "Past walk", whens=("2026-12-01T18:30", "2026-12-03T18:30", "2026-12-20T18:30"), people="Ana, Ben")
    plan_btn(pg, "Past walk", 1).click()
    pg.wait_for_selector("#reflect-panel:not([hidden])")
    k = keepsake_of(store(pg), "Past walk")
    ok("keepsake_carries_the_plans_date", len(k) == 1 and k[0]["date"] == "2026-12-03", k)
    ok("keepsake_has_no_people_count", k and "threads" not in k[0], k)
    plan(pg, "Later", whens=("2026-12-24T18:30",))
    plan_btn(pg, "Later", 1).click()
    pg.wait_for_selector("#reflect-panel:not([hidden])")
    k2 = keepsake_of(store(pg), "Later")
    ok("future_plan_keepsake_takes_its_first_time", k2 and k2[0]["date"] == "2026-12-24", k2)

    # Recap instead of an invitation for a plan that happened
    plan_btn(pg, "Past walk", 0).click()
    pg.wait_for_selector("#invite-panel:not([hidden])")
    text = pg.input_value("#invite-text")
    ok("happened_plan_gets_a_recap", text.startswith("Past walk, in person: it happened.") and "Want to get together" not in text
       and EN["invite.reply_group"] not in text and "With Ana and Ben." in text, text)

    # "Open in messages" on a computer copies the text too
    pg.fill("input[name=phone]", "555-0123")
    pg.click("#sms-form button[type=submit]")
    pg.wait_for_function("(t) => document.querySelector('#sms-status').textContent === t", arg=EN["sms.desktop"], timeout=10000)
    ok("desktop_sms_copies_the_invite_and_says_so", pg.evaluate("navigator.clipboard.readText()") == text
       and pg.input_value("input[name=phone]") == "")

    # One calendar file per option, describing only that option
    plan(pg, "Two times", whens=("2026-12-12T09:30", "2026-12-13T10:00"))
    name, ics = download(pg, "#download-ics-2")
    desc = ics.replace("\r\n ", "").split("DESCRIPTION:")[1].split("\r\n")[0]
    ok("calendar_file_describes_only_its_option", name == "two-times-option-2.ics" and "Dec 13" in desc and "Dec 12" not in desc, [name, desc])

    # Delete one plan, then undo
    before = store(pg)
    plan_btn(pg, "Later", 3).click()  # Invite, Reflect, Back to planned, Delete
    st = store(pg)
    ok("delete_removes_one_plan_and_its_keepsake", [x["title"] for x in st["plans"]] == ["Past walk", "Two times"]
       and not any(k["title"] == "Later" for k in st["keepsakes"]), [x["title"] for x in st["plans"]])
    ok("delete_says_so_and_focuses_undo", pg.inner_text("#plans-status") == fmt(EN["status.deleted"], title="Later") and active(pg) == "undo-delete")
    pg.click("#undo-delete")
    st = store(pg)
    ok("undo_delete_brings_it_back", st["plans"] == before["plans"] and st["keepsakes"] == before["keepsakes"] and pg.is_hidden("#undo-delete")
       and pg.inner_text("#plans-status") == fmt(EN["status.restored"], title="Later"))
    ok("undo_delete_focuses_the_plan", pg.evaluate("document.activeElement.textContent") == "Later")
    axe(pg, "en_plans_with_delete")

    # The "happened" sample has a keepsake
    pg.click("#load-sample")
    ks = [k for k in store(pg)["keepsakes"] if k["plan_id"] == "0f9e8d7c6b5a"]
    ok("happened_sample_has_a_keepsake", len(ks) == 1 and ks[0]["date"] == "2026-12-09", ks)

    # Show / hide passphrase
    toggles = pg.locator(".pass-toggle")
    ok("every_passphrase_field_has_a_toggle", toggles.count() == pg.locator("input[type=password]").count() >= 7, toggles.count())
    t1 = pg.locator("#protect-form .pass-toggle").first
    pg.fill("#protect-form input[name=pass1]", "abc")
    t1.click()
    ok("toggle_shows_the_passphrase", pg.get_attribute("#protect-form input[name=pass1]", "type") == "text"
       and t1.get_attribute("aria-pressed") == "true" and t1.inner_text() == EN["pass.show"])
    pg.click("#protect-form button[type=submit]")
    pg.wait_for_timeout(50)
    ok("toggle_resets_when_the_form_is_used", pg.get_attribute("#protect-form input[name=pass1]", "type") == "password"
       and t1.get_attribute("aria-pressed") == "false")

    # Body text follows a larger root font size
    size = pg.evaluate("""() => { document.documentElement.style.fontSize = '24px'; const s = getComputedStyle(document.body).fontSize;
      document.documentElement.style.fontSize = ''; return s; }""")
    ok("body_text_follows_root_font_size", size == "24px", size)

    # ---- 3. backup screens -----------------------------------------------------------------------------
    pg.click("#restore-form button[type=submit]")
    ok("restore_error_is_announced", pg.inner_text("#restore-error") == EN["backup.no_file"] and pg.get_attribute("#restore-error", "role") == "alert")
    pg.fill("#backup-form input[name=pass1]", BPASS)
    pg.fill("#backup-form input[name=pass2]", BPASS)
    name, body = download(pg, "#backup-form button[type=submit]")
    pg.wait_for_function("() => document.activeElement.id === 'backup-status'", timeout=10000)
    ok("focus_lands_on_backup_saved_message", active(pg) == "backup-status" and name.startswith("backup-2026-"), name)
    good = TMP / "good.json"
    good.write_text(body)
    restore(pg, good, BPASS)
    summary = pg.inner_text("#restore-summary")
    kinds = ", ".join(EN[f"backup.kind_{c}"] for c in ("plans", "keepsakes"))  # no reflections were written here
    ok("backup_preview_has_no_numbers", summary == fmt(EN["backup.preview_same"], kinds=kinds) and no_digits(summary), summary)
    DIALOG["accept"] = False
    pg.click("#restore-replace")
    DIALOG["accept"] = True
    ok("cancelled_replace_says_nothing_changed", pg.inner_text("#backup-status") == EN["backup.cancelled"])
    pg.click("#restore-merge")
    ok("merge_with_nothing_new_has_no_numbers", pg.inner_text("#backup-status") == EN["backup.merged_none"])
    newer = TMP / "newer.json"
    extra = {"id": "ffffffffffff", "title": "From the backup", "offline_step": "phone_call", "options": ["2026-12-30T10:00"],
             "duration_minutes": 30, "status": "planned", "created": "2026-12-08"}
    newer.write_text(json.dumps(share.export_backup({"version": 1, "plans": [extra], "reflections": [], "keepsakes": []}, BPASS)))
    restore(pg, newer, BPASS)
    summary = pg.inner_text("#restore-summary")
    ok("backup_preview_says_some_is_new_without_numbers", summary == fmt(EN["backup.preview_new"], kinds=EN["backup.kind_plans"]) and no_digits(summary), summary)
    pg.click("#restore-merge")
    ok("merge_result_has_no_numbers", pg.inner_text("#backup-status") == EN["backup.merged"] and no_digits(pg.inner_text("#backup-status")))
    env = json.loads(body)
    ct = bytearray(base64.b64decode(env["ciphertext"]))
    ct[10] ^= 1
    bad = TMP / "damaged.json"
    bad.write_text(json.dumps(dict(env, ciphertext=base64.b64encode(bytes(ct)).decode())))
    restore(pg, bad, BPASS)
    ok("damaged_backup_is_called_damaged", pg.inner_text("#err-restore-file") == EN["backup.damaged"]
       and pg.inner_text("#restore-error") == EN["backup.damaged"] and pg.inner_text("#err-restore-pass") == "")
    restore(pg, good, "not the passphrase")
    ok("wrong_passphrase_is_called_wrong", pg.inner_text("#err-restore-pass") == EN["backup.wrong"] and pg.inner_text("#err-restore-file") == "")
    legacy = TMP / "legacy.json"
    legacy.write_text(json.dumps({k: v for k, v in env.items() if k != "check"}))
    restore(pg, legacy, "not the passphrase")
    ok("older_backup_says_wrong_or_damaged", pg.inner_text("#err-restore-pass") == EN["backup.wrong_or_damaged"])
    axe(pg, "en_backup_damaged")
    pg.screenshot(path=str(SHOT / "s2r_v05_backup_preview_no_counts.png"), full_page=True)
    ctx.close()

    # ---- 2. timer focus (fake clock) ----------------------------------------------------------------------
    ctx, pg = new_page(b, viewport={"width": 1000, "height": 900}, locale="en-US")
    pg.clock.install(time="2026-12-08T18:00:00Z")
    pg.goto(URL)
    ready(pg)
    plan(pg, "Lunch")
    plan_btn(pg, "Lunch", 1).click()
    pg.wait_for_selector("#reflect-panel:not([hidden])")
    pg.click("#timer-10")
    ok("timer_start_focuses_pause_not_stop", active(pg) == "timer-pause")
    pg.clock.run_for(600_000)
    ok("timer_end_moves_focus_off_the_vanished_button", active(pg) == "timer-10" and pg.inner_text("#timer-display") == "0:00 left",
       [active(pg), pg.inner_text("#timer-display")])
    pg.click("#timer-10")
    pg.click("textarea[name=mine]")
    pg.clock.run_for(600_000)
    ok("timer_end_leaves_a_writer_where_they_are", active(pg) == "mine")
    ctx.close()

    # ---- 2b. 195 px wide (200% zoom on a 390 px phone): the whole date and time ---------------------------
    for lang, S in (("en", EN), ("es", ES)):
        ctx, pg = new_page(b, viewport={"width": 195, "height": 700}, locale="en-US" if lang == "en" else "es-ES")
        pg.goto(URL)
        ready(pg)
        pg.fill("input[name=when1]", "2026-12-18T18:30")
        m = pg.evaluate("""() => { const i = document.querySelector('input[name=when1]'), r = i.getBoundingClientRect();
          const pv = document.querySelector('#when1-preview');
          return { right: r.right, vw: innerWidth, sw: i.scrollWidth, cw: i.clientWidth, page: document.documentElement.scrollWidth,
                   preview: pv.textContent, pvClip: pv.scrollWidth > pv.clientWidth }; }""")
        ok(f"{lang}_195_date_field_fits", m["right"] <= m["vw"] and m["page"] <= m["vw"] and m["sw"] <= m["cw"], m)
        # The native control hides its own overflow, so measure the shown text at the input's own size:
        # the date, the time and the picker icon (about 18 px) must fit inside the content box. The face is
        # pinned to Liberation Sans (Arial widths, close to phone system fonts; installed with Chrome) so the
        # result does not depend on the machine's default sans-serif (DejaVu on Linux CI is much wider).
        t = pg.evaluate("""() => { const i = document.querySelector('input[name=when1]'), cs = getComputedStyle(i);
          const s = document.createElement('span'); s.style.font = cs.font; s.style.fontFamily = '"Liberation Sans"'; s.style.letterSpacing = cs.letterSpacing;
          s.style.whiteSpace = 'pre'; s.textContent = '12/18/2026, 06:30 PM'; document.body.appendChild(s);
          const tw = s.getBoundingClientRect().width; s.remove();
          return { tw, box: i.clientWidth - parseFloat(cs.paddingLeft) - parseFloat(cs.paddingRight) }; }""")
        ok(f"{lang}_195_date_text_not_cut", t["tw"] + 18 <= t["box"], t)
        want = "Fri Dec 18, 2026, 6:30 PM" if lang == "en" else "vie 18 dic 2026, 18:30"
        ok(f"{lang}_195_written_out_time_visible", m["preview"] == want and not m["pvClip"], m["preview"])
        pg.screenshot(path=str(SHOT / f"s2r_v05_{lang}_195_date_field.png"), full_page=False, clip={"x": 0, "y": 0, "width": 195, "height": 700})
        pg.locator("input[name=when1]").scroll_into_view_if_needed()
        pg.screenshot(path=str(SHOT / f"s2r_v05_{lang}_195_date_field_scrolled.png"))
        ctx.close()

    # ---- 4. Spanish: a phone in New York, region US -------------------------------------------------------
    madrid = share.plan_to_fragment({"title": "Cena en Madrid", "offline_step": "in_person", "options": ["2026-12-20T19:00"],
                                     "duration_minutes": 90}, "Europe/Madrid")
    ctx, pg = new_page(b, tz="America/New_York", locale="es-US", viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True)
    pg.goto(URL)
    ready(pg)
    ok("es_manifest_in_spanish", pg.get_attribute("link[rel=manifest]", "href") == "manifest.es.webmanifest")
    pg.fill("input[name=when1]", "2026-12-18T18:30")
    ok("es_us_uses_12_hour_clock", pg.inner_text("#when1-preview") == "vie 18 dic 2026, 6:30 p. m.", pg.inner_text("#when1-preview"))
    pg.goto(URL + "#" + madrid)
    pg.wait_for_selector("#link-panel:not([hidden])")
    body = pg.inner_text("#link-body")
    ok("es_city_names_translated_and_no_double_brackets", "Madrid (UTC+1)" in body and "Nueva York (UTC-5)" in body
       and "((" not in body and "))" not in body and "1:00 p. m." in body, body)
    ok("es_plain_link_says_anyone_can_read_it", pg.inner_text("#link-note") == ES["link.readable"])
    axe(pg, "es_link_preview_new_york")
    pg.screenshot(path=str(SHOT / "s2r_v05_es_link_preview_new_york.png"), full_page=True)
    pg.select_option("#clock-select", "24h")
    pg.wait_for_function("() => document.querySelector('#link-body').textContent.includes('13:00')")
    ok("clock_setting_switches_to_24_hour", "13:00" in pg.inner_text("#link-body") and pg.inner_text("#when1-preview").endswith("18:30"))
    pg.click("#link-dismiss")
    pg.reload()
    ready(pg)
    ok("clock_setting_is_remembered", pg.input_value("#clock-select") == "24h")
    plan(pg, "Cena", whens=("2026-12-18T18:30", "2026-12-19T13:00"), people="Ana, Beto")
    text = pg.input_value("#invite-text")
    ok("es_reply_line_for_several_options", "Avísenme cuál les queda mejor." in text and "le venga bien a cada uno" not in text, text)
    name, _ = download(pg, "#download-ics")
    ok("es_calendar_file_name", name == "cena-opcion-1.ics", name)
    pg.fill("#backup-form input[name=pass1]", BPASS)
    pg.fill("#backup-form input[name=pass2]", BPASS)
    name, _ = download(pg, "#backup-form button[type=submit]")
    ok("es_backup_file_name", re.fullmatch(r"copia-\d{4}-\d{2}-\d{2}\.json", name) is not None, name)
    pg.tap("#wipe")
    ok("erase_keeps_the_clock_setting", pg.evaluate("localStorage.getItem('s2r.clock')") == "24h")
    axe(pg, "es_phone_after_erase")
    ctx.close()
    b.close()

httpd.shutdown()
external = [u for u in reqs if not u.startswith(f"http://127.0.0.1:{port}/") and not u.startswith(("blob:", "data:"))]
ok("no_external_requests", not external, external)
unexpected = [e for e in errs if "Service Worker registration blocked" not in e[1]]
ok("no_console_errors", not unexpected, unexpected)
out = {"axe_tags": TAGS, "scans": scans, "checks": checks, "passed": sum(checks.values()), "total": len(checks), "info": info,
       "screenshots": sorted(str(f) for f in SHOT.glob("s2r_v05_*.png"))}
print(json.dumps(out, indent=1, ensure_ascii=False))
sys.exit(0 if all(checks.values()) else 1)
