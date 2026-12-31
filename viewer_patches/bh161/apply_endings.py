#!/usr/bin/env python3
"""Idempotent apply script for Flight Replay real endings (BH-142).

Usage:
    apply_endings.py <tree> <build-tag>

Writes data/endings.json (leaving all data/*.json flight files byte-identical),
patches app.js, globe.js, hud.js, and style.css with reversible ENDINGS markers,
and bumps cache-busting ?v=<build-tag> references. Leaves the shuttle family
to apply_shuttle_orbit.py so the scripts compose in either order.
"""
import base64
import json
import os
import re
import sys

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
CATALOG_PATH = os.path.join(SCRIPT_DIR, "endings_catalog.json")


def die(msg):
    sys.stderr.write("ERROR: " + msg + "\n")
    sys.exit(1)


def read_text(path):
    with open(path, "r", encoding="utf-8") as f:
        return f.read()


def write_text(path, text):
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


# ---------------------------------------------------------------------------
# Reversible marker patching (JS // and CSS /* */)
# ---------------------------------------------------------------------------

JS_BLOCK_RE = re.compile(
    r"// ENDINGS BEGIN ([A-Za-z0-9_-]+) ([A-Za-z0-9+/=]+)\n.*?// ENDINGS END \1\n",
    re.S,
)
CSS_BLOCK_RE = re.compile(
    r"/\* ENDINGS BEGIN ([A-Za-z0-9_-]+) ([A-Za-z0-9+/=]*) \*/\n.*?/\* ENDINGS END \1 \*/\n",
    re.S,
)


def restore_js(text):
    def repl(m):
        return base64.b64decode(m.group(2)).decode("utf-8")
    return JS_BLOCK_RE.sub(repl, text)


def restore_css(text):
    def repl(m):
        return base64.b64decode(m.group(2)).decode("utf-8")
    return CSS_BLOCK_RE.sub(repl, text)


def patch_js(text, name, anchor, replacement):
    cnt = text.count(anchor)
    if cnt != 1:
        die(f"JS patch '{name}' expected 1 match for anchor, found {cnt}: {anchor[:80]!r}")
    b64 = base64.b64encode(anchor.encode("utf-8")).decode("ascii")
    block = f"// ENDINGS BEGIN {name} {b64}\n{replacement}// ENDINGS END {name}\n"
    return text.replace(anchor, block, 1)


def append_css(text, name, css_body):
    b64 = base64.b64encode(b"").decode("ascii")
    if not text.endswith("\n"):
        text += "\n"
    return text + f"/* ENDINGS BEGIN {name} {b64} */\n{css_body}/* ENDINGS END {name} */\n"


# ---------------------------------------------------------------------------
# Patch definitions
# ---------------------------------------------------------------------------

