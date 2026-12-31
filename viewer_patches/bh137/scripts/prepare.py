import json,datetime,os
W='/workspace/bh137-work/'
S=W+'stage_site/'
SNAP=W+'runs_snapshot/'
idx=json.load(open(S+'data/index.json'))
existing={f['name'] for f in idx}
q=json.load(open('/workspace/flight-replay-archive/recovery_89/f9_early2025_queue_status.json'))
cands=sorted(s for s in os.listdir(SNAP) if s in q['results'] and q['results'][s]['status']=='pass' and s not in existing)
HOLD={'f9-20250331-starlink-6-80':'Telemetry starts at T+116 (no readings from liftoff through Max Q); MECO and Max Q not reported; stage1 speed marked offset from T+440'}
new=[s for s in cands if s not in HOLD]
man={f['slug']:f for f in json.load(open('/workspace/flight-replay-archive/wave2_manifest.json'))['flights']}
sites={'slc40':'SLC-40, Cape Canaveral','lc39a':'LC-39A, Kennedy','slc4e':'SLC-4E, Vandenberg'}
rows=[]
for l in open('/workspace/bh129-work/gcat_launch.tsv',errors='replace'):
 if l.startswith('#'):continue
 p=[x.strip() for x in l.rstrip('\n').split('\t')]
 if len(p)>15 and 'Falcon 9' in p[3]:rows.append(p)
allg={}
for s in new:
 m=man[s]
 d=datetime.datetime.fromisoformat(m['launch_utc'].replace('Z','+00:00'))
 best=[]
 for p in rows:
  gd=None
  for fmt in ['%Y %b %d %H%M:%S','%Y %b %d %H%M']:
   try: gd=datetime.datetime.strptime(p[2],fmt).replace(tzinfo=datetime.timezone.utc);break
   except ValueError: pass
  if gd and abs((gd-d).total_seconds())<=3600: best.append(p)
 if len(best)!=1: raise SystemExit(f'GCAT match failed {s}')
 p=best[0]
 pads={('CC','LC40'):'slc40',('KSC','LC39A'):'lc39a',('VSFBS','SLC4E'):'slc4e'}
 assert pads[(p[11],p[12])]==m['site'], (s,p[11],p[12],m['site'])
 gd=p[2]
 # GCAT date 'YYYY Mon DD HHMM[:SS]'
 tpart=gd.split()[-1]
 hh,mm=tpart[:2],tpart[2:4]; ss=tpart[5:7] if ':' in tpart else None
 iso=datetime.datetime.strptime(' '.join(gd.split()[:3]),'%Y %b %d').strftime('%Y-%m-%d')+'T'+hh+':'+mm+':'+(ss or '00')+'Z'
 allg[s]={'tag':p[0],'gdate':gd,'site':sites[m['site']],'launch_utc':iso,'precision':'second' if ss else 'minute'}
 print(s,allg[s],'manifest',m['launch_utc'])
json.dump(allg,open(W+'gcat.json','w'),indent=1)
json.dump(new,open(W+'planned.json','w'),indent=1)
json.dump(HOLD,open(W+'held.json','w'),indent=1)
print('new',len(new),new)
