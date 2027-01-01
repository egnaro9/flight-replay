#!/usr/bin/env python3
"""BH-153: Proof coverage verification test.
Usage: test_proof_coverage.py <tree> [base_url]
Samples 20 enabled flights (including newly enabled flights across Wave 1, Wave 2, Wave 3,
multi-segment and negative-offset flights), checks sync metadata, checks that the YouTube iframe
loads with the exact verified video ID, checks PROOF button visibility on verified vs unverified
flights, and captures desktop + phone proof screenshots."""
import functools
import http.server
import json
import os
import re
import socketserver
import sys
import threading
from pathlib import Path

TREE = Path(sys.argv[1]).resolve()
BASE_ARG = sys.argv[2] if len(sys.argv) > 2 else None
SHOT_DIR = Path("/workspace/bh177-work/shots")
SHOT_DIR.mkdir(parents=True, exist_ok=True)

fails = []
def check(name, ok, detail=""):
    print(("PASS " if ok else "FAIL ") + name + (f" ({detail})" if detail else ""))
    if not ok:
        fails.append(name)

# 1. Static checks on verify/index.json, manifests, api/flights.json, llms.txt, invariants
idx = json.loads((TREE / "verify/index.json").read_text(encoding="utf-8"))
vflights = idx["flights"]
tot = idx["totals"]
check("verify/index.json has >= 350 flights", len(vflights) >= 350, str(len(vflights)))
check("totals.flights matches list length", tot["flights"] == len(vflights), f"{tot['flights']} vs {len(vflights)}")

api = json.loads((TREE / "api/flights.json").read_text(encoding="utf-8"))
api_proof = {fl["id"] for fl in api["flights"] if fl.get("source_proof")}
v_webcast = {x["flight_id"] for x in vflights if x["flight_id"] != "artemis1"}
check("api/flights.json source_proof matches verify/index.json webcast flights", api_proof == v_webcast, f"api={len(api_proof)} verify={len(v_webcast)}")

llms = (TREE / "llms.txt").read_text(encoding="utf-8")
check("llms.txt matches verify/index.json totals", f"{tot['exact_matches']} of {tot['hud_fields_compared']}" in llms and f"across {tot['flights']} flights" in llms)
check("no em/en dashes in verify/index.json", "\u2014" not in (TREE / "verify/index.json").read_text() and "\u2013" not in (TREE / "verify/index.json").read_text())
check("IndexNow file preserved", (TREE / "0b161ec8a737edbe715b715d3d2864c5.txt").is_file())
check("proof-webcast-audio preserved", "proof-webcast-audio" in (TREE / "proof.js").read_text())

# Check every single manifest exists and has valid sync metadata
bad_mans = []
for entry in vflights:
    fid = entry["flight_id"]
    mp = TREE / "verify" / f"{fid}.json"
    if not mp.is_file():
        bad_mans.append((fid, "missing"))
        continue
    m = json.loads(mp.read_text(encoding="utf-8"))
    if not m.get("youtube_video_id") or m.get("t0_video_s") is None or not m.get("milestones"):
        bad_mans.append((fid, "incomplete_meta"))
    if m["youtube_video_id"] != entry["youtube_video_id"]:
        bad_mans.append((fid, "yt_mismatch"))
check("all 354 verify/*.json manifests exist with valid sync metadata", not bad_mans, f"{len(bad_mans)} bad")

# Pick 20 diverse newly enabled flights (spread evenly across the 345 new entries)
new_entries = [x for x in vflights if x.get("proof_mode") == "webcast_clock_sync"]
step = max(1, len(new_entries) // 20)
sample20 = [new_entries[min(i * step, len(new_entries) - 1)] for i in range(20)]
# Ensure we include at least one multi-segment flight and one negative-offset flight if present
extra_ids = ["f9-20250114-transporter-12", "f9-20241130-nrol-126"]
sample_map = {x["flight_id"]: x for x in sample20}
for eid in extra_ids:
    for x in new_entries:
        if x["flight_id"] == eid and eid not in sample_map:
            sample20[-1] = x
            sample_map[eid] = x
            break

# 2. Browser checks with Playwright
httpd = None
base = BASE_ARG
if not base:
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(TREE))
    class QuietHandler(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *args): pass
    handler = functools.partial(QuietHandler, directory=str(TREE))
    httpd = socketserver.ThreadingTCPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{httpd.server_address[1]}"

from playwright.sync_api import sync_playwright

