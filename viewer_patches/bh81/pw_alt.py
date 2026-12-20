import sys, json, math
from playwright.sync_api import sync_playwright
base=sys.argv[1]; tag=sys.argv[2]; cam=sys.argv[3]; ts=[float(x) for x in sys.argv[4].split(',')]; shots=[float(x) for x in sys.argv[5].split(',')] if len(sys.argv)>5 and sys.argv[5] else []
out=sys.argv[6] if len(sys.argv)>6 else '/workspace/bh81'
JS='''() => { const g=window.__fr.globe, rig=g.simRig; const V=g.camera.position.constructor; const st=window.__fr.state();
 const tv=g.tvs.find(x=>x.v.role==='first')||g.tvs[0];
 const veh = (rig.upper.group.visible && st.t > (g.F.stagingT||1e9)) ? rig.upper.group : rig.first.group;
 const vp=veh.getWorldPosition(new V()); const cp=g.camera.position;
 const nose=new V(0,1,0).applyQuaternion(veh.quaternion);
 const rad=vp.clone().normalize();
 const alt=tv.v.sample('alt_km', st.t);
 const spd=tv.v.sample('speed_kmh', st.t);
 return {t:+st.t.toFixed(2), realAlt:alt, spd, exag:g.exag, vehAlt:(vp.length()-1)*6371, camAlt:(cp.length()-1)*6371, lift:(rig.padLift||0)*6371, noseElev: Math.asin(nose.dot(rad))*180/Math.PI, H: rig.dim.totalH*6371, fov:g.camera.fov}; }'''
res={'rows':[],'errors':[]}
with sync_playwright() as p:
    b=p.chromium.launch(executable_path='/usr/bin/google-chrome', args=['--use-gl=swiftshader','--enable-webgl','--ignore-gpu-blocklist','--no-sandbox'])
    pg=b.new_page(viewport={'width':1280,'height':720})
    pg.on('console', lambda m: res['errors'].append('console:'+m.text) if m.type=='error' else None)
    pg.on('pageerror', lambda e: res['errors'].append('pageerror:'+str(e)))
    pg.goto(f'{base}/?flight=ss15&cam={cam}&t=0&ui=clean', wait_until='load')
    for _ in range(240):
        if pg.evaluate("() => !!(window.__fr && window.__fr.state && window.__fr.state().ready && window.__fr.globe)"): break
        pg.wait_for_timeout(500)
    pg.evaluate('() => window.__fr.pause()')
    pg.evaluate('(m) => window.__fr.setCam(m)', cam)
    for t in ts:
        pg.evaluate('(t) => window.__fr.seek(t)', t)
        pg.wait_for_timeout(1200)
        d=pg.evaluate(JS); d['req']=t; res['rows'].append(d)
        if t in shots: pg.screenshot(path=f'{out}/{tag}_{cam}_T{int(t):03d}.png')
    b.close()
json.dump(res, open(f'{out}/{tag}_{cam}_alt.json','w'))
rows=res['rows']
print('exag',rows[0]['exag'],'errors',res['errors'][:3])
prev=None
for r in rows:
    if prev:
        dt=r['req']-prev['req']
        dv=(r['vehAlt']-prev['vehAlt'])/dt; dc=(r['camAlt']-prev['camAlt'])/dt
        dr=(r['realAlt']-prev['realAlt'])/dt if r['realAlt'] is not None and prev['realAlt'] is not None else float('nan')
        lnc=(math.log(max(r['camAlt'],1e-3))-math.log(max(prev['camAlt'],1e-3)))/dt
        lnr=(math.log(max(r['realAlt'],1e-3))-math.log(max(prev['realAlt'],1e-3)))/dt
        print(f"T{r['req']:5.0f} real {r['realAlt']:6.2f} km veh {r['vehAlt']:7.1f} cam {r['camAlt']:7.1f} lift {r['lift']:6.1f} elev {r['noseElev']:5.1f} | dReal {dr:5.3f} dVeh {dv:6.3f} dCam {dc:6.3f} km/s | dln(cam) {lnc*100:5.2f}%/s dln(real) {lnr*100:5.2f}%/s")
    prev=r
