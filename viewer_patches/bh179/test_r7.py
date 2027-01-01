#!/usr/bin/env python3
"""test_r7.py - Automated static + Playwright browser verification for Round 7 fixes (build bh163 / tag y)."""

import csv
import glob
import http.server
import json
import os
import re
import socket
import socketserver
import sys
import threading

SITE = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else "/workspace/bh163-work/stage_site"
SHOT_DIR = os.path.abspath(sys.argv[2]) if len(sys.argv) > 2 else "/workspace/flight-replay-archive/critic_r7_fix"
os.makedirs(SHOT_DIR, exist_ok=True)

passed = 0
failed = []

def check(tag, cond, msg):
    global passed
    if cond:
        passed += 1
        print(f"PASS [{tag}] {msg}")
    else:
        failed.append(f"[{tag}] {msg}")
        print(f"FAIL [{tag}] {msg}")

# --- Invariants ---
check("INV", os.path.exists(os.path.join(SITE, "0b161ec8a737edbe715b715d3d2864c5.txt")), "IndexNow file preserved")
check("INV", os.path.exists(os.path.join(SITE, "functions", "api", "feedback.js")), "feedback function preserved")
all_js = ""
for fn in ("sim_vehicles.js", "globe.js", "app.js", "index.html", "proof.js", "hud.js", "home_compare.js"):
    p = os.path.join(SITE, fn)
    if os.path.exists(p):
        all_js += open(p, encoding="utf-8", errors="ignore").read()
for tok in ("createHotStageMaterial", "analysis-exit", "proof-webcast-audio", "wallops"):
    check("INV", tok in all_js, f"invariant {tok} present")
check("INV", re.search(r"\?v=202[67]\d{4}[a-z]", open(os.path.join(SITE, "index.html"), encoding="utf-8").read()) is not None, "build tag present in index.html")

# --- X-01 static ---
ends = json.load(open(os.path.join(SITE, "data", "endings.json"), encoding="utf-8"))
check("X-01", ends["ss1"]["apogee_km"] == 39.0 and "39.0 km" in ends["ss1"]["detail"] and "35 km" not in ends["ss1"]["detail"],
      f"ss1 ending apogee unified to 39.0 km ({ends['ss1']['detail']})")

# --- X-02 static: 0 webcast alt jumps > 9.5 km/s, 0 speed jumps > 500 km/h/s, 0 early pad speed anomalies ---
idx = json.load(open(os.path.join(SITE, "data", "index.json"), encoding="utf-8"))
flights = idx["flights"] if isinstance(idx, dict) else idx
alt_bad = []
spd_bad = []
for f in flights:
    jp = os.path.join(SITE, "data", f["file"])
    d = json.load(open(jp, encoding="utf-8"))
    meta = d.get("meta") or {}
    if meta.get("planned_trajectory") or meta.get("data_source_type") == "nasa_flight_report":
        continue
    for vk, tr in (d.get("vehicles") or {}).items():
        ts = tr.get("t") or []
        alts = tr.get("alt_km") or []
        spds = tr.get("speed_kmh") or []
        ast = tr.get("alt_status") or []
        sst = tr.get("speed_status") or []
        pa = None
        for i in range(min(len(ts), len(alts))):
            if alts[i] is None: continue
            if i < len(ast) and ast[i] in ("missing", "dropped", "gap", "rejected", "withheld"): continue
            if pa is not None:
                dt = ts[i] - ts[pa]
                if dt > 0 and abs(alts[i] - alts[pa]) / dt > 9.5:
                    alt_bad.append((f["name"], vk, ts[i], round(abs(alts[i] - alts[pa]) / dt, 2)))
            pa = i
        ps = None
        for i in range(min(len(ts), len(spds))):
            if spds[i] is None: continue
            if i < len(sst) and sst[i] in ("missing", "dropped", "gap", "rejected", "withheld"): continue
            if 0 <= ts[i] <= 30 and spds[i] > 40.0 * ts[i] + 150.0:
                spd_bad.append((f["name"], vk, ts[i], spds[i]))
            if ps is not None:
                dt = ts[i] - ts[ps]
                if dt > 0 and abs(spds[i] - spds[ps]) / dt > 500.0:
                    spd_bad.append((f["name"], vk, ts[i], round(abs(spds[i] - spds[ps]) / dt, 1)))
            ps = i

