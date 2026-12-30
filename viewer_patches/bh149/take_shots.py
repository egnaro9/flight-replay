#!/usr/bin/env python3
import os, threading
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
from playwright.sync_api import sync_playwright

SITE = "/workspace/flight-replay-archive/early_nasa_build/stage_test"
SHOTS = "/workspace/flight-replay-archive/early_nasa_build/shots"
os.makedirs(SHOTS, exist_ok=True)

class QuietHandler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=SITE, **kwargs)
    def log_message(self, format, *args):
        pass

server = ThreadingHTTPServer(("127.0.0.1", 0), QuietHandler)
port = server.server_address[1]
threading.Thread(target=server.serve_forever, daemon=True).start()
BASE = f"http://127.0.0.1:{port}"

try:
    with sync_playwright() as pw:
        browser = pw.chromium.launch(
            executable_path="/usr/bin/google-chrome",
            headless=True,
            args=["--use-gl=angle", "--use-angle=swiftshader", "--enable-webgl", "--ignore-gpu-blocklist", "--disable-dev-shm-usage"],
        )
        ctx = browser.new_context(viewport={"width": 1280, "height": 800})
        page = ctx.new_page()
        console_errs = []
        page.on("pageerror", lambda e: console_errs.append(str(e)))
        for slug, t_sec in [("sa7", 200), ("apollo7", 300), ("gemini8", 250), ("ac4", 300), ("apollo11", 400)]:
            url = f"{BASE}/?flight={slug}&warm=0&t={t_sec}&charts=1&autoplay=0"
            page.goto(url, wait_until="domcontentloaded", timeout=180000)
            page.wait_for_function(
                "() => { const e = document.getElementById('loading'); return !e || e.classList.contains('done') || getComputedStyle(e).opacity === '0' || getComputedStyle(e).display === 'none'; }",
                timeout=180000,
            )
            page.wait_for_timeout(1500)
            info = page.evaluate("""() => ({
              sub: (document.querySelector('#charts .ch-sub, .ch-sub') || {}).textContent || '',
              badge: (document.querySelector('.badge, #badge, .veh-badge') || {}).textContent || '',
              title: document.title,
              body: document.body.innerText.slice(0, 400)
            })""")
            out = os.path.join(SHOTS, slug + ".png")
            page.screenshot(path=out, timeout=120000)
            print("SHOT", slug, out, "sub=", repr(info["sub"]), "badge=", repr(info["badge"]))
        print("PAGE_ERRORS", len(console_errs), console_errs[:4])
        browser.close()
finally:
    server.shutdown()
