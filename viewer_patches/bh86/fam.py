import sys
from playwright.sync_api import sync_playwright
base=sys.argv[1]; out='/workspace/bh86/shots'
plan=[('f9b',71,'chase'),('rl_electron_n101',69,'chase'),('bo_newglenn_ng2',92,'chase'),('ss15',64,'onboard'),('f9b',71,'onboard')]
errors=[]
with sync_playwright() as p:
    b=p.chromium.launch(executable_path='/usr/bin/google-chrome', args=['--use-gl=swiftshader','--enable-webgl','--ignore-gpu-blocklist','--no-sandbox'])
    for fl,t,cam in plan:
        pg=b.new_page(viewport={'width':1280,'height':720})
        pg.on('console', lambda m: errors.append('console:'+m.text) if m.type=='error' else None)
        pg.on('pageerror', lambda e: errors.append('pageerror:'+str(e)))
        pg.goto(f'{base}/?flight={fl}&cam={cam}&t=0', wait_until='load')
        for _ in range(240):
            if pg.evaluate("() => !!(window.__fr && window.__fr.state && window.__fr.state().ready && window.__fr.globe)"): break
            pg.wait_for_timeout(500)
        pg.evaluate('() => window.__fr.pause()')
        pg.evaluate('(m) => window.__fr.setCam(m)', cam)
        pg.evaluate('(t) => window.__fr.seek(t)', t); pg.wait_for_timeout(1800)
        pg.screenshot(path=f'{out}/fam_{fl}_{cam}_T{t}.png')
        pg.close()
    b.close()
print('errors',errors[:5])
