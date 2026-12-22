
import sys,json
from playwright.sync_api import sync_playwright
BASE=sys.argv[1]; TAG=sys.argv[2]
DEVS={"desk":dict(viewport={"width":1440,"height":900},device_scale_factor=1),
      "mob":dict(viewport={"width":360,"height":780},device_scale_factor=3,is_mobile=True,has_touch=True)}
BOX="""(sel)=>{const e=document.querySelector(sel);if(!e)return null;const r=e.getBoundingClientRect();const cs=getComputedStyle(e);const cx=r.left+r.width/2,cy=r.top+r.height/2;const top=document.elementFromPoint(cx,cy);
 return {text:e.textContent,hiddenAttr:e.hidden,display:cs.display,opacity:cs.opacity,pressed:e.getAttribute('aria-pressed'),l:Math.round(r.left),t:Math.round(r.top),r:Math.round(r.right),b:Math.round(r.bottom),w:Math.round(r.width),h:Math.round(r.height),inView:r.left>=0&&r.right<=innerWidth&&r.top>=0&&r.bottom<=innerHeight,unobscured:!!top&&(top===e||e.contains(top)),topEl:top?(top.id||top.className||top.tagName):null,cx,cy}}"""
OVER="""(sels)=>{
 const vis=e=>{const cs=getComputedStyle(e);const r=e.getBoundingClientRect();return cs.display!=='none'&&cs.visibility!=='hidden'&&parseFloat(cs.opacity)>0.05&&!e.hidden&&r.width>2&&r.height>2};
 const seen=new Set();const els=[];for(const s of sels)for(const e of document.querySelectorAll(s))if(!seen.has(e)&&vis(e)){seen.add(e);els.push(e)}
 const nm=e=>e.id||((typeof e.className==='string'?e.className:'')+'|'+(e.textContent||'').trim().slice(0,14));
 const out=[];for(let i=0;i<els.length;i++)for(let j=i+1;j<els.length;j++){const a=els[i].getBoundingClientRect(),c=els[j].getBoundingClientRect();const w=Math.min(a.right,c.right)-Math.max(a.left,c.left),h=Math.min(a.bottom,c.bottom)-Math.max(a.top,c.top);if(w>0.5&&h>0.5)out.push(nm(els[i])+' x '+nm(els[j])+' '+w.toFixed(1)+'x'+h.toFixed(1))}
 const pn=document.querySelector('#proof-panel');let under=[];
 if(pn.classList.contains('controls-open')){const head=document.querySelector('.proof-head').getBoundingClientRect();
  under=[...document.querySelectorAll('.proof-controls-bar .btn, .proof-controls-bar label, .proof-controls-bar input, .proof-controls-bar output')].filter(vis).filter(e=>{const r=e.getBoundingClientRect();return r.top<head.bottom-0.5&&r.bottom>head.top+0.5}).map(nm)}
 return {n:els.length,overlapPairs:out,barUnderHeader:under}}"""