def patch_app_js(text):
    text = restore_js(text)

    # 1. State fields
    text = patch_js(
        text,
        "state",
        "  index: [], flight: null, t: 0, playing: false, ended: false, ready: false,\n",
        "  index: [], flight: null, t: 0, playing: false, ended: false, ready: false,\n"
        "  endings: {}, epilogue: -1, preEpilogueCam: null, endDismissed: false,\n",
    )

    # 2. Attach ending and booster landing event in normalize()
    text = patch_js(
        text,
        "normalize-ending",
        "    vehicles, byId, first, upper, events, stagingT, tStart, tEnd,\n",
        "    ending: (() => {\n"
        "      const fid = (entry && entry.name) || meta.name || ''; const isCatchLeg = !!(meta.catch_leg || meta.segment === 'ship_reentry_catch' || Q.get('leg') === 'catch'); const end = isCatchLeg ? { type: 'caught', headline: 'SHIP CAUGHT', detail: 'Ship 43 caught by the launch tower arms at Starbase Pad, Texas (T+22:31:21).', source: 'Webcast overlay (SpaceX Starship Flight 16)', source_kind: 'webcast' } : ((family !== 'shuttle' && S.endings) ? (S.endings[fid] || null) : null);\n"
        "      if (end && end.booster_ending && isNum(end.booster_ending.t)) {\n"
        "        const be = end.booster_ending;\n"
        "        const hasBe = events.some((e) => (e.key === 'landing' || e.key === 'splashdown' || e.key === 'catch') && (!e.vid || e.vid === be.vehicle));\n"
        "        if (!hasBe && be.t >= tStart && be.t <= tEnd) {\n"
        "          const k = be.type === 'catch' ? 'catch' : (be.type === 'splashdown' ? 'splashdown' : 'landing');\n"
        "          const sh = be.type === 'catch' ? 'CATCH' : (be.type === 'splashdown' ? 'SPLASHDOWN' : 'LANDED');\n"
        "          events.push({ key: k, label: be.label, title: be.label, short: sh, t: be.t, value: null, veh: byId[be.vehicle] || null, vid: be.vehicle, bound: null });\n"
        "          events.sort((a, b) => a.t - b.t);\n"
        "        }\n"
        "      }\n"
        "      return end;\n"
        "    })(),\n"
        "    vehicles, byId, first, upper, events, stagingT, tStart, tEnd,\n",
    )

    # 3. Reset epilogue on seek
    text = patch_js(
        text,
        "seek-reset",
        "  S.t = clamp(t, F.tStart, F.tEnd);\n"
        "  S.ended = false;\n"
        "  hud.hideEnd();\n",
        "  S.t = clamp(t, F.tStart, F.tEnd);\n"
        "  S.ended = false;\n"
        "  if (S.t < F.tEnd - 0.5) {\n"
        "    S.epilogue = -1; S.endDismissed = false;\n"
        "    if (S.preEpilogueCam) { const pc = S.preEpilogueCam; S.preEpilogueCam = null; setCamMode(pc, false); }\n"
        "  }\n"
        "  hud.hideEnd();\n",
    )

    # 4. Epilogue progression & end trigger in frameBody()
    text = patch_js(
        text,
        "frame-epilogue",
        "    if (done) {\n"
        "      S.playing = false; S.ended = true;\n"
        "      hud.setPlaying(false); hud.showEnd(F, S.wall);\n"
        "    }\n"
        "  }\n"
        "  if (proofApi && proofApi.syncMasterClock) proofApi.syncMasterClock();\n"
        "  const snap = {\n"
        "    t: S.t, dt, wall: S.wall, playing: S.playing, speed: S.speed,\n"
        "    active: activeVehicle(), follow: S.follow, intro: S.intro,\n"
        "  };\n",
        "    if (done) {\n"
        "      S.playing = false; S.ended = true; S.endDismissed = false;\n"
        "      if (F.ending) {\n"
        "        S.epilogue = 0;\n"
        "        if (F.ending.type === 'orbit' && S.camMode !== 'globe') { S.preEpilogueCam = S.camMode; setCamMode('globe', false); }\n"
        "      }\n"
        "      hud.setPlaying(false); hud.showEnd(F, S.wall);\n"
        "    }\n"
        "  }\n"
        "  if (!S.playing && F.ending && S.t >= F.tEnd - 1e-3 && !S.endDismissed) {\n"
        "    if (S.epilogue < 0) {\n"
        "      S.ended = true; S.epilogue = 0;\n"
        "      if (F.ending.type === 'orbit' && S.camMode !== 'globe') { S.preEpilogueCam = S.camMode; setCamMode('globe', false); }\n"
        "      hud.showEnd(F, S.wall);\n"
        "    }\n"
        "  }\n"
        "  if (S.epilogue >= 0 && S.epilogue < 1) S.epilogue = Math.min(1, S.epilogue + dt / 2.6);\n"
        "  if (proofApi && proofApi.syncMasterClock) proofApi.syncMasterClock();\n"
        "  const snap = {\n"
        "    t: S.t, dt, wall: S.wall, playing: S.playing, speed: S.speed,\n"
        "    active: activeVehicle(), follow: S.follow, intro: S.intro, epilogue: S.epilogue,\n"
        "  };\n",
    )

    # 5. Reset epilogue when loading a new flight
    text = patch_js(
        text,
        "load-reset",
        "  S.follow = null; S.ended = false;\n",
        "  S.follow = null; S.ended = false; S.epilogue = -1; S.endDismissed = false; S.preEpilogueCam = null;\n",
    )

    # 6. Expose ending & showEnding helper on window.__fr
    text = patch_js(
        text,
        "fr-api",
        "  step: (dt) => new Promise((r) => { pendingDt += +dt; stepWaiters.push(r); }),\n"
        "  state: () => {\n"
        "    const F = S.flight;\n"
        "    return {\n"
        "      ready: S.ready, flight: F ? F.name : null, t: S.t, playing: S.playing, speed: S.speed, ended: S.ended,\n",
        "  showEnding: () => {\n"
        "    const F = S.flight; if (!F) return;\n"
        "    S.playing = false; S.t = F.tEnd; S.ended = true; S.endDismissed = false;\n"
        "    if (F.ending) {\n"
        "      S.epilogue = 1;\n"
        "      if (F.ending.type === 'orbit' && S.camMode !== 'globe') { S.preEpilogueCam = S.camMode; setCamMode('globe', false); }\n"
        "    }\n"
        "    hud.setPlaying(false); hud.showEnd(F, S.wall);\n"
        "  },\n"
        "  _dismissEnd: () => { S.endDismissed = true; },\n"
        "  step: (dt) => new Promise((r) => { pendingDt += +dt; stepWaiters.push(r); }),\n"
        "  state: () => {\n"
        "    const F = S.flight;\n"
        "    return {\n"
        "      ready: S.ready, flight: F ? F.name : null, t: S.t, playing: S.playing, speed: S.speed, ended: S.ended,\n"
        "      epilogue: S.epilogue, ending: F ? (F.ending || null) : null,\n",
    )

    # 7. Fetch data/endings.json alongside data/index.json in boot()
    text = patch_js(
        text,
        "boot-load",
        "  let index, verifyDoc = null;\n"
        "  try {\n"
        "    [index, verifyDoc] = await Promise.all([\n"
        "      fetchJSON('data/index.json'),\n"
        "      fetchJSON('verify/index.json').catch(() => null),\n"
        "    ]);\n",
        "  let index, verifyDoc = null, endingsDoc = null;\n"
        "  try {\n"
        "    [index, verifyDoc, endingsDoc] = await Promise.all([\n"
        "      fetchJSON('data/index.json'),\n"
        "      fetchJSON('verify/index.json').catch(() => null),\n"
        "      fetchJSON('data/endings.json').catch(() => ({})),\n"
        "    ]);\n"
        "    S.endings = endingsDoc || {};\n",
    )

    return text


