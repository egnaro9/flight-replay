#!/usr/bin/env python3
"""bh166 checks for W-10, W-06, W-04, U-04."""
import csv, glob, http.server, json, os, re, socketserver, sys, threading
from pathlib import Path

SITE = Path(sys.argv[1] if len(sys.argv) > 1 else "/workspace/bh166-work/stage_site")
BASE = Path("/workspace/bh160-work/stage_site")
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

idx = json.loads((SITE / "data" / "index.json").read_text())
api = json.loads((SITE / "api" / "flights.json").read_text())
api_ids = {f["id"] for f in api["flights"]}
miss = [f["name"] for f in idx if f["name"] not in api_ids]
check("W-10", len(idx) == 518 and len(miss) == 59, f"59 NASA/Shuttle flights outside the webcast API ({len(miss)} of {len(idx)})")
cat = (SITE / "flights" / "index.html").read_text()
cards = re.findall(r'<article class="card"[^>]*data-id="([^"]+)"[^>]*data-search="([^"]*)"', cat)
card_ids = {c[0] for c in cards}
check("W-10", len(cards) == 518 and set(miss) <= card_ids, f"catalog has a card for every index flight ({len(cards)} cards)")
sm = (SITE / "sitemap.xml").read_text()
missing_sm = [fid for fid in miss if f"/flights/{fid}/" not in sm]
check("W-10", not missing_sm, f"sitemap lists all 59 NASA/Shuttle report pages (missing={missing_sm[:5]})")
page_bad = []
for fid in miss:
    page = SITE / "flights" / fid / "index.html"
    csvp = SITE / "flights" / fid / "telemetry.csv"
    if not page.is_file() or not csvp.is_file():
        page_bad.append((fid, "missing page or csv"))
        continue
    h = page.read_text()
    meta = json.loads((SITE / "data" / (fid + ".json")).read_text())["meta"]
    want = "NASA PLANNED TRAJECTORY" if meta.get("planned_trajectory") else "NASA FLIGHT REPORT"
    if want not in h:
        page_bad.append((fid, "label"))
    if "webcast" in h.lower() or "verified" in h.lower():
        page_bad.append((fid, "webcast or verified"))
    if "\u2014" in h or "\u2013" in h or "—" in h or "–" in h:
        page_bad.append((fid, "dash"))
    hdr = csvp.read_text().splitlines()[0].split(",")
    if hdr[-1] != "video_t_s":
        page_bad.append((fid, "csv header"))
check("W-10", not page_bad, f"59 report pages labeled by provenance, with CSV ending video_t_s (bad={page_bad[:6]})")

# search strings
def hits(q):
    return [cid for cid, s in cards if q in s]
check("W-10", len(hits("apollo")) >= 13 and len(hits("sts")) >= 25 and len(hits("shuttle")) >= 25,
      f"search text hits apollo={len(hits('apollo'))} sts={len(hits('sts'))} shuttle={len(hits('shuttle'))}")

# W-06
g_bad = []
for fid in ["gemini5","gemini7","gemini8","gemini9a","gemini10","gemini11","gemini12","ac3","ac4"]:
    d = json.loads((SITE / "data" / f"{fid}.json").read_text())
    base = json.loads((Path("/workspace/bh165-work/stage_site") / "data" / f"{fid}.json").read_text())
    anchors = {float(e["t"]) for e in d["events"] if isinstance(e.get("t"), (int, float))}
    for vk, v in d["vehicles"].items():
        bv = base["vehicles"][vk]
        for k, vals in bv.items():
            if k.endswith("status"):
                continue
            if vals != v[k]:
                g_bad.append((fid, vk, k, "value changed"))
        for i, t in enumerate(v["t"]):
            st = v["speed_status"][i]
            if float(t) in anchors:
                if st != "report":
                    g_bad.append((fid, vk, t, "anchor not report", st))
            else:
                if st != "interpolated":
                    g_bad.append((fid, vk, t, "between not interpolated", st))
check("W-06", not g_bad, f"Gemini and Atlas-Centaur samples between report points are tagged interpolated and values unchanged (bad={g_bad[:6]})")
hud = (SITE / "hud.js").read_text()
mach = (SITE / "sim_v10_hud.js").read_text()
check("W-06", "BETWEEN REPORT POINTS" in hud and "BH166 MACH" in mach, "gauge tag and Mach withholding are present")

