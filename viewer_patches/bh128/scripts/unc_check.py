import json,math,sys
sys.path.insert(0,'/workspace/flight-replay-r3/scripts')
L='/workspace/bh128-work/live_base/site/data/'
B='/workspace/flight-replay-archive/wave2_runs/'
snap=json.load(open('/workspace/flight-replay-r3/viewer_patches/bh128/snapshot_clean.json'))
def g_series(doc, vid):
    v=doc['vehicles'].get(vid)
    if not v: return {}
    return {int(round(t)):g for t,g in zip(v['t'], v.get('proper_g') or [])}
def cutoff(doc, ev):
    if ev.get('bound'): return None
    lo=0.6 if ev['key']=='meco' else 0.25
    g=g_series(doc, ev['vehicle']); t=int(round(ev['t']))
    for k in range(t,t+60):
        if k not in g or g[k] is None: return None
        if g[k]<lo: return max(1,k-t)
    return None
def maxq(ev):
    w=ev.get('window')
    if not w: return 1
    t=ev['t']
    return max(1,int(math.ceil(max(t-w[0], w[1]-t))))
mism=0; tot=0
for s in snap['clean_in_site']:
    live=json.load(open(L+s+'.json')); run=json.load(open(B+s+'/telemetry.json'))
    for ea,eb in zip(live['events'], run['events']):
        tot+=1
        k=eb['key']
        if k in ('liftoff','apogee'):
            pred=(1,'1 Hz overlay sampling')
        elif k=='max_q':
            pred=(maxq(eb),"largest distance from the window midpoint to an edge of this flight's >=99 percent peak window, at least 1 s")
        elif k in ('meco','seco'):
            u=cutoff(run,eb)
            pred=(u,'seconds from this time until derived proper g falls below the cutoff threshold') if u is not None else ((None,'lower bound: the cutoff is at or after this time') if eb.get('bound') else (None,None))
        else:
            pred=(None,None)
        got=(ea.get('time_uncertainty_s'), ea.get('time_uncertainty_basis'))
        if pred!=got:
            mism+=1; print('MISMATCH',s,k,pred,got, 'bound' if eb.get('bound') else '')
print('events',tot,'mismatch',mism)