def patch_globe_js(text):
    text = restore_js(text)

    # 1. Clear ending orbit group in _clearFlight
    text = patch_js(
        text,
        "clear-orbit",
        "    for (const em of this.ems) em.el.remove();\n"
        "    this.tvs = []; this.ems = [];\n"
        "  }\n",
        "    for (const em of this.ems) em.el.remove();\n"
        "    this.tvs = []; this.ems = [];\n"
        "    if (this._endingOrbitGroup) {\n"
        "      this.scene.remove(this._endingOrbitGroup);\n"
        "      this._disposeGroup(this._endingOrbitGroup);\n"
        "      this._endingOrbitGroup = null;\n"
        "      this._endingOrbitMats = null;\n"
        "    }\n"
        "  }\n",
    )

    # 2. Build achieved orbit ellipse in setFlight
    orbit_helper = """    this.sPull = 0;
    this._buildEndingOrbit(F);
"""
    text = patch_js(
        text,
        "set-orbit",
        "    this.sPull = 0;\n",
        orbit_helper,
    )

    # 3. Add _buildEndingOrbit method right before setFlight(F)
    build_method = """  _buildEndingOrbit(F) {
    if (!F || F.family === 'shuttle' || !F.ending || F.ending.type !== 'orbit') return;
    const end = F.ending;
    const pe = Number(end.perigee_km), ap = Number(end.apogee_km);
    if (!Number.isFinite(pe) || !Number.isFinite(ap) || pe < 80 || ap < 80) return;
    const R_E = 6371.0;
    const rp = (R_E + pe) / R_E;
    const apVis = ap > 60000 ? 28000 : ap;
    const ra = (R_E + apVis) / R_E;
    const a = 0.5 * (rp + ra);
    const e = (ra - rp) / (ra + rp);
    const incDeg = Number.isFinite(Number(end.inclination_deg)) ? Number(end.inclination_deg) : 28.5;
    let inc = clamp(incDeg, 0.2, 179.8) * DEG;

    // Orient orbital plane using last telemetry position & heading where available
    const primary = this.upperTv || this.tvs[this.tvs.length - 1] || null;
    const pLast = new THREE.Vector3();
    const pPrev = new THREE.Vector3();
    let hasLast = false, hasHeading = false;
    if (primary && primary.v) {
      hasLast = this._posAt(primary, primary.v.t1, pLast);
      if (hasLast) {
        const dtBack = Math.min(12, Math.max(1, (primary.v.t1 - primary.v.t0) * 0.05));
        hasHeading = this._posAt(primary, Math.max(primary.v.t0, primary.v.t1 - dtBack), pPrev);
      }
    }
    const u0 = (hasLast && pLast.lengthSq() > 1e-6) ? pLast.clone().normalize() : this.siteDir.clone().normalize();
    const latRad = Math.asin(clamp(u0.y, -0.9999, 0.9999));
    // Ensure orbital plane of inclination inc can pass through u0
    if (inc < Math.abs(latRad) + 0.008) inc = Math.abs(latRad) + 0.008;
    if (inc > Math.PI - Math.abs(latRad) - 0.008) inc = Math.PI - Math.abs(latRad) - 0.008;

    const ny = Math.cos(inc);
    const sinInc = Math.sin(inc);
    const rho = Math.hypot(u0.x, u0.z);
    let nOrb = new THREE.Vector3(0, 1, 0);
    if (rho > 1e-5) {
      const erx = u0.x / rho, erz = u0.z / rho;
      const etx = -u0.z / rho, etz = u0.x / rho;
      const ar = (-ny * u0.y) / rho;
      const at = Math.sqrt(Math.max(0, sinInc * sinInc - ar * ar));
      const cand1 = new THREE.Vector3(ar * erx + at * etx, ny, ar * erz + at * etz).normalize();
      const cand2 = new THREE.Vector3(ar * erx - at * etx, ny, ar * erz - at * etz).normalize();
      // Match heading of last telemetry segment (or launch azimuth if unavailable)
      const nRef = new THREE.Vector3();
      if (hasHeading) {
        const tang = pLast.clone().sub(pPrev);
        nRef.crossVectors(u0, tang);
      }
      if (nRef.lengthSq() < 1e-8) {
        const east = new THREE.Vector3(-u0.z, 0, u0.x).normalize();
        const north = new THREE.Vector3().crossVectors(u0, east).normalize();
        const tangAz = north.multiplyScalar(Math.cos(this.az)).addScaledVector(east, Math.sin(this.az));
        nRef.crossVectors(u0, tangAz);
      }
      nOrb = (cand1.dot(nRef) >= cand2.dot(nRef)) ? cand1 : cand2;
    }

    const e1 = u0.clone().normalize();
    const e2 = new THREE.Vector3().crossVectors(nOrb, e1).normalize();

    const N = 256;
    const pts = new Float32Array((N + 1) * 3);
    const pt = new THREE.Vector3();
    for (let k = 0; k <= N; k++) {
      const nu = (k / N) * Math.PI * 2;
      const r = (a * (1 - e * e)) / (1 + e * Math.cos(nu));
      pt.copy(e1).multiplyScalar(r * Math.cos(nu)).addScaledVector(e2, r * Math.sin(nu));
      pts[3 * k] = pt.x; pts[3 * k + 1] = pt.y; pts[3 * k + 2] = pt.z;
    }
    const geo = new THREE.BufferGeometry();
    geo.setAttribute('position', new THREE.BufferAttribute(pts, 3));
    const coreMat = new THREE.LineBasicMaterial({ color: 0x52f0ff, transparent: true, opacity: 0, depthWrite: false });
    const coreLine = new THREE.Line(geo, coreMat);
    const haloMat = new THREE.LineBasicMaterial({ color: 0x1ea4d8, transparent: true, opacity: 0, depthWrite: false });
    const haloLine = new THREE.Line(geo.clone(), haloMat);
    haloLine.scale.setScalar(1.003);

    // Perigee & apogee dots
    const dotGeo = new THREE.SphereGeometry(Math.min(0.022, Math.max(0.011, ra * 0.008)), 12, 8);
    const peMat = new THREE.MeshBasicMaterial({ color: 0x8ef7ff, transparent: true, opacity: 0 });
    const peDot = new THREE.Mesh(dotGeo, peMat);
    peDot.position.copy(e1).multiplyScalar(rp);

    const apMat = new THREE.MeshBasicMaterial({ color: 0xffd27d, transparent: true, opacity: 0 });
    const apDot = new THREE.Mesh(dotGeo.clone(), apMat);
    apDot.position.copy(e1).multiplyScalar(-ra);

    const grp = new THREE.Group();
    grp.add(haloLine, coreLine, peDot, apDot);
    grp.visible = false;
    this.scene.add(grp);
    this._endingOrbitGroup = grp;
    this._endingOrbitMats = { core: coreMat, halo: haloMat, pe: peMat, ap: apMat };
    this._endingOrbitNormal = nOrb;
    this._endingOrbitE1 = e1;
    this._endingOrbitRa = ra;
    this._endingOrbitDist = Math.min(24, Math.max(3.15, ra * 2.25 + 1.0));
  }

  setFlight(F) {
"""
    text = patch_js(
        text,
        "build-orbit-fn",
        "  setFlight(F) {\n",
        build_method,
    )

    # 4. Fade orbit ring & ease camera out during epilogue in _cine()
    cine_patch = """    if (this._endingOrbitGroup && this._endingOrbitMats) {
      const epRaw = isNum(s.epilogue) ? s.epilogue : -1;
      const showOrb = epRaw >= 0 && this._globeLike();
      this._endingOrbitGroup.visible = showOrb;
      if (showOrb) {
        const fade = smooth(0, 0.5, epRaw);
        this._endingOrbitMats.core.opacity = 0.92 * fade;
        this._endingOrbitMats.halo.opacity = 0.36 * fade;
        this._endingOrbitMats.pe.opacity = 0.95 * fade;
        this._endingOrbitMats.ap.opacity = 0.9 * fade;
        const camEase = smooth(0, 1, epRaw);
        if (camEase > 0.001) {
          const epDir = this._endingOrbitNormal.clone().multiplyScalar(0.68)
            .addScaledVector(this._endingOrbitE1, 0.56)
            .addScaledVector(Y_AXIS, 0.24)
            .normalize();
          const epPos = epDir.multiplyScalar(this._endingOrbitDist);
          cam.position.lerp(epPos, camEase);
          _look.lerp(new THREE.Vector3(0, 0, 0), camEase);
          cam.up.lerp(Y_AXIS, camEase).normalize();
        }
      }
    }
    cam.lookAt(_look);
  }
"""
    text = patch_js(
        text,
        "epilogue-cam",
        "    cam.lookAt(_look);\n  }\n",
        cine_patch,
    )

    return text