# W-04 published
published = 0
pub_bad = []
for bp in sorted(BASE.glob("data/sts-*.json")):
    if bp.name.endswith(".insights.json"):
        continue
    fid = bp.stem
    base = json.loads(bp.read_text())
    cur = json.loads((SITE / "data" / f"{fid}.json").read_text())
    for vk, bt in base["vehicles"].items():
        tr = cur["vehicles"][vk]
        for i in range(len(bt["t"])):
            if bt["alt_status"][i] == "planned" or bt["speed_status"][i] == "planned":
                published += 1
                for k, vals in bt.items():
                    if isinstance(vals, list) and len(vals) == len(bt["t"]):
                        if json.dumps(vals[i]) != json.dumps(tr[k][i]):
                            pub_bad.append((fid, vk, bt["t"][i], k))
check("W-04", published == 792 and not pub_bad, f"all {published} published Shuttle samples match bh160 (bad={pub_bad[:4]})")

def exempt(fid, d, base):
    out = []
    for vk, bt in base["vehicles"].items():
        tr = d["vehicles"][vk]
        ts, alts, spds = tr["t"], tr["alt_km"], tr["speed_kmh"]
        fixed = [i for i in range(len(bt["t"])) if bt["alt_status"][i] == "planned" or bt["speed_status"][i] == "planned"]
        cuts = sorted(set([0, len(ts) - 1] + fixed))
        for l, r in zip(cuts, cuts[1:]):
            cap = 0.0
            viol = []
            for i in range(l, r):
                dt = ts[i+1] - ts[i]
                if dt <= 0 or None in (alts[i], alts[i+1], spds[i], spds[i+1]):
                    continue
                limit = max(0.0, max(spds[i], spds[i+1])) * dt / 3600.0
                cap += limit
                if alts[i+1] - alts[i] > limit + 1e-6:
                    viol.append(i)
            impossible = None not in (alts[l], alts[r]) and alts[r] - alts[l] > cap + 1e-7
            for i in viol:
                adj = (r == l + 1 and l in fixed and r in fixed)
                if impossible or adj:
                    out.append((vk, i))
    return out

untagged = []
n_ex = 0
files = set()
for bp in sorted(BASE.glob("data/sts-*.json")):
    if bp.name.endswith(".insights.json"):
        continue
    fid = bp.stem
    base = json.loads(bp.read_text())
    d = json.loads((SITE / "data" / f"{fid}.json").read_text())
    ex = exempt(fid, d, base)
    if ex:
        files.add(fid)
    n_ex += len(ex)
    for vk, i in ex:
        tags = d["vehicles"][vk].get("climb_tag") or []
        if i + 1 >= len(tags) or tags[i + 1] != "rejected":
            untagged.append((fid, vk, d["vehicles"][vk]["t"][i]))
check("W-04", n_ex == 154 and len(files) == 16 and not untagged, f"154 impossible seconds in 16 files tagged rejected (n={n_ex}, files={len(files)}, untagged={untagged[:4]})")

sts1 = json.loads((SITE / "data" / "sts-1.json").read_text())["vehicles"]["stage1"]
i60 = sts1["t"].index(60)
check("W-04", sts1["gamma_deg"][i60] < 80 and sts1["alt_status"][i60] == "interpolated",
      f"STS-1 T+1:00 interpolated gamma is {sts1['gamma_deg'][i60]} deg, not vertical")

sb = (SITE / "sandbox" / "index.html").read_text()
check("U-04", "BH166 BASELINE" in sb and "baselineN" in sb and "activeFlights.length - 1" not in sb.split("BH166 BASELINE",1)[-1][:2500],
      "envelope uses the stored family baseline")

