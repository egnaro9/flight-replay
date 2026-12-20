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
    pg.evaluate('() => window.__fr.seek(63)'); pg.wait_for_timeout(1500)
    print(pg.evaluate('''() => { const g=window.__fr.globe; const r=g.simRig; const vc=r.vaporCone.mesh; const f=r.first.group;
      const o={root:{pos:r.root.position.toArray(),scale:r.root.scale.toArray(),parent:r.root.parent&&r.root.parent.type},
       vcvis:vc.visible, vcpos:vc.position.toArray(), vcq:vc.quaternion.toArray(), vcscale:vc.scale.toArray(), vcparent:vc.parent===r.root,
       fpos:f.position.toArray(), fq:f.quaternion.toArray(), fparent:f.parent===r.root, fh:r.first.height, totalH:r.dim.totalH, rad:r.dim.radius,
       attq:r.firstAtt.quat.toArray(), nose:r.firstAtt.nose.toArray(), fscale:f.scale.toArray(), upvis:r.upper.group.visible, upos:r.upper.group.position.toArray()};
      return JSON.stringify(o); }'''))
    pg.evaluate('() => { window.__fr.globe.simRig.vaporCone.mesh.visible=false; window.__fr.globe.simRig.vaporCone.update=()=>{}; }'); pg.wait_for_timeout(800)
    pg.screenshot(path=f'{out}/diag_novapor_T063.png')
    b.close()