def patch_hud_js(text):
    text = restore_js(text)

    # 1. Wire close-end button to notify app.js so epilogue doesn't immediately reopen endcard
    text = patch_js(
        text,
        "close-end-cb",
        '''      const x = e.target && e.target.closest ? e.target.closest('[data-act="close-end"]') : null;
      if (x) { this.hideEnd(); return; }
''',
        '''      const x = e.target && e.target.closest ? e.target.closest('[data-act="close-end"]') : null;
      if (x) { this.hideEnd(); if (window.__fr && window.__fr._dismissEnd) window.__fr._dismissEnd(); return; }
''',
    )

    # 1b. Keep END OF TELEMETRY caption at t >= F.tEnd - 0.5 even if active vehicle ended earlier (T-03 guard)
    text = patch_js(
        text,
        "end-caption",
        '''    // T-03: Blank the caption when the selected vehicle has no telemetry at time t.
    if (snap.active && t > 0 && (t < snap.active.t0 || t > snap.active.t1)) {
      capNow = '';
    }
''',
        '''    // T-03: Blank the caption when the selected vehicle has no telemetry at time t.
    if (snap.active && t > 0 && t < F.tEnd - 0.5 && (t < snap.active.t0 || t > snap.active.t1)) {
      capNow = '';
    }
''',
    )

    # 2. Keep END OF TELEMETRY on gauges during epilogue (never invent values)
    text = patch_js(
        text,
        "end-gauges",
        '''      const inData = shown && t >= v.t0 && t <= v.t1;
''',
        '''      if (F.family !== 'shuttle' && t >= F.tEnd - 0.5 && shown && p.chipEm && p.chipEm.textContent !== 'END OF TELEMETRY') {
        p.chipEm.textContent = 'END OF TELEMETRY'; p.follow = 'END OF TELEMETRY';
      }
      const inData = shown && t >= v.t0 && t <= v.t1;
''',
    )

    # 3. Render real ending card in showEnd()
    show_end_anchor = '''    const el = $('endcard');
    el.innerHTML = '<button class="ec-close" type="button" data-act="close-end" aria-label="Close summary" title="Close">&times;</button><div class="ec-kicker">REPLAY COMPLETE</div><h2>' + esc(F.title) + '</h2>' +
      '<div class="ec-grid">' + g + '</div>' +
      '<div class="ec-foot"><span>Read from the webcast overlay by flightreplay. No webcast footage is included.</span>' +
'''
    show_end_repl = '''    const el = $('endcard');
    const end = (F.family !== 'shuttle' && F.ending) ? F.ending : null;
    const fmtOrbKm = (v) => (v >= 10000 ? fmtInt(v) : (Math.abs(v - Math.round(v)) < 0.05 ? String(Math.round(v)) : v.toFixed(1)));
    let kicker = 'REPLAY COMPLETE';
    let outcomeHtml = '';
    if (end && end.type === 'caught') {
      kicker = 'SHIP CAUGHT <span class="ec-badge">WEBCAST OVERLAY</span>';
      outcomeHtml = '<div class="ec-outcome ec-orbit">' +
        '<div class="ec-orb-nums"><strong>' + esc(end.headline || 'SHIP CAUGHT') + '</strong></div>' +
        (end.detail ? '<div class="ec-orb-note">' + esc(end.detail) + '</div>' : '') +
        '<div class="ec-orb-src">Source: ' + esc(end.source || 'Webcast overlay') + '</div>' +
        '</div>';
    } else if (end && end.type === 'orbit') {
      const isRep = end.source_kind === 'report';
      const okind = end.orbit_kind || 'insertion';
      const headLbl = okind === 'payload_final' ? 'PAYLOAD FINAL ORBIT' : (okind === 'payload_deployed' ? 'PAYLOAD ORBIT REACHED' : (okind === 'transfer' ? 'TRANSFER ORBIT REACHED' : 'ORBIT REACHED'));
      kicker = headLbl + ' <span class="ec-badge">' + (isRep ? 'FLIGHT REPORT' : 'CATALOG DATA') + '</span>';
      const peStr = fmtOrbKm(end.perigee_km);
      const apStr = fmtOrbKm(end.apogee_km);
      const incStr = isNum(end.inclination_deg) ? (end.inclination_deg.toFixed(2) + '&deg;') : '';
      const boosterChip = end.booster_ending ? '<span class="ec-bchip">' + esc(end.booster_ending.label) + ' ' + fmtClock(end.booster_ending.t, false) + '</span>' : '';
      const objLine = end.payload ? '<div class="ec-orb-obj">Object: <strong>' + esc(end.payload) + '</strong>' + (end.gcat_id ? ' (' + esc(end.gcat_id) + ')' : '') + '</div>' : '';
      outcomeHtml = '<div class="ec-outcome ec-orbit">' +
        objLine +
        '<div class="ec-orb-nums"><strong>' + peStr + ' &times; ' + apStr + ' km</strong>' +
        (incStr ? '<span class="ec-orb-inc">' + incStr + ' incl.</span>' : '') + boosterChip + '</div>' +
        '<div class="ec-orb-src">Source: ' + esc(end.source) + ' &middot; ' + (isRep ? 'Post-flight report insertion orbit, not webcast telemetry.' : 'Catalog data, not webcast telemetry.') + '</div>' +
        (end.note ? '<div class="ec-orb-note">' + esc(end.note) + '</div>' : '') +
        '</div>';
    } else if (end && end.type === 'suborbital') {
      kicker = 'SUBORBITAL FLIGHT <span class="ec-badge">CATALOG DATA</span>';
      const boosterChip = end.booster_ending ? '<span class="ec-bchip">' + esc(end.booster_ending.label) + ' ' + fmtClock(end.booster_ending.t, false) + '</span>' : '';
      outcomeHtml = '<div class="ec-outcome ec-suborbital">' +
        '<div class="ec-orb-nums"><strong>' + esc(end.headline || 'Suborbital flight') + '</strong>' + boosterChip + '</div>' +
        (end.detail ? '<div class="ec-orb-note">' + esc(end.detail) + '</div>' : '') +
        '<div class="ec-orb-src">Source: ' + esc(end.source) + ' &middot; Catalog data, not webcast telemetry.</div>' +
        '</div>';
    } else if (end && end.type === 'lost') {
      kicker = 'VEHICLE LOST <span class="ec-badge ec-badge-lost">CATALOG DATA</span>';
      const boosterChip = end.booster_ending ? '<span class="ec-bchip">' + esc(end.booster_ending.label) + ' ' + fmtClock(end.booster_ending.t, false) + '</span>' : '';
      outcomeHtml = '<div class="ec-outcome ec-lost">' +
        '<div class="ec-orb-nums"><strong>' + esc(end.headline || 'Vehicle lost') + '</strong>' + boosterChip + '</div>' +
        (end.detail ? '<div class="ec-orb-note">' + esc(end.detail) + '</div>' : '') +
        '<div class="ec-orb-src">Source: ' + esc(end.source) + ' &middot; Catalog data, not webcast telemetry.</div>' +
        '</div>';
    }
    const footCopy = F.meta && F.meta.planned_trajectory
      ? 'Built from NASA pre-launch press kit planned trajectory tables (not measured flight data).'
      : (F.meta && F.meta.data_source_type === 'nasa_flight_report'
        ? 'Built from published NASA post-flight report tables.'
        : 'Read from the webcast overlay by flightreplay. No webcast footage is included.');
    el.innerHTML = '<button class="ec-close" type="button" data-act="close-end" aria-label="Close summary" title="Close">&times;</button><div class="ec-kicker">' + kicker + '</div><h2>' + esc(F.title) + '</h2>' +
      outcomeHtml +
      '<div class="ec-grid">' + g + '</div>' +
      '<div class="ec-foot"><span>' + footCopy + '</span>' +
'''
    text = patch_js(text, "show-end", show_end_anchor, show_end_repl)
    return text


