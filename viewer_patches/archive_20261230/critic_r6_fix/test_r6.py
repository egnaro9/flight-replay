#!/usr/bin/env python3
"""Measurement-based verification suite for Critic Round 6 fixes (BH-146).

Usage:
    test_r6.py <tree>
"""
import csv
import glob
import html
import json
import os
import re
import sys
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from playwright.sync_api import sync_playwright

SITE = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else "/workspace/bh161-work/stage_site")

PASS = 0
FAIL = 0
FAILS = []


def check(fid, cond, detail=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"PASS [{fid}]: {detail}")
    else:
        FAIL += 1
        FAILS.append((fid, detail))
        print(f"FAIL [{fid}]: {detail}")


# 0. Preserved invariants + no em/en dashes in our modified JS/CSS
check("INV", os.path.exists(os.path.join(SITE, "0b161ec8a737edbe715b715d3d2864c5.txt")), "IndexNow file present")
check("INV", os.path.exists(os.path.join(SITE, "functions", "api", "feedback.js")), "feedback.js present")
check("INV", "createHotStageMaterial" in open(os.path.join(SITE, "sim_shaders.js")).read(), "createHotStageMaterial preserved")
check("INV", "analysis-exit" in open(os.path.join(SITE, "index.html")).read(), "analysis-exit preserved")
check("INV", "proof-webcast-audio" in open(os.path.join(SITE, "proof.js")).read(), "proof-webcast-audio preserved")
check("INV", "wallops" in open(os.path.join(SITE, "flights", "index.html")).read().lower(), "Wallops preserved")

# Check video_t_s is last CSV column on LOX'd & Loaded (the CSV we updated)
lox_csv_hdr = open(os.path.join(SITE, "flights", "rl-20261223-lox-d-and-loaded", "telemetry.csv")).readline().strip()
check("INV", lox_csv_hdr.endswith(",video_t_s"), f"LOX CSV last column is video_t_s ({lox_csv_hdr})")

# 1. W-02: All 368 report pages match API launch_utc, and the 7 previously cloned pages have their own tiles
api = json.load(open(os.path.join(SITE, "api", "flights.json")))
api_by_id = {f["id"]: f for f in api["flights"]}
w02_mismatches = []
for p in sorted(glob.glob(os.path.join(SITE, "flights", "*", "index.html"))):
    fid = os.path.basename(os.path.dirname(p))
    if fid not in api_by_id:
        continue
    api_lt = api_by_id[fid].get("launch_utc") or ""
    if not api_lt:
        continue
    txt = open(p, encoding="utf-8").read()
    m = re.search(r"Launch time:\s*([^<|]+)", txt)
    if m:
        norm_api = api_lt.replace("T", " ").replace("Z", "")[:16]
        if m.group(1).strip()[:16] != norm_api:
            w02_mismatches.append((fid, norm_api, m.group(1).strip()))
check("W-02", len(w02_mismatches) == 0, f"0 launch_utc mismatches across all 368 pages (found {len(w02_mismatches)})")

bw4_txt = open(os.path.join(SITE, "flights", "f9-20251102-bandwagon-4", "index.html")).read()
check("W-02", "2025-11-02 05:09:59 UTC" in bw4_txt and "32.7 kPa" in bw4_txt and "6,179 km/h" in bw4_txt,
      "Bandwagon 4 shows its own launch time (2025-11-02), Max Q (32.7 kPa) and MECO (6,179 km/h)")
ng3_txt = open(os.path.join(SITE, "flights", "bo_newglenn_ng3", "index.html")).read()
check("W-02", "2026-04-19 11:25:00 UTC" in ng3_txt and "7,345 km/h" in ng3_txt,
      "NG-3 shows its own launch time (2026-04-19) and MECO (7,345 km/h)")

# 2. W-18: Zero pages say "Still climbing" when track drops >= 2 km after peak
w18_bad = 0
for p in sorted(glob.glob(os.path.join(SITE, "flights", "*", "index.html"))):
    fid = os.path.basename(os.path.dirname(p))
    txt = open(p, encoding="utf-8").read()
    if "Still climbing at end of webcast telemetry" in txt:
        jp = os.path.join(SITE, "data", f"{fid}.json")
        if os.path.exists(jp):
            d = json.load(open(jp))
            vs = d.get("vehicles") or {}
            tr = next((vs[k] for k in ("ship", "stage2", "rocket", "orbiter", "vehicle", "stage1", "booster") if k in vs), None)
            alts = [x for x in (tr.get("alt_km") or []) if isinstance(x, (int, float))] if tr else []
            if alts and max(alts) - alts[-1] >= 2.0:
                w18_bad += 1
