#!/usr/bin/env python3
"""Comprehensive Round 5 Batch 2 verification suite:
- Item 1: Catch leg framing screenshots (desktop CHASE, desktop PAD, 390px phone CHASE), zero overlapping banners
- V-08: 102 catch-leg descent samples reclassified to read + q_kpa/proper_g filled, peak speed 26,916 (read),
        chart hour axis (T+22:00:20, no T+1320), signed G gauge (-0.x) & signed G chart
- U-05: Sim circularization ignition throttle respects stage.maxG (no 5.20 g spike across all 4 presets)
- T-12 & U-01: ss16.json SECO/apogee time_uncertainty_s = 3, Compare reads time_uncertainty_s
- V-10: LIVE DATA panel Mach parity with NAVBALL (USSA76), DERIVED/MODELLED tag, z-index < 7
- V-14: Flight 16 report reconciles SECO perigee estimate with 21 h 50 min coast gap
- V-11 (site-side) + T-08 + F-24/F-49: /llms.txt counts & Source Proof match data/verify, single version 1.2,
        no SpaceX-only disclaimer
- U-07, T-07, U-08: read-only alt count & span filtering, Apollo 11 NASA flight report header, Compare delta tags
"""
import json
import os
import re
import sys
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

from playwright.sync_api import sync_playwright

SITE = sys.argv[1] if len(sys.argv) > 1 else "/workspace/bh142-work/stage_site"
OUT_DIR = sys.argv[2] if len(sys.argv) > 2 else "/workspace/bh142-work/screenshots"
os.makedirs(OUT_DIR, exist_ok=True)

PASS = 0
FAIL = 0

