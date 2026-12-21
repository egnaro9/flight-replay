import json, time
from playwright.sync_api import sync_playwright
base="https://flightreplay.org"
res={}
with sync_playwright() as p:
    b=p.chromium.launch(executable_path="/usr/bin/google-chrome",args=["--use-gl=swiftshader","--enable-webgl","--ignore-gpu-blocklist","--no-sandbox"])
    for name,kw in (("mobile",dict(viewport={"width":390,"height":844},has_touch=True,is_mobile=True,device_scale_factor=2)),("desktop",dict(viewport={"width":1280,"height":720}))):
        ctx=b.new_context(**kw); pg=ctx.new_page(); errs=[]; bad=[]
        pg.on("console",lambda m: errs.append(m.text) if m.type=="error" else None)
        pg.on("pageerror",lambda e: errs.append(str(e)))
        pg.on("response",lambda r: bad.append((r.status,r.url)) if r.status>=400 and 'flightreplay.org' in r.url else None)
        pg.add_init_script("(()=>{const r=window.requestAnimationFrame.bind(window);window.requestAnimationFrame=(f)=>setTimeout(()=>r(f),400);})()")
        pg.goto(base+"/?proof=1&split=1&v=20261220u",wait_until="load")
        for _ in range(400):
            if pg.evaluate("()=>!!(window.__fr&&window.__fr.state&&window.__fr.state().ready&&window.__fr.globe)"):break
            pg.wait_for_timeout(150)
        pg.wait_for_timeout(3000)
        out={}
        out['flight']=pg.evaluate("()=>window.__fr.state().flight||window.__fr.state().flightId||null")
        out['scripts']=pg.evaluate("()=>[...document.scripts].map(s=>s.src).filter(s=>s.includes('flightreplay')).map(s=>s.split('?')[1])")
        if name=="mobile":
            pg.evaluate("()=>window.__fr.pause()")
            pg.tap("#proof-controls-pill"); pg.wait_for_function("()=>document.querySelector('.proof-panel').classList.contains('controls-open')",timeout=10000)
            pg.tap("#proof-mute"); pg.wait_for_function("()=>!document.getElementById('proof-mute').checked",timeout=10000); t0=time.time()
            pg.wait_for_function("()=>!document.querySelector('.proof-panel').classList.contains('controls-open')",timeout=12000)
            out['mute_tap_autohide_s']=round(time.time()-t0,1)
            out['active']=pg.evaluate("()=>document.activeElement.id||document.activeElement.tagName")
            out['header_h']=pg.evaluate("()=>Math.round(document.getElementById('top-header').getBoundingClientRect().height)")
        pg.evaluate("()=>{const fr=window.__fr;fr.pause();fr.seek(32)}"); pg.wait_for_timeout(2000)
        out['cam_at_32']=pg.evaluate("()=>window.__fr.globe.camMode")
        pg.screenshot(path=f"/workspace/bh96/shots/live_{name}_T32.png")
        out['errors']=errs[:5]; out['n_errors']=len(errs); out['http_4xx']=bad[:5]
        res[name]=out; ctx.close()
    b.close()
print(json.dumps(res,indent=1))
