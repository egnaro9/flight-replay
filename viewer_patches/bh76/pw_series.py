
import sys, json
from playwright.sync_api import sync_playwright
base=sys.argv[1]; tag=sys.argv[2]; cams=sys.argv[3].split(','); shots=[float(x) for x in sys.argv[4].split(',')] if len(sys.argv)>4 and sys.argv[4] else []
outdir=sys.argv[5] if len(sys.argv)>5 else '/workspace/bh76'
JS='''() => { const g=window.__fr.globe, rig=g.simRig; const V=g.camera.position.constructor;
 const veh = (rig.upper.group.visible && window.__fr.state().t > (g.F.stagingT||1e9)) ? rig.upper.group : rig.first.group;
 const vp=veh.getWorldPosition(new V()); const cp=g.camera.position;
 return {t:+window.__fr.state().t.toFixed(2), cam:g.camMode, vehR:vp.length(), camR:cp.length(), lift:rig.padLift||0, padVis:rig.padGroup.visible, simRoot: rig.root.visible}; }'''
res={}
with sync_playwright() as p:
    b=p.chromium.launch(executable_path='/usr/bin/google-chrome', args=['--use-gl=swiftshader','--enable-webgl','--ignore-gpu-blocklist','--no-sandbox'])
    for cam in cams:
        pg=b.new_page(viewport={'width':1280,'height':800})
        errs=[]
        pg.on('console', lambda m: errs.append('console:'+m.text) if m.type=='error' else None)
        pg.on('pageerror', lambda e: errs.append('pageerror:'+str(e)))
        pg.goto(f'{base}/?flight=ss15&cam={cam}&t=0&ui=clean', wait_until='load')
        for _ in range(240):
            ok = pg.evaluate("() => !!(window.__fr && window.__fr.state && window.__fr.state().ready && window.__fr.globe)")
            if ok: break
            pg.wait_for_timeout(500)
        pg.evaluate('() => window.__fr.pause()')
        pg.evaluate('(m) => window.__fr.setCam(m)', cam)
        rows=[]
        for t in range(0,66):
            pg.evaluate('(t) => window.__fr.seek(t)', t)
            pg.wait_for_timeout(900)
            d=pg.evaluate(JS); d['req']=t; rows.append(d)
            if float(t) in shots:
                pg.screenshot(path=f'{outdir}/{tag}_{cam}_T{t:03d}.png')
        res[cam]={'rows':rows,'errors':errs}
        pg.close()
    b.close()
json.dump(res, open(f'{outdir}/{tag}_series.json','w'))
for cam,v in res.items():
    rows=v['rows']; drops=[]
    for a,c in zip(rows,rows[1:]):
        for k in ('vehR','camR'):
            if c[k] < a[k]-1e-9: drops.append((k,a['req'],c['req'],round((a[k]-c[k])*6371,3)))
    print(cam,'rows',len(rows),'t0',rows[0]['t'],'tN',rows[-1]['t'],'drops(km visual)',drops,'errors',v['errors'][:3])
