# SPDX-License-Identifier: MIT
# Contributor: Grok (Grokbot). Mobile emulation test of the web UI in headless Chrome, using an
# iPhone profile and an Android Pixel profile. Real phones are not tested here [VERIFY].
# Run: python3 apps/screen-to-room/tests/mobile_browser_test.py   (needs Playwright + Chrome;
# the calendar check uses the `icalendar` package if installed, else that check is skipped).
# Prints a JSON report; exits 1 if any check fails.
import datetime as dt
import json
import pathlib
import sys
import threading
import urllib.parse

from playwright.sync_api import sync_playwright

APP = pathlib.Path(__file__).resolve().parents[1]
REPO = APP.parents[1]
sys.path.insert(0, str(APP))
from s2r.server import make_server  # noqa: E402

try:
    import icalendar
except ImportError:  # pragma: no cover
    icalendar = None

SHOT = REPO / "screenshots-out"
SHOT.mkdir(exist_ok=True)
PROFILES = {
    "iphone": dict(
        user_agent="Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 Mobile/15E148 Safari/604.1",
        viewport={"width": 390, "height": 844}, device_scale_factor=3, is_mobile=True, has_touch=True),
    "pixel": dict(
        user_agent="Mozilla/5.0 (Linux; Android 15; Pixel 9) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Mobile Safari/537.36",
        viewport={"width": 412, "height": 915}, device_scale_factor=2.625, is_mobile=True, has_touch=True),
}
TITLE = "Dinner 🍝 at our place, with a longer title so the calendar line has to fold"
PLACE = "Home; the blue door 🚪"
NUMBER = "555-0123"
# Records the hand-off link the app tries to open (test-only hook in the page, not app code).
HOOK = """
(() => { const orig = HTMLAnchorElement.prototype.click;
  HTMLAnchorElement.prototype.click = function () {
    if (String(this.href).startsWith('sms:')) { window.__smsLinks = (window.__smsLinks || []).concat([this.href]); return; }
    return orig.call(this); }; })();
"""

checks, info, errs, reqs = {}, {}, [], []


def ok(name, cond, detail=None):
    checks[name] = bool(cond)
    if detail is not None:
        info[name] = detail


def small_targets(pg):
    """Visible interactive targets smaller than 44x44 CSS px. A radio or checkbox counts by its label."""
    return pg.evaluate("""() => {
      const out = [];
      for (const el of document.querySelectorAll('button, a[href], input, textarea, select, label')) {
        if (el.closest('[hidden]') || el.offsetParent === null) continue;
        let t = el;
        if (el.tagName === 'INPUT' && (el.type === 'radio' || el.type === 'checkbox')) continue; // judged by label
        if (el.tagName === 'LABEL' && !el.querySelector('input[type=radio], input[type=checkbox]')) continue;
        const r = t.getBoundingClientRect();
        if (r.width < 44 || r.height < 44) out.push(`${el.tagName.toLowerCase()}${el.name ? '[' + el.name + ']' : ''} "${(el.textContent || el.placeholder || '').trim().slice(0, 24)}" ${Math.round(r.width)}x${Math.round(r.height)}`);
      }
      return out; }""")


def check_ics(name, text):
    lines = text.split("\r\n")
    ok(f"{name}_ics_crlf", text.endswith("\r\n") and "\n" not in text.replace("\r\n", ""))
    ok(f"{name}_ics_lines_folded_to_75_octets", all(len(line.encode()) <= 75 for line in lines),
       max(len(line.encode()) for line in lines))
    if icalendar is None:
        info[f"{name}_ics_parse"] = "skipped: icalendar not installed"
        return
    cal = icalendar.Calendar.from_ical(text)
    ev = [c for c in cal.walk("VEVENT")]
    ok(f"{name}_ics_one_event", len(ev) == 1)
    e = ev[0]
    start, end, stamp = e.decoded("DTSTART"), e.decoded("DTEND"), e.decoded("DTSTAMP")
    ok(f"{name}_ics_uid_present", str(e.get("UID", "")).endswith("@screen-to-room.invalid"), str(e.get("UID")))
    ok(f"{name}_ics_dtstamp_utc", stamp.tzinfo is not None and stamp.utcoffset() == dt.timedelta(0))
    # 2026-12-18 18:30 in America/Chicago (UTC-6) is 2026-12-19 00:30 UTC.
    ok(f"{name}_ics_dtstart_utc_correct", start == dt.datetime(2026, 12, 19, 0, 30, tzinfo=dt.timezone.utc), str(start))
    ok(f"{name}_ics_duration_120_min", end - start == dt.timedelta(minutes=120))
    ok(f"{name}_ics_text_round_trips", str(e["SUMMARY"]) == TITLE and str(e["LOCATION"]) == PLACE,
       [str(e.get("SUMMARY")), str(e.get("LOCATION"))])
    ok(f"{name}_ics_version_prodid", cal.get("VERSION") == "2.0" and "PRODID" in cal)


