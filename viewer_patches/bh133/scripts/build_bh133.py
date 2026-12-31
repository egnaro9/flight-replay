#!/usr/bin/env python3
import json, os, sys, shutil, math, datetime as dt, re, html, importlib.util, subprocess

S = '/workspace/bh133-work/stage_site/'
W = '/workspace/bh133-work/'
RUNS = '/workspace/flight-replay-archive/recovery_89/runs/'

# Base 5 verified flights
GCAT = {
    'f9-20250108-starlink-12-11': ('2025-004', '2025 Jan  8 1527:00', 'LC-39A, Kennedy'),
    'f9-20250312-spherex-punch': ('2025-047', '2025 Mar 12 0310:12', 'SLC-4E, Vandenberg'),
    'f9-20250822-starlink-17-6': ('2025-184', '2025 Aug 22 1704:49', 'SLC-4E, Vandenberg'),
    'f9-20250912-nusantara-lima': ('2025-205', '2025 Sep 12 0156', 'SLC-40, Cape Canaveral'),
    'f9-20250914-cygnus-crs-2-ng-23': ('2025-208', '2025 Sep 14 2211:49', 'SLC-40, Cape Canaveral'),
}

# Check if f9-20250110-nrol-153 or f9-20250110-starlink-12-12 already passed in queue
EXTRA_GCAT = {
    'f9-20250110-nrol-153': ('2025-005', '2025 Jan 10 0353', 'SLC-4E, Vandenberg'),
    'f9-20250110-starlink-12-12': ('2025-006', '2025 Jan 10 1911:20', 'SLC-40, Cape Canaveral'),
    'f9-20250113-starlink-12-4': ('2025-008', '2025 Jan 13 1647:09', 'SLC-40, Cape Canaveral'),
}
qst = json.load(open('/workspace/flight-replay-archive/recovery_89/f9_early2025_queue_status.json'))
for slug, ginfo in EXTRA_GCAT.items():
    r = qst.get('results', {}).get(slug, {})
    if r.get('status') == 'pass' and r.get('audit', {}).get('passed'):
        GCAT[slug] = ginfo
        print(f'Including newly passed queue flight: {slug}')

ADDED = sorted(GCAT.keys())
json.dump(ADDED, open(W + 'added.json', 'w'), indent=1)
print(f'Building batch v=20261229d with {len(ADDED)} flights:', ADDED)

man = {f['slug']: f for f in json.load(open('/workspace/flight-replay-archive/wave2_manifest.json'))['flights']}

def g_series(doc, vid):
    v = doc['vehicles'].get(vid)
    if not v: return {}
    return {int(round(t)): g for t, g in zip(v['t'], v.get('proper_g') or []) if t is not None}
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
def utc_title(title, iso):
    d = dt.date.fromisoformat(iso[:10])
    lbl = d.strftime('%b ') + str(d.day) + d.strftime(' %Y UTC')
    m = re.search(r'\([A-Z][a-z]{2}\s+\d{1,2}\s+\d{4}(?:\s+UTC)?\)', title)
    return title[:m.start()] + f'({lbl})' + title[m.end():] if m else title
def precision(iso):
    if iso.endswith(':00Z'):
        return 'minute', iso[:16].replace('T', ' ') + ' UTC'
    return 'second', iso[:19].replace('T', ' ') + ' UTC'
def add_uncertainty(d):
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

sys.path.insert(0, '/workspace/flight-replay-archive')
import generate_seo_pages as G
spec = importlib.util.spec_from_file_location('v', '/workspace/flight-replay-r3/viewer_patches/bh110/tools/video_t_s.py')
V = importlib.util.module_from_spec(spec); spec.loader.exec_module(V)

idx = json.load(open(S + 'data/index.json'))
sources = json.load(open(S + 'data/sources.json'))
existing = {e['name'] for e in idx}

def entry(s):
    dd = json.load(open(S + 'data/' + s + '.json')); mm = dd['meta']
    return {'name': s, 'title': mm['title'], 'family': mm['family'], 'file': s + '.json',
            'verification_status': 'not_fully_assessed', 'verification_label': 'Not Fully Assessed',
            'launch_utc': mm['launch_utc'], 'launch_utc_precision': mm['launch_utc_precision'], 'launch_utc_display': mm['launch_utc_display']}

