# BH-128 copy of bh99/tools/strict.py (identical checks to bh79/tools/strict.py). Output goes to bh128.
import json,os,math,collections
B='/workspace/flight-replay-archive'
H='/workspace/flight-replay-r3/viewer_patches/bh128'
res=json.load(open(H+'/audit_raw.json'))
out={}
def ok(x): return isinstance(x,(int,float)) and not (isinstance(x,float) and (math.isnan(x) or math.isinf(x)))
for slug,r in res.items():
    f={'status':r['status'],'fail':list(r['issues']),'note':[]}
    d=f'{B}/wave2_runs/{slug}'
    if r['issues']: out[slug]=f; continue
    t=json.load(open(d+'/telemetry.json')); ins=json.load(open(d+'/insights.json'))
    V=t['vehicles']
    m={}
    for vn,v in V.items():
        T=v['t'];A=v['alt_km'];S=v['speed_kmh']
        n=len(T)
        win=[i for i in range(n) if T[i] is not None and -5<=T[i]<=700]
        valid=[i for i in win if ok(A[i]) and ok(S[i])]
        vf=len(valid)/max(1,len(win))
        mxa=max([A[i] for i in valid] or [0]); mxs=max([S[i] for i in valid] or [0])
        jumps=0;worst=0
        for a,b in zip(valid,valid[1:]):
            dt=T[b]-T[a]
            if 0<dt<=1.5:
                dv=abs(S[b]-S[a])/dt
                worst=max(worst,dv)
                if dv>1500: jumps+=1
        # alt/speed drops
        m[vn]=dict(n=n,win=len(win),vf=round(vf,2),mxa=mxa,mxs=mxs,jumps=jumps,worst=round(worst))
    f['m']=m
    s1=m.get('stage1'); s2=m.get('stage2')
    if not s1: f['fail'].append('no stage1')
    else:
        if s1['vf']<0.75: f['fail'].append(f"stage1 valid {s1['vf']}")
        if not(60<=s1['mxa']<=160): f['fail'].append(f"stage1 maxalt {s1['mxa']}")
        if not(3500<=s1['mxs']<=10000): f['fail'].append(f"stage1 maxspeed {s1['mxs']}")
        if s1['jumps']>2: f['fail'].append(f"stage1 speed jumps {s1['jumps']}")
    if s2:
        if s2['vf']<0.75: f['fail'].append(f"stage2 valid {s2['vf']}")
        if s2['mxs']<24000: f['fail'].append(f"stage2 maxspeed {s2['mxs']}")
        if not(100<=s2['mxa']<=500): f['fail'].append(f"stage2 maxalt {s2['mxa']}")
        if s2['jumps']>2: f['fail'].append(f"stage2 speed jumps {s2['jumps']} worst {s2['worst']}")
    else: f['note'].append('stage1 only')
    ev={e.get('kind') or e.get('name') for e in t.get('events',[])}
    f['ev']=sorted(str(x) for x in ev)[:12]
    oc=ins.get('overlay_checks'); f['overlay']=json.dumps(oc)[:160] if oc else None
    f['orbit_truth']=json.dumps(ins.get('orbit_truth'))[:140]
    if 'warnings' in t:
        w=[x for x in t['warnings'] if 'swap' in x or 'implaus' in x or 'wrong' in x]
        if w: f['note'].append('warnings:'+'; '.join(w)[:300])
    out[slug]=f
json.dump(out,open(H+'/audit_strict.json','w'),indent=1)
for slug,f in sorted(out.items()):
    print(slug[:44].ljust(44),f['status'][:3],'FAIL' if f['fail'] else 'ok  ',f['fail'],f['note'], {k:(v['vf'],v['mxs'],v['worst']) for k,v in f.get('m',{}).items()} if f['fail'] or f['note'] else '')
