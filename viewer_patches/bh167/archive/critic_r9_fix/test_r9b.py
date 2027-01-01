#!/usr/bin/env python3
"""bh167 layout and early Starship envelope checks."""
import functools, http.server, os, sys, threading
from playwright.sync_api import sync_playwright

SITE = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else "/workspace/bh167-work/stage_site")
OUT = sys.argv[2] if len(sys.argv) > 2 else "/workspace/flight-replay-archive/critic_r9_fix"
os.makedirs(OUT, exist_ok=True)
class H(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a): pass
srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(H, directory=SITE))
threading.Thread(target=srv.serve_forever, daemon=True).start()
base = f"http://127.0.0.1:{srv.server_address[1]}"
passed, failed = 0, []
def check(ok, msg):
    global passed
    if ok:
        passed += 1
        print("PASS", msg, flush=True)
    else:
        failed.append(msg)
        print("FAIL", msg, flush=True)

MEASURE = r"""() => {
 const vis = e => {
   for (let x=e; x && x.nodeType===1; x=x.parentElement) {
     const s=getComputedStyle(x);
     if (s.display==='none'||s.visibility==='hidden'||Number(s.opacity)===0) return false;
   }
   const r=e.getBoundingClientRect(); return r.width>0 && r.height>0;
 };
 const box=e=>{const r=e.getBoundingClientRect();return {l:r.left,t:r.top,r:r.right,b:r.bottom}};
 const tags=[...document.querySelectorAll('.gauge .g-tag')].filter(e=>e.textContent.trim() && vis(e));
 return tags.map(e=>{
   const g=e.closest('.gauge'), row=g.closest('.veh-row');
   const veh=g.closest('.veh');
   const neighbors=veh?[...veh.querySelectorAll('.chip')].filter(vis).map(box):[];
   const range=document.createRange();range.selectNodeContents(e);
   const texts=[...range.getClientRects()].filter(r=>r.width&&r.height).map(r=>({l:r.left,t:r.top,r:r.right,b:r.bottom}));
   const tl=document.querySelector('#timeline');
   return {text:e.textContent,tag:box(e),gauge:box(g),unit:box(g.querySelector('.g-unit')),texts,
           chips:neighbors,timeline:tl&&vis(tl)?box(tl):null};
 });
}"""
def overlap(a,b):
    return min(a["r"],b["r"])-max(a["l"],b["l"]) > 1 and min(a["b"],b["b"])-max(a["t"],b["t"]) > 1

with sync_playwright() as p:
    browser=p.chromium.launch(headless=True,executable_path="/usr/bin/google-chrome",args=["--use-gl=angle","--use-angle=swiftshader"])
    for label,w,h,mobile in [("desktop",1400,900,False),("phone",390,844,True),("smallphone",320,640,True)]:
        ctx=browser.new_context(viewport={"width":w,"height":h},is_mobile=mobile,has_touch=mobile)
        page=ctx.new_page()
        flights=["gemini8","ac3","gemini5","gemini7","gemini9a","gemini10","gemini11","gemini12","ac4"] if label!="smallphone" else ["gemini8","ac4"]
        # The CSS is shared; check two representative flights and all Gemini/AC data is covered by test_r9.
        flights=flights[:2] if os.environ.get("BH167_FULL")!="1" else flights
        for fid in flights:
            page.goto(f"{base}/?flight={fid}&t=60",wait_until="domcontentloaded")
            page.wait_for_function("(f) => window.__fr && window.__fr.state && window.__fr.state().flight === f",arg=fid,timeout=30000)
            page.evaluate("() => { window.__fr.pause(); window.__fr.seek(60); }")
            page.wait_for_timeout(700)
            items=page.evaluate(MEASURE)
            tags=[x for x in items if x["text"]=="BETWEEN REPORT POINTS"]
            problems=[]
            for i,x in enumerate(tags):
                t,g=x["tag"],x["gauge"]
                if t["l"] < g["l"]-1 or t["r"] > g["r"]+1: problems.append("outside gauge width")
                if t["t"] < g["b"]-3: problems.append("not below gauge")
                if t["l"] < 0 or t["r"] > w or t["b"] > h: problems.append("outside viewport")
                for tx in x["texts"]:
                    if tx["l"] < t["l"]-1 or tx["r"] > t["r"]+1 or tx["t"] < t["t"]-1 or tx["b"] > t["b"]+1:
                        problems.append("text clipped")
                for j,y in enumerate(items):
                    if y is not x and overlap(t,y["tag"]): problems.append("overlaps another tag")
                for c in x["chips"]:
                    if overlap(t,c): problems.append("overlaps vehicle chip")
                if x["timeline"] and overlap(t,x["timeline"]): problems.append("overlaps timeline")
            check(len(tags)==2 and not problems,f"{label} {fid}: {len(tags)} tags fit under their gauges; problems={sorted(set(problems))}; boxes="+str([(round(x['tag']['l']),round(x['tag']['t']),round(x['tag']['r']),round(x['tag']['b'])) for x in tags]))
            if fid=="gemini8":
                page.screenshot(path=os.path.join(OUT,f"bh167_gemini8_t60_{label}.png"))
        if label in ("desktop","phone"):
            page.goto(f"{base}/?flight=sts-1&t=60",wait_until="domcontentloaded")
            page.wait_for_function("() => window.__fr && window.__fr.state && window.__fr.state().flight === 'sts-1'",timeout=30000)
            page.evaluate("() => { window.__fr.pause(); window.__fr.seek(60); }")
            page.wait_for_timeout(800)
            pitch=page.locator("#v10-nb-pitch").text_content()
            items=page.evaluate(MEASURE)
            check(pitch.strip()=="47.9 deg" or (mobile and any(x["text"]=="INTERPOLATED" for x in items)),
                  f"{label} STS-1 T+1:00 pitch={pitch!r}, tags={[x['text'] for x in items]}")
            page.screenshot(path=os.path.join(OUT,f"bh167_sts1_t60_{label}.png"))
        ctx.close()

    page=browser.new_page(viewport={"width":1400,"height":900})
    page.goto(base+"/sandbox/?tab=envelope",wait_until="networkidle")
    for fid in ["ss1","ss2","ss3","ss4","ss5","ss6","ss7","ss8","ss11","ss16"]:
        page.select_option("#env-flight",fid)
        page.wait_for_timeout(500)
        import re
        legend=page.locator("#env-legend").text_content() or ""
        meta=page.locator("#env-flags .flag-card").first.locator(".flag-meta").text_content() or ""
        a=re.search(r"N=(\d+)",legend); b=re.search(r"N=(\d+)",meta)
        check(bool(a and b and a.group(1)==b.group(1)),f"U-04 {fid}: legend N={a.group(1) if a else None}, verdict N={b.group(1) if b else None}")
    browser.close()
srv.shutdown()
print(f"SUMMARY: {passed} passed, {len(failed)} failed")
sys.exit(1 if failed else 0)
