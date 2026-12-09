# SPDX-License-Identifier: MIT
# Contributor: Grok (Grokbot). Beta 0.2: headless-Chrome test of the passphrase lock (encryption at
# rest) in the web UI, including Python <-> browser compatibility of the stored envelope.
# Run: python3 apps/screen-to-room/tests/encryption_browser_test.py  (needs Playwright, Chrome and
# the `cryptography` package). Prints a JSON report; exits 1 if any check fails.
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

SHOT = REPO / "screenshots-out"
SHOT.mkdir(exist_ok=True)
PASS = "a long walk 🌲 by the river"
TITLE = "Dinner 🍝 at our place"
checks, info, errs, reqs = {}, {}, [], []


def ok(name, cond, detail=None):
    checks[name] = bool(cond)
    if detail is not None:
        info[name] = detail


def all_storage(pg):
    return pg.evaluate("JSON.stringify(Object.entries(localStorage))")


def raw(pg):
    return json.loads(pg.evaluate("localStorage.getItem('s2r.v1')") or "null")


def add_plan(pg, title):
    pg.fill("input[name=title]", title)
    pg.fill("input[name=when1]", "2026-12-18T18:30")
    pg.click("#plan-form button[type=submit]")
    pg.wait_for_selector("#invite-panel:not([hidden])")
    pg.evaluate("window.__saved()")


def unlock(pg, passphrase):
    pg.fill("#unlock-form input[name=passphrase]", passphrase)
    pg.click("#unlock-form button[type=submit]")
    pg.wait_for_function("() => !document.querySelector('#unlock-form button[type=submit]').disabled", timeout=30000)


httpd = make_server(0)
port = httpd.server_address[1]
threading.Thread(target=httpd.serve_forever, daemon=True).start()
URL = f"http://127.0.0.1:{port}/"

