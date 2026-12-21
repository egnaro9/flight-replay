import http.server, socketserver, threading, sys, json
from playwright.sync_api import sync_playwright
site=sys.argv[1]
class H(http.server.SimpleHTTPRequestHandler):
    def __init__(s,*x,**k): super().__init__(*x,directory=site,**k)
    def log_message(s,*x): pass
httpd=socketserver.TCPServer(("127.0.0.1",0),H); threading.Thread(target=httpd.serve_forever,daemon=True).start()
base=f"http://127.0.0.1:{httpd.server_address[1]}"
errs=[]
with sync_playwright() as p:
    b=p.chromium.launch(executable_path="/usr/bin/google-chrome",args=["--use-gl=swiftshader","--enable-webgl","--ignore-gpu-blocklist","--no-sandbox"])
    ctx=b.new_context(viewport={"width":390,"height":844},has_touch=True,is_mobile=True,device_scale_factor=2)
    pg=ctx.new_page()
    pg.add_init_script("(()=>{const r=window.requestAnimationFrame.bind(window);window.requestAnimationFrame=(f)=>setTimeout(()=>r(f),400);})()")
    pg.on("console",lambda m: errs.append(m.text) if m.type=="error" else None)
    pg.on("pageerror",lambda e: errs.append(str(e)))
    pg.goto(base+"/?proof=1&split=1",wait_until="load"); pg.wait_for_timeout(6000)
    pg.evaluate("()=>window.__fr&&window.__fr.pause()")
    OPEN="()=>document.querySelector('.proof-panel').classList.contains('controls-open')"
    st=lambda: pg.evaluate("()=>({open:document.querySelector('.proof-panel').classList.contains('controls-open'),mute:document.getElementById('proof-mute').checked,sync:document.getElementById('proof-sync').checked,active:document.activeElement&&(document.activeElement.id||document.activeElement.tagName)})")
    def waitopen(v,t=8000):
        try: pg.wait_for_function("(v)=>document.querySelector('.proof-panel').classList.contains('controls-open')===v",arg=v,timeout=t); return True
        except Exception: return False
    import time
    print("initial",st())
    pg.tap("#proof-controls-pill"); print("CONTROLS tap -> open:",waitopen(True),st())
    pg.screenshot(path="/workspace/bh96/shots/touch_open.png")
    pg.tap("#proof-mute"); pg.wait_for_function("()=>!document.getElementById('proof-mute').checked",timeout=8000)
    t0=time.time(); print("Muted tap (unmute) ->",st())
    ok=waitopen(False,9000); print("auto hid:",ok,"after %.1fs"%(time.time()-t0),st())
    pg.tap("#proof-controls-pill"); waitopen(True); pg.tap("#proof-mute"); pg.wait_for_function("()=>document.getElementById('proof-mute').checked",timeout=8000); print("re-mute tap ->",st())
    pg.tap("#proof-controls-pill"); waitopen(True); t0=time.time(); pg.tap("#proof-controls-pill"); print("CONTROLS tap again -> closed:",waitopen(False,1500),"in %.1fs"%(time.time()-t0),st())
    pg.tap("#proof-controls-pill"); waitopen(True)
    pg.touchscreen.tap(195,700); print("tap on 3D half -> closed:",waitopen(False,4000),st())
    pg.tap("#proof-controls-pill"); waitopen(True); pg.tap("#proof-sync"); pg.wait_for_function("()=>!document.getElementById('proof-sync').checked",timeout=8000); t0=time.time(); print("Sync tap ->",st()); print("auto hid:",waitopen(False,9000),"after %.1fs"%(time.time()-t0),st())
    print("ERRORS",len(errs),errs[:4])
    b.close()