httpd = make_server(0)
port = httpd.server_address[1]
threading.Thread(target=httpd.serve_forever, daemon=True).start()
URL = f"http://127.0.0.1:{port}/"

with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox"])
    for name, prof in PROFILES.items():
        ctx = b.new_context(timezone_id="America/Chicago", locale="en-US", accept_downloads=True, **prof)
        ctx.add_init_script(HOOK)
        pg = ctx.new_page()
        pg.on("console", lambda m: errs.append((m.type, m.text)) if m.type in ("error", "warning") else None)
        pg.on("pageerror", lambda e: errs.append(("pageerror", str(e))))
        pg.on("request", lambda r: reqs.append(r.url))
        pg.on("dialog", lambda d: d.accept())
        pg.goto(URL)
        pg.wait_for_selector("#node-status[data-ok]", state="attached")  # selector wait: the page's CSP forbids evaluated polling
        pg.tap("#load-sample")
        ok(f"{name}_no_horizontal_scroll_start", pg.evaluate("document.documentElement.scrollWidth <= window.innerWidth"))
        pg.fill("input[name=title]", TITLE)
        pg.fill("input[name=place]", PLACE)
        pg.fill("input[name=when1]", "2026-12-18T18:30")
        pg.fill("input[name=minutes]", "120")
        pg.tap("#plan-form button[type=submit]")
        pg.wait_for_selector("#invite-panel:not([hidden])")
        ok(f"{name}_no_horizontal_scroll_with_invite", pg.evaluate("document.documentElement.scrollWidth <= window.innerWidth"))
        small = small_targets(pg)
        ok(f"{name}_tap_targets_at_least_44px", not small, small)
        pg.screenshot(path=str(SHOT / f"s2r_{name}_invite.png"), full_page=True)

        body = pg.input_value("#invite-text")
        pg.fill("input[name=phone]", NUMBER)
        pg.tap("#sms-form button[type=submit]")
        pg.wait_for_timeout(200)
        links = pg.evaluate("window.__smsLinks || []")
        link = links[-1] if links else ""
        want_sep = "&body=" if name == "iphone" else "?body="
        ok(f"{name}_sms_platform_format", link.startswith("sms:5550123" + want_sep), link[:40])
        decoded = urllib.parse.unquote(link.split("body=", 1)[1]) if "body=" in link else None
        ok(f"{name}_sms_body_round_trips_emoji_and_newlines", decoded == body and "🍝" in decoded and "\n" in decoded)
        ok(f"{name}_sms_body_has_no_raw_newline_or_space", "\n" not in link and " " not in link)
        store = pg.evaluate("localStorage.getItem('s2r.v1')") or ""
        dom = pg.content()
        ok(f"{name}_number_purged_after_hand_off",
           pg.input_value("input[name=phone]") == "" and "0123" not in store and "5550123" not in dom
           and pg.evaluate("JSON.stringify(window.__lastHandOff)") == '{"purged":true,"scheme":"sms","recipients":1}')

        with pg.expect_download() as dl:
            pg.tap("#download-ics")
        check_ics(name, pathlib.Path(dl.value.path()).read_bytes().decode("utf-8"))

        pg.tap("#wipe")
        pg.wait_for_timeout(200)
        ok(f"{name}_erase_everything", pg.evaluate("localStorage.getItem('s2r.v1')") is None
           and "No plans yet." in pg.inner_text("#plans") and pg.is_hidden("#invite-panel"))
        pg.screenshot(path=str(SHOT / f"s2r_{name}_after_erase.png"), full_page=True)
        ctx.close()
    b.close()

httpd.shutdown()
external = [u for u in reqs if not u.startswith(f"http://127.0.0.1:{port}/") and not u.startswith(("blob:", "sms:", "data:"))]
ok("no_external_requests", not external, external)
ok("no_console_errors", not errs, errs)
out = {"checks": checks, "passed": sum(checks.values()), "total": len(checks), "info": info,
       "screenshots": sorted(str(f) for f in SHOT.glob("s2r_iphone_*.png")) + sorted(str(f) for f in SHOT.glob("s2r_pixel_*.png"))}
print(json.dumps(out, indent=1, ensure_ascii=False))
sys.exit(0 if all(checks.values()) else 1)
