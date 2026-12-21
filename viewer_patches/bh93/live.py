import json, sys, urllib.request, os
from playwright.sync_api import sync_playwright
B="https://flightreplay.org"
def code(u):
    try: return urllib.request.urlopen(urllib.request.Request(u,headers={"User-Agent":"Mozilla/5.0"}),timeout=30).status
    except Exception as e: return str(e)
print("indexnow",code(B+"/0b161ec8a737edbe715b715d3d2864c5.txt"))
for f in ['starbase_sat','starbase_regional','starbase_tight','starbase_ground','canaveral_tight','slc40_ground','lc39a_ground','lc39b_ground','lc36_ground','mahia_sat','mahia_regional']:
    r=urllib.request.urlopen(urllib.request.Request(B+"/assets/pads/%s_2048.webp?v=20261220s"%f,headers={"User-Agent":"Mozilla/5.0"}),timeout=30); print(f,r.status,len(r.read()))
os.makedirs('live',exist_ok=True)
with sync_playwright() as p:
    b=p.chromium.launch(executable_path="/usr/bin/google-chrome",args=["--use-gl=swiftshader","--enable-webgl","--ignore-gpu-blocklist","--no-sandbox"])
    for url in ["/?proof=1&split=1","/","/?flight=ng25","/?flight=rl_electron_n101"]:
        pg=b.new_page(viewport={"width":1280,"height":720}); errs=[]; ext=[]; pads=[]
        pg.on("console",lambda m: errs.append(m.text) if m.type=="error" else None)
        pg.on("pageerror",lambda e: errs.append(str(e)))
        def rq(r):
            u=r.url
            if not u.startswith(B) and not u.startswith("data:") and not u.startswith("blob:"): ext.append(u)
            if "/assets/pads/" in u: pads.append(u.split("/assets/pads/")[1])
        pg.on("request",rq)
        resp=[]; pg.on("response",lambda r: resp.append((r.status,r.url.split('/assets/pads/')[-1])) if "/assets/pads/" in r.url else None)
        pg.goto(B+url,wait_until="load")
        for _ in range(300):
            if pg.evaluate("()=>!!(window.__fr&&window.__fr.state&&window.__fr.state().ready&&window.__fr.globe)"):break
            pg.wait_for_timeout(150)
        pg.wait_for_timeout(2500)
        info=pg.evaluate("()=>{const g=window.__fr.globe;const u=g.earthMat.uniforms;return {flight:g.F&&g.F.name||window.__fr.state().flight||null,key:g._activeSiteKey,tight:u.uTightSatMix.value,pad:u.uPadSatMix.value,reg:u.uRegSatMix.value}}")
        print(url,info,"errors",len(errs),errs[:3],"external",ext[:5],"pads",resp)
        pg.close()
    b.close()