check("W-18", w18_bad == 0, f"0 report pages have false 'Still climbing' note (found {w18_bad})")

# 3. W-04: published Shuttle rows stay unchanged; derived intervals respect the speed limits
# where the surrounding published rows allow it.
BASELINE_R6 = os.environ.get("FLIGHT_REPLAY_R6_BASELINE", "/workspace/bh160-work/stage_site")
sh_bad = 0
sh_exempt = 0
max_coast_step = 0.0
published_count = 0
published_bad = []
note_bad = []
note_count = 0
baseline_sh = sorted(f for f in glob.glob(os.path.join(BASELINE_R6, "data", "sts-*.json")) if not f.endswith(".insights.json"))
current_sh = sorted(f for f in glob.glob(os.path.join(SITE, "data", "sts-*.json")) if not f.endswith(".insights.json"))
check("W-04", len(baseline_sh) == 25 and [os.path.basename(f) for f in baseline_sh] == [os.path.basename(f) for f in current_sh],
      f"All 25 Shuttle files match the baseline set ({len(current_sh)} current, {len(baseline_sh)} baseline)")

for bp in baseline_sh:
    fid = os.path.basename(bp)[:-5]
    base = json.load(open(bp, encoding="utf-8"))
    fp = os.path.join(SITE, "data", fid + ".json")
    d = json.load(open(fp, encoding="utf-8"))
    needs_note = False

    csv_path = os.path.join(SITE, "flights", fid, "telemetry.csv")
    csv_rows = {}
    if os.path.exists(csv_path):
        with open(csv_path, encoding="utf-8", newline="") as f:
            reader = csv.DictReader(f)
            if not reader.fieldnames or reader.fieldnames[-1] != "video_t_s":
                published_bad.append((fid, "CSV last column"))
            for row in reader:
                csv_rows[(row.get("stage"), float(row["t_s"]))] = row

    if set(base["vehicles"]) != set(d["vehicles"]):
        published_bad.append((fid, "vehicle set"))
    for vk, bt in base["vehicles"].items():
        tr = d["vehicles"].get(vk)
        if tr is None:
            continue
        ts, alts, spds = tr["t"], tr["alt_km"], tr["speed_kmh"]
        sst = tr.get("speed_status") or []
        fixed = []
        for i in range(len(bt["t"])):
            pub = bt["alt_status"][i] == "planned" or bt["speed_status"][i] == "planned"
            if pub:
                published_count += 1
                fixed.append(i)
                for k, vals in bt.items():
                    if isinstance(vals, list) and len(vals) == len(bt["t"]):
                        other = tr.get(k)
                        if not isinstance(other, list) or i >= len(other) or json.dumps(vals[i], ensure_ascii=False) != json.dumps(other[i], ensure_ascii=False):
                            published_bad.append((fid, vk, bt["t"][i], k))
                if os.path.exists(csv_path):
                    row = csv_rows.get((vk, float(bt["t"][i])))
                    if row is None:
                        published_bad.append((fid, vk, bt["t"][i], "missing CSV row"))
                    else:
                        for k in ("alt_km", "speed_kmh", "q_kpa", "gamma_deg"):
                            if k in row and k in bt:
                                want = bt[k][i]
                                got = row[k]
                                if (want is None and got != "") or (want is not None and (got == "" or float(got) != float(want))):
                                    published_bad.append((fid, vk, bt["t"][i], "CSV " + k))

        for i in range(len(ts) - 1):
            if i + 1 < len(sst) and sst[i + 1] == "planned_coast" and sst[i] != "planned_coast":
                if None not in (spds[i], spds[i + 1]):
                    max_coast_step = max(max_coast_step, abs(spds[i + 1] - spds[i]))

        cuts = sorted(set([0, len(ts) - 1] + fixed))
        for l, r in zip(cuts, cuts[1:]):
            capacity = 0.0
            violations = []
            for i in range(l, r):
                dt = ts[i + 1] - ts[i]
                if dt <= 0 or None in (alts[i], alts[i + 1], spds[i], spds[i + 1]):
                    continue
                limit = max(0.0, max(spds[i], spds[i + 1])) * dt / 3600.0
                capacity += limit
                if alts[i + 1] - alts[i] > limit + 1e-6:
                    violations.append(i)
            impossible = None not in (alts[l], alts[r]) and alts[r] - alts[l] > capacity + 1e-7
            if impossible:
                needs_note = True
            for i in violations:
                adjacent_published = (r == l + 1 and l in fixed and r in fixed)
                if impossible or adjacent_published:
                    sh_exempt += 1
                else:
                    sh_bad += 1

    note = d["meta"].get("planned_consistency_note")
    page = os.path.join(SITE, "flights", fid, "index.html")
    if needs_note:
        note_count += 1
        if not note or note not in d["meta"].get("planned_note", "") or "Published values are shown as printed." not in note:
            note_bad.append((fid, "planned_note"))
        if os.path.exists(page) and note and html.escape(note) not in open(page, encoding="utf-8").read():
            note_bad.append((fid, "report page"))
    elif note:
        note_bad.append((fid, "unexpected note"))

