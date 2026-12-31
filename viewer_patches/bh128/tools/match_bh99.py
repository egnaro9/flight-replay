import json,re,datetime as dt,sys
D='/workspace/flight-replay-pages-deploy/data/'
idx=json.load(open(D+'index.json'))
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
out={}; amb=[]; none=[]
for x in idx:
    n=x['name']; d=json.load(open(D+x['file'])); m=d['meta']
    if m.get('launch_utc'): continue
    td=title_date(x['title'])
    if not td: none.append((n,'notitledate')); continue
    s=m.get('site') or {}
    lat,lon=s.get('lat'),s.get('lon')
    fam=x.get('family')
    lvs={'falcon':['Falcon 9'],'starship':['Starship V3','Starship','Starship V2'],'sls':['SLS Block 1'],'saturnv':['Saturn V']}.get(fam,[])
    c=[g for g in G if abs((g['dt']-td).total_seconds())<=36*3600 and any(g['lv'].startswith(l.split()[0]) and (l in g['lv'] or True) for l in lvs) and (lat is None or g['site'] in sitekeys(lat,lon))]
    if fam=='falcon': c=[g for g in c if g['lv'].startswith('Falcon 9') or g['lv'].startswith('Falcon Heavy')]
    if len(c)>1:
        tn=norm(x['title'])
        c2=[g for g in c if norm(g['flight']) and (norm(g['flight']) in tn or norm(g['mission']) in tn)]
        if c2: c=c2
        else: c=[]
    if len(c)==1: out[n]=c[0]
    elif not c: none.append((n,x['title'],'nomatch'))
    else: amb.append((n,x['title'],[(g['tag'],g['flight'],g['date']) for g in c]))
print(len(out),len(amb),len(none))
for a in amb: print('AMB',a)
for a in none: print('NONE',a)
json.dump({k:{'tag':v['tag'],'iso':v['dt'].strftime('%Y-%m-%dT%H:%M:%SZ'),'date':v['date'],'flight':v['flight'],'pad':v['pad']} for k,v in out.items()},open('/workspace/flight-replay/viewer_patches/bh99/matches.json','w'),indent=0)
# name sanity: show those where name not in title
bad=0
for k,v in out.items():
    t=[x['title'] for x in idx if x['name']==k][0]
    if not any(norm(z) and norm(z) in norm(t) for z in (v['flight'],v['mission'])): bad+=1; print('NAMEDIFF',k,'|',t,'|',v['flight'],'|',v['mission'],v['date'])
print('namediff',bad)
