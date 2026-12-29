import json, os, re, subprocess, time
from playwright.sync_api import sync_playwright

S = '/workspace/bh132-work/stage_site/'
added = json.load(open('/workspace/bh132-work/added.json'))

# 1. Static invariants
idx = json.load(open(S + 'data/index.json'))
api = json.load(open(S + 'api/flights.json'))
sm = open(S + 'sitemap.xml').read()
idx_html = open(S + 'index.html').read()
cat_html = open(S + 'flights/index.html').read()
assert len(idx) == 257, f'index len {len(idx)}'
assert len(api['flights']) == 255, f'api len {len(api["flights"])}'
assert sm.count('<loc>') == 261, f'sitemap locs {sm.count("<loc>")}'
assert os.path.exists(S + '0b161ec8a737edbe715b715d3d2864c5.txt'), 'IndexNow missing'
assert 'createHotStageMaterial' in open(S + 'sim_vehicles.js').read() or 'createHotStageMaterial' in open(S + 'globe.js').read(), 'createHotStageMaterial missing'
assert 'analysis-exit' in idx_html or 'analysis-exit' in open(S + 'app.js').read(), 'analysis-exit missing'
assert 'proof-webcast-audio' in idx_html or 'proof-webcast-audio' in open(S + 'proof.js').read(), 'proof-webcast-audio missing'
assert 'v=20261229c' in idx_html and 'v=20261229b' not in idx_html, 'version tag mismatch'
assert os.path.getsize(S + 'data/ss16.json') == os.path.getsize('/workspace/bh132-work/ss16.orig.json'), 'ss16 size changed'
for slug in added:
    hdr = open(S + f'flights/{slug}/telemetry.csv').readline().strip()
    assert hdr.endswith(',video_t_s'), f'{slug} csv hdr: {hdr}'
    assert os.path.exists(S + f'flights/{slug}/index.html'), f'{slug} page missing'
print('ALL STATIC INVARIANTS PASSED! index=257, api=255, sitemap=261, v=20261229c')

# 2. Local Playwright browser check on 5 representative recovered flights
srv = subprocess.Popen(['python3', '-m', 'http.server', '8996', '--bind', '127.0.0.1', '-d', S], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
time.sleep(1.5)
try:
    test_flights = ['rl-20251218-don-t-be-such-a-square', 'rl-20260130-bridging-the-swarm', 'rl-20260522-viva-la-strix', 'f9-20250801-crew-11', 'f9-20251117-sentinel-6b']
    JS = "() => { const b=document.querySelector('#btn-play'); return {clock: (document.querySelector('#clock')||{}).textContent?.trim(), cls: b && b.className}; }"
    with sync_playwright() as pw:
        b = pw.chromium.launch(executable_path='/usr/bin/google-chrome', args=['--use-gl=angle', '--use-angle=swiftshader', '--no-sandbox'])
        for f in test_flights:
            p = b.new_page(viewport={'width': 1280, 'height': 800}); errs = []
            p.on('pageerror', lambda e: errs.append(str(e)[:180]))
            p.goto(f'http://127.0.0.1:8996/?flight={f}&cam=chase&speed=50', wait_until='domcontentloaded', timeout=60000)
            p.wait_for_timeout(5000)
            s0 = p.evaluate(JS)
            if s0['cls'] and 'playing' not in s0['cls'].split():
                p.evaluate("() => document.querySelector('#btn-play').click()")
            p.wait_for_timeout(4000)
            s1 = p.evaluate(JS)
            print(f'BROWSER {f}: start={s0} -> after4s={s1} errors={errs}')
            assert not errs, f'Page errors on {f}: {errs}'
            p.close()
        b.close()
finally:
    srv.terminate()