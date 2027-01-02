#!/usr/bin/env python3
"""Round 9 critic verification (Z-01..Z-05, V-09) + proof screenshots."""
import functools, http.server, json, os, re, socketserver, sys, threading
from pathlib import Path
from playwright.sync_api import sync_playwright

TREE = Path(sys.argv[1] if len(sys.argv) > 1 else "/workspace/bh170-work/stage_site")
BASE_SHUTTLE = Path("/workspace/bh160-work/stage_site")
SHOT_DIR = Path("/workspace/flight-replay-archive/critic_r10_fix")
SHOT_DIR.mkdir(parents=True, exist_ok=True)
BAD = {"missing", "dropped", "gap", "rejected", "withheld"}

PASS = 0
FAIL = 0
FAILED = []


def check(tag, cond, msg):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"PASS [{tag}]: {msg}")
    else:
        FAIL += 1
        FAILED.append(f"[{tag}] {msg}")
        print(f"FAIL [{tag}]: {msg}")


def run_data_checks():
    idx = json.loads((TREE / "data" / "index.json").read_text(encoding="utf-8"))
    api_ids = {f["id"] for f in json.loads((TREE / "api" / "flights.json").read_text(encoding="utf-8"))["flights"]}
    check("COUNT", len(idx) == 517, f"Catalog index has 517 flights (got {len(idx)})")

    # Z-01: Check all 24 NASA report pages (42 non-speed values) + Apollo 11 specifically
    bad_z01 = []
    checked_z01 = 0
    pages_z01 = set()
    for item in idx:
        fid = item["name"]
        if fid in api_ids:
            continue
        d = json.loads((TREE / "data" / item["file"]).read_text(encoding="utf-8"))
        hp = TREE / "flights" / fid / "index.html"
        h = hp.read_text(encoding="utf-8")
        for e in d.get("events") or []:
            val = e.get("value")
            if not isinstance(val, (int, float)):
                continue
            k = e.get("key") or ""
            if k == "max_q":
                exp = f"{val:,.1f} kPa"
                wrong = f"{val:,.1f} km/h"
            elif k == "apogee" or (k == "orbit_ins" and val < 2000):
                exp = f"{val:,.1f} km"
                wrong = f"{val:,.1f} km/h"
            else:
                continue
            checked_z01 += 1
            pages_z01.add(fid)
            if f"<td>{exp}</td>" not in h or f"<td>{wrong}</td>" in h:
                bad_z01.append((fid, k, exp))
    check("Z-01", checked_z01 == 42 and len(pages_z01) == 24 and not bad_z01,
          f"All {checked_z01} kPa/km values across {len(pages_z01)} NASA report pages show right units (bad={bad_z01[:4]})")

    ap11 = (TREE / "flights" / "apollo11" / "index.html").read_text(encoding="utf-8")
    check("Z-01", "<td>35.2 kPa</td>" in ap11 and "<td>115.0 km</td>" in ap11 and "35.2 km/h" not in ap11 and "115.0 km/h" not in ap11,
          "Apollo 11 shows 35.2 kPa and 115.0 km")

    # Z-03: All 792 published Shuttle samples still match bh160
    published = 0
    pub_bad = []
    for bp in sorted(BASE_SHUTTLE.glob("data/sts-*.json")):
        if bp.name.endswith(".insights.json"):
            continue
        fid = bp.stem
        base = json.loads(bp.read_text(encoding="utf-8"))
        d = json.loads((TREE / "data" / f"{fid}.json").read_text(encoding="utf-8"))
        for vk, bt in base["vehicles"].items():
            tr = d["vehicles"][vk]
            ast = bt.get("alt_status") or []
            sst = bt.get("speed_status") or []
            for i in range(len(bt["t"])):
                is_pub = (i < len(ast) and ast[i] == "planned") or (i < len(sst) and sst[i] == "planned")
                if not is_pub:
                    continue
                published += 1
                for k, sk in (("alt_km", "alt_status"), ("speed_kmh", "speed_status")):
                    if i < len(bt.get(sk) or []) and bt[sk][i] == "planned":
                        if json.dumps(bt[k][i]) != json.dumps(tr[k][i]):
                            pub_bad.append((fid, vk, bt["t"][i], k))
    check("Z-03", published == 792 and not pub_bad, f"All {published} published Shuttle samples match bh160 unchanged (bad={pub_bad[:4]})")

    # Z-04: USSF-62 stage2 false 27.0 km (T+546), 28.0 km (T+578), and derived model spans are blank
    u62 = json.loads((TREE / "data" / "f9-20240411-ussf-62.json").read_text(encoding="utf-8"))
    s2 = u62["vehicles"]["stage2"]
    s2_map = dict(zip(s2["t"], s2["alt_km"]))
    bad_u62 = [t for t in range(465, 1592) if s2_map.get(t) is not None]
    check("Z-04", s2_map.get(464) == 228.0 and s2_map.get(1592) == 228.0 and not bad_u62,
          f"USSF-62 stage2 blanked T+465..1591 (kept T+464=228.0, T+1592=228.0, remaining_non_null={len(bad_u62)})")

    # Z-05: Zero climb-rate vs speed violations across ALL webcast flights + Symphony T+30 blank
    z05_bad = []
    for item in idx:
        d = json.loads((TREE / "data" / item["file"]).read_text(encoding="utf-8"))
        m = d.get("meta") or {}
        if m.get("family") == "shuttle" or m.get("planned_trajectory") or m.get("data_source_type") == "nasa_flight_report":
            continue
        for vk, tr in (d.get("vehicles") or {}).items():
            ts, al, sp = tr.get("t") or [], tr.get("alt_km") or [], tr.get("speed_kmh") or []
            ast, sst = tr.get("alt_status") or [], tr.get("speed_status") or []
            vis = [i for i in range(min(len(ts), len(al))) if al[i] is not None and (i >= len(ast) or ast[i] not in BAD)]
            for k in range(len(vis) - 1):
                p, q = vis[k], vis[k + 1]
                dt = ts[q] - ts[p]
                if dt <= 0:
                    continue
                si = sp[p] if (p < len(sp) and sp[p] is not None and (p >= len(sst) or sst[p] not in BAD)) else None
                sj = sp[q] if (q < len(sp) and sp[q] is not None and (q >= len(sst) or sst[q] not in BAD)) else None
                if si is not None and sj is not None:
                    vm = max(si, sj) / 3600.0
                elif dt <= 3 and (si is not None or sj is not None):
                    vm = (si if si is not None else sj) / 3600.0
                else:
                    continue
                if abs(al[q] - al[p]) > vm * dt + 1.05:
                    z05_bad.append((item["name"], vk, ts[p], ts[q], al[p], al[q], round(vm, 2)))
    check("Z-05", not z05_bad, f"Zero climb-rate > speed violations across all webcast flights (bad={z05_bad[:5]})")

    sym = json.loads((TREE / "data" / "rl-20250628-symphony-in-the-stars.json").read_text(encoding="utf-8"))
    sym_map = dict(zip(sym["vehicles"]["rocket"]["t"], sym["vehicles"]["rocket"]["alt_km"]))
    check("Z-05", sym_map.get(30) is None and sym_map.get(32) == 2.3,
          f"Symphony in the Stars T+30 blanked and T+32=2.3 kept (got T+30={sym_map.get(30)}, T+32={sym_map.get(32)})")

    # V-09: Catalog filter buttons for H3 and 2024
    cat = (TREE / "flights" / "index.html").read_text(encoding="utf-8")
    check("V-09", 'data-filter="vehicle" data-val="h3"' in cat and 'data-filter="year" data-val="2024"' in cat,
          "Catalog has H3 and 2024 filter buttons")

    # Preserved assets check
    check("PRESERVE", (TREE / "0b161ec8a737edbe715b715d3d2864c5.txt").exists(), "IndexNow key file present")
    check("PRESERVE", (TREE / "functions" / "api" / "feedback.js").exists(), "Feedback function present")


