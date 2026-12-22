import asyncio, json, sys
from playwright.async_api import async_playwright
BASE = sys.argv[1]; TAG = sys.argv[2]
MOB = dict(viewport={'width':360,'height':780}, device_scale_factor=3, is_mobile=True, has_touch=True,
  user_agent="Mozilla/5.0 (Linux; Android 14; SM-S911U) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Mobile Safari/537.36")
DESK = dict(viewport={'width':1440,'height':900})
INFO = """() => { const R = (s) => { const e = document.querySelector(s); if (!e) return null; const b = e.getBoundingClientRect(); const k = getComputedStyle(e);
   const cx=b.left+b.width/2, cy=b.top+b.height/2; const t = (b.width>0 && cx>=0 && cy>=0 && cx<innerWidth && cy<innerHeight) ? document.elementFromPoint(cx, cy) : null;
   return {r:[b.x,b.y,b.width,b.height].map(Math.round), d:k.display, o:k.opacity, hit: t ? e.contains(t) : null}; };
 const st = window.__fr.getViewerState();
 const charts = document.getElementById('charts');
 const canv = [...charts.querySelectorAll('canvas')].filter(c => c.getBoundingClientRect().width > 10 && c.getBoundingClientRect().height > 10).length;
 const hd = {}; for (const s of ['#charts .ch-top', '.ch-sub', '#btn-simover-ch', '#analysis-exit']) { const e = document.querySelector(s); const b = e.getBoundingClientRect(); hd[s] = [b.x, b.y, b.width, b.height, b.right].map(Math.round); }
 const la = document.getElementById('layers-analysis');
 return {app: document.getElementById('app').className, analysis: st.analysisMode, chartsOpen: st.chartsOpen, imagery: st.imageryMode,
  charts: R('#charts'), layersHidden: document.getElementById('layers-pop').hidden, layersAnalysisOn: la ? la.classList.contains('on') : null,
  exit: R('#analysis-exit'), header: hd, toasts: R('#toasts'), toastText: document.getElementById('toasts').innerText.replace(/\\n/g,' | ').slice(0,70),
  chartCanvasesVisible: canv, vw: innerWidth, vh: innerHeight}; }"""
FAILS = []
def check(cond, msg):
    print(("   PASS " if cond else "   FAIL ") + msg)
    if not cond: FAILS.append(msg)
def vis(x): return x and x['d'] != 'none' and float(x['o']) > 0.5 and x['r'][2] > 0
def overlaps(a, b):
    if not a or not b or not vis(a) or not vis(b): return False
    ax, ay, aw, ah = a['r']; bx, by, bw, bh = b['r']
    return ax < bx + bw and bx < ax + aw and ay < by + bh and by < ay + ah
async def tap(page, sel, touch):
    r = await page.evaluate("(s)=>{const e=document.querySelector(s); if(!e) return null; const b=e.getBoundingClientRect(); return [b.x+b.width/2,b.y+b.height/2, b.width]}", sel)
    if not r or r[2] == 0: print("   cannot tap", sel, r); return False
    if touch: await page.touchscreen.tap(r[0], r[1])
    else: await page.mouse.click(r[0], r[1])
    return True
async def shot(page, p):
    try: await page.screenshot(timeout=150000, path=p)
    except Exception as e: print("   shot fail", p, str(e)[:80])
async def info(page, label, wait=6500):
    await page.wait_for_timeout(wait)
    d = await page.evaluate(INFO)
    print(label, json.dumps(d))
    return d
async def open_layers_and_toggle(page, touch):
    hidden = await page.evaluate("()=>document.getElementById('layers-pop').hidden")
    if hidden:
        await tap(page, "#btn-layers", touch); await page.wait_for_timeout(900)
    await tap(page, "#layers-analysis", touch)
