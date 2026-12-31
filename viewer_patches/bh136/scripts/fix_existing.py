#!/usr/bin/env python3
import json,os,sys,re,shutil,csv,importlib.util,collections,html
from pathlib import Path
W=Path('/workspace/bh136-work');S=W/'stage_site'
sys.path.insert(0,'/workspace/flight-replay-archive')
import generate_seo_pages as G
spec=importlib.util.spec_from_file_location('v','/workspace/flight-replay-r3/viewer_patches/bh110/tools/video_t_s.py')
V=importlib.util.module_from_spec(spec);spec.loader.exec_module(V)

def load(p):return json.loads(Path(p).read_text())
def save(p,d):Path(p).write_text(json.dumps(d,separators=(',',':'),ensure_ascii=False))

crew='f9-20250314-crew-10'
mtn='rl-20261114-the-mountain-god-rises'
VID='yf8uN4VGCCs'
TITLE="NASA's SpaceX Crew-10 Launch (Official NASA Broadcast)"
URL='https://www.youtube.com/watch?v='+VID
REC='/workspace/flight-replay-archive/recovery_89/runs/'

raw=load(W/'crew10_raw_reads.json')
ri={t:i for i,t in enumerate(raw['t'])}
d=load(S/f'data/{crew}.json')
for st,v in d['vehicles'].items():
 v.pop('status',None)
 for field,rawkey,outkey in [('speed_kmh','speed_raw','speed_status'),('alt_km','alt_raw','alt_status')]:
  statuses=[]
  for i,t in enumerate(v['t']):
   j=ri[t];val=v[field][i];original=raw[rawkey][j]
   if val is None:
    status='dropped' if original is not None else 'missing'
   elif original==val:
    status='read'
   elif field=='alt_km' and raw['alt_decimal_adjusted'][j]==val and original is not None:
    status='inferred'
   else:
    raise AssertionError((st,t,field,val,original))
   statuses.append(status)
  v[outkey]=statuses
 v['g_status']=['absent']*len(v['t'])
 v['time_status']=['extrapolated_from_later_clock' if t<87 else 'clock_timebase' for t in v['t']]
 # No ground track was computed for this flight.
 v['track_status']=['missing']*len(v['t'])
 print(st,{k:dict(collections.Counter(v[k])) for k in ['speed_status','alt_status']})

m=d['meta']
m.update(source_url=URL,source_channel='NASA',source_title=TITLE,youtube_video_id=VID,video_id=VID)
m['clock_offset_s']=14748.0
m['timebase']={'offset':14748.0,'n_segments':1,'severity':'ok','in_flight_unusable_frac':0.0,
 'segments':[{'t0':14732.0,'t1':15310.0,'offset':14748.0,'mt0':32,'mt1':562,'replay':False}],
 'source_clip_start_s':9000.0,'clip_clock_offset_s':5748.0,
 'sampling_note':'1 Hz extraction sampled frames approximately 0.47 to 0.50 s after the nominal whole second. The mission clock first appears at T+87; earlier gauge readings are aligned by extending the same clock offset backward.'}
m['provenance']='Public webcast overlay OCR only (NASA YouTube broadcast). Not official SpaceX telemetry.'
m['notes']='Extracted from NASA Crew-10 broadcast (Crew Dragon dial layout, normalized-correlation digit template matcher). Published gauge readings start at T+34; no data before that were fabricated. The mission clock first appears at T+87; earlier gauge readings are timed using the same offset verified from later clock frames.'
save(S/f'data/{crew}.json',d)
txt=G.build_telemetry_csv(d)
txt=V.add_column(txt,d,None)
(S/f'flights/{crew}/telemetry.csv').write_text(txt)

sources=load(S/'data/sources.json')
sources['flights'][crew]={'video_id':VID,'channel':'NASA','video_title':TITLE,'official':True,'video_id_record':'falcon_fix_work/crew10/dl_nasa.sh'}
(S/'data/sources.json').write_text(json.dumps(sources,indent=1,ensure_ascii=False)+'\n')
api=load(S/'api/flights.json')
for a in api['flights']:
 if a['id']==crew:
  a['youtube_video_id']=VID;a['source_channel']='NASA'
