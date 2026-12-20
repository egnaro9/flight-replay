import sys, json
from playwright.sync_api import sync_playwright
base = sys.argv[1]
errors = []
def rec(pg, label):
    st = pg.evaluate("() => { const p = window.__fr && window.__fr.proof; const s = p ? p.state() : null; return { url: location.pathname + location.search, open: s && s.open, split: s && s.split, flight: s && s.flight, cam: window.__fr.getViewerState ? window.__fr.getViewerState().camMode : null }; }")
    print(label, json.dumps(st), flush=True); return st
def ready(pg):
    for _ in range(120):
        if pg.evaluate("() => !!(window.__fr && window.__fr.proof && window.__fr.state && window.__fr.state().ready)"): break
        pg.wait_for_timeout(500)
    pg.wait_for_timeout(2500)
def click(pg, sel):
    pg.evaluate("(s) => document.querySelector(s).click()", sel)
with sync_playwright() as p:
    b = p.chromium.launch(executable_path='/usr/bin/google-chrome', args=['--use-gl=swiftshader','--enable-webgl','--ignore-gpu-blocklist','--no-sandbox'])
    pg = b.new_page(viewport={'width': 1440, 'height': 900})
    pg.set_default_timeout(10000)
    pg.on('console', lambda m: errors.append('console:' + m.text) if m.type == 'error' else None)
    pg.on('pageerror', lambda e: errors.append('pageerror:' + str(e)))
    pg.goto(base + '/', wait_until='load'); ready(pg)
    rec(pg, 'A0 default load')
    click(pg, '#btn-proof'); pg.wait_for_timeout(2500)
    rec(pg, 'A1 click PROOF')
    click(pg, '#cam-seg button[data-cam="onboard"]'); pg.wait_for_timeout(1200)
    rec(pg, 'A2 camera ONBOARD')
    pg.reload(wait_until='load'); ready(pg)
    rec(pg, 'A3 reload in Proof Mode')
    ex = pg.query_selector('#proof-exit-split')
    print('exit button found', bool(ex), ex.text_content() if ex else None, flush=True)
    click(pg, '#proof-exit-split' if ex else '#btn-proof'); pg.wait_for_timeout(1200)
    rec(pg, 'A4 exit Proof Mode')
    pg.reload(wait_until='load'); ready(pg)
    rec(pg, 'A5 reload after exit')
    for url, label in [('/?proof=1', 'B1 ?proof=1'), ('/?cam=onboard&proof=1', 'B2 ?cam=onboard&proof=1'),
                       ('/?flight=apollo11&proof=1', 'B3 ?flight=apollo11&proof=1 (no verify data)'),
                       ('/?split=1', 'B4 ?split=1 legacy'), ('/?proof=hud', 'B5 ?proof=hud floating'), ('/?proof=0', 'B6 ?proof=0')]:
        pg.goto(base + url, wait_until='load'); ready(pg)
        rec(pg, label)
    # switch flight while in Proof Mode
    pg.goto(base + '/?proof=1', wait_until='load'); ready(pg)
    pg.evaluate("() => { const s = document.getElementById('flight-select'); s.value = 'artemis1'; s.dispatchEvent(new Event('change', { bubbles: true })); }")
    pg.wait_for_timeout(4000)
    rec(pg, 'C1 flight switched to artemis1 while in Proof Mode')
    b.close()
print('ERRORS', len(errors), errors[:10], flush=True)
