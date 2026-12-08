# SPDX-License-Identifier: MIT
# Contributor: Grok (Grokbot). Beta 0.3: plans for up to 6 people in headless Chrome, iPhone and
# Pixel emulation. Checks the cap (names and numbers), the group text hand-off format per platform,
# that every number is purged, that names are encrypted at rest when the lock is on, and that
# "Erase everything" removes groups too. Real phones are not tested here [VERIFY].
# Run: python3 apps/screen-to-room/tests/group_browser_test.py  (needs `cryptography`). Exits 1 on failure.
import base64
import json
import pathlib
import sys
import threading
import urllib.parse

from playwright.sync_api import sync_playwright

APP = pathlib.Path(__file__).resolve().parents[1]
REPO = APP.parents[1]
sys.path.insert(0, str(APP))
from s2r import vault  # noqa: E402
from s2r.server import make_server  # noqa: E402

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
NAMES = ["Ana", "Ben 🌻", "Cara"]
NUMBERS = ["555-0101", "555-0102", "555-0103"]
PASS = "a quiet table for four"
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


def stored(pg):
    return pg.evaluate("JSON.stringify(Object.entries(localStorage))")


def plans_count(pg):
    return pg.evaluate("document.querySelectorAll('#plans li[data-id]').length")


def links(pg):
    return pg.evaluate("window.__smsLinks || []")


def plan(pg, title, people):
    pg.fill("input[name=title]", title)
    pg.fill("input[name=people]", people)
    pg.fill("input[name=when1]", "2026-12-20T12:00")
    pg.tap("#plan-form button[type=submit]")


httpd = make_server(0)
port = httpd.server_address[1]
threading.Thread(target=httpd.serve_forever, daemon=True).start()
URL = f"http://127.0.0.1:{port}/"

