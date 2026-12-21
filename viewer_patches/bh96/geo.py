import http.server, socketserver, threading, sys, json
from playwright.sync_api import sync_playwright
site='/workspace/bh96/site'
class H(http.server.SimpleHTTPRequestHandler):
    def __init__(s,*x,**k): super().__init__(*x,directory=site,**k)
    def log_message(s,*x): pass
httpd=socketserver.TCPServer(("127.0.0.1",0),H); threading.Thread(target=httpd.serve_forever,daemon=True).start()
base=f"http://127.0.0.1:{httpd.server_address[1]}"
with sync_playwright() as p:
    b=p.chromium.launch(executable_path="/usr/bin/google-chrome",args=["--use-gl=swiftshader","--enable-webgl","--ignore-gpu-blocklist","--no-sandbox"])
    pg=b.new_page(viewport={"width":1280,"height":720})
    pg.add_init_script("(()=>{const r=window.requestAnimationFrame.bind(window);window.requestAnimationFrame=(f)=>setTimeout(()=>r(f),300);})()")
    pg.goto(base+"/?flight=ss15&cam=pad&t=0&ui=clean",wait_until="load")
    for _ in range(300):
        if pg.evaluate("()=>!!(window.__fr&&window.__fr.state&&window.__fr.state().ready&&window.__fr.globe)"):break
        pg.wait_for_timeout(150)
    shot=json.load(open('/workspace/bh96/site/verify/ss15.json'))['camera_cues'][2]['shot']
    for t in (10,12,16,20,23,28,32):
        pg.evaluate("([t,shot])=>{const fr=window.__fr;fr.pause();fr.setCam('pad');fr.globe.setShot(shot,10);fr.globe._snap=true;fr.seek(t)}",[t,shot])
        pg.wait_for_timeout(1500)
        print(t, pg.evaluate("""()=>{const g=window.__fr.globe;const c=g.simCamPos,l=g.simCamLook;const d=[l.x-c.x,l.y-c.y,l.z-c.z];const L=Math.hypot(...d);const s=g.siteDir;const el=Math.asin((d[0]*s.x+d[1]*s.y+d[2]*s.z)/L)*180/Math.PI;const rg=g.simRig,vp=(rg.upper&&rg.upper.group.visible?rg.upper.group:rg.first.group).position,pp=rg.padGroup.position,H=rg.dim.totalH;const q=[vp.x-pp.x,vp.y-pp.y,vp.z-pp.z];const up=q[0]*s.x+q[1]*s.y+q[2]*s.z;const hz=Math.sqrt(Math.max(0,q[0]*q[0]+q[1]*q[1]+q[2]*q[2]-up*up));return {vehUpH:up/H,vehHorizH:hz/H,dist:L,elev:el,fov:g.camera.fov,totalH:g.simRig.dim.totalH,flat:Math.sqrt(L*L-Math.pow(L*Math.sin(el*Math.PI/180),2))}}"""))
    b.close()
