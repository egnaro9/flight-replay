import json, urllib.request, urllib.error, time

BASE = 'https://flightreplay.org'
added = json.load(open('/workspace/bh132-work/added.json'))

def get(path):
    req = urllib.request.Request(BASE + path, headers={'Cache-Control': 'no-cache', 'User-Agent': 'curl/8.5.0'})
    with urllib.request.urlopen(req, timeout=20) as r:
        return r.status, r.read().decode('utf-8', errors='replace')

time.sleep(5)
st, hp = get('/')
print('GET /:', st, 'has v=20261229c:', 'v=20261229c' in hp, 'has 257 Flights:', '257 Flights' in hp)
assert st == 200 and 'v=20261229c' in hp, 'Live homepage not serving v=20261229c yet!'

st_in, txt_in = get('/0b161ec8a737edbe715b715d3d2864c5.txt')
print('IndexNow:', st_in, repr(txt_in.strip()))
assert st_in == 200

st_idx, idx_s = get('/data/index.json')
idx = json.loads(idx_s)
st_api, api_s = get('/api/flights.json')
api = json.loads(api_s)
print('index.json:', len(idx), 'api/flights.json:', len(api['flights']))
assert len(idx) == 257 and len(api['flights']) == 255

# Check preserved features live
_, appjs = get('/app.js?v=20261229c')
_, globejs = get('/globe.js?v=20261229c')
_, simjs = get('/sim_vehicles.js?v=20261229c')
_, proofjs = get('/proof.js?v=20261229c')
has_hot = 'createHotStageMaterial' in simjs or 'createHotStageMaterial' in globejs
has_ana = 'analysis-exit' in hp or 'analysis-exit' in appjs
has_aud = 'proof-webcast-audio' in hp or 'proof-webcast-audio' in proofjs
has_wal = 'wallops' in globejs
print(f'Preserved live: hotStage={has_hot}, analysisExit={has_ana}, proofAudio={has_aud}, wallops={has_wal}')
assert has_hot and has_ana and has_aud and has_wal

# Check all 15 new flights live (page, JSON, CSV + video_t_s last col)
for slug in added:
    s1, _ = get(f'/flights/{slug}/')
    s2, _ = get(f'/data/{slug}.json')
    s3, csv_txt = get(f'/flights/{slug}/telemetry.csv')
    hdr = csv_txt.splitlines()[0].strip()
    assert s1 == 200 and s2 == 200 and s3 == 200 and hdr.endswith(',video_t_s'), f'Failed live check for {slug}'
print(f'ALL {len(added)} NEW FLIGHTS VERIFIED LIVE (200 HTML, 200 JSON, 200 CSV with video_t_s last)!')