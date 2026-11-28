import pathlib
import json, sys
from playwright.sync_api import sync_playwright
URL = (pathlib.Path(__file__).resolve().parents[2] / "apps/toroidal-resonant-network/index.html").as_uri() + "?seed=7"
errs=[]; res={}
with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox"])
    pg = b.new_page(viewport={"width":1280,"height":900})
    pg.on("console", lambda m: errs.append(("console."+m.type, m.text)) if m.type in ("error","warning") else None)
    pg.on("pageerror", lambda e: errs.append(("pageerror", str(e))))
    pg.on("requestfailed", lambda r: errs.append(("reqfail", r.url)))
    reqs=[]; pg.on("request", lambda r: reqs.append(r.url))
    pg.goto(URL); pg.wait_for_timeout(500)
    st=lambda: pg.evaluate("__toroidal.state()")
    res["initial"]=st()
    # real rAF animation advances
    t0=st()["t"]; pg.wait_for_timeout(600); res["raf_advances"]= st()["t"]>t0
    # scenarios in both modes
    out={}
    for mode,sel in (("toroidal","label[for=m-tor]"),("feedforward","label[for=m-ff]")):
        for scn in ("crisis","ego","tribal","gratitude"):
            pg.click("#b-settle"); pg.click(sel)
            pg.evaluate("__toroidal.advance(3)")
            pg.click(f'[data-scn={scn}]')
            narr=pg.inner_text("#narration")
            pg.evaluate("__toroidal.advance(9)")
            s=st(); pg.evaluate("__toroidal.advance(10)"); s2=st()
            out[f"{mode}/{scn}"]={"peakmeanx":round(sum(s['x'])/4,3),"x":[round(v,2) for v in s['x']],"coh_peak":round(s['coh'],3),"ratio":round(s['ratio'],3),"edge":round(s['edge'],2),"after_meanx":round(sum(s2['x'])/4,3),"coh_after":round(s2['coh'],3),"scn_pressed":pg.get_attribute(f'[data-scn={scn}]','aria-pressed'),"narr":narr[:60]}
    res["scenarios"]=out
    # pass/fail checks
    tor_ok=all(out[f"toroidal/{k}"]["coh_after"]>out[f"feedforward/{k}"]["coh_after"] for k in ("crisis","ego","tribal"))
    res["tor_more_coherent_than_ff_after"]=tor_ok
    # sliders change animation
    pg.click("#b-settle"); pg.click("label[for=m-tor]")
    def run(rate=None,curv=None):
        pg.click("#b-settle")
        if rate is not None: pg.eval_on_selector("#s-rate","(e,v)=>{e.value=v;e.dispatchEvent(new Event('input',{bubbles:true}))}",str(rate))
        if curv is not None: pg.eval_on_selector("#s-curv","(e,v)=>{e.value=v;e.dispatchEvent(new Event('input',{bubbles:true}))}",str(curv))
        pg.evaluate("__toroidal.advance(8)")
        return st(), pg.screenshot(clip={"x":0,"y":0,"width":900,"height":900})
    pg.eval_on_selector("#s-rate","(e)=>{e.value=0.18;e.dispatchEvent(new Event('input',{bubbles:true}))}")
    a,ia=run(rate=0.1); b_,ib=run(rate=0.5)
    res["rate_slider"]={"phase_a":a["breath"],"phase_b":b_["breath"],"waves_a":a["waves"],"waves_b":b_["waves"],"label":pg.inner_text("#o-rate"),"img_differs":ia!=ib}
    c,ic=run(rate=0.18,curv=0.0); d,id_=run(curv=1.0)
    res["curv_slider"]={"spiral_0":c["curve"],"spiral_1":d["curve"],"label":pg.inner_text("#o-curv"),"img_differs":ic!=id_}
    # blueprint
    pg.click("#blueprint summary")
    res["blueprint_open"]=pg.evaluate("document.getElementById('blueprint').open")
    res["bp_js_has_ringStep"]= "function ringStep" in pg.inner_text("#bp-js")
    res["bp_py_len"]=len(pg.inner_text("#bp-py"))
    # run blueprint JS usage verbatim
    js=pg.inner_text("#bp-js"); res["bp_js_runs"]=pg.evaluate("(src)=>{const logs=[];const c=console.log;console.log=(...a)=>logs.push(a);try{new Function(src)()}finally{console.log=c};return logs[0][0]}",js)
    # pause
    pg.click("#b-pause"); t1=st()["t"]; pg.wait_for_timeout(300); res["pause_holds"]= st()["t"]==t1; pg.click("#b-pause")
    # screenshots
    pg.set_viewport_size({"width":1500,"height":1150})
    pg.click("#b-settle"); pg.click("label[for=m-tor]"); pg.evaluate("__toroidal.advance(4)"); pg.click('[data-scn=tribal]'); pg.evaluate("__toroidal.advance(8)"); pg.wait_for_timeout(100)
    pg.screenshot(path=str(pathlib.Path(__file__).resolve().parents[2] / "screenshots-out") + "/toroidal_mode_tribal_scenario.png")
    pg.click("#b-settle"); pg.click("label[for=m-ff]"); pg.evaluate("__toroidal.advance(4)"); pg.click('[data-scn=tribal]'); pg.evaluate("__toroidal.advance(10)")
    pg.screenshot(path=str(pathlib.Path(__file__).resolve().parents[2] / "screenshots-out") + "/feedforward_mode_tribal_scenario.png")
    # mobile check
    pg.set_viewport_size({"width":390,"height":800}); pg.wait_for_timeout(300)
    res["mobile_no_hscroll"]= pg.evaluate("document.documentElement.scrollWidth<=window.innerWidth+1")
    pg.screenshot(path=str(pathlib.Path(__file__).resolve().parents[2] / "screenshots-out") + "/mobile_390.png", full_page=True)
    res["external_requests"]=[r for r in reqs if not r.startswith("file:")]
    res["errors"]=errs
    b.close()
print(json.dumps(res,indent=1))
