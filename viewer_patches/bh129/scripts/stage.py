#!/usr/bin/env python3
"""Stage Starlink 13-1 and passing Electron flights onto a copy of the live v=20261228a tree."""
import json, os, re, shutil, sys, math, subprocess, importlib.util, datetime as dt
sys.path.insert(0, '/workspace/bh128-work')
import page_tpl

S = '/workspace/bh129-work/stage_site/'
page_tpl.S = S
SL = 'f9-20250121-starlink-13-1'
SL_SRC = '/workspace/flight-replay-archive/falcon_fix_work/replacement_search/run2215/out_sl131/'
EL_RUNS = '/workspace/flight-replay-archive/wave2_runs/'
EL_INS = '/workspace/flight-replay-archive/falcon_fix_work/replacement_search/run2215/wave2_runs/'
audit = json.load(open('/workspace/flight-replay-r3/viewer_patches/bh129/audit_electron.json'))
electrons = [s for s, r in audit.items() if r.get('verdict') == 'pass']
print('electrons', electrons)
man = {f['slug']: f for f in json.load(open('/workspace/flight-replay-archive/wave2_manifest.json'))['flights']}

GCAT = {
 'rl-20250208-iot-4-you-and-me': ('2025-028', '2025 Feb 8 2043', 'LC1A'),
 'rl-20260626-ten-owl-of-ten': ('2026-146', '2026 Jun 26 1743', 'LC1B'),
 'rl-20260806-the-grain-goddess-provides': ('2026-180', '2026 Aug 6 0918', 'LC1A'),
 'rl-20260820-the-lightning-god-defends': ('2026-191', '2026 Aug 20 1304:45', 'LC1B'),
 'rl-20260902-owl-around-the-world': ('2026-201', '2026 Sep 2 1201', 'LC1B'),
 'rl-20260919-owl-by-the-dozen': ('2026-217', '2026 Sep 19 0322', 'LC1B'),
 'rl-20260926-owlright-owlright-owlright': ('2026-223', '2026 Sep 26 0039', 'LC1B'),
 'rl-20261102-the-sea-god-surveys': ('2026-247', '2026 Nov 2 1641', 'LC1A'),
}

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

def add_uncertainty(d, electron=False):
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
names = {e['name'] for e in idx}
sources = json.load(open(S + 'data/sources.json'))
added = []

# Starlink 13-1
assert SL not in names
d = json.load(open(SL_SRC + 'telemetry.json'))
m = d['meta']
iso = '2025-01-21T05:24:50Z'
m['launch_utc'] = iso
m['launch_utc_source'] = 'GCAT 2025-014 (J. McDowell, planet4589.org/space/gcat: 2025 Jan 21 0524:50)'
m['title'] = utc_title(m['title'], iso)
if isinstance(m.get('tool'), str):
    m['tool'] = m['tool'].replace('flightreplay 0.1.0', 'flightreplay 1.1.0')
prec, disp = precision(iso)
m['launch_utc_precision'] = prec
m['launch_utc_display'] = disp
m['source_url'] = 'https://www.youtube.com/watch?v=iqQAb3p3uec'
m['source_replacement'] = 'Replacement source: Space Launch Italia rebroadcast, https://www.youtube.com/watch?v=iqQAb3p3uec. The original ingest video o0gd0bDqbmk had no usable telemetry.'
add_uncertainty(d)
assert m['clock_offset_s'] == 503.0
open(S + 'data/' + SL + '.json', 'w', encoding='utf-8').write(json.dumps(d, separators=(',', ':'), ensure_ascii=False))
shutil.copy2(SL_SRC + 'insights.json', S + 'data/' + SL + '.insights.json')
sources['flights'][SL] = {'video_id': 'iqQAb3p3uec', 'channel': 'Space Launch Italia',
    'video_title': 'LANCIO FALCON 9 MISSIONE STARLINK GROUP 13-1 DEL 21 GENNAIO 2025',
    'official': False, 'video_id_record': 'replacement source, run2215'}
added.append(SL)

for slug in electrons:
    assert slug not in names
    d = json.load(open(EL_RUNS + slug + '/telemetry.json'))
    m = d['meta']
    assert m['family'] == 'electron' and list(d['vehicles']) == ['rocket']
    tag, gdate, pad = GCAT[slug]
    iso = m['launch_utc']
    assert iso == man[slug]['launch_utc'], (slug, iso, man[slug]['launch_utc'])
    m['launch_utc_source'] = 'GCAT %s (J. McDowell, planet4589.org/space/gcat: %s)' % (tag, gdate)
    m['gcat_tag'] = tag
    m['title'] = utc_title(m['title'], iso)
    prec, disp = precision(iso)
    m['launch_utc_precision'] = prec
    m['launch_utc_display'] = disp
    padname = {'LC1A': 'LC-1A', 'LC1B': 'LC-1B'}[pad]
    m['site']['name'] = padname + ', Mahia Peninsula, NZ'
    m['provider'] = 'Rocket Lab'
    m['vehicle'] = 'Electron'
    add_uncertainty(d, electron=True)
    open(S + 'data/' + slug + '.json', 'w', encoding='utf-8').write(json.dumps(d, separators=(',', ':'), ensure_ascii=False))
    shutil.copy2(EL_INS + slug + '/insights.json', S + 'data/' + slug + '.insights.json')
    mm = man[slug]
    sources['flights'][slug] = {'video_id': mm['video_id'], 'channel': mm['source_channel'], 'video_title': mm['source_title'],
                                'official': mm['source_channel'] == 'Rocket Lab', 'video_id_record': 'ingestion manifest'}
    added.append(slug)

json.dump(sources, open(S + 'data/sources.json', 'w'), indent=1, ensure_ascii=False)
with open(S + 'data/sources.json', 'a') as fh: fh.write('\n')

for slug in added:
    tel = json.load(open(S + 'data/' + slug + '.json'))
    txt = G.build_telemetry_csv(tel)
    txt = V.add_column(txt, tel, None)
    os.makedirs(S + 'flights/' + slug, exist_ok=True)
    open(S + 'flights/' + slug + '/telemetry.csv', 'w', encoding='utf-8').write(txt)
    print(slug, open(S + 'flights/' + slug + '/telemetry.csv').readline().strip(), open(S + 'flights/' + slug + '/telemetry.csv').read().splitlines()[1])

fb = open('/workspace/flight-replay-r3/scripts/family_baseline.py').read()
assert 'DATA = os.path.join(ROOT, "site", "data")' in fb
fb = fb.replace('DATA = os.path.join(ROOT, "site", "data")', 'DATA = ' + repr(S + 'data'))
open('/workspace/bh129-work/family_baseline_stage.py', 'w').write(fb)
r = subprocess.run([sys.executable, '/workspace/bh129-work/family_baseline_stage.py'], cwd='/workspace/flight-replay-r3', capture_output=True, text=True)
print('family_baseline rc', r.returncode, r.stdout[-400:], r.stderr[-400:])
json.dump(added, open('/workspace/bh129-work/added.json', 'w'), indent=1)
