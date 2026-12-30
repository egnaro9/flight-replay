#!/workspace/flight-replay/venv/bin/python3
import json, os, re, collections, html, csv, filecmp
S='/workspace/bh141-work/stage_site/'
B='/workspace/bh140-work/stage_site/'
idx=json.load(open(S+'data/index.json'))
api=json.load(open(S+'api/flights.json'))
ap={f['id']:f for f in api['flights']}
cards={m.group(1):m.group(0) for m in re.finditer(r'<article class="card" data-id="([^"]+)".*?</article>',open(S+'flights/index.html').read(),re.S)}
added=json.load(open('/workspace/bh141-work/added.json'))
fam=collections.Counter(e['family'] for e in idx)
bad=[]; summary=collections.Counter()
for e in idx:
 f=e['name']; d=json.load(open(S+'data/'+e['file'])); an=d.get('anomalies') or {}
 if f not in ap: continue
 a=ap[f]
 h=open(S+'flights/'+f+'/index.html').read()
 c=cards.get(f,'')
 m=re.search(r'Status:\s*<strong>([^<]+)</strong>\.\s*Family baseline size:\s*<strong>N=(\d+)</strong>',h)
 bn=an.get('family_baseline_n')
 expect=0 if e['family'] in ('electron','newglenn') else fam[e['family']]-1
 vals=(an.get('status'),a.get('anomalies_status'))
 labels={e.get('verification_label'),a.get('verification_label')}
 cs=re.search(r'data-status="([^"]+)"',c)
 problems=[]
 if vals[0]!=vals[1]:problems.append(('status',vals))
 if len(labels)!=1:problems.append(('labels',labels))
 if bn!=expect or a.get('baseline_n')!=bn:problems.append(('baseline',bn,a.get('baseline_n'),expect))
 if not m or m.group(1)!=a.get('verification_label') or int(m.group(2))!=bn:problems.append(('report',m.groups() if m else None))
 if not cs or cs.group(1)!=e.get('verification_status'):problems.append(('card',cs.group(1) if cs else None,e.get('verification_status')))
 if e['family'] in ('electron','newglenn') and (an.get('baseline')!='none' or an.get('status')!='incomplete'):problems.append(('none baseline',an))
 if problems:bad.append((f,problems))
 summary[(e['family'],an.get('status'),bn)]+=1
print('families',dict(fam))
for k,v in sorted(summary.items(),key=str):print(k,v)
print('inconsistencies',len(bad),bad[:10])
assert not bad
assert len(cards)==len(ap)==api['count']
assert filecmp.cmp(S+'data/ss16.json',B+'data/ss16.json',shallow=False)
assert filecmp.cmp(S+'0b161ec8a737edbe715b715d3d2864c5.txt',B+'0b161ec8a737edbe715b715d3d2864c5.txt',shallow=False)
for f in added:
 d=json.load(open(S+'data/'+f+'.json'))
 h=open(S+'flights/'+f+'/index.html').read()
 txt=re.sub(r'<script.*?<\/script>|<style.*?</style>','',h,flags=re.S)
 txt=html.unescape(re.sub('<[^>]+>',' ',txt))
 txt=re.sub(r'\s+',' ',txt)
 print('=== ',f)
 i=txt.find(d['meta']['title'],txt.find('<body') if '<body' in txt else 0)
 # print hero onward
 hs=h.index('<section class="hero"'); he=h.index('<h2>Download telemetry')
 frag=h[hs:he]
 print(re.sub(r'\s+',' ',html.unescape(re.sub('<[^>]+>',' ',frag))))
 print('CSV baseline',[(r['t_s'],r['stage'],r['video_t_s']) for r in list(csv.DictReader(open(S+'flights/'+f+'/telemetry.csv')))[:1]])
 rows=list(csv.DictReader(open(S+'flights/'+f+'/telemetry.csv')))
 print('csv rows',len(rows),'tainted',collections.Counter(r['tainted'] for r in rows),'blank',sum(1 for r in rows if not r['video_t_s'] or not r['provenance']))
 for token in ['\u2013','\u2014']:
  if token in txt: print('DASH in new page',f)
# leftover old counts
for fn in ['index.html','flights/index.html','404.html','llms.txt','api/flights.json']:
 t=open(S+fn).read()
 if fn=='flights/index.html':
  t=re.sub(r'<article class="card".*?</article>','',t,flags=re.S)
 hits=sorted(set(m.group(0) for m in re.finditer(r'.{0,35}\b(?:321|323|279|278)\b.{0,35}',t)))
 if hits:print('OLD COUNT?',fn,hits[:12])
print('CONSISTENCY OK')
