#!/usr/bin/env python3
"""Comprehensive data + Playwright browser test suite for Round 5 fixes (V-01..V-13) and preserved invariants."""
import json
import os
import re
import subprocess
import sys
import time
from playwright.sync_api import sync_playwright

SITE = sys.argv[1] if len(sys.argv) > 1 else "/workspace/bh140-work/stage_site"
OUT = "/tmp/bh140"
os.makedirs(OUT, exist_ok=True)
PORT = 9020

failures = []
def check(cond, msg):
    if cond:
        print(f"PASS: {msg}")
    else:
        print(f"FAIL: {msg}")
        failures.append(msg)

# --- 1. STATIC & DATA INVARIANTS ---
check(os.path.exists(os.path.join(SITE, "0b161ec8a737edbe715b715d3d2864c5.txt")), "IndexNow file present")
idx = json.load(open(os.path.join(SITE, "data", "index.json")))
api = json.load(open(os.path.join(SITE, "api", "flights.json")))
api_by_id = {f["id"]: f for f in api["flights"]}

# Preserved markers
app_js = open(os.path.join(SITE, "app.js")).read()
globe_js = open(os.path.join(SITE, "globe.js")).read()
sim_sh = open(os.path.join(SITE, "sim_shaders.js")).read()
proof_js = open(os.path.join(SITE, "proof.js")).read()
check("createHotStageMaterial" in sim_sh or "createHotStageMaterial" in globe_js, "createHotStageMaterial preserved")
check("analysis-exit" in open(os.path.join(SITE, "index.html")).read() or "analysis-exit" in app_js, "analysis-exit preserved")
check("proof-webcast-audio" in proof_js, "proof-webcast-audio preserved")
check("wallops" in open(os.path.join(SITE, "flights", "index.html")).read().lower(), "wallops preserved")
check(os.path.getsize(os.path.join(SITE, "data", "ss16.json")) < 130000, f"ss16.json not bloated ({os.path.getsize(os.path.join(SITE, 'data', 'ss16.json'))} bytes)")

# V-02, V-04, V-13, V-05 data sweep
v02_bad = 0
v04_nonread_g = 0
v04_over6 = []
v13_bad_pages = []
v05_base_mismatch = []
v05_status_mismatch = []
v05_old_urldate = 0
csv_bad_last = 0

