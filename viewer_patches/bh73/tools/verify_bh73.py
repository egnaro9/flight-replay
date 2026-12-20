import sys, os, json, math, time, threading, http.server, socketserver
from playwright.sync_api import sync_playwright

BASE_URL = sys.argv[1] if len(sys.argv) > 1 else None
PREFIX = sys.argv[2] if len(sys.argv) > 2 else "local"
OUT = "/workspace/bh73"
os.makedirs(OUT, exist_ok=True)

server = None
if not BASE_URL:
    os.chdir("/workspace/flight-replay-pages-deploy")
    class QuietHandler(http.server.SimpleHTTPRequestHandler):
        def log_message(self, format, *args): pass
    socketserver.TCPServer.allow_reuse_address = True
    server = socketserver.TCPServer(("127.0.0.1", 0), QuietHandler)
    port = server.server_address[1]
    t = threading.Thread(target=server.serve_forever, daemon=True)
    t.start()
    BASE_URL = f"http://127.0.0.1:{port}"

print(f"Testing {BASE_URL} (prefix={PREFIX})")

def wait_ready(pg, want_flight=None, timeout_s=60):
    t0 = time.time()
    while time.time() - t0 < timeout_s:
        st = pg.evaluate("() => window.__fr && window.__fr.globe ? window.__fr.state() : null")
        if st and st.get("ready") and (want_flight is None or st.get("flight") == want_flight):
            return st
        pg.wait_for_timeout(250)
    raise TimeoutError(f"wait_ready timed out (want_flight={want_flight})")

def settle(pg, n=4, dt=0.15):
    for _ in range(n):
        pg.evaluate(f"window.__fr.step({dt})")
        pg.wait_for_timeout(80)

FREE_PROBE = """() => {
  const g = window.__fr.globe;
  const cam = g.camera;
  cam.updateMatrixWorld();
  const V = cam.position.constructor;
  const p = g.lastP.clone();
  const ndc = p.clone().project(cam);
  const rad = cam.position.clone().normalize();
  const camRight = new V(1, 0, 0).applyQuaternion(cam.quaternion);
  const camUp = new V(0, 1, 0).applyQuaternion(cam.quaternion);
  const rollSin = camRight.dot(rad);
  const st = g.getFreeState ? g.getFreeState() : null;
  const cineOn = document.getElementById('btn-cine')?.classList.contains('on');
  const hint = document.getElementById('free-hint');
  const hintVis = hint && !hint.hidden;
  return {
    pos: cam.position.toArray().map(x => +x.toFixed(5)),
    len: +cam.position.length().toFixed(5),
    altKm: +((cam.position.length() - 1) * 6371).toFixed(2),
    ndc: [+ndc.x.toFixed(3), +ndc.y.toFixed(3), +ndc.z.toFixed(3)],
    rollSin: +rollSin.toFixed(4),
    upDotRad: +camUp.dot(rad).toFixed(4),
    cineOn: !!cineOn,
    hintVis: !!hintVis,
    hintText: hint ? hint.textContent : '',
    fx: st,
    t: +window.__fr.state().t.toFixed(2),
    camMode: window.__fr.state().camMode
  };
}"""

STAGING_PROBE = """() => {
  const g = window.__fr.globe;
  const r = g.simRig;
  if (!r) return null;
  const V = g.camera.position.constructor;
  const f = r.first, u = r.upper;
  const fp = f.group.position, up = u.group.position;
  const fn = new V(0, 1, 0).applyQuaternion(f.group.quaternion);
  const upv = fp.clone().normalize();
  const noseElev = Math.asin(Math.max(-1, Math.min(1, fn.dot(upv)))) * 180 / Math.PI;
  const H = f.height;
  const dist = up.clone().sub(fp).length();
  return {
    t: +window.__fr.state().t.toFixed(1),
    fvis: f.group.visible,
    fplume: f.plume.group.visible,
    fplumeScaleY: +f.plume.group.scale.y.toFixed(2),
    uplume: u.plume.group.visible,
    uplumeScaleY: +u.plume.group.scale.y.toFixed(2),
    dist_H: +(dist / H).toFixed(2),
    dist_km: +(dist * 6371).toFixed(1),
    fAlt_km: +((fp.length() - 1) * 6371).toFixed(1),
    fNoseElev: +noseElev.toFixed(1),
  };
}"""