def run_browser_checks():
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(TREE))
    class Quiet(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *a): pass
    qhandler = functools.partial(Quiet, directory=str(TREE))
    socketserver.TCPServer.allow_reuse_address = True
    srv = socketserver.TCPServer(("127.0.0.1", 0), qhandler)
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    base = f"http://127.0.0.1:{port}"
    page_errors = []

    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True, executable_path="/usr/bin/google-chrome", args=["--use-gl=angle", "--use-angle=swiftshader"])
            page = browser.new_page(viewport={"width": 1280, "height": 800})
            page.on("pageerror", lambda err: page_errors.append(str(err)))

            # 1. Z-01 proof screenshot: Apollo 11 report page
            page.goto(f"{base}/flights/apollo11/", wait_until="domcontentloaded")
            page.wait_for_timeout(400)
            body = page.locator("body").inner_text()
            check("Z-01-UI", "35.2 kPa" in body and "115.0 km" in body and "35.2 km/h" not in body,
                  "Apollo 11 report page renders 35.2 kPa and 115.0 km")
            page.locator("h2", has_text="Mission Events").scroll_into_view_if_needed()
            page.wait_for_timeout(200)
            page.screenshot(path=str(SHOT_DIR / "proof_apollo11_report.png"))

            # 2. Z-02: LOX'd & Loaded, The Mountain God Rises, Crew-11 stay on pad with NO DATA at liftoff
            for fid, label, take_shot in [
                ("rl-20261223-lox-d-and-loaded", "LOX'd & Loaded", True),
                ("rl-20261114-the-mountain-god-rises", "The Mountain God Rises", False),
                ("f9-20250801-crew-11", "Crew-11", False),
            ]:
                page.goto(f"{base}/?flight={fid}&t=0", wait_until="domcontentloaded")
                page.wait_for_function(f"() => window.__fr && window.__fr.state && window.__fr.state().flight === '{fid}'", timeout=30000)
                page.evaluate("() => { window.__fr.pause(); window.__fr.seek(0); }")
                page.wait_for_timeout(900)
                nd_vis = page.locator("#v10-nodata-badge").is_visible()
                check("Z-02-UI", nd_vis, f"{label} at T+0 shows NO DATA badge (vis={nd_vis})")
                if take_shot:
                    page.screenshot(path=str(SHOT_DIR / "proof_electron_t0.png"))
                # Also check at T+10 (still before first real reading on all three)
                page.evaluate("() => { window.__fr.seek(10); }")
                page.wait_for_timeout(500)
                nd10 = page.locator("#v10-nodata-badge").is_visible()
                check("Z-02-UI", nd10, f"{label} at T+10 stays on pad with NO DATA badge (vis={nd10})")

            # 3. Z-03: STS-135 at T+58 (printed NASA sample) says INCONSISTENT IN NASA'S SOURCE, NOT REJECTED
            page.goto(f"{base}/?flight=sts-135&t=58", wait_until="domcontentloaded")
            page.wait_for_function("() => window.__fr && window.__fr.state && window.__fr.state().flight === 'sts-135'", timeout=30000)
            page.evaluate("() => { window.__fr.pause(); window.__fr.seek(58); }")
            page.wait_for_timeout(900)
            tags = page.eval_on_selector_all(".g-tag", "els => els.map(e => e.textContent)")
            check("Z-03-UI", "INCONSISTENT IN NASA'S SOURCE" in tags and "REJECTED" not in tags,
                  f"STS-135 T+58 printed NASA sample shows INCONSISTENT IN NASA'S SOURCE, not REJECTED (tags={tags})")
            page.screenshot(path=str(SHOT_DIR / "proof_sts135_gauge.png"))

            # 4. Z-04: USSF-62 near T+9:00 (t=540) shows NO DATA, not 27 km
            page.goto(f"{base}/?flight=f9-20240411-ussf-62&t=540", wait_until="domcontentloaded")
            page.wait_for_function("() => window.__fr && window.__fr.state && window.__fr.state().flight === 'f9-20240411-ussf-62'", timeout=30000)
            page.evaluate("() => { window.__fr.pause(); window.__fr.seek(540); }")
            page.wait_for_timeout(900)
            nd_u62 = page.locator("#v10-nodata-badge").is_visible()
            hud_txt = page.locator("#hud").inner_text() if page.locator("#hud").count() else page.locator("body").inner_text()
            check("Z-04-UI", nd_u62 and "NO DATA" in hud_txt,
                  f"USSF-62 at T+9:00 shows NO DATA (badge={nd_u62})")
            page.screenshot(path=str(SHOT_DIR / "proof_ussf62_t540.png"))

            # 5. V-09: clicking 2024 and H3 filter buttons in catalog works
            page.goto(f"{base}/flights/", wait_until="domcontentloaded")
            page.wait_for_timeout(500)
            page.locator('.fpill[data-filter="vehicle"][data-val="h3"]').click()
            page.wait_for_timeout(200)
            h3_vis = page.eval_on_selector_all("article.card", "els => els.filter(e => !e.hidden && e.style.display !== 'none').length")
            check("V-09-UI", h3_vis >= 2, f"Catalog H3 filter shows >=2 H3 cards (got {h3_vis})")
            page.locator("#catalog-reset").click()
            page.wait_for_timeout(200)
            page.locator('.fpill[data-filter="year"][data-val="2024"]').click()
            page.wait_for_timeout(200)
            y24_vis = page.eval_on_selector_all("article.card", "els => els.filter(e => !e.hidden && e.style.display !== 'none').length")
            check("V-09-UI", y24_vis >= 50, f"Catalog 2024 filter shows >=50 cards (got {y24_vis})")

            check("ERRORS", len(page_errors) == 0, f"Zero uncaught JS page errors (got {page_errors})")
            browser.close()
    finally:
        srv.shutdown()


if __name__ == "__main__":
    run_data_checks()
    run_browser_checks()
    print(f"=== test_r10.py SUMMARY: {PASS} passed, {FAIL} failed ===")
    sys.exit(1 if FAIL else 0)
