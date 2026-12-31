#!/usr/bin/env python3
"""Build wave3_manifest.json for Flight Replay Wave 3 (metadata only, no downloads of video).

Scope: 2024 Falcon 9, Falcon Heavy (all years), Electron before the earliest live Electron flight,
New Glenn flights not on the site, and Wave 1 / Wave 2 exclusions and held flights that may now have a source.
Launch metadata: Launch Library 2 cache (new_launches/cache/ll2) plus 3 LL2 requests made for Wave 3
(wave3_runs/ll2: Falcon Heavy all, Electron before 2023-08-02, New Glenn all).
Sources: LL2 vidURLs plus the cached channel listings in catalog/ and wave2_build/ (Dec 19, 2026).
Deduplicated against the live index (/workspace/bh144-work/stage_site, 329 flights) by slug, video id and LL2 launch id.
"""
import json, glob, re, html, os, datetime as dt, collections, urllib.request, time

A = '/workspace/flight-replay-archive'
W3 = A + '/wave3_runs'
LIVE = '/workspace/bh144-work/stage_site'
OUT = A + '/wave3_manifest.json'

def load(p): return json.load(open(p))
def norm(s): return re.sub(r'[^a-z0-9]', '', html.unescape(s or '').lower())
def slugify(s):
    s = html.unescape(s).lower().replace('&', ' and ')
    return re.sub(r'-+', '-', re.sub(r'[^a-z0-9]+', '-', s)).strip('-')
MON = ['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec']
MONL = ["january","february","march","april","may","june","july","august","september","october","november","december"]
def dstr(d):
    y, m, dd = d.split('-'); return f"{MON[int(m)-1]} {int(dd)} {y}"

# ---------------- LL2 ----------------
L = {}; ll2_src = {}
for f in sorted(glob.glob(A + '/new_launches/cache/ll2/all_*.json')):
    for l in load(f).get('results', []): L[l['id']] = l; ll2_src[l['id']] = 'new_launches/cache/ll2/' + os.path.basename(f)
for f in sorted(glob.glob(A + '/new_launches/cache/ll2/prev*.json')):
    for l in load(f).get('results', []):
        if l['id'] not in L: L[l['id']] = l; ll2_src[l['id']] = 'new_launches/cache/ll2/' + os.path.basename(f)
for f in ['fh_all.json', 'el_early.json', 'ng_all.json']:
    for l in load(W3 + '/ll2/' + f).get('results', []):
        if l['id'] not in L: L[l['id']] = l; ll2_src[l['id']] = 'wave3_runs/ll2/' + f

def kind_of(l):
    full = l['rocket']['configuration']['full_name']
    for p, k in [('Falcon 9', 'falcon9'), ('Falcon Heavy', 'falconheavy'), ('Electron', 'electron'), ('New Glenn', 'newglenn')]:
        if full.startswith(p): return k
    return None

# ---------------- live ----------------
idx = load(LIVE + '/data/index.json')
live_slugs = {e['name'] for e in idx}
live_src = load(LIVE + '/data/sources.json')['flights']
live_vids = {v.get('video_id') for v in live_src.values() if v.get('video_id')}
live_vid_owner = {v.get('video_id'): k for k, v in live_src.items() if v.get('video_id')}

def match_live(l, kind):
    fam = {'falcon9': 'falcon', 'falconheavy': 'falcon', 'electron': 'electron', 'newglenn': 'newglenn'}[kind]
    t = dt.datetime.fromisoformat(l['net'].replace('Z', '+00:00'))
    c = []
    for e in idx:
        if e['family'] != fam or not e.get('launch_utc'): continue
        te = dt.datetime.fromisoformat(e['launch_utc'].replace('Z', '+00:00'))
        if abs((te - t).total_seconds()) <= 3 * 3600: c.append(e['name'])
    return c

# ---------------- channel listings ----------------
lists = []
for fn, ch in [('catalog/sa_streams.txt', 'SPACE AFFAIRS'), ('catalog/sa_videos.txt', 'SPACE AFFAIRS'),
               ('catalog/spacex_streams.txt', 'SpaceX'), ('catalog/spacex_videos.txt', 'SpaceX'),
               ('wave2_build/RL_streams.txt', 'Rocket Lab'), ('wave2_build/RL_videos.txt', 'Rocket Lab'),
               ('wave2_build/BlueOrigin_streams.txt', 'Blue Origin'), ('wave2_build/BlueOrigin_videos.txt', 'Blue Origin')]:
    for line in open(A + '/' + fn):
        p = line.rstrip('\n').split(' | ', 2)
        if len(p) == 3: lists.append(dict(id=p[0].strip(), dur=p[1].strip(), title=p[2].strip(), ch=ch, fn=fn))

