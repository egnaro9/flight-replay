import sys, json
sys.path.insert(0,'/workspace/bh67-work')
from common import *
# usage: verify_feedback.py BASE OUTDIR [mock]   (mock = stub POST /api/feedback, for a local static server)
base = sys.argv[1]; out = sys.argv[2]; mock = len(sys.argv) > 3 and sys.argv[3] == 'mock'
import os; os.makedirs(out, exist_ok=True)
RECTS = """
() => {
  const r = (e) => { if (!e) return null; const b = e.getBoundingClientRect(); return {l:b.left,t:b.top,r:b.right,b:b.bottom,w:b.width,h:b.height}; };
  const vis = (e) => { if (!e) return false; const cs = getComputedStyle(e); return cs.display !== 'none' && cs.visibility !== 'hidden' && e.getBoundingClientRect().width > 2; };
  const form = document.querySelector('#proof-panel .fb-form');
  const stage = document.querySelector('#proof-panel .proof-stage');
  const panel = document.getElementById('proof-panel');
  const app = document.getElementById('app');
  const f = form && !form.hidden ? r(form) : null, s = stage ? r(stage) : null, pn = r(panel), ap = r(app);
  const ov = (a, b) => a && b && Math.min(a.r, b.r) - Math.max(a.l, b.l) > 1 && Math.min(a.b, b.b) - Math.max(a.t, b.t) > 1;
  const pcs = getComputedStyle(panel);
  return { form: f, stage: s, panel: pn, app: ap, formOverlapsStage: ov(f, s), formOverlapsApp: ov(f, ap), panelOverlapsApp: ov(pn, ap),
    formInsidePanel: f && pn ? (f.l >= pn.l - 1 && f.r <= pn.r + 1) : null, formVisible: vis(form),
    panelScrollH: panel.scrollHeight, panelClientH: panel.clientHeight };
}
"""
def run(p, w, h, tag, submit_live):
    b = launch(p)
    ctx = b.new_context(viewport={'width': w, 'height': h})
    pg = ctx.new_page()
    pg.set_default_timeout(60000)
    errs = []; csp = []; reqs = []; posts = []
    pg.on('response', lambda r: posts.append((r.status, r.headers.get('content-type', ''))) if ('/api/feedback' in r.url and r.request.method == 'POST') else None)
    pg.on('pageerror', lambda e: errs.append('PAGEERR ' + str(e)))
    def onc(m):
        t = m.text
        if 'Content Security Policy' in t or 'Refused to' in t: csp.append(t[:200])
        elif m.type == 'error' and 'youtube' not in t.lower() and 'ERR_' not in t and 'Failed to load resource' not in t: errs.append('CONSOLE ' + t[:200])
    pg.on('console', onc)
    pg.on('request', lambda r: reqs.append(r.method + ' ' + r.url) if '/api/feedback' in r.url else None)
    if mock:
        pg.route('**/api/feedback', lambda route: route.fulfill(status=201, content_type='application/json', body='{"ok":true,"id":1}'))
    R = {'tag': tag}
    pg.goto(base + '/?flight=ss15&speed=1', wait_until='load'); pg.wait_for_timeout(6000)
    pg.evaluate('window.__fr.proof.openSplit()'); pg.wait_for_timeout(4500)
    R['report_btn_visible'] = pg.evaluate("(()=>{const b=document.getElementById('proof-report'); return !!b && b.offsetParent!==null})()")
    pg.evaluate("window.__fr.pause && window.__fr.pause()")
    pg.evaluate("window.__fr.seek(210)"); pg.wait_for_timeout(1500)
    R['caption_t210'] = pg.evaluate("window.__fr.proof.autoCap()")
    R['caption_visible'] = pg.evaluate("(()=>{const c=document.getElementById('proof-autocap'); return !c.hidden && c.offsetParent!==null && c.scrollWidth<=c.clientWidth+1})()")
    R['cam_t210'] = pg.evaluate("window.__fr.getViewerState().camMode")
    pg.evaluate("window.__fr.seek(40)"); pg.wait_for_timeout(2500)
    R['caption_t40'] = pg.evaluate("window.__fr.proof.autoCap()")
    pg.evaluate("window.__fr.seek(210)"); pg.wait_for_timeout(1000)
    pg.screenshot(path=out + '/caption_' + tag + '.png')
    pg.click('#proof-report'); pg.wait_for_timeout(900)
    R['form_open'] = pg.evaluate("window.__fr.proof.feedback.state()")
    R['rects_open'] = pg.evaluate(RECTS)
    R['intent_text'] = pg.evaluate("document.querySelector('#proof-panel .fb-intent').textContent")
    R['pills'] = pg.evaluate("[...document.querySelectorAll('#proof-panel .fb-pill')].map(b=>b.textContent)")
    R['send_disabled_before_pick'] = pg.evaluate("document.querySelector('#proof-panel .fb-send').disabled")
    pg.click('#proof-panel .fb-pill[data-cat=staging]'); pg.wait_for_timeout(300)
    R['pick_on'] = pg.evaluate("[...document.querySelectorAll('#proof-panel .fb-pill.on')].map(b=>b.textContent)")
    R['send_disabled_after_pick'] = pg.evaluate("document.querySelector('#proof-panel .fb-send').disabled")
    # typing must not trigger viewer shortcuts
    cam0 = pg.evaluate("window.__fr.getViewerState().camMode")
    pg.click('#proof-panel .fb-note'); pg.keyboard.type('gvr x test BH71 booster looked slightly late')
    R['shortcuts_leaked'] = pg.evaluate("window.__fr.getViewerState().camMode") != cam0
    R['issue_href'] = pg.evaluate("document.querySelector('#proof-panel .fb-issue').href")[:160]
    R['ctx_line'] = pg.evaluate("document.querySelector('#proof-panel .fb-ctx').textContent")
    pg.evaluate("document.querySelector('#proof-panel .fb-form').scrollIntoView({block:'nearest'})"); pg.wait_for_timeout(500)
    pg.screenshot(path=out + '/feedback_' + tag + '.png')
    if submit_live:
        pg.click('#proof-panel .fb-send', no_wait_after=True)
        for _ in range(120):
            if pg.evaluate("document.querySelector('#proof-panel .fb-status').textContent.length > 0"): break
            pg.wait_for_timeout(500)
        R['post_status'] = posts[-1][0] if posts else None
        R['post_body'] = posts[-1][1] if posts else None
        pg.wait_for_timeout(600)
        R['confirm'] = pg.evaluate("document.querySelector('#proof-panel .fb-status').textContent")
        pg.screenshot(path=out + '/feedback_sent_' + tag + '.png')
    # end card
    pg.click('#proof-report'); pg.wait_for_timeout(300)
    R['form_closed_by_toggle'] = not pg.evaluate("window.__fr.proof.feedback.isOpen()")
    pg.evaluate('window.__fr.proof.close()'); pg.wait_for_timeout(1500)   # exit split
    pg.evaluate("(async()=>{const e=window.__fr.state().tEnd; window.__fr.seek(e-0.5); window.__fr.play(); await window.__fr.step(1); await window.__fr.step(1);})()"); pg.wait_for_timeout(3500)
    R['endcard_btn'] = pg.evaluate("(()=>{const b=document.querySelector('#endcard .ec-report'); return !!b && b.offsetParent!==null ? b.textContent : null})()")
    if R['endcard_btn']:
        pg.click('#endcard .ec-report'); pg.wait_for_timeout(800)
        R['endcard_form'] = pg.evaluate("(()=>{const f=document.querySelector('#endcard .fb-form'); const c=document.getElementById('endcard').getBoundingClientRect(); const fr=f.getBoundingClientRect(); const tl=document.getElementById('tl').getBoundingClientRect(); return {open:!f.hidden, ctx:f.querySelector('.fb-ctx').textContent, cardBottom:Math.round(c.bottom), cardTop:Math.round(c.top), vh:innerHeight, tlTop:Math.round(tl.top), formInCard: fr.left>=c.left-1 && fr.right<=c.right+1 && fr.bottom<=c.bottom+1}})()")
        pg.screenshot(path=out + '/endcard_' + tag + '.png')
        pg.click('#endcard .ec-close'); pg.wait_for_timeout(400)
        R['endcard_hidden_after_close'] = pg.evaluate("!document.getElementById('endcard').classList.contains('show')")
    R['errors'] = errs[:8]; R['csp_errors'] = csp[:5]; R['feedback_requests'] = reqs
    ctx.close(); b.close()
    return R
with sync_playwright() as p:
    for (w,h) in ((1280,800),(360,595)):
        print(json.dumps(run(p, w, h, str(w), True), indent=1), flush=True)
