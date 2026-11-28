# [GROK V2] Headless Chromium test for v2-grok/index.html
import json, pathlib
from playwright.sync_api import sync_playwright
URL = (pathlib.Path(__file__).resolve().parents[2] / "apps/toroidal-resonant-network/v2-grok/index.html").as_uri() + "?seed=7"
SHOT = str(pathlib.Path(__file__).resolve().parents[2] / "screenshots-out") + "/"
errs, reqs, res, checks = [], [], {}, {}
def ok(name, cond, info=None):
    checks[name] = bool(cond)
    if info is not None: res.setdefault("info", {})[name] = info
with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox"])
    pg = b.new_page(viewport={"width": 1366, "height": 1000})
    pg.on("console", lambda m: errs.append(("console." + m.type, m.text)) if m.type in ("error", "warning") else None)
    pg.on("pageerror", lambda e: errs.append(("pageerror", str(e))))
    pg.on("request", lambda r: reqs.append(r.url))
    pg.goto(URL); pg.wait_for_timeout(600)
    st = lambda: pg.evaluate("__living.state()")
    t0 = st()["t"]; pg.wait_for_timeout(700); ok("raf_animates", st()["t"] > t0)
    ok("illustrative_label_visible", pg.is_visible(".disclaimer") and "not empirical" in pg.inner_text(".disclaimer"))
    ok("provenance_line", "Provenance / Contributor: Grok" in pg.inner_text("header"))
    pg.screenshot(path=SHOT + "v2_living_default.png")
    # modes x scenarios
    out = {}
    for mode, sel in (("living", "label[for=m-liv]"), ("toroidal", "label[for=m-tor]"), ("feedforward", "label[for=m-ff]")):
        for scn in ("crisis", "ego", "tribal", "gratitude"):
            pg.click(sel); pg.click("#b-reset"); pg.evaluate("__living.advance(3)")
            pg.click(f"[data-scn={scn}]"); narr = pg.inner_text("#narration")
            pressed = pg.get_attribute(f"[data-scn={scn}]", "aria-pressed")
            pg.evaluate("__living.advance(9)"); s = st()
            pg.evaluate("__living.advance(40)"); s2 = st()
            out[f"{mode}/{scn}"] = {"mode": s["mode"], "pressed": pressed, "narr_ok": len(narr) > 30,
                "meanDev_peak": round(s["meanDev"], 3), "x": [round(v, 2) for v in s["x"]], "origin_after": [round(v, 3) for v in s2["origin"]],
                "seedW": round(s2["seedW"], 3), "coh_after": round(s2["coh"], 3), "edge": round(s["edge"], 2), "ratio": round(s["ratio"], 2)}
            if mode == "living" and scn == "tribal": pg.locator(".stage").screenshot(path=SHOT + "v2_living_tribal.png")
        if mode in ("toroidal", "feedforward"):
            pg.click("#b-reset"); pg.evaluate("__living.advance(3)"); pg.click("[data-scn=crisis]"); pg.evaluate("__living.advance(6)")
            pg.locator(".stage").screenshot(path=SHOT + f"v2_{mode}_crisis.png")
    res["scenarios"] = out
    ok("all_mode_scenarios_run", all(v["pressed"] == "true" and v["narr_ok"] for v in out.values()))
    ok("modes_switch", all(out[k]["mode"] == k.split("/")[0] for k in out))
    ok("living_origin_adapts", any(abs(o) > 1e-3 for o in out["living/crisis"]["origin_after"]) and out["living/crisis"]["seedW"] < 1)
    ok("seed_share_ge_beta", all(out[f"living/{s}"]["seedW"] >= 0.25 - 1e-9 for s in ("crisis", "ego", "tribal", "gratitude")))
    ok("fixed_modes_origin_zero", all(all(o == 0 for o in out[f"{m}/{s}"]["origin_after"]) for m in ("toroidal", "feedforward") for s in ("crisis", "ego", "tribal")))
    ok("return_modes_calmer_than_ff_after", all(out[f"{m}/{s}"]["coh_after"] >= out[f"feedforward/{s}"]["coh_after"] for m in ("living", "toroidal") for s in ("crisis", "ego", "tribal")))
    ok("ff_edge_drift_only", all(out[f"feedforward/{s}"]["ratio"] == 0 for s in ("crisis", "ego", "tribal")))
    # sliders: keyboard + programmatic
    pg.click("label[for=m-liv]")
    sl = {}
    for sid, oid in (("s-rate", "o-rate"), ("s-curv", "o-curv"), ("s-alpha", "o-alpha"), ("s-beta", "o-beta"), ("s-depth", "o-depth")):
        before = pg.inner_text("#" + oid); pg.focus("#" + sid); pg.keyboard.press("ArrowRight"); pg.keyboard.press("ArrowRight")
        sl[sid] = (before, pg.inner_text("#" + oid))
    ok("sliders_keyboard", all(a != b for a, b in sl.values()), sl)
    # alpha = 0 freezes the origin
    pg.evaluate("__living.set('alpha', 0)"); pg.click("#b-reset"); pg.click("[data-scn=crisis]"); pg.evaluate("__living.advance(30)")
    ok("alpha0_frozen_origin", all(o == 0 for o in st()["origin"]))
    pg.evaluate("__living.set('alpha', 0.15)"); pg.evaluate("__living.set('beta', 0.25)"); pg.evaluate("__living.set('kappa', 0.6)")
    # recursion levels
    rec = {}
    for d in range(1, 7):
        pg.evaluate(f"__living.set('depth', {d})"); pg.evaluate("__living.set('rate', 0.6)"); pg.click("#b-reset")
        pg.evaluate("__living.advance(14)"); s = st(); txt = pg.inner_text("#r-fold")
        rec[d] = {"folds": s["folds"], "hist": s["hist"], "fold_text": txt}
    ok("recursion_levels_1_to_6", all(rec[d]["hist"] == min(d, rec[d]["folds"]) and f"of {d})" in rec[d]["fold_text"] for d in rec), rec)
    pg.evaluate("__living.set('rate', 0.18)"); pg.evaluate("__living.set('depth', 3)")
    # step-through
    pg.click("label[for=m-tor]"); pg.click("#b-step")
    s = st(); ok("step_switches_to_living", s["mode"] == "living" and s["step"])
    pg.click("#b-pause")  # deterministic stepping via advance()
    pg.evaluate("__living.advance(3)"); ph = st()["phase"]; pg.evaluate("__living.advance(3)")
    ok("step_holds_between_stages", abs(st()["phase"] - ph) < 1e-9)
    steps, f0 = [], st()["folds"]
    for i in range(8):
        pg.click("#b-next"); narr = pg.inner_text("#narration"); pg.evaluate("__living.advance(1.0)")
        stage_txt = pg.inner_text("#r-stage")
        if i < 4: pg.locator(".stage").screenshot(path=SHOT + f"v2_step_stage{st()['stepShown'] + 1}.png")
        pg.evaluate("__living.advance(2.0)")
        steps.append({"narr": narr[:40], "stage": stage_txt, "folds": st()["folds"]})
    res["step"] = steps
    names = [x["narr"][:7] for x in steps]
    ok("step_narrates_all_4_stages", all(any(n.startswith(f"Stage {k}") for n in names) for k in (1, 2, 3, 4)), names)
    ok("step_completes_folds", st()["folds"] >= f0 + 1)
    pg.click("#b-step"); pg.click("#b-pause")
    ok("next_disabled_when_off", pg.is_disabled("#b-next"))
    # pause toggle
    pg.click("#b-pause"); t1 = st()["t"]; pg.wait_for_timeout(400); paused_ok = st()["t"] == t1; pg.click("#b-pause")
    ok("pause_toggle", paused_ok)
    # blueprint
    pg.click("#blueprint summary"); pg.wait_for_timeout(200)
    js, py = pg.inner_text("#bp-js"), pg.inner_text("#bp-py")
    ok("blueprint_js_py", "function ringStep" in js and "function foldUpdate" in js and "function sliceStep" in js and "def ring_step" in py)
    pg.locator("#blueprint").screenshot(path=SHOT + "v2_blueprint.png")
    ok("no_network", all(u.startswith("file://") or u.startswith("data:") for u in reqs), reqs[:5])
    # mobile
    m = b.new_page(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True, has_touch=True)
    m.on("pageerror", lambda e: errs.append(("pageerror-mobile", str(e))))
    m.on("console", lambda msg: errs.append(("mobile console." + msg.type, msg.text)) if msg.type in ("error", "warning") else None)
    m.goto(URL); m.wait_for_timeout(800)
    sw = m.evaluate("document.documentElement.scrollWidth")
    ok("mobile_no_hscroll", sw <= 390, sw)
    m.click("label[for=m-ff]"); m.click("[data-scn=ego]"); m.evaluate("__living.advance(4)")
    ok("mobile_controls_work", m.evaluate("__living.state()")["mode"] == "feedforward")
    m.click("label[for=m-liv]"); m.evaluate("__living.advance(2)")
    m.evaluate("window.scrollTo(0,0)"); m.wait_for_timeout(200)
    m.screenshot(path=SHOT + "v2_mobile_390.png", full_page=False)
    b.close()
ok("no_console_errors", len(errs) == 0, errs)
res["checks"] = checks; res["passed"] = sum(checks.values()); res["total"] = len(checks)
print(json.dumps(res, indent=1))