for slug in ADDED:
    assert slug not in existing, f'duplicate {slug}'
    SRC = RUNS + slug + '/'
    d = json.load(open(SRC + 'telemetry.json'))
    m = d['meta']
    tag, gdate, sitename = GCAT[slug]
    m['launch_utc_source'] = 'GCAT %s (J. McDowell, planet4589.org/space/gcat: %s)' % (tag, gdate)
    m['gcat_tag'] = tag
    m['launch_utc'] = m.get('launch_utc') or man[slug]['launch_utc']
    m['title'] = utc_title(m['title'], m['launch_utc'])
    prec, disp = precision(m['launch_utc'])
    m['launch_utc_precision'] = prec
    m['launch_utc_display'] = disp
    m['site']['name'] = sitename
    m['provider'] = 'SpaceX'; m['vehicle'] = 'Falcon 9'
    add_uncertainty(d)
    open(S + 'data/' + slug + '.json', 'w', encoding='utf-8').write(json.dumps(d, separators=(',', ':'), ensure_ascii=False))
    shutil.copy2(SRC + 'insights.json', S + 'data/' + slug + '.insights.json')
    mm = man[slug]
    sources['flights'][slug] = {'video_id': mm['video_id'], 'channel': mm['source_channel'], 'video_title': mm['source_title'],
                                'official': mm['source_channel'] in ('Rocket Lab', 'SpaceX'), 'video_id_record': 'ingestion manifest'}
    tel = json.load(open(S + 'data/' + slug + '.json'))
    txt = G.build_telemetry_csv(tel)
    txt = V.add_column(txt, tel, None)
    os.makedirs(S + 'flights/' + slug, exist_ok=True)
    open(S + 'flights/' + slug + '/telemetry.csv', 'w', encoding='utf-8').write(txt)
    hdr = txt.splitlines()[0]
    assert hdr.endswith(',video_t_s'), f'CSV missing video_t_s last col for {slug}: {hdr}'
    pos = next(i for i, e in enumerate(idx) if e['family'] == 'falcon' and e.get('launch_utc'))
    j = pos
    while j < len(idx) and idx[j]['family'] == 'falcon' and (idx[j].get('launch_utc') or '') > m['launch_utc']:
        j += 1
    idx.insert(j, entry(slug))
    existing.add(slug)
    print(f'Staged {slug} ({sitename})')

json.dump(sources, open(S + 'data/sources.json', 'w'), indent=1, ensure_ascii=False)
open(S + 'data/sources.json', 'a').write('\n')
json.dump(idx, open(S + 'data/index.json', 'w'), separators=(',', ':'))
print('Total index.json:', len(idx))

# Family baseline + restore original ss16.json
fb_src = open('/workspace/flight-replay-r3/viewer_patches/bh131/scripts/family_baseline_stage.py').read()
fb_src = fb_src.replace('/workspace/bh131-work/stage_site', '/workspace/bh133-work/stage_site')
open(W + 'family_baseline_stage.py', 'w').write(fb_src)
subprocess.run(['/workspace/flight-replay/venv/bin/python3', W + 'family_baseline_stage.py'], check=True)
shutil.copy2(W + 'ss16.orig.json', S + 'data/ss16.json')
print('Family baseline complete and original ss16.json restored')

# Generate flight pages
sys.path.insert(0, '/workspace/bh128-work')
import page_tpl
page_tpl.S = S
for slug in ADDED:
    d = json.load(open(S + 'data/' + slug + '.json'))
    has_mq = any(e.get('key') == 'max_q' for e in d.get('events', []))
    if has_mq:
        page = page_tpl.build(slug, 'f9-20250528-starlink-10-32', withheld=False)
    else:
        page = page_tpl.build(slug, 'f9-20251014-amazon-leo', withheld=True)
    open(S + 'flights/' + slug + '/index.html', 'w', encoding='utf-8').write(page)
    print(f'Page ok ({slug}, has_mq={has_mq})')

# Run catalog.py
subprocess.run(['python3', W + 'catalog.py'], check=True)

# Bump v=20261229c -> v=20261229d
n_bumped = 0
for root, dirs, files in os.walk(S):
    for fn in files:
        if fn.endswith(('.html', '.js', '.css', '.json', '.txt', '.xml')):
            p = os.path.join(root, fn)
            txt = open(p, encoding='utf-8', errors='ignore').read()
            if 'v=20261229c' in txt:
                open(p, 'w', encoding='utf-8').write(txt.replace('v=20261229c', 'v=20261229d'))
                n_bumped += 1
print(f'Bumped v=20261229c -> v=20261229d in {n_bumped} files')
