# SPDX-License-Identifier: MIT
# Contributor: Grok (Grokbot). Beta 0.3 translation checks in headless Chrome:
# 1. No hard-coded UI text, at runtime: the Spanish strings file is swapped for a pseudo-locale
#    that wraps every string in ⟦…⟧. In every UI state, any visible text, placeholder, label, title
#    or invite text that is not wrapped (and is not the user's own data) is a hard-coded string.
# 2. Real Spanish on a 320 px phone: no sideways scroll, no clipped text, tap targets >= 44 px.
# 3. axe-core WCAG 2.0/2.1/2.2 A/AA scans in Spanish (desktop and phone), html lang="es".
# 4. Language switch: re-renders everything (including an open invite), persists, and
#    "Erase everything" clears it. The Spanish text itself still needs native review [VERIFY].
# Run: (cd apps/screen-to-room/tests && npm ci) && python3 apps/screen-to-room/tests/i18n_browser_test.py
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
TAGS = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"]
EN = json.loads((APP / "web/i18n/en.json").read_text(encoding="utf-8"))
SHOT = REPO / "screenshots-out"
SHOT.mkdir(exist_ok=True)
PASS = "frase de prueba larga"
USER = ["Cena con amigos", "Casa", "Ana", "Beto", "Cata", "Llevar postre"]  # the user's own words
checks, info, errs, reqs, scans = {}, {}, [], [], {}


def ok(name, cond, detail=None):
    checks[name] = bool(cond)
    if detail is not None:
        info[name] = detail


def pseudo():
    def wrap(k, v):
        if k in ("time.clock", "list.sep"):
            return v
        return [f"⟦{x}⟧" for x in v] if isinstance(v, list) else f"⟦{v}⟧"
    out = {k: wrap(k, v) for k, v in EN.items() if k != "_meta"}
    out["_meta"] = dict(EN["_meta"], language="es")
    return json.dumps(out, ensure_ascii=False)


LEAKS_JS = """(user) => {
  const strip = (s) => { let prev; s = String(s); for (const u of user) s = s.split(u).join('');
    do { prev = s; s = s.replace(/⟦[^⟦⟧]*⟧/g, ''); } while (s !== prev); return s; };
  const bad = (s) => /\\p{L}/u.test(strip(s));
  const out = [];
  const visible = (el) => el && el.offsetParent !== null && !el.closest('[hidden]');
  const w = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  for (let n; (n = w.nextNode());) {
    const el = n.parentElement;
    if (!n.textContent.trim() || !visible(el) || el.closest('#lang-select') || el.tagName === 'SCRIPT') continue;
    if (bad(n.textContent)) out.push(['text', el.tagName, n.textContent.trim().slice(0, 60)]);
  }
  for (const el of document.querySelectorAll('[placeholder], [aria-label], [title]')) {
    if (!visible(el)) continue;
    for (const a of ['placeholder', 'aria-label', 'title']) if (el.hasAttribute(a) && bad(el.getAttribute(a))) out.push([a, el.tagName, el.getAttribute(a)]);
  }
  for (const el of document.querySelectorAll('textarea')) if (visible(el) && el.value && bad(el.value)) out.push(['value', el.id, el.value.slice(0, 60)]);
  if (bad(document.title)) out.push(['title', 'document', document.title]);
  return out; }"""


def leaks(pg, label, acc):
    found = pg.evaluate(LEAKS_JS, USER)
    acc[label] = found
    return found


def ready(pg):
    pg.wait_for_function("() => document.querySelector('#node-status').dataset.ok !== undefined")


def make_group_plan(pg):
    pg.fill("input[name=title]", "Cena con amigos")
    pg.fill("input[name=place]", "Casa")
    pg.fill("input[name=people]", "Ana, Beto, Cata")
    pg.fill("input[name=when1]", "2026-12-18T18:30")
    pg.fill("input[name=when2]", "2026-12-19T13:00")
    pg.click("#plan-form button[type=submit]")
    pg.wait_for_selector("#invite-panel:not([hidden])")
    pg.evaluate("window.__saved()")


