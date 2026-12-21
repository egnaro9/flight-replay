
import http.server, socketserver, threading, json, sys, math
from playwright.sync_api import sync_playwright
site='/workspace/bh97/site'
flight=sys.argv[1]; t=float(sys.argv[2]); tag=sys.argv[3]; views=json.loads(sys.argv[4])  # [[name,lat,lon,dist,el,az]]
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
    pg.goto(base+"/?flight=%s&cam=chase&t=0&ui=clean"%flight,wait_until="load")
    for _ in range(300):
        if pg.evaluate("()=>!!(window.__fr&&window.__fr.state&&window.__fr.state().ready&&window.__fr.globe)"):break
        pg.wait_for_timeout(150)
    pg.wait_for_timeout(1500)
    for name,lat,lon,dist,el,az,mix in views:
        pg.evaluate("""([t,lat,lon,dist,el,az,mix])=>{const fr=window.__fr;fr.pause();fr.setCam('free');const g=fr.globe;fr.seek(t);
          g.earthMat.uniforms.uMidSatMix.value=mix;
          const la=lat*Math.PI/180, lo=lon*Math.PI/180; const r=1.0003;
          const V=g.camera.position.constructor; const p=new V(r*Math.cos(la)*Math.cos(lo), r*Math.sin(la), -r*Math.cos(la)*Math.sin(lo));
          const f=g._fx; f.follow=false; f.pivot.copy(p); f.goal.copy(p); f.az=az; f.el=el; f.dist=dist; f.targetDist=dist; g._snap=true;}""",[t,lat,lon,dist,el,az,mix])
        pg.wait_for_timeout(1500)
        pg.evaluate("()=>new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))")
        pg.screenshot(path="/workspace/bh97/shots/%s_%s.png"%(tag,name)); print("shot",name)
    b.close()
print("ERRORS",len(errs),errs[:5])
