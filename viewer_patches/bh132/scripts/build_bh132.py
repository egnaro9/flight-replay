#!/usr/bin/env python3
import json, os, sys, shutil, math, datetime as dt, re, html, importlib.util, subprocess

S = '/workspace/bh132-work/stage_site/'
W = '/workspace/bh132-work/'
RUNS = '/workspace/flight-replay-archive/recovery_89/runs/'

# 1. Patch globe.js for Wallops LC-2
gp = S + 'globe.js'
gs = open(gp, encoding='utf-8').read()
old_g = "if (s.lat > 31) return 'vandenberg';"
new_g = "if (s.lat > 35 && s.lon > -85 && s.lon < -70) return 'wallops';\n      if (s.lat > 31) return 'vandenberg';"
if 'wallops' not in gs:
    assert old_g in gs, 'globe.js target line missing'
    open(gp, 'w', encoding='utf-8').write(gs.replace(old_g, new_g, 1))
    print('Patched globe.js for wallops')

# 2. Define the 15 verified flights & their GCAT matches
GCAT = {
    'rl-20250626-get-the-hawk-outta-here': ('2025-138', '2025 Jun 26 1728', 'LC-1A, Mahia Peninsula, NZ'),
    'rl-20250628-symphony-in-the-stars': ('2025-140', '2025 Jun 28 0708', 'LC-1B, Mahia Peninsula, NZ'),
    'rl-20251105-the-nation-god-navigates': ('2025-252', '2025 Nov  5 1951', 'LC-1B, Mahia Peninsula, NZ'),
    'rl-20251120-follow-my-speed': ('2025-267', '2025 Nov 20 1243', 'LC-1A, Mahia Peninsula, NZ'),
    'rl-20251214-raise-and-shine': ('2025-297', '2025 Dec 14 0309', 'LC-1B, Mahia Peninsula, NZ'),
    'rl-20251218-don-t-be-such-a-square': ('2025-305', '2025 Dec 18 0503:00', 'LC-2, Wallops Island, VA'),
    'rl-20260122-the-cosmos-will-see-you-now': ('2026-015', '2026 Jan 22 1052', 'LC-1A, Mahia Peninsula, NZ'),
    'rl-20260130-bridging-the-swarm': ('2026-019', '2026 Jan 30 0121:59', 'LC-1A, Mahia Peninsula, NZ'),
    'rl-20260305-insight-at-speed-is-a-friend-indeed': ('2026-043', '2026 Mar  5 2353', 'LC-1A, Mahia Peninsula, NZ'),
    'rl-20260423-kakushin-rising': ('2026-088', '2026 Apr 23 0309', 'LC-1A, Mahia Peninsula, NZ'),
    'rl-20260522-viva-la-strix': ('2026-112', '2026 May 22 0933', 'LC-1B, Mahia Peninsula, NZ'),
    'rl-20261023-we-re-not-hawking-around': ('2026-239', '2026 Oct 23 0711', 'LC-1A, Mahia Peninsula, NZ'),
    'f9-20250801-crew-11': ('2025-166', '2025 Aug  1 1543:42', 'LC-39A, Kennedy'),
    'f9-20250824-dragon-crs-2-spx-33': ('2025-186', '2025 Aug 24 0645:36', 'SLC-40, Cape Canaveral'),
    'f9-20251117-sentinel-6b': ('2025-264', '2025 Nov 17 0521:32', 'SLC-4E, Vandenberg'),
}
ADDED = list(GCAT.keys())
json.dump(ADDED, open(W + 'added.json', 'w'), indent=1)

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
    m['launch_utc'] = m.get('launch_utc') or man[slug]['launch_utc']; m['title'] = utc_title(m['title'], m['launch_utc'])
    prec, disp = precision(m['launch_utc'])
    m['launch_utc_precision'] = prec
    m['launch_utc_display'] = disp
    m['site']['name'] = sitename
    if slug.startswith('rl-'):
        m['provider'] = 'Rocket Lab'; m['vehicle'] = 'Electron'
    else:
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
    # Insert into index.json sorted by family & launch_utc desc
    fam = m['family']
    if fam == 'electron':
        pos = next(i for i, e in enumerate(idx) if e['name'] == 'rl_electron_n101')
        j = pos + 1
        while j < len(idx) and idx[j]['family'] == 'electron' and idx[j]['launch_utc'] > m['launch_utc']:
            j += 1
        idx.insert(j, entry(slug))
    else:
        # Find first falcon entry
        pos = next(i for i, e in enumerate(idx) if e['family'] == 'falcon' and e.get('launch_utc'))
        j = pos
        while j < len(idx) and idx[j]['family'] == 'falcon' and (idx[j].get('launch_utc') or '') > m['launch_utc']:
            j += 1
        idx.insert(j, entry(slug))
    existing.add(slug)
    print(f'Staged {slug} ({fam}, {sitename})')

json.dump(sources, open(S + 'data/sources.json', 'w'), indent=1, ensure_ascii=False)
open(S + 'data/sources.json', 'a').write('\n')
json.dump(idx, open(S + 'data/index.json', 'w'), separators=(',', ':'))
print('Total index.json:', len(idx))