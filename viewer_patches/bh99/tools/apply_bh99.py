import json,re
D='/workspace/flight-replay-pages-deploy/data/'
m=json.load(open('/workspace/flight-replay/viewer_patches/bh99/matches.json'))
extra={'apollo11':('1969-07-16T13:32:00Z','GCAT 1969-059 (J. McDowell, planet4589.org/space/gcat: 1969 Jul 16 1332:00)'),
       'artemis1':('2022-11-16T06:47:44Z','GCAT 2022-156 (J. McDowell, planet4589.org/space/gcat: 2022 Nov 16 0647:44)')}
idx=json.load(open(D+'index.json'))
files={x['name']:x['file'] for x in idx}
def dump_like(d,raw):
    for kw in [dict(separators=(',',':')),dict(indent=1),dict(indent=2),dict()]:
        if json.dumps(json.loads(raw),**kw)==raw.rstrip('\n'):
            return json.dumps(d,**kw)+('\n' if raw.endswith('\n') else '')
    raise SystemExit('no fmt')
n=0
for name,f in files.items():
    if name in m:
        iso=m[name]['iso']; src='GCAT %s (J. McDowell, planet4589.org/space/gcat: %s)'%(m[name]['tag'],re.sub(r'\s+',' ',m[name]['date']))
    elif name in extra: iso,src=extra[name]
    else: continue
    raw=open(D+f).read(); d=json.loads(raw)
    if d['meta'].get('launch_utc'): continue
    d['meta']['launch_utc']=iso; d['meta']['launch_utc_source']=src
    open(D+f,'w').write(dump_like(d,raw)); n+=1
print('written',n)