def axe(pg, label):
    res = pg.evaluate("""async (tags) => { const r = await axe.run(document, { runOnly: { type: 'tag', values: tags }, resultTypes: ['violations'] });
      return { v: r.violations.map(v => ({ id: v.id, nodes: v.nodes.map(n => n.target.join(' ')).slice(0, 4) })), p: r.passes.length }; }""", TAGS)
    scans[label] = {"violations": len(res["v"]), "rules_passed": res["p"]}
    ok(f"axe_es_{label}", not res["v"], res["v"] or None)


CLIPPED_JS = """() => { const out = [];
  for (const el of document.querySelectorAll('button, label, legend, h1, h2, h3, p, li, select, .tag')) {
    if (el.offsetParent === null || el.closest('[hidden]')) continue;
    if (el.scrollWidth > el.clientWidth + 1) out.push(`${el.tagName} "${el.textContent.trim().slice(0, 30)}" ${el.scrollWidth}>${el.clientWidth}`);
  } return out; }"""
SMALL_JS = """() => { const out = [];
  for (const el of document.querySelectorAll('button, a[href], input, textarea, select, label')) {
    if (el.closest('[hidden]') || el.offsetParent === null) continue;
    if (el.tagName === 'INPUT' && (el.type === 'radio' || el.type === 'checkbox')) continue;
    if (el.tagName === 'LABEL' && !el.querySelector('input[type=radio], input[type=checkbox]')) continue;
    const r = el.getBoundingClientRect();
    if (r.width < 44 || r.height < 44) out.push(`${el.tagName} "${(el.textContent || '').trim().slice(0, 20)}" ${Math.round(r.width)}x${Math.round(r.height)}`);
  } return out; }"""


def layout(pg, label, acc):
    acc[label] = {"scroll_width": pg.evaluate("document.documentElement.scrollWidth"),
                  "clipped": pg.evaluate(CLIPPED_JS), "small": pg.evaluate(SMALL_JS)}


httpd = make_server(0)
port = httpd.server_address[1]
threading.Thread(target=httpd.serve_forever, daemon=True).start()
URL = f"http://127.0.0.1:{port}/"
PHONE = dict(viewport={"width": 320, "height": 640}, device_scale_factor=2, is_mobile=True, has_touch=True,
             user_agent="Mozilla/5.0 (Linux; Android 15; Pixel 9) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Mobile Safari/537.36")


def new_page(b, **kw):
    ctx = b.new_context(timezone_id="America/Chicago", service_workers="block", **kw)
    pg = ctx.new_page()
    pg.on("console", lambda m: errs.append((m.type, m.text)) if m.type in ("error", "warning") else None)
    pg.on("pageerror", lambda e: errs.append(("pageerror", str(e))))
    pg.on("request", lambda r: reqs.append(r.url))
    pg.on("dialog", lambda d: d.accept())
    return ctx, pg