check("X-02", len(alt_bad) == 0, f"0 webcast altitude jumps >9.5 km/s across all {len(flights)} flights (found {len(alt_bad)}: {alt_bad[:3]})")
check("X-02", len(spd_bad) == 0, f"0 webcast speed anomalies across all {len(flights)} flights (found {len(spd_bad)}: {spd_bad[:3]})")

lox = json.load(open(os.path.join(SITE, "data", "rl-20261223-lox-d-and-loaded.json"), encoding="utf-8"))
ltr = lox["vehicles"]["rocket"]
i30 = ltr["t"].index(30)
i253 = ltr["t"].index(253)
check("X-02", ltr["alt_km"][i30] is None and ltr["speed_kmh"][i30] is None, f"LOX at T+0:30 has alt=None, spd=None (not 1,241 km/h)")
check("X-02", ltr["alt_km"][i253] is None, f"LOX at T+253 has 75 km spike rejected")

for fid in ("f9-20250314-crew-10", "rl-20261223-lox-d-and-loaded", "rl-20250628-symphony-in-the-stars", "bo_newglenn_ng2", "f9-20260617-bluebird-8-10", "f9-20261122-nrol-136"):
    hdr = open(os.path.join(SITE, "flights", fid, "telemetry.csv"), encoding="utf-8").readline().strip()
    check("INV", hdr.endswith(",video_t_s"), f"{fid} CSV ends with video_t_s")

# --- X-04 static ---
for fid in ("ss14", "ss15", "ss16"):
    ht = open(os.path.join(SITE, "flights", fid, "index.html"), encoding="utf-8").read()
    check("X-04", "<td>Flight Outcome (Payload orbit)</td>" in ht and "<td>Flight Outcome (Achieved Orbit)</td>" not in ht,
          f"{fid} report page uses 'Payload orbit'")

# --- Home pitch note ---
hc = open(os.path.join(SITE, "home_compare.js"), encoding="utf-8").read()
check("PITCH", "assumed launch heading" in hc and "\u2014" not in hc and "\u2013" not in hc, "home_compare.js has heading-assumed note without em/en dashes")

# --- NROL rename static ---
api = json.load(open(os.path.join(SITE, "api", "flights.json"), encoding="utf-8"))
api_ids = {f["id"] for f in api["flights"]}
idx_names = {f["name"] for f in flights}
check("NROL", "f9-20261122-nrol-136" in idx_names and "nrol" not in idx_names, "index.json has f9-20261122-nrol-136 and not nrol")
check("NROL", "f9-20261122-nrol-136" in api_ids and "nrol" not in api_ids, "api/flights.json has f9-20261122-nrol-136 and not nrol")
check("NROL", os.path.exists(os.path.join(SITE, "flights", "f9-20261122-nrol-136", "index.html")), "new report page exists")
check("NROL", os.path.exists(os.path.join(SITE, "_redirects")) and "/flights/nrol/" in open(os.path.join(SITE, "_redirects")).read(), "_redirects has /flights/nrol/ rule")
check("NROL", "/flights/f9-20261122-nrol-136/" in open(os.path.join(SITE, "flights", "nrol", "index.html")).read(), "flights/nrol/index.html redirect stub points to new slug")
sm = open(os.path.join(SITE, "sitemap.xml"), encoding="utf-8").read()
check("NROL", "/flights/f9-20261122-nrol-136/" in sm and "/flights/nrol/" not in sm, "sitemap.xml updated to new slug")

# --- W-16, W-08, W-11 static ---
check("W-16", ends["ss16"].get("booster_ending", {}).get("t") == 392 and ends["ss16"]["booster_ending"]["label"] == "BOOSTER CAUGHT",
      "ss16 endings.json has BOOSTER CAUGHT at T+6:32 (392 s)")
cat_html = open(os.path.join(SITE, "flights", "index.html"), encoding="utf-8").read()
for fid, exp in (("h3f2", "Peak 729.0 km"), ("h3f6", "Peak 642.0 km"), ("h3f5", "Peak 450.0 km")):
    m = re.search(r'<article[^>]*data-id="' + fid + r'"[^>]*>(?:(?!</article>).)*?</article>', cat_html, re.S)
    check("W-08", bool(m and exp in m.group(0)), f"{fid} catalog card shows {exp}")
check("W-11", "['PARTIAL REPLAY'" in open(os.path.join(SITE, "hud.js"), encoding="utf-8").read(), "PARTIAL REPLAY entry in hud.js GLOSSARY")

# --- Browser checks + screenshot proofs ---
class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *a, **kw):
        super().__init__(*a, directory=SITE, **kw)
    def log_message(self, *a):
        pass

