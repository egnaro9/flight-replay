#!/usr/bin/env python3
"""BH-88 visual + behavioral verification harness for Flight Replay P0+P1."""
import argparse, http.server, json, math, os, socketserver, threading, time
from PIL import Image, ImageDraw
from playwright.sync_api import sync_playwright

WEBCAST_DIR = "/workspace/bh84/webcast_frames"

SHOTS = [
    # (name, t, webcam_ref_file)
    ("T+25_chase",      25.0,   "c02_chase_mid_T+0019.0.png"),
    ("T+42_onboard",    42.0,   "c03_onboard_mid_T+0047.2.png"),
    ("T+49_onboard",    49.0,   "c03_onboard_mid_T+0047.2.png"),
    ("T+63_chase_maxq", 63.2,   "c04_chase_start_T+0063.2.png"),
    ("T+77_chase_maxq", 76.85,  "c04_chase_mid_T+0076.8.png"),
    ("T+149_onboard",   149.15, "c05_onboard_mid_T+0149.2.png"),
    ("T+409_cue10",     409.4,  "c10_chase_start_T+0409.4.png"),
    ("T+486_onboard",   486.05, "c11_onboard_mid_T+0486.0.png"),
]

def cue_for(cues, t):
    k = cues[0]
    for c in cues:
        if c["t"] <= t:
            k = c
    return k

