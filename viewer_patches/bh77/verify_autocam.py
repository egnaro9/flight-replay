import json, sys
from playwright.sync_api import sync_playwright
BASE = sys.argv[1]; FID = sys.argv[2]; OUT = sys.argv[3]
man = json.load(open(sys.argv[4]))
cues = sorted(man['camera_cues'], key=lambda c: c['t'])
res = {'errors': [], 'checks': []}
with sync_playwright() as pw:
    b = pw.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--use-gl=angle","--use-angle=swiftshader","--no-sandbox"])
    p = b.new_context(viewport={"width":1440,"height":900}).new_page()
    p.on("pageerror", lambda e: res['errors'].append(str(e)))
    p.goto(f"{BASE}/?flight={FID}&split=1", wait_until="domcontentloaded", timeout=90000)
    import time
    def poll(js, arg=None, timeout=180):
        end = time.time() + timeout
        while time.time() < end:
            try:
                if p.evaluate(js, arg) if arg is not None else p.evaluate(js): return True
            except Exception: pass
            p.wait_for_timeout(300)
        return False
    poll("() => { try { return !!(window.__fr && window.__fr.state().ready && window.__fr.globe); } catch (e) { return false; } }")
    p.wait_for_timeout(4000)
    p.evaluate("window.__fr.pause()")
    print('autocam on:', p.evaluate("document.querySelector('#proof-autocam') && document.querySelector('#proof-autocam').getAttribute('aria-pressed')"))
    for i, c in enumerate(cues):
        for dt, want in ((0.6, c['cam']), (-0.8, cues[i-1]['cam'] if i else None)):
            t = c['t'] + dt
            if want is None: continue
            p.evaluate(f"window.__fr.seek({t})")
            poll("w => { const e = document.querySelector('#proof-autocap'); return !!e && e.textContent.startsWith('AUTO CAM: ' + w); }", want.upper(), 15)
            cap = p.evaluate("(document.querySelector('#proof-autocap')||{}).textContent")
            ok = isinstance(cap, str) and cap.startswith('AUTO CAM: ' + want.upper())
            res['checks'].append({'t': round(t, 2), 'want': want, 'caption': cap, 'ok': ok})
    b.close()
res['all_ok'] = all(c['ok'] for c in res['checks']) and not res['errors']
json.dump(res, open(OUT, 'w'), indent=1)
print(json.dumps({'n': len(res['checks']), 'bad': [c for c in res['checks'] if not c['ok']], 'errors': res['errors'], 'all_ok': res['all_ok']}, indent=1))