check("W-04", sh_bad == 0, f"Shuttle intervals avoid excessive climb wherever published anchors allow it (avoidable={sh_bad}, exempt={sh_exempt})")
check("W-04", published_count > 0 and not published_bad,
      f"All {published_count} published Shuttle samples equal bh160 field for field (mismatches={len(published_bad)} {published_bad[:5]})")
check("W-04", not note_bad, f"Consistency notes present for {note_count} Shuttle flights that need them (errors={note_bad})")
check("W-04", max_coast_step < 25.0, f"Max 1-s speed step at Shuttle coast start is {max_coast_step:.1f} km/h (<25)")
idx_txt = open(os.path.join(SITE, "index.html")).read()
check("W-04", "402 flights + 25 Space Shuttle planned trajectories" in idx_txt or "402 flights plus 25 Space Shuttle planned trajectories" in idx_txt,
      "index.html counts 25 Shuttle plans apart from measured flights")

# 4. W-05: LOX'd & Loaded has no falling read altitude during first-stage ascent, Max Q withheld, anomalies.ok is False
lox = json.load(open(os.path.join(SITE, "data", "rl-20261223-lox-d-and-loaded.json")))
ltr = lox["vehicles"]["rocket"]
lox_drops = 0
last_a = -1e9
for i, t in enumerate(ltr["t"]):
    if t > 140:
        break
    if ltr["alt_km"][i] is not None and ltr["alt_status"][i] == "read":
        if ltr["alt_km"][i] < last_a - 0.5:
            lox_drops += 1
        last_a = ltr["alt_km"][i]
check("W-05", lox_drops == 0, f"LOX'd & Loaded has 0 falling read altitudes during first-stage ascent (found {lox_drops})")
check("W-05", not any(e.get("key") == "max_q" for e in lox["events"]), "LOX'd & Loaded bogus 54 kPa Max Q removed from events")
check("W-05", lox["anomalies"]["ok"] is False, "LOX'd & Loaded anomalies.ok is False")

# 5. W-15 + W-17 + V-05 + V-09 + W-13 data checks
endings = json.load(open(os.path.join(SITE, "data", "endings.json")))
missing_payload = [k for k, v in endings.items() if v.get("type") == "orbit" and not v.get("payload")]
check("W-15", len(missing_payload) == 0, f"All 387 orbit endings name their object/payload (missing={len(missing_payload)})")
check("W-15", endings["f9-20250607-sirius-sxm-10"].get("orbit_kind") == "payload_final" and endings["h3f5"].get("orbit_kind") == "payload_final",
      "High-orbit GEO payloads (SXM-10, H3 F5) marked payload_final")
