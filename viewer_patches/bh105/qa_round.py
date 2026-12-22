
import json,sys,time,re,traceback
from playwright.sync_api import sync_playwright
BASE=sys.argv[1]; TAG=sys.argv[2]; V=sys.argv[3]; DEVSEL=sys.argv[4].split(","); WARMWAIT=(sys.argv[5]=="1") if len(sys.argv)>5 else True
OUT="/workspace/bh105/shots/"
DEVS={"desk":dict(viewport={"width":1440,"height":900},device_scale_factor=1),
      "mob":dict(viewport={"width":360,"height":780},device_scale_factor=3,is_mobile=True,has_touch=True)}
CSV="t_s,alt_km,vel_kmh,proper_g,q_kpa,lat_deg,lon_deg\n"+"\n".join(f"{t},{max(0,0.0009*t*t/(1+t/400)):.3f},{min(26000,11*t*t/(1+t/200)):.1f},{1.2+t/200:.2f},{max(0,40-abs(t-67)*0.6):.2f},{25.99+t*0.0007:.4f},{-97.15+t*0.012:.4f}" for t in range(0,500,5))
BADCSV="foo,bar\n1,2\n3,4\n"
SNAP="""()=>{const q=s=>document.querySelector(s);const pn=q('#proof-panel');const app=q('#app');const z=q('#zoom-ctl');const bp=q('#btn-proof');const cs=getComputedStyle;
 let st={};try{st=window.__fr.proof.state()}catch(e){st={err:String(e)}}
 const ov=q('#proof-sync-overlay');const dv=q('#split-divider');
 const bad=[];
 if(!pn.hidden)bad.push('panel-open');
 for(const k of ['split-on','split-stacked','split-swap','split-fill','zoom-locked','split-dragging'])if(document.body.classList.contains(k))bad.push('body.'+k);
 for(const k of ['split-proof','split-stacked','split-tight-h'])if(app.classList.contains(k))bad.push('app.'+k);
 if(document.querySelectorAll('iframe').length)bad.push('iframes='+document.querySelectorAll('iframe').length);
 if(ov&&ov.classList.contains('show'))bad.push('sync-overlay-visible');
 if(st.mode||st.ready||st.autoCam)bad.push('player-state:'+JSON.stringify([st.mode,st.ready,st.autoCam]));
 if(z&&z.parentNode!==document.body)bad.push('zoom-in-'+(z.parentNode.id||z.parentNode.tagName));
 if(z&&z.style.top)bad.push('zoom-inline-top');
 if(/[?&](proof|split)=/.test(location.search))bad.push('url:'+location.search);
 return {bad,zoom:z&&Math.round(z.getBoundingClientRect().top*100)/100}}"""
SAMPLE="""(ms)=>new Promise(res=>{const a=document.getElementById('zoom-in'),b=document.getElementById('zoom-out');const out=[];const t0=performance.now();
 const id=setInterval(()=>{const ra=a.getBoundingClientRect(),rb=b.getBoundingClientRect();out.push([+ra.top.toFixed(2),+rb.top.toFixed(2)]);if(performance.now()-t0>ms){clearInterval(id);res(out)}},50)})"""
