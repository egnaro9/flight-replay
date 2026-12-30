#!/usr/bin/env python3
"""Turn manifest_draft.json into /workspace/flight-replay-archive/wave3_manifest.json, adding overlay notes,
revisit entries for Wave 1 / Wave 2 exclusions and held flights, and counts."""
import json, os, glob, collections, datetime as dt
A = '/workspace/flight-replay-archive'
W3 = A + '/wave3_runs'
d = json.load(open(W3 + '/manifest_draft.json'))
E = d['entries']
by = {e['slug']: e for e in E}

# CAPSTONE: prefer the official launch webcast over the later feature upload
c = by.get('rl-20220628-capstone')
if c:
    c.update(url='https://www.youtube.com/watch?v=HptHSdDYHrU', video_id='HptHSdDYHrU', source_channel='Rocket Lab',
             source_title='Rocket Lab - CAPSTONE Launch 06/28/2022', source_platform='youtube', source_credited=True,
             verification='official Rocket Lab upload dated 2022-06-28 (oEmbed channel Rocket Lab, yt-dlp upload_date 20220628); the other Rocket Lab upload LtvMiivrxxA is a Jul 4 2022 feature video')
# New Glenn NG-3 pad
ng = by.get('bo_newglenn_ng3')
if ng:
    ng['site'] = 'lc36'; ng['site_info'] = {"name": "LC-36, Cape Canaveral SFS, FL", "lat": 28.4696, "lon": -80.5393}

# overlay notes from storyboard review (wave3_runs/storyboards/<slug>_sheet.jpg)
seen = {}
for p in glob.glob(W3 + '/storyboards/*_sheet.jpg'):
    seen[os.path.basename(p)[:-10]] = True
overlay_yes = {
 'f9-20240103-starlink-7-9', 'f9-20240114-starlink-7-10', 'f9-20240225-starlink-6-39', 'f9-20240316-starlink-6-44',
 'f9-20240402-starlink-7-18', 'f9-20240417-starlink-6-51', 'f9-20240506-starlink-6-57', 'f9-20240523-starlink-6-62',
 'f9-20240608-starlink-8-8', 'f9-20240703-starlink-8-9', 'f9-20240804-starlink-11-1', 'f9-20240820-starlink-10-5',
 'f9-20240912-bluebird-block-1', 'f9-20241015-starlink-10-10', 'f9-20241030-starlink-9-9', 'f9-20241114-starlink-9-11',
 'f9-20241125-starlink-12-1', 'f9-20241208-starlink-12-5', 'f9-20241229-starlink-11-3'}
for e in E:
    s = e['slug']
    if s in overlay_yes:
        e['telemetry_overlay'] = 'yes'
        e['telemetry_overlay_note'] = 'speed and altitude gauges visible in ascent frames of the YouTube storyboard (storyboards/%s_sheet.jpg)' % s
    elif s in seen:
        e['telemetry_overlay'] = 'not seen in sampled storyboard frames'
        e['telemetry_overlay_note'] = 'storyboard sampled about every %s s; long pre-launch coverage means ascent frames can be missed, so this is not evidence of no overlay' % (
            (json.load(open(W3 + f'/storyboards/{s}/info.json')).get('tile_s')))
    else:
        e['telemetry_overlay'] = 'not checked'
    if e['kind'] == 'falconheavy':
        e['extractor_status'] = 'no Falcon Heavy extractor or audit yet; see wave3_runs/FALCON_HEAVY_CHECK.md'
    if e['kind'] == 'electron' and e['launch_status'] == 'Failure':
        e['note'] = 'launch failure; telemetry ends early, likely fails the audit as-is'
    if s == 'rl-20170525-it-s-a-test':
        e['note'] = 'only recaps listed by LL2 (Rocket Lab "It\'s a Test - Lift Off!"); no full official webcast found'
    if s == 'rl-20230526-tropics-3':
        e['note'] = 'only the NASA broadcast listed by LL2; NASA is not in the credited set used for Electron (official Rocket Lab or credited re-stream)'
    if s == 'bo_newglenn_ng3':
        e['note'] = 'Wave 2 held_source_limited: official webcast dropped the telemetry bar; see recovery_89/LEDGER.md'
    e['usable_source'] = bool(e.get('source_credited')) and s not in ('rl-20170525-it-s-a-test',)

