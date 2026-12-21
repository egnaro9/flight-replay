#!/usr/bin/env python3
"""
Render fresh 3D frames for Starship Flight 15 (ss15) using the active verify/ss15.json
camera cues and composite side-by-side comparison plates against real SpaceX webcast frames.
"""
import http.server
import json
import os
import socketserver
import sys
import threading
from PIL import Image, ImageDraw
from playwright.sync_api import sync_playwright

SITE_DIR = "/workspace/flight-replay-pages-deploy"
BH88_SHOTS = "/workspace/flight-replay/viewer_patches/bh88/shots"
DEFAULT_OUT = "/workspace/flight-replay/viewer_patches/bh100/shots"

TARGETS = [
    {"name": "T+0_pad", "t": 0.0, "ref": None},
    {"name": "T+15_pad", "t": 15.0, "ref": None},
    {"name": "T+25_chase", "t": 25.0, "ref": "sbs_live_T+25_chase.png", "ref_label": "REAL WEBCAST (T+19)"},
    {"name": "T+42_onboard", "t": 42.0, "ref": "sbs_live_T+42_onboard.png", "ref_label": "REAL WEBCAST (T+48)"},
    {"name": "T+48_onboard", "t": 48.0, "ref": "sbs_live_T+42_onboard.png", "ref_label": "REAL WEBCAST (T+48)"},
    {"name": "T+63_chase", "t": 63.2, "ref": "sbs_live_T+63_chase_maxq.png", "ref_label": "REAL WEBCAST (T+63)"},
    {"name": "T+140_onboard", "t": 140.0, "ref": None},
    {"name": "T+149_onboard", "t": 149.2, "ref": "sbs_live_T+149_onboard.png", "ref_label": "REAL WEBCAST (T+149)"},
    {"name": "T+409_splash", "t": 409.4, "ref": "sbs_live_T+409_cue10.png", "ref_label": "REAL WEBCAST (T+409)"},
    {"name": "T+486_onboard", "t": 486.0, "ref": "sbs_live_T+486_onboard.png", "ref_label": "REAL WEBCAST (T+486)"},
]


def find_cue(cues, t):
    chosen = None
    for c in cues:
        if c.get("t", 1e9) <= t:
            chosen = c
    return chosen


def make_plate(ref_path, sim_path, out_path, left_label, right_label):
    ref_full = Image.open(ref_path).convert("RGB")
    # bh88 sbs_live_*.png is 1280x384: 24px header, left 640x360 is real webcast
    ref_crop = ref_full.crop((0, 24, 640, 384)).resize((640, 360), Image.Resampling.LANCZOS)
    sim_full = Image.open(sim_path).convert("RGB")
    sim_crop = sim_full.resize((640, 360), Image.Resampling.LANCZOS)

    plate = Image.new("RGB", (1280, 388), (12, 14, 18))
    draw = ImageDraw.Draw(plate)
    draw.text((10, 7), left_label, fill=(235, 240, 245))
    draw.text((650, 7), right_label, fill=(130, 235, 160))
    plate.paste(ref_crop, (0, 28))
    plate.paste(sim_crop, (640, 28))
    plate.save(out_path)


def main():
    out_dir = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_OUT
    os.makedirs(out_dir, exist_ok=True)
    raw_dir = os.path.join(out_dir, "raw")
    os.makedirs(raw_dir, exist_ok=True)

    with open(os.path.join(SITE_DIR, "verify/ss15.json"), "r", encoding="utf-8") as f:
        man = json.load(f)
    cues = sorted(man.get("camera_cues", []), key=lambda x: x["t"])

    class Handler(http.server.SimpleHTTPRequestHandler):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, directory=SITE_DIR, **kwargs)

        def log_message(self, *args):
            pass

    httpd = socketserver.ThreadingTCPServer(("127.0.0.1", 0), Handler)
    httpd.daemon_threads = True
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{httpd.server_address[1]}"

    errs = []
    plates = []
    with sync_playwright() as p:
        browser = p.chromium.launch(
            executable_path="/usr/bin/google-chrome",
            args=[
                "--use-gl=swiftshader",
                "--enable-webgl",
                "--ignore-gpu-blocklist",
                "--no-sandbox",
            ],
        )
        page = browser.new_page(viewport={"width": 1280, "height": 720})
        page.on("console", lambda m: errs.append(m.text) if m.type == "error" else None)
        page.on("pageerror", lambda e: errs.append(str(e)))

        page.goto(base + "/?flight=ss15&cam=chase&t=0&ui=clean", wait_until="load", timeout=120000)
        for _ in range(400):
            if page.evaluate("() => !!(window.__fr && window.__fr.state && window.__fr.state().ready && window.__fr.globe)"):
                break
            page.wait_for_timeout(150)
        page.wait_for_timeout(1200)

        for item in TARGETS:
            t = item["t"]
            cue = find_cue(cues, t)
            cam = cue["cam"] if cue else "pad"
            shot = cue.get("shot") if cue else None
            cue_t = cue["t"] if cue else 0
            page.evaluate(
                """([t, cam, shot, cueT]) => {
                    const fr = window.__fr;
                    fr.pause();
                    fr.setCam(cam);
                    if (fr.globe.setShot) fr.globe.setShot(shot, cueT || 0);
                    fr.globe._snap = true;
                    fr.seek(t);
                }""",
                [t, cam, shot, cue_t],
            )
            page.wait_for_timeout(900)
            page.evaluate("() => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)))")
            raw_path = os.path.join(raw_dir, f"{item['name']}.png")
            page.screenshot(path=raw_path)
            print(f"Rendered {item['name']} (t={t}, cam={cam})")

            if item["ref"]:
                ref_path = os.path.join(BH88_SHOTS, item["ref"])
                plate_path = os.path.join(out_dir, f"plate_{item['name']}.png")
                make_plate(
                    ref_path,
                    raw_path,
                    plate_path,
                    item["ref_label"],
                    f"FLIGHT REPLAY 3D (T+{t:.1f}s cam={cam})",
                )
                plates.append(plate_path)

        browser.close()

    httpd.shutdown()
    print(f"DONE plates={len(plates)} console_errors={len(errs)}")
    if errs:
        print("ERRORS:", errs[:10])


if __name__ == "__main__":
    main()