with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox"])
    ctx = b.new_context(viewport={"width": 1100, "height": 900}, timezone_id="America/Chicago", locale="en-US")
    pg = ctx.new_page()
    pg.on("console", lambda m: errs.append((m.type, m.text)) if m.type in ("error", "warning") else None)
    pg.on("pageerror", lambda e: errs.append(("pageerror", str(e))))
    pg.on("request", lambda r: reqs.append(r.url))
    pg.on("dialog", lambda d: d.accept())
    pg.goto(URL)
    pg.wait_for_function("document.querySelector('#node-status').dataset.ok !== undefined")
    ok("starts_unlocked_without_lock", pg.is_hidden("#lock-panel") and pg.is_visible("#protect-off"))
    pg.click("#load-sample")
    add_plan(pg, TITLE)

    # Validation: mismatch and too short are refused and nothing is encrypted.
    pg.fill("input[name=pass1]", PASS)
    pg.fill("input[name=pass2]", PASS + "x")
    pg.click("#protect-form button[type=submit]")
    mismatch = pg.inner_text("#err-pass2")  # beta 0.4: the message sits under the field it is about
    pg.fill("input[name=pass1]", "short")
    pg.fill("input[name=pass2]", "short")
    pg.click("#protect-form button[type=submit]")
    short = pg.inner_text("#err-pass1")
    ok("protect_rejects_mismatch_and_short", "do not match" in mismatch and "at least 8" in short
       and pg.get_attribute("input[name=pass1]", "aria-invalid") == "true"
       and not vault.is_envelope(raw(pg)), [mismatch, short])

    # Turn the lock on.
    pg.fill("input[name=pass1]", PASS)
    pg.fill("input[name=pass2]", PASS)
    pg.click("#protect-form button[type=submit]")
    pg.wait_for_selector("#protect-on:not([hidden])", timeout=30000)
    pg.evaluate("window.__saved()")
    env = raw(pg)
    store = all_storage(pg)
    ok("protect_stores_envelope_600k_rounds", vault.is_envelope(env) and env["iterations"] == 600_000
       and env["cipher"] == "AES-256-GCM", {k: env[k] for k in ("format", "kdf", "iterations", "cipher")})
    ok("no_plaintext_left_in_local_storage", "Dinner" not in store and "Coffee" not in store and "walk" not in store)
    ok("passphrase_fields_cleared", pg.input_value("input[name=pass1]") == "" and pg.input_value("input[name=pass2]") == "")
    data, _ = vault.open_envelope(env, PASS)
    ok("python_decrypts_browser_store", [x["title"] for x in data["plans"]] == ["Coffee and a walk", "Catch-up call", TITLE])
    pg.screenshot(path=str(SHOT / "s2r_lock_on.png"), full_page=True)

    # Saves while the lock is on stay encrypted, with a fresh IV.
    add_plan(pg, "Second plan, also secret")
    env2 = raw(pg)
    ok("later_saves_stay_encrypted_fresh_iv", vault.is_envelope(env2) and env2["iv"] != env["iv"]
       and env2["salt"] == env["salt"] and "Second plan" not in all_storage(pg)
       and vault.open_envelope(env2, PASS)[0]["plans"][-1]["title"] == "Second plan, also secret")

    # Reload: locked, nothing readable on screen.
    pg.reload()
    pg.wait_for_selector("#lock-panel:not([hidden])")
    ok("reload_shows_lock_screen", pg.is_hidden("#app-sections") and TITLE not in pg.inner_text("body")
       and pg.evaluate("document.activeElement.name") == "passphrase")
    pg.screenshot(path=str(SHOT / "s2r_locked.png"), full_page=True)
    unlock(pg, "not my passphrase")
    ok("wrong_passphrase_refused", pg.is_visible("#lock-panel") and "did not unlock" in pg.inner_text("#unlock-error"),
       pg.inner_text("#unlock-error"))
    unlock(pg, PASS)
    pg.wait_for_selector("#app-sections:not([hidden])")
    ok("right_passphrase_unlocks", TITLE in pg.inner_text("#plans") and pg.is_visible("#protect-on")
       and pg.input_value("#unlock-form input[name=passphrase]") == "")

    # Lock now drops the data from the page.
    pg.click("#lock-now")
    pg.wait_for_selector("#lock-panel:not([hidden])")
    ok("lock_now_hides_data", TITLE not in pg.content() and pg.is_hidden("#app-sections"))
    unlock(pg, PASS)
    pg.wait_for_selector("#app-sections:not([hidden])")

    # Turn it off: plain JSON again, no lock after reload.
    pg.click("#protect-remove")
    pg.wait_for_selector("#protect-off:not([hidden])")
    pg.evaluate("window.__saved()")
    plain = raw(pg)
    pg.reload()
    pg.wait_for_selector("#app-sections:not([hidden])")
    ok("turn_off_returns_to_plain_storage", not vault.is_envelope(plain) and plain["plans"][2]["title"] == TITLE
       and pg.is_hidden("#lock-panel") and TITLE in pg.inner_text("#plans"))

    # A store sealed by the Python CLI unlocks in the browser.
    py_env = vault.seal({"version": 1, "plans": [{"id": "abcdef123456", "title": "Made in the CLI", "offline_step": "phone_call",
                         "options": ["2026-12-20T10:00"], "duration_minutes": 30, "status": "planned", "created": "2026-12-08"}],
                         "reflections": []}, vault.new_key(PASS))
    pg.evaluate("e => localStorage.setItem('s2r.v1', e)", json.dumps(py_env))
    pg.reload()
    pg.wait_for_selector("#lock-panel:not([hidden])")
    unlock(pg, PASS)
    pg.wait_for_selector("#app-sections:not([hidden])")
    ok("browser_unlocks_python_store", "Made in the CLI" in pg.inner_text("#plans"))

    # Forgotten passphrase: erase from the lock screen.
    pg.click("#lock-now")
    pg.wait_for_selector("#lock-panel:not([hidden])")
    pg.click("#forgot summary")  # beta 0.5: erase sits behind "Forgot your passphrase?"
    pg.click("#wipe-locked")
    pg.wait_for_selector("#app-sections:not([hidden])")
    pg.evaluate("window.__saved()")
    ok("erase_from_lock_screen_works", pg.evaluate("localStorage.getItem('s2r.v1')") is None
       and "No plans yet." in pg.inner_text("#plans") and pg.is_visible("#protect-off"))
    ctx.close()
    b.close()

httpd.shutdown()
external = [u for u in reqs if not u.startswith(f"http://127.0.0.1:{port}/") and not u.startswith(("blob:", "data:"))]
ok("no_external_requests", not external, external)
ok("no_console_errors", not errs, errs)
out = {"checks": checks, "passed": sum(checks.values()), "total": len(checks), "info": info,
       "screenshots": [str(SHOT / "s2r_lock_on.png"), str(SHOT / "s2r_locked.png")]}
print(json.dumps(out, indent=1, ensure_ascii=False))
sys.exit(0 if all(checks.values()) else 1)