ENDINGS_CSS = """/* Real endings card styles (BH-142) */
#endcard.show { background: rgba(7, 13, 23, 0.88); backdrop-filter: blur(12px); border-color: rgba(130, 190, 235, 0.28); }
.ec-badge {
  display: inline-block; margin-left: 8px; padding: 2px 7px; border-radius: 999px;
  font-size: 9px; letter-spacing: 0.14em; vertical-align: middle;
  background: rgba(82, 240, 255, 0.14); color: #8ef7ff; border: 1px solid rgba(82, 240, 255, 0.34);
}
.ec-badge-lost {
  background: rgba(255, 107, 107, 0.16); color: #ff9c9c; border-color: rgba(255, 107, 107, 0.42);
}
.ec-outcome {
  margin-top: 12px; padding: 11px 14px; border-radius: 10px;
  background: rgba(14, 24, 38, 0.72); border: 1px solid rgba(82, 240, 255, 0.28);
}
.ec-outcome.ec-suborbital { border-color: rgba(255, 204, 102, 0.34); }
.ec-outcome.ec-lost { border-color: rgba(255, 107, 107, 0.44); background: rgba(38, 14, 18, 0.72); }
.ec-orb-nums {
  display: flex; flex-wrap: wrap; align-items: baseline; gap: 10px;
  font-family: var(--mono); color: #eef6ff;
}
.ec-orb-nums strong { font-size: clamp(16px, 1.4vw, 22px); font-weight: 600; color: #7ef2ff; }
.ec-outcome.ec-suborbital .ec-orb-nums strong { color: #ffd67a; }
.ec-outcome.ec-lost .ec-orb-nums strong { color: #ff9a9a; }
.ec-orb-inc { font-size: 13px; color: #c7d9ec; }
.ec-bchip {
  font-size: 10px; letter-spacing: 0.12em; padding: 2px 7px; border-radius: 6px;
  background: rgba(110, 231, 183, 0.14); color: #86efac; border: 1px solid rgba(110, 231, 183, 0.32);
}
.ec-orb-src { margin-top: 5px; font-size: 11px; color: #a7bcd4; }
.ec-orb-note { margin-top: 4px; font-size: 11px; color: #d5e2f0; line-height: 1.4; }
@media (max-width: 600px) {
  #endcard {
    top: auto; bottom: 86px; left: 50%; width: calc(100vw - 20px); max-width: 392px;
    padding: 14px 14px 12px; max-height: 62vh; overflow-y: auto;
  }
  #endcard h2 { font-size: 16px; }
  .ec-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); margin: 12px -8px 0; row-gap: 8px; }
  .ec-cell { padding: 2px 8px; }
  .ec-orb-nums strong { font-size: 15px; }
  .ec-foot { flex-direction: column; align-items: flex-start; gap: 8px; }
}
"""


