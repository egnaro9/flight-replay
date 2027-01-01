import shutil
import json, re, math, html, datetime
S='/workspace/bh141-work/stage_site/'
BASE='/workspace/bh140-work/stage_site/'
def hu(x,d=0):
    f=10**d
    return math.copysign(math.floor(abs(x)*f+0.5)/f,x)
def clock(t):
    t=int(round(t)); return 'T+%02d:%02d:%02d'%(t//3600,(t%3600)//60,t%60)
def esc(s): return html.escape(str(s),quote=False)
idx=json.load(open(S+'data/index.json'))
order=[e['name'] for e in idx]
added=json.load(open('/workspace/bh141-work/added.json'))
sources=json.load(open(S+'data/sources.json'))['flights']
W=321+len(added); T=323+len(added); F=279+sum(1 for s in added if s.startswith('f9-')); E=35+sum(1 for s in added if s.startswith('rl-'))
print('counts', W, T, F, E)
def doc(s): return json.load(open(S+'data/'+s+'.json'))
def ev(d,k): return next((e for e in d['events'] if e['key']==k), None)

h=open(S+'flights/index.html',encoding='utf-8').read()
cards={m.group(1):m.group(0) for m in re.finditer(r'<article class="card" data-id="([^"]+)".*?</article>',h,re.S)}
for s in added:
    d=doc(s); m=d['meta']
    electron=m['family']=='electron'
    ts=[t for v in d['vehicles'].values() for t in v['t'] if t is not None]
    mq=ev(d,'max_q'); seco=ev(d,'seco')
    st=d['anomalies'].get('status')
    status='flagged' if st=='flagged' else 'not_fully_assessed'
    label='Flagged' if st=='flagged' else 'Not Fully Assessed'
    title=m['title']; site=m['site']['name']
    reg=('Wallops Island' if 'Wallops' in site else 'Mahia Peninsula') if electron else ('Vandenberg' if 'Vandenberg' in site else 'Cape Canaveral')
    ng=m['family']=='newglenn'
    veh='newglenn' if ng else 'electron' if electron else 'falcon'
    badge='NEW GLENN' if ng else 'ELECTRON' if electron else 'FALCON 9'
    year=m['launch_utc'][:4]
    vname='new glenn' if ng else 'electron' if electron else 'falcon 9'
    search=' '.join([s, title.lower(), vname, site.lower(), reg.lower(), m['launch_utc'][:10], year, label.lower()])
    kv=('<div><span>Max Q (derived)</span>%d kPa (%s)</div>'%(int(hu(hu(mq['value'],1))), clock(mq['t']))) if mq else '<div><span>Max Q (derived)</span>--</div>'
    if (electron or ng) and seco:
        kv+='\n    <div><span>SECO</span>%s km/h (%s)</div>'%('{:,}'.format(int(hu(seco['value']))), clock(seco['t']))
    c=('<article class="card" data-id="%s" data-vehicle="%s" data-site="%s" data-year="%s" data-status="%s" data-search="%s">\n'
       '  <div class="kicker"><span class="badge ">%s</span><span class="badge tag-withheld">%s</span></div>\n'
       '  <h3><a href="/flights/%s/">%s</a></h3>\n'
       '  <div class="meta">%s | T+00:00:00 to %s</div>\n'
       '  <div class="kv">\n    %s\n  </div>\n'
       '  <div class="actions">\n'
       '    <a class="btn primary" href="/?flight=%s&amp;cam=chase&amp;speed=1">3D Replay</a>\n'
       '    <a class="btn" href="/?flight=%s&amp;speed=1">3D Globe</a>\n'
       '    <a class="btn" href="/flights/%s/">Report</a>\n'
       '    <a class="btn dl" href="/flights/%s/telemetry.csv" download="%s-telemetry.csv">CSV</a>\n'
       '    <a class="btn" href="/compare/?a=%s&amp;b=f9b">Compare</a>\n'
       '  </div>\n</article>') % (s, veh, reg, year, status, esc(search), badge, label, s, esc(title), esc(site), clock(max(ts)-min(ts)), kv, s, s, s, s, s, s)
    cards[s]=c
first=h.index('<article class="card"')
last=h.rindex('</article>')+len('</article>')
# The catalog includes NASA report and Shuttle flights. Preserve existing order
# and separators while inserting new flights beside their neighbors in the index.
_existing=[m for m in re.finditer(r'<article class="card" data-id="([^"]+)".*?</article>',h,re.S)]
_existing_ids=[m.group(1) for m in _existing]
assert len(_existing_ids)==len(set(_existing_ids)), 'duplicate catalog cards'
_known=set(_existing_ids)
assert all(n in set(order) for n in _existing_ids), 'existing catalog card missing from data index'
_before={}; _after={}
for s in order:
    if s not in added or s in _known:
        continue
    _pos=order.index(s)
    _next=next((n for n in order[_pos+1:] if n in _known),None)
    _prev=next((n for n in reversed(order[:_pos]) if n in _known),None)
    if _next is not None:
        _before.setdefault(_next,[]).append(cards[s])
    elif _prev is not None:
        _after.setdefault(_prev,[]).append(cards[s])
    else:
        raise AssertionError('catalog has no existing cards')
_parts=[]; _cursor=first
for _m in _existing:
    _parts.append(h[_cursor:_m.start()])
    _n=_m.group(1)
    _parts.extend(x+'\n' for x in _before.get(_n,[]))
    _parts.append(_m.group(0))
    _parts.extend('\n'+x for x in _after.get(_n,[]))
    _cursor=_m.end()
_parts.append(h[_cursor:last])
body=''.join(_parts)
out=h[:first]+body+h[last:]
out=out.replace('Browse 321 webcast-read launch telemetry replays (6 Starship, 279 Falcon 9, 35 Rocket Lab Electron,','Browse %d webcast-read launch telemetry replays (6 Starship, %d Falcon 9, %d Rocket Lab Electron,'%(W,F,E))
out=out.replace('Catalog of 321 Starship','Catalog of %d Starship'%W)
out=re.sub(r'<div class="lbl">Webcast Reports</div><div class="val">\d+</div><div class="note">Plus \d+ NASA in 3D \(\d+ total\)</div>','<div class="lbl">Webcast Reports</div><div class="val">%d</div><div class="note">Plus %d NASA in 3D (%d total)</div>'%(W,max(0,T-W),T),out,count=1)
out=out.replace('<div class="lbl">Falcon 9</div><div class="val">279</div>','<div class="lbl">Falcon 9</div><div class="val">%d</div>'%F)
out=out.replace('Showing 321 of 321 flights','Showing %d of %d flights'%(W,W))
out=out.replace('(0 of 321 currently pass all criteria','(0 of %d currently pass all criteria'%W)
out=out.replace(', 323 flights total. Filter by', ', %d flights total. Filter by'%T)
out=re.sub(r'(<span id="catalog-count"[^>]*>)Showing \d+ of \d+ flights(</span>)',
           lambda m: m.group(1)+'Showing %d of %d flights'%(T,T)+m.group(2),out)
_out_ids=re.findall(r'<article class="card" data-id="([^"]+)"',out)
assert len(_out_ids)==W+len([n for n in _existing_ids if n not in {f['id'] for f in json.load(open(S+'api/flights.json'))['flights']}]), 'unexpected catalog card count'
assert all(s in _out_ids for s in added) and all(n in _out_ids for n in _existing_ids)
open(S+'flights/index.html','w',encoding='utf-8').write(out)
print('cards', len(re.findall(r'<article class="card"',out)))

raw=open(S+'api/flights.json',encoding='utf-8').read()
api=json.loads(raw)
byid={f['id']:f for f in api['flights']}
for s in added:
    d=doc(s); m=d['meta']
    electron=m['family']=='electron'
    ts=[t for v in d['vehicles'].values() for t in v['t'] if t is not None]
    alt=max(x for v in d['vehicles'].values() for x in v['alt_km'] if x is not None)
    spd=max(x for v in d['vehicles'].values() for x in v['speed_kmh'] if x is not None)
    mq=ev(d,'max_q'); meco=ev(d,'meco'); seco=ev(d,'seco')
    apos=[e for e in d['events'] if e['key']=='apogee']
    apo=next((e for e in apos if e.get('vehicle')=='stage2'), apos[0])
    a=d.get('anomalies') or {}
    flags=a.get('flags') or []
    site=m['site']['name']
    byid[s]={"id": s, "name": m['title'], "vehicle": 'New Glenn' if m['family']=='newglenn' else 'Electron' if electron else 'Falcon 9', "family": m['family'], "provider": 'Blue Origin' if m['family']=='newglenn' else 'Rocket Lab' if electron else 'SpaceX',
       "launch_site": site, "site_region": ('Wallops Island' if 'Wallops' in site else 'Mahia Peninsula') if electron else ('Vandenberg' if 'Vandenberg' in site else 'Cape Canaveral'),
       "date": m['launch_utc'][:10], "year": int(m['launch_utc'][:4]),
       "launch_utc": m['launch_utc'], "launch_utc_precision": m['launch_utc_precision'], "launch_utc_display": m['launch_utc_display'],
       "provenance": "public_webcast_ocr", "verification_status": 'not_fully_assessed', "verification_label": 'Not Fully Assessed', "anomalies_status": a.get('status'),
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
api['flights']=[byid[n] for n in order if n in byid]
api['count']=len(api['flights'])
api['source_note']=api['source_note'].replace('321 webcast-read flights','%d webcast-read flights'%W)
open(S+'api/flights.json','w',encoding='utf-8').write(json.dumps(api,indent=2,ensure_ascii=False)+('\n' if raw.endswith('\n') else ''))
print('api', api['count'])

sm=open(S+'sitemap.xml',encoding='utf-8').read()
today=datetime.date.today().isoformat()
for s in added:
    loc='https://flightreplay.org/flights/%s/'%s
    if loc not in sm:
        sm=sm.replace('</urlset>','  <url><loc>%s</loc><lastmod>%s</lastmod><priority>0.8</priority></url>\n</urlset>'%(loc,today))
open(S+'sitemap.xml','w',encoding='utf-8').write(sm)
print('sitemap', sm.count('<loc>'))

lm=open(S+'llms.txt',encoding='utf-8').read().split('\n')
def plain(t): return t.replace(' UTC)',' )').replace(' )',')')
cat_idx=[i for i,l in enumerate(lm) if l.startswith('- [') and '/flights/' in l]
csv_start=[i for i,l in enumerate(lm) if l.startswith('## CSV Downloads')][0]
csv_idx=[i for i,l in enumerate(lm) if i>csv_start and l.startswith('- ') and not l.startswith('- [') and '/telemetry.csv' in l]
def slug_of(l):
    m=re.search(r'/flights/([^/)]+)/',l); return m.group(1) if m else None
cat_lines={slug_of(lm[i]):lm[i] for i in cat_idx}
csv_lines={slug_of(lm[i]):lm[i] for i in csv_idx}
for s in added:
    d=doc(s); m=d['meta']
    electron=m['family']=='electron'
    t=plain(m['title'])
    mq=ev(d,'max_q'); meco=ev(d,'meco')
    parts=[('BLUE ORIGIN NEW GLENN from ' if m['family']=='newglenn' else 'ROCKET LAB ELECTRON from ' if electron else 'FALCON 9 from ')+m['site']['name']]
    parts.append('Max Q %.1f kPa (%s)'%(hu(mq['value'],1), clock(mq['t'])) if mq else 'Max Q -- (--)')
    parts.append('MECO %s km/h (%s)'%('{:,}'.format(int(hu(meco['value']))), clock(meco['t'])) if meco and not meco.get('bound') else 'MECO -- (--)')
    cat_lines[s]='- [%s](https://flightreplay.org/flights/%s/): %s. [Chase Sim](https://flightreplay.org/?flight=%s&cam=chase&speed=1)'%(t,s,', '.join(parts),s)
    csv_lines[s]='- %s: https://flightreplay.org/flights/%s/telemetry.csv'%(t,s)
# Preserve existing llms.txt entries and their order.
def _insert_llms(lines, indices, mapping):
    old=[slug_of(lines[i]) for i in indices]
    known=set(old)
    before={}; tail=[]
    for s in order:
        if s not in added or s in known:
            continue
        pos=order.index(s)
        nxt=next((n for n in order[pos+1:] if n in known),None)
        if nxt is None:
            tail.append(mapping[s])
        else:
            before.setdefault(nxt,[]).append(mapping[s])
    result=[]
    for i in indices:
        n=slug_of(lines[i])
        result.extend(before.get(n,[]))
        result.append(lines[i])
    result.extend(tail)
    return lines[:indices[0]]+result+lines[indices[-1]+1:]

newlm=_insert_llms(lm,cat_idx,cat_lines)
csv_start=[i for i,l in enumerate(newlm) if l.startswith('## CSV Downloads')][0]
csv_idx=[i for i,l in enumerate(newlm) if i>csv_start and l.startswith('- ') and not l.startswith('- [') and '/telemetry.csv' in l]
newlm=_insert_llms(newlm,csv_idx,csv_lines)
txt='\n'.join(newlm)
txt=txt.replace('## Webcast Telemetry Catalog (321 webcast-read flights; plus 2 NASA flight-report replays Artemis I and Apollo 11 in the 3D viewer, 323 total)',
                '## Webcast Telemetry Catalog (%d webcast-read flights; plus 2 NASA flight-report replays Artemis I and Apollo 11 in the 3D viewer, %d total)'%(W,T))
open(S+'llms.txt','w',encoding='utf-8').write(txt)

hp=open(S+'index.html',encoding='utf-8').read()
hp=hp.replace('321 webcast-read flights','%d webcast-read flights'%W).replace('323 flights total','%d flights total'%T).replace('323 Flights','%d Flights'%T).replace('for 323 flights across','for %d flights across'%T).replace('Covers 323 flights','Covers %d flights'%T)
open(S+'index.html','w',encoding='utf-8').write(hp)
p404=open(S+'404.html',encoding='utf-8').read().replace('Open 3D Viewer (323 Flights)','Open 3D Viewer (%d Flights)'%T)
open(S+'404.html','w',encoding='utf-8').write(p404)
print('done')

# New Glenn count in catalog description; other counts are derived above.
p=S+'flights/index.html'
h=open(p,encoding='utf-8').read()
NG=sum(1 for e in idx if e['family']=='newglenn')
h=re.sub(r'\b\d+ Blue Origin New Glenn\)(,|)', lambda x: '%d Blue Origin New Glenn)'%NG + x.group(1), h)
open(p,'w',encoding='utf-8').write(h)
