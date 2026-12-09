# SPDX-License-Identifier: MIT
# Contributor: Grok (Grokbot). Headless-browser test of the web UI (Playwright + Chrome), in the
# style of tests/v1 and tests/v2-grok. Run: python3 apps/screen-to-room/tests/ui_browser_test.py
# Screenshots go to screenshots-out/ at the repo root (git-ignored). Prints JSON; exits 1 on failure.
import json
import pathlib
import sys
import threading

from playwright.sync_api import sync_playwright

APP = pathlib.Path(__file__).resolve().parents[1]
REPO = APP.parents[1]
sys.path.insert(0, str(APP))
from s2r.server import make_server  # noqa: E402

SHOT = REPO / "screenshots-out"
SHOT.mkdir(exist_ok=True)
checks, info, errs, reqs = {}, {}, [], []


def ok(name, cond, detail=None):
    checks[name] = bool(cond)
    if detail is not None:
        info[name] = detail


httpd = make_server(0)
port = httpd.server_address[1]
threading.Thread(target=httpd.serve_forever, daemon=True).start()
URL = f"http://127.0.0.1:{port}/"

with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox"])
    ctx = b.new_context(viewport={"width": 1280, "height": 1000}, timezone_id="America/Chicago")
    pg = ctx.new_page()
    pg.on("console", lambda m: errs.append(("console." + m.type, m.text)) if m.type in ("error", "warning") else None)
    pg.on("pageerror", lambda e: errs.append(("pageerror", str(e))))
    pg.on("request", lambda r: reqs.append(r.url))
    pg.on("dialog", lambda d: d.accept())
    pg.goto(URL)
    pg.wait_for_selector("#node-status[data-ok]", state="attached")  # selector wait: the page's CSP forbids evaluated polling
    ok("node_manifest_checked_in_browser", pg.get_attribute("#node-status", "data-ok") == "true", pg.inner_text("#node-status"))
    ok("starts_empty", "No plans yet." in pg.inner_text("#plans"))

    pg.click("#load-sample")
    ok("sample_loaded", pg.locator("#plans li").count() == 2)

    pg.fill("input[name=title]", "Dinner at our place")
    pg.fill("input[name=place]", "Home [sample]")
    pg.fill("input[name=when1]", "2026-12-18T18:30")
    pg.fill("input[name=when2]", "2026-12-19T18:00")
    pg.fill("input[name=minutes]", "120")
    pg.click("#plan-form button[type=submit]")
    ok("plan_saved", pg.locator("#plans li").count() == 3)
    text = pg.input_value("#invite-text")
    ok("invite_text_built", "Dinner at our place, in person." in text and "1. Fri Dec 18, 2026, 6:30 PM" in text
       and "\nTime zone: Chicago (UTC-6)\n" in text, text)
    pg.screenshot(path=str(SHOT / "s2r_invite.png"), full_page=True)

    with pg.expect_download() as dl:
        pg.click("#download-ics")
    ics = pathlib.Path(dl.value.path()).read_text()
    ok("calendar_file_downloaded", "DTSTART;TZID=America/Chicago:20261218T183000" in ics and "TZID:America/Chicago" in ics
       and "ATTENDEE" not in ics, ics)

    pg.fill("input[name=phone]", "555-0123")
    tabs = len(ctx.pages)
    pg.click("#sms-form button[type=submit]")
    pg.wait_for_timeout(300)
    store = pg.evaluate("localStorage.getItem('s2r.v1')")
    hand = pg.evaluate("window.__lastHandOff || null")
    # Beta 0.5.1: this is a desktop browser, so no sms: link is opened (no blank tab); the numbers are still purged.
    ok("sms_hand_off_purged", hand == {"purged": True, "scheme": None, "recipients": 1} and len(ctx.pages) == tabs, [hand, len(ctx.pages)])
    ok("phone_field_cleared", pg.input_value("input[name=phone]") == "")
    ok("number_not_in_storage", "0123" not in store and "5550123" not in store)

    pg.click("#plans li:last-child button:has-text('It happened')")
    ok("reflect_opens_after_happened", pg.is_visible("#reflect-panel"))
    pg.click("#reflect-form button[type=submit]")
    ok("reflection_requires_next_offline_step", "next offline step" in pg.inner_text("#reflect-error"))
    pg.fill("textarea[name=noticed]", "Setting the date early made it easy.")
    pg.fill("input[name=next]", "Invite them to the Saturday market.")
    pg.click("#reflect-form button[type=submit]")
    data = json.loads(pg.evaluate("localStorage.getItem('s2r.v1')"))
    ok("reflection_saved_locally", len(data["reflections"]) == 1 and data["reflections"][0]["next_offline_step"].startswith("Invite"))
    ok("no_score_fields_stored", not any(k in json.dumps(data) for k in ('"score"', '"rating"', '"rank"')))
    pg.screenshot(path=str(SHOT / "s2r_after_reflection.png"), full_page=True)

    pg.click("#wipe")
    ok("wipe_erases_local_storage", pg.evaluate("localStorage.getItem('s2r.v1')") is None and "No plans yet." in pg.inner_text("#plans"))

    m = b.new_context(viewport={"width": 390, "height": 844}, is_mobile=True).new_page()
    m.on("request", lambda r: reqs.append(r.url))
    m.goto(URL); m.wait_for_timeout(400)
    ok("mobile_no_horizontal_scroll", m.evaluate("document.documentElement.scrollWidth <= window.innerWidth"))
    m.screenshot(path=str(SHOT / "s2r_mobile.png"), full_page=True)
    b.close()

httpd.shutdown()
external = [u for u in reqs if not u.startswith(f"http://127.0.0.1:{port}/") and not u.startswith(("blob:", "sms:"))]
ok("no_external_requests", not external, external)
real_errs = [e for e in errs if "sms:" not in e[1] and "scheme does not have a registered handler" not in e[1]]
ok("no_console_errors", not real_errs, real_errs)
out = {"checks": checks, "passed": sum(checks.values()), "total": len(checks), "info": info,
       "screenshots": sorted(str(f) for f in SHOT.glob("s2r_*.png"))}
print(json.dumps(out, indent=1))
sys.exit(0 if all(checks.values()) else 1)