results = {"errors": [], "console_errors": [], "free": {}, "staging": [], "split": {}, "dropdown": {}, "mobile": {}}

with sync_playwright() as p:
    b = p.chromium.launch(
        executable_path="/usr/bin/google-chrome",
        args=["--use-gl=swiftshader", "--enable-webgl", "--ignore-gpu-blocklist", "--enable-unsafe-swiftshader"]
    )
    pg = b.new_page(viewport={"width": 1280, "height": 800})
    pg.on("pageerror", lambda e: results["errors"].append(str(e)))
    pg.on("console", lambda m: results["console_errors"].append(m.text) if m.type == "error" else None)

    pg.goto(f"{BASE_URL}/?flight=ss15&capture=1&autoplay=0", wait_until="load")
    wait_ready(pg)
    pg.evaluate("window.__fr.pause()")
    settle(pg, 3, 0.05)

    # ===== 4. GROUPED FLIGHT DROPDOWN =====
    dd = pg.evaluate("""() => {
      const sel = document.getElementById('flight-select');
      const groups = [...sel.querySelectorAll('optgroup')].map(og => ({
        label: og.label,
        count: og.querySelectorAll('option').length,
        first: og.querySelector('option')?.textContent || '',
        firstVal: og.querySelector('option')?.value || '',
      }));
      const allOpts = [...sel.querySelectorAll('option')].map(o => o.textContent);
      const hasDash = allOpts.some(t => t.includes('\u2014') || t.includes('\u2013'));
      return { groupCount: groups.length, totalOpts: allOpts.length, hasDash, groups };
    }""")
    results["dropdown"] = dd
    print("DROPDOWN:", json.dumps(dd["groups"][:6]))

    # ===== 1. FREE MODE CHECKS =====
    entry_checks = []
    for prev_cam in ("globe", "chase", "onboard", "pad"):
        pg.evaluate("window.__fr.seek(150)")
        pg.evaluate(f"window.__fr.setCam('{prev_cam}')")
        settle(pg, 3, 0.1)
        pg.evaluate("window.__fr.setCam('free')")
        settle(pg, 6, 0.12)
        pr = pg.evaluate(FREE_PROBE)
        entry_checks.append({"from": prev_cam, "rollSin": pr["rollSin"], "ndc": pr["ndc"], "cineOn": pr["cineOn"], "hintVis": pr["hintVis"]})
    results["free"]["entries"] = entry_checks
    pg.screenshot(path=f"{OUT}/{PREFIX}_free_entry.png")

    # Orbit drag test (200px left-drag)
    before_orb = pg.evaluate(FREE_PROBE)
    pg.mouse.move(640, 400)
    pg.mouse.down(button="left")
    pg.mouse.move(840, 430, steps=10)
    pg.mouse.up(button="left")
    settle(pg, 4, 0.1)
    after_orb = pg.evaluate(FREE_PROBE)
    pos_delta = math.sqrt(sum((a - b)**2 for a, b in zip(before_orb["pos"], after_orb["pos"])))
    results["free"]["orbit"] = {
        "posDelta": round(pos_delta, 5),
        "distBefore": round(before_orb["fx"]["dist"], 5),
        "distAfter": round(after_orb["fx"]["dist"], 5),
        "rollSin": after_orb["rollSin"],
        "ndc": after_orb["ndc"],
    }

    # Right-drag pan -> follow off, then F -> follow on
    pg.mouse.move(640, 400)
    pg.mouse.down(button="right")
    pg.mouse.move(780, 460, steps=8)
    pg.mouse.up(button="right")
    settle(pg, 3, 0.1)
    after_pan = pg.evaluate(FREE_PROBE)
    pg.keyboard.press("f")
    settle(pg, 6, 0.12)
    after_f = pg.evaluate(FREE_PROBE)
    results["free"]["pan_and_f"] = {
        "followAfterPan": after_pan["fx"]["follow"],
        "hintAfterPan": after_pan["hintText"],
        "followAfterF": after_f["fx"]["follow"],
        "ndcAfterF": after_f["ndc"],
    }

    # R key in FREE must NOT reset replay clock S.t
    t_before_r = pg.evaluate("window.__fr.state().t")
    pg.keyboard.press("r")
    settle(pg, 4, 0.1)
    t_after_r = pg.evaluate("window.__fr.state().t")
    results["free"]["key_r"] = {"tBefore": round(t_before_r, 2), "tAfter": round(t_after_r, 2), "clockPreserved": abs(t_before_r - t_after_r) < 0.5}

    # Wheel zoom smooth delta-proportional + planet spin at dist ~10 R
    d0 = pg.evaluate("window.__fr.globe.getFreeState().targetDist")
    pg.mouse.move(640, 400)
    pg.mouse.wheel(0, -100)
    settle(pg, 3, 0.1)
    d1 = pg.evaluate("window.__fr.globe.getFreeState().targetDist")
    # Zoom out to planet scale (dist = 8 R) and spin
    pg.evaluate("window.__fr.globe._fx.dist = 8; window.__fr.globe._fx.targetDist = 8;")
    settle(pg, 3, 0.1)
    p_spin0 = pg.evaluate(FREE_PROBE)
    pg.mouse.move(640, 400)
    pg.mouse.down(button="left")
    pg.mouse.move(340, 400, steps=12)
    pg.mouse.up(button="left")
    settle(pg, 4, 0.1)
    p_spin1 = pg.evaluate(FREE_PROBE)
    v0 = [x / p_spin0["len"] for x in p_spin0["pos"]]
    v1 = [x / p_spin1["len"] for x in p_spin1["pos"]]
    spin_deg = math.degrees(math.acos(max(-1, min(1, sum(a*b for a, b in zip(v0, v1))))))
    results["free"]["zoom_and_spin"] = {
        "wheelInRatio": round(d1 / d0, 4),
        "planetSpinDeg": round(spin_deg, 1),
        "planetS": round(p_spin1["fx"]["s"], 2),
        "rollSin": p_spin1["rollSin"],
    }
    pg.screenshot(path=f"{OUT}/{PREFIX}_free_planet_spin.png")

    # Key 5 selects FREE from GLOBE
    pg.evaluate("window.__fr.setCam('globe')")
    settle(pg, 2, 0.05)
    pg.keyboard.press("5")
    settle(pg, 3, 0.05)
    results["free"]["key_5_mode"] = pg.evaluate("window.__fr.state().camMode")

    # ===== 2. BH-70 STAGING PROBE =====
    pg.evaluate("window.__fr.setCam('chase')")
    staging_ts = [139, 145, 150, 155, 160, 165, 170, 175, 176, 177, 178, 180, 185, 190, 210, 220, 330, 350, 370, 380, 400]
    for ts in staging_ts:
        pg.evaluate(f"window.__fr.seek({ts})")
        settle(pg, 3, 0.05)
        row = pg.evaluate(STAGING_PROBE)
        results["staging"].append(row)
        if ts in (145, 165, 177, 380):
            pg.screenshot(path=f"{OUT}/{PREFIX}_staging_T{ts}.png")

    # ===== 3. 50/50 SPLIT-SCREEN + DRAGGABLE DIVIDER + DETAILS DRAWER =====
    pg.evaluate("window.__fr.seek(145)")
    pg.evaluate("window.__fr.setCam('chase')")
    pg.click("#btn-proof")
    pg.wait_for_timeout(600)
    settle(pg, 3, 0.05)

    sp50 = pg.evaluate("""() => {
      const pp = document.getElementById('proof-panel').getBoundingClientRect();
      const app = document.getElementById('app').getBoundingClientRect();
      const st = document.querySelector('#proof-panel .proof-stage')?.getBoundingClientRect();
      const det = document.getElementById('proof-details');
      const div = document.getElementById('split-divider').getBoundingClientRect();
      return {
        panelW: Math.round(pp.width), appW: Math.round(app.width), vw: window.innerWidth,
        stageW: st ? Math.round(st.width) : 0,
        detailsOpenDefault: det ? det.open : null,
        divX: Math.round(div.left + div.width / 2),
      };
    }""")
    pg.screenshot(path=f"{OUT}/{PREFIX}_split_5050.png")

    # Drag divider to ~35% (448px)
    div_x = sp50["divX"]
    pg.mouse.move(div_x, 400)
    pg.mouse.down(button="left")
    pg.mouse.move(448, 400, steps=10)
    pg.mouse.up(button="left")
    pg.wait_for_timeout(200)
    w_35 = pg.evaluate("Math.round(document.getElementById('proof-panel').getBoundingClientRect().width)")

    # Drag divider to ~65% (832px)
    pg.mouse.move(w_35, 400)
    pg.mouse.down(button="left")
    pg.mouse.move(832, 400, steps=10)
    pg.mouse.up(button="left")
    pg.wait_for_timeout(200)
    w_65 = pg.evaluate("Math.round(document.getElementById('proof-panel').getBoundingClientRect().width)")
    pg.screenshot(path=f"{OUT}/{PREFIX}_split_drag65.png")

    # Double-click divider -> reset to 50% (640px)
    pg.mouse.dblclick(w_65, 400)
    pg.wait_for_timeout(200)
    w_reset = pg.evaluate("Math.round(document.getElementById('proof-panel').getBoundingClientRect().width)")

    # Toggle DETAILS drawer
    pg.click("#proof-details > summary")
    pg.wait_for_timeout(200)
    det_after = pg.evaluate("document.getElementById('proof-details').open")
    pg.screenshot(path=f"{OUT}/{PREFIX}_split_details_open.png")

    results["split"] = {
        "default": sp50,
        "drag35W": w_35,
        "drag65W": w_65,
        "dblClickResetW": w_reset,
        "detailsAfterClick": det_after,
    }

    # Test switching flight via grouped dropdown
    pg.click("#proof-exit-split")
    pg.wait_for_timeout(200)
    pg.select_option("#flight-select", "bo_newglenn_ng2")
    wait_ready(pg, "bo_newglenn_ng2", 30)
    results["dropdown"]["switchedFlight"] = pg.evaluate("window.__fr.state().flight")

    pg.close()
    print("Desktop checks done, starting mobile 360x595...", flush=True)
    # ===== 5. MOBILE 360x595 (BH-71 Report Accuracy scroll) + 740x360 =====
    mpg = b.new_page(viewport={"width": 360, "height": 595})
    mpg.on("pageerror", lambda e: results["errors"].append("mobile360: " + str(e)))
    mpg.on("console", lambda m: results["console_errors"].append("mobile360: " + m.text) if m.type == "error" else None)
    mpg.goto(f"{BASE_URL}/?flight=ss15&capture=1&autoplay=0", wait_until="load")
    wait_ready(mpg)
    mpg.evaluate("window.__fr.pause()")
    # Open Source Proof via MORE or direct proofApi
    mpg.evaluate("window.__fr.proof.open('video')")
    mpg.wait_for_timeout(500)
    mpg.click("#proof-report")
    mpg.wait_for_timeout(600)
    fb_rect = mpg.evaluate("""() => {
      const ctx = document.querySelector('#proof-panel .fb-ctx');
      const r = ctx ? ctx.getBoundingClientRect() : null;
      const head = document.querySelector('#proof-panel .proof-head')?.getBoundingClientRect();
      return {
        ctxTop: r ? Math.round(r.top) : null,
        ctxBottom: r ? Math.round(r.bottom) : null,
        headBottom: head ? Math.round(head.bottom) : null,
        ctxText: ctx ? ctx.textContent : '',
        vh: window.innerHeight
      };
    }""")
    mpg.screenshot(path=f"{OUT}/{PREFIX}_mobile_360_feedback.png")

    mpg.close()
    print("Mobile 360 done, starting landscape 740x360...", flush=True)
    # Mobile landscape 740x360 split
    lpg = b.new_page(viewport={"width": 740, "height": 360})
    lpg.on("pageerror", lambda e: results["errors"].append("mobile740: " + str(e)))
    lpg.goto(f"{BASE_URL}/?flight=ss15&capture=1&autoplay=0&split=1", wait_until="domcontentloaded")
    wait_ready(lpg)
    lpg.wait_for_timeout(400)
    l_split = lpg.evaluate("""() => ({
      panelW: Math.round(document.getElementById('proof-panel').getBoundingClientRect().width),
      appW: Math.round(document.getElementById('app').getBoundingClientRect().width),
      vw: window.innerWidth
    })""")
    lpg.screenshot(path=f"{OUT}/{PREFIX}_mobile_740_split.png")

    results["mobile"] = {"fb360": fb_rect, "landscape740": l_split}
    lpg.close()
    b.close()

if server:
    server.shutdown()

out_json = f"{OUT}/{PREFIX}_results.json"
with open(out_json, "w") as f:
    json.dump(results, f, indent=2)
print("SAVED:", out_json)
print("ERRORS:", len(results["errors"]), "CONSOLE_ERRORS:", len(results["console_errors"]))
