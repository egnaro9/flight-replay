
import sys, json
sys.path.insert(0,'/workspace/bh67-work')
from common import *
base = sys.argv[1]; out = sys.argv[2]; inject = len(sys.argv) > 3 and sys.argv[3] == 'cues'
import os; os.makedirs(out, exist_ok=True)
CUES = {"camera_cues":[{"t":0,"cam":"pad"},{"t":30,"cam":"chase"},{"t":120,"cam":"onboard"},{"t":300,"cam":"globe"}]}
RECTS = """
() => {
  const vis = (e) => { if (!e) return false; const cs = getComputedStyle(e); if (cs.display==='none'||cs.visibility==='hidden') return false; const r=e.getBoundingClientRect(); return r.width>2&&r.height>2; };
  const sels = ['#titleblock','#cam-seg','#flight-select','#v10-navball','#globe-exag-badge','#zoom-ctl','#veh-first','#veh-upper','#center','#transport','#tl','#sh-card'];
  const items = [];
  for (const s of sels) { const e = document.querySelector(s); if (vis(e)) { const r = e.getBoundingClientRect(); items.push({s, l:r.left, t:r.top, r:r.right, b:r.bottom}); } }
  const app = document.getElementById('app').getBoundingClientRect();
  const pan = document.getElementById('proof-panel');
  const pr = pan && !pan.hidden ? pan.getBoundingClientRect() : null;
  const ov = [];
  for (let i=0;i<items.length;i++) for (let j=i+1;j<items.length;j++) {
    const a=items[i], b=items[j];
    const w = Math.min(a.r,b.r)-Math.max(a.l,b.l), h = Math.min(a.b,b.b)-Math.max(a.t,b.t);
    if (w>2 && h>2) ov.push(a.s+' x '+b.s+' ('+Math.round(w)+'x'+Math.round(h)+')');
  }
  const outside = items.filter(a => a.l < app.left-1 || a.r > app.right+1 || a.t < app.top-1 || a.b > app.bottom+1).map(a=>a.s);
  let panelHit = false;
  if (pr) { const w = Math.min(pr.right, app.right)-Math.max(pr.left, app.left), h = Math.min(pr.bottom, app.bottom)-Math.max(pr.top, app.top); panelHit = w>1 && h>1; }
  const cv = document.querySelector('#stage canvas').getBoundingClientRect();
  return {overlaps: ov, outside, panelOverlapsReplay: panelHit, app:[Math.round(app.left),Math.round(app.top),Math.round(app.width),Math.round(app.height)], canvas:[Math.round(cv.width),Math.round(cv.height)], items: items.map(a=>a.s)};
}
"""
res = {}
def state(pg): return pg.evaluate("({sp: window.__fr.proof.state(), v: window.__fr.getViewerState(), speed: window.__fr.state().speed})")
def speed(pg): return pg.evaluate("window.__fr.state().speed")
with sync_playwright() as p:
    b = launch(p)
    def newpage(w,h):
        ctx = b.new_context(viewport={'width':w,'height':h})
        pg = ctx.new_page()
        errs=[]
        pg.on('pageerror', lambda e: errs.append('PAGEERR '+str(e)))
        pg.on('console', lambda m: errs.append('CONSOLE '+m.text) if m.type=='error' and 'youtube' not in m.text.lower() and 'ERR_' not in m.text else None)
        if inject:
            def h(route):
                r = route.fetch(); d = r.json(); d.update(CUES); route.fulfill(response=r, body=json.dumps(d), headers={**r.headers,'content-type':'application/json'})
            pg.route('**/verify/ss15.json*', h)
        return pg, errs
    # ---------- 1280
    pg, errs = newpage(1280,800)
    pg.goto(base+'/?flight=ss15&speed=10', wait_until='load'); pg.wait_for_timeout(6000)
    R = {}
    R['default_canvas_w'] = pg.evaluate("document.querySelector('#stage canvas').getBoundingClientRect().width")
    R['reset_hidden_default'] = pg.evaluate("document.getElementById('btn-reset-panels').hidden")
    pg.screenshot(path=out+'/default_1280.png')
    # drag navball header + minimize telemetry? drag navball
    hb = pg.locator('#v10-navball .v10-nb-head').bounding_box()
    pg.mouse.move(hb['x']+20, hb['y']+10); pg.mouse.down(); pg.mouse.move(hb['x']+220, hb['y']+160, steps=8); pg.mouse.up(); pg.wait_for_timeout(400)
    R['reset_visible_after_drag'] = not pg.evaluate("document.getElementById('btn-reset-panels').hidden")
    R['navball_state_dragged'] = pg.evaluate("(()=>{const m=window.__fr.panels; return null})()")
    pg.click('#v10-navball .pm-min'); pg.wait_for_timeout(500)
    pg.screenshot(path=out+'/reset_1280_modified.png')
    R['navball_collapsed'] = pg.evaluate("document.getElementById('v10-navball').classList.contains('pm-collapsed')")
    R['navball_moved'] = pg.evaluate("document.getElementById('v10-navball').classList.contains('pm-moved')")
    pg.click('#btn-reset-panels'); pg.wait_for_timeout(600)
    R['reset_hidden_after_click'] = pg.evaluate("document.getElementById('btn-reset-panels').hidden")
    R['navball_after_reset'] = pg.evaluate("(()=>{const n=document.getElementById('v10-navball'); return {collapsed:n.classList.contains('pm-collapsed'), moved:n.classList.contains('pm-moved')}})()")
    pg.screenshot(path=out+'/reset_1280_after.png')
    # split
    pg.click('#btn-proof'); pg.wait_for_timeout(4500)
    R['split_canvas_w'] = pg.evaluate("document.querySelector('#stage canvas').getBoundingClientRect().width")
    R['split_speed'] = speed(pg)
    R['split_state'] = state(pg)['sp']
    R['split_metrics'] = pg.evaluate(RECTS)
    R['split_has_class'] = pg.evaluate("document.getElementById('app').classList.contains('split-proof')")
    R['yt_iframe'] = pg.evaluate("!!document.querySelector('#proof-yt')")
    R['autocam_btn_visible'] = pg.evaluate("(()=>{const b=document.getElementById('proof-autocam'); return !!b && !b.hidden && b.offsetParent!==null})()")
    pg.screenshot(path=out+'/split_1280.png')
    R['autocam_on'] = pg.evaluate("window.__fr.proof.autoCam()")
    R['autocam_pill_highlighted'] = pg.evaluate("document.getElementById('proof-autocam').classList.contains('on')")
    seeks = [(5,'pad'),(60,'chase'),(200,'onboard'),(400,'globe')] if inject else [(10,'pad'),(40,'onboard'),(70,'chase'),(100,'onboard'),(250,'globe'),(380,'chase'),(420,'onboard')]
    cams = []
    for t,exp in seeks:
        pg.evaluate(f"window.__fr.seek({t})"); pg.wait_for_timeout(700)
        got = pg.evaluate("window.__fr.getViewerState().camMode")
        cams.append([t, exp, got, got == exp])
    R['autocam_cams'] = cams
    pg.click('#cam-seg [data-cam=pad]'); pg.wait_for_timeout(200)
    R['autocam_after_manual'] = pg.evaluate("window.__fr.proof.autoCam().on")
    pg.evaluate("window.__fr.seek(70)"); pg.wait_for_timeout(500)
    R['cam_after_manual_seek'] = pg.evaluate("window.__fr.getViewerState().camMode")
    pg.click('#proof-autocam'); pg.wait_for_timeout(500)
    R['autocam_toggled_back'] = pg.evaluate("[window.__fr.proof.autoCam().on, window.__fr.getViewerState().camMode]")
    # swap
    pg.click('#proof-swap'); pg.wait_for_timeout(1200)
    R['swap_metrics'] = pg.evaluate(RECTS)
    R['swap_panel_left'] = pg.evaluate("Math.round(document.getElementById('proof-panel').getBoundingClientRect().left)")
    pg.screenshot(path=out+'/split_1280_swapped.png')
    pg.click('#proof-swap'); pg.wait_for_timeout(600)
    pg.click('#proof-exit-split'); pg.wait_for_timeout(1200)
    R['exit_canvas_w'] = pg.evaluate("document.querySelector('#stage canvas').getBoundingClientRect().width")
    R['exit_class'] = pg.evaluate("document.getElementById('app').classList.contains('split-proof')")
    R['exit_panel_hidden'] = pg.evaluate("document.getElementById('proof-panel').hidden")
    pg.screenshot(path=out+'/exit_1280.png')
    # re-enter and escape
    pg.click('#btn-proof'); pg.wait_for_timeout(2500)
    pg.keyboard.press('Escape'); pg.wait_for_timeout(1000)
    R['escape_exits'] = pg.evaluate("!document.getElementById('app').classList.contains('split-proof')")
    # click PROOF again to exit
    pg.click('#btn-proof'); pg.wait_for_timeout(2000)
    pg.click('#btn-proof'); pg.wait_for_timeout(1000)
    R['proof_toggle_exits'] = pg.evaluate("!document.getElementById('app').classList.contains('split-proof')")
    R['errors_1280'] = [e for e in errs if 'Failed to load resource' not in e][:8]; R['resource_failures_1280'] = len([e for e in errs if 'Failed to load resource' in e])
    res['1280'] = R
    pg.context.close()
    # ---------- 1600 (navball in split)
    pg, errs = newpage(1600,900)
    pg.goto(base+'/?flight=ss15', wait_until='load'); pg.wait_for_timeout(6000)
    pg.click('#btn-proof'); pg.wait_for_timeout(4000)
    R = {'metrics': pg.evaluate(RECTS), 'errors': errs[:5]}
    pg.screenshot(path=out+'/split_1600.png')
    pg.click('#cam-seg [data-cam=globe]'); pg.wait_for_timeout(1500)
    R['globe_metrics'] = pg.evaluate(RECTS)
    pg.screenshot(path=out+'/split_1600_globe.png')
    res['1600'] = R
    pg.context.close()
    # ---------- 775
    pg, errs = newpage(775,800)
    pg.goto(base+'/?flight=ss15&speed=5', wait_until='load'); pg.wait_for_timeout(6000)
    R = {'canvas_before': pg.evaluate("document.querySelector('#stage canvas').getBoundingClientRect().width")}
    pg.click('#btn-proof'); pg.wait_for_timeout(4500)
    R['canvas_after'] = pg.evaluate("document.querySelector('#stage canvas').getBoundingClientRect().width")
    R['speed'] = speed(pg)
    R['metrics'] = pg.evaluate(RECTS)
    pg.screenshot(path=out+'/split_775.png')
    pg.click('#cam-seg [data-cam=globe]'); pg.wait_for_timeout(1500)
    R['globe_metrics'] = pg.evaluate(RECTS)
    R['exag_badge'] = pg.evaluate("(()=>{const b=document.getElementById('globe-exag-badge'); if(!b||b.hidden) return null; const r=b.getBoundingClientRect(); return [Math.round(r.left),Math.round(r.top),Math.round(r.right),Math.round(r.bottom)]})()")
    pg.screenshot(path=out+'/split_775_globe.png')
    R['errors'] = errs[:5]
    res['775'] = R
    pg.context.close()
    # ---------- 740x360 landscape phone
    pg, errs = newpage(740,360)
    pg.goto(base+'/?flight=ss15&speed=10', wait_until='load'); pg.wait_for_timeout(6000)
    pg.screenshot(path=out+'/landscape_740_default.png')
    R = {'canvas_before': pg.evaluate("document.querySelector('#stage canvas').getBoundingClientRect().width")}
    pg.click('#btn-more'); pg.wait_for_timeout(500)
    pg.click('#more-grid [data-proxy="btn-proof"]'); pg.wait_for_timeout(4500)
    R['canvas_after'] = pg.evaluate("document.querySelector('#stage canvas').getBoundingClientRect().width")
    R['speed'] = speed(pg)
    R['metrics'] = pg.evaluate(RECTS)
    pg.screenshot(path=out+'/landscape_740.png')
    pg.click('#proof-swap'); pg.wait_for_timeout(1200)
    R['swap_metrics'] = pg.evaluate(RECTS)
    pg.screenshot(path=out+'/landscape_740_swapped.png')
    pg.click('#proof-exit-split'); pg.wait_for_timeout(1200)
    R['exit_w'] = pg.evaluate("document.querySelector('#stage canvas').getBoundingClientRect().width")
    R['errors'] = errs[:5]
    res['740'] = R
    pg.context.close()
    # ---------- 360
    pg, errs = newpage(360,595)
    pg.goto(base+'/?flight=ss15&speed=10', wait_until='load'); pg.wait_for_timeout(6000)
    pg.screenshot(path=out+'/mobile_360_default.png')
    R = {'canvas_before': pg.evaluate("document.querySelector('#stage canvas').getBoundingClientRect().height")}
    R['reset_btn_visible_mobile'] = pg.evaluate("(()=>{const b=document.getElementById('btn-reset-panels'); return !!b && b.offsetParent!==null})()")
    pg.click('#btn-more'); pg.wait_for_timeout(500)
    pg.screenshot(path=out+'/mobile_360_more.png')
    pg.click('#more-grid [data-proxy="btn-proof"]'); pg.wait_for_timeout(4500)
    R['canvas_after_h'] = pg.evaluate("document.querySelector('#stage canvas').getBoundingClientRect().height")
    R['speed'] = speed(pg)
    R['metrics'] = pg.evaluate(RECTS)
    pg.screenshot(path=out+'/mobile_360.png')
    pg.click('#proof-swap'); pg.wait_for_timeout(1200)
    R['swap_metrics'] = pg.evaluate(RECTS)
    pg.screenshot(path=out+'/mobile_360_swapped.png')
    pg.click('#proof-exit-split'); pg.wait_for_timeout(1200)
    R['exit_h'] = pg.evaluate("document.querySelector('#stage canvas').getBoundingClientRect().height")
    pg.screenshot(path=out+'/mobile_360_exit.png')
    R['errors'] = errs[:5]
    res['360'] = R
    b.close()
print(json.dumps(res, indent=1))
