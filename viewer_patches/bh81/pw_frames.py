import sys, json, math
from playwright.sync_api import sync_playwright
base=sys.argv[1]; tag=sys.argv[2]; extra=sys.argv[3] if len(sys.argv)>3 else ''
JS='''async ([t0,n]) => { const fr=window.__fr, g=fr.globe, rig=g.simRig, V=g.camera.position.constructor;
 fr.pause(); fr.seek(t0); await fr.step(0.05); fr.play(); const rows=[];
 for (let i=0;i<n;i++){ await fr.step(1/60);
  const st=fr.state(); const veh=rig.first.group; const vp=veh.position.clone(); const cp=g.camera.position.clone();
  const q=veh.quaternion.clone().invert(); const rel=cp.clone().sub(vp).applyQuaternion(q).multiplyScalar(6371);
  const p=new V(0,0,0).project(g.camera);
  rows.push({t:st.t, camAlt:(cp.length()-1)*6371, rel:[rel.x,rel.y,rel.z], earth:[p.x,p.y], fwd:(()=>{const d=new V(0,0,-1).applyQuaternion(g.camera.quaternion).multiplyScalar(1);return [d.x,d.y,d.z]})()}); }
 fr.pause(); return rows; }'''
res={}; errs=[]
with sync_playwright() as p:
    b=p.chromium.launch(executable_path='/usr/bin/google-chrome', args=['--use-gl=swiftshader','--enable-webgl','--ignore-gpu-blocklist','--no-sandbox'])
    pg=b.new_page(viewport={'width':960,'height':540})
    pg.on('console', lambda m: errs.append('console:'+m.text) if m.type=='error' else None)
    pg.on('pageerror', lambda e: errs.append('pageerror:'+str(e)))
    pg.goto(f'{base}/?flight=ss15&cam=onboard&t=0&ui=clean&capture=1{extra}', wait_until='load')
    for _ in range(240):
        if pg.evaluate("() => !!(window.__fr && window.__fr.state && window.__fr.state().ready && window.__fr.globe)"): break
        pg.wait_for_timeout(500)
    pg.evaluate('() => window.__fr.setCam("onboard")')
    for t0 in (40,56,70):
        res[t0]=pg.evaluate(JS,[t0,90])
    b.close()
json.dump({'res':res,'errors':errs}, open(f'{tag}_frames.json','w'))
print('errors',errs[:3])
for t0,rows in res.items():
    def sd(f):
        v=[f(r) for r in rows]; return max(abs(v[i+1]-2*v[i]+v[i-1]) for i in range(1,len(v)-1))
    dtsim=(rows[-1]['t']-rows[0]['t'])
    relmag=lambda r: math.sqrt(sum(x*x for x in r['rel']))
    print(f"T{t0}: frames {len(rows)} sim span {dtsim:.2f}s  max |2nd diff| camAlt {sd(lambda r:r['camAlt']):.4f} km, rel x {sd(lambda r:r['rel'][0]):.4f} y {sd(lambda r:r['rel'][1]):.4f} z {sd(lambda r:r['rel'][2]):.4f} km, earth-center screen x {sd(lambda r:r['earth'][0]):.5f} y {sd(lambda r:r['earth'][1]):.5f} (NDC), look dir {max(abs(rows[i+1]['fwd'][0]-2*rows[i]['fwd'][0]+rows[i-1]['fwd'][0]) for i in range(1,len(rows)-1)):.5f}; earth center NDC drift over span {abs(rows[-1]['earth'][0]-rows[0]['earth'][0]):.4f},{abs(rows[-1]['earth'][1]-rows[0]['earth'][1]):.4f}")
