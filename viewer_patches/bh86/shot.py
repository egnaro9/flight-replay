import sys, json
from playwright.sync_api import sync_playwright
base=sys.argv[1]; tag=sys.argv[2]; out=sys.argv[3]
plan=[(45,'chase'),(83,'chase'),(83,'onboard'),(149,'chase')]
if len(sys.argv)>4: plan=[(float(a.split(':')[0]),a.split(':')[1]) for a in sys.argv[4].split(',')]
errors=[]
with sync_playwright() as p:
    b=p.chromium.launch(executable_path='/usr/bin/google-chrome', args=['--use-gl=swiftshader','--enable-webgl','--ignore-gpu-blocklist','--no-sandbox'])
    pg=b.new_page(viewport={'width':1280,'height':720})
    pg.on('console', lambda m: errors.append('console:'+m.text) if m.type=='error' else None)
    pg.on('pageerror', lambda e: errors.append('pageerror:'+str(e)))
    pg.goto(f'{base}/?flight=ss15&cam=chase&t=0', wait_until='load')
    for _ in range(240):
        if pg.evaluate("() => !!(window.__fr && window.__fr.state && window.__fr.state().ready && window.__fr.globe)"): break
        pg.wait_for_timeout(500)
    pg.evaluate('() => window.__fr.pause()')
    for t,cam in plan:
        pg.evaluate('(m) => window.__fr.setCam(m)', cam)
        pg.evaluate('(t) => window.__fr.seek(t)', t)
        pg.wait_for_timeout(1500)
        pg.screenshot(path=f'{out}/{tag}_{cam}_T{int(t):03d}.png')
    b.close()
print('errors',errors[:5])
