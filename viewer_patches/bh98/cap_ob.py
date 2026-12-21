
import http.server, socketserver, threading, json, sys, os
from playwright.sync_api import sync_playwright
site=sys.argv[1]; out=sys.argv[2]; jobs=json.load(open(sys.argv[3]))  # [{flight,t,cam,shot,cueT,name,mobile?}]
os.makedirs(out,exist_ok=True)
class H(http.server.SimpleHTTPRequestHandler):
    def __init__(s,*x,**k): super().__init__(*x,directory=site,**k)
    def log_message(s,*x): pass
httpd=socketserver.ThreadingTCPServer(("127.0.0.1",0),H); httpd.daemon_threads=True
threading.Thread(target=httpd.serve_forever,daemon=True).start()
base="http://127.0.0.1:%d"%httpd.server_address[1]
errs=[]; info=[]
with sync_playwright() as p:
    b=p.chromium.launch(executable_path="/usr/bin/google-chrome",args=["--use-gl=swiftshader","--enable-webgl","--ignore-gpu-blocklist","--no-sandbox"])
    pg=b.new_page(viewport={"width":1280,"height":720})
    pg.on("console",lambda m: errs.append(m.text) if m.type=="error" else None)
    pg.on("pageerror",lambda e: errs.append(str(e)))
    cur=None
    for j in jobs:
        fl=j['flight']
        if fl!=cur:
            pg.goto(base+"/?flight=%s&cam=chase&t=0&ui=clean"%fl,wait_until="load",timeout=120000); cur=fl
            for _ in range(400):
                if pg.evaluate("()=>!!(window.__fr&&window.__fr.state&&window.__fr.state().ready&&window.__fr.globe)"):break
                pg.wait_for_timeout(150)
            pg.wait_for_timeout(1500)
        pg.evaluate("""([t,cam,shot,cueT])=>{const fr=window.__fr;fr.pause();fr.setCam(cam);if(fr.globe.setShot)fr.globe.setShot(shot,cueT||0);fr.globe._snap=true;fr.seek(t);}""",[j['t'],j['cam'],j.get('shot'),j.get('cueT',0)])
        pg.wait_for_timeout(j.get('wait',1500))
        pg.evaluate("()=>new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))")
        pg.screenshot(path=out+"/"+j['name']+".png")
        sk=pg.evaluate("()=>{const s=window.__fr.globe._lastSky;return s?{utc:s.utcIso,ver:s.verified,el:s.sun.elevationDeg,az:s.sun.azimuthDeg,ph:s.sun.phase,dir:s.sun.dir,id:s.flightId}:null}")
        info.append((j['name'],sk)); print("shot",j['name'],json.dumps(sk)[:200] if j.get('sky') else '')
    b.close()
print("ERRORS",len(errs),errs[:5]); httpd.shutdown()
json.dump(info,open(out+"/sky_info.json","w"))
