#!/usr/bin/env python3
"""BH-128 staging: same conversion the 57 live Wave 2 flights received.
Copies passing snapshot candidates from wave2_runs into a working copy of the live site,
applies launch_utc (GCAT, bh99 matcher), UTC title, tool 1.1.0, event uncertainty (T-12/F-45),
index entry fields, sources.json, CSV (generate_seo_pages + bh110 video_t_s), report page,
then family baseline (scripts/family_baseline.py) and regen_site.py."""
import json, os, re, shutil, sys, math, subprocess, importlib.util, datetime as dt
sys.path.insert(0, '/workspace/bh128-work')
import gcat_match as gm
import page_tpl

H = '/workspace/flight-replay-r3/viewer_patches/bh128'
B = '/workspace/flight-replay-archive/wave2_runs/'
W = '/workspace/bh128-work/stage_site'
BASE = '/workspace/bh128-work/live_base/site'
if os.path.exists(W): shutil.rmtree(W)
shutil.copytree(BASE, W)
S = W + '/'
page_tpl.S = S

snap = json.load(open(H + '/snapshot_clean.json'))
audit = json.load(open(H + '/audit_strict.json'))
matches = json.load(open(H + '/matches.json'))
# Dragon CRS-2 SpX-32: bh99 matcher left it unmatched because GCAT names it "Dragon CRS-32".
# GCAT 2025-080, 2025 Apr 21 0815:45, KSC LC39A, is the only Falcon 9 launch from KSC within 36 h.
matches['f9-20250421-dragon-crs-2-spx-32'] = {'tag': '2025-080', 'iso': '2025-04-21T08:15:45Z', 'date': '2025 Apr 21 0815:45', 'flight': 'Dragon CRS-32', 'mission': 'Dragon C209.5'}
json.dump(matches, open(H + '/matches.json', 'w'), indent=1)
man = {f['slug']: f for f in json.load(open('/workspace/flight-replay-archive/wave2_manifest.json'))['flights']}

passed = sorted([s for s in snap['candidates'] if s in audit and audit[s]['status'] == 'clean' and not audit[s]['fail']], reverse=True)
held = {}
for s in list(passed):
    if s not in matches:
        held[s] = 'no unique GCAT launch_utc match'; passed.remove(s)
print('passing strict', len(passed) + len(held), 'with launch_utc', len(passed))

def half_up(x, d=0):
    f = 10 ** d
    return math.copysign(math.floor(abs(x) * f + 0.5) / f, x)

def g_series(doc, vid):
    v = doc['vehicles'].get(vid)
    if not v: return {}
    return {int(round(t)): g for t, g in zip(v['t'], v.get('proper_g') or [])}

def cutoff(doc, ev):
    if ev.get('bound'): return None
    lo = 0.6 if ev['key'] == 'meco' else 0.25
    g = g_series(doc, ev['vehicle']); t = int(round(ev['t']))
    for k in range(t, t + 60):
        if k not in g or g[k] is None: return None
        if g[k] < lo: return max(1, k - t)
    return None

def maxq_u(ev):
    w = ev.get('window')
    if not w: return 1
    t = ev['t']
    return max(1, int(math.ceil(max(t - w[0], w[1] - t))))

MON = {m: i + 1 for i, m in enumerate('Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec'.split())}
def utc_title(title, iso):
    d = dt.date.fromisoformat(iso[:10])
    lbl = d.strftime('%b ') + str(d.day) + d.strftime(' %Y UTC')
    m = re.search(r'\([A-Z][a-z]{2}\s+\d{1,2}\s+\d{4}(?:\s+UTC)?\)', title)
    return title[:m.start()] + f'({lbl})' + title[m.end():] if m else title

def precision(iso):
    if iso.endswith(':00Z'):
        return 'minute', iso[:16].replace('T', ' ') + ' UTC'
    return 'second', iso[:19].replace('T', ' ') + ' UTC'

sys.path.insert(0, '/workspace/flight-replay-archive')
import generate_seo_pages as G
spec = importlib.util.spec_from_file_location('v', '/workspace/flight-replay-r3/viewer_patches/bh110/tools/video_t_s.py')
V = importlib.util.module_from_spec(spec); spec.loader.exec_module(V)
from pathlib import Path

