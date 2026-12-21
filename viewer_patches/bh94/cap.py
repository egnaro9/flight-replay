#!/usr/bin/env python3
import argparse, http.server, json, os, socketserver, threading, sys
from playwright.sync_api import sync_playwright
ap=argparse.ArgumentParser()
ap.add_argument("--site",default="/workspace/bh91/site"); ap.add_argument("--base",default="")
ap.add_argument("--out",default="/workspace/bh91/shots"); ap.add_argument("--tag",default="x")
ap.add_argument("--times",default="-1,7,19,23,25,63.2,486"); ap.add_argument("--port",type=int,default=0)
ap.add_argument("--eval",default=""); ap.add_argument("--cd",type=float,default=1.0); ap.add_argument("--w",type=int,default=1280); ap.add_argument("--h",type=int,default=720)
a=ap.parse_args()
os.makedirs(a.out,exist_ok=True)
httpd=None
if not a.base:
    class H(http.server.SimpleHTTPRequestHandler):
        def __init__(s,*x,**k): super().__init__(*x,directory=a.site,**k)
        def log_message(s,*x): pass
    httpd=socketserver.TCPServer(("127.0.0.1",a.port),H); threading.Thread(target=httpd.serve_forever,daemon=True).start()
    base=f"http://127.0.0.1:{httpd.server_address[1]}"; man=json.load(open(a.site+"/verify/ss15.json"))
else:
    import urllib.request
    base=a.base.rstrip("/"); man=json.loads(urllib.request.urlopen(urllib.request.Request(base+"/verify/ss15.json",headers={"User-Agent":"Mozilla/5.0"})).read())
cues=sorted(man["camera_cues"],key=lambda c:c["t"])
def cue_for(t):
    k=cues[0]
    for c in cues:
        if c["t"]<=t:k=c
    return k
errs=[]
with sync_playwright() as p:
    b=p.chromium.launch(executable_path="/usr/bin/google-chrome",args=["--use-gl=swiftshader","--enable-webgl","--ignore-gpu-blocklist","--no-sandbox"])
    pg=b.new_page(viewport={"width":a.w,"height":a.h})
    pg.on("console",lambda m: errs.append(m.text) if m.type=="error" else None)
    pg.on("pageerror",lambda e: errs.append(str(e)))
    pg.goto(base+"/?flight=ss15&cam=chase&t=0&ui=clean",wait_until="load")
    for _ in range(300):
        if pg.evaluate("()=>!!(window.__fr&&window.__fr.state&&window.__fr.state().ready&&window.__fr.globe)"):break
        pg.wait_for_timeout(150)
    pg.wait_for_timeout(500)
    for ts in a.times.split(","):
        t=float(ts); c=cue_for(t)
        pg.evaluate("""([t,cam,shot,t0,cd])=>{const fr=window.__fr;fr.pause();fr.setCam(cam);if(fr.globe.setShot)fr.globe.setShot(shot||null,t0);fr.globe._snap=true;fr.seek(t);if(fr.globe._ud)fr.globe._ud.chaseDist=cd;}""",[t,c["cam"],c.get("shot"),c["t"],a.cd])
        pg.wait_for_timeout(500)
        pg.evaluate("()=>new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))")
        pg.screenshot(path=f"{a.out}/{a.tag}_T{t:+07.1f}.png")
        print("shot",t,c["cam"])
        if a.eval: print("EVAL",pg.evaluate(a.eval))
    b.close()
print("ERRORS",len(errs),errs[:5])
if httpd: httpd.shutdown()
