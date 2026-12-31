
import json,sys
from playwright.sync_api import sync_playwright
BASE=sys.argv[1]; flights=sys.argv[2].split(',')
res={}
with sync_playwright() as pw:
    b=pw.chromium.launch(executable_path="/usr/bin/google-chrome",args=["--use-gl=angle","--use-angle=swiftshader","--no-sandbox"])
    def run(url):
        ctx=b.new_context(viewport={"width":1280,"height":800}); p=ctx.new_page(); errs=[]
        p.on("pageerror",lambda e:errs.append("pageerror:"+str(e)[:200]))
        p.on("console",lambda m: errs.append("console:"+m.text[:200]) if m.type=="error" else None)
        p.on("response",lambda r: errs.append(f"http{r.status}:{r.url[-80:]}") if r.status>=400 and 'youtube' not in r.url and 'favicon' not in r.url else None)
        p.goto(url,wait_until="domcontentloaded",timeout=90000); p.wait_for_timeout(9000)
        info=p.evaluate("""()=>{const s=document.querySelector('#flight-select');const c=document.querySelector('canvas');
          return {selected:s&&s.value,selText:s&&s.options[s.selectedIndex]&&s.options[s.selectedIndex].text,nopts:s&&s.options.length,
          canvas:c?[c.width,c.height]:null,clock:(document.querySelector('#clock')||{}).textContent,title:document.title}}""")
        # advance the clock: click play if present, then read clock again
        try:
            p.keyboard.press("Space"); p.wait_for_timeout(4000)
            info['clock_after']=p.evaluate("()=>(document.querySelector('#clock')||{}).textContent")
        except Exception as e: info['clock_after']=str(e)[:80]
        px=p.evaluate("""()=>{const c=document.querySelector('canvas');try{const g=document.createElement('canvas');g.width=64;g.height=40;const x=g.getContext('2d');x.drawImage(c,0,0,64,40);const d=x.getImageData(0,0,64,40).data;let n=0;for(let i=0;i<d.length;i+=4){if(d[i]+d[i+1]+d[i+2]>30)n++}return n}catch(e){return 'err '+e}}""")
        info['nonblack_px_of_2560']=px
        info['errors']=errs
        ctx.close(); return info
    res['bare']=run(BASE+"/")
    for f in flights: res[f]=run(BASE+"/?flight="+f)
    b.close()
print(json.dumps(res,indent=1))
