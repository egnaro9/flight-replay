import re
import json,urllib.request,time,csv,io
BASE='https://flightreplay.org'
W='/workspace/bh141-work/'
S=W+'stage_site/'
cb=str(int(time.time()))
def get(path):
 req=urllib.request.Request(BASE+path+('&' if '?' in path else '?')+'cb='+str(time.time_ns()),headers={'Cache-Control':'no-cache','User-Agent':'curl/8.5.0'})
 with urllib.request.urlopen(req,timeout=30) as r:
  assert r.status==200
  return r.read()
added=json.load(open(W+'added.json'))
hp=get('/').decode()
assert 'v=20261229l' in hp and '326 Flights' in hp
get('/0b161ec8a737edbe715b715d3d2864c5.txt')
idx=json.loads(get('/data/index.json'));api=json.loads(get('/api/flights.json'));src=json.loads(get('/data/sources.json'))['flights']
assert len(idx)==326 and len(api['flights'])==324
print('live counts',len(idx),len(api['flights']))
ap={a['id']:a for a in api['flights']}
for s in added+['f9-20250314-crew-10','rl-20261114-the-mountain-god-rises']+json.load(open('/workspace/bh136-work/added.json'))+json.load(open('/workspace/bh135-work/added.json')):
 for suffix,remote,local in [
  ('html',f'/flights/{s}/',f'flights/{s}/index.html'),
  ('json',f'/data/{s}.json',f'data/{s}.json'),
  ('csv',f'/flights/{s}/telemetry.csv',f'flights/{s}/telemetry.csv')]:
  b=get(remote)
  if suffix=='html':
   b=re.sub(rb'<script type="module" src="https://static\.cloudflareinsights\.com/[^>]+><\/script>\r?\n?',b'',b)
  assert b==open(S+local,'rb').read(),(s,suffix,'live content differs')
  assert b'Nbp-ZRAULvY' not in b
  if suffix=='csv':
   rows=list(csv.DictReader(io.StringIO(b.decode())))
   assert list(rows[0])[-1]=='video_t_s'
   assert all(r['video_t_s'] for r in rows)
   assert not any('unknown' in r['provenance'] for r in rows)
 print('verified',s)
s='f9-20250314-crew-10'
assert src[s]['video_id']==ap[s]['youtube_video_id']=='yf8uN4VGCCs'
assert src[s]['channel']==ap[s]['source_channel']=='NASA'
assert src[s]['video_id']=='yf8uN4VGCCs'
app=get('/app.js').decode();globe=get('/globe.js').decode();sim=get('/sim_vehicles.js').decode();proof=get('/proof.js').decode()
assert 'createHotStageMaterial' in sim+globe
assert 'analysis-exit' in hp+app
assert 'proof-webcast-audio' in hp+proof
assert 'wallops' in globe
assert get('/data/ss16.json')==open(W+'ss16.orig.json','rb').read()
for path in ['/data/index.json','/api/flights.json','/data/sources.json','/flights/','/sitemap.xml','/0b161ec8a737edbe715b715d3d2864c5.txt']:
 b=get(path)
 local='flights/index.html' if path=='/flights/' else path.lstrip('/')
 if path=='/flights/':
  b=re.sub(rb'<script type="module" src="https://static\.cloudflareinsights\.com/[^>]+><\/script>\r?\n?',b'',b)
 assert b==open(S+local,'rb').read(),(path,'live content differs')
for path,local in [('/data/bo_newglenn_ng1.insights.json','data/bo_newglenn_ng1.insights.json'),('/data/f9-20250331-starlink-6-80.insights.json','data/f9-20250331-starlink-6-80.insights.json'),('/data/f9-20250407-starlink-11-11.insights.json','data/f9-20250407-starlink-11-11.insights.json'),('/compare/','compare/index.html')]:
 b=get(path)
 b=re.sub(rb'<script type="module" src="https://static\.cloudflareinsights\.com/[^>]+><\/script>\r?\n?',b'',b)
 assert b==open(S+local,'rb').read(),(path,'live content differs')
print('ADDITIONAL LIVE CHECKS PASSED')
print('ALL LIVE CHECKS PASSED')
