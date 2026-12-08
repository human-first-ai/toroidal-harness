# SPDX-License-Identifier: MIT
# Contributor: Grok (Grokbot). Beta 0.2 accessibility test in headless Chrome:
# 1. axe-core (pinned in tests/package.json, test-only, never shipped) against WCAG 2.0/2.1/2.2 A
#    and AA rules, in every UI state, at desktop and phone sizes. Any violation fails the test.
# 2. Keyboard: every control reachable with Tab, visible focus ring, no trap, and the whole
#    plan -> invite -> reflect flow done with the keyboard alone (dates are filled programmatically).
# 3. Screen-reader names: every control in Chrome's accessibility tree has a name; landmarks,
#    headings, live regions and the page language are present.
# 4. Reflow at 320 px wide, and reduced motion respected.
# Real screen readers (VoiceOver, TalkBack, NVDA) are not tested here [VERIFY].
# Run: (cd apps/screen-to-room/tests && npm ci) && python3 apps/screen-to-room/tests/a11y_browser_test.py
import json
import pathlib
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
AXE_VERSION = json.loads((AXE.parent / "package.json").read_text())["version"]
TAGS = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"]
SHOT = REPO / "screenshots-out"
SHOT.mkdir(exist_ok=True)
PASS = "keyboard only please"
checks, info, errs, reqs = {}, {}, [], []
scans = {}


def ok(name, cond, detail=None):
    checks[name] = bool(cond)
    if detail is not None:
        info[name] = detail


def axe(pg, label):
    res = pg.evaluate("""async (tags) => {
      const r = await axe.run(document, { runOnly: { type: 'tag', values: tags }, resultTypes: ['violations'] });
      return { violations: r.violations.map(v => ({ id: v.id, impact: v.impact, nodes: v.nodes.map(n => n.target.join(' ')).slice(0, 5) })),
               passes: r.passes.length, incomplete: r.incomplete.map(v => v.id) }; }""", TAGS)
    scans[label] = {"violations": len(res["violations"]), "rules_passed": res["passes"], "needs_review": res["incomplete"]}
    ok(f"axe_{label}", not res["violations"], res["violations"] or None)


def wait_saved(pg):
    pg.evaluate("window.__saved()")


def scan_all_states(pg, prefix):
    pg.goto(URL)
    pg.wait_for_function("() => document.querySelector('#node-status').dataset.ok !== undefined")
    axe(pg, f"{prefix}_empty")
    pg.click("#plan-form button[type=submit]")  # nothing filled in: error message shown
    axe(pg, f"{prefix}_plan_form_error")
    pg.click("#load-sample")
    axe(pg, f"{prefix}_with_plans")
    pg.click("#plans li:first-child button:has-text('Invite')")
    axe(pg, f"{prefix}_invite_open")
    pg.click("#plans li:first-child button:has-text('It happened')")
    pg.wait_for_selector("#reflect-panel:not([hidden])")
    pg.click("#reflect-form button[type=submit]")  # required field empty: error shown
    axe(pg, f"{prefix}_reflect_open_with_error")
    pg.fill("input[name=pass1]", PASS)
    pg.fill("input[name=pass2]", PASS)
    pg.click("#protect-form button[type=submit]")
    pg.wait_for_selector("#protect-on:not([hidden])", timeout=30000)
    wait_saved(pg)
    axe(pg, f"{prefix}_lock_on")
    pg.reload()
    pg.wait_for_selector("#lock-panel:not([hidden])")
    pg.fill("input[name=passphrase]", "wrong passphrase")
    pg.click("#unlock-form button[type=submit]")
    pg.wait_for_function("() => document.querySelector('#unlock-error').textContent.length > 0", timeout=30000)
    axe(pg, f"{prefix}_lock_screen_with_error")
    pg.screenshot(path=str(SHOT / f"s2r_a11y_{prefix}_lock_screen.png"), full_page=True)
    pg.click("#forgot summary")  # beta 0.5: erase sits behind "Forgot your passphrase?"
    pg.click("#wipe-locked")
    pg.wait_for_selector("#app-sections:not([hidden])")


FOCUSABLE_JS = """() => [...document.querySelectorAll('button, input, textarea, select, a[href], [tabindex]:not([tabindex="-1"])')]
  .filter(el => !el.disabled && el.offsetParent !== null && !el.closest('[hidden]'))
  .filter(el => !(el.type === 'radio' && !el.checked))
  .map(el => el.id || el.name || el.textContent.trim().slice(0, 30))"""
ACTIVE_JS = """() => { const el = document.activeElement; if (!el || el === document.body) return null;
  const cs = getComputedStyle(el);
  return { key: el.id || el.name || el.textContent.trim().slice(0, 30),
           ring: (cs.outlineStyle !== 'none' && parseFloat(cs.outlineWidth) >= 2) || cs.boxShadow !== 'none' }; }"""