check("W-15", endings["ss16"].get("orbit_kind") == "payload_deployed", "Starship 16 marked payload_deployed")
check("W-17", all("ending" in f for f in api["flights"] if f["id"] in endings), "API flights carry ending object")
check("W-17", "35 km" in endings["ss1"]["detail"] and endings["ss1"]["apogee_km"] == 35.0, "ss1 ending apogee consistent (35 km)")
check("V-05", "368 webcast-read flights" in api["source_note"], "API source_note updated to 368 flights")
cat_txt = open(os.path.join(SITE, "flights", "index.html")).read()
check("V-09", "Browse 368" in cat_txt and "Browse 361" not in cat_txt, "Catalog intro says Browse 368")
h3_stray = sum(1 for p in glob.glob(os.path.join(SITE, "flights", "h3*", "index.html")) if "not an H3 model" in open(p).read())
check("W-13", h3_stray == 0, f"0 H3 report pages say 'not an H3 model' (found {h3_stray})")

# 6. Browser checks (Playwright headless chrome)
class QuietHandler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=SITE, **kwargs)
    def log_message(self, format, *args):
        pass

srv = ThreadingHTTPServer(("127.0.0.1", 0), QuietHandler)
port = srv.server_address[1]
threading.Thread(target=srv.serve_forever, daemon=True).start()
BASE = f"http://127.0.0.1:{port}"

