#!/usr/bin/env python3
import os, threading
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
from playwright.sync_api import sync_playwright

SHOTS = "/workspace/flight-replay-archive/early_nasa_build/shots_apply"

class QuietHandler(SimpleHTTPRequestHandler):
    def __init__(self, *args, directory=None, **kwargs):
        super().__init__(*args, directory=directory, **kwargs)
    def log_message(self, format, *args):
        pass

def serve(site):
    handler = lambda *a, **k: QuietHandler(*a, directory=site, **k)
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, server.server_address[1]

def capture(page, base, slug, t_sec, out):
    errs = []
    page.on("pageerror", lambda e: errs.append(str(e)))
    page.on("console", lambda m: errs.append(m.text) if m.type == "error" else None)
    url = f"{base}/?flight={slug}&warm=0&t={t_sec}&charts=1&autoplay=0"
    page.goto(url, wait_until="domcontentloaded", timeout=180000)
    page.wait_for_function(
        "() => { const e = document.getElementById('loading'); return !e || e.classList.contains('done') || getComputedStyle(e).opacity === '0' || getComputedStyle(e).display === 'none'; }",
        timeout=180000,
    )
    page.wait_for_timeout(1800)
    info = page.evaluate("""() => ({
      sub: (document.querySelector('.ch-sub') || {}).textContent || '',
      badge: (document.querySelector('#badge') || {}).textContent || '',
      disc: (document.querySelector('#disclaimer-line') || {}).textContent || '',
      title: document.title
    })""")
    page.screenshot(path=out, timeout=120000)
    return info, errs

sites = {
    "base": "/workspace/bh148-work/stage_site",
    "applied": "/workspace/flight-replay-archive/early_nasa_build/stage_apply",
}
servers = {}
ports = {}
for k, s in sites.items():
    servers[k], ports[k] = serve(s)

try:
    with sync_playwright() as pw:
        browser = pw.chromium.launch(
            executable_path="/usr/bin/google-chrome",
            headless=True,
            args=["--use-gl=angle", "--use-angle=swiftshader", "--enable-webgl", "--ignore-gpu-blocklist", "--disable-dev-shm-usage"],
        )
        ctx = browser.new_context(viewport={"width": 1280, "height": 800})
        for slug, t_sec in [("sa7", 200), ("apollo7", 300), ("gemini8", 250), ("ac4", 300), ("ac3", 300)]:
            page = ctx.new_page()
            info, errs = capture(page, f"http://127.0.0.1:{ports['applied']}", slug, t_sec, os.path.join(SHOTS, slug + ".png"))
            print("SHOT", slug, "badge=", repr(info["badge"]), "sub=", repr(info["sub"]), "disc=", repr(info["disc"]), "console_errors", len(errs), errs[:3])
            page.close()
        for slug, t_sec in [("apollo11", 400), ("f9-20250121-starlink-13-1", 200)]:
            for which in ("base", "applied"):
                page = ctx.new_page()
                out = os.path.join(SHOTS, f"{slug}_{which}.png")
                info, errs = capture(page, f"http://127.0.0.1:{ports[which]}", slug, t_sec, out)
                print("SHOT", slug, which, "badge=", repr(info["badge"]), "sub=", repr(info["sub"]), "console_errors", len(errs))
                page.close()
        browser.close()
finally:
    for s in servers.values():
        s.shutdown()
