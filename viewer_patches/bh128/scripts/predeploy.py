import json, os, csv, glob, re
S='/workspace/bh128-work/stage_site/'
L='/workspace/bh128-work/live_base/site/'
live={e['name'] for e in json.load(open(L+'data/index.json'))}
idx=json.load(open(S+'data/index.json'))
new=[e['name'] for e in idx if e['name'] not in live]
print('index', len(idx), 'new', len(new))
strict=json.load(open('/workspace/flight-replay-r3/viewer_patches/bh128/audit_strict.json'))
bad=[]
for s in new:
    for p in ['data/%s.json'%s, 'flights/%s/index.html'%s, 'flights/%s/telemetry.csv'%s]:
        if not os.path.exists(S+p): bad.append('missing '+p)
    with open(S+'flights/%s/telemetry.csv'%s) as f:
        hdr=next(csv.reader(f))
    if hdr[-1]!='video_t_s': bad.append('csv last '+s+' '+str(hdr))
    raw=open(S+'data/%s.json'%s,encoding='utf-8').read()
    if '\u2013' in raw or '\u2014' in raw or '\u2013' in raw or '\u2014' in raw: bad.append('dash '+s)
    page=open(S+'flights/%s/index.html'%s,encoding='utf-8').read()
    if '\u2013' in page or '\u2014' in page: bad.append('dash page '+s)
    d=json.loads(raw)
    if d['meta']['name']!=s: bad.append('name '+s)
    if not d['meta'].get('launch_utc'): bad.append('utc '+s)
print('problems', bad)
# all csv last col
allbad=[]
for p in glob.glob(S+'flights/*/telemetry.csv'):
    with open(p) as f: hdr=next(csv.reader(f))
    if hdr[-1]!='video_t_s': allbad.append(p)
print('csv files', len(glob.glob(S+'flights/*/telemetry.csv')), 'not ending video_t_s', allbad)
print('insights', sum(os.path.exists(S+'data/%s.insights.json'%s) or os.path.exists(S+'data/%s_insights.json'%s) for s in new))
print([f for f in os.listdir(S+'data') if new[0] in f])
# features
for k in ['createHotStageMaterial','analysis-exit','proof-webcast-audio']:
    same=all(open(os.path.join(dp,f),'rb').read()==open(os.path.join(dp.replace(S,L,1),f),'rb').read() for dp,dn,fn in os.walk(S) for f in fn if k in open(os.path.join(dp,f),errors='ignore').read() and os.path.exists(os.path.join(dp.replace(S,L,1),f)))
    print(k,'files unchanged vs live', same)
print('indexnow', os.path.exists(S+'0b161ec8a737edbe715b715d3d2864c5.txt'), open(S+'0b161ec8a737edbe715b715d3d2864c5.txt').read().strip()=='0b161ec8a737edbe715b715d3d2864c5')
print('data files', len(os.listdir(S+'data')), 'live', len(os.listdir(L+'data')))
print('ss16 size', os.path.getsize(S+'data/ss16.json'), os.path.getsize(L+'data/ss16.json'))