def keyboard_checks(pg):
    pg.goto(URL)
    pg.wait_for_function("() => document.querySelector('#node-status').dataset.ok !== undefined")
    pg.click("#load-sample")
    wait_saved(pg)
    pg.goto(URL)  # start fresh with the mouse untouched
    pg.wait_for_function("() => document.querySelector('#node-status').dataset.ok !== undefined")
    expected = pg.evaluate(FOCUSABLE_JS)
    seen, no_ring = [], []
    for _ in range(len(expected) * 8):  # date/time inputs take one Tab per segment (month, day, ...)
        pg.keyboard.press("Tab")
        a = pg.evaluate(ACTIVE_JS)
        if a is None:
            break
        if seen and a["key"] == seen[-1]:
            continue
        if seen and a["key"] == seen[0]:
            break
        seen.append(a["key"])
        if not a["ring"] and a["key"] not in no_ring:
            no_ring.append(a["key"])
    ok("keyboard_every_control_reachable_in_order", seen[:len(expected)] == expected,
       {"missing": [e for e in expected if e not in seen], "count": len(expected)})
    ok("keyboard_visible_focus_ring_on_every_control", not no_ring, no_ring or None)
    pg.keyboard.press("Shift+Tab")
    ok("keyboard_no_trap_shift_tab_moves_back", pg.evaluate(ACTIVE_JS) is not None)

    # Keyboard-only flow. Start from the top of the page.
    pg.goto(URL)
    pg.wait_for_function("() => document.querySelector('#node-status').dataset.ok !== undefined")
    pg.keyboard.press("Tab")
    ok("keyboard_first_tab_reaches_language_switch", pg.evaluate("document.activeElement.id") == "lang-select")
    pg.keyboard.press("Tab")
    ok("keyboard_second_tab_reaches_title", pg.evaluate("document.activeElement.name") == "title")
    pg.keyboard.type("Walk at the lake")
    pg.keyboard.press("Tab")
    pg.keyboard.press("ArrowRight")  # radio group: arrow keys choose
    ok("keyboard_radio_arrow_selects_phone_call", pg.evaluate("document.querySelector('input[value=phone_call]').checked"))
    pg.fill("input[name=when1]", "2026-12-20T09:00")  # date picker: filled programmatically (see header)
    pg.focus("input[name=title]")
    pg.keyboard.press("Enter")  # implicit submit
    pg.wait_for_selector("#invite-panel:not([hidden])")
    ok("keyboard_enter_saves_plan_focus_moves_to_invite", pg.evaluate("document.activeElement.id") == "h-invite")
    pg.keyboard.press("Tab")
    ok("keyboard_tab_from_invite_heading_reaches_invite_text", pg.evaluate("document.activeElement.id") == "invite-text")
    # Go back to the new plan's "It happened" button by keyboard.
    for _ in range(60):
        pg.keyboard.press("Shift+Tab")
        if pg.evaluate("document.activeElement.textContent === 'It happened' && document.activeElement.closest('li').textContent.includes('Walk at the lake')"):
            break
    pg.keyboard.press("Enter")
    pg.wait_for_selector("#reflect-panel:not([hidden])")
    ok("keyboard_it_happened_opens_reflect_focus_moves", pg.evaluate("document.activeElement.id") == "h-reflect")
    pg.keyboard.press("Tab")
    pg.keyboard.type("Easy to talk while walking.")
    pg.keyboard.press("Tab")  # carry forward (left empty)
    pg.keyboard.press("Tab")  # beta 0.4: what happened that you couldn't control?
    pg.keyboard.type("The rain started early.")
    pg.keyboard.press("Tab")  # one small step that's yours
    pg.keyboard.type("Bring an umbrella.")
    order = []
    for _ in range(3):  # timer 10, timer 20, then the next offline step
        pg.keyboard.press("Tab")
        order.append(pg.evaluate("document.activeElement.id || document.activeElement.name"))
    ok("keyboard_reflection_reaches_hands_questions_and_timer", order == ["timer-10", "timer-20", "next"], order)
    pg.keyboard.type("Same walk next month")
    pg.keyboard.press("Enter")
    pg.wait_for_selector("#reflect-panel[hidden]", state="attached")
    ok("keyboard_reflection_saved_focus_not_lost", pg.evaluate("document.activeElement.id") == "h-plans"
       and "Reflection saved" in pg.inner_text("#plans-status"))
    pg.keyboard.press("Tab")
    ok("keyboard_continues_after_reflection", pg.evaluate("document.activeElement.tagName") == "BUTTON")