# revisits
w2 = json.load(open(A + '/wave2_manifest.json'))
w2f = {f['slug']: f for f in w2['flights']}
ledger = json.load(open(A + '/recovery_89/LEDGER.json'))
idx = {x['name'] for x in json.load(open('/workspace/bh144-work/stage_site/data/index.json'))}
revisits = []
def w2entry(slug):
    return next((f for f in w2['flights'] if f['slug'] == slug), None)
revisits.append(dict(slug='f9-20250204-worldview-legion-5-and-6', from_='wave2 exclusion', mission='WorldView Legion 5 & 6', date='2025-02-04',
    previous_reason='only a title dated February 4, 2024 found (V99upBr1Z6Y); year conflict not verifiable while YouTube bot check is active',
    now_live='f9-20250204-worldview-legion-5-and-6' in idx,
    candidate_sources=[dict(video_id='V99upBr1Z6Y', channel='SPACE AFFAIRS', title='SpaceX - Falcon 9 - World View Legion 5 & 6 - LC-39A - KSC - February 4, 2024', note='title year typo, same pattern as Thuraya 4-NGS and NROL-153 titles which were accepted in Wave 2'),
                       dict(video_id='A_NonSrmbTw', channel='The Space Devs', note='LL2 vidURLs'),
                       dict(video_id='1MYGNMlzVVXKw', channel='SpaceX', platform='x', url='https://x.com/i/broadcasts/1MYGNMlzVVXKw', title='Maxar 3 Mission')],
    status='source available; not extracted yet'))
revisits.append(dict(slug='f9-20250428-starlink-12-23', from_='wave2 exclusion', mission='Starlink Group 12-23', date='2025-04-28',
    previous_reason='only a title dated April 27, 2024 found (IgHfLe2y0nU); year conflict not verifiable while YouTube bot check is active',
    now_live='f9-20250428-starlink-12-23' in idx,
    candidate_sources=[dict(video_id='IgHfLe2y0nU', channel='SPACE AFFAIRS', title='SpaceX - Falcon 9 - Starlink 12-23 - SLC-40 - Cape Canaveral SFS - April 27, 2024', note='title year typo'),
                       dict(video_id='cD6xa7J62Og', channel='The Space Devs', note='LL2 vidURLs'),
                       dict(video_id='1lPJqMYrDrdJb', channel='SpaceX', platform='x', url='https://x.com/i/broadcasts/1lPJqMYrDrdJb', title='Starlink Mission')],
    status='source available; not extracted yet'))
revisits.append(dict(slug='f9-20250822-otv-8', from_='wave2 exclusion', mission='OTV-8 (X-37B) (USSF-36)', date='2025-08-22',
    previous_reason='no public SPACE AFFAIRS or SpaceX webcast found in channel lists', now_live=any('otv-8' in n for n in idx),
    candidate_sources=[dict(video_id='o-r8NWJR1uw', channel='The Space Devs', note='LL2 vidURLs, Unofficial Re-stream'),
                       dict(video_id='1BdGYZlPbDQJX', channel='SpaceX', platform='x', url='https://x.com/i/broadcasts/1BdGYZlPbDQJX', title='USSF-36 Mission')],
    status='credited re-stream and official X broadcast listed by LL2; not extracted yet'))
for slug in ['f9-20250422-bandwagon-3', 'f9-20250527-starlink-17-1', 'f9-20251102-bandwagon-4', 'rl-20260619-victus-haze-puma', 'bo_newglenn_ng3']:
    r = ledger.get(slug, {})
    revisits.append(dict(slug=slug, from_='wave2 held_source_limited', now_live=slug in idx, previous_reason=r.get('cause'),
                         ledger_next_step=r.get('next_step'), status='still held per recovery_89 ledger; no new source identified in this pass'))
