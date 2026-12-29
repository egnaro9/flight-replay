import json, subprocess, re, os
S='/workspace/bh128-work/stage_site/'
L='/workspace/bh128-work/live_base/site/'
live={e['name'] for e in json.load(open(L+'data/index.json'))}
idx=[e['name'] for e in json.load(open(S+'data/index.json'))]
new=[n for n in idx if n not in live]
def get(base, path):
    p=subprocess.run(['curl','-s','-o','-','-w','\n%{http_code}', base+path], capture_output=True)
    body, _, code = p.stdout.rpartition(b'\n')
    return int(code or 0), body
def strip(b):
    b=re.sub(rb'<script[^>]*beacon\.min\.js[^>]*></script>', b'', b)
    b=re.sub(rb'<script[^>]*cloudflareinsights\.com/cdn-cgi[^>]*>.*?</script>', b'', b, flags=re.S)
    return b
res={'new':new}
for base in ['https://flightreplay.org','https://063a24ad.flight-replay.pages.dev']:
    r={'json':{}, 'pages':{}, 'csv':{}}
    for s in new:
        c,b=get(base,'/data/%s.json'%s)
        r['json'][s]=[c, b==open(S+'data/%s.json'%s,'rb').read()]
        c,b=get(base,'/flights/%s/'%s)
        r['pages'][s]=[c, strip(b).strip()==strip(open(S+'flights/%s/index.html'%s,'rb').read()).strip()]
        c,b=get(base,'/flights/%s/telemetry.csv'%s)
        same=b==open(S+'flights/%s/telemetry.csv'%s,'rb').read()
        last=b.decode('utf-8','replace').splitlines()[0].split(',')[-1].strip() if b else ''
        r['csv'][s]=[c, same, last]
    c,b=get(base,'/data/index.json')
    li=[e['name'] for e in json.loads(b)]
    r['index_status']=c; r['index_len']=len(li); r['index_has_all_new']=all(n in li for n in new); r['index_matches_stage']=li==idx
    c,b=get(base,'/')
    t=b.decode('utf-8','replace')
    r['home_status']=c; r['home_v']=sorted(set(re.findall(r'v=2026[0-9a-z]+', t)))
    c,b=get(base,'/flights/')
    t=b.decode('utf-8','replace')
    r['catalog_status']=c; r['catalog_cards']=t.count('<article class="card"'); r['catalog_lists_new']=sum(1 for n in new if 'data-id="%s"'%n in t)
    c,b=get(base,'/api/flights.json')
    a=json.loads(b); ids={f['id'] for f in a['flights']}
    r['api_status']=c; r['api_count']=a['count']; r['api_lists_new']=sum(1 for n in new if n in ids)
    c,b=get(base,'/sitemap.xml')
    t=b.decode('utf-8','replace')
    r['sitemap_status']=c; r['sitemap_lists_new']=sum(1 for n in new if '/flights/%s/'%n in t)
    c,b=get(base,'/llms.txt')
    t=b.decode('utf-8','replace')
    r['llms_status']=c; r['llms_lists_new']=sum(1 for n in new if '/flights/%s/'%n in t)
    c,b=get(base,'/0b161ec8a737edbe715b715d3d2864c5.txt')
    r['indexnow']=[c, b.decode().strip()]
    feats={}
    for path,key in [('/sim_vehicles.js','createHotStageMaterial'),('/sim_shaders.js','createHotStageMaterial'),('/app.js','analysis-exit'),('/index.html','analysis-exit'),('/style.css','analysis-exit'),('/proof.js','proof-webcast-audio'),('/proof.css','proof-webcast-audio')]:
        c,b=get(base,path)
        local=open(S+path.lstrip('/'),'rb').read()
        bb=strip(b) if path.endswith('.html') else b
        ll=strip(local) if path.endswith('.html') else local
        feats[path+' '+key]=[c, key.encode() in b, bb.strip()==ll.strip()]
    r['features']=feats
    g=json.load(open('/workspace/bh128-work/gate.json'))
    rej=[]
    for s in g['fails']:
        c,b=get(base,'/data/%s.json'%s)
        if c==200: rej.append(s)
    r['rejected_present_as_data']=rej
    r['summary']={
      'json_200_match': sum(1 for v in r['json'].values() if v[0]==200 and v[1]),
      'pages_200_match': sum(1 for v in r['pages'].values() if v[0]==200 and v[1]),
      'csv_200_match_last': sum(1 for v in r['csv'].values() if v[0]==200 and v[1] and v[2]=='video_t_s'),
    }
    res[base]=r
json.dump(res, open('/workspace/flight-replay-r3/viewer_patches/bh128/verify_live.json','w'), indent=1)
for base in ['https://flightreplay.org','https://063a24ad.flight-replay.pages.dev']:
    r=res[base]
    print(base, json.dumps({k:v for k,v in r.items() if k not in ('json','pages','csv')}))
    print('  mismatches', [s for s,v in r['json'].items() if not (v[0]==200 and v[1])], [ (s,v) for s,v in r['pages'].items() if not (v[0]==200 and v[1])][:3], [s for s,v in r['csv'].items() if not (v[0]==200 and v[1] and v[2]=='video_t_s')])
