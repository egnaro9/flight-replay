import json,re,datetime as dt,sys
rows=[]
for ln in open('/workspace/flight-replay-w/launch.tsv',encoding='utf-8',errors='replace'):
    if ln.startswith('#') or not ln.startswith(('19','20')): continue
    f=[x.strip() for x in ln.rstrip('\n').split('\t')]
    if len(f)<14: continue
    rows.append(f)
MON={m:i+1 for i,m in enumerate('Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec'.split())}
def parse(s):
    m=re.match(r'(\d{4}) (\w{3})\s+(\d+)\s*(\d{4})?(?::(\d{2}))?',s)
    if not m: return None
    y,mo,d,hm,sec=m.groups()
    if not hm: return None
    return dt.datetime(int(y),MON[mo],int(d),int(hm[:2]),int(hm[2:]),int(sec or 0)), (sec is not None)
G=[]
for f in rows:
    p=parse(f[2])
    if p: G.append(dict(tag=f[0],dt=p[0],sec=p[1],lv=f[3],flight=f[7],mission=f[8],site=f[11],pad=f[12],date=f[2]))
def title_date(t):
    m=re.search(r'\(([A-Za-z]{3})[a-z]*\.? (\d{1,2}) (\d{4})',t)
    return dt.datetime(int(m.group(3)),MON[m.group(1)],int(m.group(2))) if m else None
def sitekeys(lat,lon):
    if lat<-30: return ['MAHIA']
    if lat>31: return ['VSFBS']
    if lon>-86: return ['CC','KSC']
    return ['STB']
def norm(s): return re.sub(r'[^a-z0-9]','',s.lower().replace('group','').replace('mission',''))
def match(n, title, meta, fam):
    td=title_date(title)
    if not td: return None,'notitledate'
    s=meta.get('site') or {}
    lat,lon=s.get('lat'),s.get('lon')
    lvs={'falcon':['Falcon 9'],'starship':['Starship V3','Starship','Starship V2'],'sls':['SLS Block 1'],'saturnv':['Saturn V']}.get(fam,[])
    c=[g for g in G if abs((g['dt']-td).total_seconds())<=36*3600 and any(g['lv'].startswith(l.split()[0]) and (l in g['lv'] or True) for l in lvs) and (lat is None or g['site'] in sitekeys(lat,lon))]
    if fam=='falcon': c=[g for g in c if g['lv'].startswith('Falcon 9') or g['lv'].startswith('Falcon Heavy')]
    if len(c)>1:
        tn=norm(title)
        c2=[g for g in c if norm(g['flight']) and (norm(g['flight']) in tn or norm(g['mission']) in tn)]
        c=c2
    if len(c)==1: return c[0],'ok'
    if not c: return None,'nomatch'
    return None,'amb '+str([(g['tag'],g['flight'],g['date']) for g in c])
if __name__=='__main__':
    L='/workspace/bh128-work/live_base/site/data/'
    snap=json.load(open('/workspace/flight-replay-r3/viewer_patches/bh128/snapshot_clean.json'))
    B='/workspace/flight-replay-archive/wave2_runs/'
    ok=0
    for s in snap['clean_in_site']:
        run=json.load(open(B+s+'/telemetry.json'))
        live=json.load(open(L+s+'.json'))['meta']
        g,why=match(s, run['meta']['title'], run['meta'], run['meta']['family'])
        if g is None: print('NO',s,why); continue
        iso=g['dt'].strftime('%Y-%m-%dT%H:%M:%SZ')
        src='GCAT %s (J. McDowell, planet4589.org/space/gcat: %s)'%(g['tag'],re.sub(r'\s+',' ',g['date']))
        if iso==live['launch_utc'] and src==live['launch_utc_source']: ok+=1
        else: print('DIFF',s,iso,live['launch_utc'],src,'|',live['launch_utc_source'])
    print('reproduced',ok,'of',len(snap['clean_in_site']))