sock = socket.socket()
sock.bind(("127.0.0.1", 0))
port = sock.getsockname()[1]
sock.close()
httpd = socketserver.TCPServer(("127.0.0.1", port), QuietHandler)
th = threading.Thread(target=httpd.serve_forever, daemon=True)
th.start()

from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    browser = p.chromium.launch(executable_path="/usr/bin/google-chrome", headless=True, args=["--use-gl=angle", "--use-angle=swiftshader", "--enable-webgl", "--ignore-gpu-blocklist", "--no-sandbox"])

    def open_pg(path):
        ctx = browser.new_context(viewport={"width": 1280, "height": 800})
        pg = ctx.new_page()
        errs = []
        pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.goto(f"http://127.0.0.1:{port}{path}", wait_until="domcontentloaded", timeout=30000)
        pg.wait_for_function("() => window.__fr && window.__fr.state && window.__fr.state().ready", timeout=20000)
        pg.wait_for_timeout(1200)
        return ctx, pg, errs

    # 1. X-01: Starship Flight 1 at T+2:30 (t=150) must be stacked (stagingT Infinity, both first and upper visible)
    ctx, pg, errs = open_pg("/?flight=ss1&t=150&autoplay=0&warm=0")
    st = pg.evaluate("""() => {
      const fr = window.__fr;
      const st = fr.state();
      const g = fr.globe;
      const rig = g && g.simRig;
      const F = g && g.F;
      return {
        name: st.flight,
        stagingT: F ? (isFinite(F.stagingT) ? F.stagingT : 'Infinity') : null,
        firstVis: !!(rig && rig.first && rig.first.group && rig.first.group.visible),
        upperVis: !!(rig && rig.upper && rig.upper.group && rig.upper.group.visible),
        t: st.t,
      };
    }""")
    shot1 = os.path.join(SHOT_DIR, "proof_ss1_t150.png")
    pg.screenshot(path=shot1)
    check("X-01-BR", st["stagingT"] == "Infinity" and st["firstVis"] and st["upperVis"] and not errs,
          f"ss1 at T+2:30 stacked: {st}, errs={errs}")
    ctx.close()

    # 2. X-03: STS-1 at T+11:16 (t=676) reads OMS-1, PLANNED
    ctx, pg, errs = open_pg("/?flight=sts-1&t=676&autoplay=0&warm=0")
    cap = pg.locator("#cap-now").inner_text().strip()
    shot2 = os.path.join(SHOT_DIR, "proof_sts1_t676.png")
    pg.screenshot(path=shot2)
    check("X-03-BR", cap == "OMS-1, PLANNED" and not errs, f"STS-1 at T+11:16 caption is '{cap}', errs={errs}")
    ctx.close()

    # 3. NROL alias (?flight=nrol -> f9-20261122-nrol-136, no unknown-flight banner)
    ctx, pg, errs = open_pg("/?flight=nrol&autoplay=0&warm=0")
    nrol_res = pg.evaluate("""() => ({
      name: window.__fr.state().flight,
      hasUnknown: !!document.getElementById('unknown-flight-banner')
    })""")
    check("NROL-BR", nrol_res["name"] == "f9-20261122-nrol-136" and not nrol_res["hasUnknown"] and not errs,
          f"?flight=nrol resolved to {nrol_res}, errs={errs}")
    ctx.close()

    # 4. W-16: ss5 at T+405 (5s before BOOSTER CAUGHT at 410) follows booster
    ctx, pg, errs = open_pg("/?flight=ss5&t=405&autoplay=0&warm=0")
    ss5_res = pg.evaluate("""() => {
      const st = window.__fr.state();
      return { name: st.flight, active: st.active, cap: (document.getElementById('cap-now')||{}).textContent };
    }""")
    check("W-16-BR", ss5_res["active"] == "booster" and not errs, f"ss5 at T+405 follows booster: {ss5_res}, errs={errs}")
    ctx.close()

    # 5. Home pitch heading-assumed note
    ctx, pg, errs = open_pg("/?autoplay=0&warm=0")
    pitch_txt = pg.locator("#hc-home").inner_text()
    check("PITCH-BR", "See where the rocket actually went." in pitch_txt and "assumed launch heading" in pitch_txt and not errs,
          "Home pitch displays 'See where the rocket actually went.' + 'assumed launch heading'")
    ctx.close()

    browser.close()

httpd.shutdown()
print(f"\nSUMMARY: {passed} passed, {len(failed)} failed")
if failed:
    for f in failed:
        print("  FAILED:", f)
    sys.exit(1)
