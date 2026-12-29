from playwright.sync_api import sync_playwright
base="http://127.0.0.1:8994"
flights=['rl-20250318-high-five','rl-20251014-owl-new-world','rl-20250218-fasten-your-space-belts','rl-20251221-the-wisdom-god-guides']
JS = """() => { const b=document.querySelector('#btn-play'); return {clock: document.querySelector('#clock').textContent.trim(), cls: b && b.className} }"""
with sync_playwright() as pw:
    b=pw.chromium.launch(executable_path="/usr/bin/google-chrome",args=["--use-gl=angle","--use-angle=swiftshader","--no-sandbox"])
    for f in flights:
        p=b.new_page(viewport={"width":1280,"height":800}); errs=[]
        p.on("pageerror", lambda e: errs.append(str(e)[:180]))
        p.goto(base+"/?flight="+f+"&cam=chase&speed=50", wait_until="domcontentloaded", timeout=90000)
        p.wait_for_timeout(8000)
        s0=p.evaluate(JS)
        if s0['cls'] and 'playing' not in s0['cls'].split():
            p.evaluate("() => document.querySelector('#btn-play').click()")
        clocks=[]
        for i in range(6):
            p.wait_for_timeout(3000)
            clocks.append(p.evaluate(JS)['clock'])
        # jump to MECO marker
        p.evaluate("""() => { const els=[...document.querySelectorAll('button,[role=button]')].filter(e => e.textContent.trim().startsWith('MECO')); if (els[0]) els[0].click(); }""")
        p.wait_for_timeout(3000)
        after=p.evaluate(JS)
        hud=p.evaluate("""() => document.body.innerText.split('\\n').filter(l => /km\\/h|SPEED|ALTITUDE/.test(l)).slice(0,6)""")
        title=p.evaluate("() => (document.querySelector('h1')||{}).textContent")
        print(f, 'start', s0, 'clocks', clocks, 'after MECO jump', after, 'title', (title or '').strip()[:60], 'errors', errs)
        p.screenshot(path='/workspace/bh130-work/shot5_'+f+'.png')
        p.close()
    b.close()
