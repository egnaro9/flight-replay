from playwright.sync_api import sync_playwright
base="http://127.0.0.1:8988"
flights=['f9-20250121-starlink-13-1','rl-20251221-the-wisdom-god-guides','rl-20250208-iot-4-you-and-me']
with sync_playwright() as pw:
    b=pw.chromium.launch(executable_path="/usr/bin/google-chrome",args=["--use-gl=angle","--use-angle=swiftshader","--no-sandbox"])
    for f in flights:
        p=b.new_page(viewport={"width":1280,"height":800}); errs=[]
        p.on("pageerror", lambda e: errs.append(str(e)[:180]))
        p.goto(base+"/?flight="+f+"&cam=chase&speed=50", wait_until="domcontentloaded", timeout=90000)
        p.wait_for_timeout(6000)
        clocks=[]
        for i in range(8):
            p.wait_for_timeout(2500)
            clocks.append(p.evaluate("() => document.querySelector('#clock').textContent.trim()"))
        print(f, clocks, 'errors', errs)
        p.screenshot(path='/workspace/bh129-work/shot4_'+f+'.png')
        p.close()
    b.close()