def title_dates(t):
    out = []
    tl = html.unescape(t).lower()
    for m in re.finditer(r'(january|february|march|april|may|june|july|august|september|october|november|december)\s+(\d{1,2})(?:st|nd|rd|th)?\s*,?\s*(\d{4})', tl):
        try: out.append(dt.date(int(m.group(3)), MONL.index(m.group(1)) + 1, int(m.group(2))))
        except ValueError: pass
    for m in re.finditer(r'\b(\d{2})/(\d{2})/(\d{4})\b', tl):
        try: out.append(dt.date(int(m.group(3)), int(m.group(2)), int(m.group(1))))
        except ValueError: pass
    return out

BAD = ('scrub', 'abort', 'static fire', 'staticfire', 'docking', 'undocking', 'splashdown', 'hatch', 'departure', 'webcast replay', 'recap', 'highlights')

def keys_for(l, kind):
    mn = (l.get('mission') or {}).get('name') or l['name'].split('|')[-1]
    keys = set()
    m = re.search(r"Starlink Group ([\d]+-[\d]+)", l['name'] + ' ' + mn)
    if m: keys.add(('starlink', m.group(1)))
    base = re.sub(r'\(.*', '', mn).strip()
    if len(norm(base)) >= 4: keys.add(('text', norm(base)))
    for tok in re.findall(r"[A-Z]{2,}-?\d+|SpX-\d+|Crew-\d+|OneWeb \d+|Bandwagon[ -]\d|Transporter[ -]\d+|USSF-\d+|NROL-\d+|NG-\d+", mn):
        if len(norm(tok)) >= 4 and norm(tok) != 'crs2': keys.add(('text', norm(tok)))
    return keys, mn

ALIASES = {  # mission -> extra title spellings seen in channel listings
    'Ovzon-3': ['ovzon3'], 'Axiom Space Mission 3': ['axiom3', 'ax3'], 'Arctic Satellite Broadband Mission (ASBM)': ['asbm'],
    'Sirius SXM-9': ['siriusxm9', 'sxm9'], 'GPS III SV07 (RRT-1)': ['gps310', 'rrt1', 'gpsiiisv07', 'gps3sv07'],
    'Astranis: From One to Many (4x Astranis MicroGEO)': ['astranisblock2', 'astranis'],
    'PACE (Plankton, Aerosol, Cloud, ocean Ecosystem)': ['nasapace'],
    'Cygnus CRS-2 NG-20 (S.S. Patricia “Patty” Hilliard Robertson)': ['ng20'],
    'Cygnus CRS-2 NG-21 (S.S. Francis R. “Dick” Scobee)': ['ng21'],
    'Dragon CRS-2 SpX-30': ['spx30', 'crs30'], 'Dragon CRS-2 SpX-31': ['spx31', 'crs31'],
    'Nova-C IM-1': ['im1', 'novac'], 'HTS-113BT (Merah Putih 2)': ['merahputih2'],
}

def title_has_key(title, keys, mn):
    tl = html.unescape(title).lower(); nt = norm(title)
    for k in keys:
        if k[0] == 'starlink':
            if re.search(r'starlink\s*(group)?\s*' + k[1].replace('-', r'\s*-\s*') + r'(?!\d)', tl): return True
        else:
            # key characters in order, separated only by spaces, hyphens, dots or underscores; digit boundaries on both ends
            tok = k[1]
            pat = r'[\s\-_\&.,]*'.join(re.escape(ch) for ch in tok)
            if re.search(r'(?<!\d)' + pat + r'(?!\d)', tl):
                # short alphabetic keys must not sit inside a longer word (e.g. 'pace' in 'space affairs')
                if len(tok) <= 5 and tok.isalpha():
                    if re.search(r'(?<![a-z])' + pat + r'(?![a-z])', tl): return True
                else:
                    return True
    for a in ALIASES.get(mn, []):
        if a in nt: return True
    return False

