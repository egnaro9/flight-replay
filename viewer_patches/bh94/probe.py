import http.server, socketserver, threading, json, sys
from playwright.sync_api import sync_playwright
site=sys.argv[1]; js=sys.argv[2]; times=[float(x) for x in sys.argv[3].split(',')]
class H(http.server.SimpleHTTPRequestHandler):
    def __init__(s,*x,**k): super().__init__(*x,directory=site,**k)
    def log_message(s,*x): pass
httpd=socketserver.TCPServer(("127.0.0.1",0),H); threading.Thread(target=httpd.serve_forever,daemon=True).start()
base="http://127.0.0.1:%d"%httpd.server_address[1]
with sync_playwright() as p:
    b=p.chromium.launch(executable_path="/usr/bin/google-chrome",args=["--use-gl=swiftshader","--enable-webgl","--ignore-gpu-blocklist","--no-sandbox"])
    pg=b.new_page(viewport={"width":1280,"height":720})
    pg.on("pageerror",lambda e: print("PAGEERR",e))
    pg.goto(base+"/?flight=ss15&cam=onboard&t=0&ui=clean",wait_until="load")
    for _ in range(300):
        if pg.evaluate("()=>!!(window.__fr&&window.__fr.state&&window.__fr.state().ready&&window.__fr.globe)"):break
        pg.wait_for_timeout(150)
    pg.wait_for_timeout(800)
    for t in times:
        pg.evaluate("(t)=>{const fr=window.__fr;fr.pause();fr.globe._snap=true;fr.seek(t);}",t)
        pg.wait_for_timeout(700)
        print(t, json.dumps(pg.evaluate(js)))
    b.close()