CHILDOV="""()=>{const p=document.getElementById('sov-panel')||document.querySelector('.sov-panel');if(!p)return ['no-panel'];const k=[...p.children].filter(e=>{const c=getComputedStyle(e);return c.display!=='none'&&e.getBoundingClientRect().height>2});const out=[];for(let i=0;i<k.length;i++)for(let j=i+1;j<k.length;j++){const a=k[i].getBoundingClientRect(),b=k[j].getBoundingClientRect();const h=Math.min(a.bottom,b.bottom)-Math.max(a.top,b.top);if(h>1)out.append?0:out.push((k[i].className||k[i].tagName)+' x '+(k[j].className||k[j].tagName)+' '+Math.round(h))}return out}"""
OVERLAP="""()=>{
 const sels=['#top-header','#v10-navball','#sh-card','#tlm-panel','#charts','#veh-first','#veh-upper','#center','#timeline','#zoom-ctl','#sov-panel','#more-pop','#hud-restore','#globe-exag-badge','#sim-hud #sh-horizon'];
 const vis=e=>{if(!e)return false;const cs=getComputedStyle(e);if(cs.display==='none'||cs.visibility==='hidden'||parseFloat(cs.opacity)===0||e.hidden)return false;const r=e.getBoundingClientRect();return r.width>4&&r.height>4};
 const items=[];for(const s of sels){const e=document.querySelector(s);if(vis(e)){const r=e.getBoundingClientRect();items.push({s,l:r.left,t:r.top,r:r.right,b:r.bottom})}}
 const clashes=[];
 for(let i=0;i<items.length;i++)for(let j=i+1;j<items.length;j++){const a=items[i],b=items[j];
   const w=Math.min(a.r,b.r)-Math.max(a.l,b.l),h=Math.min(a.b,b.b)-Math.max(a.t,b.t);
   if(w>3&&h>3){ if((a.s==='#center'&&b.s==='#zoom-ctl')) continue; clashes.push(a.s+' x '+b.s+' '+Math.round(w)+'x'+Math.round(h)); } }
 const off=items.filter(a=>a.r>innerWidth+2||a.b>innerHeight+2||a.l<-2||a.t<-2).map(a=>a.s);
 return {shown:items.map(a=>a.s),clashes,off}}"""
res=[]; 
def rec(dev,sc,**kw):
    kw.update(dev=dev,sc=sc); res.append(kw); print(json.dumps(kw)[:700],flush=True)
