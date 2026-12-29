#!/usr/bin/env python3
import json, os, subprocess, time
from playwright.sync_api import sync_playwright

S = '/workspace/bh134-work/stage_site/'
added = json.load(open('/workspace/bh134-work/added.json'))
expected_idx = 263 + len(added)
expected_api = 261 + len(added)
expected_sm = 267 + len(added)

idx = json.load(open(S + 'data/index.json'))
api = json.load(open(S + 'api/flights.json'))
sm = open(S + 'sitemap.xml').read()
idx_html = open(S + 'index.html').read()
assert len(idx) == expected_idx, f'index len {len(idx)} != {expected_idx}'
assert len(api['flights']) == expected_api, f'api len {len(api["flights"])} != {expected_api}'
assert sm.count('<loc>') == expected_sm, f'sitemap locs {sm.count("<loc>")} != {expected_sm}'
assert os.path.exists(S + '0b161ec8a737edbe715b715d3d2864c5.txt'), 'IndexNow missing'
assert 'createHotStageMaterial' in open(S + 'sim_vehicles.js').read() or 'createHotStageMaterial' in open(S + 'globe.js').read()
assert 'analysis-exit' in idx_html or 'analysis-exit' in open(S + 'app.js').read()
assert 'proof-webcast-audio' in idx_html or 'proof-webcast-audio' in open(S + 'proof.js').read()
assert 'wallops' in open(S + 'globe.js').read()
assert 'v=20261229e' in idx_html and 'v=20261229d' not in idx_html
assert os.path.getsize(S + 'data/ss16.json') == os.path.getsize('/workspace/bh134-work/ss16.orig.json')
for slug in added:
    hdr = open(S + f'flights/{slug}/telemetry.csv').readline().strip()
    assert hdr.endswith(',video_t_s'), f'{slug} csv hdr: {hdr}'
    assert os.path.exists(S + f'flights/{slug}/index.html'), f'{slug} page missing'
print(f'ALL STATIC INVARIANTS PASSED! index={len(idx)}, api={len(api["flights"])}, sitemap={sm.count("<loc>")}, v=20261229e')

# Browser check representative flights across all 3 recovery classes
test_flights = [
    'f9-20250110-starlink-12-12',
    'f9-20250130-spainsat-ng-i',
    'f9-20250625-axiom-4',
    'f9-20250924-imap-others',
    'f9-20251128-transporter-15',
    'rl-20261114-the-mountain-god-rises',
]
srv = subprocess.Popen(['python3', '-m', 'http.server', '8998', '--bind', '127.0.0.1', '-d', S], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
time.sleep(1.5)
try:
    JS = "() => { const b=document.querySelector('#btn-play'); return {clock: (document.querySelector('#clock')||{}).textContent?.trim(), cls: b && b.className}; }"
    with sync_playwright() as pw:
        b = pw.chromium.launch(executable_path='/usr/bin/google-chrome', args=['--use-gl=angle', '--use-angle=swiftshader', '--no-sandbox'])
        for f in test_flights:
            p = b.new_page(viewport={'width': 1280, 'height': 800})
            errs = []
            p.on('pageerror', lambda e: errs.append(str(e)[:180]))
            p.goto(f'http://127.0.0.1:8998/?flight={f}&cam=chase&speed=50', wait_until='domcontentloaded', timeout=60000)
            p.wait_for_timeout(4500)
            s0 = p.evaluate(JS)
            if s0['cls'] and 'playing' not in s0['cls'].split():
                p.evaluate("() => document.querySelector('#btn-play').click()")
            p.wait_for_timeout(3500)
            s1 = p.evaluate(JS)
            print(f'BROWSER {f}: start={s0} -> after={s1} errors={errs}')
            assert not errs, f'Page errors on {f}: {errs}'
            assert s0['clock'] != s1['clock'], f'{f} clock did not advance: {s0} -> {s1}'
            p.close()
        b.close()
finally:
    srv.terminate()
print('ALL PLAYWRIGHT CHECKS PASSED!')