async def flow(pw, name, opts):
    touch = bool(opts.get('has_touch'))
    b = await pw.chromium.launch(executable_path="/usr/bin/google-chrome", headless=True, args=["--use-gl=angle","--use-angle=swiftshader","--no-sandbox"])
    ctx = await b.new_context(**opts)
    errs = []
    page = await ctx.new_page()
    page.on("pageerror", lambda e: errs.append("pageerror: "+str(e)))
    page.on("console", lambda m: errs.append(m.type+": "+m.text) if m.type=="error" else None)
    page.on("response", lambda r: errs.append(f"HTTP {r.status} {r.url}") if r.status >= 400 else None)
    await page.goto(BASE + "/?cb=" + TAG, wait_until="load", timeout=90000)
    await info(page, name+" 0 initial", 10000)
    await tap(page, "#btn-layers", touch)
    await info(page, name+" 1 layers open", 1500)
    await tap(page, "#layers-analysis", touch)
    d = await info(page, name+" 2 analysis ON via LAYERS")
    check(d['analysis'] and d['chartsOpen'] and d['imagery']=='blue', name+" analysis ON: state, charts open, blue imagery")
    check(vis(d['charts']), name+" charts sheet visible")
    if touch:
        check(d['layersHidden'], name+" LAYERS sheet auto-closed")
        check(vis(d['exit']) and d['exit']['hit'], name+" EXIT ANALYSIS visible and unobscured")
        h = d['header']; top = h['#charts .ch-top']
        check(h['#btn-simover-ch'][3] <= 31 and h['#analysis-exit'][4] <= top[4] + 1, name+" header one line, exit inside header "+json.dumps(h))
    else:
        check(not vis(d['exit']), name+" EXIT ANALYSIS hidden on desktop")
    check(not overlaps(d['toasts'], d['charts']), name+" toast clear of charts "+str(d['toasts']['r']))
    await shot(page, f"/tmp/bh111/{TAG}_{name}_2_analysis_on.png")
    if touch:
        await tap(page, "#analysis-exit", touch)
        d = await info(page, name+" 3 after EXIT ANALYSIS")
        check(not d['analysis'] and not d['chartsOpen'] and d['imagery']=='offline', name+" EXIT ANALYSIS turned analysis off and restored view")
        await shot(page, f"/tmp/bh111/{TAG}_{name}_3_exit.png")
    await open_layers_and_toggle(page, touch)
    d = await info(page, name+" 4 toggle via LAYERS")
    if touch:
        check(d['analysis'] and d['layersHidden'], name+" LAYERS toggle ON again, sheet closed")
        await open_layers_and_toggle(page, touch)
        d = await info(page, name+" 5 toggle OFF via LAYERS")
        check(not d['analysis'] and d['layersHidden'], name+" LAYERS toggle OFF, sheet closed")
    else:
        check(not d['analysis'], name+" desktop LAYERS toggle OFF")
        await open_layers_and_toggle(page, touch)
        d = await info(page, name+" 5 toggle ON via LAYERS")
        check(d['analysis'], name+" desktop LAYERS toggle ON again")
        await open_layers_and_toggle(page, touch)
        d = await info(page, name+" 5b toggle OFF via LAYERS")
        check(not d['analysis'], name+" desktop LAYERS toggle OFF again")
    hidden = await page.evaluate("()=>document.getElementById('layers-pop').hidden")
    if not hidden:
        await tap(page, "#btn-layers", touch); await page.wait_for_timeout(800)
    await tap(page, "#btn-charts", touch)
    d = await info(page, name+" 6 CHARTS button open")
    check(d['chartsOpen'] and vis(d['charts']) and not d['analysis'], name+" CHARTS button opens charts")
    if touch: check(not vis(d['exit']), name+" EXIT ANALYSIS hidden outside analysis")
    await shot(page, f"/tmp/bh111/{TAG}_{name}_6_charts.png")
    await tap(page, "#btn-charts", touch)
    d = await info(page, name+" 6b CHARTS button close", 2500)
    check(not d['chartsOpen'], name+" CHARTS button closes charts")
    p2 = await ctx.new_page()
    p2.on("pageerror", lambda e: errs.append("url pageerror: "+str(e)))
    p2.on("console", lambda m: errs.append("url "+m.type+": "+m.text) if m.type=="error" else None)
    await p2.goto(BASE + "/?mode=analysis&cb=" + TAG, wait_until="load", timeout=90000)
    d = await info(p2, name+" 7 URL mode=analysis", 10000)
    check(d['analysis'] and d['chartsOpen'] and d['imagery']=='blue' and vis(d['charts']), name+" URL mode=analysis opens analysis with charts")
    if touch: check(vis(d['exit']) and d['exit']['hit'], name+" URL mode=analysis EXIT ANALYSIS visible")
    await shot(p2, f"/tmp/bh111/{TAG}_{name}_7_url.png")
    if touch:
        await tap(p2, "#analysis-exit", touch)
        d = await info(p2, name+" 8 URL exit")
        check(not d['analysis'], name+" URL mode=analysis exits via EXIT ANALYSIS")
    check(len(errs)==0, name+" 0 console/page/HTTP errors "+json.dumps(errs[:5]))
    await b.close()
async def main():
    async with async_playwright() as pw:
        await flow(pw, "s23", MOB)
        await flow(pw, "desk", DESK)
    print("TOTAL FAILS", len(FAILS), FAILS)
asyncio.run(main())