with sync_playwright() as pw:
    b=pw.chromium.launch(executable_path="/usr/bin/google-chrome",args=["--use-gl=angle","--use-angle=swiftshader","--no-sandbox"])
    for dn in DEVSEL:
        dv=DEVS[dn]; mob=dn=="mob"
        def newpage(q,wait=9000):
            ctx=b.new_context(**dv); p=ctx.new_page(); errs=[]; http=[]
            p.on("pageerror",lambda e:errs.append("pageerror:"+str(e)[:160]))
            p.on("console",lambda m: errs.append("console:"+m.text[:160]) if m.type=="error" and "429" not in m.text and "youtube" not in m.text.lower() and "Failed to load resource" not in m.text else None)
            p.on("response",lambda r: http.append((r.status,r.url[:120])) if r.status>=400 and "youtube" not in r.url and "ytimg" not in r.url and "google" not in r.url else None)
            p.goto(BASE+q+("&" if "?" in q else "?")+V,wait_until="domcontentloaded",timeout=90000); p.wait_for_timeout(wait)
            return ctx,p,errs,http
        def openproof(p):
            if mob:
                p.evaluate("document.getElementById('btn-more').click()"); p.wait_for_timeout(500)
                p.evaluate("document.querySelector('[data-proxy=btn-proof]').click()")
            else: p.evaluate("document.getElementById('btn-proof').click()")
        def more(p,proxy):
            p.evaluate("document.getElementById('btn-more').click()"); p.wait_for_timeout(400)
            p.evaluate("(id)=>document.querySelector('[data-proxy='+id+']').click()",proxy)
        def layers_btn(p,id):
            if mob: more(p,id)
            else:
                p.evaluate("document.getElementById('btn-layers').click()"); p.wait_for_timeout(300)
                p.evaluate("(id)=>document.getElementById(id).click()",id)
        try:
            # ---- A: default page
            ctx,p,errs,http=newpage("")
            st=p.evaluate("JSON.stringify(window.__fr.state())")
            ov=p.evaluate(OVERLAP); shot=p.screenshot(path=OUT+f"{TAG}_{dn}_default.png",timeout=120000)
            rec(dn,"default-page",state=json.loads(st)["flight"],title=p.title(),errs=errs[:4],http=http[:4],clashes=ov["clashes"],off=ov["off"],shown=ov["shown"])
            ctx.close()
            # ---- B: ss16 deep link, LIVE DATA, overlay
            ctx,p,errs,http=newpage("?flight=ss16&t=150&autoplay=0")
            p.evaluate("window.__fr.pause()"); p.wait_for_timeout(1000)
            on0=p.evaluate("window.__fr.tlm.isOn()")
            if not on0:
                layers_btn(p,"btn-tlm"); p.wait_for_timeout(800)
            on1=p.evaluate("window.__fr.tlm.isOn()")
            txt=p.evaluate("document.getElementById('tlm-panel').innerText.replace(/\\n/g,' | ')")
            ov1=p.evaluate(OVERLAP); p.screenshot(path=OUT+f"{TAG}_{dn}_tlm_on.png",timeout=120000)
            # ring values at several times
            rings=[]
            cues_e=p.evaluate("(async()=>{const r=await fetch('data/ss16.json');const j=await r.json();return j.engine_cues})()")
            def expect(role,t):
                want=['booster','first'] if role=='first' else ['ship','upper']
                c=[x for x in cues_e if str(x.get('vehicle','')).lower() in want][0]
                if not t>=c['t'][0]: return '--'
                k=0
                for i,tt in enumerate(c['t']):
                    if tt<=t: k=i
                    else: break
                return str(round(c['engines'][k]))+'/'+('33' if role=='first' else '6')
            for t in (-3,50,100,139,150,300,380,420,500):
                exp=expect('first',t)+' '+expect('upper',t)
                p.evaluate("(t)=>window.__fr.seek(t)",t)
                got=''
                for _ in range(40):
                    p.wait_for_timeout(500)
                    got=p.evaluate("[...document.querySelectorAll('.tlm-ring-n')].map(e=>e.textContent).join(' ')")
                    if got==exp: break
                lit=p.evaluate("document.querySelectorAll('.tlm-eng.lit').length")
                rings.append([t,got,exp,got==exp,lit])
            rec(dn,"tlm-ring",default_on=on0,on=on1,text=txt[:260],rings=rings,clashes=ov1["clashes"],off=ov1["off"],errs=errs[:3])
            # tlm with sim hud + charts
            p.evaluate("window.__fr.seek(150)")
            if not mob:
                p.evaluate("document.getElementById('btn-simhud').click()"); p.wait_for_timeout(800)
                o2=p.evaluate(OVERLAP); rec(dn,"tlm+simhud",clashes=o2["clashes"],off=o2["off"],cls=p.evaluate("document.getElementById('tlm-panel').className"))
                p.evaluate("document.getElementById('btn-simhud').click()"); p.wait_for_timeout(400)
            # tlm off then on
            layers_btn(p,"btn-tlm"); p.wait_for_timeout(500); off_=p.evaluate("window.__fr.tlm.isOn()")
            layers_btn(p,"btn-tlm"); p.wait_for_timeout(500); on_=p.evaluate("window.__fr.tlm.isOn()")
            rec(dn,"tlm-toggle",off=(not off_),on_again=on_)
            # ---- C: Sim vs Real: use the real file input path
            if mob: more(p,"btn-simover")
            else:
                p.evaluate("document.getElementById('btn-simover-ch').click()") if p.evaluate("window.__fr.state().charts") else (p.evaluate("document.getElementById('btn-charts').click()"), p.wait_for_timeout(500), p.evaluate("document.getElementById('btn-simover-ch').click()"))
            p.wait_for_timeout(700)
            opened=p.evaluate("window.__fr.simOverlay.isOpen()")
            ovp=p.evaluate(OVERLAP)
            p.set_input_files("#sov-file",files=[{"name":"sim_trajectory.csv","mimeType":"text/csv","buffer":CSV.encode()}]); p.wait_for_timeout(1500)
            info=p.evaluate("(()=>{const o=window.__fr.simOverlay;return {loaded:o.hasOverlay(),msg:document.querySelector('.sov-msg').textContent,stats:(document.querySelector('.sov-stats')||{}).innerText||'',legend:document.querySelector('.sov-legend').classList.contains('on'),chartLegendHidden:document.querySelector('.ch-simlegend').hidden,charts:window.__fr.state().charts,track:!!(window.__fr.globe.overlayGroup)}})()")
            p.screenshot(path=OUT+f"{TAG}_{dn}_sov_loaded.png",timeout=120000)
            ov2=p.evaluate(OVERLAP); childov=p.evaluate(CHILDOV)
            # bad csv
            p.set_input_files("#sov-file",files=[{"name":"bad.csv","mimeType":"text/csv","buffer":BADCSV.encode()}]); p.wait_for_timeout(800)
            badmsg=p.evaluate("document.querySelector('.sov-msg').textContent"); still=p.evaluate("window.__fr.simOverlay.hasOverlay()")
            # shift
            p.evaluate("(()=>{const i=document.querySelector('.sov-row input');i.value='5';i.dispatchEvent(new Event('input'))})()"); p.wait_for_timeout(300)
            shifted=p.evaluate("window.__fr.simOverlay.charts.ov.shift")
            # chart pixel check: overlay colour present in chart canvases
            if mob and not p.evaluate("window.__fr.state().charts"):
                p.evaluate("window.__fr.simOverlay.close()"); p.evaluate("document.getElementById('btn-charts').click()"); p.wait_for_timeout(800)
            elif not mob: p.wait_for_timeout(300)
            pix=p.evaluate("""()=>{let n=0;for(const cv of document.querySelectorAll('#charts-body canvas')){const c=cv.getContext('2d');const d=c.getImageData(0,0,cv.width,cv.height).data;for(let i=0;i<d.length;i+=4){if(d[i]>220&&d[i+1]<130&&d[i+2]>180&&d[i+3]>100)n++}}return n}""")
            p.screenshot(path=OUT+f"{TAG}_{dn}_sov_charts.png",timeout=120000)
            # clear
            if mob and p.evaluate("window.__fr.simOverlay.el.hidden"): p.evaluate("window.__fr.simOverlay.open()"); p.wait_for_timeout(300)
            p.evaluate("document.getElementById('sov-clear').click()"); p.wait_for_timeout(500)
            cl=p.evaluate("(()=>{const o=window.__fr.simOverlay;return {loaded:o.hasOverlay(),chartOv:!!window.__fr.simOverlay.charts.ov,legendHidden:document.querySelector('.ch-simlegend').hidden,track:!!window.__fr.globe.overlayGroup,simSpans:document.querySelectorAll('.ch-sim').length}})()")
            pix2=p.evaluate("""()=>{let n=0;for(const cv of document.querySelectorAll('#charts-body canvas')){const c=cv.getContext('2d');const d=c.getImageData(0,0,cv.width,cv.height).data;for(let i=0;i<d.length;i+=4){if(d[i]>220&&d[i+1]<130&&d[i+2]>180&&d[i+3]>100)n++}}return n}""")
            rec(dn,"sim-vs-real",opened=opened,panel_clashes=ovp["clashes"],info=info,after_load_clashes=ov2["clashes"],child_overlap=childov,badcsv_msg=badmsg[:120],kept_overlay_after_bad=still,shift=shifted,overlay_pixels=pix,cleared=cl,pixels_after_clear=pix2,errs=errs[:3],http=http[:3])
            ctx.close()
            # ---- D: AUTO CAM timing (proof deep link)
            ctx,p,errs,http=newpage("?flight=ss16&proof=1&split=1",wait=9000)
            if WARMWAIT:
                for _ in range(80):
                    if p.evaluate("window.__fr.state().warm===true"): break
                    p.wait_for_timeout(5000)
            warm=p.evaluate("window.__fr.state().warm")
            cues=p.evaluate("(async()=>{const r=await fetch('verify/ss16.json');const j=await r.json();return j.camera_cues.map(c=>[c.t,c.cam])})()")
            rows=[]
            prog0=p.evaluate("window.__fr.globe.renderer.info.programs.length")
            for ct,cam in cues[1:]:
                r=p.evaluate("""async([ct,cam])=>{const fr=window.__fr;const raf=()=>new Promise(r=>requestAnimationFrame(r));fr.pause();fr.seek(ct-3);await raf();await raf();await raf();
                  const n0=fr.globe.renderer.info.programs.length;const a=performance.now();fr.seek(ct+0.2);let f=0;
                  while(fr.state().camMode!==cam&&f<60){await raf();f++}
                  const sw=performance.now()-a;await raf();const n1=fr.globe.renderer.info.programs.length;return {cue:ct,cam,frames:f,switch_ms:Math.round(sw),mode:fr.state().camMode,new_programs:n1-n0}}""",[ct,cam])
                rows.append(r)
            rec(dn,"autocam",warm=warm,state=p.evaluate("JSON.stringify(window.__fr.proof.state())")[:160],rows=rows,errs=errs[:3])
            # ---- E: proof enter/exit/re-enter
            ctx.close()
            ctx,p,errs,http=newpage("?flight=ss16")
            pre=p.evaluate(SAMPLE,1000); base=p.evaluate(SNAP)
            paths=["btn","exit","x","esc","btn","exit","esc","x"]
            out=[]
            for i,path in enumerate(paths):
                openproof(p); p.wait_for_timeout(3500 if i==0 else 2200)
                o=p.evaluate(SNAP); od=p.evaluate(SAMPLE,800)
                if path=="btn": p.evaluate("document.getElementById('btn-proof').click()")
                elif path=="exit": p.evaluate("document.getElementById('proof-exit-split').click()")
                elif path=="x": p.evaluate("document.querySelector('.proof-close').click()")
                else:
                    p.evaluate("(()=>{if(document.activeElement&&document.activeElement.blur)document.activeElement.blur();document.body.focus();})()"); p.keyboard.press("Escape")
                p.wait_for_timeout(800)
                c=p.evaluate(SNAP); cd=p.evaluate(SAMPLE,1200)
                drift=lambda s:round(max(x[0] for x in s)-min(x[0] for x in s),2)
                out.append({"i":i,"path":path,"closed_bad":c["bad"],"open_drift":drift(od),"close_drift":drift(cd)})
            rec(dn,"proof-cycles",pre_drift=round(max(x[0] for x in pre)-min(x[0] for x in pre),2),results=out,errs=errs[:3])
            ctx.close()
            # ---- F: Falcon 9 + NASA + CSV + IndexNow
            for fid in ("f9b","artemis1"):
                ctx,p,errs,http=newpage("?flight="+fid+"&autoplay=0&t=60")
                p.evaluate("window.__fr.pause()")
                f=p.evaluate("window.__fr.state().flight"); 
                layers_btn(p,"btn-tlm"); p.wait_for_timeout(700)
                tl=p.evaluate("window.__fr.tlm.isOn()"); ringsHidden=p.evaluate("window.__fr.tlm.rings.hidden"); txt=p.evaluate("document.getElementById('tlm-panel').innerText.replace(/\\n/g,' | ')")[:200]
                o=p.evaluate(OVERLAP)
                okl=p.evaluate("(csv)=>window.__fr.simOverlay.load(csv,'sim_"+fid+".csv')",CSV); p.wait_for_timeout(600)
                st=p.evaluate("(document.querySelector('.sov-stats')||{}).innerText||''")[:160]
                p.evaluate("window.__fr.simOverlay.clear()")
                rec(dn,"flight-"+fid,flight=f,tlm_on=tl,rings_hidden=ringsHidden,text=txt,clashes=o["clashes"],overlay_ok=okl,stats=st,errs=errs[:3],http=http[:3])
                ctx.close()
            ctx,p,errs,http=newpage("")
            csvr=p.evaluate("(async()=>{const r=await fetch('/flights/ss16/telemetry.csv');const t=await r.text();return [r.status,t.length,t.split('\\n')[0]]})()")
            inx=p.evaluate("(async()=>{const r=await fetch('/0b161ec8a737edbe715b715d3d2864c5.txt');return [r.status,(await r.text()).trim()]})()")
            llm=p.evaluate("(async()=>{const r=await fetch('/llms.txt');const t=await r.text();return [r.status,/189 total/.test(t),/188/.test(t)]})()")
            meta=p.evaluate("[document.title,document.querySelector('meta[property=\"og:title\"]').content,document.querySelector('meta[name=\"twitter:title\"]').content,document.querySelector('meta[name=description]').content.slice(0,60)]")
            rec(dn,"static",csv=csvr,indexnow=inx,llms=llm,meta=meta)
            ctx.close()
        except Exception as e:
            rec(dn,"EXCEPTION",err=traceback.format_exc()[-900:])
    b.close()
json.dump(res,open(f"/workspace/bh105/logs/{TAG}.json","w"),indent=1)
print("DONE")

