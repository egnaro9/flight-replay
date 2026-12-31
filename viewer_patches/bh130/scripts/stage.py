#!/usr/bin/env python3
"""Stage the 10 passing overnight Electron flights onto a copy of the live v=20261228b tree.
Same steps as bh129 stage_wisdom.py."""
import json, os, sys, shutil, math, datetime as dt, re, importlib.util
S='/workspace/bh130-work/stage_site/'
W='/workspace/bh130-work/'
added=json.load(open(W+'added.json'))
man={f['slug']:f for f in json.load(open('/workspace/flight-replay-archive/wave2_manifest.json'))['flights']}
GCAT={
 'rl-20250218-fasten-your-space-belts': ('2025-033', '2025 Feb 18 2317', 'LC1B'),
 'rl-20250315-the-lightning-god-reigns': ('2025-050', '2025 Mar 15 0000', 'LC1B'),
 'rl-20250318-high-five': ('2025-056', '2025 Mar 18 0131', 'LC1A'),
 'rl-20250326-finding-hot-wildfires-near-you': ('2025-061', '2025 Mar 26 1530', 'LC1B'),
 'rl-20250517-the-sea-god-sees': ('2025-104', '2025 May 17 0817', 'LC1A'),
 'rl-20250602-full-stream-ahead': ('2025-118', '2025 Jun 2 2357', 'LC1B'),
 'rl-20250611-the-mountain-god-guards': ('2025-125', '2025 Jun 11 1531', 'LC1A'),
 'rl-20250805-the-harvest-goddess-thrives': ('2025-169', '2025 Aug 5 0410', 'LC1B'),
 'rl-20250823-live-laugh-launch': ('2025-185', '2025 Aug 23 2242', 'LC1A'),
 'rl-20251014-owl-new-world': ('2025-229', '2025 Oct 14 1633', 'LC1A'),
}

def g_series(doc, vid):
    v=doc['vehicles'].get(vid)
    if not v: return {}
    return {int(round(t)): g for t,g in zip(v['t'], v.get('proper_g') or [])}
def cutoff(doc, ev):
    if ev.get('bound'): return None
    lo=0.6 if ev['key']=='meco' else 0.25
    g=g_series(doc, ev['vehicle']); t=int(round(ev['t']))
    for k in range(t, t+60):
        if k not in g or g[k] is None: return None
        if g[k] < lo: return max(1, k-t)
    return None
def maxq_u(ev):
    w=ev.get('window')
    if not w: return 1
    t=ev['t']
    return max(1, int(math.ceil(max(t-w[0], w[1]-t))))
def utc_title(title, iso):
    d=dt.date.fromisoformat(iso[:10])
    lbl=d.strftime('%b ')+str(d.day)+d.strftime(' %Y UTC')
    m=re.search(r'\([A-Z][a-z]{2}\s+\d{1,2}\s+\d{4}(?:\s+UTC)?\)', title)
    return title[:m.start()]+f'({lbl})'+title[m.end():] if m else title
def precision(iso):
    if iso.endswith(':00Z'):
        return 'minute', iso[:16].replace('T',' ')+' UTC'
    return 'second', iso[:19].replace('T',' ')+' UTC'
def add_uncertainty(d):
    for ev in d.get('events', []):
        k=ev['key']
        if k in ('liftoff','apogee'):
            ev['time_uncertainty_s']=1; ev['time_uncertainty_basis']='1 Hz overlay sampling'
        elif k=='max_q':
            ev['time_uncertainty_s']=maxq_u(ev)
            ev['time_uncertainty_basis']="largest distance from the window midpoint to an edge of this flight's >=99 percent peak window, at least 1 s"
        elif k in ('meco','seco'):
            u=cutoff(d, ev)
            if u is not None:
                ev['time_uncertainty_s']=u
                ev['time_uncertainty_basis']='seconds from this time until derived proper g falls below the cutoff threshold'
            elif ev.get('bound'):
                ev['time_uncertainty_s']=None
                ev['time_uncertainty_basis']='lower bound: the cutoff is at or after this time'

