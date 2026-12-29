import json, math
L='/workspace/bh128-work/live_base/site/'
snap=json.load(open('/workspace/flight-replay-r3/viewer_patches/bh128/snapshot_clean.json'))
api={f['id']:f for f in json.load(open(L+'api/flights.json'))['flights']}
def hu(x,d=0):
    f=10**d
    return math.copysign(math.floor(abs(x)*f+0.5)/f,x)
bad=0
for s in snap['clean_in_site']:
    d=json.load(open(L+'data/'+s+'.json'))
    f=api[s]
    ev=lambda k,veh=None: next((e for e in d['events'] if e['key']==k and (veh is None or e['vehicle']==veh)), None)
    ts=[t for v in d['vehicles'].values() for t in v['t'] if t is not None]
    alt=max(x for v in d['vehicles'].values() for x in v['alt_km'] if x is not None)
    spd=max(x for v in d['vehicles'].values() for x in v['speed_kmh'] if x is not None)
    mq=ev('max_q'); meco=ev('meco','stage1'); seco=ev('seco')
    apo=ev('apogee','stage2') or ev('apogee','stage1')
    pred=dict(duration_s=int(round(max(ts)-min(ts))), peak_altitude_km=hu(alt,1), peak_speed_kmh=hu(spd,0),
        date=d['meta']['launch_utc'][:10], launch_site=d['meta']['site']['name'], name=d['meta']['title'])
    ms=dict(max_q_t_s=mq['t'] if mq else None, max_q_kpa=hu(mq['value'],1) if mq else None, max_q_tag='derived' if mq else 'withheld',
        meco_t_s=meco['t'] if meco else None, meco_speed_kmh=meco['value'] if meco else None, meco_tag='detected' if meco else 'not_reported',
        seco_t_s=seco['t'] if seco else None, seco_speed_kmh=seco['value'] if seco else None, seco_tag='detected' if seco else 'not_reported',
        apogee_t_s=apo['t'], apogee_km=apo['value'], apogee_tag='lower_bound' if apo.get('bound') else 'detected')
    diffs={k:(v,f.get(k)) for k,v in pred.items() if v!=f.get(k)}
    md={k:(v,f['milestones'].get(k)) for k,v in ms.items() if v!=f['milestones'].get(k)}
    if diffs or md:
        bad+=1; print(s, diffs, md)
print('bad',bad)
