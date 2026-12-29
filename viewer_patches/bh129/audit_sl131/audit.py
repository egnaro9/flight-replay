# BH-128 copy of bh99/tools/audit.py (same checks as bh79). Changes: reads the status snapshot,
# checks duplicates against the live site copy, writes only into viewer_patches/bh128.
import json,os,math,sys,re
B='/workspace/bh129-work/audit_sl131'; D='/workspace/bh128-work/stage_site'
H='/workspace/bh129-work/audit_sl131'
s=json.load(open(H+'/wave2_status_snapshot.json'))['flights']
man={f['slug']:f for f in json.load(open('/workspace/flight-replay-archive/wave2_manifest.json'))['flights']}
idx=json.load(open(D+'/data/index.json')); names={e['name'] for e in idx}
files=set(os.listdir(D+'/data'))
def bad(x):
    return isinstance(x,float) and (math.isnan(x) or math.isinf(x))
res={}
for slug,st in s.items():
    if st['status'] not in('clean','review'): continue
    r={'status':st['status'],'issues':[],'warn':[]}
    d=f'{B}/wave2_runs/{slug}'
    try:
        t=json.load(open(d+'/telemetry.json')); ins=json.load(open(d+'/insights.json'))
    except Exception as e:
        r['issues'].append('load:'+repr(e)); res[slug]=r; continue
    if t.get('schema')!='flightreplay/1': r['issues'].append('schema')
    m=t.get('meta',{})
    if m.get('name')!=slug: r['issues'].append('meta.name %s'%m.get('name'))
    if not m.get('title'): r['issues'].append('no title')
    if slug in names or slug+'.json' in files: r['issues'].append('duplicate id in deploy')
    if ins.get('schema') is None or ins.get('name')!=slug: r['issues'].append('insights name/schema')
    if not t.get('vehicles'): r['issues'].append('no vehicles')
    mx_alt=0;mx_sp=0;dur=0;nn=0
    for vn,v in t.get('vehicles',{}).items():
        for k in('t','alt_km','speed_kmh'):
            if not v.get(k): r['issues'].append(f'{vn}.{k} empty')
        n=len(v.get('t',[]))
        for k,a in v.items():
            if isinstance(a,list):
                if len(a)!=n: r['issues'].append(f'{vn}.{k} len {len(a)}!={n}')
        for k in('t','alt_km','speed_kmh'):
            a=v.get(k) or []
            nn+=sum(1 for x in a if x is None or bad(x))
        a=[x for x in v.get('alt_km',[]) if isinstance(x,(int,float)) and not bad(x)]
        sp=[x for x in v.get('speed_kmh',[]) if isinstance(x,(int,float)) and not bad(x)]
        tt=[x for x in v.get('t',[]) if isinstance(x,(int,float)) and not bad(x)]
        if a: mx_alt=max(mx_alt,max(a))
        if sp: mx_sp=max(mx_sp,max(sp))
        if tt:
            dur=max(dur,max(tt))
            if any(tt[i]>tt[i+1] for i in range(len(tt)-1)): r['issues'].append(f'{vn} t not monotonic')
        if a and min(a)< -1: r['issues'].append(f'{vn} alt<-1')
    r['nulls']=nn
    if nn: r['warn'].append(f'{nn} null/nan in t/alt/speed')
    r.update(max_alt=round(mx_alt,1),max_sp=round(mx_sp),dur=round(dur),family=m.get('family'),n_veh={k:len(v.get('t',[])) for k,v in t.get('vehicles',{}).items()},
      tb=st.get('timebase_severity'),anom=st.get('anomaly_status'),n_warn=st.get('n_warnings'),n_ev=st.get('n_events'),attempts=st.get('attempts'),
      title=m.get('title'),sha=ins.get('telemetry_sha256'))
    res[slug]=r
json.dump(res,open(H+'/audit_raw.json','w'),indent=1)
import collections
print(len(res), collections.Counter((r['status'],r.get('family')) for r in res.values()))
for slug,r in sorted(res.items()):
    print(slug,r['status'],r.get('family'),'alt',r.get('max_alt'),'sp',r.get('max_sp'),'dur',r.get('dur'),r.get('n_veh'),r.get('tb'),r.get('anom'),r.get('n_warn'),r['issues'],r['warn'])
