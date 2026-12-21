import argparse, http.server, json, os, socketserver, threading, sys
from playwright.sync_api import sync_playwright
ap=argparse.ArgumentParser()
ap.add_argument("--site",default="/workspace/bh96/site"); ap.add_argument("--tag",default="m")
ap.add_argument("--times",default="32,46"); ap.add_argument("--w",type=int,default=390); ap.add_argument("--h",type=int,default=844)
ap.add_argument("--touch",type=int,default=1); ap.add_argument("--url",default="/?proof=1&split=1")
a=ap.parse_args()
class H(http.server.SimpleHTTPRequestHandler):
    def __init__(s,*x,**k): super().__init__(*x,directory=a.site,**k)
    def log_message(s,*x): pass
httpd=socketserver.TCPServer(("127.0.0.1",0),H); threading.Thread(target=httpd.serve_forever,daemon=True).start()
base=f"http://127.0.0.1:{httpd.server_address[1]}"
errs=[]
with sync_playwright() as p:
    b=p.chromium.launch(executable_path="/usr/bin/google-chrome",args=["--use-gl=swiftshader","--enable-webgl","--ignore-gpu-blocklist","--no-sandbox"])
    ctx=b.new_context(viewport={"width":a.w,"height":a.h},has_touch=bool(a.touch),is_mobile=bool(a.touch),device_scale_factor=2 if a.touch else 1)
    pg=ctx.new_page()
    pg.on("console",lambda m: errs.append(m.text) if m.type=="error" else None)
    pg.on("pageerror",lambda e: errs.append(str(e)))
    pg.goto(base+a.url,wait_until="load")
    for _ in range(400):
        if pg.evaluate("()=>!!(window.__fr&&window.__fr.state&&window.__fr.state().ready&&window.__fr.globe)"):break
        pg.wait_for_timeout(150)
    pg.wait_for_timeout(1500)
    for ts in a.times.split(","):
        t=float(ts)
        pg.evaluate("([t])=>{const fr=window.__fr;fr.pause();fr.seek(t);}",[t])
        pg.wait_for_timeout(1200)
        pg.screenshot(path=f"/workspace/bh96/shots/{a.tag}_T{t:+06.1f}.png")
        print("shot",t, pg.evaluate("()=>window.__fr.globe.camMode"))
    b.close()
print("ERRORS",len(errs),errs[:5])
httpd.shutdown()
