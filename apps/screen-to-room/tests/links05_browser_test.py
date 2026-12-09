# SPDX-License-Identifier: MIT
# Contributor: Grok (Grokbot), 2026-12-08. Beta 0.5 links, keys and updates, in headless Chrome:
# 1. A shared link stays until the person decides: a reload shows the preview again; a link opened
#    while locked waits (and says so) and survives a reload; erasing from the lock screen shows it.
# 2. The same plan link saved twice is recognised ("already in your plans"), with or without names.
# 3. Plain links say anyone with the link can read them; a passphrase-locked link ("s1.") hides the
#    plan until the right passphrase is typed; Python opens the browser's locked link.
# 4. Co-signing: no people count in the link, a new key for every keepsake (none in backups), the
#    reply link can be shown again, a reply already added says so, a third signer is refused, and
#    signatures made with a beta 0.4 device key are still recognised.
# 5. Updates: when a new version's service worker takes over, a calm notice offers a reload, and the
#    reload shows the new files (they are fetched past the HTTP cache).
# No request leaves 127.0.0.1. Run: (cd apps/screen-to-room/tests && npm ci) && python3 apps/screen-to-room/tests/links05_browser_test.py
import base64
import functools
import http.server
import json
import pathlib
import re
import shutil
import sys
import tempfile
import threading

from playwright.sync_api import sync_playwright

APP = pathlib.Path(__file__).resolve().parents[1]
REPO = APP.parents[1]
sys.path.insert(0, str(APP))
from s2r import keepsake, share, vault  # noqa: E402
from s2r.server import make_server  # noqa: E402

AXE = APP / "tests" / "node_modules" / "axe-core" / "axe.min.js"
if not AXE.exists():
    sys.exit("axe-core missing: run `npm ci` in apps/screen-to-room/tests")
TAGS = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"]
EN = json.loads((APP / "web/i18n/en.json").read_text(encoding="utf-8"))
ES = {**EN, **json.loads((APP / "web/i18n/es.json").read_text(encoding="utf-8"))}
SHOT = REPO / "screenshots-out"
SHOT.mkdir(exist_ok=True)
PASS = "a long test passphrase"
LINK_PASS = "link passphrase 2026"
checks, info, errs, reqs, scans = {}, {}, [], [], {}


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


def new_page(b, tz="America/Chicago", sw="block", **kw):
    ctx = b.new_context(service_workers=sw, accept_downloads=True, timezone_id=tz, **kw)
    ctx.add_init_script(path=str(AXE))  # test harness only; the app's CSP is unchanged
    pg = ctx.new_page()
    pg.on("console", lambda m: errs.append((m.type, m.text)) if m.type in ("error", "warning") else None)
    pg.on("pageerror", lambda e: errs.append(("pageerror", str(e))))
    pg.on("request", lambda r: reqs.append(r.url))
    pg.on("dialog", lambda d: d.accept())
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


def happened(pg, title):
    pg.click(f"#plans li:has(h3:text-is('{title}')) button >> nth=1")
    pg.wait_for_selector("#reflect-panel:not([hidden])")


def open_keepsake(pg, title):
    pg.click(f"#loom button.thread:has(.caption:text-is('{title}'))")
    pg.wait_for_selector("#keepsake-panel:not([hidden])")


def ask_link(pg, title):
    open_keepsake(pg, title)
    pg.click("#cosign-make")
    pg.wait_for_selector("#cosign-out:not([hidden])")
    return pg.input_value("#cosign-url")


def frag(url):
    return url.split("#", 1)[1]


def lock(pg):
    pg.fill("#protect-form input[name=pass1]", PASS)
    pg.fill("#protect-form input[name=pass2]", PASS)
    pg.click("#protect-form button[type=submit]")
    pg.wait_for_selector("#protect-on:not([hidden])", timeout=30000)


def unlock(pg):
    pg.fill("#unlock-form input[name=passphrase]", PASS)
    pg.click("#unlock-form button[type=submit]")
    pg.wait_for_selector("#app-sections:not([hidden])", timeout=30000)


httpd = make_server(0)
port = httpd.server_address[1]
threading.Thread(target=httpd.serve_forever, daemon=True).start()
URL = f"http://127.0.0.1:{port}/"

# A plain static server over a copy of web/, so the test can publish a "new version" (service workers
# need localhost or HTTPS; 127.0.0.1 counts).
SITE = pathlib.Path(tempfile.mkdtemp(prefix="s2r-update-")) / "web"
shutil.copytree(APP / "web", SITE)
shutil.copy(APP / "node.manifest.json", SITE / "node.manifest.json")