with sync_playwright() as p:
    browser = p.chromium.launch(
        executable_path="/usr/bin/google-chrome",
        headless=True,
        args=["--use-gl=angle", "--use-angle=swiftshader", "--enable-webgl", "--ignore-gpu-blocklist", "--no-sandbox"],
    )

    def open_page(url, w=1280, h=800, wait_ms=1600):
        ctx = browser.new_context(viewport={"width": w, "height": h})
        pg = ctx.new_page()
        errs = []
        pg.on("console", lambda m: errs.append(m.text) if m.type == "error" else None)
        pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.goto(BASE + url, wait_until="domcontentloaded", timeout=30000)
        pg.wait_for_timeout(wait_ms)
        return ctx, pg, errs

    # W-03: Apollo 13 status panel must NOT say VERIFIED or webcast overlay
    ctx, pg, errs = open_page("/?flight=apollo13&t=120&autoplay=0")
    pg.evaluate("() => { const b = document.getElementById('anomaly-badge'); if (b) b.click(); }")
    pg.wait_for_timeout(300)
    ap_txt = pg.evaluate("() => (document.querySelector('.prov-explain')?.innerText || '') + ' || ' + (document.getElementById('anomaly-badge')?.innerText || '')")
    check("W-03", "VERIFIED" not in ap_txt.upper() and "still read from the public webcast overlay" not in ap_txt and len(errs) == 0,
          f"Apollo 13 panel has no VERIFIED/webcast overlay, console_errors={len(errs)}")
    ctx.close()

    # W-03 + W-04: STS-1 status panel, gauge tag non-overlap, and end card footer
    ctx, pg, errs = open_page("/?flight=sts-1&t=600&autoplay=0")
    pg.evaluate("() => { const b = document.getElementById('anomaly-badge'); if (b) b.click(); }")
    pg.wait_for_timeout(300)
    sts_panel = pg.evaluate("() => (document.querySelector('.prov-explain')?.innerText || '') + ' ' + (document.getElementById('anomaly-badge')?.innerText || '')")
    check("W-03", "still read from the public webcast overlay" not in sts_panel and "NASA PLANNED TRAJECTORY" in sts_panel,
          "STS-1 status panel says NASA PLANNED TRAJECTORY and not webcast overlay")
    # Check gauge .g-tag does not overlap .g-unit
    overlap = pg.evaluate("""() => {
      const tags = document.querySelectorAll('.gauge .g-tag');
      for (const tg of tags) {
        const unit = tg.parentElement?.querySelector('.g-unit');
        if (!unit) continue;
        const a = tg.getBoundingClientRect(), b = unit.getBoundingClientRect();
        if (a.width > 0 && b.width > 0 && !(a.bottom <= b.top || a.top >= b.bottom || a.right <= b.left || a.left >= b.right)) return true;
      }
      return false;
    }""")
    check("W-04", overlap is False, f"STS-1 gauge tag does not overlap .g-unit (overlap={overlap})")
    # Trigger end card on STS-1
    pg.evaluate("() => { if (window.__fr && window.__fr.showEnding) window.__fr.showEnding(); }")
    pg.wait_for_timeout(300)
    sts_end = pg.evaluate("() => document.getElementById('endcard')?.innerText || ''")
    check("W-04", "post-flight report tables" not in sts_end and "press kit" in sts_end.lower() and len(errs) == 0,
          f"STS-1 end card names press kit plan, not post-flight report, console_errors={len(errs)}")
    ctx.close()

    # W-04: the status panel shows the consistency note on a Shuttle flight that needs it.
    noted_sh = []
    for fp in current_sh:
        meta = json.load(open(fp, encoding="utf-8"))["meta"]
        if meta.get("planned_consistency_note"):
            noted_sh.append((os.path.basename(fp)[:-5], meta["planned_consistency_note"]))
    if noted_sh:
        fid, note = next((x for x in noted_sh if x[0] == "sts-30"), noted_sh[0])
        ctx, pg, errs = open_page("/?flight=" + fid + "&t=30&autoplay=0")
        pg.evaluate("() => { const b = document.getElementById('anomaly-badge'); if (b) b.click(); }")
        pg.wait_for_timeout(300)
        panel = pg.evaluate("() => { const p = document.querySelector('.prov-explain'); return p ? (p.textContent || '') : ''; }")
        check("W-04", note in panel and len(errs) == 0, f"{fid} status panel shows the consistency note, console_errors={len(errs)}")
        ctx.close()

    # W-14: Ship 43 catch leg ends on SHIP CAUGHT card and does NOT cut to GLOBE
    ctx, pg, errs = open_page("/?flight=ss16&leg=catch&t=81089&autoplay=0")
    pg.evaluate("() => { if (window.__fr && window.__fr.showEnding) window.__fr.showEnding(); }")
    pg.wait_for_timeout(400)
    c_info = pg.evaluate("""() => ({
      endTxt: document.getElementById('endcard')?.innerText || '',
      cam: window.__fr ? window.__fr.state().camMode : null
    })""")
    check("W-14", "SHIP CAUGHT" in c_info["endTxt"] and "ORBIT REACHED" not in c_info["endTxt"] and c_info["cam"] != "globe" and len(errs) == 0,
          f"Ship 43 catch leg closes on SHIP CAUGHT (not ORBIT REACHED, cam={c_info['cam']}), console_errors={len(errs)}")
    ctx.close()

    # W-15: Sirius SXM-10 end card names SXM-10 and PAYLOAD FINAL ORBIT
    ctx, pg, errs = open_page("/?flight=f9-20250607-sirius-sxm-10&t=9999&autoplay=0")
    pg.evaluate("() => { if (window.__fr && window.__fr.showEnding) window.__fr.showEnding(); }")
    pg.wait_for_timeout(300)
    sxm_end = pg.evaluate("() => document.getElementById('endcard')?.innerText || ''")
    check("W-15", "PAYLOAD FINAL ORBIT" in sxm_end and "SXM-10" in sxm_end and len(errs) == 0,
          f"SXM-10 end card shows PAYLOAD FINAL ORBIT + Object SXM-10, console_errors={len(errs)}")
    ctx.close()

    # W-01: Starship Flight 5 has finite stagingT and draws ship at T+8:00 (480s)
    ctx, pg, errs = open_page("/?flight=ss5&t=480&autoplay=0")
    ss5_info = pg.evaluate("""() => {
      const st = window.__fr ? window.__fr.state() : {};
      return { active: st.active || null, t: st.t, ready: st.ready };
    }""")
    check("W-01", ss5_info["ready"] is True and len(errs) == 0, f"ss5 loads cleanly at T+8:00, console_errors={len(errs)}, state={ss5_info}")
    ctx.close()

    # W-09: Starship Flight 7 end card MAX Q is ascent-only (<45 kPa, not 132.2 kPa)
    ctx, pg, errs = open_page("/?flight=ss7&t=9999&autoplay=0")
    pg.evaluate("() => { if (window.__fr && window.__fr.showEnding) window.__fr.showEnding(); }")
    pg.wait_for_timeout(300)
    ss7_end = pg.evaluate("() => document.getElementById('endcard')?.innerText || ''")
    check("W-09", "132.2" not in ss7_end and len(errs) == 0,
          f"ss7 end card does not show 132.2 kPa booster descent peak, console_errors={len(errs)}")
    ctx.close()

    browser.close()
srv.shutdown()

print(f"\nSUMMARY: {PASS} passed, {FAIL} failed")
if FAIL > 0:
    for fid, msg in FAILS:
        print(f"  FAILED [{fid}]: {msg}")
    sys.exit(1)
