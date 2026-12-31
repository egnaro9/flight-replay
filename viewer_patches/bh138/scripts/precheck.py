#!/usr/bin/env python3
import json, os, subprocess, time
from playwright.sync_api import sync_playwright

S = '/workspace/bh138-work/stage_site/'
added = json.load(open('/workspace/bh138-work/added.json'))
expected_idx = 301 + len(added)
expected_api = 299 + len(added)
expected_sm = 305 + len(added)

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
assert 'v=20261229i' in idx_html and 'v=20261229h' not in idx_html
assert os.path.getsize(S + 'data/ss16.json') == os.path.getsize('/workspace/bh138-work/ss16.orig.json')
for slug in added:
    hdr = open(S + f'flights/{slug}/telemetry.csv').readline().strip()
    assert hdr.endswith(',video_t_s'), f'{slug} csv hdr: {hdr}'
    assert os.path.exists(S + f'flights/{slug}/index.html'), f'{slug} page missing'
print(f'ALL STATIC INVARIANTS PASSED! index={len(idx)}, api={len(api["flights"])}, sitemap={sm.count("<loc>")}, v=20261229i')


# Additional provenance and CSV checks for every flight recovered today.
import csv, glob, re, collections
audit136 = set(added)
for _p in glob.glob('/workspace/flight-replay-r3/viewer_patches/bh*/added.json'):
    audit136.update(json.load(open(_p)))
_led = json.load(open('/workspace/flight-replay-archive/recovery_89/LEDGER.json'))
audit136.update(k for k,v in _led.items() if str(v.get('outcome','')).startswith('live'))
_sources=json.load(open(S+'data/sources.json'))['flights']
_api={a['id']:a for a in api['flights']}
for _s in sorted(audit136):
    _d=json.load(open(S+'data/'+_s+'.json')); _m=_d['meta']
    _src=_sources[_s]; _a=_api[_s]; _id=_src['video_id']
    _h=open(S+'flights/'+_s+'/index.html').read()
    assert _a['youtube_video_id']==_id and _a['source_channel']==_src['channel'], (_s,'api')
    assert _id in _h and _src['channel'] in _h, (_s,'page')
    if _m.get('source_url'): assert _id in _m['source_url'], (_s,'source_url')
    if _m.get('gcat_tag') is not None or _s in added or _s in json.load(open('/workspace/bh135-work/added.json')):
        assert re.fullmatch(r'\d{4}-[A-Z]?\d{3}',str(_m.get('gcat_tag',''))), (_s,'gcat',_m.get('gcat_tag'))
    _rows=list(csv.DictReader(open(S+'flights/'+_s+'/telemetry.csv')))
    assert _rows and list(_rows[0])[-1]=='video_t_s', (_s,'csv header')
    assert all(r['video_t_s']!='' for r in _rows), (_s,'blank video time')
    assert not any('unknown' in r['provenance'] for r in _rows), (_s,'unknown provenance')
    assert any(r['tainted']=='0' for r in _rows), (_s,'all tainted')
    _log='/workspace/flight-replay-archive/recovery_89/queue_logs/'+_s+'.log'
    if _s in added:
        assert os.path.exists(_log),(_s,'missing queue log')
        assert _id in open(_log,errors='ignore').read(),(_s,'queue source mismatch')
_c=list(csv.DictReader(open(S+'flights/f9-20250314-crew-10/telemetry.csv')))
assert all(float(r['video_t_s'])-float(r['t_s'])==14748 for r in _c)
import filecmp
assert filecmp.cmp(S+'data/ss16.json','/workspace/bh138-work/ss16.orig.json',shallow=False)
print(f'PROVENANCE CHECKS PASSED for {len(audit136)} flights')

# Browser check representative flights across all 3 recovery classes
test_flights = ["f9-20250104-thuraya-4-ngs", "f9-20250114-transporter-12", "f9-20250204-starlink-12-3", "f9-20250510-starlink-15-3", "f9-20250524-starlink-12-22", "f9-20250428-starlink-11-9"]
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
