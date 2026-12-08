# SPDX-License-Identifier: MIT
# Contributor: Grok (Grokbot), 2026-12-08. Beta 0.4 backup file, share-a-plan link and woven-thread
# keepsakes, in headless Chrome, checked against the Python side:
# 1. Backup: an s2r-envelope-1 file with a neutral name and a lost-passphrase warning; Python opens
#    the browser's backup and the browser opens Python's; import previews, then merges by id or
#    replaces; persistent storage is requested.
# 2. Share link: the plan rides in the fragment, no names unless chosen, the time zone travels; the
#    recipient (another zone and language) sees a preview, the link leaves the address bar, and
#    nothing is saved until they confirm. A locked app shows it after unlocking.
# 3. Keepsakes: made by "It happened", drawn the same way every time, with alt text and a text
#    description, encrypted with the lock, in backups, wiped by erase; the loom shows no numbers.
#    Co-signing between two browsers: both copies end up with both ECDSA P-256 signatures, which
#    Python verifies; a tampered link is refused.
# No request leaves 127.0.0.1. axe-core scans the new screens in English and Spanish [VERIFY Spanish].
# Run: (cd apps/screen-to-room/tests && npm ci) && python3 apps/screen-to-room/tests/sharing_browser_test.py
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
from s2r import keepsake, share, vault  # noqa: E402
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
BACKUP_PASS = "backup passphrase 2026"
NOTE = "Light on the lake"
checks, info, errs, reqs, scans, dialogs = {}, {}, [], [], {}, []
TMP = pathlib.Path(tempfile.mkdtemp(prefix="s2r-sharing-"))
# Records calls to navigator.storage.persist() (the real one may prompt or do nothing headless).
PERSIST_SPY = """(() => { if (!navigator.storage) return; const real = navigator.storage.persisted.bind(navigator.storage);
  navigator.storage.persist = async () => { window.__persistCalls = (window.__persistCalls || 0) + 1; return false; };
  navigator.storage.persisted = real; })();"""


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


def new_page(b, tz="America/Chicago", **kw):
    ctx = b.new_context(service_workers="block", accept_downloads=True, timezone_id=tz, **kw)
    ctx.add_init_script(path=str(AXE))  # test harness only; the app's CSP is unchanged
    ctx.add_init_script(PERSIST_SPY)
    pg = ctx.new_page()
    pg.on("console", lambda m: errs.append((m.type, m.text)) if m.type in ("error", "warning") else None)
    pg.on("pageerror", lambda e: errs.append(("pageerror", str(e))))
    pg.on("request", lambda r: reqs.append(r.url))
    pg.on("dialog", lambda d: (dialogs.append(d.message), d.accept()))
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
    pg.click(f"#plans li:has(h3:text-is('{title}')) button >> nth=1")  # "It happened", in any language
    pg.wait_for_selector("#reflect-panel:not([hidden])")


def frag(url):
    return url.split("#", 1)[1]


httpd = make_server(0)
port = httpd.server_address[1]
threading.Thread(target=httpd.serve_forever, daemon=True).start()
URL = f"http://127.0.0.1:{port}/"

