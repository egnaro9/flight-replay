#!/usr/bin/env python3
import json, os, sys, shutil, math, datetime as dt, re, html, importlib.util, subprocess

S = '/workspace/bh141-work/stage_site/'
W = '/workspace/bh141-work/'
RUNS = '/workspace/bh141-work/runs_snapshot/'

GCAT = json.load(open(W + 'gcat.json'))
GCAT = {k: v for k, v in GCAT.items() if k not in {e['name'] for e in json.load(open(S + 'data/index.json'))}}
ADDED = sorted(GCAT.keys())
json.dump(ADDED, open(W + 'added.json', 'w'), indent=1)
print(f'Building batch v=20261229l with {len(ADDED)} flights')

man = {f['slug']: f for f in json.load(open('/workspace/flight-replay-archive/wave2_manifest.json'))['flights']}
SOURCE_OVERRIDES = {'f9-20250331-starlink-6-80': {'video_id': '6Nn3URsMmrY', 'channel': 'Space Replay', 'video_title': 'SpaceX - Starlink 6-80 - Falcon 9 Launch (LIVE ISSUE)', 'official': False, 'video_id_record': 'recovery_89/wait_and_queue_after_1184298.py'}, 'f9-20250407-starlink-11-11': {'video_id': 's7G33nqIVSM', 'channel': 'The Space Devs', 'video_title': 'SpaceX Starlink Group 11-11', 'official': False, 'video_id_record': 'recovery_89/bh141_tsd_status.json'}, 'bo_newglenn_ng1': {'video_id': 'KXysNxbGdCg', 'channel': 'Blue Origin', 'video_title': 'Replay: New Glenn Mission NG-1 Webcast', 'official': True, 'video_id_record': 'ingestion manifest'}}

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
    tag, gdate, sitename = GCAT[slug]['tag'], GCAT[slug]['gdate'], GCAT[slug]['site']
    m['launch_utc_source'] = 'GCAT %s (J. McDowell, planet4589.org/space/gcat: %s)' % (tag, gdate)
    m['gcat_tag'] = tag
    # Launch time comes from the GCAT entry, not the manifest (Fram2 manifest has 01:46:50Z, GCAT gives minute 0146).
    m['launch_utc'] = GCAT[slug]['launch_utc']
    m['title'] = utc_title(m['title'], m['launch_utc'])
    prec, disp = precision(m['launch_utc'])
    # Site convention: a launch time ending in :00 is shown with minute precision.
    m['launch_utc_precision'] = prec
    m['launch_utc_display'] = disp
    m['site']['name'] = sitename
    if slug.startswith('bo_newglenn_'):
        m['provider'] = 'Blue Origin'; m['vehicle'] = 'New Glenn'
        ng2 = json.load(open(S + 'data/bo_newglenn_ng2.json'))
        import copy
        d['anomalies'] = copy.deepcopy(ng2['anomalies'])
    elif slug.startswith('rl-'):
        m['provider'] = 'Rocket Lab'; m['vehicle'] = 'Electron'
    else:
        m['provider'] = 'SpaceX'; m['vehicle'] = 'Falcon 9'
    if slug in SOURCE_OVERRIDES:
        m['source_url'] = 'https://www.youtube.com/watch?v=' + SOURCE_OVERRIDES[slug]['video_id']
    else:
        m['source_url'] = 'https://www.youtube.com/watch?v=' + man[slug]['video_id']
    add_uncertainty(d)
    open(S + 'data/' + slug + '.json', 'w', encoding='utf-8').write(json.dumps(d, separators=(',', ':'), ensure_ascii=False))
    shutil.copy2(SRC + 'insights.json', S + 'data/' + slug + '.insights.json')
    if slug == 'f9-20250401-fram2':
        import numpy as np
        sys.path.insert(0, '/workspace/flight-replay')
        from flightreplay.physics import ground_track
        p = S + 'data/' + slug + '.json'
        dd = json.load(open(p))
        dd['meta']['azimuth_deg'] = 180.0
        dd['meta']['azimuth_note'] = 'Due south: Fram2 was the first crewed polar launch from Florida, heading directly south from LC-39A (collectSPACE, Mar 31 2025). Manifest value 50.0 was the generic northeast Cape assumption.'
        lat0, lon0 = dd['meta']['site']['lat'], dd['meta']['site']['lon']
        for vn, v in dd['vehicles'].items():
            dr = [x if x is not None else np.nan for x in v['downrange_km']]
            la, lo = ground_track(dr, lat0, lon0, 180.0)
            v['lat'] = [None if (x is None or not np.isfinite(a)) else round(float(a), 5) for x, a in zip(v['downrange_km'], la)]
            v['lon'] = [None if (x is None or not np.isfinite(o)) else round(float(o), 5) for x, o in zip(v['downrange_km'], lo)]
        open(p, 'w', encoding='utf-8').write(json.dumps(dd, separators=(',', ':'), ensure_ascii=False))
        print('Fram2 azimuth set to 180 and ground track recomputed')
    if slug in SOURCE_OVERRIDES:
        sources['flights'][slug] = SOURCE_OVERRIDES[slug]
    else:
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
    fam = m['family']
    if fam == 'newglenn':
        pos = next(i for i, e in enumerate(idx) if e['family'] == 'newglenn')
        j = pos
        while j < len(idx) and idx[j]['family'] == 'newglenn' and (idx[j].get('launch_utc') or '') > m['launch_utc']:
            j += 1
        idx.insert(j, entry(slug))
        existing.add(slug)
        print(f'Staged {slug} ({fam}, {sitename})')
        continue
    if fam == 'electron':
        pos = next(i for i, e in enumerate(idx) if e['name'] == 'rl_electron_n101')
        j = pos + 1
        while j < len(idx) and idx[j]['family'] == 'electron' and idx[j]['launch_utc'] > m['launch_utc']:
            j += 1
        idx.insert(j, entry(slug))
    else:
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

