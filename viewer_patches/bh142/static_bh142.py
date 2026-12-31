import json, os, csv, glob, sys, subprocess
S = sys.argv[1] if len(sys.argv)>1 else '/workspace/bh142-work/stage_site'
L = '/workspace/bh141-work/stage_site'
ok = True
def chk(c, m):
    global ok
    print(('PASS ' if c else 'FAIL ') + m)
    ok = ok and bool(c)
idx = json.load(open(S+'/data/index.json'))
chk(len(idx)==326, f'index flights {len(idx)}')
chk(len([d for d in os.listdir(S+'/flights') if os.path.isdir(S+'/flights/'+d)])==324, 'flight report dirs match live (324)')
chk(os.path.exists(S+'/0b161ec8a737edbe715b715d3d2864c5.txt'), 'IndexNow file present')
chk(open(S+'/0b161ec8a737edbe715b715d3d2864c5.txt','rb').read()==open(L+'/0b161ec8a737edbe715b715d3d2864c5.txt','rb').read(), 'IndexNow file unchanged')
chk('createHotStageMaterial' in open(S+'/sim_shaders.js').read()+open(S+'/globe.js').read(), 'createHotStageMaterial')
chk('analysis-exit' in open(S+'/index.html').read()+open(S+'/app.js').read(), 'analysis-exit')
chk('proof-webcast-audio' in open(S+'/proof.js').read(), 'proof-webcast-audio')
chk('wallops' in open(S+'/globe.js').read()+open(S+'/flights/index.html').read(), 'wallops')
fb = S+'/functions/api/feedback.js'
chk(os.path.exists(fb) and open(fb,'rb').read()==open(L+'/functions/api/feedback.js','rb').read(), 'feedback function preserved unchanged')
bad=[]
for p in glob.glob(S+'/flights/*/telemetry.csv'):
    h = open(p).readline().strip().split(',')
    if h[-1] != 'video_t_s': bad.append(p)
chk(not bad, f'video_t_s last CSV column in all telemetry CSVs (bad={len(bad)})')
sz = os.path.getsize(S+'/data/ss16.json'); sz0 = os.path.getsize(L+'/data/ss16.json')
print(f'ss16.json size live={sz0} new={sz} delta={sz-sz0}')
# ss16 diff only U-01 fields + tool version
a=json.load(open(L+'/data/ss16.json')); b=json.load(open(S+'/data/ss16.json'))
diffs=[]
def walk(x,y,p=''):
    if isinstance(x,dict) and isinstance(y,dict):
        for k in set(x)|set(y):
            if k not in x or k not in y: diffs.append(p+'/'+k+' key'); continue
            walk(x[k],y[k],p+'/'+k)
    elif isinstance(x,list) and isinstance(y,list):
        if len(x)!=len(y): diffs.append(p+' len')
        for i,(u,v) in enumerate(zip(x,y)): walk(u,v,p+f'[{i}]')
    elif x!=y: diffs.append(p)
walk(a,b)
print('ss16.json changed paths:', sorted(diffs))
chk(all(d.startswith('/events[') or d=='/meta/tool' for d in diffs), 'ss16.json changes limited to event uncertainty (U-01) and tool version (T-08)')
# V-08 independent check
c=json.load(open(S+'/data/ss16_catch.json'))['vehicles']['ship']
win=[i for i,t in enumerate(c['t']) if 80935<=t<=81036]
errs=[]
for i in win:
    lo,hi=i-1,i+1
    if lo<0 or hi>=len(c['t']) or c['alt_km'][lo] is None or c['alt_km'][hi] is None: continue
    dhdt = -(c['alt_km'][hi]-c['alt_km'][lo])*1000/(c['t'][hi]-c['t'][lo])*3.6
    errs.append(abs(c['speed_kmh'][i]-dhdt))
errs.sort()
print(f'V-08 window n={len(win)} read={sum(c["speed_status"][i]=="read" for i in win)} |speed-(-dh/dt)| median={errs[len(errs)//2]:.1f} p90={errs[int(len(errs)*0.9)]:.1f} max={errs[-1]:.1f} km/h')
chk(len(win)==102 and all(c['speed_status'][i]=='read' for i in win), 'V-08 102 samples read')
# 1-sample difference of 0.1 km altitude is quantized at 360 km/h; use an 11-sample fit instead.
import statistics as _st
_d=[]
for i in win:
    js=[j for j in range(i-5,i+6) if 0<=j<len(c['t']) and c['alt_km'][j] is not None]
    xs=[c['t'][j] for j in js]; ys=[c['alt_km'][j] for j in js]; mx,my=_st.mean(xs),_st.mean(ys)
    _d.append(c['speed_kmh'][i]+sum((x-mx)*(y-my) for x,y in zip(xs,ys))/sum((x-mx)**2 for x in xs)*3600)
print('V-08 fitted: min(speed - descent rate)=%.0f km/h, median |diff| last 79=%.0f' % (min(_d), sorted(abs(x) for x in _d[23:])[len(_d[23:])//2]))
chk(min(_d) > -30 and sorted(abs(x) for x in _d[23:])[len(_d[23:])//2] < 20, 'V-08 speed never below fitted descent rate and matches it once vertical')
pg=[c['proper_g'][i] for i in win if c['proper_g'][i] is not None]
print('V-08 proper_g range in window', round(min(pg),3), round(max(pg),3), 'q range', round(min(c['q_kpa'][i] for i in win),4), round(max(c['q_kpa'][i] for i in win),4))
allg=[g for g in c['proper_g'] if g is not None]
print('catch leg proper_g min', round(min(allg),3))
# dashes in changed text files
changed = subprocess.run(['diff','-rq',L,S],capture_output=True,text=True).stdout.splitlines()
cf=[l.split(' and ')[1].split(' differ')[0] for l in changed if l.startswith('Files')]
dash=[]
for f in cf:
    if f.endswith(('.png','.jpg')): continue
    t=open(f,encoding='utf-8',errors='ignore').read()
    t0=open(f.replace(S,L,1),encoding='utf-8',errors='ignore').read()
    if (t.count('\u2014')+t.count('\u2013')) > (t0.count('\u2014')+t0.count('\u2013')): dash.append(f)
chk(not dash, f'no new em/en dashes in changed files {dash[:5]}')
print('changed files:', len(cf))
llms=open(S+'/llms.txt').read()
print('llms first line:', llms.splitlines()[0][:160])
import re
print('llms versions:', sorted(set(re.findall(r'v?\d+\.\d+(?:\.\d+)?', llms)))[:20])
print('catch tool:', json.load(open(S+'/data/ss16_catch.json'))['meta'].get('tool'))
print('ALL STATIC PASS' if ok else 'STATIC FAILURES')
