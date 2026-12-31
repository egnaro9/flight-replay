#!/usr/bin/env python3
import functools, http.server, json, os, threading
from playwright.sync_api import sync_playwright
ROOT = "/workspace/flight-replay-archive/starship_early_build"
SITE = ROOT + "/site_bh148"
OUT = ROOT + "/shots_bh148"
class Q(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a): pass
srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Q, directory=SITE))
threading.Thread(target=srv.serve_forever, daemon=True).start()
base = f"http://127.0.0.1:{srv.server_address[1]}"
pages = [("ss2", "/flights/ss2/"), ("ss7", "/flights/ss7/"), ("catalog", "/flights/")]
report = {}
with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/usr/bin/google-chrome")
    for name, path in pages:
        pg = b.new_page(viewport={"width": 1280, "height": 900})
        errs = []
        pg.on("console", lambda m: errs.append(m.text) if m.type == "error" else None)
        pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.goto(base + path, wait_until="networkidle", timeout=60000)
        pg.wait_for_timeout(2500)
        shot = f"{OUT}/{name}.png"
        pg.screenshot(path=shot, full_page=True)
        body = pg.inner_text("body")
        report[name] = {"url": path, "title": pg.title(), "console_errors": len(errs), "errors": errs[:5],
                        "partial_replay_text": body.count("Partial Replay"), "screenshot": shot}
        pg.close()
    b.close()
srv.shutdown()
json.dump(report, open(OUT + "/report.json", "w"), indent=1)
print(json.dumps(report, indent=1))