def tree_checks(pg, cdp):
    nodes = cdp.send("Accessibility.getFullAXTree")["nodes"]
    interactive = {"button", "textbox", "radio", "checkbox", "spinbutton", "combobox", "link", "searchbox", "slider"}
    unnamed, roles = [], {}
    for n in nodes:
        if n.get("ignored"):
            continue
        role = n.get("role", {}).get("value")
        roles[role] = roles.get(role, 0) + 1
        if role in interactive and not (n.get("name", {}).get("value") or "").strip():
            unnamed.append(role)
    ok("sr_every_control_has_a_name", not unnamed, unnamed or None)
    ok("sr_landmarks_banner_main_contentinfo", all(roles.get(r) for r in ("banner", "main", "contentinfo")),
       {r: roles.get(r, 0) for r in ("banner", "main", "contentinfo")})
    heads = pg.evaluate("[...document.querySelectorAll('h1,h2,h3')].filter(h => h.offsetParent !== null).map(h => +h.tagName[1])")
    ok("sr_one_h1_and_no_skipped_levels", heads.count(1) == 1 and all(b - a <= 1 for a, b in zip(heads, heads[1:])), heads)
    live = pg.evaluate("""() => ({ status: [...document.querySelectorAll('[role=status]')].map(e => e.id),
                                   alert: [...document.querySelectorAll('[role=alert]')].map(e => e.id) })""")
    ok("sr_live_regions_for_status_and_errors",
       {"sms-status", "protect-status", "plans-status", "share-status", "link-status", "backup-status", "keepsake-status"} <= set(live["status"])
       and {"plan-error", "reflect-error", "unlock-error", "protect-error"} <= set(live["alert"])
       # beta 0.4 (L4): the two notices shown on every page load are not read out each time
       and not {"node-status", "offline-status"} & set(live["status"]), live)
    ok("sr_page_language_set", pg.evaluate("document.documentElement.lang") == "en")


httpd = make_server(0)
port = httpd.server_address[1]
threading.Thread(target=httpd.serve_forever, daemon=True).start()
URL = f"http://127.0.0.1:{port}/"

with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox"])
    for prefix, prof in {
        "desktop": dict(viewport={"width": 1100, "height": 900}),
        "phone": dict(viewport={"width": 390, "height": 844}, device_scale_factor=3, is_mobile=True, has_touch=True,
                      user_agent="Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 Mobile/15E148 Safari/604.1"),
    }.items():
        ctx = b.new_context(timezone_id="America/Chicago", locale="en-US", **prof)
        ctx.add_init_script(path=str(AXE))  # injected by the test harness only; the app's CSP is unchanged
        pg = ctx.new_page()
        pg.on("console", lambda m: errs.append((m.type, m.text)) if m.type in ("error", "warning") else None)
        pg.on("pageerror", lambda e: errs.append(("pageerror", str(e))))
        pg.on("request", lambda r: reqs.append(r.url))
        pg.on("dialog", lambda d: d.accept())
        scan_all_states(pg, prefix)
        if prefix == "desktop":
            keyboard_checks(pg)
            pg.click("#load-sample")
            pg.click("#plans li:first-child button:has-text('Invite')")
            tree_checks(pg, ctx.new_cdp_session(pg))
        ctx.close()

    # Reflow: 320 CSS px wide (WCAG 1.4.10) with no sideways scrolling.
    ctx = b.new_context(viewport={"width": 320, "height": 640})
    pg = ctx.new_page()
    pg.goto(URL)
    pg.click("#load-sample")
    pg.click("#plans li:first-child button:has-text('Invite')")
    ok("reflow_320px_no_horizontal_scroll", pg.evaluate("document.documentElement.scrollWidth <= 320"),
       pg.evaluate("document.documentElement.scrollWidth"))
    pg.screenshot(path=str(SHOT / "s2r_a11y_320px.png"), full_page=True)
    ctx.close()

    # Reduced motion: opening a panel jumps straight there instead of animating.
    ctx = b.new_context(viewport={"width": 1100, "height": 600}, reduced_motion="reduce")
    pg = ctx.new_page()
    pg.goto(URL)
    pg.click("#load-sample")
    in_view = pg.evaluate("""() => { document.querySelector('#plans li button').click();
      const r = document.querySelector('#invite-panel').getBoundingClientRect(); return r.top >= 0 && r.top < innerHeight; }""")
    ok("reduced_motion_scrolls_instantly", in_view)
    ctx.close()
    b.close()

httpd.shutdown()
external = [u for u in reqs if not u.startswith(f"http://127.0.0.1:{port}/") and not u.startswith(("blob:", "data:"))]
ok("no_external_requests", not external, external)
ok("no_console_errors", not errs, errs)
out = {"axe_core": AXE_VERSION, "axe_tags": TAGS, "scans": scans, "checks": checks, "passed": sum(checks.values()),
       "total": len(checks), "info": info}
print(json.dumps(out, indent=1, ensure_ascii=False))
sys.exit(0 if all(checks.values()) else 1)