sys.path.insert(0,'/workspace/flight-replay-archive')
import generate_seo_pages as G
spec=importlib.util.spec_from_file_location('v','/workspace/flight-replay-r3/viewer_patches/bh110/tools/video_t_s.py')
V=importlib.util.module_from_spec(spec); spec.loader.exec_module(V)

idx=json.load(open(S+'data/index.json'))
sources=json.load(open(S+'data/sources.json'))
def entry(s):
    dd=json.load(open(S+'data/'+s+'.json')); mm=dd['meta']
    return {'name': s, 'title': mm['title'], 'family': mm['family'], 'file': s+'.json',
            'verification_status': 'not_fully_assessed', 'verification_label': 'Not Fully Assessed',
            'launch_utc': mm['launch_utc'], 'launch_utc_precision': mm['launch_utc_precision'], 'launch_utc_display': mm['launch_utc_display']}

for slug in added:
    assert slug not in {e['name'] for e in idx}
    SRC=W+'insights_new/'+slug+'/'
    d=json.load(open(SRC+'telemetry.json'))
    m=d['meta']
    assert m['family']=='electron' and list(d['vehicles'])==['rocket']
    assert m['launch_utc']==man[slug]['launch_utc'], slug
    tag, gdate, pad = GCAT[slug]
    mpad={'LC1A':'Rocket Lab Launch Complex 1A','LC1B':'Rocket Lab Launch Complex 1B'}[pad]
    assert man[slug]['pad']==mpad, (slug, man[slug]['pad'])
    m['launch_utc_source']='GCAT %s (J. McDowell, planet4589.org/space/gcat: %s)' % (tag, gdate)
    m['gcat_tag']=tag
    m['title']=utc_title(m['title'], m['launch_utc'])
    prec, disp=precision(m['launch_utc'])
    m['launch_utc_precision']=prec
    m['launch_utc_display']=disp
    m['site']['name']={'LC1A':'LC-1A','LC1B':'LC-1B'}[pad]+', Mahia Peninsula, NZ'
    m['provider']='Rocket Lab'
    m['vehicle']='Electron'
    add_uncertainty(d)
    open(S+'data/'+slug+'.json','w',encoding='utf-8').write(json.dumps(d, separators=(',',':'), ensure_ascii=False))
    shutil.copy2(SRC+'insights.json', S+'data/'+slug+'.insights.json')
    mm=man[slug]
    sources['flights'][slug]={'video_id': mm['video_id'], 'channel': mm['source_channel'], 'video_title': mm['source_title'],
                              'official': mm['source_channel']=='Rocket Lab', 'video_id_record': 'ingestion manifest'}
    tel=json.load(open(S+'data/'+slug+'.json'))
    txt=G.build_telemetry_csv(tel)
    txt=V.add_column(txt, tel, None)
    os.makedirs(S+'flights/'+slug, exist_ok=True)
    open(S+'flights/'+slug+'/telemetry.csv','w',encoding='utf-8').write(txt)
    lines=open(S+'flights/'+slug+'/telemetry.csv').read().splitlines()
    print(slug, '|', lines[0], '|', lines[1])
    pos=next(i for i,e in enumerate(idx) if e['name']=='rl_electron_n101')
    j=pos+1
    while j < len(idx) and idx[j]['family']=='electron' and idx[j]['launch_utc'] > m['launch_utc']:
        j+=1
    idx.insert(j, entry(slug))

json.dump(sources, open(S+'data/sources.json','w'), indent=1, ensure_ascii=False)
open(S+'data/sources.json','a').write('\n')
json.dump(idx, open(S+'data/index.json','w'), separators=(',',':'))
print('index', len(idx))
for i,e in enumerate(idx):
    if e['family']=='electron':
        print(i, e['name'], e['launch_utc'], e['title'])
