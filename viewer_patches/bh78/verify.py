import sys, json
from playwright.sync_api import sync_playwright
BASE = sys.argv[1]; TAG = sys.argv[2]
OUT = "/workspace/bh78"
res = {}
def vis(p, sel):
    return p.evaluate("""(s) => { const e = document.querySelector(s); if (!e) return null; const r = e.getBoundingClientRect(); const cs = getComputedStyle(e); return {vis: cs.display !== 'none' && cs.visibility !== 'hidden' && r.width > 0 && r.height > 0, l: Math.round(r.left), r: Math.round(r.right), t: Math.round(r.top), b: Math.round(r.bottom), w: Math.round(r.width), h: Math.round(r.height), on: e.classList.contains('on'), text: e.textContent.trim(), clipped: e.scrollWidth > e.clientWidth + 1}; }""", sel)
def row3(p):
    return p.evaluate("""() => [...document.querySelectorAll('#topbar > *')].filter(e => { const r = e.getBoundingClientRect(); const cs = getComputedStyle(e); return cs.display !== 'none' && r.width > 0; }).map(e => { const r = e.getBoundingClientRect(); return {id: e.id || e.className, l: Math.round(r.left), r: Math.round(r.right), t: Math.round(r.top), b: Math.round(r.bottom), clipped: e.scrollWidth > e.clientWidth + 1, offscreen: r.right > innerWidth + 0.5 || r.left < -0.5}; })""")
with sync_playwright() as pw:
    b = pw.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--use-gl=angle","--use-angle=swiftshader","--no-sandbox"])
    for (w,h) in [(360,780),(412,915),(1440,900)]:
        ctx = b.new_context(viewport={"width":w,"height":h}, has_touch=(w<769), is_mobile=(w<769))
        p = ctx.new_page()
        errs = []
        p.on("console", lambda m: errs.append("console:" + m.text) if m.type == "error" else None)
        p.on("pageerror", lambda e: errs.append("pageerror:" + str(e)))
        p.goto(BASE + "/?flight=ss15", wait_until="load"); p.wait_for_timeout(9000)
        k = f"{w}x{h}"
        d = {"errors": errs}
        d["topbar"] = row3(p)
        d["btn_track"] = vis(p, "#btn-track"); d["btn_share"] = vis(p, "#btn-share"); d["btn_proof"] = vis(p, "#btn-proof")
        p.screenshot(path=f"{OUT}/{TAG}_{k}.png")
        hdr = p.query_selector("#top-header")
        hdr.screenshot(path=f"{OUT}/{TAG}_{k}_header.png")
        if w <= 768:
            p.click("#btn-more"); p.wait_for_timeout(800)
            d["more_open"] = not p.evaluate("document.querySelector('#more-pop').hidden")
            d["more_items"] = p.evaluate("[...document.querySelectorAll('#more-grid > *')].filter(e=>!e.hidden).map(e=>e.textContent.trim())")
            d["more_track_before"] = vis(p, "#more-track")
            p.screenshot(path=f"{OUT}/{TAG}_{k}_more.png")
            p.click("#more-track"); p.wait_for_timeout(500)
            d["after_more_toggle_off"] = {"more_track": vis(p, "#more-track"), "btn_track_on": p.evaluate("document.querySelector('#btn-track').classList.contains('on')"), "state": p.evaluate("window.__fr && window.__fr.getViewerState ? null : null"), "sheet_still_open": not p.evaluate("document.querySelector('#more-pop').hidden")}
            p.screenshot(path=f"{OUT}/{TAG}_{k}_more_track_off.png")
            # toggle back via programmatic topbar button (simulates toggling the other way)
            p.evaluate("document.querySelector('#btn-track').click()"); p.wait_for_timeout(300)
            d["after_topbar_toggle_on"] = {"more_track": vis(p, "#more-track"), "btn_track_on": p.evaluate("document.querySelector('#btn-track').classList.contains('on')")}
            p.evaluate("document.querySelector('#btn-track').click()"); p.wait_for_timeout(300)
            d["after_topbar_toggle_off_again"] = {"more_track_on": p.evaluate("document.querySelector('#more-track').classList.contains('on')"), "btn_track_on": p.evaluate("document.querySelector('#btn-track').classList.contains('on')")}
            p.click("#more-track"); p.wait_for_timeout(300)
            d["after_more_toggle_on"] = {"more_track_on": p.evaluate("document.querySelector('#more-track').classList.contains('on')"), "btn_track_on": p.evaluate("document.querySelector('#btn-track').classList.contains('on')")}
            p.click("#more-close"); p.wait_for_timeout(500)
            # SHARE click
            try:
                ctx.grant_permissions(["clipboard-read","clipboard-write"])
            except Exception as e:
                pass
            p.click("#btn-share"); p.wait_for_timeout(1200)
            d["share_clicked"] = True
            p.screenshot(path=f"{OUT}/{TAG}_{k}_share.png")
        if w == 360 or w == 1440:
            p.goto(BASE + "/", wait_until="load"); p.wait_for_timeout(9000)
            d["bare_root"] = p.evaluate("() => ({url: location.href, selected: (document.querySelector('#flight-select')||{}).value, title: (document.querySelector('#title')||{}).textContent, first_opts: [...document.querySelectorAll('#flight-select option')].slice(0,4).map(o=>o.value)})")
            p.screenshot(path=f"{OUT}/{TAG}_{k}_bare_root.png")
        d["errors_final"] = list(errs)
        res[k] = d
        ctx.close()
    b.close()
json.dump(res, open(f"{OUT}/{TAG}.json","w"), indent=1)
print(json.dumps(res, indent=1))
