import http.server, socketserver, threading, json, sys
from playwright.sync_api import sync_playwright
site=sys.argv[1] if len(sys.argv)>1 else "/workspace/bh91/site"
base_arg=sys.argv[2] if len(sys.argv)>2 else ""
class H(http.server.SimpleHTTPRequestHandler):
    def __init__(s,*x,**k): super().__init__(*x,directory=site,**k)
    def log_message(s,*x): pass
if base_arg: base=base_arg
else:
    httpd=socketserver.TCPServer(("127.0.0.1",0),H); threading.Thread(target=httpd.serve_forever,daemon=True).start()
    base=f"http://127.0.0.1:{httpd.server_address[1]}"
errs=[]; res={}
with sync_playwright() as p:
    b=p.chromium.launch(executable_path="/usr/bin/google-chrome",args=["--use-gl=swiftshader","--enable-webgl","--ignore-gpu-blocklist","--no-sandbox"])
    pg=b.new_page(viewport={"width":1280,"height":800})
    pg.on("console",lambda m: errs.append(m.text) if m.type=="error" else None)
    pg.on("pageerror",lambda e: errs.append(str(e)))
    pg.goto(base+"/?flight=ss15&cam=chase&t=0&ui=clean&proof=1&split=1",wait_until="load")
    for _ in range(300):
        if pg.evaluate("()=>!!(window.__fr&&window.__fr.state&&window.__fr.state().ready&&window.__fr.globe&&window.__fr.proof)"):break
        pg.wait_for_timeout(150)
    pg.wait_for_timeout(2500)
    def st(): return pg.evaluate("()=>{const g=window.__fr.globe,p=window.__fr.proof;return {split:p.isSplit(),auto:p.autoCam().on,cam:window.__fr.state().camMode||g.camMode,chaseDist:g._ud.chaseDist,viewZoom:g._viewZoom,locked:g._zoomIsLocked(),bodyCls:document.body.classList.contains('zoom-locked')}}")
    def wheel(dy): pg.evaluate("(dy)=>{const c=document.querySelector('canvas');c.dispatchEvent(new WheelEvent('wheel',{deltaY:dy,bubbles:true,cancelable:true}))}",dy)
    pg.evaluate("()=>{window.__fr.pause();window.__fr.seek(23)}")
    pg.wait_for_timeout(600)
    res['0_start']=st()
    wheel(-120); wheel(-120); pg.click('#zoom-in',force=True) if False else pg.evaluate("()=>document.getElementById('zoom-out').click()"); pg.keyboard.press('+'); pg.wait_for_timeout(300)
    res['1_locked_after_wheel_btn_key']=st()
    # AUTO CAM off
    pg.evaluate("()=>window.__fr.proof.autoCamOff()"); pg.wait_for_timeout(400)
    res['2_autooff']=st()
    wheel(120); pg.wait_for_timeout(200)
    res['3_wheel_unlocked']=st()
    pg.evaluate("()=>document.getElementById('zoom-in').click()"); pg.wait_for_timeout(200)
    res['4_btn_unlocked']=st()
    # turn AUTO CAM back on via its button: zoom resets then locks
    pg.evaluate("()=>{const b=[...document.querySelectorAll('button')].find(x=>/AUTO CAM/i.test(x.textContent||''));b&&b.click()}"); pg.wait_for_timeout(500)
    res['5_auto_on_again']=st()
    wheel(-120); pg.wait_for_timeout(200)
    res['6_locked_again']=st()
    # FREE camera click turns auto off and unlocks
    pg.evaluate("()=>{const b=document.querySelector('[data-cam=free]');b&&b.click()}"); pg.wait_for_timeout(500)
    res['7_free']=st()
    # exit split: lock must be off
    pg.evaluate("()=>{const b=document.querySelector('[data-cam=chase]');b&&b.click()}"); pg.wait_for_timeout(300)
    res['8_chase_manual']=st()
    pg.evaluate("()=>window.__fr.proof.close()"); pg.wait_for_timeout(400)
    res['9_proof_closed']=st()
    b.close()
for k,v in res.items(): print(k,json.dumps(v))
print("ERRORS",len(errs),errs[:4])
