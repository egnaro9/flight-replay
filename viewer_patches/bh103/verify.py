
import json,sys,time
from playwright.sync_api import sync_playwright
BASE=sys.argv[1]; TAG=sys.argv[2]; V=sys.argv[3]; DEVSEL=sys.argv[4].split(",")
OUT="/workspace/bh103/shots/"
DEVS={"desk":dict(viewport={"width":1440,"height":900},device_scale_factor=1),
      "mob":dict(viewport={"width":360,"height":780},device_scale_factor=3,is_mobile=True,has_touch=True)}
SNAP="""()=>{const q=s=>document.querySelector(s);const pn=q('#proof-panel');const app=q('#app');const z=q('#zoom-ctl');const bp=q('#btn-proof');const cs=getComputedStyle;
 let st={};try{st=window.__fr.proof.state()}catch(e){st={err:String(e)}}
 const ov=q('#proof-sync-overlay');const dv=q('#split-divider');
 const c=q('canvas');const cr=c&&c.getBoundingClientRect();
 const bad=[];
 if(!pn.hidden)bad.push('panel-open');
 for(const k of ['split-on','split-stacked','split-swap','split-fill','zoom-locked','split-dragging'])if(document.body.classList.contains(k))bad.push('body.'+k);
 for(const k of ['split-proof','split-stacked','split-tight-h'])if(app.classList.contains(k))bad.push('app.'+k);
 for(const k of ['proof-split','proof-stacked','controls-open','proof-video-fill','proof-fb-open','proof-details-open'])if(pn.classList.contains(k))bad.push('panel.'+k);
 if(document.querySelectorAll('iframe').length)bad.push('iframes='+document.querySelectorAll('iframe').length);
 if(pn.querySelector('.proof-yt,.proof-localvid'))bad.push('media-in-panel');
 if(ov&&(ov.classList.contains('show')||cs(ov).opacity!=='0'))bad.push('sync-overlay-visible');
 if(dv&&!dv.hidden)bad.push('divider-visible');
 if(st.mode||st.ready||st.autoCam)bad.push('player-state:'+JSON.stringify([st.mode,st.ready,st.autoCam]));
 if(z&&z.parentNode!==document.body)bad.push('zoom-in-'+(z.parentNode.id||z.parentNode.tagName));
 if(z&&z.style.top)bad.push('zoom-inline-top');
 if(bp&&(bp.getAttribute('aria-expanded')!=='false'||bp.classList.contains('on')))bad.push('btn-proof-active');
 if(/[?&](proof|split)=/.test(location.search))bad.push('url:'+location.search);
 const bsv=[...document.body.style].filter(k=>/split/.test(k));if(bsv.length)bad.push('body-vars:'+bsv);
 const pst=[...pn.style].filter(k=>/^(top|left|right|width|max-height|--proof)/.test(k));if(pst.length)bad.push('panel-inline:'+pst);
 const ex=q('#proof-exit-split');if(ex&&!ex.hidden)bad.push('exit-btn-visible');
 const vw=innerWidth,vh=innerHeight;
 if(cr&&(Math.abs(cr.width-vw)>2||Math.abs(cr.height-vh)>2))bad.push('canvas-rect:'+Math.round(cr.width)+'x'+Math.round(cr.height)+' vs '+vw+'x'+vh);
 return {bad,nodes:document.getElementsByTagName('*').length,iframes:document.querySelectorAll('iframe').length,zoom:z&&[Math.round(z.getBoundingClientRect().top),z.getAttribute('style')],url:location.search}}"""
SAMPLE="""(ms)=>new Promise(res=>{const a=document.getElementById('zoom-in'),b=document.getElementById('zoom-out');const out=[];const t0=performance.now();
 const id=setInterval(()=>{const ra=a.getBoundingClientRect(),rb=b.getBoundingClientRect();out.push([+ra.top.toFixed(2),+rb.top.toFixed(2),+ra.left.toFixed(2),+ra.height.toFixed(2)]);if(performance.now()-t0>ms){clearInterval(id);res(out)}},50)})"""
def drift(s):
    ys=[x[0] for x in s]; zs=[x[1] for x in s]; hs=[x[3] for x in s]
    return {"n":len(s),"y":ys[0],"driftIn":round(max(ys)-min(ys),2),"driftOut":round(max(zs)-min(zs),2),"driftH":round(max(hs)-min(hs),2)}
def shot(p,name):
    try: p.screenshot(path=OUT+f"{TAG}_{name}.png",timeout=90000)
    except Exception as e: print("SHOTFAIL",name,str(e)[:60],flush=True)