for m, dtv in [('Insight In Shining Armor (BlackSky Gen-3 6)', '2026-12-14'), ('Happily Ever Faster (BlackSky Gen-3 5)', '2026-09-11'), ('Curveball', '2026-06-11')]:
    revisits.append(dict(mission=m, date=dtv, from_='wave2 exclusion', previous_reason='no official Rocket Lab launch webcast found on @RocketLabCorp streams or videos',
                         status='not rechecked in this pass'))
for x in w2['excluded']:
    if 'HASTE' in x['reason']:
        revisits.append(dict(mission=x['mission'], date=x['date'], from_='wave2 exclusion', previous_reason=x['reason'], status='still excluded (suborbital)'))
for x in json.load(open(A + '/wave1_manifest.json'))['excluded']:
    if x['vehicle'] == 'Falcon Heavy':
        revisits.append(dict(mission=x['name'], date=x['date'], from_='wave1 exclusion', previous_reason=x['reason'], status='now in Wave 3 scope as a Falcon Heavy entry'))
    else:
        revisits.append(dict(mission=x['name'], date=x['date'], from_='wave1 exclusion', previous_reason=x['reason'], status='Starship handled separately'))

counts = collections.Counter((e['vehicle'], e['launch_utc'][:4]) for e in E)
by_vehicle_year = collections.defaultdict(dict)
for (v, y), n in sorted(counts.items()):
    by_vehicle_year[v][y] = n
usable = collections.Counter(e['vehicle'] for e in E if e['usable_source'])
batch1 = json.load(open(W3 + '/batch1.json'))
out = {
 '_note': ('Wave 3 manifest. Scope: 2024 Falcon 9, Falcon Heavy (all years), Electron before the earliest live Electron flight (2025-02-08), '
           'New Glenn flights not on the site, and Wave 1 / Wave 2 exclusions and held flights that may now have a source. '
           'Launch metadata from Launch Library 2: existing cache new_launches/cache/ll2 (from 2023-08-02) plus 3 new LL2 requests on Dec 30 2026 '
           '(Falcon Heavy all, Electron before 2023-08-02, New Glenn all), spaced over 6 s apart. Sources from LL2 vidURLs (channel checked by oEmbed) '
           'and cached channel listings (catalog/, wave2_build/, Dec 19 2026). Deduplicated against the live index of 329 flights '
           '(/workspace/bh144-work/stage_site/data/index.json) by slug, LL2 launch id matched on vehicle family and launch time, and video id. Nothing deployed.'),
 'generated': dt.datetime.now().astimezone().isoformat(timespec='seconds'),
 'counts': {'total': len(E), 'by_vehicle_year': by_vehicle_year, 'by_vehicle': dict(collections.Counter(e['vehicle'] for e in E)),
            'usable_credited_source': sum(1 for e in E if e['usable_source']), 'usable_by_vehicle': dict(usable),
            'source_channels': dict(collections.Counter(e.get('source_channel') or 'none' for e in E)),
            'overlay_checked_yes': sum(1 for e in E if e['telemetry_overlay'] == 'yes')},
 'dedupe': {'live_flights': 329, 'already_live_removed': [dict(mission=x['ll_mission'], date=x['launch_utc'][:10], live_as=x['already_live_as']) for x in d['dedupe']],
            'video_id_overlaps_with_live': [e['slug'] for e in E if e.get('video_id_live_duplicate_of')]},
 'batch1': batch1,
 'flights': E,
 'excluded': d['excluded'],
 'revisits': revisits,
}
json.dump(out, open(A + '/wave3_manifest.json', 'w'), indent=1, ensure_ascii=False)
print(json.dumps(out['counts'], indent=1))
print(out['dedupe'])
