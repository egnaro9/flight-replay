#!/usr/bin/env python3
"""
Cache bump (?v=20261222b) + comprehensive Desktop & Galaxy S23 Playwright verification.
"""
import glob
import http.server
import os
import re
import socketserver
import threading
from playwright.sync_api import sync_playwright

SITE = "/tmp/bh113/site"

# 1. Bump cache query string across root HTML/JS + compare + sim
bumped = 0
for pattern in ["*.html", "*.js", "compare/*.html", "compare/*.js", "sim/*.html", "sim/*.js"]:
    for p in glob.glob(os.path.join(SITE, pattern)):
        with open(p) as f:
            txt = f.read()
        new_txt = re.sub(r"\?v=2026122[0-9][a-z]", "?v=20261222b", txt)
        if new_txt != txt:
            with open(p, "w") as f:
                f.write(new_txt)
            bumped += 1
print(f"[CACHE] Bumped ?v=20261222b in {bumped} files")

# 2. Check zero em/en dashes in key modified files
dash_hits = []
for rel in ["index.html", "app.js", "hud.js", "readout.js", "proof.js", "flights/index.html", "flights/ss16/index.html", "compare/index.html", "compare/compare3d.js", "sandbox/index.html", "sim/index.html", "sim/sim.js", "sim/sim-physics.js"]:
    p = os.path.join(SITE, rel)
    with open(p) as f:
        s = f.read()
    if "\u2014" in s or "\u2013" in s:
        dash_hits.append(rel)
assert not dash_hits, f"Em/en dashes found in: {dash_hits}"
print("[DASH] Zero em/en dashes across all modified site files")

# 3. Serve /tmp/bh113/site locally
class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=SITE, **kwargs)
    def log_message(self, format, *args):
        pass

httpd = socketserver.TCPServer(("127.0.0.1", 0), QuietHandler)
port = httpd.server_address[1]
t = threading.Thread(target=httpd.serve_forever, daemon=True)
t.start()
BASE = f"http://127.0.0.1:{port}"
print(f"[SERVER] Serving {SITE} at {BASE}")