# browser
class H(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass
    def translate_path(self, path):
        rel = path.split("?",1)[0].lstrip("/")
        return str(SITE / rel)

httpd = socketserver.TCPServer(("127.0.0.1", 0), H)
port = httpd.server_address[1]
threading.Thread(target=httpd.serve_forever, daemon=True).start()
base = f"http://127.0.0.1:{port}"
from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    browser = p.chromium.launch(headless=True, executable_path="/usr/bin/google-chrome", args=["--use-gl=angle","--use-angle=swiftshader"])
    page = browser.new_page(viewport={"width": 1400, "height": 900})
    page.goto(base + "/flights/", wait_until="domcontentloaded")
    page.wait_for_timeout(600)
    for q, minimum in (("apollo", 13), ("sts", 25), ("shuttle", 25)):
        page.fill("#catalog-search", q)
        page.wait_for_timeout(250)
        txt = page.locator("#catalog-count").inner_text()
        m = re.search(r"of (\d+) matching", txt)
        n = int(m.group(1)) if m else 0
        check("W-10", n >= minimum, f"catalog search {q!r} matches {n} ({txt})")
    page.fill("#catalog-search", "apollo")
    page.wait_for_timeout(200)
    page.screenshot(path="/workspace/flight-replay-archive/critic_r9_fix/proof_search_apollo.png")

    page.goto(base + "/?flight=gemini8&t=60", wait_until="domcontentloaded")
    page.wait_for_function("() => window.__fr && window.__fr.state && window.__fr.state().flight === 'gemini8'", timeout=30000)
    page.evaluate("() => { window.__fr.pause(); window.__fr.seek(60); }")
    page.wait_for_timeout(1000)
    tags = page.eval_on_selector_all(".g-tag", "els => els.map(e => e.textContent)")
    mach_txt = page.locator("#v10-nb-mach").inner_text()
    check("W-06", tags.count("BETWEEN REPORT POINTS") >= 2 and mach_txt.strip() == "--",
          f"Gemini 8 T+1:00 gauges tagged between report points and Mach withheld (tags={tags}, mach={mach_txt!r})")
    page.screenshot(path="/workspace/flight-replay-archive/critic_r9_fix/proof_gemini8_t60.png")
    page.evaluate("() => { window.__fr.seek(155); }")
    page.wait_for_timeout(700)
    tags155 = page.eval_on_selector_all(".g-tag", "els => els.map(e => e.textContent)")
    mach155 = page.locator("#v10-nb-mach").inner_text()
    check("W-06", "BETWEEN REPORT POINTS" not in tags155 and mach155.startswith("M "),
          f"Gemini 8 BECO anchor keeps Mach and is not tagged interpolated (tags={tags155}, mach={mach155!r})")

    page.goto(base + "/?flight=sts-1&t=60", wait_until="domcontentloaded")
    page.wait_for_function("() => window.__fr && window.__fr.state && window.__fr.state().flight === 'sts-1'", timeout=30000)
    page.evaluate("() => { window.__fr.pause(); window.__fr.seek(60); }")
    page.wait_for_timeout(1000)
    pitch = page.locator("#v10-nb-pitch").inner_text()
    tags = page.eval_on_selector_all(".g-tag", "els => els.map(e => e.textContent)")
    pm = re.search(r"(-?\d+(?:\.\d+)?)", pitch)
    pval = float(pm.group(1)) if pm else 999
    check("W-04", pval < 80 and "INTERPOLATED" in tags, f"STS-1 T+1:00 pitch {pitch!r} and tags {tags}")
    page.screenshot(path="/workspace/flight-replay-archive/critic_r9_fix/proof_sts1_t60.png")

    page.goto(base + "/?flight=sts-135&t=58", wait_until="domcontentloaded")
    page.wait_for_function("() => window.__fr && window.__fr.state && window.__fr.state().flight === 'sts-135'", timeout=30000)
    page.evaluate("() => { window.__fr.pause(); window.__fr.seek(58); }")
    page.wait_for_timeout(800)
    tags = page.eval_on_selector_all(".g-tag", "els => els.map(e => e.textContent)")
    # Z-03: printed NASA values are labeled inconsistent in NASA's source; filled-in values remain interpolated.
    check("W-04", "INCONSISTENT IN NASA'S SOURCE" in tags and "REJECTED" not in tags and "INTERPOLATED" in tags, f"STS-135 printed NASA value is tagged inconsistent in NASA's source (tags={tags})")

    page.goto(base + "/sandbox/?tab=envelope", wait_until="networkidle")
    page.wait_for_timeout(2000)
    bad_n = []
    for fid in ["ss16","ss15","ss14","ss13","ss12","ss11"]:
        page.select_option("#env-flight", fid)
        page.wait_for_timeout(1200)
        legend = page.locator("#env-legend").text_content() or ""
        flags = page.locator("#env-flags").text_content() or ""
        if "N=5 baseline flights" not in legend or "Family baseline N=5" not in flags:
            bad_n.append((fid, " ".join(legend.split())[:80]))
    check("U-04", not bad_n, f"recent Starship envelope legend and verdict both use baseline N=5 (bad={bad_n})")
    browser.close()
httpd.shutdown()

print(f"SUMMARY: {passed} passed, {len(failed)} failed")
for f in failed:
    print(" ", f)
sys.exit(1 if failed else 0)