def patch_style_css(text):
    text = restore_css(text)
    return append_css(text, "endings-card", ENDINGS_CSS)


def bump_tag(tree, tag):
    tag = tag.lstrip("v=")
    pat = re.compile(r"(\?v=)[0-9]{8}[a-z0-9_-]*", re.I)
    changed = 0
    for fn in ["index.html", "app.js", "globe.js", "hud.js", "proof.js", "charts.js", "panels.js", "readout.js", "tlm_panel.js"]:
        p = os.path.join(tree, fn)
        if not os.path.exists(p):
            continue
        txt = read_text(p)
        new_txt = pat.sub(lambda m: m.group(1) + tag, txt)
        if new_txt != txt:
            write_text(p, new_txt)
            changed += 1
    return changed


def write_endings_json(tree):
    if not os.path.exists(CATALOG_PATH):
        die(f"Missing {CATALOG_PATH}; run build_endings.py first.")
    catalog = json.load(open(CATALOG_PATH, "r", encoding="utf-8"))
    idx_path = os.path.join(tree, "data", "index.json")
    idx = json.load(open(idx_path, "r", encoding="utf-8"))
    out = {}
    for e in idx:
        if e.get("family") == "shuttle":
            continue
        fid = e["name"]
        if fid in catalog:
            out[fid] = catalog[fid]
    out_path = os.path.join(tree, "data", "endings.json")
    write_text(out_path, json.dumps(out, indent=2, sort_keys=True) + "\n")
    return len(out)


def main():
    if len(sys.argv) < 3:
        die("Usage: apply_endings.py <tree> <build-tag>")
    tree = os.path.abspath(sys.argv[1])
    tag = sys.argv[2]
    if not os.path.isdir(tree):
        die(f"Tree not found: {tree}")

    n_endings = write_endings_json(tree)

    app_p = os.path.join(tree, "app.js")
    write_text(app_p, patch_app_js(read_text(app_p)))
    for fn, fn_patch in [
        ("app.js", patch_app_js),
        ("globe.js", patch_globe_js),
        ("hud.js", patch_hud_js),
        ("style.css", patch_style_css),
    ]:
        p = os.path.join(tree, fn)
        write_text(p, fn_patch(read_text(p)))
    n_bumped = bump_tag(tree, tag)
    print(f"apply_endings: wrote {n_endings} endings to data/endings.json, patched 4 files, bumped {n_bumped} files to v={tag}.")


if __name__ == "__main__":
    main()