class Static(http.server.SimpleHTTPRequestHandler):
    extensions_map = {**http.server.SimpleHTTPRequestHandler.extensions_map, ".mjs": "text/javascript", ".js": "text/javascript",
                      ".webmanifest": "application/manifest+json", ".json": "application/json"}

    def log_message(self, *a):
        pass

    def end_headers(self):
        self.send_header("Cache-Control", "max-age=600")  # like a static host: files may sit in the HTTP cache
        super().end_headers()


static = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Static, directory=str(SITE)))
sport = static.server_address[1]
threading.Thread(target=static.serve_forever, daemon=True).start()
SURL = f"http://127.0.0.1:{sport}/"

with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox"])

    # ---- sender A makes a plan and two links -------------------------------------------------------------
    A, pa = new_page(b, viewport={"width": 1100, "height": 900}, locale="en-US")
    pa.goto(URL)
    ready(pa)
    plan(pa, "Lake walk", people="Ana, Ben", place="North shore")
    ok("share_hint_says_anyone_can_read_it", "Anyone who has the link can read what is in it" in pa.inner_text(".share .hint"))
    pa.click("#share-make")
    plain = pa.input_value("#share-url")
    pa.check("#share-names")
    pa.click("#share-make")
    named = pa.input_value("#share-url")

    # ---- 1. the link stays until the person decides -------------------------------------------------------
    B, pb = new_page(b, viewport={"width": 1100, "height": 900}, locale="en-US")
    pb.goto(plain)
    ready(pb)
    pb.wait_for_selector("#link-panel:not([hidden])")
    ok("plain_preview_says_anyone_can_read_it", pb.inner_text("#link-note") == EN["link.readable"]
       and pb.inner_text("#link-intro") == EN["link.plan_intro"])
    ok("link_stays_in_the_address_bar_until_a_choice", "#p1." in pb.url)
    pb.reload()
    ready(pb)
    pb.wait_for_selector("#link-panel:not([hidden])")
    ok("reload_shows_the_same_preview", "Lake walk" in pb.inner_text("#link-body") and not store(pb))
    pb.click("#link-dismiss")
    ok("dont_save_clears_the_link", pb.evaluate("location.hash") == "" and pb.inner_text("#plans-status") == EN["link.dismissed"])
    pb.reload()
    ready(pb)
    ok("after_dont_save_a_reload_shows_nothing", pb.is_hidden("#link-panel"))

    # ---- 2. the same plan twice -----------------------------------------------------------------------------
    pb.goto(plain)
    pb.wait_for_selector("#link-panel:not([hidden])")
    pb.click("#link-accept")
    ok("save_clears_the_link", pb.evaluate("location.hash") == "" and len(store(pb)["plans"]) == 1)
    pb.goto(URL)
    pb.goto(named)
    pb.wait_for_selector("#link-panel:not([hidden])")
    ok("same_plan_again_is_recognised", pb.inner_text("#link-intro") == EN["link.already_plan"] and pb.is_hidden("#link-accept")
       and pb.is_visible("#link-close") and len(store(pb)["plans"]) == 1)
    axe(pb, "en_already_saved_preview")
    pb.screenshot(path=str(SHOT / "s2r_v05_link_already_saved.png"), full_page=True)
    pb.click("#link-close")
    ok("close_after_duplicate_saves_nothing", len(store(pb)["plans"]) == 1 and pb.evaluate("location.hash") == "")
    pa.goto(plain)
    pa.wait_for_selector("#link-panel:not([hidden])")
    ok("sender_opening_own_link_sees_already_saved", pa.inner_text("#link-intro") == EN["link.already_plan"])
    pa.click("#link-close")

    # ---- 1b. a link opened while locked waits for the unlock ------------------------------------------------
    C, pc = new_page(b, viewport={"width": 1100, "height": 900}, locale="en-US")
    pc.goto(URL)
    ready(pc)
    lock(pc)
    pc.click("#lock-now")
    pc.wait_for_selector("#lock-panel:not([hidden])")
    pc.goto(named)
    pc.wait_for_selector("#lock-link:not([hidden])")
    ok("locked_app_says_a_link_is_waiting", pc.inner_text("#lock-link") == EN["link.waiting_locked"] and "#p1." in pc.url)
    ok("erase_is_not_right_under_unlock", not pc.is_visible("#wipe-locked") and pc.is_visible("#forgot summary"))
    axe(pc, "en_lock_screen_link_waiting")
    pc.screenshot(path=str(SHOT / "s2r_v05_lock_screen_link_waiting.png"), full_page=True)
    pc.reload()
    pc.wait_for_selector("#lock-panel:not([hidden])")
    ok("waiting_link_survives_a_reload_while_locked", pc.inner_text("#lock-link") == EN["link.waiting_locked"] and "#p1." in pc.url)
    unlock(pc)
    pc.wait_for_selector("#link-panel:not([hidden])")
    ok("unlock_shows_the_waiting_link", "Ana and Ben" in pc.inner_text("#link-body") and pc.is_hidden("#lock-link"))
    pc.click("#lock-now")
    pc.wait_for_selector("#lock-panel:not([hidden])")
    pc.click("#forgot summary")
    pc.click("#wipe-locked")
    pc.wait_for_selector("#link-panel:not([hidden])")
    ok("erase_from_lock_screen_then_shows_the_link", pc.is_visible("#app-sections") and "Lake walk" in pc.inner_text("#link-body"))
    C.close()

    # ---- 3. a passphrase-locked link ---------------------------------------------------------------------------
    pa.click("#plans li:has(h3:text-is('Lake walk')) button >> nth=0")
    pa.check("#share-lock")
    pa.fill("#share-pass", "short")
    pa.click("#share-make")
    ok("locked_link_needs_a_real_passphrase", pa.get_attribute("#share-pass", "aria-invalid") == "true" and pa.is_hidden("#share-out"))
    pa.fill("#share-pass", LINK_PASS)
    pa.click("#share-make")
    pa.wait_for_selector("#share-out:not([hidden])", timeout=30000)
    locked = pa.input_value("#share-url")
    ok("locked_link_made", frag(locked).startswith("s1.") and pa.inner_text("#share-status") == EN["share.made_locked"]
       and pa.input_value("#share-pass") == "")
    raw = base64.urlsafe_b64decode(frag(locked)[3:] + "=" * (-len(frag(locked)[3:]) % 4))
    ok("locked_link_hides_the_plan", b"Lake" not in raw and b"North" not in raw)
    ok("python_opens_the_browsers_locked_link", share.fragment_to_plan(share.unlock_fragment(locked, LINK_PASS))["title"] == "Lake walk")
    axe(pa, "en_share_locked_link")
    D, pd = new_page(b, tz="Europe/Madrid", locale="es-ES", viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True)
    pd.goto(locked)
    ready(pd)
    pd.wait_for_selector("#link-pass-form:not([hidden])")
    ok("locked_link_asks_for_its_passphrase", pd.inner_text("#link-intro") == ES["link.locked_intro"] and pd.is_hidden("#link-accept")
       and pd.inner_text("#link-body") == "")
    axe(pd, "es_locked_link_form")
    pd.screenshot(path=str(SHOT / "s2r_v05_es_locked_link.png"), full_page=True)
    pd.reload()
    ready(pd)
    pd.wait_for_selector("#link-pass-form:not([hidden])")
    ok("locked_link_survives_a_reload", "#s1." in pd.url)
    pd.fill("#link-pass-form input[name=pass]", "not the passphrase")
    pd.click("#link-pass-form button[type=submit]")
    pd.wait_for_function("() => document.querySelector('#err-link-pass').textContent", timeout=30000)
    ok("wrong_link_passphrase_says_so", pd.inner_text("#err-link-pass") == ES["link.wrong_pass"])
    pd.fill("#link-pass-form input[name=pass]", LINK_PASS)
    pd.click("#link-pass-form button[type=submit]")
    pd.wait_for_selector("#link-actions:not([hidden])", timeout=30000)
    ok("right_passphrase_shows_the_preview", "Lake walk" in pd.inner_text("#link-body") and pd.inner_text("#link-note") == ES["link.readable_locked"]
       and pd.is_hidden("#link-pass-form"))
    pd.click("#link-accept")
    ok("locked_link_plan_saved", [x["title"] for x in store(pd)["plans"]] == ["Lake walk"] and pd.evaluate("location.hash") == "")
    D.close()

    # ---- 4. co-signing -----------------------------------------------------------------------------------------
    happened(pa, "Lake walk")
    plan(pa, "Tea", people="Ana")
    happened(pa, "Tea")
    ask = ask_link(pa, "Lake walk")
    o = json.loads(base64.urlsafe_b64decode(frag(ask)[3:] + "=" * (-len(frag(ask)[3:]) % 4)))
    ok("cosign_link_has_no_people_count", "n" not in o and o["v"] == 2 and sorted(o) == ["d", "id", "k", "pub", "sig", "t", "v"], sorted(o))
    pa.click("#keepsake-close")
    ask_tea = ask_link(pa, "Tea")
    st = store(pa)
    pubs = {k: v["pub"] for k, v in st["keys"].items()}
    ok("a_new_key_for_every_keepsake", len(pubs) == 2 and len(set(pubs.values())) == 2 and "device" not in st, pubs)
    sig_pubs = {k["title"]: k["sigs"][0]["pub"] for k in st["keepsakes"]}
    ok("each_keepsake_signed_with_its_own_key", sig_pubs["Lake walk"] != sig_pubs["Tea"])
    pa.fill("#backup-form input[name=pass1]", PASS)
    pa.fill("#backup-form input[name=pass2]", PASS)
    with pa.expect_download() as dl:
        pa.click("#backup-form button[type=submit]")
    backup = share.open_backup(json.loads(pathlib.Path(dl.value.path()).read_text()), PASS)
    ok("signing_keys_never_go_into_a_backup", "keys" not in backup and "device" not in backup and "jwk" not in json.dumps(backup))
    pb.goto(URL)
    pb.goto(ask)
    pb.wait_for_selector("#link-panel:not([hidden])")
    pb.click("#link-accept")
    pb.wait_for_selector("#link-reply:not([hidden])")
    reply = pb.input_value("#link-reply-url")
    ok("after_signing_only_close_is_offered", pb.is_hidden("#link-dismiss") and pb.is_hidden("#link-accept") and pb.is_visible("#link-close")
       and pb.evaluate("location.hash") == "")
    nameless = pb.evaluate("""() => [...document.querySelectorAll('button')].filter(b => b.offsetParent !== null && !b.textContent.trim()).map(b => b.id)""")
    ok("after_signing_no_nameless_buttons", nameless == [], nameless)
    axe(pb, "en_after_signing")
    sb = store(pb)
    kid = keepsake.fragment_to_ask(frag(ask))[0]["id"]
    ok("signer_uses_a_key_for_this_keepsake", list(sb["keys"]) == [kid] and "device" not in sb)
    pb.click("#link-close")
    pb.reload()
    ready(pb)
    open_keepsake(pb, "Lake walk")
    ok("reply_link_can_be_shown_again", pb.is_visible("#reply-again"))
    pb.click("#reply-again")
    ok("shown_again_is_the_same_reply_link", pb.input_value("#reply-again-url") == reply and pb.inner_text("#keepsake-status") == EN["keepsake.reply_shown"])
    axe(pb, "en_keepsake_reply_again")
    pb.screenshot(path=str(SHOT / "s2r_v05_reply_link_again.png"), full_page=True)
    pa.goto(reply)
    pa.wait_for_selector("#link-panel:not([hidden])")
    pa.click("#link-accept")
    pa.wait_for_selector("#keepsake-panel:not([hidden])")
    ka = next(k for k in store(pa)["keepsakes"] if k["id"] == kid)
    ok("reply_adds_the_second_signature", len(ka["sigs"]) == 2 and all(keepsake.verify(ka, s) for s in ka["sigs"]))
    ok("reply_link_not_shown_again_on_the_senders_copy", pa.is_hidden("#reply-again"))
    pa.goto(reply)
    pa.wait_for_selector("#link-status:text-is('" + EN["link.sig_already"] + "')")
    ok("reply_already_added_says_so", pa.is_hidden("#link-accept") and len(next(k for k in store(pa)["keepsakes"] if k["id"] == kid)["sigs"]) == 2)
    pa.click("#link-close")
    E, pe = new_page(b, viewport={"width": 1100, "height": 900}, locale="en-US")
    pe.goto(ask)
    ready(pe)
    pe.wait_for_selector("#link-panel:not([hidden])")
    pe.click("#link-accept")
    pe.wait_for_selector("#link-reply:not([hidden])")
    third = pe.input_value("#link-reply-url")
    before = next(k for k in store(pa)["keepsakes"] if k["id"] == kid)["sigs"]
    pa.goto(third)
    pa.wait_for_selector("#link-status:text-is('" + EN["link.full"] + "')")
    ok("third_signer_is_refused_not_swapped_in", next(k for k in store(pa)["keepsakes"] if k["id"] == kid)["sigs"] == before and pa.is_hidden("#link-accept"))
    pa.click("#link-close")
    E.close()

    # A keepsake signed with a beta 0.4 device key is still "mine"; co-signing reuses that signature.
    F, pf = new_page(b, viewport={"width": 1000, "height": 900}, locale="en-US")
    pf.goto(URL)
    ready(pf)
    pf.evaluate("""async () => { const m = await import('./keepsake.mjs'); const d = await m.newDeviceKey();
      const p = { id: 'a1b2c3d4e5f6', title: 'Old walk', offline_step: 'in_person', options: ['2026-12-01T18:30'], duration_minutes: 60,
                  status: 'happened', created: '2026-12-01' };
      const k = { id: '0a1b2c3d4e5f', plan_id: p.id, date: '2026-12-01', title: 'Old walk', kind: 'in_person', threads: 2 };
      k.sigs = [await m.signKeepsake(k, d)];
      localStorage.setItem('s2r.v1', JSON.stringify({ version: 1, plans: [p], reflections: [], keepsakes: [k], device: d })); }""")
    pf.reload()
    ready(pf)
    open_keepsake(pf, "Old walk")
    ok("beta04_device_signature_still_recognised", pf.inner_text("#keepsake-sigs") == EN["keepsake.waiting"])
    pf.click("#cosign-make")
    pf.wait_for_selector("#cosign-out:not([hidden])")
    sf = store(pf)
    ok("old_signature_reused_no_new_key", len(sf["keepsakes"][0]["sigs"]) == 1 and not sf.get("keys") and "device" in sf)
    F.close()
    A.close(); B.close()

    # ---- 5. a new version takes over: calm notice, reload shows it ------------------------------------------------
    U, pu = new_page(b, sw="allow", viewport={"width": 1000, "height": 900}, locale="en-US")
    pu.goto(SURL)
    ready(pu)
    pu.wait_for_function("() => !!navigator.serviceWorker.controller", timeout=30000)
    pu.wait_for_timeout(300)
    ok("no_update_notice_on_first_install", pu.is_hidden("#update-notice"))
    en = json.loads((SITE / "i18n/en.json").read_text())
    en["app.tag"] = "beta 0.5 preview (test update)"
    (SITE / "i18n/en.json").write_text(json.dumps(en, ensure_ascii=False, indent=2))
    # A genuinely newer worker (beta 0.5.1: the notice shows only for a newer version than the page's own).
    sw_new, n_sub = re.subn(r'const VERSION = "s2r-shell-[0-9.]+-\d+";', 'const VERSION = "s2r-shell-0.5.99-1";', (SITE / "sw.js").read_text())
    assert n_sub == 1, "sw.js VERSION line not found"
    (SITE / "sw.js").write_text(sw_new)
    # A real deploy changes the page's own version with it (test_beta051 keeps the two equal).
    app_new, n_sub = re.subn(r'const SHELL_VERSION = "s2r-shell-[0-9.]+-\d+";', 'const SHELL_VERSION = "s2r-shell-0.5.99-1";', (SITE / "app.js").read_text())
    assert n_sub == 1, "app.js SHELL_VERSION line not found"
    (SITE / "app.js").write_text(app_new)
    pu.evaluate("navigator.serviceWorker.getRegistration().then((r) => r.update())")
    pu.wait_for_selector("#update-notice:not([hidden])", timeout=30000)
    ok("update_notice_appears_when_a_new_version_takes_over", pu.inner_text("#update-notice").startswith(EN["update.ready"])
       and pu.get_attribute("#update-notice", "role") == "status" and pu.inner_text("#update-reload") == EN["update.reload"])
    axe(pu, "en_update_notice")
    pu.screenshot(path=str(SHOT / "s2r_v05_update_notice.png"))
    pu.click("#update-reload")
    pu.wait_for_load_state()
    ready(pu)
    ok("reload_shows_the_new_version", pu.inner_text(".tag") == "beta 0.5 preview (test update)" and pu.is_hidden("#update-notice"),
       pu.inner_text(".tag"))
    ok("old_cache_removed", pu.evaluate("caches.keys()") == ["s2r-shell-0.5.99-1"], pu.evaluate("caches.keys()"))
    U.close()
    b.close()

httpd.shutdown()
static.shutdown()
allowed = (f"http://127.0.0.1:{port}/", f"http://127.0.0.1:{sport}/", "blob:", "data:")
external = [u for u in reqs if not u.startswith(allowed)]
ok("no_external_requests", not external, external)
unexpected = [e for e in errs if "Service Worker registration blocked" not in e[1]]
ok("no_console_errors", not unexpected, unexpected)
out = {"axe_tags": TAGS, "scans": scans, "checks": checks, "passed": sum(checks.values()), "total": len(checks), "info": info,
       "screenshots": sorted(str(f) for f in SHOT.glob("s2r_v05_*.png"))}
print(json.dumps(out, indent=1, ensure_ascii=False))
sys.exit(0 if all(checks.values()) else 1)