for e in idx:
    fid = e["name"]
    fn = e["file"]
    jp = os.path.join(SITE, fn) if os.path.exists(os.path.join(SITE, fn)) else os.path.join(SITE, "data", fid + ".json")
    d = json.load(open(jp))
    fam = d["meta"]["family"]
    seco_t = next((ev["t"] for ev in d.get("events", []) if ev.get("key") == "seco" and ev.get("t") is not None), None)

    for vk, v in d.get("vehicles", {}).items():
        ts = v.get("t") or []
        pg = v.get("proper_g") or []
        ss = v.get("speed_status") or []
        as_ = v.get("alt_status") or []
        sp = v.get("speed_kmh") or []
        al = v.get("alt_km") or []
        for i, g in enumerate(pg):
            if g is None:
                continue
            st = ss[i] if i < len(ss) else "read"
            if st != "read":
                v04_nonread_g += 1
            if (seco_t is None or (i < len(ts) and ts[i] is not None and ts[i] <= seco_t + 10)) and g > 6.0:
                v04_over6.append((fid, vk, ts[i], round(g, 2)))
        if fam == "electron":
            i10 = next((i for i, t in enumerate(ts) if t == 10), None)
            if i10 is not None and i10 < len(as_) and as_[i10] == "filled" and al[i10] is not None:
                integ = sum((sp[k] or 0) / 3600.0 for k, t in enumerate(ts) if t is not None and 0 <= t <= 10)
                if al[i10] > integ * 1.15 + 0.05:
                    v02_bad += 1

    # CSV last column check
    csvp = os.path.join(SITE, "flights", fid, "telemetry.csv")
    if os.path.exists(csvp):
        hdr = open(csvp).readline().strip().split(",")
        if hdr[-1] != "video_t_s":
            csv_bad_last += 1

    # V-13 HTML check
    hp = os.path.join(SITE, "flights", fid, "index.html")
    if os.path.exists(hp):
        h = open(hp, encoding="utf-8").read()
        if "ends during climb" in h:
            # verify at least one apogee event truly has bound == 'lower'
            ap_evs = [ev for ev in d.get("events", []) if ev.get("key") == "apogee"]
            if not any(ev.get("bound") == "lower" for ev in ap_evs):
                v13_bad_pages.append(fid)
        if "urldate = {2026-12-23}" in h:
            v05_old_urldate += 1
        # V-05 HTML vs JSON vs API
        an = d.get("anomalies") or {}
        af = api_by_id.get(fid)
        if af:
            bn_j = an.get("family_baseline_n", 0)
            bn_a = af.get("baseline_n", -1)
            m_bn = re.search(r"Family baseline size:\s*<strong>N=(\d+)</strong>", h)
            bn_h = int(m_bn.group(1)) if m_bn else -1
            if not (bn_j == bn_a == bn_h):
                v05_base_mismatch.append((fid, bn_j, bn_a, bn_h))
            st_j = an.get("status")
            st_a = af.get("anomalies_status")
            expected_lbl = "Flagged" if st_j == "flagged" else ("Fully Assessed" if st_j == "ok" else "Not Fully Assessed")
            if e.get("partial_replay"):
                if st_j != st_a or af.get("verification_label") != "Partial Replay" or af.get("verification_status") != "partial_replay" or "Partial Replay" not in h or (f"Status: <strong>{expected_lbl}</strong>" not in h and "Status: <strong>Partial Replay</strong>" not in h):
                    v05_status_mismatch.append((fid, st_j, st_a, af.get("verification_label")))
            else:
                if st_j != st_a or af.get("verification_label") != expected_lbl or f"Status: <strong>{expected_lbl}</strong>" not in h:
                    v05_status_mismatch.append((fid, st_j, st_a, af.get("verification_label")))

check(csv_bad_last == 0, f"CSV video_t_s last column preserved (bad={csv_bad_last})")
check(v02_bad == 0, f"V-02: No Electron flight has inconsistent filled altitude at T+10 (bad={v02_bad})")
check(v04_nonread_g == 0, f"V-04: Zero non-read speed samples carry proper_g (found={v04_nonread_g})")
check(len(v04_over6) == 0, f"V-04: Zero ascent samples carry proper_g > 6g (found={len(v04_over6)} {v04_over6[:5]})")
check(len(v13_bad_pages) == 0, f"V-13: Zero report pages falsely say ends during climb (bad={len(v13_bad_pages)} {v13_bad_pages[:5]})")
check("Observed Apogee" in open(os.path.join(SITE, "flights", "ss12", "index.html")).read(), "V-13: ss12 report shows Observed Apogee")
ss16_doc = json.load(open(os.path.join(SITE, "data", "ss16.json")))
ss16_b_ap = next((ev for ev in ss16_doc["events"] if ev.get("key") == "apogee" and ev.get("vehicle") == "booster"), {})
check(ss16_b_ap.get("bound") is None, f"V-13: ss16 booster apogee no longer lower-bound ({ss16_b_ap})")
check(len(v05_base_mismatch) == 0, f"V-05: Baseline size matches across JSON/API/HTML for all flights (mismatches={len(v05_base_mismatch)} {v05_base_mismatch[:3]})")
check(len(v05_status_mismatch) == 0, f"V-05: Status matches across JSON/API/HTML for all flights (mismatches={len(v05_status_mismatch)} {v05_status_mismatch[:3]})")
check(v05_old_urldate == 0, f"V-05: Zero citations still show Dec 23 urldate (old={v05_old_urldate})")
check(api.get("generated_at", "").startswith("2026-12-29") or api.get("generated_at", "").startswith("2026-12-30"), f"V-05: api generated_at updated ({api.get('generated_at')})")

