import http.server, socketserver, threading, json, sys, os
from playwright.sync_api import sync_playwright
site=sys.argv[1]; out=sys.argv[2]; tag=sys.argv[3]; jobs=json.loads(sys.argv[4])  # [[flight,t,cam,shot,name],...]
os.makedirs(out,exist_ok=True)
class H(http.server.SimpleHTTPRequestHandler):
    def __init__(s,*x,**k): super().__init__(*x,directory=site,**k)
    def log_message(s,*x): pass
httpd=None if site.startswith("http") else socketserver.TCPServer(("127.0.0.1",0),H)
threading.Thread(target=httpd.serve_forever,daemon=True).start() if httpd else None
base=site.rstrip("/") if httpd is None else "http://127.0.0.1:%d"%httpd.server_address[1]
errs=[]
with sync_playwright() as p:
    b=p.chromium.launch(executable_path="/usr/bin/google-chrome",args=["--use-gl=swiftshader","--enable-webgl","--ignore-gpu-blocklist","--no-sandbox"])
    pg=b.new_page(viewport={"width":1280,"height":720})
    pg.on("console",lambda m: errs.append(m.text) if m.type=="error" else None)
    pg.on("pageerror",lambda e: errs.append(str(e)))
    cur=None
    for fl,t,cam,shot,name in jobs:
        if fl!=cur:
            pg.goto(base+"/?flight=%s&cam=chase&t=0&ui=clean"%fl,wait_until="load",timeout=120000); cur=fl
            for _ in range(300):
                if pg.evaluate("()=>!!(window.__fr&&window.__fr.state&&window.__fr.state().ready&&window.__fr.globe)"):break
                pg.wait_for_timeout(150)
            pg.wait_for_timeout(1500)
        pg.evaluate("""([t,cam,shot])=>{const fr=window.__fr;fr.pause();fr.setCam(cam);if(fr.globe.setShot)fr.globe.setShot(shot,0);fr.globe._snap=true;fr.seek(t);}""",[t,cam,shot])
        pg.wait_for_timeout(1200)
        pg.evaluate("()=>new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))")
        pg.screenshot(path=f"{out}/{tag}_{name}.png"); print("shot",name)
    b.close()
print("ERRORS",len(errs),errs[:5]); (httpd.shutdown() if httpd else None)