with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox"])

    # ---- 1. keepsake made by "It happened"; the loom; the art ------------------------------------
    A, pa = new_page(b, viewport={"width": 1100, "height": 900})
    pa.goto(URL)
    ready(pa)
    ok("loom_starts_empty", pa.inner_text("#loom") == EN["loom.empty"])
    plan(pa, "Lake walk", people="Ana, Ben", place="North shore")
    happened(pa, "Lake walk")
    st = store(pa)
    k = st["keepsakes"][0]
    ok("keepsake_made_from_the_plan", k["title"] == "Lake walk" and k["kind"] == "in_person" and "threads" not in k
       and k["plan_id"] == st["plans"][0]["id"] and "note" not in k and "sigs" not in k, k)
    loom_btn = pa.locator("#loom button.thread")
    label = loom_btn.get_attribute("aria-label")
    ok("loom_button_named_for_the_keepsake", loom_btn.count() == 1 and label.startswith("Open keepsake: Lake walk, "), label)
    ok("loom_shows_no_numbers", not re.search(r"\d", pa.inner_text("#loom")), pa.inner_text("#loom"))
    loom_btn.click()
    pa.wait_for_selector("#keepsake-panel:not([hidden])")
    art = pa.evaluate("""() => { const s = document.querySelector('#keepsake-figure svg'); const t = document.getElementById(s.getAttribute('aria-labelledby'));
      const d = document.getElementById(s.getAttribute('aria-describedby'));
      return { role: s.getAttribute('role'), alt: t && t.textContent, desc: d && d.textContent, html: s.innerHTML, paths: s.querySelectorAll('path').length }; }""")
    ok("keepsake_art_has_alt_text_and_a_text_description", art["role"] == "img" and art["alt"].startswith("Woven thread keepsake for Lake walk, ")
       and art["desc"].startswith("Threads of ") and "in person" in art["desc"] and art["paths"] == 11, {k: v for k, v in art.items() if k != "html"})
    ok("keepsake_focus_moves_to_its_heading", active(pa) == "h-keepsake")
    pa.fill("#note-form textarea", NOTE)
    pa.click("#note-form button[type=submit]")
    ok("keepsake_note_saved_privately", store(pa)["keepsakes"][0]["note"] == NOTE and pa.inner_text("#keepsake-status") == EN["keepsake.note_saved"])
    pa.reload()
    ready(pa)
    pa.click("#loom button.thread")
    ok("keepsake_art_is_deterministic", pa.evaluate("document.querySelector('#keepsake-figure svg').innerHTML").split("</title>", 1)[1]
       == art["html"].split("</title>", 1)[1])
    axe(pa, "en_desktop_loom_and_keepsake")
    pa.screenshot(path=str(SHOT / "s2r_sharing_keepsake.png"), full_page=True)

    # ---- 2. backup: export, Python opens it, warnings, neutral name ------------------------------------
    pa.fill("#backup-form input[name=pass1]", "short")
    pa.fill("#backup-form input[name=pass2]", "short")
    pa.click("#backup-form button[type=submit]")
    ok("backup_short_passphrase_error_on_the_field", pa.inner_text("#err-backup1") == EN["protect.too_short"] and active(pa) == "pass1")
    ok("backup_lost_passphrase_warning_linked", "backup-warning" in pa.get_attribute("#backup-form input[name=pass1]", "aria-describedby")
       and pa.inner_text("#backup-warning") == EN["backup.warning"])
    pa.fill("#backup-form input[name=pass1]", BACKUP_PASS)
    pa.fill("#backup-form input[name=pass2]", BACKUP_PASS + "x")
    pa.click("#backup-form button[type=submit]")
    ok("backup_mismatch_error_on_the_second_field", pa.inner_text("#err-backup2") == EN["protect.mismatch"] and active(pa) == "pass2")
    pa.fill("#backup-form input[name=pass2]", BACKUP_PASS)
    with pa.expect_download() as dl:
        pa.click("#backup-form button[type=submit]")
    name = dl.value.suggested_filename
    browser_backup = TMP / name
    dl.value.save_as(str(browser_backup))
    env = json.loads(browser_backup.read_text())
    ok("backup_file_name_is_neutral", re.fullmatch(r"backup-\d{4}-\d{2}-\d{2}\.json", name) is not None, name)
    ok("backup_is_an_s2r_envelope", vault.is_envelope(env) and env["format"] == "s2r-envelope-1" and NOTE not in browser_backup.read_text())
    data = share.open_backup(env, BACKUP_PASS)
    ok("python_opens_the_browser_backup", [x["title"] for x in data["plans"]] == ["Lake walk"] and data["keepsakes"][0]["note"] == NOTE
       and data["plans"][0]["people"] == ["Ana", "Ben"], data)
    ok("backup_asks_the_browser_to_keep_data", pa.evaluate("window.__persistCalls || 0") >= 1)
    ok("backup_saved_is_announced", pa.inner_text("#backup-status") == fmt(EN["backup.saved"], file=name))
    ok("storage_status_shown", pa.inner_text("#storage-status") in (EN["storage.persisted"], EN["storage.not_persisted"]), pa.inner_text("#storage-status"))

    # ---- 3. restore: a Python-made backup, wrong passphrase, preview, merge, replace ---------------------
    py_data = {"version": 1, "plans": [{"id": "abcdefabcdef", "title": "Made in Python", "offline_step": "phone_call",
               "options": ["2026-12-20T10:00"], "duration_minutes": 30, "status": "planned", "created": "2026-12-08", "tz": "Europe/Madrid"}],
               "reflections": [], "keepsakes": []}
    py_backup = TMP / "backup-python.json"
    py_backup.write_text(json.dumps(share.export_backup(py_data, BACKUP_PASS)))
    junk = TMP / "not-a-backup.json"
    junk.write_text('{"hello": "world"}')
    pa.set_input_files("#restore-form input[name=file]", str(junk))
    pa.fill("#restore-form input[name=pass]", BACKUP_PASS)
    pa.click("#restore-form button[type=submit]")
    pa.wait_for_function("() => document.querySelector('#err-restore-file').textContent.length > 0")
    ok("restore_refuses_a_file_that_is_not_a_backup", pa.inner_text("#err-restore-file") == EN["backup.unreadable"]
       and pa.get_attribute("#restore-form input[name=file]", "aria-invalid") == "true", pa.inner_text("#err-restore-file"))
    pa.set_input_files("#restore-form input[name=file]", str(py_backup))
    pa.fill("#restore-form input[name=pass]", "not the passphrase")
    pa.click("#restore-form button[type=submit]")
    pa.wait_for_function("() => document.querySelector('#err-restore-pass').textContent.length > 0", timeout=30000)
    ok("restore_wrong_passphrase_error_on_the_field", pa.inner_text("#err-restore-pass") == EN["backup.wrong"] and active(pa) == "pass")
    pa.fill("#restore-form input[name=pass]", BACKUP_PASS)
    pa.click("#restore-form button[type=submit]")
    pa.wait_for_selector("#restore-preview:not([hidden])", timeout=30000)
    ok("restore_previews_before_changing_anything", pa.inner_text("#restore-summary") == fmt(EN["backup.preview_new"], kinds=EN["backup.kind_plans"])  # beta 0.5: no counts
       and len(store(pa)["plans"]) == 1 and active(pa) == "restore-summary", pa.inner_text("#restore-summary"))
    axe(pa, "en_desktop_restore_preview")
    pa.click("#restore-merge")
    st = store(pa)
    ok("restore_merge_adds_new_ids_and_keeps_local", [x["title"] for x in st["plans"]] == ["Lake walk", "Made in Python"]
       and st["keepsakes"][0]["note"] == NOTE and pa.inner_text("#backup-status") == fmt(EN["backup.merged"], added=1))
    pa.set_input_files("#restore-form input[name=file]", str(py_backup))
    pa.fill("#restore-form input[name=pass]", BACKUP_PASS)
    pa.click("#restore-form button[type=submit]")
    pa.wait_for_selector("#restore-preview:not([hidden])", timeout=30000)
    ok("restore_preview_knows_what_is_already_here", pa.inner_text("#restore-summary") == fmt(EN["backup.preview_same"], kinds=EN["backup.kind_plans"]))
    pa.click("#restore-replace")
    st = store(pa)
    ok("restore_replace_asks_then_replaces", dialogs[-1] == EN["backup.replace_confirm"] and [x["title"] for x in st["plans"]] == ["Made in Python"]
       and st["keepsakes"] == [])
    pa.set_input_files("#restore-form input[name=file]", str(browser_backup))
    pa.fill("#restore-form input[name=pass]", BACKUP_PASS)
    pa.click("#restore-form button[type=submit]")
    pa.wait_for_selector("#restore-preview:not([hidden])", timeout=30000)
    pa.click("#restore-merge")
    st = store(pa)
    ok("browser_backup_restores_keepsake_and_note", len(st["plans"]) == 2 and st["keepsakes"][0]["note"] == NOTE
       and pa.locator("#loom button.thread").count() == 1)

    # ---- 4. share-a-plan link ------------------------------------------------------------------------
    pa.click("#plans button[aria-label='Invite: Lake walk']")
    pa.click("#share-make")
    plain = pa.input_value("#share-url")
    shared = share.fragment_to_plan(frag(plain))
    ok("share_link_has_no_names_by_default", "people" not in shared and pa.inner_text("#share-status") == EN["share.made"]
       and "Ana" not in plain and plain.startswith(URL + "#p1."), shared)
    ok("share_link_carries_the_time_zone", shared["tz"] == "America/Chicago" and shared["options"] == ["2026-12-01T18:30"])
    pa.check("#share-names")
    pa.click("#share-make")
    named = pa.input_value("#share-url")
    ok("share_link_names_only_when_chosen", share.fragment_to_plan(frag(named)).get("people") == ["Ana", "Ben"]
       and pa.inner_text("#share-status") == EN["share.made_names"])
    axe(pa, "en_desktop_invite_with_share_link")

    B, pb = new_page(b, tz="Europe/Madrid", locale="es-ES", viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True)
    pb.goto(plain)
    ready(pb)
    pb.wait_for_selector("#link-panel:not([hidden])")
    body = pb.inner_text("#link-body")
    ok("recipient_sees_a_preview_in_their_language", pb.inner_text("#link-intro") == ES["link.plan_intro"] and "Lake walk" in body
       and "Zona horaria" in body and "Chicago (UTC-6)" in body and pb.evaluate("document.documentElement.lang") == "es", body)
    ok("recipient_sees_their_own_clock", ES["link.your_time"] in body and "Madrid (UTC+1)" in body and "mié 2 dic 2026, 1:30" in body, body)
    ok("link_waits_in_the_address_bar_until_a_choice", "#p1." in pb.url, pb.url)  # beta 0.5: a reload shows it again
    ok("nothing_saved_before_confirming", pb.evaluate("localStorage.getItem('s2r.v1')") is None and active(pb) == "h-link")
    axe(pb, "es_phone_shared_plan_preview")
    pb.screenshot(path=str(SHOT / "s2r_sharing_es_shared_plan_preview.png"), full_page=True)
    pb.click("#link-dismiss")
    ok("dismiss_saves_nothing", pb.evaluate("localStorage.getItem('s2r.v1')") is None and pb.inner_text("#plans-status") == ES["link.dismissed"])
    pb.goto(URL + "#" + frag(plain))  # same page: arrives by hashchange
    pb.wait_for_selector("#link-panel:not([hidden])")
    pb.click("#link-accept")
    st = store(pb)
    saved = st["plans"][0] if st and st["plans"] else {}
    ok("confirm_saves_the_plan_with_its_zone", saved.get("title") == "Lake walk" and saved.get("tz") == "America/Chicago" and "people" not in saved
       and saved.get("status") == "planned" and active(pb) == f"plan-{saved.get('id')}", saved)
    pb.click("#plans li:first-child button >> nth=0")
    ok("saved_plan_invite_uses_the_sender_zone", "Zona horaria: Chicago (UTC-6)" in pb.input_value("#invite-text"))
    pb.goto(URL + "#p1.not-a-real-plan")
    pb.wait_for_selector("#link-panel:not([hidden])")
    ok("broken_link_is_refused", pb.inner_text("#link-status") == ES["link.bad"] and len(store(pb)["plans"]) == 1)

    # ---- 5. co-signing between two browsers ------------------------------------------------------------
    pa.click("#loom button.thread")
    pa.wait_for_selector("#keepsake-panel:not([hidden])")
    pa.click("#cosign-make")
    pa.wait_for_selector("#cosign-out:not([hidden])")
    ask = pa.input_value("#cosign-url")
    ask_k, ask_sig = keepsake.fragment_to_ask(frag(ask))
    ok("cosign_link_never_carries_the_note", NOTE not in base64.urlsafe_b64decode(frag(ask)[3:] + "==").decode() and "note" not in ask_k)
    ok("cosign_waiting_state", pa.inner_text("#keepsake-sigs") == EN["keepsake.waiting"] and keepsake.verify(ask_k, ask_sig))
    a_dev = store(pa)["keys"][ask_k["id"]]["pub"]  # beta 0.5: a key for this keepsake only
    ok("no_shared_device_key_made", "device" not in store(pa))
    # A tampered request (title changed, same signature) is refused.
    o = json.loads(base64.urlsafe_b64decode(frag(ask)[3:] + "=" * (-len(frag(ask)[3:]) % 4)))
    o["t"] = "Someone else's walk"
    pb.goto(URL + "#k1." + share.pack_json(o))
    pb.wait_for_selector("#link-panel:not([hidden])")
    ok("tampered_cosign_link_is_refused", pb.inner_text("#link-status") == ES["link.bad_sig"] and not store(pb).get("keepsakes"))
    pb.goto(URL + "#" + frag(ask))
    pb.wait_for_selector("#link-panel:not([hidden])")
    ok("cosign_preview_in_recipient_language", pb.inner_text("#link-intro") == ES["link.keepsake_intro"]
       and pb.locator("#link-body svg[role=img]").count() == 1)
    axe(pb, "es_phone_cosign_preview")
    pb.click("#link-accept")
    pb.wait_for_selector("#link-reply:not([hidden])")
    reply = pb.input_value("#link-reply-url")
    kb = [x for x in store(pb)["keepsakes"] if x["id"] == ask_k["id"]][0]
    ok("recipient_keeps_a_copy_signed_by_both", len(kb["sigs"]) == 2 and all(keepsake.verify(kb, s) for s in kb["sigs"])
       and kb["sigs"][0]["pub"] == a_dev and pb.inner_text("#link-status") == ES["link.signed"] and "note" not in kb, kb)
    pb.screenshot(path=str(SHOT / "s2r_sharing_es_cosigned_reply.png"), full_page=True)
    pa.goto(URL + "#" + frag(reply))
    pa.wait_for_selector("#link-panel:not([hidden])")
    ok("reply_preview_shown", pa.inner_text("#link-intro") == fmt(EN["link.reply_intro"], title="Lake walk"))
    pa.click("#link-accept")
    pa.wait_for_selector("#keepsake-panel:not([hidden])")
    ka = [x for x in store(pa)["keepsakes"] if x["id"] == ask_k["id"]][0]
    ok("sender_copy_now_signed_by_both", len(ka["sigs"]) == 2 and all(keepsake.verify(ka, s) for s in ka["sigs"])
       and {s["pub"] for s in ka["sigs"]} == {s["pub"] for s in kb["sigs"]} and ka["note"] == NOTE
       and pa.inner_text("#keepsake-sigs") == EN["keepsake.both"] and pa.inner_text("#keepsake-status") == EN["link.sig_added"])
    axe(pa, "en_desktop_keepsake_cosigned")

    # ---- 6. lock: keepsakes, note and the device key are encrypted; links wait for unlock --------------
    pa.fill("#protect-form input[name=pass1]", PASS)
    pa.fill("#protect-form input[name=pass2]", PASS)
    pa.click("#protect-form button[type=submit]")
    pa.wait_for_selector("#protect-on:not([hidden])", timeout=30000)
    raw = pa.evaluate("localStorage.getItem('s2r.v1')")
    env = json.loads(raw)
    ct = base64.b64decode(env["ciphertext"])
    ok("keepsakes_and_device_key_encrypted_at_rest", vault.is_envelope(env) and not any(x.encode() in ct or x in raw.replace(env["ciphertext"], "")
       for x in (NOTE, "Lake walk", a_dev)) and len(vault.open_envelope(env, PASS)[0]["keepsakes"]) == 1)
    pa.click("#lock-now")
    pa.wait_for_selector("#lock-panel:not([hidden])")
    pa.goto(URL + "#" + frag(named))
    pa.wait_for_timeout(300)
    ok("locked_app_does_not_show_the_link", pa.is_hidden("#app-sections") and pa.is_visible("#lock-panel") and "#p1." in pa.url)
    pa.fill("#unlock-form input[name=passphrase]", PASS)
    pa.click("#unlock-form button[type=submit]")
    pa.wait_for_selector("#link-panel:not([hidden])", timeout=30000)
    ok("link_preview_after_unlock", "Ana and Ben" in pa.inner_text("#link-body"))
    pa.click("#link-close")  # beta 0.5: A's own plan is recognised as already saved, so only Close is offered

    # ---- 7. erase wipes keepsakes and the device key ------------------------------------------------------
    pa.click("#wipe")
    pa.evaluate("window.__saved()")
    ok("erase_wipes_keepsakes_and_device_key", pa.evaluate("localStorage.getItem('s2r.v1')") is None and pa.inner_text("#loom") == EN["loom.empty"]
       and pa.is_hidden("#keepsake-panel"))
    A.close(); B.close()

    # ---- 8. axe-core: the new screens in English and Spanish on a phone --------------------------------------
    for lang in ("en", "es"):
        S = EN if lang == "en" else ES
        ctx, pg = new_page(b, locale="en-US" if lang == "en" else "es-ES", viewport={"width": 320, "height": 640}, is_mobile=True, has_touch=True)
        pg.goto(URL)
        ready(pg)
        plan(pg, "Tea", people="Ana")
        happened(pg, "Tea")
        pg.click("#loom button.thread")
        pg.wait_for_selector("#keepsake-panel:not([hidden])")
        pg.click("#cosign-make")
        pg.wait_for_selector("#cosign-out:not([hidden])")
        axe(pg, f"{lang}_phone_keepsake_with_cosign_link")
        pg.screenshot(path=str(SHOT / f"s2r_sharing_{lang}_320_keepsake.png"), full_page=True)
        wide = pg.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
        ok(f"{lang}_320_no_sideways_scroll_on_keepsake", wide)
        pg.click("#restore-form button[type=submit]")
        ok(f"{lang}_restore_without_file_error", pg.inner_text("#err-restore-file") == S["backup.no_file"])
        axe(pg, f"{lang}_phone_backup_errors")
        pg.click("#plans button >> nth=0")
        pg.click("#share-make")
        pg.goto(pg.input_value("#share-url"))
        pg.wait_for_selector("#link-panel:not([hidden])")
        axe(pg, f"{lang}_phone_shared_plan_preview")
        pg.screenshot(path=str(SHOT / f"s2r_sharing_{lang}_320_link_preview.png"), full_page=True)
        ctx.close()
    b.close()

httpd.shutdown()
external = [u for u in reqs if not u.startswith(f"http://127.0.0.1:{port}/") and not u.startswith(("blob:", "data:"))]
ok("no_external_requests", not external, external)
unexpected = [e for e in errs if "Service Worker registration blocked" not in e[1]]
ok("no_console_errors", not unexpected, unexpected)
out = {"axe_tags": TAGS, "scans": scans, "checks": checks, "passed": sum(checks.values()), "total": len(checks), "info": info,
       "screenshots": sorted(str(f) for f in SHOT.glob("s2r_sharing_*.png"))}
print(json.dumps(out, indent=1, ensure_ascii=False))
sys.exit(0 if all(checks.values()) else 1)
