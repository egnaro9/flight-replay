import sys
from playwright.sync_api import sync_playwright
base=sys.argv[1]; out='/workspace/bh83'
with sync_playwright() as p:
    b=p.chromium.launch(executable_path='/usr/bin/google-chrome', args=['--use-gl=swiftshader','--enable-webgl','--ignore-gpu-blocklist','--no-sandbox'])
    pg=b.new_page(viewport={'width':1280,'height':720})
    pg.goto(f'{base}/?flight=ss15&cam=chase&t=0', wait_until='load')
    for _ in range(240):
        if pg.evaluate("() => !!(window.__fr && window.__fr.state && window.__fr.state().ready && window.__fr.globe)"): break
        pg.wait_for_timeout(500)
    pg.evaluate('() => window.__fr.pause()')
    pg.evaluate('() => { const g=window.__fr.globe; g.simWake.update=()=>{}; g.simWake.mesh.visible=false; }')
    for t in (83,149):
        pg.evaluate('(t) => window.__fr.seek(t)', t); pg.wait_for_timeout(1200)
        pg.screenshot(path=f'{out}/diag_nowake_T{t:03d}.png')
        if t==149:
            pg.evaluate('() => { const r=window.__fr.globe.simRig; r.first.plume.group.visible=false; r.first.plume.update=()=>{}; }')
            pg.wait_for_timeout(600); pg.screenshot(path=f'{out}/diag_nowake_nofirstplume_T{t:03d}.png')
            print(pg.evaluate('() => { const r=window.__fr.globe.simRig; const V=r.root.position.constructor; return {fp:r.first.group.position.toArray(), up:r.upper.group.position.toArray(), fh:r.first.height, uh:r.upper.height, fvis:r.first.group.visible, uvis:r.upper.group.visible, ps:r.upper.plume.group.scale.toArray(), fs:r.first.plume.group.scale.toArray()} }'))
    b.close()