def yt_id(u):
    m = re.search(r'(?:v=|youtu\.be/|live/|embed/)([A-Za-z0-9_-]{11})', u or '')
    return m.group(1) if m else None

CREDITED_RESTREAM = {'SPACE AFFAIRS', 'The Space Devs', 'Launch Heaven', 'Space Replay'}
OFFICIAL = {'falcon9': 'SpaceX', 'falconheavy': 'SpaceX', 'electron': 'Rocket Lab', 'newglenn': 'Blue Origin'}

oembed_cache_dir = W3 + '/oembed'; os.makedirs(oembed_cache_dir, exist_ok=True)
def oembed(vid):
    for d in (oembed_cache_dir, A + '/new_launches/cache/oembed'):
        p = os.path.join(d, vid + '.json')
        if os.path.exists(p):
            try: return json.load(open(p))
            except Exception: pass
    try:
        req = urllib.request.Request('https://www.youtube.com/oembed?format=json&url=' + urllib.parse.quote(f'https://www.youtube.com/watch?v={vid}', safe=''), headers={'User-Agent': 'Mozilla/5.0'})
        d = json.loads(urllib.request.urlopen(req, timeout=20).read())
        json.dump(d, open(os.path.join(oembed_cache_dir, vid + '.json'), 'w'))
        time.sleep(0.3)
        return d
    except Exception as e:
        return {'error': type(e).__name__}

import urllib.parse

def candidates(l, kind):
    keys, mn = keys_for(l, kind)
    t = dt.datetime.fromisoformat(l['net'].replace('Z', '+00:00'))
    out = {}
    for v in l.get('vidURLs') or []:
        u = v.get('url') or ''
        typ = (v.get('type') or {}).get('name') if isinstance(v.get('type'), dict) else v.get('type')
        vid = yt_id(u)
        if vid:
            oe = oembed(vid)
            out[vid] = dict(platform='youtube', video_id=vid, url=f'https://www.youtube.com/watch?v={vid}', channel=oe.get('author_name') or v.get('publisher'),
                            ll2_publisher=v.get('publisher'), title=oe.get('title') or v.get('title'), ll2_type=typ, found_in='LL2 vidURLs',
                            oembed_ok='error' not in oe)
        elif 'x.com/i/broadcasts/' in u or 'twitter.com/i/broadcasts/' in u:
            bid = u.rstrip('/').split('/')[-1]
            out['x:' + bid] = dict(platform='x', video_id=bid, url='https://x.com/i/broadcasts/' + bid, channel=v.get('publisher'), title=v.get('title'),
                                   ll2_type=typ, found_in='LL2 vidURLs')
    for s in lists:
        tl = s['title'].lower()
        if any(b in tl for b in ('scrub', 'static fire')): continue
        if not title_has_key(s['title'], keys, mn): continue
        if kind in ('falcon9', 'falconheavy') and not ('spacex' in tl or 'falcon' in tl or s['ch'] == 'SpaceX'): continue
        if kind == 'electron' and not ('rocket lab' in tl or 'launch' in tl): continue
        if kind == 'newglenn' and 'new glenn' not in tl: continue
        ds = title_dates(s['title'])
        date_ok = any(abs((d - t.date()).days) <= 1 for d in ds) if ds else None
        if s['id'] in out:
            out[s['id']].update(listed_in=s['fn'], duration_s=s['dur'], title_date_match=date_ok)
            continue
        if date_ok is False:
            continue
        if date_ok is None and 'space affairs live' in s['title'].lower():
            continue  # upcoming/placeholder stream titles, not replays
        out[s['id']] = dict(platform='youtube', video_id=s['id'], url=f"https://www.youtube.com/watch?v={s['id']}", channel=s['ch'], title=s['title'],
                            duration_s=s['dur'], found_in=s['fn'], title_date_match=date_ok)
    res = []
    for c in out.values():
        tl = (c.get('title') or '').lower()
        c['non_launch_clip'] = any(b in tl for b in ('docking', 'undocking', 'splashdown', 'hatch', 'scrub', 'abort', 'static fire', 'recap', 'highlights', 'departure'))
        if c['platform'] == 'youtube' and 'title_date_match' not in c:
            ds = title_dates(c.get('title') or '')
            c['title_date_match'] = any(abs((d - t.date()).days) <= 1 for d in ds) if ds else None
        res.append(c)
    return res, mn