errors = []
with sync_playwright() as p:
    browser = p.chromium.launch(executable_path="/usr/bin/google-chrome", headless=True, args=["--use-gl=angle", "--use-angle=swiftshader", "--enable-webgl"])

    # --- DESKTOP 1440x900 ---
    ctx = browser.new_context(viewport={"width": 1440, "height": 900})
    page = ctx.new_page()
    page_errs = []
    page.on("pageerror", lambda e: page_errs.append(str(e)))
    page.on("console", lambda m: page_errs.append(m.text) if m.type == "error" else None)

    # Track initial load bytes for F-34
    total_bytes = [0]
    loaded_8k = [False]
    def on_resp(resp):
        try:
            if "earth_day_8192" in resp.url: loaded_8k[0] = True
            cl = resp.headers.get("content-length")
            if cl:
                total_bytes[0] += int(cl)
        except Exception:
            pass
    page.on("response", on_resp)

    # 3a. Main viewer /
    page.goto(f"{BASE}/", wait_until="networkidle", timeout=30000)
    page.wait_for_timeout(1500)
    ab_hidden = page.evaluate("() => { const e = document.getElementById('anomaly-badge'); return !e || e.hidden || e.textContent.trim() === ''; }")
    disc_vis = page.evaluate("() => { const e = document.getElementById('disclaimer-line'); return e && getComputedStyle(e).opacity !== '0' && e.getBoundingClientRect().height > 0; }")
    nb_tag = page.evaluate("() => document.querySelector('.v10-nb-tag')?.textContent?.trim()")
    exag_txt = page.evaluate("() => { const e = document.getElementById('globe-exag-badge'); return e && !e.hidden ? e.textContent.trim() : null; }")
    title_txt = page.title()
    print(f"[DESKTOP /] title={title_txt!r} ab_hidden={ab_hidden} disc_vis={disc_vis} nb_tag={nb_tag!r} exag={exag_txt!r} init_MB={total_bytes[0]/1048576:.2f}")
    assert "Verified" not in title_txt, f"F-07 title still says Verified: {title_txt}"
    assert ab_hidden, "F-30 red anomaly chip still visible on Flight 16!"
    assert disc_vis, "F-31 disclaimer line not visible at load!"
    assert nb_tag == "DERIVED", f"F-35 navball tag is {nb_tag}"
    assert exag_txt and "NOT TO SCALE" in exag_txt, f"F-42 exag badge is {exag_txt}"
    assert not loaded_8k[0], "F-34 earth_day_8192.webp was loaded before interaction!"

    # 3b. Catalog /flights/
    page.goto(f"{BASE}/flights/", wait_until="networkidle", timeout=20000)
    nested = page.evaluate("() => document.querySelectorAll('article article').length")
    n_h3 = page.evaluate("() => document.querySelectorAll('article.card h3').length")
    # Click Falcon 9 filter
    page.click("button[data-filter='vehicle'][data-val='falcon']")
    page.wait_for_timeout(500)
    f9_vis = page.evaluate("() => Array.from(document.querySelectorAll('article.card')).filter(c => getComputedStyle(c).display !== 'none').length")
    print(f"[DESKTOP /flights/] nested={nested} h3_count={n_h3} f9_visible={f9_vis}")
    assert nested == 0, f"F-01 nested articles: {nested}"
    assert n_h3 == 187, f"F-01 h3 count: {n_h3}"
    assert f9_vis == 179, f"F-01 Falcon 9 filter visible: {f9_vis}"

    # 3c. Flight 16 report /flights/ss16/ vs /flights/ss15/
    page.goto(f"{BASE}/flights/ss16/", wait_until="networkidle", timeout=20000)
    h1_16 = page.evaluate("() => document.querySelector('h1')?.textContent?.trim()")
    h2_16 = page.evaluate("() => Array.from(document.querySelectorAll('h2')).map(x => x.textContent.trim())")
    body_16 = page.evaluate("() => document.body.innerText")
    page.goto(f"{BASE}/flights/ss15/", wait_until="networkidle", timeout=20000)
    h2_15 = page.evaluate("() => Array.from(document.querySelectorAll('h2')).map(x => x.textContent.trim())")
    print(f"[DESKTOP /flights/ss16/] h1={h1_16!r} h2_match={h2_16 == h2_15} h2={h2_16}")
    assert h1_16 and "Starship Flight 16" in h1_16, f"F-02 h1 missing: {h1_16}"
    assert h2_16 == h2_15, f"F-02 h2 mismatch: {h2_16} vs {h2_15}"
    assert "orbital insertion" not in body_16.lower(), "F-37 orbital insertion still on ss16!"
    assert "21:13:00" not in body_16, "F-17 :00 seconds still on ss16!"

    # 3d. Compare /compare/?a=ss16&b=ss15
    page.goto(f"{BASE}/compare/?a=ss16&b=ss15", wait_until="domcontentloaded", timeout=20000)
    page.wait_for_function("() => window.__compareReady === true", timeout=15000)
    page.locator("canvas").wait_for(state="visible", timeout=10000); page.wait_for_timeout(500)
    ev_rows = page.evaluate("() => Array.from(document.querySelectorAll('#events tbody tr')).map(tr => Array.from(tr.cells).map(c => c.textContent.trim()))")
    row_names = [r[0] for r in ev_rows]
    # Test wheel scroll over canvas (F-18)
    box = page.locator("canvas").bounding_box()
    if box:
        page.mouse.move(box["x"] + box["width"]/2, box["y"] + box["height"]/2)
        page.mouse.wheel(0, 400)
        page.wait_for_timeout(500)
    scroll_y = page.evaluate("() => window.scrollY")
    print(f"[DESKTOP /compare/] rows={row_names} scrollY={scroll_y}")
    assert row_names.index("SECO") < row_names.index("Last altitude read"), f"F-20 order wrong: {row_names}"
    assert scroll_y > 0, f"F-18 wheel did not scroll page: scrollY={scroll_y}"

    # 3e. Sandbox /sandbox/
    page.goto(f"{BASE}/sandbox/", wait_until="networkidle", timeout=20000)
    page.wait_for_timeout(1000)
    sb_text = page.evaluate("() => document.body.innerText")
    print(f"[DESKTOP /sandbox/] has_derived_peak_g={'DERIVED PEAK G' in sb_text.upper()} has_read_peak_g={'READ PEAK G' in sb_text.upper()}")
    assert "READ PEAK G" not in sb_text.upper(), "F-47 READ PEAK G still present!"

    # 3f. Sim /sim/ at 768px (F-21) and 1440px (F-23, F-40)
    page.set_viewport_size({"width": 768, "height": 900})
    page.goto(f"{BASE}/sim/", wait_until="networkidle", timeout=20000)
    page.wait_for_timeout(1000)
    pe_txt = page.evaluate("() => document.getElementById('t-pe')?.textContent?.trim()")
    warp10_box = page.locator("button[data-warp='10']").bounding_box()
    globe_box = page.locator("button[data-cam='globe']").bounding_box()
    has_csv_btn = page.locator("#btn-export-sim-csv").count() == 1
    print(f"[TABLET 768 /sim/] pe={pe_txt!r} warp10_right={warp10_box['x']+warp10_box['width']:.0f} globe_right={globe_box['x']+globe_box['width']:.0f} csv_btn={has_csv_btn}")
    assert pe_txt in ("--", "Suborbital"), f"F-23 bad perigee on pad: {pe_txt}"
    assert warp10_box["x"] + warp10_box["width"] <= 768, f"F-21 10x button clipped at 768px: {warp10_box}"
    assert globe_box["x"] + globe_box["width"] <= 768, f"F-21 GLOBE button clipped at 768px: {globe_box}"
    assert has_csv_btn, "F-40 Export CSV button missing!"

    if page_errs:
        print("[DESKTOP ERRORS]", page_errs[:5])
        errors.extend(page_errs)
    ctx.close()

    # --- GALAXY S23 (360x780, 3x DPR, touch) ---
    mctx = browser.new_context(viewport={"width": 360, "height": 780}, device_scale_factor=3, has_touch=True, is_mobile=True)
    mpage = mctx.new_page()
    m_errs = []
    mpage.on("pageerror", lambda e: m_errs.append(str(e)))
    mpage.on("console", lambda m: m_errs.append(m.text) if m.type == "error" else None)

    # S23 Main viewer + Analysis mode
    mpage.goto(f"{BASE}/?mode=analysis", wait_until="networkidle", timeout=25000)
    mpage.wait_for_timeout(1200)
    m_disc = mpage.evaluate("() => { const e = document.getElementById('disclaimer-line'); return e && getComputedStyle(e).opacity !== '0' && e.getBoundingClientRect().height > 0; }")
    m_exit = mpage.locator("#analysis-exit").is_visible()
    print(f"[S23 /?mode=analysis] disc_vis={m_disc} analysis_exit_vis={m_exit}")
    assert m_disc, "F-31 disclaimer not visible on S23!"
    assert m_exit, "BH-111 analysis-exit not visible on S23!"

    # S23 Sim /sim/ (F-22: no overlapping panels at 360px)
    mpage.goto(f"{BASE}/sim/", wait_until="networkidle", timeout=20000)
    mpage.wait_for_timeout(800)
    sim_mob_ok = mpage.evaluate("() => { const l = document.getElementById('left-panel'); const r = document.getElementById('right-panel'); return getComputedStyle(l).display === 'none' && getComputedStyle(r).display === 'none'; }")
    print(f"[S23 /sim/] panels_collapsed={sim_mob_ok}")
    assert sim_mob_ok, "F-22 Sim panels not collapsed on 360px phone!"

    if m_errs:
        print("[S23 ERRORS]", m_errs[:5])
        errors.extend(m_errs)
    mctx.close()
    browser.close()

httpd.shutdown()
assert not errors, f"Console/page errors detected: {errors}"
print("ALL LOCAL DESKTOP & GALAXY S23 PLAYWRIGHT CHECKS PASSED WITH 0 ERRORS!")
