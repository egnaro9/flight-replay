import json, re, math, html, datetime
S='/workspace/bh128-work/stage_site/'
L='/workspace/bh128-work/live_base/site/'
def hu(x,d=0):
    f=10**d
    return math.copysign(math.floor(abs(x)*f+0.5)/f,x)
def clock(t):
    t=int(round(t)); return 'T+%02d:%02d:%02d'%(t//3600,(t%3600)//60,t%60)
def esc(s): return html.escape(str(s),quote=False)
idx=json.load(open(S+'data/index.json'))
live_names={e['name'] for e in json.load(open(L+'data/index.json'))}
new=[e['name'] for e in idx if e['name'] not in live_names]
order=[e['name'] for e in idx]
sources=json.load(open(S+'data/sources.json'))['flights']
N=len(new)
W=187+N; T=189+N; F=179+N

def doc(s): return json.load(open(S+'data/'+s+'.json'))
def ev(d,k,veh=None): return next((e for e in d['events'] if e['key']==k and (veh is None or e['vehicle']==veh)), None)
def region(site):
    if 'Vandenberg' in site: return 'Vandenberg'
    if 'Starbase' in site: return 'Starbase'
    return 'Cape Canaveral'

# ---- catalog cards
h=open(S+'flights/index.html',encoding='utf-8').read()
cards={m.group(1):m.group(0) for m in re.finditer(r'<article class="card" data-id="([^"]+)".*?</article>',h,re.S)}
tmpl=cards['f9-20250618-starlink-10-18']
for s in new:
    d=doc(s); m=d['meta']
    ts=[t for v in d['vehicles'].values() for t in v['t'] if t is not None]
    mq=ev(d,'max_q')
    st=d['anomalies'].get('status')
    status='flagged' if st=='flagged' else 'not_fully_assessed'
    label='Flagged' if st=='flagged' else 'Not Fully Assessed'
    title=m['title']
    site=m['site']['name']
    reg=region(site)
    year=m['launch_utc'][:4]
    search=' '.join([s, title.lower(), 'falcon 9', site.lower(), reg.lower(), m['launch_utc'][:10], year, label.lower()])
    kv=('<div><span>Max Q (derived)</span>%d kPa (%s)</div>'%(int(hu(hu(mq['value'],1))), clock(mq['t']))) if mq else '<div><span>Max Q (derived)</span>--</div>'
    c=('<article class="card" data-id="%s" data-vehicle="falcon" data-site="%s" data-year="%s" data-status="%s" data-search="%s">\n'
       '  <div class="kicker"><span class="badge ">FALCON 9</span><span class="badge tag-withheld">%s</span></div>\n'
       '  <h3><a href="/flights/%s/">%s</a></h3>\n'
       '  <div class="meta">%s | T+00:00:00 to %s</div>\n'
       '  <div class="kv">\n    %s\n  </div>\n'
       '  <div class="actions">\n'
       '    <a class="btn primary" href="/?flight=%s&amp;cam=chase&amp;speed=1">3D Replay</a>\n'
       '    <a class="btn" href="/?flight=%s&amp;speed=1">3D Globe</a>\n'
       '    <a class="btn" href="/flights/%s/">Report</a>\n'
       '    <a class="btn dl" href="/flights/%s/telemetry.csv" download="%s-telemetry.csv">CSV</a>\n'
       '    <a class="btn" href="/compare/?a=%s&amp;b=f9b">Compare</a>\n'
       '  </div>\n</article>') % (s, reg, year, status, esc(search), label, s, esc(title), esc(site), clock(max(ts)-min(ts)) if min(ts)==0 else clock(max(ts)), kv, s, s, s, s, s, s)
    cards[s]=c
first=h.index('<article class="card"')
last=h.rindex('</article>')+len('</article>')
prefix=h[:first]; suffix=h[last:]
missing=[n for n in order if n not in cards and n not in ('apollo11','artemis1')]
assert not missing, missing
body=''.join(cards[n] for n in order if n in cards)
out=prefix+body+suffix
out=out.replace('Browse 187 webcast-read launch telemetry replays (6 Starship, 179 Falcon 9,','Browse %d webcast-read launch telemetry replays (6 Starship, %d Falcon 9,'%(W,F))
out=out.replace('Catalog of 187 Starship','Catalog of %d Starship'%W)
out=out.replace('<div class="lbl">Webcast Reports</div><div class="val">187</div><div class="note">Plus 2 NASA in 3D (189 total)</div>','<div class="lbl">Webcast Reports</div><div class="val">%d</div><div class="note">Plus 2 NASA in 3D (%d total)</div>'%(W,T))
out=out.replace('<div class="lbl">Falcon 9</div><div class="val">179</div>','<div class="lbl">Falcon 9</div><div class="val">%d</div>'%F)
out=out.replace('Showing 187 of 187 flights','Showing %d of %d flights'%(W,W))
out=out.replace('(0 of 187 currently pass all criteria','(0 of %d currently pass all criteria'%W)
assert len(re.findall(r'<article class="card"',out))==W, len(re.findall(r'<article class="card"',out))
open(S+'flights/index.html','w',encoding='utf-8').write(out)
print('catalog cards', W)

# ---- api
raw=open(S+'api/flights.json',encoding='utf-8').read()
api=json.loads(raw)
have={f['id'] for f in api['flights']}
byid={f['id']:f for f in api['flights']}
for s in new:
    d=doc(s); m=d['meta']
    ts=[t for v in d['vehicles'].values() for t in v['t'] if t is not None]
    alt=max(x for v in d['vehicles'].values() for x in v['alt_km'] if x is not None)
    spd=max(x for v in d['vehicles'].values() for x in v['speed_kmh'] if x is not None)
    mq=ev(d,'max_q'); meco=ev(d,'meco','stage1'); seco=ev(d,'seco')
    apo=ev(d,'apogee','stage2') or ev(d,'apogee','stage1')
    a=d.get('anomalies') or {}
    flags=a.get('flags') or []
    st,label=('flagged','Flagged') if a.get('status')=='flagged' else ('not_fully_assessed','Not Fully Assessed')
    f={"id": s, "name": m['title'], "vehicle": "Falcon 9", "family": "falcon", "provider": "SpaceX",
       "launch_site": m['site']['name'], "site_region": region(m['site']['name']), "date": m['launch_utc'][:10], "year": int(m['launch_utc'][:4]),
       "launch_utc": m['launch_utc'], "launch_utc_precision": m['launch_utc_precision'], "launch_utc_display": m['launch_utc_display'],
       "provenance": "public_webcast_ocr", "verification_status": st, "verification_label": label, "anomalies_status": a.get('status'),
       "high_confidence_flags": sum(1 for x in flags if (x.get('n') or 0)>=5), "profile_differences_low_conf": sum(1 for x in flags if (x.get('n') or 0)<5),
       "source_proof": False, "source_proof_score": None,
       "duration_s": int(round(max(ts)-min(ts))), "peak_altitude_km": hu(alt,1), "peak_speed_kmh": hu(spd,0),
       "milestones": {"max_q_t_s": mq['t'] if mq else None, "max_q_kpa": hu(mq['value'],1) if mq else None, "max_q_tag": 'derived' if mq else 'withheld',
          "meco_t_s": meco['t'] if meco and not meco.get('bound') else None, "meco_speed_kmh": meco['value'] if meco and not meco.get('bound') else None, "meco_tag": 'detected' if meco and not meco.get('bound') else 'not_reported',
          "seco_t_s": seco['t'] if seco else None, "seco_speed_kmh": seco['value'] if seco else None, "seco_tag": 'detected' if seco else 'not_reported',
          "apogee_t_s": apo['t'], "apogee_km": apo['value'], "apogee_tag": 'lower_bound' if apo.get('bound') else 'detected'},
       "report_url": "https://flightreplay.org/flights/%s/"%s, "viewer_url": "https://flightreplay.org/?flight=%s"%s,
       "csv_url": "https://flightreplay.org/flights/%s/telemetry.csv"%s, "json_url": "https://flightreplay.org/data/%s.json"%s,
       "youtube_video_id": sources[s]['video_id'], "baseline_n": a.get('family_baseline_n'), "source_channel": sources[s]['channel'], "ship_catch": None}
    byid[s]=f
api_ids=[f['id'] for f in api['flights']]
# api order follows index order for catalog flights
neworder=[n for n in order if n in byid]
extra=[i for i in api_ids if i not in neworder]
assert not extra, extra
api['flights']=[byid[n] for n in neworder]
api['count']=len(api['flights'])
api['source_note']=api['source_note'].replace('187 webcast-read flights','%d webcast-read flights'%W)
open(S+'api/flights.json','w',encoding='utf-8').write(json.dumps(api,indent=2,ensure_ascii=False)+('\n' if raw.endswith('\n') else ''))
print('api', api['count'])

# ---- sitemap
sm=open(S+'sitemap.xml',encoding='utf-8').read()
today=datetime.date.today().isoformat()
for s in new:
    loc='https://flightreplay.org/flights/%s/'%s
    if loc not in sm:
        sm=sm.replace('</urlset>','  <url><loc>%s</loc><lastmod>%s</lastmod><priority>0.8</priority></url>\n</urlset>'%(loc,today))
open(S+'sitemap.xml','w',encoding='utf-8').write(sm)
print('sitemap locs', sm.count('<loc>'))

# ---- llms.txt
lm=open(S+'llms.txt',encoding='utf-8').read().split('\n')
def plain(t): return t.replace(' UTC)',' )').replace(' )',')')
listed=set()
for n in order:
    pass
# catalog list: lines "- [" ; csv list lines "- " not "- ["
cat_idx=[i for i,l in enumerate(lm) if l.startswith('- [') and '/flights/' in l]
csv_start=[i for i,l in enumerate(lm) if l.startswith('## CSV Downloads')][0]
csv_idx=[i for i,l in enumerate(lm) if i>csv_start and l.startswith('- ') and not l.startswith('- [') and '/telemetry.csv' in l]
def slug_of(l):
    m=re.search(r'/flights/([^/)]+)/',l); return m.group(1) if m else None
cat_lines={slug_of(lm[i]):lm[i] for i in cat_idx}
csv_lines={slug_of(lm[i]):lm[i] for i in csv_idx}
for s in new:
    d=doc(s); m=d['meta']
    t=plain(m['title'])
    mq=ev(d,'max_q'); meco=ev(d,'meco','stage1')
    parts=['FALCON 9 from %s'%m['site']['name']]
    if mq: parts.append('Max Q %.1f kPa (%s)'%(hu(mq['value'],1), clock(mq['t'])))
    if meco and not meco.get('bound'): parts.append('MECO %s km/h (%s)'%('{:,}'.format(int(hu(meco['value']))), clock(meco['t'])))
    cat_lines[s]='- [%s](https://flightreplay.org/flights/%s/): %s. [Chase Sim](https://flightreplay.org/?flight=%s&cam=chase&speed=1)'%(t,s,', '.join(parts),s)
    csv_lines[s]='- %s: https://flightreplay.org/flights/%s/telemetry.csv'%(t,s)
cat_order=[n for n in order if n in cat_lines]
csv_order=[n for n in order if n in csv_lines]
print('llms catalog lines', len(cat_idx), 'csv lines', len(csv_idx), 'after', len(cat_order), len(csv_order))
# check existing catalog order equals index order
print('existing cat order matches index', [slug_of(lm[i]) for i in cat_idx]==[n for n in order if n in live_names and n in cat_lines])
newlm=lm[:cat_idx[0]]+[cat_lines[n] for n in cat_order]+lm[cat_idx[-1]+1:]
# recompute csv positions
csv_start=[i for i,l in enumerate(newlm) if l.startswith('## CSV Downloads')][0]
csv_idx=[i for i,l in enumerate(newlm) if i>csv_start and l.startswith('- ') and not l.startswith('- [') and '/telemetry.csv' in l]
newlm=newlm[:csv_idx[0]]+[csv_lines[n] for n in csv_order]+newlm[csv_idx[-1]+1:]
txt='\n'.join(newlm)
txt=txt.replace('## Webcast Telemetry Catalog (187 webcast-read flights; plus 2 NASA flight-report replays Artemis I and Apollo 11 in the 3D viewer, 189 total)',
                '## Webcast Telemetry Catalog (%d webcast-read flights; plus 2 NASA flight-report replays Artemis I and Apollo 11 in the 3D viewer, %d total)'%(W,T))
open(S+'llms.txt','w',encoding='utf-8').write(txt)

# ---- homepage counts
hp=open(S+'index.html',encoding='utf-8').read()
hp2=hp.replace('187 webcast-read flights','%d webcast-read flights'%W).replace('189 flights total','%d flights total'%T).replace('189 Flights','%d Flights'%T)
hp2=hp2.replace('for 189 flights across','for %d flights across'%T).replace('Covers 189 flights','Covers %d flights'%T)
open(S+'index.html','w',encoding='utf-8').write(hp2)
print('homepage 189 left', hp2.count('189'), '187 left', hp2.count('187'))