results=[]
def rec(d,sc,**kw):
    kw.update(dev=d,scenario=sc); results.append(kw); print(json.dumps(kw),flush=True)
with sync_playwright() as pw:
    b=pw.chromium.launch(executable_path="/usr/bin/google-chrome",args=["--use-gl=angle","--use-angle=swiftshader","--no-sandbox"])
    for dn in DEVSEL:
        dv=DEVS[dn]; mob=dn=="mob"
        def openproof(p):
            if mob:
                p.evaluate("document.getElementById('btn-more').click()"); p.wait_for_timeout(500)
                p.evaluate("document.querySelector('[data-proxy=btn-proof]').click()")
            else: p.evaluate("document.getElementById('btn-proof').click()")
        def newpage(q):
            ctx=b.new_context(**dv); p=ctx.new_page(); errs=[]
            p.on("pageerror",lambda e:errs.append("pageerror:"+str(e)[:160]))
            p.on("console",lambda m: errs.append("console:"+m.text[:160]) if m.type=="error" and "429" not in m.text and "youtube" not in m.text.lower() else None)
            p.goto(BASE+q+V,wait_until="domcontentloaded",timeout=90000); p.wait_for_timeout(9000)
            return ctx,p,errs
        # ---- scenario 1: root page, open via PROOF, close via each path, repeated
        ctx,p,errs=newpage("?flight=ss16")
        pre=drift(p.evaluate(SAMPLE,1500)); shot(p,f"{dn}_root_before")
        base=p.evaluate(SNAP)
        paths=["btn","exit","esc","btn","exit","esc"]
        for i,path in enumerate(paths):
            openproof(p); p.wait_for_timeout(4500 if i==0 else 2500)
            o=p.evaluate(SNAP)
            od=drift(p.evaluate(SAMPLE,1500))
            if i==0: shot(p,f"{dn}_root_open")
            if path=="btn": p.evaluate("document.getElementById('btn-proof').click()")
            elif path=="exit": p.evaluate("document.getElementById('proof-exit-split').click()")
            else:
                if i==2:   # also prove Esc works after the webcast iframe took keyboard focus
                    p.evaluate("(()=>{const f=document.querySelector('#proof-panel iframe'); if(f) f.focus();})()"); p.wait_for_timeout(300)
                p.keyboard.press("Escape")
            p.wait_for_timeout(150)
            early=p.evaluate(SNAP)
            cd=drift(p.evaluate(SAMPLE,3500 if i in (0,2) else 800))
            c=p.evaluate(SNAP)
            if i==0: shot(p,f"{dn}_root_closed")
            rec(dn,f"root-{i}-{path}",opened_bad=o["bad"],open_zoom_drift=od,early_bad=early["bad"],closed_bad=c["bad"],close_drift=cd,nodes=c["nodes"],zoom=c["zoom"])
        # float mode open/close via X
        p.evaluate("window.__fr.proof.open('hud')"); p.wait_for_timeout(2500)
        fo=p.evaluate("(()=>{const pn=document.getElementById('proof-panel');return {hidden:pn.hidden,split:window.__fr.proof.state().split}})()")
        p.evaluate("document.querySelector('.proof-close').click()"); p.wait_for_timeout(300)
        c=p.evaluate(SNAP); cd=drift(p.evaluate(SAMPLE,2000))
        rec(dn,"float-X",float_open=fo,closed_bad=c["bad"],close_drift=cd)
        fin=drift(p.evaluate(SAMPLE,2500))
        rec(dn,"root-final",pre=pre,final=fin,base_nodes=base["nodes"],errs=errs[:5])
        ctx.close()
        # ---- scenario 2: deep link
        ctx,p,errs=newpage("?flight=ss16&proof=1&split=1")
        o=p.evaluate(SNAP); od=drift(p.evaluate(SAMPLE,2000)); shot(p,f"{dn}_url_open")
        p.evaluate("document.getElementById('btn-proof').click()") if not mob else p.evaluate("document.getElementById('proof-exit-split').click()")
        p.wait_for_timeout(150); early=p.evaluate(SNAP)
        cd=drift(p.evaluate(SAMPLE,3500)); c=p.evaluate(SNAP); shot(p,f"{dn}_url_closed")
        rec(dn,"url-exit",open_zoom_drift=od,early_bad=early["bad"],closed_bad=c["bad"],close_drift=cd,errs=errs[:5])
        ctx.close()
    b.close()
json.dump(results,open(f"/workspace/bh103/{TAG}.json","w"),indent=1)
print("DONE")
