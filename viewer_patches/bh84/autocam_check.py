import sys, json
from playwright.sync_api import sync_playwright
base=sys.argv[1]; errs=[]
with sync_playwright() as p:
    b=p.chromium.launch(executable_path='/usr/bin/google-chrome', args=['--use-gl=swiftshader','--enable-webgl','--ignore-gpu-blocklist','--no-sandbox'])
    pg=b.new_page(viewport={'width':1280,'height':720})
    pg.on('console', lambda m: errs.append('console:'+m.text) if m.type=='error' else None)
    pg.on('pageerror', lambda e: errs.append('pageerror:'+str(e)))
    pg.on('requestfailed', lambda r: errs.append('reqfail:'+r.url) if 'youtube' not in r.url else None)
    pg.goto(base+'/?flight=ss15&t=0', wait_until='load')
    for _ in range(240):
        if pg.evaluate("() => !!(window.__fr && window.__fr.state && window.__fr.state().ready && window.__fr.globe)"): break
        pg.wait_for_timeout(500)
    pg.evaluate('() => window.__fr.pause()')
    pg.evaluate('() => window.__fr.proof.openSplit && window.__fr.proof.openSplit()')
    pg.wait_for_timeout(2500)
    res=[]
    for t,exp in [(-8,'pad'),(10,'chase'),(40,'onboard'),(70,'chase'),(120,'onboard'),(250,'globe'),(372,'chase'),(385,'chase'),(406,'onboard'),(410,'chase'),(430,'onboard')]:
        pg.evaluate('(t)=>window.__fr.seek(t)',t); pg.wait_for_timeout(1500)
        st=pg.evaluate("() => ({cam: window.__fr.state().camMode, auto: window.__fr.proof.autoCam(), shot: !!window.__fr.globe._shotSpec})")
        res.append((t,exp,st['cam'],st['auto']['on'],st['shot'], st['cam']==exp))
    for r in res: print(r)
    print('all cams match cues:', all(r[5] for r in res), 'autocam on:', all(r[3] for r in res))
    # manual camera click turns AUTO CAM off and clears the shot
    pg.evaluate("() => window.__fr.setCam('globe')")
    pg.evaluate("() => window.__fr.proof.autoCamOff()"); pg.wait_for_timeout(500)
    print('after manual off, shot cleared:', not pg.evaluate("() => !!window.__fr.globe._shotSpec"))
    b.close()
print('ERRORS', errs)
