import json,collections
REC='/workspace/flight-replay-archive/recovery_89/'
lp=REC+'LEDGER.json'
l=json.load(open(lp))
added=json.load(open('/workspace/bh137-work/added.json'))
g=json.load(open('/workspace/bh137-work/gcat.json'))
q=json.load(open(REC+'f9_early2025_queue_status.json'))
w=json.load(open(REC+'post_queue_waiter_status.json'))
for s in added:
  extra=''
  if s=='f9-20250401-fram2':
    extra='; azimuth corrected from 50 to 180 deg (polar launch due south from LC-39A) and ground track recomputed; launch time set to GCAT minute 2025-04-01 01:46 UTC instead of manifest 01:46:50Z'
  l[s].update(outcome='live (v=20261229h)',
    action=f"Re-extracted with 31px gauge fix in queue_f9_early2025.py; reran unchanged strict_bh128 (pass); in-flight timeline clean; GCAT {g[s]['tag']} {g[s]['gdate']}; source SPACE AFFAIRS; deployed in v=20261229h"+extra,
    next_step='done')
l['f9-20250331-starlink-6-80'].update(outcome='held_missing_early_ascent',
  action='Re-extracted with 31px gauge fix; passed strict_bh128, but saved readings start at T+116 (video t 780): no telemetry from liftoff through Max Q, MECO and Max Q not reported, stage1 speed marked offset from T+440',
  next_step='Find a replacement copy of Starlink 6-80 whose overlay shows the ascent from liftoff, re-extract and verify under the unchanged strict bar')
l['f9-20250422-bandwagon-3'].update(outcome='held_strict_fail',
  action='Diagnosed: stage 2 altitude passes the extractor ceiling H_MAX_KM=450 at T+419 (raw 451 km), so later altitudes are dropped; the model extrapolates 30 s to T+448 and the strict audit, which needs both speed and altitude, sees stage2 max speed 15374 km/h at T+448. Saved raw readings continue to the end of the video at T+545: stage2 speed 22362 km/h, altitude 568 km. Restoring them would still fail strict_bh128 (stage2 maxspeed below 24000 and maxalt above 500). Bandwagon-3 reached a 510 to 588 km orbit, so altitude above 500 km is real. No honest fix from saved readings',
  next_step='Find a longer source video that shows stage 2 through SECO (speed at least 24000 km/h). It will still exceed the 500 km stage2 altitude limit, so it stays held unless the strict altitude limit is reviewed for high orbits')
for s,r in q['results'].items():
  if s in l and not str(l[s].get('outcome','')).startswith('live') and r.get('status')=='pass' and l[s].get('outcome') in ('pending','verified_ready'):
    l[s].update(outcome='queue_pass_unverified',action='Re-extracted with 31px gauge fix; queue strict audit passed; not yet independently verified for deploy',next_step='Verify (strict rerun, timeline, GCAT, pad, azimuth, source, CSV) and deploy in next batch')
json.dump(l,open(lp,'w'),indent=2)
live=sum(str(v.get('outcome','')).startswith('live') for v in l.values())
rem={k:v for k,v in l.items() if not str(v.get('outcome','')).startswith('live')}
by=collections.Counter(v.get('group','unknown') for v in rem.values())
wp=w['pid']
lines=[f'# Recovery Ledger ({len(l)} Wave 2 Flights: {live} Deployed through v=20261229h, {len(rem)} Remaining)','',f'## Remaining by Group ({len(rem)})','']
lines += [f'- {g}: {c}' for g,c in by.most_common()]
lines += ['',f'Post-queue waiter PID {wp} waits for queue PID 1041090. Targets: '+', '.join(w['targets'])+'.','', '## Flights','','| Slug | Group | Cause | Action Tried | Outcome | Next Step |','|---|---|---|---|---|---|']
for s in sorted(l):
  v=l[s];lines.append('| '+' | '.join(str(x).replace('|','/') for x in [s,v.get('group',''),v.get('cause',''),v.get('action',''),v.get('outcome',''),v.get('next_step','')])+' |')
txt='\n'.join(lines)+'\n'
assert '\u2014' not in txt and '\u2013' not in txt
open(REC+'LEDGER.md','w').write(txt)
print('ledger',live,'live',len(rem),'remaining',dict(by))
print('queue',q['state'],q.get('current'),len(q['results']),collections.Counter(v['status'] for v in q['results'].values()))
print('passing not live',[s for s,v in q['results'].items() if v['status']=='pass' and not str(l.get(s,{}).get('outcome','')).startswith('live')])
