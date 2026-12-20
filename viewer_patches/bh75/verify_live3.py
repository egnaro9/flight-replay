import json
from playwright.sync_api import sync_playwright
BASE = "https://flightreplay.org"
res = {}
ST = "() => ({search: location.search, splitOn: document.body.classList.contains('split-on'), hidden: document.querySelector('#proof-panel').hidden})"
OP = """() => { const p=document.querySelector('#proof-panel'); const g=s=>{const e=p.querySelector(s); return e?getComputedStyle(e).opacity:'none'};
  const pr=p.getBoundingClientRect(); const sr=p.querySelector('.proof-yt-stage').getBoundingClientRect();
  const rep=p.querySelector('#proof-report'); const rr=rep.getBoundingClientRect();
  const pill=p.querySelector('#proof-controls-pill').getBoundingClientRect();
  const overlap = !(pill.right < rr.left || pill.left > rr.right || pill.bottom < rr.top || pill.top > rr.bottom);
  return {cls: p.className, videoFit: p.querySelector('.proof-yt-stage').dataset.fit, fitBtn: p.querySelector('#proof-fit').textContent,
    head: g('.proof-head'), ctl: g('.proof-controls-bar'), det: g('.proof-details-drawer'),
    stage: [Math.round(sr.width), Math.round(sr.height)], panel: [Math.round(pr.width), Math.round(pr.height)],
    report: {text: rep.textContent, visible: rep.offsetParent !== null, left: Math.round(rr.left), right: Math.round(rr.right), panelRight: Math.round(pr.right), clipped: rr.right > pr.right + 0.5 || rr.left < pr.left - 0.5, pillOverlap: overlap}} }"""
with sync_playwright() as pw:
    b = pw.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--use-gl=angle","--use-angle=swiftshader","--no-sandbox"])
    for name, vw in [("desktop_1440x900", {"width":1440,"height":900}), ("narrow_740x820", {"width":740,"height":820}), ("erik_860x900", {"width":860,"height":900})]:
        ctx = b.new_context(viewport=vw)
        p = ctx.new_page(); errs = []
        p.on("pageerror", lambda e: errs.append(str(e)))
        r = {}
        p.goto(BASE + "/?flight=ss15&split=1", wait_until="domcontentloaded", timeout=90000); p.wait_for_timeout(9000)
        r["open"] = p.evaluate(ST)
        r["default_fill"] = p.evaluate(OP)
        p.mouse.move(vw["width"]/2, vw["height"]*0.25)
        p.screenshot(path=f"/workspace/bh75/livef_{name}_fill_default.png")
        p.mouse.move(vw["width"]*0.3, 6); p.wait_for_timeout(2500)
        p.mouse.move(vw["width"]*0.3, 12); p.wait_for_timeout(1500)
        r["controls_open"] = p.evaluate(OP)
        p.screenshot(path=f"/workspace/bh75/livef_{name}_controls_open.png")
        # FIT toggle check
        if name == "desktop_1440x900":
            p.click("#proof-fit"); p.wait_for_timeout(2000)
            r["after_fit_click"] = p.evaluate(OP)
            p.screenshot(path=f"/workspace/bh75/livef_{name}_fit.png")
            p.click("#proof-fit"); p.wait_for_timeout(2000)
        # explicit EXIT SPLIT
        if not p.evaluate("() => document.querySelector('#proof-panel').classList.contains('controls-open')"):
            pill = p.locator("#proof-controls-pill")
            if pill.is_visible(): pill.click(); p.wait_for_timeout(300)
        ex = p.locator("#proof-exit-split")
        if not ex.is_visible():
            pill = p.locator("#proof-controls-pill")
            if pill.is_visible(): pill.click(); p.wait_for_timeout(400)
        ex.click(timeout=10000); p.wait_for_timeout(1000)
        r["after_exit_split"] = p.evaluate(ST)
        p.reload(wait_until="domcontentloaded", timeout=90000); p.wait_for_timeout(7000)
        r["after_reload"] = p.evaluate(ST)
        # Esc path
        p.goto(BASE + "/?flight=ss15&split=1", wait_until="domcontentloaded", timeout=90000); p.wait_for_timeout(8000)
        p.keyboard.press("Escape"); p.wait_for_timeout(300)
        r["esc1"] = dict(p.evaluate(ST), controlsOpen=p.evaluate("() => document.querySelector('#proof-panel').classList.contains('controls-open')"))
        p.keyboard.press("Escape"); p.wait_for_timeout(800)
        r["esc2"] = p.evaluate(ST)
        # FLOAT path
        if name == "desktop_1440x900":
            p.goto(BASE + "/?flight=ss15&split=1", wait_until="domcontentloaded", timeout=90000); p.wait_for_timeout(8000)
            p.mouse.move(400, 10); p.wait_for_timeout(500)
            p.click("#proof-float"); p.wait_for_timeout(1500)
            r["float"] = p.evaluate(ST)
        p.goto(BASE + "/", wait_until="domcontentloaded", timeout=90000); p.wait_for_timeout(7000)
        r["bare"] = p.evaluate(ST)
        r["pageerrors"] = errs
        res[name] = r
        ctx.close()
    b.close()
print(json.dumps(res, indent=1))