def pick(cands, kind):
    ok = [c for c in cands if not c['non_launch_clip']]
    off = OFFICIAL[kind]
    def dur(c):
        try: return int(c.get('duration_s') or 0)
        except ValueError: return 0
    yt_off = [c for c in ok if c['platform'] == 'youtube' and c.get('channel') == off and c.get('oembed_ok', True)
              and 'live views' not in (c.get('title') or '').lower() and c.get('ll2_type') != 'Recap']
    sa = [c for c in ok if c['platform'] == 'youtube' and c.get('channel') == 'SPACE AFFAIRS']
    # prefer launch re-streams: titles containing the launch wording, longest first
    sa.sort(key=lambda c: (('complete' in (c.get('title') or '').lower()), dur(c)), reverse=True)
    tsd = [c for c in ok if c['platform'] == 'youtube' and c.get('channel') in ('The Space Devs', 'Launch Heaven', 'Space Replay')]
    x_off = [c for c in ok if c['platform'] == 'x' and c.get('channel') == off and c.get('ll2_type') == 'Official Webcast']
    order = yt_off + sa + tsd + x_off
    return (order[0] if order else None), order

# ---------------- GCAT ----------------
rows = [l.rstrip('\n').split('\t') for l in open(A + '/new_launches/cache/gcat_launch.tsv', encoding='latin-1')]
hdr = [h.strip().lstrip('#') for h in rows[0]]
G = [dict(zip(hdr, r)) for r in rows[1:] if r and r[0].strip() and not r[0].startswith('#')]
GMON = {m: i for i, m in enumerate(MON, 1)}
def gcat_time(s):
    m = re.match(r"\s*(\d{4})\s+([A-Z][a-z]{2})\s+(\d+)\s+(\d{2})(\d{2})(?::(\d{2}))?", s)
    if not m: return None
    y, mo, d, hh, mm, ss = m.groups()
    return dt.datetime(int(y), GMON[mo], int(d), int(hh), int(mm), int(ss or 0), tzinfo=dt.timezone.utc)
GCAT_LV = {'falcon9': 'Falcon 9', 'falconheavy': 'Falcon Heavy', 'electron': 'Electron', 'newglenn': 'New Glenn'}
def gcat_match(kind, net):
    t = dt.datetime.fromisoformat(net.replace('Z', '+00:00'))
    hits = []
    for r in G:
        if not r['LV_Type'].startswith(GCAT_LV[kind]): continue
        gt = gcat_time(r['Launch_Date'])
        if gt and abs((gt - t).total_seconds()) <= 3600: hits.append(r)
    if len(hits) == 1:
        r = hits[0]
        return dict(status='listed', tag=r['Launch_Tag'].strip(), gdate=r['Launch_Date'].strip(), inc=r['Inc'].strip(), pad=r['Launch_Pad'].strip(),
                    site=r['Launch_Site'].strip(), fail_code=r['FailCode'].strip(), mission=r['Mission'].strip())
    return dict(status='ambiguous' if hits else 'not_listed', hits=[h['Launch_Tag'] for h in hits])

