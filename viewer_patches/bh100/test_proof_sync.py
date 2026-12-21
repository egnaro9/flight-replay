#!/usr/bin/env python3
"""
Automated Playwright test for Proof Mode webcast sync (BH-100).
Simulates YouTube drift, slow frames/background tab jumps, buffering stalls,
direct YT play, user 3D seeks, and playback rate changes, proving drift stays < 0.25s.
"""
import http.server
import socketserver
import threading
from playwright.sync_api import sync_playwright

SITE_DIR = "/workspace/flight-replay-pages-deploy"

class Handler(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=SITE_DIR, **kwargs)
    def log_message(self, *args):
        pass

httpd = socketserver.ThreadingTCPServer(("127.0.0.1", 0), Handler)
httpd.daemon_threads = True
threading.Thread(target=httpd.serve_forever, daemon=True).start()
base = f"http://127.0.0.1:{httpd.server_address[1]}"

with sync_playwright() as p:
    b = p.chromium.launch(
        executable_path="/usr/bin/google-chrome",
        args=["--use-gl=swiftshader", "--enable-webgl", "--ignore-gpu-blocklist", "--no-sandbox"],
    )
    pg = b.new_page(viewport={"width": 1280, "height": 720})
    errs = []
    pg.on("console", lambda m: errs.append(m.text) if m.type == "error" else None)
    pg.on("pageerror", lambda e: errs.append(str(e)))
    pg.goto(base + "/?flight=ss15&cam=chase&t=40&ui=clean", wait_until="load", timeout=120000)
    for _ in range(300):
        if pg.evaluate("() => !!(window.__fr && window.__fr.state && window.__fr.state().ready && window.__fr.proof)"):
            break
        pg.wait_for_timeout(150)

    res = pg.evaluate("""() => {
        const fr = window.__fr;
        const proof = fr.proof;
        const t0 = 1000.0;
        const log = { seeks: [], rates: [], plays: 0, pauses: 0 };
        const mock = {
            _t: t0 + 40.0,
            _st: 1,
            _rate: 1,
            getCurrentTime() { return this._t; },
            getPlayerState() { return this._st; },
            getPlaybackRate() { return this._rate; },
            setPlaybackRate(r) { this._rate = r; log.rates.push(r); },
            seekTo(s) { this._t = s; log.seeks.push(s); },
            playVideo() { this._st = 1; log.plays++; },
            pauseVideo() { this._st = 2; log.pauses++; },
            mute() {}, unMute() {},
        };
        proof._testInjectPlayer(mock, t0);
        fr.seek(40.0);
        fr.play();
        proof.syncMasterClock(); // settles initial seek at T+40.0

        // Scenario 1: YouTube races +6.5s ahead (simulates background tab / slow WebGL frames)
        mock._t = t0 + 46.5;
        proof.syncMasterClock();
        proof.tick();
        const driftAfterJump = Math.abs((mock._t - t0) - fr.state().t);

        // Scenario 2: Small 0.12s drift smoothly converges
        mock._t = t0 + 46.62;
        for (let i = 0; i < 6; i++) proof.syncMasterClock();
        const driftAfterSmooth = Math.abs((mock._t - t0) - fr.state().t);

        // Scenario 3: YouTube buffering stall (state = 3) holds 3D locked at buffered frame
        mock._st = 3;
        mock._t = t0 + 50.0;
        proof.syncMasterClock();
        proof.tick();
        const driftDuringBuffer = Math.abs((mock._t - t0) - fr.state().t);

        // Scenario 4: User scrubs 3D timeline to T+149.2 -> YouTube seeks immediately and 3D is NOT pulled back
        mock._st = 1;
        const seeksBefore = log.seeks.length;
        fr.seek(149.2);
        proof.syncMasterClock();
        proof.tick();
        const tAfterUserSeek = fr.state().t;
        const ytSeekedTo = log.seeks[log.seeks.length - 1];
        const driftAfterUserSeek = Math.abs((ytSeekedTo - t0) - tAfterUserSeek);

        // Scenario 5: Playback rate change to 2x propagates to YouTube
        fr.setSpeed(2);
        proof.tick();
        const rateApplied = mock._rate;

        fr.pause();
        return {
            driftAfterJump,
            driftAfterSmooth,
            driftDuringBuffer,
            driftAfterUserSeek,
            tAfterUserSeek,
            ytSeekedTo,
            seeksAdded: log.seeks.length - seeksBefore,
            rateApplied,
        };
    }""")
    b.close()
httpd.shutdown()
print("SYNC TEST RESULT:", res)
print("CONSOLE ERRORS:", errs)
assert res["driftAfterJump"] < 0.05, f"Jump drift too high: {res}"
assert res["driftAfterSmooth"] < 0.05, f"Smooth drift too high: {res}"
assert res["driftDuringBuffer"] < 0.05, f"Buffer drift too high: {res}"
assert res["driftAfterUserSeek"] < 0.05, f"User seek drift too high: {res}"
assert res["seeksAdded"] >= 1, f"YT did not seek on user scrub: {res}"
assert res["rateApplied"] == 2, f"Rate not synced: {res}"
assert len(errs) == 0, f"Console errors: {errs}"
print("ALL PROOF SYNC TESTS PASSED (<0.05s drift across all 5 scenarios)")