(S/'api/flights.json').write_text(json.dumps(api,separators=(',',':'),ensure_ascii=False))

p=S/f'flights/{crew}/index.html'
h=p.read_text()
assert 'Nbp-ZRAULvY' in h
h=h.replace('Nbp-ZRAULvY',VID)
h=h.replace('SPACE AFFAIRS (re-stream of SpaceX webcast)','NASA (official webcast)')
note='<p class="sub">Source broadcast: <a href="'+URL+'">'+html.escape(TITLE)+'</a> (NASA). Telemetry begins at T+34 s; earlier values were not filled in. The mission clock first appears at T+87 s; earlier gauge readings use the same time offset verified from the later clock.</p>\n    '
assert '<h2>Provenance &amp; Verification</h2>' in h
h=h.replace('<h2>Provenance &amp; Verification</h2>','<h2>Provenance &amp; Verification</h2>\n    '+note,1)
p.write_text(h)

md=load(S/f'data/{mtn}.json')
mm=md['meta']
mm['source_url']='https://www.youtube.com/watch?v=bqjoC0TDig0'
mm['source_channel']='VideoFromSpace'
mm['source_title']='Blastoff! Rocket Lab Celebrates 100th Launch with Japanese Satellite Mission'
mm['youtube_video_id']='bqjoC0TDig0'
mm['source_replacement']='Replacement source: VideoFromSpace rebroadcast, https://www.youtube.com/watch?v=bqjoC0TDig0. Original ingest video: kyR8kZ2XlhQ.'
mm['provenance']='Public webcast overlay OCR only (VideoFromSpace YouTube rebroadcast). Not official Rocket Lab telemetry; not affiliated with or endorsed by Rocket Lab.'
mm['tool']='Local extraction of the VideoFromSpace video, bottom-right layout, 9-point median altitude filter'
save(S/f'data/{mtn}.json',md)

# Replace placeholder GCAT identifiers introduced in the previous batch with actual catalog entries.
g=load(W/'gcat.json')
prev=set(load('/workspace/bh135-work/added.json'))
for s in sorted(prev):
 p=S/f'data/{s}.json';dd=load(p);x=dd['meta']
 tag,date,_=g[s]
 assert re.fullmatch(r'\d{4}-\d{8}',x['gcat_tag'])
 x['gcat_tag']=tag
 x['launch_utc_source']=f'GCAT {tag} (J. McDowell, planet4589.org/space/gcat: {date})'
 save(p,dd)

# Keep the recovery archive consistent with published corrections.
for s in [crew,mtn]:
 target=Path(REC+s+'/telemetry.json')
 backup=W/(s+'.before.json')
 if not backup.exists():shutil.copy2(target,backup)
 origin=load(target);fixed=load(S/f'data/{s}.json')
 for k,val in fixed['meta'].items():
  origin['meta'][k]=val
 if s==crew:
  for st in fixed['vehicles']:
   for k in ['status']:
    origin['vehicles'][st].pop(k,None)
   for k in ['speed_status','alt_status','g_status','time_status','track_status']:
    origin['vehicles'][st][k]=fixed['vehicles'][st][k]
 target.write_text(json.dumps(origin,separators=(',',':'),ensure_ascii=False))

for q in S.rglob('*'):
 if q.is_file() and q.suffix in ['.html','.json','.js','.txt','.xml','.csv']:
  b=q.read_bytes()
  assert b'Nbp-ZRAULvY' not in b, f'old Crew-10 video remains in {q}'
  assert not re.search(rb'GCAT 2025-2025\d{4}',b),f'placeholder GCAT in {q}'

rows=list(csv.DictReader(open(S/f'flights/{crew}/telemetry.csv')))
print('Crew CSV',len(rows),collections.Counter((r['tainted'],r['provenance']) for r in rows))
print(rows[2],rows[-1])