idx = json.load(open(S + 'data/index.json'))
assert idx[0]['name'] == 'ss16'
names = {e['name'] for e in idx}
sources = json.load(open(S + 'data/sources.json'))
add = []
for slug in passed:
    assert slug in snap['candidates'] and slug in snap['clean'], slug
    assert slug not in names
    raw = open(B + slug + '/telemetry.json', encoding='utf-8').read()
    d = json.loads(raw)
    m = d['meta']
    g = matches[slug]
    iso = g['iso']
    m['launch_utc'] = iso
    m['launch_utc_source'] = 'GCAT %s (J. McDowell, planet4589.org/space/gcat: %s)' % (g['tag'], re.sub(r'\s+', ' ', g['date']))
    m['title'] = utc_title(m['title'], iso)
    if isinstance(m.get('tool'), str):
        m['tool'] = m['tool'].replace('flightreplay 0.1.0', 'flightreplay 1.1.0')
    prec, disp = precision(iso)
    m['launch_utc_precision'] = prec
    m['launch_utc_display'] = disp
    for ev in d.get('events', []):
        k = ev['key']
        if k in ('liftoff', 'apogee'):
            ev['time_uncertainty_s'] = 1; ev['time_uncertainty_basis'] = '1 Hz overlay sampling'
        elif k == 'max_q':
            ev['time_uncertainty_s'] = maxq_u(ev)
            ev['time_uncertainty_basis'] = "largest distance from the window midpoint to an edge of this flight's >=99 percent peak window, at least 1 s"
        elif k in ('meco', 'seco'):
            u = cutoff(d, ev)
            if u is not None:
                ev['time_uncertainty_s'] = u
                ev['time_uncertainty_basis'] = 'seconds from this time until derived proper g falls below the cutoff threshold'
            elif ev.get('bound'):
                ev['time_uncertainty_s'] = None
                ev['time_uncertainty_basis'] = 'lower bound: the cutoff is at or after this time'
    open(S + 'data/' + slug + '.json', 'w', encoding='utf-8').write(json.dumps(d, separators=(',', ':'), ensure_ascii=False))
    shutil.copy2(B + slug + '/insights.json', S + 'data/' + slug + '.insights.json')
    mm = man[slug]
    sources['flights'][slug] = {'video_id': mm['video_id'], 'channel': mm['source_channel'], 'video_title': mm['source_title'],
                                'official': mm['source_channel'] in ('SpaceX',), 'video_id_record': 'ingestion manifest'}
    e = {'name': slug, 'title': m['title'], 'family': m['family'], 'file': slug + '.json'}
    idx.append(e); add.append(e)
json.dump(idx, open(S + 'data/index.json', 'w'), separators=(',', ':'))
json.dump(sources, open(S + 'data/sources.json', 'w'), indent=1, ensure_ascii=False)
with open(S + 'data/sources.json', 'a') as fh: fh.write('\n')

# CSV
for e in add:
    slug = e['name']
    tel = json.load(open(S + 'data/' + slug + '.json'))
    txt = G.build_telemetry_csv(tel)
    txt = V.add_column(txt, tel, None)
    os.makedirs(S + 'flights/' + slug, exist_ok=True)
    open(S + 'flights/' + slug + '/telemetry.csv', 'w', encoding='utf-8').write(txt)

# family baseline over the enlarged catalog
fb = open('/workspace/flight-replay-r3/scripts/family_baseline.py').read()
assert 'DATA = os.path.join(ROOT, "site", "data")' in fb
fb = fb.replace('DATA = os.path.join(ROOT, "site", "data")', 'DATA = ' + repr(S + 'data'))
open('/workspace/bh128-work/family_baseline_stage.py', 'w').write(fb)
r = subprocess.run([sys.executable, '/workspace/bh128-work/family_baseline_stage.py'], cwd='/workspace/flight-replay-r3', capture_output=True, text=True)
print('family_baseline rc', r.returncode, r.stdout[-300:], r.stderr[-500:])