SITE_MAP = {
    "Space Launch Complex 40": ("slc40", "SLC-40, Cape Canaveral", 28.5619, -80.5772),
    "Launch Complex 39A": ("lc39a", "LC-39A, Kennedy", 28.6082, -80.6041),
    "Space Launch Complex 4E": ("slc4e", "SLC-4E, Vandenberg", 34.632, -120.611),
    "Rocket Lab Launch Complex 1A": ("mahia_lc1", "LC-1A, Mahia Peninsula, NZ", -39.2609, 177.8655),
    "Rocket Lab Launch Complex 1B": ("mahia_lc1", "LC-1B, Mahia Peninsula, NZ", -39.2609, 177.8655),
    "Rocket Lab Launch Complex 2 (Launch Area 0 C)": ("wallops_lc2", "LC-2, Wallops Island, VA", 37.8337, -75.4881),
    "Launch Complex 36": ("lc36", "LC-36, Cape Canaveral SFS, FL", 28.4696, -80.5393),
}
def azimuth(kind, site, mn, orbit, inc):
    try: incf = float(inc)
    except (TypeError, ValueError): incf = None
    o = orbit or ''
    if kind == 'electron':
        if site == 'wallops_lc2': return 110.0, 'same as the live Wallops Electron flight'
        if incf is not None:
            return (180.0, f'GCAT inclination {incf} deg (polar/SSO), southward as on live polar Electron flights') if incf >= 80 else (85.0, f'GCAT inclination {incf} deg, eastward as on live Electron flights')
        return (180.0, f'LL2 orbit {o}, southward') if ('Sun-Synchronous' in o or 'Polar' in o) else (85.0, f'LL2 orbit {o}, assumed eastward')
    if kind == 'newglenn': return 90.0, 'assumed due east, same as bo_newglenn_ng2'
    if kind == 'falconheavy': return 90.0, 'approximate; Falcon Heavy azimuth not derived (no live Falcon Heavy flight to copy)'
    if site == 'slc4e':
        m = re.search(r'Starlink Group (\d+)-', mn)
        if m and m.group(1) == '15': return 155.4, 'Starlink Group 15 from SLC-4E, same as live Starlink 15-xx flights'
        if incf is not None and incf >= 80: return 180.0, f'GCAT inclination {incf} deg, southward as on live polar SLC-4E flights'
        if incf is not None and incf >= 65: return 155.4, f'GCAT inclination {incf} deg, same as live Starlink 15-xx flights'
        return 140.0, f'GCAT inclination {incf} deg, southeast from SLC-4E (approximate)' if incf is not None else 'SLC-4E, inclination unknown (approximate)'
    m = re.search(r'Starlink Group (\d+)-', mn)
    if m and m.group(1) == '6': return 56.4, 'Starlink Group 6 from Florida, same as live Starlink 6-xx flights'
    if any(k in mn for k in ('Crew', 'CRS', 'Axiom', 'Polaris')): return 44.0, 'ISS orbit northeast, same as ng25'
    if 'Geostationary' in o or 'Medium Earth' in o or any(k in mn for k in ('SXM', 'O3b', 'GPS', 'Ovzon', 'Eutelsat', 'Turksat', 'Türksat', 'Astra', 'Koreasat', 'Optus', 'GSAT', 'HTS')):
        return 90.0, 'approximate due east (GTO/GEO/MEO from the Cape), same convention as Wave 2'
    if incf is not None and 40 <= incf <= 46: return 56.4, f'GCAT inclination {incf} deg, northeast, same as old23 Starlink 6-13'
    return 50.0, 'Florida northeast default used by most live Florida Falcon 9 flights (approximate)'

def short(mn):
    n = re.sub(r'\s*\(.*', '', mn).strip().replace('Starlink Group ', 'Starlink ')
    return n

# ---------------- scope ----------------
entries = []; excluded = []; dedupe_hits = []
FLOWN = {'Success', 'Failure', 'Partial Failure'}
w1 = load(A + '/wave1_manifest.json'); w2 = load(A + '/wave2_manifest.json')
ledger = load(A + '/recovery_89/LEDGER.json')

scope = []
for l in L.values():
    k = kind_of(l)
    if not k or l['status']['abbrev'] not in FLOWN: continue
    y = l['net'][:4]
    haste = l['rocket']['configuration']['name'] == 'HASTE' or 'Suborbital' in (((l.get('mission') or {}).get('orbit') or {}).get('name') or '')
    if k == 'falcon9' and y == '2024': scope.append((l, k, 'wave3-falcon9-2024', haste))
    elif k == 'falconheavy': scope.append((l, k, 'wave3-falcon-heavy', haste))
    elif k == 'electron' and l['net'] < '2025-02-08': scope.append((l, k, 'wave3-electron-earlier', haste))
    elif k == 'newglenn': scope.append((l, k, 'wave3-newglenn', haste))

