#!/usr/bin/python3
import json, subprocess, time, sys, re
from playwright.sync_api import sync_playwright
S='/workspace/bh141-work/stage_site/'
base=sys.argv[1] if len(sys.argv)>1 else 'http://127.0.0.1:8996'
prefix=sys.argv[2] if len(sys.argv)>2 else 'local'
srv=None
if len(sys.argv)==1:
 srv=subprocess.Popen(['python3','-m','http.server','8996','--bind','127.0.0.1','-d',S],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
 time.sleep(1)
allerrs=[]
try:
 with sync_playwright() as pw:
  b=pw.chromium.launch(executable_path='/usr/bin/google-chrome',args=['--use-gl=angle','--use-angle=swiftshader','--no-sandbox'])
  cases=[
   ('ng1_t100','/?flight=bo_newglenn_ng1&t=100&cam=chase&speed=1'),
   ('ng1_t400','/?flight=bo_newglenn_ng1&t=400&cam=chase&speed=1'),
   ('ng1_t600','/?flight=bo_newglenn_ng1&t=600&cam=chase&speed=1'),
   ('ng1_globe','/?flight=bo_newglenn_ng1&t=500&speed=1'),
   ('ng1_report','/flights/bo_newglenn_ng1/'),
   ('ng1_compare','/compare/?a=bo_newglenn_ng1&b=bo_newglenn_ng2'),
  ]
  for name,path in cases:
   p=b.new_page(viewport={'width':1280,'height':900})
   errs=[]
   p.on('pageerror',lambda e: errs.append(str(e)[:200]))
   p.goto(base+path,wait_until='domcontentloaded',timeout=60000)
   p.wait_for_timeout(5000)
   txt=p.evaluate("() => document.body.innerText")
   fn=f'/workspace/bh141-work/{prefix}_{name}.png'
   p.screenshot(path=fn,full_page=('report' in name))
   print('=== ',name,'errors',errs)
   print(re.sub(r'\n\s*\n+','\n',txt)[:3500 if 'report' in name else 1800])
   if 'Could not load flight data' in txt: errs.append(txt[txt.index('Could not load flight data'):].split('\n')[0])
   allerrs += errs
   p.close()
  b.close()
finally:
 if srv: srv.terminate()
assert not allerrs,allerrs
