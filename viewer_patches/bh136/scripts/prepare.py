import json,re,datetime,os
W='/workspace/bh136-work/'
S=W+'stage_site/'
idx=json.load(open(S+'data/index.json'))
existing={f['name'] for f in idx}
q=json.load(open('/workspace/flight-replay-archive/recovery_89/f9_early2025_queue_status.json'))
new=sorted(k for k,v in q['results'].items() if v.get('status')=='pass' and k not in existing)
man={f['slug']:f for f in json.load(open('/workspace/flight-replay-archive/wave2_manifest.json'))['flights']}
sites={'slc40':'SLC-40, Cape Canaveral','lc39a':'LC-39A, Kennedy','slc4e':'SLC-4E, Vandenberg'}
rows=[]
for l in open('/workspace/bh129-work/gcat_launch.tsv',errors='replace'):
 if l.startswith('#'):continue
 p=[x.strip() for x in l.rstrip('\n').split('\t')]
 if len(p)>15 and 'Falcon 9' in p[3]:rows.append(p)
allg={}
for s in sorted(set(new+json.load(open('/workspace/bh135-work/added.json')))):
 m=man[s]
 d=datetime.datetime.fromisoformat(m['launch_utc'].replace('Z','+00:00'))
 best=[]
 for p in rows:
  for fmt in ['%Y %b %d %H%M:%S','%Y %b %d %H%M']:
   try:
    gd=datetime.datetime.strptime(p[2],fmt).replace(tzinfo=datetime.timezone.utc)
    break
   except ValueError:gd=None
  if gd and abs((gd-d).total_seconds())<=3600:
   best.append(p)
 if len(best)!=1:
  raise SystemExit(f'GCAT match failed {s}: {[(p[0],p[2],p[8]) for p in best]}')
 p=best[0]
 allg[s]=(p[0],p[2],sites[m['site']])
 print(s,allg[s],p[8])
json.dump(allg,open(W+'gcat.json','w'),indent=1)

b=open(W+'build_bh136.py').read()
b=b.replace('/workspace/bh135-work/','/workspace/bh136-work/')
b=b.replace('20261229f','20261229g').replace('20261229e','20261229f')
a=b.index('GCAT = ');z=b.index('\nADDED =',a)
b=b[:a]+"GCAT = json.load(open(W + 'gcat.json'))\nGCAT = {k: v for k, v in GCAT.items() if k not in {e['name'] for e in json.load(open(S + 'data/index.json'))}}"+b[z:]
a=b.index('SOURCE_OVERRIDES = ');z=b.index('\ndef g_series',a)
b=b[:a]+'SOURCE_OVERRIDES = {}\n'+b[z:]
for slug in new:
 p='/workspace/flight-replay-archive/recovery_89/runs/'+slug+'/'
 assert os.path.exists(p+'telemetry.json') and os.path.exists(p+'insights.json'),p
 print('audit',slug,json.dumps(q['results'][slug].get('audit')))
compile(b,W+'build_bh136.py','exec')
open(W+'build_bh136.py','w').write(b)

c=open(W+'catalog.py').read()
for a0,b0 in [('/workspace/bh135-work/','/workspace/bh136-work/'),('273','282'),('275','284'),('231','240')]:
 c=c.replace(a0,b0)
print([l for l in c.splitlines() if l.startswith('W=') or 'S=' in l or "replace('Browse" in l][:6])
compile(c,W+'catalog.py','exec')
open(W+'catalog.py','w').write(c)

p=open(W+'precheck.py').read()
p=p.replace('/workspace/bh135-work/','/workspace/bh136-work/')
p=p.replace('275 + len(added)','284 + len(added)').replace('273 + len(added)','282 + len(added)').replace('279 + len(added)','288 + len(added)')
p=p.replace('v=20261229f','v=20261229g').replace('v=20261229e','v=20261229f')
a=p.index('test_flights = ');z=p.index('\n',a)
p=p[:a]+'test_flights = '+json.dumps(['f9-20250314-crew-10','rl-20261114-the-mountain-god-rises']+new[:3])+p[z:]
open(W+'precheck.py','w').write(p)
print('new',new)