for l, k, wave, haste in sorted(scope, key=lambda x: x[0]['net']):
    mn = (l.get('mission') or {}).get('name') or l['name'].split('|')[-1]
    live_hits = match_live(l, k)
    base = dict(ll2_id=l['id'], ll2_name=l['name'], ll_mission=mn, vehicle={'falcon9': 'Falcon 9', 'falconheavy': 'Falcon Heavy', 'electron': 'Electron', 'newglenn': 'New Glenn'}[k],
                kind=k, launch_utc=l['net'], launch_status=l['status']['abbrev'], pad=l['pad']['name'], orbit=((l.get('mission') or {}).get('orbit') or {}).get('name'),
                ll2_cache=ll2_src[l['id']], wave=wave)
    if live_hits:
        dedupe_hits.append(dict(base, already_live_as=live_hits)); continue
    if haste:
        excluded.append(dict(base, reason='suborbital HASTE flight, not an orbital Electron webcast (same exclusion as Wave 2)')); continue
    cands, mn = candidates(l, k)
    p, order = pick(cands, k)
    g = gcat_match(k, l['net'])
    date = l['net'][:10]
    if k == 'falcon9': slug = f"f9-{date.replace('-', '')}-{slugify(short(mn))}"
    elif k == 'falconheavy': slug = f"fh-{date.replace('-', '')}-{slugify(short(mn))}"
    elif k == 'electron': slug = f"rl-{date.replace('-', '')}-{slugify(short(mn))}"
    else:
        slug = 'bo_newglenn_ng3' if 'BlueBird 7' in mn else 'bo_newglenn_' + slugify(short(mn))[:20]
    if slug in live_slugs:
        dedupe_hits.append(dict(base, slug=slug, already_live_as=[slug])); continue
    site = SITE_MAP.get(l['pad']['name'])
    az, azn = azimuth(k, site[0] if site else None, mn, base['orbit'], g.get('inc'))
    label = {'falcon9': 'Falcon 9', 'falconheavy': 'Falcon Heavy', 'electron': 'Rocket Lab Electron', 'newglenn': 'Blue Origin New Glenn'}[k]
    e = dict(slug=slug, title=f"{label} {short(mn)} ({dstr(date)})", family={'falcon9': 'falcon', 'falconheavy': 'falconheavy', 'electron': 'electron', 'newglenn': 'newglenn'}[k],
             extractor=k, site=site[0] if site else None, site_info=({"name": site[1], "lat": site[2], "lon": site[3]} if site else None),
             azimuth=az, azimuth_note=azn, **base, gcat=g)
    e['source_candidates'] = [dict({kk: c.get(kk) for kk in ('platform', 'video_id', 'url', 'channel', 'title', 'll2_type', 'found_in', 'listed_in', 'duration_s', 'title_date_match', 'non_launch_clip', 'oembed_ok') if c.get(kk) is not None},
                                   live_duplicate_of=live_vid_owner.get(c.get('video_id'))) for c in cands]
    if p:
        e.update(url=p['url'], video_id=p['video_id'], source_channel=p.get('channel'), source_title=p.get('title'), source_platform=p['platform'])
        e['source_credited'] = (p.get('channel') == OFFICIAL[k]) or (p['platform'] == 'youtube' and p.get('channel') in CREDITED_RESTREAM)
        e['source_alternates'] = [dict(platform=c['platform'], video_id=c['video_id'], channel=c.get('channel'), title=c.get('title')) for c in order[1:]]
        notes = []
        if p.get('title_date_match') is False: notes.append('title date differs from launch date; LL2 lists this video for this launch')
        if p.get('title_date_match') is None: notes.append('title has no full date')
        e['verification'] = '; '.join([f"source from {p.get('found_in')}"] + notes)
        if p['video_id'] in live_vids:
            e['video_id_live_duplicate_of'] = live_vid_owner[p['video_id']]
    else:
        e.update(url=None, video_id=None, source_channel=None, source_credited=False)
        e['verification'] = 'no credited source found in LL2 vidURLs or cached channel listings'
    e['telemetry_overlay'] = 'not checked'
    entries.append(e)

json.dump(dict(entries=entries, excluded=excluded, dedupe=dedupe_hits), open(W3 + '/manifest_draft.json', 'w'), indent=1, ensure_ascii=False)
c = collections.Counter((e['kind'], e['launch_utc'][:4]) for e in entries)
print('entries', len(entries), sorted(c.items()))
print('excluded', len(excluded), 'dedupe(live)', len(dedupe_hits))
print('credited', sum(1 for e in entries if e['source_credited']))
for e in entries:
    if not e['source_credited']: print('  no credited source:', e['slug'], e['ll_mission'])
for d in dedupe_hits: print('  live:', d.get('slug'), d['ll_mission'], d['launch_utc'][:10], d['already_live_as'])
