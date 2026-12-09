# SPDX-License-Identifier: MIT
# Contributor: Grok (Grokbot), 2026-12-08. Beta 0.5.1: browser checks for the fixes from beta round 3.
# Fictional data only. Each section is one fix; deliberate breaks (mutation checks) show each is caught.
#  1. delete asks first and names what goes; undo survives a reload, several deletes deep, for 24 hours
#  2. the "new version" notice only for a genuinely newer worker
#  3. no sideways scroll at 195 px with large text (24 px and 32 px root), English and Spanish
#  4. every "Show passphrase" button has its own name
#  5. the locked-link passphrase error is announced, repeated, and kept across a language switch
#  6. Close after signing returns focus to the keepsake (and to the plan for a link already saved)
#  7. beta 0.4 keepsakes re-dated from their plan, signatures still recognised, picture unchanged
#  8. on a computer, "Open in messages" opens nothing; copying the invite is the main action
#  9. calendar files carry yearly DST rules
# 10. the keepsake of a plan with several times: the time can be chosen until it is signed
#  +  sample plans follow the language (bilingual B6)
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
from cryptography.hazmat.primitives.asymmetric import ec  # noqa: E402
from s2r import keepsake, share  # noqa: E402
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
DLG = {"accept": True, "seen": []}


def ok(name, cond, detail=None):
    checks[name] = bool(cond)
    if detail is not None:
        info[name] = detail


def fmt(s, **kw):
    return re.sub(r"\{(\w+)\}", lambda m: str(kw.get(m.group(1), m.group(0))), s)


def ready(pg):
    pg.wait_for_selector("#node-status[data-ok]", state="attached")


def axe(pg, label):
    res = pg.evaluate("""async (tags) => { const r = await axe.run(document, { runOnly: { type: 'tag', values: tags }, resultTypes: ['violations'] });
      return { v: r.violations.map(v => ({ id: v.id, nodes: v.nodes.map(n => n.target.join(' ')).slice(0, 4) })), p: r.passes.length }; }""", TAGS)
    scans[label] = {"violations": len(res["v"]), "rules_passed": res["p"]}
    ok(f"axe_{label}", not res["v"], res["v"] or None)


def on_dialog(d):
    DLG["seen"].append(d.message)
    d.accept() if DLG["accept"] else d.dismiss()


def new_page(b, tz="America/Chicago", sw="block", **kw):
    ctx = b.new_context(service_workers=sw, accept_downloads=True, timezone_id=tz, **kw)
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


def seed(pg, data):
    pg.evaluate("(d) => localStorage.setItem('s2r.v1', JSON.stringify(d))", data)
    pg.reload()
    ready(pg)


def active(pg):
    return pg.evaluate("document.activeElement.id || document.activeElement.getAttribute('aria-label') || document.activeElement.tagName")


def plan(pg, title, whens=("2026-12-20T18:30",), people="", place=""):
    pg.fill("input[name=title]", title)
    for i, w in enumerate(whens, 1):
        pg.fill(f"input[name=when{i}]", w)
    pg.fill("input[name=people]", people)
    pg.fill("input[name=place]", place)
    pg.click("#plan-form button[type=submit]")
    pg.wait_for_selector("#invite-panel:not([hidden])")


def row_button(pg, title, label):
    return f"#plans li:has(h3:text-is('{title}')) button:text-is('{label}')"


def open_keepsake(pg, title):
    pg.click(f"#loom button.thread:has(.caption:text-is('{title}'))")
    pg.wait_for_selector("#keepsake-panel:not([hidden])")


def hscroll(pg):
    return pg.evaluate("document.documentElement.scrollWidth - innerWidth")


def P(pid, title, options, status="planned"):
    return {"id": pid, "title": title, "offline_step": "in_person", "options": options, "duration_minutes": 60,
            "status": status, "created": "2025-11-01", "tz": "America/Chicago"}