with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox"])

    # ---- 1. pseudo-locale: every visible string must come from the strings file -------------
    ctx, pg = new_page(b, locale="es-ES", viewport={"width": 1000, "height": 900})
    ctx.route("**/i18n/es.json", lambda r: r.fulfill(status=200, content_type="application/json; charset=utf-8", body=pseudo()))
    found = {}
    pg.goto(URL)
    ready(pg)
    ok("pseudo_locale_active", pg.inner_text("#h-plan").startswith("⟦") and pg.inner_text("#node-status").startswith("⟦")
       and pg.title().startswith("⟦"), pg.inner_text("#h-plan"))
    leaks(pg, "start", found)
    pg.click("#plan-form button[type=submit]")
    leaks(pg, "plan_error", found)
    pg.fill("input[name=people]", "Ana, Ana")
    pg.fill("input[name=title]", "Cena con amigos")
    pg.fill("input[name=when1]", "2026-12-18T18:30")
    pg.click("#plan-form button[type=submit]")
    leaks(pg, "people_error", found)
    pg.fill("input[name=people]", "")
    pg.click("#load-sample")
    leaks(pg, "with_sample_plans", found)
    make_group_plan(pg)
    leaks(pg, "group_invite_open", found)
    pg.fill("input[name=phone]", "555-0101, nope")
    pg.click("#sms-form button[type=submit]")
    leaks(pg, "sms_error", found)
    pg.click("#copy-invite")
    leaks(pg, "copy_status", found)
    pg.click("#plans li:last-child button >> nth=1")  # "It happened"
    pg.wait_for_selector("#reflect-panel:not([hidden])")
    pg.click("#reflect-form button[type=submit]")
    leaks(pg, "reflect_error", found)
    pg.fill("input[name=next]", "Llevar postre")
    pg.click("#reflect-form button[type=submit]")
    leaks(pg, "reflect_saved", found)
    pg.fill("input[name=pass1]", "corta")
    pg.fill("input[name=pass2]", "corto")
    pg.click("#protect-form button[type=submit]")
    leaks(pg, "protect_error", found)
    pg.fill("input[name=pass1]", PASS)
    pg.fill("input[name=pass2]", PASS)
    pg.click("#protect-form button[type=submit]")
    pg.wait_for_selector("#protect-on:not([hidden])", timeout=30000)
    leaks(pg, "lock_on", found)
    pg.reload()
    pg.wait_for_selector("#lock-panel:not([hidden])")
    pg.fill("input[name=passphrase]", "no es esta")
    pg.click("#unlock-form button[type=submit]")
    pg.wait_for_function("() => document.querySelector('#unlock-error').textContent.length > 0", timeout=30000)
    leaks(pg, "lock_screen_error", found)
    pg.click("#forgot summary")  # beta 0.5: erase sits behind "Forgot your passphrase?"
    pg.click("#wipe-locked")
    pg.wait_for_selector("#app-sections:not([hidden])")
    leaks(pg, "after_erase", found)
    all_leaks = {k: v for k, v in found.items() if v}
    ok("pseudo_locale_no_hard_coded_strings_in_13_states", not all_leaks and len(found) == 13, all_leaks or sorted(found))
    ctx.close()

    # ---- 2. real Spanish on a 320 px phone ---------------------------------------------------
    ctx, pg = new_page(b, locale="es-MX", **PHONE)
    pg.goto(URL)
    ready(pg)
    ok("es_auto_selected_from_browser_language", pg.evaluate("document.documentElement.lang") == "es"
       and pg.input_value("#lang-select") == "es" and pg.title().startswith("Screen-to-Room (versión"))
    lay = {}
    layout(pg, "start", lay)
    pg.screenshot(path=str(SHOT / "s2r_es_320_start.png"), full_page=True)
    pg.tap("#load-sample")
    make_group_plan(pg)
    text = pg.input_value("#invite-text")
    ok("es_group_invite_text", text.startswith("¡Hola, Ana, Beto y Cata!\n¿Nos vemos? Cena con amigos, en persona.")
       and "¿Les viene bien alguna" in text and "vie 18 dic 2026, 6:30 p. m." in text  # beta 0.5: Spanish in Mexico uses a 12-hour clock
       and "Avísenme cuál les queda mejor." in text and "\nZona horaria: Chicago (UTC-6)\n" in text, text)
    layout(pg, "group_invite", lay)
    pg.screenshot(path=str(SHOT / "s2r_es_320_group_invite.png"), full_page=True)
    pg.fill("input[name=pass1]", PASS)
    pg.fill("input[name=pass2]", PASS)
    pg.tap("#protect-form button[type=submit]")
    pg.wait_for_selector("#protect-on:not([hidden])", timeout=30000)
    layout(pg, "lock_on", lay)
    pg.reload()
    pg.wait_for_selector("#lock-panel:not([hidden])")
    layout(pg, "lock_screen", lay)
    pg.screenshot(path=str(SHOT / "s2r_es_320_lock_screen.png"), full_page=True)
    ok("es_320_no_horizontal_scroll", all(v["scroll_width"] <= 320 for v in lay.values()), {k: v["scroll_width"] for k, v in lay.items()})
    ok("es_320_no_clipped_text", not any(v["clipped"] for v in lay.values()), {k: v["clipped"] for k, v in lay.items() if v["clipped"]} or None)
    ok("es_320_tap_targets_at_least_44px", not any(v["small"] for v in lay.values()), {k: v["small"] for k, v in lay.items() if v["small"]} or None)
    ctx.close()

    # ---- 3. accessibility scans in Spanish ---------------------------------------------------
    for prefix, prof in (("desktop", dict(viewport={"width": 1100, "height": 900})), ("phone", PHONE)):
        ctx, pg = new_page(b, locale="es-ES", **prof)
        ctx.add_init_script(path=str(AXE))  # test harness only; the app's CSP is unchanged
        pg.goto(URL)
        ready(pg)
        axe(pg, f"{prefix}_empty")
        pg.click("#plan-form button[type=submit]")
        axe(pg, f"{prefix}_plan_error")
        pg.click("#load-sample")
        make_group_plan(pg)
        axe(pg, f"{prefix}_group_invite")
        pg.click("#plans li:last-child button >> nth=1")
        pg.wait_for_selector("#reflect-panel:not([hidden])")
        pg.click("#reflect-form button[type=submit]")
        axe(pg, f"{prefix}_reflect_error")
        pg.fill("input[name=pass1]", PASS)
        pg.fill("input[name=pass2]", PASS)
        pg.click("#protect-form button[type=submit]")
        pg.wait_for_selector("#protect-on:not([hidden])", timeout=30000)
        axe(pg, f"{prefix}_lock_on")
        pg.reload()
        pg.wait_for_selector("#lock-panel:not([hidden])")
        axe(pg, f"{prefix}_lock_screen")
        ok(f"es_{prefix}_html_lang_es", pg.evaluate("document.documentElement.lang") == "es")
        ctx.close()

    # ---- 4. language switch ------------------------------------------------------------------
    ctx, pg = new_page(b, locale="en-US", viewport={"width": 1000, "height": 900})
    pg.goto(URL)
    ready(pg)
    ok("en_default_for_english_browser", pg.evaluate("document.documentElement.lang") == "en"
       and pg.inner_text("#h-plan") == EN["plan.heading"])
    make_group_plan(pg)
    pg.select_option("#lang-select", "es")
    pg.wait_for_function("() => document.documentElement.lang === 'es'")
    ok("switch_rerenders_page_status_and_open_invite",
       pg.inner_text("#h-plan") == "1. Planea algo lejos de la pantalla"
       and pg.inner_text("#node-status").startswith("Reglas del dispositivo comprobadas")
       and pg.input_value("#invite-text").startswith("¡Hola, Ana, Beto y Cata!")
       and "Planeado" in pg.inner_text("#plans")
       and pg.get_attribute("input[name=title]", "placeholder") == "Un café y un paseo")
    pg.reload()
    ready(pg)
    ok("switch_persists_after_reload", pg.evaluate("document.documentElement.lang") == "es"
       and pg.evaluate("localStorage.getItem('s2r.lang')") == "es")
    pg.click("#wipe")
    pg.evaluate("window.__saved()")
    # Beta 0.4 (L3): erase keeps only the language choice, a preference with nothing personal in it.
    ok("erase_clears_everything_but_keeps_language", pg.evaluate("Object.keys(localStorage)") == ["s2r.lang"]
       and pg.evaluate("document.documentElement.lang") == "es"
       and "Todavía no hay planes." in pg.inner_text("#plans"))
    ctx.close()
    b.close()

httpd.shutdown()
external = [u for u in reqs if not u.startswith(f"http://127.0.0.1:{port}/") and not u.startswith(("blob:", "data:"))]
ok("no_external_requests", not external, external)
unexpected = [e for e in errs if "Service Worker registration blocked" not in e[1]]  # SW is blocked here on purpose
ok("no_console_errors", not unexpected, unexpected)
out = {"axe_tags": TAGS, "scans": scans, "checks": checks, "passed": sum(checks.values()), "total": len(checks), "info": info,
       "screenshots": sorted(str(f) for f in SHOT.glob("s2r_es_320_*.png"))}
print(json.dumps(out, indent=1, ensure_ascii=False))
sys.exit(0 if all(checks.values()) else 1)