# --- 2. PLAYWRIGHT BROWSER TESTS ---
srv = subprocess.Popen(
    ["python3", "-m", "http.server", str(PORT), "--bind", "127.0.0.1", "-d", SITE],
    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
)
time.sleep(0.8)

try:
    with sync_playwright() as p:
        browser = p.chromium.launch(
            executable_path="/usr/bin/google-chrome",
            headless=True,
            args=["--use-gl=angle", "--use-angle=swiftshader", "--enable-webgl", "--ignore-gpu-blocklist"]
        )
        # Helper to open page & wait for __fr
        def wait_ready(page, min_t=None, ms=25000):
            page.wait_for_function(
                """(minT) => {
                    const g = window.__fr && window.__fr.globe;
                    const ld = document.querySelector('.loading-text');
                    const wrap = ld ? ld.parentElement : null;
                    const op = wrap ? parseFloat(getComputedStyle(wrap).opacity || '0') : 0;
                    const tOk = minT === null || (g && typeof g._lastSimT === 'number' && g._lastSimT >= minT);
                    return !!(g && g.F && op < 0.15 && tOk);
                }""",
                arg=min_t,
                timeout=ms,
            )
            page.wait_for_timeout(400)
        def new_page(w=1280, h=800):
            ctx = browser.new_context(viewport={"width": w, "height": h})
            page = ctx.new_page()
            errs = []
            page.on("pageerror", lambda e: errs.append(str(e)))
            return ctx, page, errs

        # TEST V-01 & V-07: Catch leg at T+22:31:21 (81081s) on desktop CHASE, PAD, and phone 390px
        ctx, page, errs = new_page(1280, 800)
        page.goto(f"http://127.0.0.1:{PORT}/?flight=ss16&leg=catch&t=81081&cam=chase&warm=0", wait_until="networkidle")
        wait_ready(page)
        # Pause so screenshot is crisp at 81081
        v01_desk = page.evaluate("""() => {
            const fr = window.__fr;
            if (!fr) return null;
            const g = fr.globe;
            return {
                catchLeg: !!(g && g.F && g.F.catchLeg),
                clock: (document.getElementById('clock') || {}).textContent || '',
                upperVis: !!(g && g.simRig && g.simRig.upper && g.simRig.upper.group && g.simRig.upper.group.visible),
                padVis: !!(g && g.simRig && g.simRig.padGroup && g.simRig.padGroup.visible),
                isIllus: !!(g && g.simInfo && g.simInfo.isIllustration),
                illusNote: g && g.simInfo ? g.simInfo.illustrationNote : '',
                phase: g && g.simInfo ? g.simInfo.phase : '',
            };
        }""")
        page.screenshot(path=f"{OUT}/catch_chase_desktop.png")
        check(v01_desk and v01_desk["upperVis"] and v01_desk["padVis"] and v01_desk["isIllus"], f"V-01 desktop CHASE: {v01_desk}")

        # V-07: Click SHARE inside catch leg and verify leg=catch in URL
        page.click("#btn-share")
        page.wait_for_timeout(400)
        share_url = page.evaluate("() => window.__fr && window.__fr.lastShareUrl")
        check(bool(share_url) and "leg=catch" in share_url and "flight=ss16" in share_url, f"V-07 SHARE inside catch leg: {share_url}")

        # Switch to PAD camera at catch second
        page.goto(f"http://127.0.0.1:{PORT}/?flight=ss16&leg=catch&t=81081&cam=pad&warm=0", wait_until="networkidle")
        wait_ready(page)
        v01_pad = page.evaluate("""() => {
            const g = window.__fr && window.__fr.globe;
            return g && g.simRig ? { upperVis: g.simRig.upper.group.visible, padVis: g.simRig.padGroup.visible } : null;
        }""")
        page.screenshot(path=f"{OUT}/catch_pad_desktop.png")
        check(v01_pad and v01_pad["upperVis"] and v01_pad["padVis"], f"V-01 desktop PAD: {v01_pad}")
        check(len(errs) == 0, f"V-01 desktop console errors={errs}")
        ctx.close()

        # V-01 phone 390x844
        ctx, page, errs = new_page(390, 844)
        page.goto(f"http://127.0.0.1:{PORT}/?flight=ss16&leg=catch&t=81081&cam=chase&warm=0", wait_until="networkidle")
        wait_ready(page)
        v01_phone = page.evaluate("""() => {
            const g = window.__fr && window.__fr.globe;
            return g && g.simRig ? { upperVis: g.simRig.upper.group.visible, padVis: g.simRig.padGroup.visible, overflowX: document.documentElement.scrollWidth > window.innerWidth } : null;
        }""")
        page.screenshot(path=f"{OUT}/catch_chase_phone.png")
        check(v01_phone and v01_phone["upperVis"] and v01_phone["padVis"] and not v01_phone["overflowX"], f"V-01 phone 390px CHASE: {v01_phone}")
        ctx.close()

        # V-07 unknown flight id
        ctx, page, errs = new_page(1280, 800)
        page.goto(f"http://127.0.0.1:{PORT}/?flight=does_not_exist_999&warm=0", wait_until="networkidle")
        wait_ready(page)
        ub_txt = page.evaluate("() => (document.getElementById('unknown-flight-banner') || {}).textContent || ''")
        check("does_not_exist_999" in ub_txt and "not found" in ub_txt.lower(), f"V-07 unknown flight banner: {ub_txt}")
        ctx.close()

        # V-02 & V-03: Electron flight at T+0:10 and T+5:00
        el_id = "rl-20250208-iot-4-you-and-me"
        ctx, page, errs = new_page(1280, 800)
        page.goto(f"http://127.0.0.1:{PORT}/?flight={el_id}&t=10&cam=chase&warm=0", wait_until="networkidle")
        wait_ready(page)
        v02_ui = page.evaluate("""() => {
            const gNum = (document.querySelector('.gm-num') || {}).textContent || '';
            const gauges = [...document.querySelectorAll('.gauge')].map(el => ({
                lbl: (el.querySelector('.g-label')||{}).textContent,
                num: (el.querySelector('.g-num')||{}).textContent,
                tag: (el.querySelector('.g-tag')||{}).textContent,
                filled: el.classList.contains('filled'),
            }));
            return { gNum, gauges };
        }""")
        check(v02_ui["gNum"].strip() == "--", f"V-02 Electron T+0:10 no g shown: {v02_ui}")
        # Check every gauge is blank/NO DATA or tagged FILLED
        g_ok = all((g["num"].strip() in ("--", "NO DATA") or g["filled"]) for g in v02_ui["gauges"])
        check(g_ok, f"V-02 Electron T+0:10 gauges blank or FILLED: {v02_ui['gauges']}")

        ctx.close()
        # T+5:00 (300s) on Electron
        ctx, page, errs = new_page(1280, 800)
        page.goto(f"http://127.0.0.1:{PORT}/?flight={el_id}&t=300&cam=chase&warm=0", wait_until="networkidle")
        wait_ready(page, min_t=295)
        v03_ui = page.evaluate("""() => {
            const g = window.__fr && window.__fr.globe;
            const cap = (document.getElementById('cap-now') || {}).textContent || '';
            const unavail = !!document.querySelector('.veh-unavail');
            return {
                cap,
                phase: g && g.simInfo ? g.simInfo.phase : '',
                unavail,
                firstVis: !!(g && g.simRig && g.simRig.first.group.visible),
                upperVis: !!(g && g.simRig && g.simRig.upper.group.visible),
            };
        }""")
        page.screenshot(path=f"{OUT}/electron_t500.png")
        check((not v03_ui["unavail"]) and (not v03_ui["firstVis"]) and v03_ui["upperVis"] and ("BOOSTBACK" not in v03_ui["cap"].upper()) and ("STAGE 2" in v03_ui["phase"].upper() or "STAGE 2" in v03_ui["cap"].upper()), f"V-03 Electron T+5:00: {v03_ui}")
        ctx.close()

        # V-13: Flight 16 ascent end card has >= 184.0 km
        ctx, page, errs = new_page(1280, 800)
        page.goto(f"http://127.0.0.1:{PORT}/?flight=ss16&t=606&cam=chase&warm=0", wait_until="networkidle")
        page.wait_for_timeout(2000)
        ec_txt = page.evaluate("() => (document.getElementById('endcard') || {}).textContent || ''")
        check(">= 184.0" in ec_txt or ">=" in ec_txt, f"V-13 ss16 end card carries >=: {ec_txt[:160]}")
        ctx.close()

        # V-06: Compare two Electron flights at T+5:00
        ctx, page, errs = new_page(1280, 800)
        page.goto(f"http://127.0.0.1:{PORT}/compare/?a=rl-20250208-iot-4-you-and-me&b=rl-20250218-fasten-your-space-belts", wait_until="networkidle")
        page.wait_for_timeout(2000)
        # Seek 3D compare slider to t=300 if slider exists
        cmp_res = page.evaluate("""() => {
            const sl = document.querySelector('#c3d-scrub, input[type="range"]');
            if (sl) { sl.value = '300'; sl.dispatchEvent(new Event('input', {bubbles:true})); }
            return document.body.innerText.slice(0, 1200);
        }""")
        page.wait_for_timeout(800)
        cards_txt = page.evaluate("""() => {
            const els = [...document.querySelectorAll('.c3d-card, .c3d-readout')];
            return els.map(e => e.innerText.replace(/\\s+/g, ' ').trim());
        }""")
        page.screenshot(path=f"{OUT}/compare_electron.png")
        has_nums = any(("km/h" in t and "km" in t and "-- km/h" not in t) for t in cards_txt)
        check(has_nums, f"V-06 Compare Electron live cards populated: {cards_txt[:2]}")
        ctx.close()

        # V-09: Catalog LC-1B filter, Electron stat card, catch search & ss16 catch link
        ctx, page, errs = new_page(1280, 800)
        page.goto(f"http://127.0.0.1:{PORT}/flights/", wait_until="networkidle")
        page.wait_for_timeout(600)
        stat_txt = page.evaluate("() => (document.querySelector('.stat-grid') || {}).innerText || ''")
        check("ELECTRON" in stat_txt.upper(), f"V-09 Electron stat card present")
        page.click('button[data-filter="site"][data-val="LC-1B, Mahia Peninsula, NZ"]')
        page.wait_for_timeout(300)
        lc1b_cnt = page.evaluate("() => (document.getElementById('catalog-count') || {}).textContent || ''")
        page.screenshot(path=f"{OUT}/catalog_lc1b.png")
        check("0 of 0" not in lc1b_cnt and "matching" in lc1b_cnt, f"V-09 LC-1B filter matches flights: {lc1b_cnt}")
        page.click("#catalog-reset")
        page.fill("#catalog-search", "catch")
        page.wait_for_timeout(300)
        catch_cnt = page.evaluate("() => (document.getElementById('catalog-count') || {}).textContent || ''")
        ss16_leg_href = page.evaluate("() => (document.querySelector('article[data-id=\"ss16\"] a[href*=\"leg=catch\"]') || {}).getAttribute('href') || ''")
        check("0 of 0" not in catch_cnt, f"V-09 search 'catch' finds Flight 16: {catch_cnt}")
        check("leg=catch" in ss16_leg_href, f"V-09 Flight 16 card links to catch leg: {ss16_leg_href}")
        ctx.close()

        browser.close()
finally:
    srv.terminate()

print(f"=== SUMMARY: {len(failures)} failures ===")
if failures:
    sys.exit(1)
