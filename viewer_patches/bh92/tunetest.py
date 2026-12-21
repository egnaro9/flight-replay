import sys,json
from playwright.sync_api import sync_playwright
base=sys.argv[1]; out=sys.argv[2]
res={}
with sync_playwright() as p:
    b=p.chromium.launch(executable_path="/usr/bin/google-chrome",args=["--use-gl=swiftshader","--enable-webgl","--ignore-gpu-blocklist","--no-sandbox"])
    ctx=b.new_context(viewport={"width":1280,"height":720},permissions=["clipboard-read","clipboard-write"])
    for name,q in (("normal","?proof=1&split=1"),("tune","?proof=1&split=1&tune=1")):
        pg=ctx.new_page(); errs=[]
        pg.on("console",lambda m,e=errs: e.append(m.text) if m.type=="error" else None)
        pg.on("pageerror",lambda e2,e=errs: e.append(str(e2)))
        pg.goto(base+"/"+q,wait_until="load")
        for _ in range(300):
            if pg.evaluate("()=>!!(window.__fr&&window.__fr.state&&window.__fr.state().ready&&window.__fr.globe)"):break
            pg.wait_for_timeout(150)
        pg.wait_for_timeout(2500)
        pg.evaluate("()=>{window.__fr.pause();window.__fr.seek(25)}")
        pg.wait_for_timeout(2500)
        r={"errors":errs,"hud":pg.evaluate("()=>!!document.getElementById('tune-hud')"),"flight":pg.evaluate("()=>window.__fr.state().flight||null"),"cam":pg.evaluate("()=>window.__fr.globe.camMode"),
           "autocam":pg.evaluate("()=>window.__fr.proof.autoCam()"),"zl":pg.evaluate("()=>!!window.__fr.globe.zoomLocked()")}
        if name=="tune":
            pg.wait_for_timeout(500)
            r["hud_text"]=pg.inner_text("#tune-hud")
            before=pg.evaluate("()=>JSON.stringify(window.__fr.globe._tuneState.shot)")
            box=pg.evaluate("()=>{const c=window.__fr.globe.renderer.domElement.getBoundingClientRect();return [c.x,c.y,c.width,c.height]}")
            cx,cy=box[0]+box[2]*0.6,box[1]+box[3]*0.5
            pg.mouse.move(cx,cy); pg.mouse.wheel(0,-300); pg.wait_for_timeout(600)
            z=pg.evaluate("()=>JSON.stringify(window.__fr.globe._tuneState.shot)")
            pg.mouse.move(cx,cy); pg.mouse.down(); pg.mouse.move(cx+80,cy+40,steps=8); pg.mouse.up(); pg.wait_for_timeout(600)
            d=pg.evaluate("()=>JSON.stringify(window.__fr.globe._tuneState.shot)")
            r["before"]=before; r["after_zoom"]=z; r["after_drag"]=d
            pg.click("#tune-hud .tune-copy"); pg.wait_for_timeout(300)
            r["btn"]=pg.inner_text("#tune-hud .tune-copy")
            try: r["clip"]=pg.evaluate("()=>navigator.clipboard.readText()")
            except Exception as ex: r["clip"]="ERR "+str(ex)[:80]
            r["tuneJson"]=pg.evaluate("()=>window.__fr.tuneJson")
        pg.screenshot(path=f"{out}_{name}.png")
        res[name]=r; pg.close()
    b.close()
print(json.dumps(res,indent=1))
