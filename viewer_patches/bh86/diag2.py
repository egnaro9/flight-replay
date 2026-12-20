import sys
from playwright.sync_api import sync_playwright
base=sys.argv[1]; out='/workspace/bh86/shots'
with sync_playwright() as p:
    b=p.chromium.launch(executable_path='/usr/bin/google-chrome', args=['--use-gl=swiftshader','--enable-webgl','--ignore-gpu-blocklist','--no-sandbox'])
    pg=b.new_page(viewport={'width':1280,'height':720})
    pg.goto(f'{base}/?flight=ss15&cam=chase&t=0', wait_until='load')
    for _ in range(240):
        if pg.evaluate("() => !!(window.__fr && window.__fr.state && window.__fr.state().ready && window.__fr.globe)"): break
        pg.wait_for_timeout(500)
    pg.evaluate('() => window.__fr.pause()')
    pg.evaluate('() => window.__fr.seek(173)'); pg.wait_for_timeout(1500)
    print(pg.evaluate('''() => { const g=window.__fr.globe; const r=g.simRig; 
      return JSON.stringify({fpos:r.first.group.position.toArray(), upos:r.upper.group.position.toArray(), fh:r.first.height, uh:r.upper.height, fnose:r.firstAtt.nose.toArray(), unose:r.upperAtt.nose.toArray(), fpl:r.first.plume.group.visible, upl:r.upper.plume.group.visible, wake:g.simWake.mesh.visible, wakeScale:g.simWake.mesh.scale.toArray(), fplscale:r.first.plume.group.scale.toArray(), uplscale:r.upper.plume.group.scale.toArray()}); }'''))
    pg.evaluate('() => { const g=window.__fr.globe; g.simWake.update=()=>{}; g.simWake.mesh.visible=false; }'); pg.wait_for_timeout(800)
    pg.screenshot(path=f'{out}/diag_nowake_T173.png')
    pg.evaluate('() => { const r=window.__fr.globe.simRig; r.first.plume.group.visible=false; r.first.plume.update=()=>{}; }'); pg.wait_for_timeout(800)
    pg.screenshot(path=f'{out}/diag_nowake_nofirstplume_T173.png')
    b.close()
