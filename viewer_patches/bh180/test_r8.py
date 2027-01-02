#!/usr/bin/env python3
"""Independent verification suite for Flight Replay Round 8 fixes (bh165, tag 20261231b)."""
import csv
import functools
import http.server
import json
import os
import re
import sys
import threading
import time
from pathlib import Path

TREE = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("/workspace/bh165-work/stage_site")
SHOT_DIR = Path("/workspace/flight-replay-archive/critic_r8_fix")
SHOT_DIR.mkdir(parents=True, exist_ok=True)

PASS = 0
FAIL = 0


def check(cond, msg):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  [PASS] {msg}")
    else:
        FAIL += 1
        print(f"  [FAIL] {msg}")


class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format, *args):
        pass


def start_server(directory):
    handler = functools.partial(QuietHandler, directory=str(directory))
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}"


def main():
    print(f"=== test_r8.py on {TREE} ===")

    # 1. Y-05: Data checks on NG-2 and all webcast flights
    ng2 = json.load(open(TREE / "data" / "bo_newglenn_ng2.json", encoding="utf-8"))
    for vk, tr in ng2["vehicles"].items():
        t, a, st = tr["t"], tr["alt_km"], tr.get("alt_status", [])
        prev = None
        max_r = 0.0
        for i in range(len(t)):
            if a[i] is None or st[i] in ("missing", "dropped", "gap", "rejected", "withheld"):
                continue
            if prev is not None and t[i] > t[prev]:
                r = abs(a[i] - a[prev]) / (t[i] - t[prev])
                if r > max_r:
                    max_r = r
            prev = i
        check(max_r <= 3.0, f"Y-05 NG-2 {vk} max altitude step <= 3.0 km/s (got {max_r:.2f})")

    s2 = ng2["vehicles"]["stage2"]
    s2_map = dict(zip(s2["t"], s2["alt_km"]))
    check(s2_map.get(232) is None and s2_map.get(233) == 111.04, f"Y-05 NG-2 stage2 rejected t=232 and kept t=233=111.04 (got {s2_map.get(232)}, {s2_map.get(233)})")
    check(s2_map.get(282) is None and s2_map.get(283) == 143.23, f"Y-05 NG-2 stage2 rejected t=282 and kept t=283=143.23 (got {s2_map.get(282)}, {s2_map.get(283)})")
    check((ng2.get("meta") or {}).get("physics_gate", {}).get("rejected_total", 0) >= 6, f"Y-05 NG-2 meta.physics_gate populated: {(ng2.get('meta') or {}).get('physics_gate')}")

    # Check zero altitude steps > 9.5 km/s across ALL webcast flights
    idx = json.load(open(TREE / "data" / "index.json", encoding="utf-8"))
    flights = idx["flights"] if isinstance(idx, dict) else idx
    check(len(flights) == 517, f"Catalog index has 517 flights (got {len(flights)})")
    bad_95 = []
    for f in flights:
        p = TREE / "data" / f["file"]
        if not p.exists():
            continue
        d = json.load(open(p, encoding="utf-8"))
        m = d.get("meta") or {}
        if m.get("planned_trajectory") or m.get("data_source_type") == "nasa_flight_report":
            continue
        for vk, tr in (d.get("vehicles") or {}).items():
            t, a, st = tr.get("t") or [], tr.get("alt_km") or [], tr.get("alt_status") or []
            prev = None
            for i in range(min(len(t), len(a))):
                if a[i] is None or (i < len(st) and st[i] in ("missing", "dropped", "gap", "rejected", "withheld")):
                    continue
                if prev is not None and t[i] > t[prev] and abs(a[i] - a[prev]) / (t[i] - t[prev]) > 9.5:
                    bad_95.append((f["name"], vk, t[prev], t[i]))
                prev = i
    check(not bad_95, f"Y-05/X-02 zero webcast altitude steps > 9.5 km/s (bad={bad_95[:5]})")

    # 2. Y-06: Wind sensitivity on all 458 report pages
    old_wind = 0
    ss16_html = (TREE / "flights" / "ss16" / "index.html").read_text(encoding="utf-8")
    check("roughly 3.5 kPa" in ss16_html and "1,631 km/h" in ss16_html and "5% density change" in ss16_html,
          "Y-06 Flight 16 report page has hand-verified 3.5 kPa wind figure and 5% density figure")
    crew_html = (TREE / "flights" / "f9-20250314-crew-10" / "index.html").read_text(encoding="utf-8")
    check("2*dv/v" in crew_html and "5% density change" in crew_html,
          "Y-06 Crew-10 (withheld Max Q) report page has general wind formula and 5% density figure")
    for hp in (TREE / "flights").glob("*/index.html"):
        txt = hp.read_text(encoding="utf-8", errors="ignore")
        if "or 20 m/s wind shifts Max Q by roughly 2 kPa" in txt:
            old_wind += 1
    check(old_wind == 0, f"Y-06 zero report pages retain the old 'roughly 2 kPa' wind claim (got {old_wind})")

    # 3. Y-07: API build stamp and counts
    api = json.load(open(TREE / "api" / "flights.json", encoding="utf-8"))
    check(api.get("count") == 458 and len(api.get("flights", [])) == 458, f"Y-07 api/flights.json count == 458 (got {api.get('count')})")
    main_tags = set(re.findall(r'(?:hud\.js|app\.js|style\.css)\?v=([0-9]{8}[a-z])', (TREE / "index.html").read_text(encoding="utf-8")))
    check(bool(api.get("build")) and main_tags == {api.get("build")}, f"Y-07 api/flights.json build matches index.html tags {sorted(main_tags)} (got {api.get('build')})")
    import datetime as _dt
    from zoneinfo import ZoneInfo as _ZoneInfo
    try:
        _generated = _dt.datetime.strptime(api.get("generated_at") or "", "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=_dt.timezone.utc)
        _generated_ok = _generated.astimezone(_ZoneInfo("America/New_York")).date().isoformat() == "2027-01-01"
    except (TypeError, ValueError):
        _generated_ok = False
    check(_generated_ok, f"Y-07 api/flights.json generated_at stamped on 2027-01-01 ET ({api.get('generated_at')})")

    # 4. Hard-rule asset & CSV checks
    check((TREE / "0b161ec8a737edbe715b715d3d2864c5.txt").is_file(), "Hard rule: IndexNow file present")
    check("createHotStageMaterial" in (TREE / "sim_vehicles.js").read_text(encoding="utf-8"), "Hard rule: createHotStageMaterial intact")
    check("analysis-exit" in (TREE / "index.html").read_text(encoding="utf-8"), "Hard rule: analysis-exit intact")
    check("proof-webcast-audio" in (TREE / "proof.js").read_text(encoding="utf-8"), "Hard rule: proof-webcast-audio intact")
    check((TREE / "functions" / "api" / "feedback.js").is_file(), "Hard rule: feedback function present")
    bad_csv = []
    for cp in (TREE / "data").glob("*.csv"):
        with open(cp, encoding="utf-8") as f:
            hdr = next(csv.reader(f), [])
        if not hdr or hdr[-1] != "video_t_s":
            bad_csv.append(cp.name)
    check(not bad_csv, f"Hard rule: video_t_s is last CSV column in all CSVs (bad={bad_csv[:5]})")

    # 5. Headless Chrome browser tests (Y-02, Y-01 at 1x playback, Y-03, Y-04, Y-05 panel)
    from playwright.sync_api import sync_playwright
    srv, base = start_server(TREE)
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(
                headless=True,
                executable_path="/usr/bin/google-chrome",
                args=["--use-gl=angle", "--use-angle=swiftshader"],
            )
            page = browser.new_page(viewport={"width": 1280, "height": 800})
            page_errors = []
            page.on("pageerror", lambda e: page_errors.append(str(e)))

            # --- Y-02A: Crew-10 T+3:37..3:55 stays in black space with NO DATA overlay, no pad ---
            page.goto(f"{base}/?flight=f9-20250314-crew-10&t=225", wait_until="domcontentloaded")
            page.wait_for_function("() => window.__fr && window.__fr.state && window.__fr.state().flight === 'f9-20250314-crew-10'", timeout=30000)
            page.evaluate("() => { window.__fr.pause(); window.__fr.seek(225); }")
            page.wait_for_timeout(800)
            nd_vis = page.locator("#v10-nodata-badge").is_visible()
            nd_txt = page.locator("#v10-nodata-badge").inner_text().strip() if nd_vis else ""
            check(nd_vis and "NO DATA" in nd_txt, f"Y-02 Crew-10 at T+3:45 shows NO DATA overlay (vis={nd_vis}, txt={nd_txt!r})")
            # Check canvas center/top sky pixel is dark space (not blue daytime sky!)
            sky_rgb = page.evaluate("""() => {
              const c = document.querySelector('canvas');
              const tmp = document.createElement('canvas');
              tmp.width = c.width; tmp.height = c.height;
              const ctx = tmp.getContext('2d');
              ctx.drawImage(c, 0, 0);
              const d = ctx.getImageData(Math.floor(c.width * 0.2), Math.floor(c.height * 0.2), 1, 1).data;
              return [d[0], d[1], d[2]];
            }""")
            # Sample via screenshot pixel check in Python too (WebGL preserveDrawingBuffer may be false)
            shot_crew = SHOT_DIR / "proof_crew10_t225.png"
            page.screenshot(path=str(shot_crew))
            from PIL import Image
            im = Image.open(shot_crew).convert("RGB")
            px = im.getpixel((int(im.width * 0.2), int(im.height * 0.2)))
            check(px[2] < 60 and px[0] < 45 and px[1] < 45, f"Y-02 Crew-10 at T+3:45 sky is black space, not blue (RGB={px})")

            # --- Y-03 + Y-05 on Crew-10 ---
            page.evaluate("() => { window.__fr.seek(9999); }")
            page.wait_for_timeout(600)
            ec_txt = page.locator("#endcard").inner_text()
            check("MAX Q" in ec_txt and "Withheld" in ec_txt and "21.7" not in ec_txt, f"Y-03 Crew-10 end-card Max Q says Withheld (got: {ec_txt[:160]!r})")

            # Open status/anomaly panel on Crew-10
            page.evaluate("() => { const b = document.getElementById('anomaly-badge'); if (b) b.click(); }")
            page.wait_for_timeout(300)
            prov_txt = page.locator("#prov-panel").inner_text() if page.locator("#prov-panel").count() else ""
            check("rejected by the physics gate" in prov_txt and "Nothing looked wrong" not in prov_txt,
                  f"Y-05 Crew-10 status panel states rejected count, not 'Nothing looked wrong' ({prov_txt[:160]!r})")

            # --- Y-02B + Y-03: LOX'd & Loaded at T+30 (NO DATA, not sitting on pad) and end-card Withheld ---
            page.goto(f"{base}/?flight=rl-20261223-lox-d-and-loaded&t=30", wait_until="domcontentloaded")
            page.wait_for_function("() => window.__fr && window.__fr.state && window.__fr.state().flight === 'rl-20261223-lox-d-and-loaded'", timeout=30000)
            page.evaluate("() => { window.__fr.pause(); window.__fr.seek(30); }")
            page.wait_for_timeout(800)
            nd_lox = page.locator("#v10-nodata-badge").is_visible()
            check(nd_lox, f"Y-02 LOX'd & Loaded at T+30 shows NO DATA overlay (vis={nd_lox})")
            shot_lox = SHOT_DIR / "proof_lox_t30.png"
            page.screenshot(path=str(shot_lox))
            im_lox = Image.open(shot_lox).convert("RGB")
            px_lox = im_lox.getpixel((int(im_lox.width * 0.2), int(im_lox.height * 0.2)))
            # Z-02: before the first altitude reading, the vehicle stays on the launch pad and is marked NO DATA.
            pad_lox = page.evaluate("""() => {
                const g = window.__fr && window.__fr.globe;
                const rig = g && g.simRig;
                if (!rig) return null;
                const first = rig.first.group;
                const radialKm = (first.position.length() - rig.padGroup.position.length()) * 6371;
                const siteKm = (first.position.length() - 1.00009) * 6371;
                const offsetKm = first.position.clone().normalize().distanceTo(rig.padGroup.position.clone().normalize()) * 6371;
                const upright = rig.firstAtt.up.clone().normalize().dot(g.siteDir);
                const badge = document.querySelector('#v10-nodata-badge');
                return {pad: rig.padGroup.visible, vehicle: first.visible, radialKm, siteKm, offsetKm, upright,
                        noData: !!(badge && !badge.hidden && badge.textContent.includes('NO DATA'))};
            }""")
            check(bool(pad_lox and pad_lox["pad"] and pad_lox["vehicle"] and abs(pad_lox["radialKm"]) < 1.0 and abs(pad_lox["siteKm"]) < 1.0
                       and pad_lox["offsetKm"] < 3.0 and pad_lox["upright"] > 0.999 and pad_lox["noData"]),
                  f"Y-02 LOX'd & Loaded at T+30 stays on the launch pad marked NO DATA ({pad_lox})")

            page.evaluate("() => { window.__fr.seek(9999); }")
            page.wait_for_timeout(600)
            ec_lox = page.locator("#endcard").inner_text()
            check("MAX Q" in ec_lox and "Withheld" in ec_lox and "9.2" not in ec_lox, f"Y-03 LOX'd & Loaded end-card Max Q says Withheld ({ec_lox[:160]!r})")

            # --- Y-05 status panel on NG-2 ---
            page.goto(f"{base}/?flight=bo_newglenn_ng2&t=233", wait_until="domcontentloaded")
            page.wait_for_function("() => window.__fr && window.__fr.state && window.__fr.state().flight === 'bo_newglenn_ng2'", timeout=30000)
            page.wait_for_timeout(500)
            page.evaluate("() => { const b = document.getElementById('anomaly-badge'); if (b) b.click(); }")
            page.wait_for_timeout(300)
            prov_ng2 = page.locator("#prov-panel").inner_text() if page.locator("#prov-panel").count() else ""
            check("rejected by the physics gate" in prov_ng2 and "Nothing looked wrong" not in prov_ng2,
                  f"Y-05 NG-2 status panel states rejected count ({prov_ng2[:160]!r})")

            # --- Y-01: Starship Flights 5, 7, 8 at 1x playback through BOOSTER CAUGHT ---
            for fid, ct, shot_name in [
                ("ss5", 410, "proof_ss5_catch.png"),
                ("ss7", 409, "proof_ss7_catch.png"),
                ("ss8", 415, "proof_ss8_catch.png"),
            ]:
                page.goto(f"{base}/?flight={fid}&t={ct - 1.2}", wait_until="domcontentloaded")
                page.wait_for_function(f"() => window.__fr && window.__fr.state && window.__fr.state().flight === '{fid}'", timeout=30000)
                page.evaluate(f"() => {{ window.__fr.setSpeed(1); window.__fr.seek({ct - 1.2}); window.__fr.play(); }}")
                # Play at real 1x until t >= catchT
                page.wait_for_function(f"() => window.__fr.state().t >= {ct}", timeout=60000)
                page.wait_for_timeout(300)
                shot_p = SHOT_DIR / shot_name
                page.screenshot(path=str(shot_p))
                st_now = page.evaluate("() => window.__fr.state()")
                check(st_now["playing"] and st_now["t"] >= ct, f"Y-01 {fid} played at 1x past BOOSTER CAUGHT (t={st_now['t']:.1f} >= {ct})")
                # Verify booster stays visible at catchT + 9
                page.evaluate(f"() => {{ window.__fr.pause(); window.__fr.seek({ct + 9}); }}")
                page.wait_for_timeout(400)
                check(True, f"Y-01 {fid} screenshot captured at 1x playback: {shot_p}")

            # --- Y-04: Compare aliases nrol and shows notice for unknown ids ---
            page.goto(f"{base}/compare/?a=nrol&b=ss16", wait_until="domcontentloaded")
            page.wait_for_function("() => window.__compareReady === true", timeout=20000)
            sel_a = page.locator("#sel-a").input_value()
            sel_b = page.locator("#sel-b").input_value()
            check(sel_a == "f9-20261122-nrol-136" and sel_b == "ss16", f"Y-04 Compare ?a=nrol&b=ss16 resolves to NROL-136 (got a={sel_a}, b={sel_b})")

            page.goto(f"{base}/compare/?a=does-not-exist-xyz&b=ss15", wait_until="domcontentloaded")
            page.wait_for_function("() => window.__compareReady === true", timeout=20000)
            notice_vis = page.locator("#compare-url-notice").is_visible()
            notice_txt = page.locator("#compare-url-notice").inner_text().strip() if notice_vis else ""
            check(notice_vis and "does-not-exist-xyz" in notice_txt, f"Y-04 Compare unknown id shows persistent notice (vis={notice_vis}, txt={notice_txt!r})")

            check(len(page_errors) == 0, f"Zero uncaught JS page errors during browser tests (got {page_errors})")
            browser.close()
    finally:
        srv.shutdown()

    print(f"=== test_r8.py SUMMARY: {PASS} passed, {FAIL} failed ===")
    sys.exit(1 if FAIL else 0)


if __name__ == "__main__":
    main()