# Family baseline + restore original ss16.json
fb_src = open('/workspace/bh138-work/family_baseline_stage.py').read()
fb_src = fb_src.replace('/workspace/bh138-work/stage_site', '/workspace/bh141-work/stage_site')
open(W + 'family_baseline_stage.py', 'w').write(fb_src)
subprocess.run(['/workspace/flight-replay/venv/bin/python3', W + 'family_baseline_stage.py'], check=True)
shutil.copy2(W + 'ss16.orig.json', S + 'data/ss16.json')
print('Family baseline complete and original ss16.json restored')

# Generate flight pages (Electron via bh132 logic, Falcon 9 via bh128 page_tpl)
sys.path.insert(0, '/workspace/bh128-work')
import page_tpl
page_tpl.S = S
def hu(x, d=0):
    f = 10**d
    return math.copysign(math.floor(abs(x)*f+0.5)/f, x)
def clock(t):
    t = int(round(t)); return 'T+%02d:%02d:%02d' % (t//3600, (t%3600)//60, t%60)
def esc(s): return html.escape(str(s), quote=False)
def ev(d, k): return next((e for e in d['events'] if e['key'] == k), None)
DET = page_tpl.DET; DER = page_tpl.DER

for slug in ADDED:
    if slug.startswith('rl-'):
        d = json.load(open(S + 'data/' + slug + '.json')); m = d['meta']
        tpl = open(S + 'flights/rl_electron_n101/index.html', encoding='utf-8').read()
        td = json.load(open(S + 'data/rl_electron_n101.json'))['meta']
        page = tpl.replace('rl_electron_n101', slug)
        page = page.replace(esc(td['title']), esc(m['title'])).replace(td['title'], m['title'])
        page = page.replace('<span class="badge tag-exact">Source-Proofed (17/18)</span>', '')
        mq = ev(d, 'max_q'); meco = ev(d, 'meco'); seco = ev(d, 'seco'); apo = ev(d, 'apogee')
        desc = '%s webcast-read launch telemetry from public webcast overlays. Max Q %d kPa. Replay in 3D globe or chase mode.' % (esc(m['title']), int(hu(hu(mq['value'], 1))))
        page = re.sub(r'(<meta name="description" content=")[^"]*(")', lambda x: x.group(1)+desc+x.group(2), page)
        page = re.sub(r'(<meta property="og:description" content=")[^"]*(")', lambda x: x.group(1)+desc+x.group(2), page)
        page = re.sub(r'(\n  "description": ")[^"]*(")', lambda x: x.group(1)+desc+x.group(2), page)
        disp = m['launch_utc_display'] + (' (minute precision)' if m.get('launch_utc_precision') == 'minute' else '')
        page = re.sub(r'Launch UTC: [^|]*\|', 'Launch UTC: %s |' % esc(disp), page)
        page = page.replace(esc(td['site']['name']), esc(m['site']['name']))
        ts = [t for v in d['vehicles'].values() for t in v['t'] if t is not None]
        alt = max(x for v in d['vehicles'].values() for x in v['alt_km'] if x is not None)
        spd = max(x for v in d['vehicles'].values() for x in v['speed_kmh'] if x is not None)
        page = re.sub(r'T\+00:00:00 to T\+\d{2}:\d{2}:\d{2} \(\d+ s\)', 'T+00:00:00 to %s (%d s)' % (clock(max(ts)), int(round(max(ts)))), page)
        page = re.sub(r'(<div class="lbl">Duration</div><div class="val">)[^<]*(</div>)', lambda x: x.group(1)+'%d s'%int(round(max(ts)))+x.group(2), page)
        page = re.sub(r'(<div class="lbl">Peak Altitude</div><div class="val">)[^<]*(</div>)', lambda x: x.group(1)+'%.1f km'%hu(alt,1)+x.group(2), page)
        page = re.sub(r'(<div class="lbl">Peak Speed</div><div class="val">)[^<]*(</div>)', lambda x: x.group(1)+'%s km/h'%'{:,}'.format(int(hu(spd)))+x.group(2), page)
        page = re.sub(r'(<div class="lbl">Max Q</div><div class="val">)[^<]*(</div>)', lambda x: x.group(1)+'%.1f kPa'%hu(mq['value'],1)+x.group(2), page)
        rows = []
        rows.append('<tr><td>Liftoff</td><td>%s</td><td>--</td><td>%s</td></tr>' % (clock(0), DET))
        if mq: rows.append('<tr><td>Max Q</td><td>%s</td><td>%.1f kPa</td><td>%s</td></tr>' % (clock(mq['t']), hu(mq['value'], 1), DER))
        if meco: rows.append('<tr><td>MECO</td><td>%s</td><td>%s km/h</td><td>%s</td></tr>' % (clock(meco['t']), '{:,}'.format(int(hu(meco['value']))), DET))
        if seco: rows.append('<tr><td>SECO</td><td>%s</td><td>%s km/h</td><td>%s</td></tr>' % (clock(seco['t']), '{:,}'.format(int(hu(seco['value']))), DET))
        if apo: rows.append('<tr><td>Apogee</td><td>%s</td><td>%.1f km</td><td>%s</td></tr>' % (clock(apo['t']), hu(apo['value'], 1), DET))
        page = re.sub(r'(<tbody>).*?(</tbody>)', lambda x: x.group(1)+'\n      '+'\n      '.join(rows)+'\n    '+x.group(2), page, count=1, flags=re.S)
        src = json.load(open(S + 'data/sources.json'))['flights'][slug]
        chan = src['channel'] + (' (official webcast)' if src.get('official') else '')
        a = page.index('<h2>Source Proof</h2>'); b = page.index('<h2>Provenance &amp; Verification</h2>')
        page = page[:a] + '<h2>Source Proof</h2>\n  <p class="sub">Automated webcast HUD proof stills for this flight are pending; telemetry was extracted by OCR from the public webcast stream (channel: <strong>%s</strong>). Open <a href="/?flight=%s&amp;proof=1&amp;split=1">Proof Mode</a> to compare against a local video file.</p>\n\n  ' % (esc(chan), slug) + page[b:]
        page = page.replace(', <a href="/verify/%s.json">verify/%s.json</a>' % (slug, slug), '')
        page = re.sub(r'channel: [^)<]*\)', 'channel: %s)' % esc(chan), page)
        page = re.sub(r'video ID <code>[^<]*</code>', 'video ID <code>%s</code>' % src['video_id'], page)
        open(S + 'flights/' + slug + '/index.html', 'w', encoding='utf-8').write(page)
        print(f'Page ok (Electron): {slug}')
    elif slug.startswith('bo_newglenn_'):
        subprocess.run(['/workspace/flight-replay/venv/bin/python3', W + 'scripts/newglenn_page.py'], check=True)
    else:
        d = json.load(open(S + 'data/' + slug + '.json'))
        has_mq = any(e.get('key') == 'max_q' for e in d.get('events', []))
        tpl_s = 'f9-20250528-starlink-10-32' if has_mq else 'f9-20251014-amazon-leo'
        page = page_tpl.build(slug, tpl_s, withheld=(not has_mq))
        open(S + 'flights/' + slug + '/index.html', 'w', encoding='utf-8').write(page)
        print(f'Page ok (F9, has_mq={has_mq}): {slug}')

# Run catalog.py
subprocess.run(['python3', W + 'catalog.py'], check=True)


for script in ['postprocess_round5.py', 'patch_viewer.py']:
    subprocess.run(['/workspace/flight-replay/venv/bin/python3', '/workspace/bh140-work/patches/' + script, S.rstrip('/')], check=True)
shutil.copy2('/workspace/bh140-work/stage_site/data/ss16.json', S + 'data/ss16.json')

subprocess.run(['/workspace/flight-replay/venv/bin/python3', W + 'scripts/fix_apogee_notes.py'], check=True)
subprocess.run(['/workspace/flight-replay/venv/bin/python3', W + 'scripts/fix_credits_compare.py'], check=True)
n_bumped = 0
for root, dirs, files in os.walk(S):
    for fn in files:
        if fn.endswith(('.html', '.js', '.css', '.json', '.txt', '.xml')):
            p = os.path.join(root, fn)
            if p == S + 'data/ss16.json': continue
            txt = open(p, encoding='utf-8', errors='ignore').read()
            if 'v=20261229k' in txt:
                open(p, 'w', encoding='utf-8').write(txt.replace('v=20261229k', 'v=20261229l'))
                n_bumped += 1
print(f'Bumped v=20261229k -> v=20261229l in {n_bumped} files')