def start_server(site_dir, port):
    class QuietHandler(http.server.SimpleHTTPRequestHandler):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, directory=site_dir, **kwargs)
        def log_message(self, format, *args):
            pass
    httpd = socketserver.TCPServer(("127.0.0.1", port), QuietHandler)
    th = threading.Thread(target=httpd.serve_forever, daemon=True)
    th.start()
    return httpd

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--site", default="/workspace/bh88/site")
    ap.add_argument("--base", default="")
    ap.add_argument("--out", default="/workspace/bh88/shots")
    ap.add_argument("--tag", default="local")
    ap.add_argument("--port", type=int, default=8788)
    args = ap.parse_args()

    os.makedirs(args.out, exist_ok=True)
    httpd = None
    if not args.base:
        httpd = start_server(args.site, args.port)
        base = f"http://127.0.0.1:{args.port}"
        man = json.load(open(os.path.join(args.site, "verify", "ss15.json")))
    else:
        base = args.base.rstrip("/")
        import urllib.request
        req = urllib.request.Request(base + "/verify/ss15.json", headers={"User-Agent": "Mozilla/5.0"})
        man = json.loads(urllib.request.urlopen(req).read().decode())

    cues = sorted(man["camera_cues"], key=lambda c: c["t"])
    errors = []

    with sync_playwright() as p:
        browser = p.chromium.launch(
            executable_path="/usr/bin/google-chrome",
            args=["--use-gl=swiftshader", "--enable-webgl", "--ignore-gpu-blocklist", "--no-sandbox"],
        )
        page = browser.new_page(viewport={"width": 1280, "height": 720})
        page.on("console", lambda m: errors.append("console:" + m.text) if m.type == "error" else None)
        page.on("pageerror", lambda e: errors.append("pageerror:" + str(e)))

        page.goto(base + "/?flight=ss15&cam=chase&t=0&ui=clean", wait_until="load")
        for _ in range(240):
            if page.evaluate("() => !!(window.__fr && window.__fr.state && window.__fr.state().ready && window.__fr.globe)"):
                break
            page.wait_for_timeout(150)
        page.wait_for_timeout(500)

        sbs_paths = []
        for name, t_sec, ref_file in SHOTS:
            cue = cue_for(cues, t_sec)
            cam_mode = cue["cam"]
            shot = cue.get("shot")
            shot_t0 = cue["t"]
            page.evaluate("""([t, cam, shot, t0]) => {
                const fr = window.__fr;
                fr.pause();
                fr.setCam(cam);
                if (fr.globe.setShot) fr.globe.setShot(shot || null, t0);
                else { fr.globe._shotSpec = shot || null; fr.globe._shotT0 = t0; }
                fr.globe._snap = true;
                fr.seek(t);
            }""", [t_sec, cam_mode, shot, shot_t0])
            page.wait_for_timeout(450)
            # Trigger a couple of RAF frames so SwiftShader settles cleanly
            page.evaluate("() => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)))")
            out_png = os.path.join(args.out, f"{args.tag}_{name}.png")
            page.screenshot(path=out_png)

            # Build side-by-side comparison with real webcast frame
            ref_path = os.path.join(WEBCAST_DIR, ref_file)
            if os.path.exists(ref_path):
                im_real = Image.open(ref_path).convert("RGB").resize((640, 360), Image.Resampling.BILINEAR)
                im_sim = Image.open(out_png).convert("RGB").resize((640, 360), Image.Resampling.BILINEAR)
                sbs = Image.new("RGB", (1280, 384), (14, 14, 18))
                sbs.paste(im_real, (0, 24))
                sbs.paste(im_sim, (640, 24))
                dr = ImageDraw.Draw(sbs)
                dr.text((8, 5), f"REAL WEBCAST ({ref_file})", fill=(220, 230, 245))
                dr.text((648, 5), f"FLIGHT REPLAY 3D ({args.tag} {name}, t={t_sec}s, cam={cam_mode})", fill=(130, 245, 175))
                sbs_path = os.path.join(args.out, f"sbs_{args.tag}_{name}.png")
                sbs.save(sbs_path)
                sbs_paths.append(sbs_path)

        # Build 2-sheet contact grid of all 8 SBS comparisons (4 rows x 1 col each)
        for sheet_idx, chunk in enumerate([sbs_paths[:4], sbs_paths[4:]]):
            if not chunk: continue
            grid = Image.new("RGB", (1280, 384 * len(chunk)), (10, 10, 12))
            for idx, sp in enumerate(chunk):
                grid.paste(Image.open(sp), (0, idx * 384))
            grid.save(os.path.join(args.out, f"grid_{args.tag}_{sheet_idx+1}.png"))

        # Behavioral test 1: Zero ONBOARD shake when playing at T+42
        shake_res = page.evaluate("""() => new Promise((resolve) => {
            const fr = window.__fr, g = fr.globe;
            fr.setCam('onboard');
            fr.seek(42.0);
            fr.play();
            const samples = [];
            let count = 0;
            function step() {
                const cam = g.camera.position;
                const ref = g.simCamPos;
                samples.push(cam.distanceTo(ref));
                if (++count < 12) requestAnimationFrame(step);
                else {
                    fr.pause();
                    resolve({ maxShakeOffset: Math.max(...samples), samples: samples.slice(0, 5) });
                }
            }
            requestAnimationFrame(step);
        })""")
        print("BEHAVIOR_SHAKE:", json.dumps(shake_res))

        # Behavioral test 2: Manual click-drag look-around in ONBOARD
        page.evaluate("() => { window.__fr.pause(); window.__fr.setCam('onboard'); window.__fr.seek(49.0); }")
        page.wait_for_timeout(250)
        before_dir = page.evaluate("() => { const d = new (window.__fr.globe.camera.position.constructor)(); window.__fr.globe.camera.getWorldDirection(d); return [d.x, d.y, d.z]; }")
        page.mouse.move(640, 360)
        page.mouse.down()
        page.mouse.move(780, 290, steps=8)
        page.mouse.up()
        page.wait_for_timeout(250)
        after_dir = page.evaluate("() => { const d = new (window.__fr.globe.camera.position.constructor)(); window.__fr.globe.camera.getWorldDirection(d); return [d.x, d.y, d.z]; }")
        dot = sum(a * b for a, b in zip(before_dir, after_dir))
        drag_deg = math.degrees(math.acos(max(-1.0, min(1.0, dot))))
        print(f"BEHAVIOR_ONBOARD_DRAG: rotated_deg={drag_deg:.2f}")

        # Behavioral test 3: BH-87 Proof Mode (?proof=1) refresh persistence + #btn-audio visible
        page2 = browser.new_page(viewport={"width": 1280, "height": 720})
        page2.on("console", lambda m: errors.append("proof_console:" + m.text) if m.type == "error" else None)
        page2.on("pageerror", lambda e: errors.append("proof_pageerror:" + str(e)))
        page2.goto(base + "/?flight=ss15&proof=1", wait_until="load")
        for _ in range(120):
            if page2.evaluate("() => !!(window.__fr && window.__fr.state && window.__fr.state().ready)"):
                break
            page2.wait_for_timeout(150)
        page2.wait_for_timeout(800)
        proof_check = page2.evaluate("""() => {
            const audioBtn = document.querySelector('#btn-audio');
            const audioRect = audioBtn ? audioBtn.getBoundingClientRect() : null;
            const proofOn = document.body.classList.contains('proof-split') || document.body.classList.contains('proof-open') || !!document.querySelector('.proof-split, #proof-wrap:not([hidden])');
            return {
                urlHasProof: location.search.includes('proof=1'),
                bodyClasses: Array.from(document.body.classList),
                proofActive: proofOn,
                audioBtnExists: !!audioBtn,
                audioBtnVisible: !!(audioRect && audioRect.width > 0 && audioRect.height > 0),
                cacheVer: (document.querySelector('script[src*="app.js"]') || {}).src || '',
            };
        }""")
        print("BEHAVIOR_PROOF_MODE:", json.dumps(proof_check))
        page2.close()
        browser.close()

    if httpd:
        httpd.shutdown()
    print("CONSOLE_ERRORS:", len(errors))
    for e in errors:
        print("  ERR:", e)

if __name__ == "__main__":
    main()