def signed_pair(k):
    a, b = ec.generate_private_key(ec.SECP256R1()), ec.generate_private_key(ec.SECP256R1())
    return [keepsake.sign(k, a), keepsake.sign(k, b)]


httpd = make_server(0)
port = httpd.server_address[1]
threading.Thread(target=httpd.serve_forever, daemon=True).start()
URL = f"http://127.0.0.1:{port}/"

SITE = pathlib.Path(tempfile.mkdtemp(prefix="s2r-051-")) / "web"
shutil.copytree(APP / "web", SITE)
shutil.copy(APP / "node.manifest.json", SITE / "node.manifest.json")


class Static(http.server.SimpleHTTPRequestHandler):
    extensions_map = {**http.server.SimpleHTTPRequestHandler.extensions_map, ".mjs": "text/javascript", ".js": "text/javascript",
                      ".webmanifest": "application/manifest+json", ".json": "application/json"}

    def log_message(self, *a):
        pass

    def end_headers(self):
        self.send_header("Cache-Control", "max-age=600")
        super().end_headers()


static = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Static, directory=str(SITE)))
sport = static.server_address[1]
threading.Thread(target=static.serve_forever, daemon=True).start()
SURL = f"http://127.0.0.1:{sport}/"

with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox"])

    # ---- 1. delete: confirm, tombstones, undo across reloads ---------------------------------------------------
    ctx, pg = new_page(b, viewport={"width": 1100, "height": 900}, locale="en-US")
    pg.goto(URL)
    ready(pg)
    ks = {"id": "0c0c0c0c0c0c", "plan_id": "a0a0a0a0a0a0", "date": "2025-11-02", "title": "Picnic", "kind": "in_person"}
    ks["sigs"] = signed_pair(ks)
    refl = {"id": "0d0d0d0d0d0d", "plan_id": "a0a0a0a0a0a0", "date": "2025-11-02", "noticed": "sun", "next_offline_step": "call Ana"}
    seed(pg, {"version": 1, "plans": [P("a0a0a0a0a0a0", "Picnic", ["2025-11-02T12:00"], "happened"), P("b0b0b0b0b0b0", "Tea", ["2026-12-20T16:00"]),
                                      P("c0c0c0c0c0c0", "Walk", ["2026-12-21T09:00"])],
              "reflections": [refl], "keepsakes": [ks]})
    DLG["seen"].clear(); DLG["accept"] = False
    pg.click(row_button(pg, "Picnic", EN["btn.delete"]))
    want = fmt(EN["delete.confirm"], title="Picnic", items=EN["delete.item_reflection"] + EN["list.and"] + EN["delete.item_keepsake_cosigned"])
    ok("delete_asks_and_names_what_goes", DLG["seen"] == [want], DLG["seen"])
    ok("declined_delete_keeps_everything", len(store(pg)["plans"]) == 3 and pg.inner_text("#plans-status") == fmt(EN["delete.kept"], title="Picnic"))
    DLG["accept"] = True; DLG["seen"].clear()
    pg.click(row_button(pg, "Tea", EN["btn.delete"]))
    ok("plain_plan_deletes_without_asking", DLG["seen"] == [] and "deleted" in store(pg), DLG["seen"])
    pg.click(row_button(pg, "Picnic", EN["btn.delete"]))
    s = store(pg)
    ok("tombstones_hold_plan_reflection_and_keepsake", [x["plan"]["title"] for x in s["deleted"]] == ["Tea", "Picnic"]
       and s["deleted"][1]["reflections"][0]["id"] == refl["id"] and len(s["deleted"][1]["keepsakes"][0]["sigs"]) == 2
       and not s["reflections"] and not s["keepsakes"])
    backup = pg.evaluate("import('./share.mjs').then((m) => Object.keys(m.backupData(JSON.parse(localStorage.getItem('s2r.v1')))))")
    ok("tombstones_never_in_a_backup", "deleted" not in backup and "keys" not in backup, backup)
    plan(pg, "New one")  # another change no longer cancels the undo
    pg.reload()
    ready(pg)
    ok("undo_survives_a_reload", pg.is_visible("#undo-delete") and pg.get_attribute("#undo-delete", "aria-label") == fmt(EN["btn.undo_delete_named"], title="Picnic"))
    axe(pg, "en_undo_after_reload")
    pg.screenshot(path=str(SHOT / "s2r_v051_undo_after_reload.png"))
    pg.click("#undo-delete")
    s = store(pg)
    pk = next((k for k in s["keepsakes"] if k["id"] == ks["id"]), None)
    ok("undo_brings_back_reflection_and_cosigned_keepsake", any(x["title"] == "Picnic" for x in s["plans"]) and s["reflections"][0]["id"] == refl["id"]
       and pk is not None and pk["sigs"] == ks["sigs"])
    ok("undo_names_the_next_one", pg.get_attribute("#undo-delete", "aria-label") == fmt(EN["btn.undo_delete_named"], title="Tea"))
    pg.click("#undo-delete")
    s = store(pg)
    ok("earlier_delete_not_lost", [x["title"] for x in s["plans"]][:3] == ["Picnic", "Tea", "Walk"] and "deleted" not in s and pg.is_hidden("#undo-delete"),
       [x["title"] for x in s["plans"]])
    # 24 hours later the tombstone (and the signing key of its keepsake) is gone.
    s["deleted"] = [{"plan": P("e0e0e0e0e0e0", "Old", ["2025-10-01T10:00"]), "index": 0, "reflections": [], "keepsakes": [dict(ks, id="0e0e0e0e0e0e", plan_id="e0e0e0e0e0e0")],
                     "at": pg.evaluate("Date.now()") - 25 * 3600 * 1000}]
    s["keys"] = {"0e0e0e0e0e0e": {"pub": "A" * 87, "jwk": {"kty": "EC", "crv": "P-256", "x": "x", "y": "y", "d": "d"}}}
    seed(pg, s)
    s2 = store(pg)
    ok("expired_tombstone_and_its_key_are_dropped", pg.is_hidden("#undo-delete") and "deleted" not in s2 and "0e0e0e0e0e0e" not in (s2.get("keys") or {}))
    # Five at most.
    for t in ["Walk", "New one", "Tea"]:
        pg.click(row_button(pg, t, EN["btn.delete"]))
    ok("several_deletes_kept", len(store(pg)["deleted"]) == 3)
    ctx.close()

    # ---- 2. update notice only for a genuinely newer worker ------------------------------------------------------
    U, pu = new_page(b, sw="allow", viewport={"width": 1000, "height": 900}, locale="en-US")
    pu.goto(SURL)
    ready(pu)
    pu.wait_for_function("() => !!navigator.serviceWorker.controller", timeout=30000)
    pu.reload()
    ready(pu)
    pu.wait_for_function("() => !!navigator.serviceWorker.controller", timeout=30000)
    # What 0.5 did: any controller change after one existed showed the notice, even to the same version.
    pu.evaluate("navigator.serviceWorker.dispatchEvent(new Event('controllerchange'))")
    pu.wait_for_timeout(1500)
    ok("same_version_takeover_shows_no_notice", pu.is_hidden("#update-notice"))
    pu.evaluate("window.__checkUpdate()")
    pu.wait_for_timeout(500)
    ok("worker_reports_the_same_version", pu.is_hidden("#update-notice")
       and pu.evaluate("""() => new Promise((r) => { const c = new MessageChannel(); c.port1.onmessage = (e) => r(e.data); setTimeout(() => r(null), 3000);
          navigator.serviceWorker.controller.postMessage('s2r-version', [c.port2]); })""") == re.search(r'const VERSION = "([^"]+)"', (APP / "web/sw.js").read_text()).group(1))
    pu.reload()
    ready(pu)
    pu.wait_for_timeout(800)
    ok("no_notice_after_reload_on_current_version", pu.is_hidden("#update-notice"))
    # The same check against a worker that reports other versions: only a newer one shows the notice.
    seen = {}
    for v in ["s2r-shell-0.5.0-9", "s2r-shell-0.4.9-1", "garbage", "s2r-shell-0.5.1-2", "s2r-shell-0.6.0-1", "s2r-shell-0.5.1-1"]:
        pu.evaluate("""(v) => { Object.defineProperty(navigator.serviceWorker, 'controller', { configurable: true,
          get: () => ({ postMessage: (m, ports) => ports[0].postMessage(v) }) }); }""", v)
        pu.evaluate("window.__checkUpdate()")
        pu.wait_for_timeout(300)
        seen[v] = pu.is_visible("#update-notice")
    ok("notice_only_for_a_newer_version", seen == {"s2r-shell-0.5.0-9": False, "s2r-shell-0.4.9-1": False, "garbage": False,
       "s2r-shell-0.5.1-2": True, "s2r-shell-0.6.0-1": True, "s2r-shell-0.5.1-1": False}, seen)
    U.close()

    # ---- 3. 195 px with large text --------------------------------------------------------------------------------
    for lang, S in (("en-US", EN), ("es-ES", ES)):
        ctx, pg = new_page(b, viewport={"width": 195, "height": 422}, locale=lang)
        pg.goto(URL)
        ready(pg)
        pg.click("#load-sample")
        res = {}
        # The page's own fonts, then DejaVu Sans (wider; what CI runners often have), so the result does not
        # depend on the fonts of the machine running the test.
        for fam in ("", "DejaVu Sans"):
            pg.evaluate("(f) => { document.body.style.fontFamily = f ? `'${f}'` : ''; }", fam)
            for px in (24, 32):
                pg.evaluate(f"document.documentElement.style.fontSize = '{px}px'")
                res[f"{fam or 'page'}_{px}_main"] = hscroll(pg)
                pg.click("#plans li:first-child button >> nth=0")  # Invite
                pg.wait_for_selector("#invite-panel:not([hidden])")
                res[f"{fam or 'page'}_{px}_invite"] = hscroll(pg)
        pg.evaluate("document.body.style.fontFamily = ''")
        tag = lang[:2]
        ok(f"{tag}_195px_large_text_no_sideways_scroll", all(v <= 0 for v in res.values()), res)
        pg.evaluate("window.scrollTo(0, 0)")
        pg.screenshot(path=str(SHOT / f"s2r_v051_{tag}_195_root32.png"))
        ctx.close()

    # ---- 4. passphrase toggles: one name each --------------------------------------------------------------------
    ctx, pg = new_page(b, viewport={"width": 1100, "height": 900}, locale="en-US")
    pg.goto(URL)
    ready(pg)
    names = pg.evaluate("[...document.querySelectorAll('.pass-toggle')].map((b) => [b.textContent, b.getAttribute('aria-label')])")
    labels = [n[1] for n in names]
    ok("eight_toggles_eight_names", len(names) == 8 and len(set(labels)) == 8, labels)
    ok("toggle_names_start_with_visible_text", all(n[1].startswith(n[0] + ":") for n in names), names)
    ok("toggle_name_says_its_field", fmt(EN["pass.show_named"], field=EN["link.pass_label"]) in labels)
    pg.select_option("#lang-select", "es")
    pg.wait_for_function("() => document.documentElement.lang === 'es'")
    es_labels = pg.evaluate("[...document.querySelectorAll('.pass-toggle')].map((b) => b.getAttribute('aria-label'))")
    ok("toggle_names_in_spanish", len(set(es_labels)) == 8 and all(x.startswith(ES["pass.show"]) for x in es_labels), es_labels)
    pg.select_option("#lang-select", "en")
    pg.wait_for_function("() => document.documentElement.lang === 'en'")
    # A failed unlock no longer relabels the toggle (since 0.5 the first button in the form was the toggle).
    pg.fill("#protect-form input[name=pass1]", PASS)
    pg.fill("#protect-form input[name=pass2]", PASS)
    pg.click("#protect-form button[type=submit]")
    pg.wait_for_selector("#protect-on:not([hidden])", timeout=30000)
    pg.reload()
    ready(pg)
    pg.fill("#unlock-form input[name=passphrase]", "not the passphrase")
    pg.click("#unlock-form button[type=submit]")
    pg.wait_for_function("() => document.querySelector('#unlock-error').textContent.length > 0", timeout=30000)
    tog = pg.evaluate("(() => { const b = document.querySelector('#unlock-form .pass-toggle'); return [b.textContent, b.disabled]; })()")
    sub = pg.evaluate("(() => { const b = document.querySelector('#unlock-form button[type=submit]'); return [b.textContent, b.disabled]; })()")
    ok("failed_unlock_leaves_the_toggle_alone", tog == [EN["pass.show"], False] and sub[0] == EN["lock.unlock"], [tog, sub])
    axe(pg, "en_lock_screen_after_wrong_passphrase")
    ctx.close()

    # ---- 5. locked-link passphrase error -------------------------------------------------------------------------
    plan_frag = share.plan_to_fragment(P("f0f0f0f0f0f0", "Porch tea", ["2026-12-27T16:00"]), "America/Chicago")
    locked = share.lock_fragment(plan_frag, LINK_PASS)
    ctx, pg = new_page(b, viewport={"width": 390, "height": 844}, locale="en-US")
    pg.goto(URL + "#" + locked)
    ready(pg)
    pg.wait_for_selector("#link-pass-form:not([hidden])")
    pg.evaluate("""() => { window.__muts = 0; window.__texts = []; new MutationObserver((m) => { window.__muts += m.length; window.__texts.push(document.querySelector('#err-link-pass').textContent); })
      .observe(document.querySelector('#err-link-pass'), { childList: true, characterData: true, subtree: true }); }""")
    pg.fill("#link-pass-form input[name=pass]", "wrong one")
    pg.click("#link-pass-form button[type=submit]")
    pg.wait_for_function("(t) => document.querySelector('#err-link-pass').textContent === t", arg=EN["link.wrong_pass"], timeout=30000)
    first = pg.evaluate("window.__muts")
    first_texts = pg.evaluate("window.__texts.length")
    ok("link_error_is_an_alert_tied_to_the_field", pg.get_attribute("#err-link-pass", "role") == "alert"
       and "err-link-pass" in pg.get_attribute("#link-pass-form input[name=pass]", "aria-describedby")
       and pg.get_attribute("#link-pass-form input[name=pass]", "aria-invalid") == "true"
       and pg.evaluate("document.activeElement.name") == "pass")
    pg.fill("#link-pass-form input[name=pass]", "wrong one")
    pg.click("#link-pass-form button[type=submit]")
    pg.wait_for_function("(n) => window.__muts > n && document.querySelector('#err-link-pass').textContent.length > 0", arg=first, timeout=30000)
    # A screen reader repeats an alert only if its text changes, so the message is emptied first, then set again.
    again = pg.evaluate("window.__texts").__getitem__(slice(first_texts, None))
    ok("same_error_twice_is_announced_again", pg.evaluate("window.__muts") > first and pg.inner_text("#err-link-pass") == EN["link.wrong_pass"]
       and "" in again and again[-1] == EN["link.wrong_pass"] and again.index("") < len(again) - 1, again)
    pg.select_option("#lang-select", "es")
    pg.wait_for_function("() => document.documentElement.lang === 'es'")
    ok("link_error_kept_in_the_new_language", pg.inner_text("#err-link-pass") == ES["link.wrong_pass"]
       and pg.get_attribute("#link-pass-form input[name=pass]", "aria-invalid") == "true", pg.inner_text("#err-link-pass"))
    axe(pg, "es_locked_link_wrong_passphrase")
    pg.screenshot(path=str(SHOT / "s2r_v051_es_locked_link_error_kept.png"))
    pg.select_option("#lang-select", "en")
    pg.fill("#link-pass-form input[name=pass]", "")
    pg.click("#link-pass-form button[type=submit]")  # empty now: the empty message
    pg.wait_for_function("(t) => document.querySelector('#err-link-pass').textContent === t", arg=EN["link.pass_empty"], timeout=30000)
    ok("empty_passphrase_error_announced", pg.inner_text("#err-link-pass") == EN["link.pass_empty"])
    ctx.close()

    # ---- 6. focus after Close ---------------------------------------------------------------------------------
    ctx, pa = new_page(b, viewport={"width": 1100, "height": 900}, locale="en-US")
    pa.goto(URL)
    ready(pa)
    seed(pa, {"version": 1, "plans": [P("a1a1a1a1a1a1", "Lake walk", ["2025-11-03T10:00"], "happened")], "reflections": [],
              "keepsakes": [{"id": "1a1a1a1a1a1a", "plan_id": "a1a1a1a1a1a1", "date": "2025-11-03", "title": "Lake walk", "kind": "in_person"}]})
    open_keepsake(pa, "Lake walk")
    pa.click("#cosign-make")
    pa.wait_for_selector("#cosign-out:not([hidden])")
    ask = pa.input_value("#cosign-url").split("#", 1)[1]
    ctx2, pb = new_page(b, viewport={"width": 1100, "height": 900}, locale="en-US")
    pb.goto(URL + "#" + ask)
    ready(pb)
    pb.wait_for_selector("#link-panel:not([hidden])")
    pb.click("#link-accept")
    pb.wait_for_selector("#link-reply:not([hidden])")
    pb.click("#link-close")
    ok("close_after_signing_goes_to_the_keepsake", pb.evaluate("document.activeElement.matches('#loom button[data-id=\"1a1a1a1a1a1a\"]')"), active(pb))
    # A plan link that is already saved: Close goes to that plan.
    pf = share.plan_to_fragment(P("b1b1b1b1b1b1", "Same plan", ["2026-12-28T10:00"]), "America/Chicago")
    pb.goto(URL + "#" + pf)
    ready(pb)
    pb.click("#link-accept")
    pb.goto(URL + "#" + pf)
    ready(pb)
    pb.wait_for_selector("#link-close:not([hidden])")
    pb.click("#link-close")
    ok("close_on_already_saved_goes_to_that_plan", pb.evaluate("document.activeElement.textContent") == "Same plan", active(pb))
    ctx.close(); ctx2.close()

    # ---- 7. a beta 0.4 keepsake is re-dated, still recognised, same picture --------------------------------------
    ctx, pg = new_page(b, viewport={"width": 1100, "height": 900}, locale="en-US")
    pg.goto(URL)
    ready(pg)
    before = pg.evaluate("""async () => { const m = await import('./keepsake.mjs'); const d = await m.newDeviceKey();
      const p = { id: 'a2a2a2a2a2a2', title: 'Old dinner', offline_step: 'in_person', options: ['2025-11-05T18:00', '2025-11-06T18:00'],
        duration_minutes: 60, status: 'happened', created: '2025-11-01', tz: 'America/Chicago' };
      const k = { id: '2a2a2a2a2a2a', plan_id: p.id, date: '2025-11-20', title: 'Old dinner', kind: 'in_person', threads: 3 };
      // a beta 0.4 (v1) signature with the device key
      const key = await crypto.subtle.importKey('jwk', d.jwk, { name: 'ECDSA', namedCurve: 'P-256' }, false, ['sign']);
      const sig = new Uint8Array(await crypto.subtle.sign({ name: 'ECDSA', hash: 'SHA-256' }, key, m.keepsakeMessage(k, 1)));
      const b64 = btoa(String.fromCharCode(...sig)).replace(/\\+/g, '-').replace(/\\//g, '_').replace(/=+$/, '');
      k.sigs = [{ pub: d.pub, sig: b64 }];
      localStorage.setItem('s2r.v1', JSON.stringify({ version: 1, plans: [p], reflections: [], keepsakes: [k], device: d }));
      return JSON.stringify(m.weave(k)); }""")
    pg.reload()
    ready(pg)
    s = store(pg)
    k = s["keepsakes"][0]
    ok("04_keepsake_takes_the_plan_date", k["date"] == "2025-11-06" and k["date_was"] == "2025-11-20", k)
    open_keepsake(pg, "Old dinner")
    ok("04_redate_note_shown", pg.is_visible("#keepsake-redated") and pg.inner_text("#keepsake-redated") == fmt(EN["keepsake.redated"], was="Nov 20, 2025"),
       pg.inner_text("#keepsake-redated"))
    ok("04_signature_still_recognised", pg.inner_text("#keepsake-sigs") == EN["keepsake.waiting"])
    after = pg.evaluate("(k) => import('./keepsake.mjs').then((m) => JSON.stringify(m.weave(k)))", k)
    ok("04_picture_unchanged", after == before)
    ok("04_signed_keepsake_has_no_time_chooser", pg.is_hidden("#keepsake-when-row"))
    pg.screenshot(path=str(SHOT / "s2r_v051_04_keepsake_redated.png"))
    axe(pg, "en_keepsake_redated")
    # Its co-sign link carries what the 0.4 signature covers, so the other device can check it.
    pg.click("#cosign-make")
    pg.wait_for_selector("#cosign-out:not([hidden])")
    ask = pg.input_value("#cosign-url").split("#", 1)[1]
    checked = pg.evaluate("""(f) => import('./keepsake.mjs').then(async (m) => { const a = m.fragmentToAsk(f); return [a.keepsake.date, await m.verifySig(a.keepsake, a.sig)]; })""", ask)
    ok("04_cosign_link_checks_on_the_other_device", checked == ["2025-11-20", True], checked)
    pg.reload()
    ready(pg)
    ok("04_redate_happens_once", store(pg)["keepsakes"][0]["date_was"] == "2025-11-20")
    ctx.close()

    # ---- 8. desktop: copy, no sms: tab ------------------------------------------------------------------------
    ctx, pg = new_page(b, viewport={"width": 1100, "height": 900}, locale="en-US", permissions=["clipboard-read", "clipboard-write"])
    pg.goto(URL)
    ready(pg)
    plan(pg, "Desk test")
    ok("desktop_note_and_copy_is_main", pg.is_visible("#sms-desktop-note") and "secondary" in (pg.get_attribute("#sms-open", "class") or "")
       and "secondary" not in (pg.get_attribute("#copy-invite", "class") or ""))
    pg.fill("input[name=phone]", "555-0123")
    tabs, sms_requests = len(ctx.pages), [u for u in reqs if u.startswith("sms:")]
    pg.click("#sms-open")
    pg.wait_for_function("(t) => document.querySelector('#sms-status').textContent === t", arg=EN["sms.desktop"], timeout=10000)
    ok("desktop_opens_no_tab_and_copies", len(ctx.pages) == tabs and pg.evaluate("window.__lastHandOff.scheme") is None
       and pg.evaluate("navigator.clipboard.readText()") == pg.input_value("#invite-text") and pg.input_value("input[name=phone]") == "",
       [len(ctx.pages), tabs])
    pg.screenshot(path=str(SHOT / "s2r_v051_desktop_copy_invite.png"))
    axe(pg, "en_desktop_invite")
    ctx.close()
    m = b.new_context(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True, timezone_id="America/Chicago",
                      user_agent="Mozilla/5.0 (Linux; Android 14; Pixel 7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Mobile Safari/537.36")
    pm = m.new_page()
    pm.goto(URL)
    ready(pm)
    plan(pm, "Phone test")
    ok("phone_has_no_desktop_note", pm.is_hidden("#sms-desktop-note") and "secondary" not in (pm.get_attribute("#sms-open", "class") or ""))
    m.close()

    # ---- 9. calendar file with yearly rules (the browser's own download) ----------------------------------------------
    ctx, pg = new_page(b, viewport={"width": 1100, "height": 900}, locale="en-US")
    pg.goto(URL)
    ready(pg)
    plan(pg, "Calendar test", whens=("2027-07-04T10:00",))
    with pg.expect_download() as dl:
        pg.click("#download-ics")
    ics = pathlib.Path(dl.value.path()).read_text()
    ok("calendar_file_has_yearly_dst_rules", "RRULE:FREQ=YEARLY;BYMONTH=3;BYDAY=2SU" in ics and "RRULE:FREQ=YEARLY;BYMONTH=11;BYDAY=1SU" in ics
       and "DTSTART:20260308T020000" in ics, ics)

    # ---- 10. several times: choose the one it happened at, until signed -----------------------------------------------
    seed(pg, {"version": 1, "plans": [P("a3a3a3a3a3a3", "Brunch", ["2025-11-08T10:00", "2025-11-09T10:00"])], "reflections": [], "keepsakes": []})
    pg.click(row_button(pg, "Brunch", EN["btn.happened"]))
    pg.wait_for_selector("#reflect-panel:not([hidden])")
    k = store(pg)["keepsakes"][0]
    ok("default_is_the_latest_past_time", k["date"] == "2025-11-09", k)
    open_keepsake(pg, "Brunch")
    ok("time_chooser_offered", pg.is_visible("#keepsake-when") and pg.input_value("#keepsake-when") == "2025-11-09")
    pg.select_option("#keepsake-when", "2025-11-08")
    pg.wait_for_function("(t) => document.querySelector('#keepsake-status').textContent === t",
                         arg=fmt(EN["keepsake.date_saved"], date="Nov 8, 2025"), timeout=10000)
    ok("chosen_time_saved", store(pg)["keepsakes"][0]["date"] == "2025-11-08" and active(pg) == "keepsake-when")
    axe(pg, "en_keepsake_time_chooser")
    pg.screenshot(path=str(SHOT / "s2r_v051_keepsake_time_chooser.png"))
    pg.click("#cosign-make")
    pg.wait_for_selector("#cosign-out:not([hidden])")
    ok("signed_keepsake_date_stays", pg.is_hidden("#keepsake-when-row"))
    ctx.close()

    # ---- B6. sample plans follow the language ---------------------------------------------------------------------
    ctx, pg = new_page(b, viewport={"width": 1100, "height": 900}, locale="es-ES")
    pg.goto(URL)
    ready(pg)
    pg.click("#load-sample")
    pg.select_option("#lang-select", "en")
    pg.wait_for_function("() => document.documentElement.lang === 'en'")
    titles = [x["title"] for x in store(pg)["plans"]]
    ok("samples_follow_the_language", titles == [EN["sample.coffee"], EN["sample.call"]], titles)
    ok("sample_keepsake_follows", store(pg)["keepsakes"][0]["title"] == EN["sample.call"])
    s = store(pg)
    s["plans"][0]["title"] = "My own coffee"
    seed(pg, s)
    pg.select_option("#lang-select", "es")
    pg.wait_for_function("() => document.documentElement.lang === 'es'")
    titles = [x["title"] for x in store(pg)["plans"]]
    ok("edited_sample_left_alone", titles == ["My own coffee", ES["sample.call"]], titles)
    ctx.close()
    b.close()

httpd.shutdown()
static.shutdown()
external = [u for u in reqs if not u.startswith((f"http://127.0.0.1:{port}/", f"http://127.0.0.1:{sport}/", "blob:", "data:"))]
ok("no_external_requests", not external, external)
unexpected = [e for e in errs if "Service Worker registration blocked" not in e[1]]
ok("no_console_errors", not unexpected, unexpected)
out = {"axe_tags": TAGS, "scans": scans, "checks": checks, "passed": sum(checks.values()), "total": len(checks), "info": info,
       "screenshots": sorted(str(f) for f in SHOT.glob("s2r_v051_*.png"))}
print(json.dumps(out, indent=1, ensure_ascii=False))
sys.exit(0 if all(checks.values()) else 1)