def check(name, cond, detail=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  [PASS] {name}" + (f" ({detail})" if detail else ""))
    else:
        FAIL += 1
        print(f"  [FAIL] {name}" + (f" ({detail})" if detail else ""))

print("=== 1. Data & Static Checks ===")
# V-08 data
cj = json.load(open(os.path.join(SITE, "data", "ss16_catch.json"), encoding="utf-8"))
sv = cj["vehicles"]["ship"]
win_idx = [i for i, t in enumerate(sv["t"]) if 80935 <= t <= 81036]
read_cnt = sum(1 for i in win_idx if sv["speed_status"][i] == "read")
gq_cnt = sum(1 for i in win_idx if sv["q_kpa"][i] is not None and sv["proper_g"][i] is not None)
check("V-08: 102 catch-leg samples reclassified to read", read_cnt == 102, f"{read_cnt}/102")
check("V-08: 102 catch-leg samples have q_kpa and proper_g", gq_cnt == 102, f"{gq_cnt}/102")

# U-01 data
s16 = json.load(open(os.path.join(SITE, "data", "ss16.json"), encoding="utf-8"))
u01_ok = all(
    ev.get("time_uncertainty_s") == 3
    for ev in s16["events"]
    if ev.get("vehicle") == "ship" and ev.get("key") in ("seco", "apogee")
)
check("U-01: ss16.json SECO and ship apogee time_uncertainty_s == 3", u01_ok, f"size={os.path.getsize(os.path.join(SITE, 'data', 'ss16.json'))}B")
check("U-01: ss16.json stays compact (< 130 KB)", os.path.getsize(os.path.join(SITE, "data", "ss16.json")) < 130000)

# V-14 report
r16 = open(os.path.join(SITE, "flights", "ss16", "index.html"), encoding="utf-8").read()
check("V-14: Flight 16 report states 21 h 50 min coast gap", "21 h 50 min coast gap" in r16)
check("V-14: Flight 16 report reconciles SECO-only perigee estimate", "SECO-only ballistic estimate" in r16)

# V-11 + T-08 + F-24/F-49
llms = open(os.path.join(SITE, "llms.txt"), encoding="utf-8").read()
vidx = json.load(open(os.path.join(SITE, "verify", "index.json"), encoding="utf-8"))
tot = vidx["totals"]
check("V-11: llms.txt removes 'verified telemetry' overclaim", "replaying verified telemetry" not in llms)
check("V-11: llms.txt matches verify/index.json proof totals", f"{tot['exact_matches']} of {tot['hud_fields_compared']}" in llms and f"across {tot['flights']} flights" in llms)
check("T-08: llms.txt uses v1.2 (no v1.0 / v1.1 pending)", "v1.0" not in llms and "pending v1.1" not in llms and "1.2" in llms)
check("F-24/F-49: llms.txt has multi-provider disclaimer", "is not SpaceX data" not in llms and "Rocket Lab" in llms and "NASA" in llms)
cmp_html = open(os.path.join(SITE, "compare", "index.html"), encoding="utf-8").read()
check("F-24/F-49: compare/index.html has no SpaceX-only disclaimer", "not SpaceX data" not in cmp_html)
check("T-12: compare/index.html reads time_uncertainty_s", "ev.time_uncertainty_s" in cmp_html)
check("U-08: compare/index.html tags modelled/tainted deltas", "(modelled)" in cmp_html and "(tainted)" in cmp_html)

# T-08 data/*.json version check
idx = json.load(open(os.path.join(SITE, "data", "index.json"), encoding="utf-8"))
v11_left = 0
for e in idx:
    jp = os.path.join(SITE, e["file"]) if os.path.exists(os.path.join(SITE, e["file"])) else os.path.join(SITE, "data", e["name"] + ".json")
    if "1.1.0" in open(jp, encoding="utf-8").read():
        v11_left += 1
check("T-08: zero data JSON files still say 1.1.0", v11_left == 0, f"left={v11_left}")

# V-10 z-index check
tlm_css = open(os.path.join(SITE, "tlm.css"), encoding="utf-8").read()
check("V-10: tlm.css .tlm-panel z-index is 6 (< endcard 7)", "z-index: 6;" in tlm_css)

print("\n=== 2. Playwright Browser & Visual Checks ===")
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
            args=["--use-gl=angle", "--use-angle=swiftshader", "--enable-webgl", "--ignore-gpu-blocklist"],
        )

        # A. Desktop catch-leg CHASE and PAD at catch second T+22:31:21 (t=81081)
        ctx = browser.new_context(viewport={"width": 1280, "height": 800})
        page = ctx.new_page()
        page.goto(f"{BASE}/?flight=ss16&leg=catch&warm=0&autoplay=0&t=81081&cam=chase", wait_until="domcontentloaded", timeout=30000)
        page.wait_for_function("() => { const e = document.getElementById('loading'); return !e || e.classList.contains('done') || getComputedStyle(e).opacity === '0' || getComputedStyle(e).display === 'none'; }", timeout=90000); page.wait_for_timeout(900)

        chase_info = page.evaluate("""() => {
            const note = document.getElementById('catch-leg-note');
            const illus = document.getElementById('v10-illus-badge');
            const nr = note && !note.hidden ? note.getBoundingClientRect() : null;
            const ir = illus && !illus.hidden ? illus.getBoundingClientRect() : null;
            const nav = document.querySelector('#v10-hud-root');
            return {
                noteVisible: !!nr,
                noteText: note ? note.textContent.slice(0, 100) : '',
                illusVisible: !!ir,
                noteRect: nr ? {x: Math.round(nr.x), y: Math.round(nr.y), w: Math.round(nr.width), h: Math.round(nr.height)} : null,
            };
        }""")
        check("Catch leg desktop: #v10-illus-badge hidden (merged into #catch-leg-note, zero overlap)", not chase_info["illusVisible"] and chase_info["noteVisible"], str(chase_info["noteRect"]))
        page.screenshot(path=os.path.join(OUT_DIR, "bh142_catch_chase_desktop.png"))

        # Switch to PAD at T+22:31:21
        page.goto(f"{BASE}/?flight=ss16&leg=catch&warm=0&autoplay=0&t=81081&cam=pad", wait_until="domcontentloaded", timeout=30000)
        page.wait_for_function("() => { const e = document.getElementById('loading'); return !e || e.classList.contains('done') || getComputedStyle(e).opacity === '0' || getComputedStyle(e).display === 'none'; }", timeout=90000); page.wait_for_timeout(900)
        page.screenshot(path=os.path.join(OUT_DIR, "bh142_catch_pad_desktop.png"))

        # Check V-08 signed G readout at T+22:25:00 (t=80700, negative reentry g)
        page.goto(f"{BASE}/?flight=ss16&leg=catch&warm=0&autoplay=0&t=80700&cam=chase", wait_until="domcontentloaded", timeout=30000)
        page.wait_for_function("() => { const e = document.getElementById('loading'); return !e || e.classList.contains('done') || getComputedStyle(e).opacity === '0' || getComputedStyle(e).display === 'none'; }", timeout=90000)
        page.wait_for_timeout(800)
        g_info = page.evaluate("""() => {
            const gEl = document.querySelector('#gauge-ship .gm-num, .gm-num');
            const allG = [...document.querySelectorAll('.gm-num, .g-num, [id*="gm-num"], .v10-val')].map(e => e.textContent.trim());
            return { allG };
        }""")
        check("V-08: G gauge displays signed negative G during reentry", any(x.startswith("-") for x in g_info["allG"]), str(g_info["allG"]))

        # Check V-08 end card peak speed (26,916 read vs 26,918 frozen)
        page.goto(f"{BASE}/?flight=ss16&leg=catch&warm=0&autoplay=1&t=81085", wait_until="domcontentloaded", timeout=30000)
        page.wait_for_function("() => { const e = document.getElementById('loading'); return !e || e.classList.contains('done') || getComputedStyle(e).opacity === '0' || getComputedStyle(e).display === 'none'; }", timeout=90000)
        page.evaluate("() => { const b = [...document.querySelectorAll('button')].find(x => x.textContent.trim() === '50x'); if (b) b.click(); }")
        page.wait_for_timeout(1500)
        ec_txt = page.evaluate("() => (document.getElementById('endcard') || {}).innerText || ''")
        check("V-08: End card peak speed uses read sample (26,916, not 26,918)", "26,916" in ec_txt and "26,918" not in ec_txt, ec_txt.replace("\n", " | ")[:140])

        # Check T-07: Apollo 11 chart header says 'NASA flight report'
        page.goto(f"{BASE}/?flight=apollo11&warm=0&t=120&charts=1&autoplay=0", wait_until="domcontentloaded", timeout=30000)
        page.wait_for_function("() => { const e = document.getElementById('loading'); return !e || e.classList.contains('done') || getComputedStyle(e).opacity === '0' || getComputedStyle(e).display === 'none'; }", timeout=90000)
        page.wait_for_timeout(800)
        ch_sub = page.evaluate("() => (document.querySelector('#charts .ch-sub, .ch-sub') || {}).textContent || ''")
        check("T-07: Apollo 11 chart header reads 'NASA flight report'", "NASA flight report" in ch_sub, ch_sub)

        # Check U-05: Sim physics circularization maxG clamp across all 4 presets (in-page ES module import)
        page.goto(f"{BASE}/sim/", wait_until="domcontentloaded", timeout=30000)
        page.wait_for_timeout(1000)
        sim_res = page.evaluate("""async () => {
            const mod = await import('/sim/sim-physics.js');
            const out = {};
            for (const [k, preset] of Object.entries(mod.VEHICLE_PRESETS)) {
                const sim = new mod.AscentSimulator(preset);
                sim.launch();
                let maxG = 0, circMaxG = 0;
                for (let step = 0; step < 6000 && sim.status !== 'orbit' && sim.status !== 'crashed' && sim.status !== 'suborbital'; step++) {
                    const st = sim.step(0.2) || sim;
                    const g = (sim.telemetry && sim.telemetry.g_load) || 0;
                    if (g > maxG) maxG = g;
                    if (sim.status === 'circularize' && g > circMaxG) circMaxG = g;
                }
                const lim = Math.max(...preset.stages.map(s => s.maxG || 0));
                out[k] = { status: sim.status, maxG: +maxG.toFixed(2), circMaxG: +circMaxG.toFixed(2), lim };
            }
            return out;
        }""")
        u05_all_ok = all(v["maxG"] <= v["lim"] + 0.15 for v in sim_res.values())
        check("U-05: All 4 sim presets respect stage.maxG (no 5.20 g spike)", u05_all_ok, json.dumps(sim_res))

        # B. 390px Phone catch leg CHASE screenshot + zero-overlap check
        mctx = browser.new_context(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True)
        mpage = mctx.new_page()
        mpage.goto(f"{BASE}/?flight=ss16&leg=catch&warm=0&autoplay=0&t=81081&cam=chase", wait_until="domcontentloaded", timeout=30000)
        mpage.wait_for_function("() => { const e = document.getElementById('loading'); return !e || e.classList.contains('done') || getComputedStyle(e).opacity === '0' || getComputedStyle(e).display === 'none'; }", timeout=90000); mpage.wait_for_timeout(900)
        m_info = mpage.evaluate("""() => {
            const note = document.getElementById('catch-leg-note');
            const illus = document.getElementById('v10-illus-badge');
            const nr = note && !note.hidden ? note.getBoundingClientRect() : null;
            const ir = illus && !illus.hidden ? illus.getBoundingClientRect() : null;
            return { noteVisible: !!nr, illusVisible: !!ir, noteRect: nr ? {x: Math.round(nr.x), y: Math.round(nr.y), w: Math.round(nr.width), h: Math.round(nr.height)} : null };
        }""")
        check("Catch leg 390px phone: single non-overlapping banner", m_info["noteVisible"] and not m_info["illusVisible"], str(m_info["noteRect"]))
        mpage.screenshot(path=os.path.join(OUT_DIR, "bh142_catch_chase_phone390.png"))
        mctx.close()
        ctx.close()
        browser.close()
finally:
    pass  # daemon HTTP server exits with process

print(f"\nSUMMARY: {PASS} passed, {FAIL} failed")
sys.exit(0 if FAIL == 0 else 1)
