import sys,json
from playwright.sync_api import sync_playwright
base=sys.argv[1]
with sync_playwright() as p:
    b=p.chromium.launch(executable_path="/usr/bin/google-chrome",args=["--use-gl=swiftshader","--enable-webgl","--ignore-gpu-blocklist","--no-sandbox"])
    pg=b.new_page(viewport={"width":1280,"height":720}); errs=[]
    pg.on("console",lambda m: errs.append(m.text) if m.type=="error" else None); pg.on("pageerror",lambda e: errs.append(str(e)))
    pg.goto(base+"/?proof=1&split=1&tune=1",wait_until="load")
    for _ in range(300):
        if pg.evaluate("()=>!!(window.__fr&&window.__fr.state&&window.__fr.state().ready&&window.__fr.globe)"):break
        pg.wait_for_timeout(150)
    pg.wait_for_timeout(2500)
    for t in (40,0,382):
        pg.evaluate("(t)=>{window.__fr.pause();window.__fr.seek(t)}",t); pg.wait_for_timeout(2500)
        S=lambda: pg.evaluate("()=>JSON.stringify(window.__fr.globe._tuneState&&{m:window.__fr.globe._tuneState.mode,s:window.__fr.globe._tuneState.shot})")
        box=pg.evaluate("()=>{const c=window.__fr.globe.renderer.domElement.getBoundingClientRect();return [c.x,c.y,c.width,c.height]}")
        cx,cy=box[0]+box[2]*0.6,box[1]+box[3]*0.5
        a=S(); pg.mouse.move(cx,cy); pg.mouse.wheel(0,-300); pg.wait_for_timeout(500); z=S()
        pg.mouse.down(); pg.mouse.move(cx+80,cy+40,steps=6); pg.mouse.up(); pg.wait_for_timeout(500); d=S()
        pg.click("#tune-hud .tune-copy"); pg.wait_for_timeout(200)
        print(t,json.loads(a)['m']); 
        for n,x in (('base',a),('zoom',z),('drag',d)):
            j=json.loads(x)['s']; print(' ',n,{k:(round(v,3) if isinstance(v,float) else v) for k,v in (j or {}).items() if k in('az','el','dist','fov','sx','sy','dt')})
        print(' json',pg.evaluate("()=>window.__fr.tuneJson"))
    print('errors',errs)