with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox"])
    for name, prof in PROFILES.items():
        ctx = b.new_context(timezone_id="America/Chicago", locale="en-US", **prof)
        ctx.add_init_script(HOOK)
        pg = ctx.new_page()
        pg.on("console", lambda m: errs.append((m.type, m.text)) if m.type in ("error", "warning") else None)
        pg.on("pageerror", lambda e: errs.append(("pageerror", str(e))))
        pg.on("request", lambda r: reqs.append(r.url))
        pg.on("dialog", lambda d: d.accept())
        pg.goto(URL)
        pg.wait_for_function("() => document.querySelector('#node-status').dataset.ok !== undefined")

        # Cap and name rules: nothing is saved when they fail.
        plan(pg, "Too many", "A1, B1, C1, D1, E1, F1, G1")
        err7 = pg.inner_text("#err-people")  # beta 0.4: one specific message under the field
        plan(pg, "Number as a name", "555-0101")
        err_num = pg.inner_text("#err-people")
        ok(f"{name}_cap_6_names_and_no_numbers_as_names", "Up to 6 names" in err7 and "cannot include phone numbers" in err_num
           and pg.evaluate("document.activeElement.name") == "people"
           and plans_count(pg) == 0 and pg.evaluate("localStorage.getItem('s2r.v1')") is None, [err7, err_num])

        # Six is allowed.
        plan(pg, "Big table", "A, B, C, D, E, F")
        pg.wait_for_selector("#invite-panel:not([hidden])")
        ok(f"{name}_six_people_allowed", plans_count(pg) == 1 and "with A, B, C, D, E and F" in pg.inner_text("#plans"))

        # A group plan and its invite.
        plan(pg, "Dinner at ours", ", ".join(NAMES))
        pg.wait_for_selector("#invite-panel:not([hidden])")
        pg.evaluate("window.__saved()")
        body = pg.input_value("#invite-text")
        ok(f"{name}_group_invite_text", body.startswith("Hi Ana, Ben 🌻 and Cara!\nWant to get together? Dinner at ours, in person.")
           and body.endswith("\nTime zone: Chicago (UTC-6)\nLet me know if that works for each of you."), body)
        ok(f"{name}_list_shows_people", "with Ana, Ben 🌻 and Cara" in pg.inner_text("#plans li:last-child"))
        pg.screenshot(path=str(SHOT / f"s2r_{name}_group_invite.png"), full_page=True)

        # Group hand-off: format per platform, body intact, every number purged.
        pg.fill("input[name=phone]", ", ".join(NUMBERS))
        pg.tap("#sms-form button[type=submit]")
        pg.wait_for_timeout(200)
        link = (links(pg) or [""])[-1]
        want = "sms:/open?addresses=5550101,5550102,5550103&body=" if name == "iphone" else "sms:5550101,5550102,5550103?body="
        ok(f"{name}_group_link_platform_format", link.startswith(want), link[:70])
        ok(f"{name}_group_body_round_trips", urllib.parse.unquote(link.split("body=", 1)[1]) == body if "body=" in link else False)
        dom, st = pg.content(), stored(pg)
        ok(f"{name}_all_numbers_purged", pg.input_value("input[name=phone]") == ""
           and not any(n.replace("-", "") in dom or n in dom or n.replace("-", "") in st or n in st for n in NUMBERS)
           and pg.evaluate("JSON.stringify(window.__lastHandOff)") == '{"purged":true,"scheme":"sms","recipients":3}'
           and "for 3 people" in pg.inner_text("#sms-status"), pg.inner_text("#sms-status"))

        # Seven numbers: refused, field cleared, nothing handed off.
        before = len(links(pg))
        pg.fill("input[name=phone]", ", ".join(f"555-01{i:02d}" for i in range(1, 8)))
        pg.tap("#sms-form button[type=submit]")
        pg.wait_for_timeout(200)
        ok(f"{name}_cap_6_numbers", len(links(pg)) == before and pg.input_value("input[name=phone]") == ""
           and "Up to 6 numbers" in pg.inner_text("#sms-status"), pg.inner_text("#sms-status"))

        # Names are encrypted at rest when the lock is on.
        pg.fill("input[name=pass1]", PASS)
        pg.fill("input[name=pass2]", PASS)
        pg.tap("#protect-form button[type=submit]")
        pg.wait_for_selector("#protect-on:not([hidden])", timeout=30000)
        pg.evaluate("window.__saved()")
        st = stored(pg)
        env = json.loads(pg.evaluate("localStorage.getItem('s2r.v1')"))
        data, _ = vault.open_envelope(env, PASS)
        # Base64 ciphertext can contain "Ana" or "Ben" by chance, so search the decoded bytes, and the
        # rest of what is stored with the ciphertext taken out (beta 0.4 fix for an intermittent failure).
        ct = base64.b64decode(env["ciphertext"])
        outside = st.replace(env["ciphertext"], "")
        ok(f"{name}_names_encrypted_at_rest", not any(x in outside or x.encode() in ct for x in ("Ana", "Ben", "Cara", "🌻", "Dinner"))
           and data["plans"][-1]["people"] == NAMES and "555" not in json.dumps(data))
        pg.reload()
        pg.wait_for_selector("#lock-panel:not([hidden])")
        hidden_when_locked = "Cara" not in pg.content() and "🌻" not in pg.content()  # "Ana" is in a placeholder
        pg.fill("input[name=passphrase]", PASS)
        pg.tap("#unlock-form button[type=submit]")
        pg.wait_for_selector("#app-sections:not([hidden])", timeout=30000)
        ok(f"{name}_names_back_after_unlock", hidden_when_locked and "with Ana, Ben 🌻 and Cara" in pg.inner_text("#plans"))

        # Erase everything removes the groups too.
        pg.tap("#wipe")
        pg.evaluate("window.__saved()")
        ok(f"{name}_erase_removes_groups", pg.evaluate("localStorage.length") == 0 and plans_count(pg) == 0
           and "Cara" not in pg.content() and "🌻" not in pg.content())
        pg.screenshot(path=str(SHOT / f"s2r_{name}_group_after_erase.png"), full_page=True)
        ctx.close()
    b.close()

httpd.shutdown()
external = [u for u in reqs if not u.startswith(f"http://127.0.0.1:{port}/") and not u.startswith(("blob:", "sms:", "data:"))]
ok("no_external_requests", not external, external)
ok("no_console_errors", not errs, errs)
out = {"checks": checks, "passed": sum(checks.values()), "total": len(checks), "info": info,
       "screenshots": sorted(str(f) for f in SHOT.glob("s2r_*_group_*.png"))}
print(json.dumps(out, indent=1, ensure_ascii=False))
sys.exit(0 if all(checks.values()) else 1)
