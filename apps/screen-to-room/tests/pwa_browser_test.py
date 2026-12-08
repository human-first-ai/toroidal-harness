# SPDX-License-Identifier: MIT
# Contributor: Grok (Grokbot). Beta 0.2: headless-Chrome test that the app is installable and works
# offline: the service worker installs and controls the page, Chrome reports no installability
# errors, and with the network off AND the local server stopped the app still loads, checks its
# device rules from cache, and saves a plan. Runs a desktop profile and an Android (Pixel) profile.
# Run: python3 apps/screen-to-room/tests/pwa_browser_test.py   Exits 1 if any check fails.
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
from s2r.server import make_server  # noqa: E402

SHOT = REPO / "screenshots-out"
SHOT.mkdir(exist_ok=True)
SHELL = re.findall(r'"([^"]+)"', re.search(r"const SHELL = \[(.*?)\];", (APP / "web/sw.js").read_text(), re.S).group(1))
PROFILES = {
    "desktop": dict(viewport={"width": 1100, "height": 900}),
    "pixel": dict(
        user_agent="Mozilla/5.0 (Linux; Android 15; Pixel 9) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Mobile Safari/537.36",
        viewport={"width": 412, "height": 915}, device_scale_factor=2.625, is_mobile=True, has_touch=True),
}
checks, info, errs, reqs = {}, {}, [], []
ports = []


def ok(name, cond, detail=None):
    checks[name] = bool(cond)
    if detail is not None:
        info[name] = detail


with sync_playwright() as p:
    for name, prof in PROFILES.items():
        httpd = make_server(0)
        port = httpd.server_address[1]
        ports.append(port)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        url = f"http://127.0.0.1:{port}/"
        # A persistent (non-incognito) profile: Chrome never offers install in incognito.
        profile_dir = tempfile.TemporaryDirectory(prefix="s2r-pwa-")
        ctx = p.chromium.launch_persistent_context(profile_dir.name, executable_path="/usr/bin/google-chrome",
                                                   args=["--no-sandbox"], timezone_id="America/Chicago",
                                                   locale="en-US", **prof)
        pg = ctx.pages[0] if ctx.pages else ctx.new_page()
        pg.on("console", lambda m: errs.append((m.type, m.text)) if m.type in ("error", "warning") else None)
        pg.on("pageerror", lambda e: errs.append(("pageerror", str(e))))
        ctx.on("request", lambda r: reqs.append(r.url))
        pg.goto(url)
        pg.wait_for_function("() => document.querySelector('#offline-status').textContent.length > 0", timeout=20000)
        pg.wait_for_function("() => !!navigator.serviceWorker.controller", timeout=20000)
        ok(f"{name}_service_worker_controls_page", pg.evaluate("navigator.serviceWorker.controller.scriptURL").endswith("/sw.js"))
        ok(f"{name}_offline_ready_message", "offline" in pg.inner_text("#offline-status"))

        cdp = ctx.new_cdp_session(pg)
        inst = cdp.send("Page.getInstallabilityErrors")["installabilityErrors"]
        ok(f"{name}_chrome_reports_installable", inst == [], inst)
        am = cdp.send("Page.getAppManifest")
        ok(f"{name}_manifest_parses_without_errors", am.get("url", "").endswith("/manifest.webmanifest") and not am.get("errors"),
           am.get("errors"))
        icons = pg.evaluate("""async () => {
          const m = await (await fetch('manifest.webmanifest')).json();
          const out = [];
          for (const i of m.icons) { const bmp = await createImageBitmap(await (await fetch(i.src)).blob());
            out.push([i.src, `${bmp.width}x${bmp.height}`, i.sizes]); }
          return out; }""")
        ok(f"{name}_icons_decode_at_declared_sizes", icons and all(a == b2 for _, a, b2 in icons), icons)

        cached = pg.evaluate("""async () => { const keys = await caches.keys(); const out = [];
          for (const k of keys) for (const r of await (await caches.open(k)).keys()) out.push(new URL(r.url).pathname);
          return { keys, paths: out.sort() }; }""")
        want = sorted("/" if s == "./" else "/" + s for s in SHELL)
        ok(f"{name}_cache_holds_every_app_file", sorted(set(cached["paths"])) == want and len(cached["keys"]) == 1,
           {"keys": cached["keys"], "missing": sorted(set(want) - set(cached["paths"]))})

        # Go fully offline: stop the local server and cut the network.
        httpd.shutdown()
        httpd.server_close()
        ctx.set_offline(True)
        pg.reload()
        pg.wait_for_function("() => document.querySelector('#node-status').dataset.ok !== undefined", timeout=20000)
        ok(f"{name}_offline_reload_loads_app", pg.is_visible("#plan-form") and pg.title().startswith("Screen-to-Room"))
        ok(f"{name}_offline_device_rules_from_cache", pg.get_attribute("#node-status", "data-ok") == "true",
           pg.inner_text("#node-status"))
        pg.fill("input[name=title]", "Offline picnic")
        pg.fill("input[name=when1]", "2026-12-19T12:00")
        pg.click("#plan-form button[type=submit]")
        pg.wait_for_selector("#invite-panel:not([hidden])")
        pg.evaluate("window.__saved()")
        ok(f"{name}_offline_plan_saved", "Offline picnic" in pg.inner_text("#plans")
           and "Offline picnic" in (pg.evaluate("localStorage.getItem('s2r.v1')") or ""))
        pg.goto(url + "index.html?from=homescreen")
        pg.wait_for_selector("#plan-form")
        ok(f"{name}_offline_start_url_variant_loads", "Offline picnic" in pg.inner_text("#plans"))
        pg.screenshot(path=str(SHOT / f"s2r_{name}_offline.png"), full_page=True)
        ctx.close()
        profile_dir.cleanup()

allowed = tuple(f"http://127.0.0.1:{pt}/" for pt in ports)
external = [u for u in reqs if not u.startswith(allowed) and not u.startswith(("blob:", "data:"))]
ok("no_external_requests", not external, external)
# Chrome logs a failed network fetch when the rules file falls back to the cache while offline; that
# expected line is filtered, anything else fails the test.
unexpected = [e for e in errs if "net::ERR_INTERNET_DISCONNECTED" not in e[1]]
ok("no_unexpected_console_errors", not unexpected, unexpected)
out = {"checks": checks, "passed": sum(checks.values()), "total": len(checks), "info": info,
       "screenshots": [str(SHOT / f"s2r_{n}_offline.png") for n in PROFILES]}
print(json.dumps(out, indent=1, ensure_ascii=False))
sys.exit(0 if all(checks.values()) else 1)
