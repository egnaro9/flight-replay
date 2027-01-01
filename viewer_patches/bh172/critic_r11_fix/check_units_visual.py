import functools, http.server, threading, sys, json
from pathlib import Path
from playwright.sync_api import sync_playwright

root=Path(sys.argv[1])
class Q(http.server.SimpleHTTPRequestHandler):
 def log_message(self,*a): pass
srv=http.server.ThreadingHTTPServer(("127.0.0.1",0),functools.partial(Q,directory=str(root)))
threading.Thread(target=srv.serve_forever,daemon=True).start()
base=f"http://127.0.0.1:{srv.server_address[1]}"
out=Path("/workspace/flight-replay-archive/critic_r11_fix/proof_apollo11_report_bh171.png")
idx=json.load(open(root/"data/index.json"))
api={f["id"] for f in json.load(open(root/"api/flights.json"))["flights"]}
with sync_playwright() as p:
 b=p.chromium.launch(headless=True,executable_path="/usr/bin/google-chrome")
 page=b.new_page(viewport={"width":1280,"height":1100})
 total=0; bad=[]
 for f in idx:
  if f["name"] in api: continue
  page.goto(f"{base}/flights/{f['name']}/",wait_until="load")
  vals=page.evaluate("""() => [...document.querySelectorAll('tbody tr > td:nth-child(3)')].filter(td=>td.textContent.trim()).map(td=>{
   const r=document.createRange();r.selectNodeContents(td);
   return [td.parentElement.children[0].textContent,td.textContent.trim(),new Set([...r.getClientRects()].filter(x=>x.width).map(x=>Math.round(x.top))).size,td.scrollWidth,td.clientWidth];
  })""")
  total+=len(vals)
  for v in vals:
   if v[2]!=1 or v[3]>v[4]+1: bad.append((f["name"],v))
  if f["name"]=="apollo11":
   page.locator("h2",has_text="Mission Events").scroll_into_view_if_needed()
   page.wait_for_timeout(200)
   page.screenshot(path=str(out))
   print("Apollo 11:",[v[:2] for v in vals])
 print("checked",total,"split or overflowing",bad)
 mob=b.new_page(viewport={"width":390,"height":844},is_mobile=True,has_touch=True)
 mob.goto(base+"/flights/apollo11/",wait_until="load")
 print("mobile overflow",mob.evaluate("() => document.documentElement.scrollWidth > window.innerWidth"))
 b.close()
srv.shutdown()
sys.exit(1 if bad else 0)