SELS=['.proof-head .proof-hbtn','#proof-controls-pill','#proof-webcast-audio-pill','.proof-vctl .btn','.proof-vctl label','.proof-fine label','.proof-fine input','.proof-fine output','.proof-fine .btn','.proof-details-btn']
STATE="()=>{const s=window.__fr.proof.state();return {muted:s.muted,ytMuted:s.ytMuted,ready:s.ready,mode:s.mode}}"
ALL={}
with sync_playwright() as p:
    b=p.chromium.launch(executable_path="/usr/bin/google-chrome",args=["--use-gl=swiftshader","--ignore-gpu-blocklist","--enable-unsafe-swiftshader"])
    for k,d in DEVS.items():
        c=b.new_context(**d); pg=c.new_page(); errs=[]; pageerrs=[]; bad=[]
        pg.set_default_timeout(90000)
        pg.on("console",lambda m: errs.append(m.text) if m.type=="error" else None)
        pg.on("pageerror",lambda e: pageerrs.append(str(e)))
        pg.on("response",lambda r: bad.append([r.status,r.url[:120]]) if r.status>=400 else None)
        pg.goto(BASE,wait_until="load")
        for _ in range(25):
            pg.wait_for_timeout(1200)
            ok=pg.evaluate("(()=>{const s=window.__fr&&window.__fr.proof.state();const ov=document.querySelector('#proof-sync-overlay');return !!(s&&s.ready&&(!ov||!ov.classList.contains('show')))})()")
            if ok: break
        pg.wait_for_timeout(1500)
        R={}
        R["A_state"]=pg.evaluate(STATE)
        R["A_pill"]=pg.evaluate(BOX,"#proof-webcast-audio-pill")
        R["A_controls"]=pg.evaluate(BOX,"#proof-controls-pill")
        R["A_overlap"]=pg.evaluate(OVER,SELS)
        pg.screenshot(path=f"/workspace/bh109/shots/{TAG}_{k}_closed.png",timeout=120000)
        # tap/click pill to unmute
        a=R["A_pill"]
        pg.mouse.click(a["cx"],a["cy"]); pg.wait_for_timeout(1200)
        R["A_pill_unmute"]=pg.evaluate("()=>({txt:document.querySelector('#proof-webcast-audio-pill').textContent,muted:window.__fr.proof.state().muted,ytMuted:window.__fr.proof.state().ytMuted})")
        # open toolbar via CONTROLS pill
        c0=pg.evaluate(BOX,"#proof-controls-pill")
        pg.mouse.click(c0["cx"],c0["cy"]); pg.wait_for_timeout(600)
        pg.evaluate("window.__keep=setInterval(()=>document.querySelector('#proof-panel').classList.add('controls-open'),50)")
        pg.wait_for_timeout(500)
        R["B_btn"]=pg.evaluate(BOX,"#proof-webcast-audio")
        R["B_controls"]=pg.evaluate(BOX,"#proof-controls-pill")
        R["B_pill_display"]=pg.evaluate("getComputedStyle(document.querySelector('#proof-webcast-audio-pill')).display")
        R["B_overlap"]=pg.evaluate(OVER,SELS)
        pg.screenshot(path=f"/workspace/bh109/shots/{TAG}_{k}_open.png",timeout=120000)
        bt=R["B_btn"]
        pg.mouse.click(bt["cx"],bt["cy"]); pg.wait_for_timeout(1200)
        R["B_btn_mute"]=pg.evaluate("()=>({txt:document.querySelector('#proof-webcast-audio').textContent,pressed:document.querySelector('#proof-webcast-audio').getAttribute('aria-pressed'),muted:window.__fr.proof.state().muted,ytMuted:window.__fr.proof.state().ytMuted})")
        pg.mouse.click(bt["cx"],bt["cy"]); pg.wait_for_timeout(1200)
        R["B_btn_unmute"]=pg.evaluate("()=>({txt:document.querySelector('#proof-webcast-audio').textContent,pressed:document.querySelector('#proof-webcast-audio').getAttribute('aria-pressed'),muted:window.__fr.proof.state().muted,ytMuted:window.__fr.proof.state().ytMuted})")
        pg.mouse.click(bt["cx"],bt["cy"]); pg.wait_for_timeout(1200)
        R["B_btn_remute"]=pg.evaluate("()=>({txt:document.querySelector('#proof-webcast-audio').textContent,pressed:document.querySelector('#proof-webcast-audio').getAttribute('aria-pressed'),muted:window.__fr.proof.state().muted,ytMuted:window.__fr.proof.state().ytMuted})")
        R["audio3d"]=pg.evaluate("document.querySelector('#btn-audio').textContent")
        R["console_errs"]=errs; R["page_errs"]=pageerrs; R["http_bad"]=bad
        ALL[k]=R
        c.close()
    b.close()
json.dump(ALL,open(f"/workspace/bh109/verify_{TAG}.json","w"),indent=1)
for k,R in ALL.items():
    print("==",k)
    for kk,v in R.items(): print(" ",kk,json.dumps(v))
