
import json,os,math,collections,glob
B='/workspace/flight-replay-archive'; D='/workspace/flight-replay-pages-deploy'
def stats(path):
    t=json.load(open(path)); out={}
    for vn,v in t['vehicles'].items():
        n=len(v['t']); 
        nul={k:sum(1 for x in v[k] if x is None) for k in('t','alt_km','speed_kmh')}
        st=collections.Counter(v.get('alt_status',[])); 
        valid=[i for i in range(n) if v['alt_km'][i] is not None and v['speed_kmh'][i] is not None]
        out[vn]=dict(n=n,nul=nul,valid=len(valid),maxalt=max([v['alt_km'][i] for i in valid] or [0]),maxsp=max([v['speed_kmh'][i] for i in valid] or [0]),st=dict(st))
    return t,out
print('WAVE1 deployed sample')
idx=json.load(open(D+'/data/index.json'))
c=0
for e in idx:
    if not e['name'].startswith('f9-2026'): continue
    t,o=stats(D+'/data/'+e['file']); 
    c+=1
    if c<=6: print(e['name'],json.dumps(o)[:500])
print('WAVE2')
for slug in ['f9-20251217-starlink-15-13','f9-20250910-sda-tranche-1-transport-layer-b','f9-20251102-bandwagon-4']:
    t,o=stats(B+'/wave2_runs/'+slug+'/telemetry.json'); print(slug,json.dumps(o)[:700])

