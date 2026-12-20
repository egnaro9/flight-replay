import sys, json
from playwright.sync_api import sync_playwright
base = sys.argv[1]
errors = []
JS = '''() => { const p = document.getElementById('proof-panel'); const c = document.getElementById('proof-controls-catch');
  const head = p.querySelector('.proof-head'), bar = p.querySelector('.proof-controls-bar');
  const pr = p.getBoundingClientRect(); const cx = pr.left + pr.width/2, cy = pr.top + pr.height/2;
  const hit = document.elementFromPoint(cx, cy);
  return { open: p.classList.contains('controls-open'), topBarOpacity: getComputedStyle(head).opacity, bottomBarOpacity: getComputedStyle(bar).opacity,
    catchPointerEvents: c ? getComputedStyle(c).pointerEvents : null, centerHit: hit ? hit.tagName + '#' + hit.id : null }; }'''
def s(pg, label, shot=None):
    pg.wait_for_timeout(700)
    print(label, json.dumps(pg.evaluate(JS)))
    if shot: pg.screenshot(path=shot)
with sync_playwright() as p:
    b = p.chromium.launch(executable_path='/usr/bin/google-chrome', args=['--use-gl=swiftshader','--enable-webgl','--ignore-gpu-blocklist','--no-sandbox'])
    pg = b.new_page(viewport={'width': 1440, 'height': 900})
    pg.on('console', lambda m: errors.append('console:' + m.text) if m.type == 'error' else None)
    pg.on('pageerror', lambda e: errors.append('pageerror:' + str(e)))
    pg.goto(base + '/?proof=1', wait_until='load')
    for _ in range(240):
        if pg.evaluate("() => !!(window.__fr && window.__fr.proof && window.__fr.proof.state().split)"): break
        pg.wait_for_timeout(500)
    pg.wait_for_timeout(4000)
    pr = pg.evaluate("() => { const r = document.getElementById('proof-panel').getBoundingClientRect(); return [r.left, r.top, r.width, r.height]; }")
    cx, cy = pr[0] + pr[2]/2, pr[1] + pr[3]/2
    out = pr[1] + pr[3] + 200   # over the 3D half
    pg.mouse.move(cx, out); pg.wait_for_timeout(3500)
    s(pg, 'H0 pointer outside video pane')
    pg.mouse.move(cx - 60, cy); pg.mouse.move(cx, cy, steps=6)
    s(pg, 'H1 mouse moved over center of video pane', 'hover_center_open.png')
    pg.wait_for_timeout(3500)
    s(pg, 'H2 idle about 4 s', 'hover_idle.png')
    pg.mouse.move(cx, pr[1] + pr[3] - 6, steps=6)
    s(pg, 'H3 hover bottom edge')
    pg.mouse.move(cx, out); pg.wait_for_timeout(3500)
    s(pg, 'H4 pointer left the panel')
    pg.mouse.move(cx, pr[1] + 6, steps=6)
    s(pg, 'H5 hover top edge')
    pg.mouse.move(cx, out); pg.wait_for_timeout(3500)
    # audio button
    pg.mouse.move(cx, cy); pg.wait_for_timeout(500)
    a = pg.evaluate('''() => { const b = document.getElementById('btn-audio'); const r = b.getBoundingClientRect(); const hit = document.elementFromPoint(r.left + r.width/2, r.top + r.height/2);
      return { display: getComputedStyle(b).display, w: Math.round(r.width), h: Math.round(r.height), text: b.textContent, hit: hit ? (hit.closest('#btn-audio') ? 'btn-audio' : (hit.id || hit.tagName)) : null, splitProof: document.getElementById('app').classList.contains('split-proof') }; }''')
    print('A0 audio button in split view', json.dumps(a))
    pg.screenshot(path='audio_split.png')
    pg.evaluate("() => document.getElementById('btn-audio').click()"); pg.wait_for_timeout(600)
    print('A1 audio after click', pg.evaluate("() => document.getElementById('btn-audio').textContent"))
    pg.evaluate("() => document.getElementById('btn-audio').click()"); pg.wait_for_timeout(600)
    print('A2 audio after second click', pg.evaluate("() => document.getElementById('btn-audio').textContent"))
    b.close()
print('ERRORS', len(errors), errors[:10])
