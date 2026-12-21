import http.server, socketserver, threading, json, sys, os
from playwright.sync_api import sync_playwright
site=sys.argv[1]; jobs=json.loads(sys.argv[2])  # [[name,t,cam,shot,t0],...]
out="/workspace/bh94/shots"
class H(http.server.SimpleHTTPRequestHandler):
    def __init__(s,*x,**k): super().__init__(*x,directory=site,**k)
    def log_message(s,*x): pass
httpd=socketserver.TCPServer(("127.0.0.1",0),H); threading.Thread(target=httpd.serve_forever,daemon=True).start()
base="http://127.0.0.1:%d"%httpd.server_address[1]
errs=[]
with sync_playwright() as p:
    b=p.chromium.launch(executable_path="/usr/bin/google-chrome",args=["--use-gl=swiftshader","--enable-webgl","--ignore-gpu-blocklist","--no-sandbox"])
    pg=b.new_page(viewport={"width":1280,"height":720})
    pg.on("console",lambda m: errs.append(m.text) if m.type=="error" else None)
    pg.on("pageerror",lambda e: errs.append(str(e)))
    pg.goto(base+"/?flight=ss15&cam=chase&t=0&ui=clean",wait_until="load")
    for _ in range(300):
        if pg.evaluate("()=>!!(window.__fr&&window.__fr.state&&window.__fr.state().ready&&window.__fr.globe)"):break
        pg.wait_for_timeout(150)
    pg.wait_for_timeout(500)
    for name,t,cam,shot,t0 in jobs:
        pg.evaluate("""([t,cam,shot,t0])=>{const fr=window.__fr;fr.pause();fr.setCam(cam);fr.globe.setShot(shot,t0);fr.globe._snap=true;fr.seek(t);}""",[t,cam,shot,t0])
        pg.wait_for_timeout(500)
        pg.evaluate("()=>new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))")
        pg.screenshot(path=f"{out}/{name}.png"); print("shot",name,flush=True)
    b.close()
print("ERRORS",len(errs),errs[:3],flush=True)
