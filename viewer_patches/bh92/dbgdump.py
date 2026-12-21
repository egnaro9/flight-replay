
import http.server, socketserver, threading, json, sys, os
from playwright.sync_api import sync_playwright
site="/workspace/bh92/site"
class H(http.server.SimpleHTTPRequestHandler):
    def __init__(s,*x,**k): super().__init__(*x,directory=site,**k)
    def log_message(s,*x): pass
httpd=socketserver.TCPServer(("127.0.0.1",0),H); threading.Thread(target=httpd.serve_forever,daemon=True).start()
base=f"http://127.0.0.1:{httpd.server_address[1]}"
man=json.load(open(site+"/verify/ss15.json"))
cues=sorted(man["camera_cues"],key=lambda c:c["t"])
def cue_for(t):
    k=cues[0]
    for c in cues:
        if c["t"]<=t:k=c
    return k
times=[float(x) for x in sys.argv[1].split(",")]
out=sys.argv[2]
res={}
JS="""()=>{const g=window.__fr.globe,c=g.camera;c.updateMatrixWorld();const e=c.matrixWorldInverse.elements,pj=c.projectionMatrix.elements;
const proj=(p)=>{const x=p[0],y=p[1],z=p[2];const cx=e[0]*x+e[4]*y+e[8]*z+e[12],cy=e[1]*x+e[5]*y+e[9]*z+e[13],cz=e[2]*x+e[6]*y+e[10]*z+e[14],cw=1;
const X=pj[0]*cx+pj[4]*cy+pj[8]*cz+pj[12],Y=pj[1]*cx+pj[5]*cy+pj[9]*cz+pj[13],W=pj[3]*cx+pj[7]*cy+pj[11]*cz+pj[15];return [X/W,Y/W,W];};
const d=g._dbg;if(!d)return null;const add=(a,b,k)=>[a[0]+b[0]*k,a[1]+b[1]*k,a[2]+b[2]*k];
const nosePt=add(d.gp,d.nose,d.camH);const midPt=add(d.gp,d.nose,0.3*d.camH);const seamPt=add(d.gp,d.nose,d.firstH);
return {dbg:d,fov:c.fov,aspect:c.aspect,projNose:proj(nosePt),projSeam:proj(seamPt),projMid:proj(midPt),projBase:proj(d.gp),campos:[c.position.x,c.position.y,c.position.z]};}"""
with sync_playwright() as p:
    b=p.chromium.launch(executable_path="/usr/bin/google-chrome",args=["--use-gl=swiftshader","--enable-webgl","--ignore-gpu-blocklist","--no-sandbox"])
    pg=b.new_page(viewport={"width":1280,"height":720})
    pg.add_init_script("window.__frDbg=true")
    pg.goto(base+"/?flight=ss15&cam=chase&t=0&ui=clean",wait_until="load")
    for _ in range(300):
        if pg.evaluate("()=>!!(window.__fr&&window.__fr.state&&window.__fr.state().ready&&window.__fr.globe)"):break
        pg.wait_for_timeout(150)
    pg.wait_for_timeout(500)
    for t in times:
        c=cue_for(t)
        pg.evaluate("""([t,cam,shot,t0])=>{const fr=window.__fr;fr.pause();fr.setCam(cam);if(fr.globe.setShot)fr.globe.setShot(shot||null,t0);fr.globe._snap=true;fr.seek(t);}""",[t,c["cam"],c.get("shot"),c["t"]])
        pg.wait_for_timeout(400)
        pg.evaluate("()=>new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))")
        res[str(t)]=pg.evaluate(JS)
        res[str(t)]["cue"]=c
    b.close()
json.dump(res,open(out,"w"))
print("ok",len(res))