with sync_playwright() as p:
    browser = p.chromium.launch(
        executable_path="/usr/bin/google-chrome",
        args=["--use-gl=swiftshader", "--enable-unsafe-swiftshader"],
    )
    ctx = browser.new_context(viewport={"width": 1440, "height": 900})
    page = ctx.new_page()
    # Stub YouTube iframe API so tests are fast, deterministic, and make no external YouTube requests
    page.route("https://www.youtube.com/iframe_api*", lambda r: r.fulfill(
        status=200,
        content_type="application/javascript",
        body="window.YT={Player:function(el,cfg){this.el=el;this.getCurrentTime=()=>0;this.getPlayerState=()=>2;this.seekTo=()=>{};this.playVideo=()=>{};this.pauseVideo=()=>{};this.mute=()=>{};this.unMute=()=>{};this.isMuted=()=>true;this.setPlaybackRate=()=>{};this.getPlaybackRate=()=>1;this.destroy=()=>{};setTimeout(()=>{if(cfg&&cfg.events&&cfg.events.onReady)cfg.events.onReady({target:this});},50);}};if(window.onYouTubeIframeAPIReady)window.onYouTubeIframeAPIReady();"
    ))
    page.route("https://www.youtube-nocookie.com/embed/*", lambda r: r.fulfill(
        status=200,
        content_type="text/html",
        body="<!doctype html><html><body style='margin:0;background:#0a0e14;color:#8ab4f8;display:flex;align-items:center;justify-content:center;height:100vh;font:16px sans-serif'>YouTube Embed Stub</body></html>"
    ))

    errs = []
    page.on("pageerror", lambda e: (print('PAGEERROR:', e), errs.append(str(e))))

    # Check 20 sampled flights
    iframe_ok = 0
    for i, entry in enumerate(sample20):
        fid = entry["flight_id"]
        yt = entry["youtube_video_id"]
        page.goto(f"{base}/?flight={fid}&proof=1&split=1", wait_until="domcontentloaded")
        page.wait_for_function("() => { const f = document.querySelector('iframe#proof-yt'); return f && f.getAttribute('src'); }", timeout=35000)
        info = page.evaluate("""() => {
            const ifr = document.querySelector('iframe.proof-yt');
            const btn = document.querySelector('#btn-proof');
            const badges = Array.from(document.querySelectorAll('.proof-badge')).map(e => e.textContent);
            const t0 = document.querySelector('#proof-t0');
            return {
                src: ifr ? ifr.getAttribute('src') : null,
                btnHidden: btn ? btn.hidden : null,
                btnText: btn ? btn.textContent : null,
                badges,
                t0Val: t0 ? t0.value : null,
            };
        }""")
        src = info["src"] or ""
        ok_id = f"/embed/{yt}" in src
        ok_btn = (info["btnHidden"] is False) and ("PROOF" in (info["btnText"] or ""))
        ok_meta = bool(info["badges"]) and info["t0Val"] is not None
        if ok_id and ok_btn and ok_meta:
            iframe_ok += 1
        else:
            check(f"sample[{i}] {fid}", False, f"src={src} btnHidden={info['btnHidden']} badges={info['badges']}")
    check(f"20/20 sampled enabled flights load iframe with verified video ID and sync metadata", iframe_ok == 20, f"{iframe_ok}/20")

    # Check PROOF button hidden on unverified flight
    page.goto(f"{base}/?flight=rl-20250208-iot-4-you-and-me", wait_until="domcontentloaded")
    page.wait_for_timeout(3500)
    unv = page.evaluate("() => { const b = document.querySelector('#btn-proof'); const m = document.querySelector('#more-grid [data-proxy=\"btn-proof\"]'); return b ? {hidden: b.hidden, moreHidden: m ? m.hidden : null, text: b.textContent} : null; }")
    check("PROOF button hidden on unverified flight (rl-20250208-iot-4-you-and-me)", unv is not None and unv["hidden"] is True, str(unv))

    # Capture 3 desktop + phone screenshots of newly enabled flights (with real YouTube iframe unstubbed? No, keep stubbed or clean local render so no YouTube bot check!)
    shot_flights = [
        ("f9-20260103-csg-3", "wave1_csg3"),
        ("f9-20250114-transporter-12", "wave2_transporter12"),
        ("f9-20241030-starlink-9-9", "wave3_sl99"),
    ]
    for fid, tag in shot_flights:
        page.goto(f"{base}/?flight={fid}&proof=1&split=1", wait_until="domcontentloaded")
        page.wait_for_function("() => { const f = document.querySelector('iframe#proof-yt'); return f && f.getAttribute('src'); }", timeout=35000)
        page.wait_for_timeout(2000)
        page.screenshot(path=str(SHOT_DIR / f"proof_{tag}_desktop.png"))

    # Phone viewport screenshots for 2 of them
    pctx = browser.new_context(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True)
    ppage = pctx.new_page()
    ppage.route("https://www.youtube.com/iframe_api*", lambda r: r.fulfill(
        status=200,
        content_type="application/javascript",
        body="window.YT={Player:function(el,cfg){this.el=el;this.getCurrentTime=()=>0;this.getPlayerState=()=>2;this.seekTo=()=>{};this.playVideo=()=>{};this.pauseVideo=()=>{};this.mute=()=>{};this.unMute=()=>{};this.isMuted=()=>true;this.setPlaybackRate=()=>{};this.getPlaybackRate=()=>1;this.destroy=()=>{};setTimeout(()=>{if(cfg&&cfg.events&&cfg.events.onReady)cfg.events.onReady({target:this});},50);}};if(window.onYouTubeIframeAPIReady)window.onYouTubeIframeAPIReady();"
    ))
    ppage.route("https://www.youtube-nocookie.com/embed/*", lambda r: r.fulfill(
        status=200,
        content_type="text/html",
        body="<!doctype html><html><body style='margin:0;background:#0a0e14;color:#8ab4f8;display:flex;align-items:center;justify-content:center;height:100vh;font:14px sans-serif'>YouTube Embed Stub</body></html>"
    ))
    for fid, tag in shot_flights[:2]:
        ppage.goto(f"{base}/?flight={fid}&proof=1&split=1", wait_until="domcontentloaded")
        ppage.wait_for_function("() => { const f = document.querySelector('iframe#proof-yt'); return f && f.getAttribute('src'); }", timeout=35000)
        ppage.wait_for_timeout(2000)
        ppage.screenshot(path=str(SHOT_DIR / f"proof_{tag}_phone.png"))
    pctx.close()

    check("no JS pageerrors during 20-flight proof sweep", not errs, "; ".join(errs[:3]))
    browser.close()

if httpd:
    httpd.shutdown()
print(f"RESULT: {len(fails)} failed")
sys.exit(1 if fails else 0)
