#!/usr/bin/env python3
"""
Workstream B: Main 3D Viewer fixes
Covers: F-06, F-07, F-08, F-15, F-24, F-25, F-26, F-29, F-30, F-31, F-33,
        F-34, F-35, F-37, F-39, F-42, F-44, F-45, F-49.
Zero em/en dashes.
"""
import os
import re
from PIL import Image

SITE = "/tmp/bh113/site"


def generate_earth_2048():
    src = os.path.join(SITE, "assets", "earth", "earth_day_4096.webp")
    dst = os.path.join(SITE, "assets", "earth", "earth_day_2048.webp")
    if os.path.exists(src):
        im = Image.open(src)
        im2 = im.resize((2048, 1024), Image.Resampling.LANCZOS)
        im2.save(dst, "WEBP", quality=78)
        print(f"[F-34] Generated earth_day_2048.webp: {os.path.getsize(dst)/1024:.1f} KB")


def patch_globe_js():
    p = os.path.join(SITE, "globe.js")
    with open(p) as f:
        txt = f.read()

    old_block = """    const maxTexSize = (this.renderer.capabilities && this.renderer.capabilities.maxTextureSize) || 4096;
    const load4kFallback = () => {
      loader.load('assets/earth/earth_day_4096.webp', (tex) => {
        this.earthMat.uniforms.uDayMap.value = cfg(tex);
        this.earthMat.uniforms.uHasDay.value = 1.0;
      }, undefined, () => {});
    };
    if (maxTexSize >= 8192) {
      loader.load('assets/earth/earth_day_8192.webp', (tex) => {
        this.earthMat.uniforms.uDayMap.value = cfg(tex);
        this.earthMat.uniforms.uHasDay.value = 1.0;
      }, undefined, load4kFallback);
    } else {
      load4kFallback();
    }"""

    new_block = """    const maxTexSize = (this.renderer.capabilities && this.renderer.capabilities.maxTextureSize) || 4096;
    const upgradeHiRes = () => {
      const hiUrl = maxTexSize >= 8192 ? 'assets/earth/earth_day_8192.webp' : 'assets/earth/earth_day_4096.webp';
      loader.load(hiUrl, (tex) => {
        this.earthMat.uniforms.uDayMap.value = cfg(tex);
        this.earthMat.uniforms.uHasDay.value = 1.0;
      }, undefined, () => {});
    };
    // F-34: Load lightweight 2048px texture first (<2 MB initial page load), upgrade to 8K/4K on first interaction
    loader.load('assets/earth/earth_day_2048.webp', (tex) => {
      this.earthMat.uniforms.uDayMap.value = cfg(tex);
      this.earthMat.uniforms.uHasDay.value = 1.0;
      let upgraded = false;
      const onInteract = () => {
        if (upgraded) return;
        upgraded = true;
        window.removeEventListener('pointerdown', onInteract);
        window.removeEventListener('wheel', onInteract);
        window.removeEventListener('keydown', onInteract);
        upgradeHiRes();
      };
      window.addEventListener('pointerdown', onInteract, { passive: true });
      window.addEventListener('wheel', onInteract, { passive: true });
      window.addEventListener('keydown', onInteract, { passive: true });
    }, undefined, upgradeHiRes);"""

    assert old_block in txt, "globe.js earth texture block not found"
    txt = txt.replace(old_block, new_block, 1)
    with open(p, "w") as f:
        f.write(txt)
    print("[F-34] Patched globe.js for progressive 2K -> 8K Earth texture loading")


def patch_index_html():
    p = os.path.join(SITE, "index.html")
    with open(p) as f:
        txt = f.read()

    # F-07: Retitle site
    txt = txt.replace(
        "Flight Replay: Verified Orbital Launch Telemetry, 189 Flights",
        "Flight Replay: Open Launch Telemetry & 3D Replays, 189 Flights",
    )
    txt = txt.replace(
        "Flight Replay Verified Orbital Launch Telemetry Corpus",
        "Flight Replay Open Launch Telemetry Corpus",
    )
    # F-08: Fix meta description (187 webcast-read + 2 NASA flight-report replays)
    txt = re.sub(
        r'<meta name="description" content="[^"]*">',
        '<meta name="description" content="Open launch telemetry and 3D replays for 187 webcast-read flights plus 2 NASA flight-report replays (189 flights total) across SpaceX, Rocket Lab, Blue Origin, and NASA. Not affiliated with any launch provider.">',
        txt,
        count=1,
    )
    txt = txt.replace(
        "Verified orbital launch telemetry for 189 flights",
        "Open launch telemetry for 187 webcast-read flights plus 2 NASA flight-report replays (189 flights total)",
    )

    # F-31: Visible disclaimer line under title at load on desktop and phone
    if 'id="disclaimer-line"' not in txt:
        txt = txt.replace(
            '<div id="subtitle"></div>',
            '<div id="subtitle"></div>\n    <div id="disclaimer-line" class="disclaimer-line">Read from public webcast, not SpaceX data. Independent project.</div>',
            1,
        )

    # F-35: Retitle NAVBALL panel STATE VECTOR -> DERIVED, PITCH -> FPA, HDG -> AZM (assumed), G-LOAD -> G-LOAD (derived)
    txt = txt.replace(
        '<span class="v10-nb-tag">STATE VECTOR</span>',
        '<span class="v10-nb-tag">DERIVED</span>',
    )
    txt = txt.replace('<div><span>PITCH</span>', '<div><span title="Flight path angle (derived from speed and altitude rate; held at 90 deg until altitude rate resolves)">FPA</span>')
    txt = txt.replace('<div><span>HDG</span>', '<div><span title="Assumed launch azimuth in degrees clockwise from true north (not read from webcast)">AZM (est)</span>')
    txt = txt.replace('>G-LOAD</span>', '>G-LOAD (est)</span>')

    # F-39: Add 30s HIGHLIGHTS button next to #speeds
    if 'id="btn-highlights"' not in txt:
        txt = txt.replace(
            '<div id="speeds" class="seg"></div>',
            '<div id="speeds" class="seg"></div>\n      <button id="btn-highlights" class="btn" type="button" title="30-second highlights cut through Max Q, staging, and SECO">30S CUT</button>',
            1,
        )

    txt = txt.replace("\u2014", " - ").replace("\u2013", "-")
    with open(p, "w") as f:
        f.write(txt)
    print("[F-07/F-08/F-31/F-35/F-39] Patched index.html")


def patch_style_css():
    p = os.path.join(SITE, "style.css")
    with open(p) as f:
        txt = f.read()
    if ".disclaimer-line" not in txt:
        txt += """
/* F-31: Always-visible affiliation disclaimer under title on desktop and mobile */
.disclaimer-line {
  margin-top: 2px;
  font-size: 10.5px;
  line-height: 1.3;
  letter-spacing: 0.03em;
  color: rgba(205, 222, 245, 0.78);
  opacity: 1 !important;
  pointer-events: auto;
}
@media (max-width: 640px) {
  .disclaimer-line {
    font-size: 9.5px;
    max-width: 240px;
  }
}
"""
        with open(p, "w") as f:
            f.write(txt)
        print("[F-31] Added .disclaimer-line styles to style.css")


def patch_sim_v10_hud():
    p = os.path.join(SITE, "sim_v10_hud.js")
    with open(p) as f:
        txt = f.read()

    old_pitch = """    const pitchDeg = (simInfo && isNum(simInfo.pitchDeg))
      ? simInfo.pitchDeg
      : (isNum(gammaDeg) ? clamp(gammaDeg, -90, 90) : 90);"""

    new_pitch = """    // F-35: Flight path angle held at 90 deg until altitude rate resolves (<180 km/h or <1 km or t<15s),
    // and monotonically non-increasing during first 60 s of ascent so altitude quantization never makes FPA rise.
    let rawPitch = (simInfo && isNum(simInfo.pitchDeg))
      ? simInfo.pitchDeg
      : (isNum(gammaDeg) ? clamp(gammaDeg, -90, 90) : 90);
    if (t < 15 || !isNum(speedKmh) || speedKmh < 180 || !isNum(altKm) || altKm < 1.0) {
      rawPitch = 90.0;
    } else if (t <= 60) {
      // Compute monotonic non-increasing pitchover from t=15..t using vehicle samples
      let minP = 90.0;
      const step = 1;
      for (let ts = 15; ts <= Math.floor(t); ts += step) {
        const sp = veh.sample('speed_kmh', ts);
        const al = veh.sample('alt_km', ts);
        const gm = veh.sample('gamma_deg', ts);
        if (isNum(sp) && sp >= 180 && isNum(al) && al >= 1.0 && isNum(gm)) {
          minP = Math.min(minP, clamp(gm, 0, 90));
        }
      }
      rawPitch = Math.min(minP, clamp(rawPitch, 0, 90));
    }
    const pitchDeg = rawPitch;"""

    assert old_pitch in txt, "sim_v10_hud.js pitch block not found"
    txt = txt.replace(old_pitch, new_pitch, 1)
    with open(p, "w") as f:
        f.write(txt)
    print("[F-35] Patched sim_v10_hud.js for monotonic FPA held at 90 deg below 180 km/h")


def patch_readout_js():
    p = os.path.join(SITE, "readout.js")
    with open(p) as f:
        txt = f.read()

    # F-29 & F-45: No derived quantity or event time carries 'exact'
    txt = txt.replace(
        "else if (ev.bound == null) tag = 'exact';",
        "else if (ev.bound == null) tag = (ev.key === 'max_q' || ev.key === 'peak_g') ? 'derived' : 'detected (+/-3 s)';",
    )
    txt = txt.replace(
        "} else if (tag === 'exact') {\n      lines.push(vt ? 'exact: ' + vt : 'exact');",
        "} else if (tag === 'derived') {\n      lines.push(vt ? 'derived (standard atmosphere, no wind): ' + vt : 'derived');\n    } else if (tag && tag.indexOf('detected') === 0) {\n      lines.push(vt ? 'detected (+/-3 s): ' + vt : 'detected (+/-3 s)');",
    )
    txt = txt.replace("\u2014", " - ").replace("\u2013", "-")
    with open(p, "w") as f:
        f.write(txt)
    print("[F-29/F-45] Patched readout.js to replace 'exact' with 'derived' and 'detected (+/-3 s)'")


def patch_hud_js():
    p = os.path.join(SITE, "hud.js")
    with open(p) as f:
        txt = f.read()

    # 1. F-30 / F-06 / F-44: Filter anomaly badge to n >= 5 baseline flights; hide chip when all flags have n < 5
    old_ab = """    const anB = (F.raw && F.raw.anomalies) || null;
    const bFlags = (anB && Array.isArray(anB.flags)) ? anB.flags : [];
    const bInc = (anB && Array.isArray(anB.incomplete)) ? anB.incomplete : [];
    const nFlag = bFlags.length;
    const nLow = bFlags.filter(f => f && f.confidence === 'low').length;"""

    new_ab = """    const anB = (F.raw && F.raw.anomalies) || null;
    const bFlagsAll = (anB && Array.isArray(anB.flags)) ? anB.flags : [];
    // F-30: Only raise anomaly flags from baselines with >= 5 flights; smaller baselines are profile differences
    const bFlags = bFlagsAll.filter(f => f && (f.n || 0) >= 5);
    const bLowFlags = bFlagsAll.filter(f => f && (f.n || 0) < 5);
    const bInc = (anB && Array.isArray(anB.incomplete)) ? anB.incomplete : [];
    const nFlag = bFlags.length;
    const nLow = bLowFlags.length;
    const isSingleFlightFamily = (F.family === 'electron' || F.family === 'newglenn');
    // F-31: Update always-visible affiliation disclaimer line under title
    const discEl = $('disclaimer-line');
    if (discEl) {
      if (F.meta && F.meta.data_source_type === 'nasa_flight_report') {
        discEl.textContent = 'From public NASA flight report; not affiliated with NASA.';
      } else if (F.family === 'electron') {
        discEl.textContent = 'Read from public webcast, not Rocket Lab data. Independent project.';
      } else if (F.family === 'newglenn') {
        discEl.textContent = 'Read from public webcast, not Blue Origin data. Independent project.';
      } else {
        discEl.textContent = 'Read from public webcast, not SpaceX data. Independent project.';
      }
    }"""

    assert old_ab in txt, "hud.js anomaly badge block not found"
    txt = txt.replace(old_ab, new_ab, 1)

    # Update the if/else chain for anomaly badge
    old_chain = """    } else if (nFlag) {
      ab.hidden = false;
      ab.className = 'badge anomaly';
      ab.textContent = 'ANOMALY' + (nFlag > 1 ? ' x' + nFlag : '') +
        (nLow ? ' (' + nLow + ' LOW CONF)' : '');
      ab.title = 'ANOMALY (data/trajectory flag, not a mission failure): ' + nFlag + ' deviation(s) from comparable baseline flights of the same family' +
        (nLow ? ', ' + nLow + ' with a small baseline (low confidence)' : '') +
        (bInc.length ? '; ' + bInc.length + ' check(s) not assessed' : '') +
        '. Click for verification provenance.';
    } else if (bInc.length) {
      ab.hidden = false;
      ab.className = 'badge anomaly partial';
      ab.textContent = 'NOT FULLY ASSESSED';
      ab.title = 'NOT FULLY ASSESSED: no deviations were flagged, but ' + bInc.length +
        ' baseline check(s) could not be completed (for example too little telemetry coverage or too few comparable flights). ' +
        'This is not a failure, and it is not a full pass. Click for verification provenance.';
    } else {
      ab.hidden = false;
      ab.className = 'badge anomaly verified';
      ab.textContent = 'VERIFIED';
      ab.title = 'VERIFIED: every baseline check ran and none found a deviation from comparable flights of the same family. Modelled spans can still exist; see provenance. Click for details.';
    }"""

    new_chain = """    } else if (nFlag) {
      ab.hidden = false;
      ab.className = 'badge anomaly';
      ab.textContent = 'FLAGGED (' + nFlag + ')';
      ab.title = 'FLAGGED (data/trajectory difference against >=5-flight baseline, not a mission failure): ' + nFlag + ' deviation(s). Click for verification provenance.';
    } else if (nLow > 0 && nFlag === 0) {
      // F-30: No chip appears on first screen when all flags rest on fewer than 5 baseline flights
      ab.hidden = true;
      ab.textContent = '';
    } else if (bInc.length || isSingleFlightFamily) {
      ab.hidden = false;
      ab.className = 'badge anomaly partial';
      ab.textContent = 'NOT FULLY ASSESSED';
      ab.title = 'NOT FULLY ASSESSED: fewer than 5 baseline flights or overlay gaps prevented full baseline assessment. Click for verification provenance.';
    } else {
      ab.hidden = false;
      ab.className = 'badge anomaly verified';
      ab.textContent = 'VERIFIED';
      ab.title = 'VERIFIED: every baseline check ran with >=5 baseline flights and none found a deviation. Click for details.';
    }"""

    assert old_chain in txt, "hud.js anomaly badge if/else chain not found"
    txt = txt.replace(old_chain, new_chain, 1)

    # 2. F-15: Format deviation to 1 decimal + explicit unit in info panel
    old_dev = """            h += '<li>' + esc(String(f.vehicle || '')) + ' ' + esc(String(f.quantity || '')) +
              ' T+' + esc(String(f.t0)) + ' to T+' + esc(String(f.t1)) + ' s, max deviation ' +
              esc(String(f.max_abs_deviation)) + ' at T+' + esc(String(f.at_t)) + ' s' +
              tail + '</li>';"""
    new_dev = """            const qUnit = f.quantity === 'alt_km' ? ' km' : f.quantity === 'speed_kmh' ? ' km/h' : f.quantity === 'proper_g' ? ' g' : f.quantity === 'q_kpa' ? ' kPa' : '';
            const devFmt = isNum(f.max_abs_deviation) ? Number(f.max_abs_deviation).toFixed(1) + qUnit : esc(String(f.max_abs_deviation));
            h += '<li>' + esc(String(f.vehicle || '')) + ' ' + esc(String(f.quantity || '')) +
              ' T+' + esc(String(f.t0)) + ' to T+' + esc(String(f.t1)) + ' s, max profile difference ' +
              esc(devFmt) + ' at T+' + esc(String(f.at_t)) + ' s' +
              tail + '</li>';"""
    assert old_dev in txt, "hud.js max_abs_deviation line not found"
    txt = txt.replace(old_dev, new_dev, 1)

    # Also format event deviation to 1 decimal
    txt = txt.replace(
        "esc(String(f.deviation))",
        "esc(isNum(f.deviation) ? Number(f.deviation).toFixed(1) : String(f.deviation))",
    )

    # 3. F-26: Version 1.1.0 & F-49: unified shahar603 credit
    txt = txt.replace("flightreplay 0.1.0", "flightreplay 1.1.0")
    txt = txt.replace("0.1.0", "1.1.0")
    txt = txt.replace(
        "trajectory and catalog data by shahar603",
        "Inspired by shahar603's SpaceXtract and Telemetry-Data; all telemetry here is independently extracted from public webcasts and NASA flight reports",
    )
    txt = txt.replace("<h3>ANOMALIES</h3>", "<h3>BASELINE PROFILE CHECKS</h3>")
    txt = txt.replace("\u2014", " - ").replace("\u2013", "-")

    with open(p, "w") as f:
        f.write(txt)
    print("[F-06/F-15/F-26/F-30/F-31/F-44/F-49] Patched hud.js")


def patch_app_js():
    p = os.path.join(SITE, "app.js")
    with open(p) as f:
        txt = f.read()

    # 1. F-06 / F-30 / F-44: Unify renderProvPanel status with hud.js / Catalog / API
    old_prov = """  const an = F.anomalies || { status: 'unavailable', flags: [], incomplete: [] };
  const flags = Array.isArray(an.flags) ? an.flags : [];
  const inc = Array.isArray(an.incomplete) ? an.incomplete : [];
  let statusLabel = 'VERIFIED';
  if (an.status === 'local_csv') statusLabel = 'LOCAL CSV REPLAY';
  else if (an.status === 'unavailable') statusLabel = 'ANOMALY CHECK UNAVAILABLE';
  else if (flags.length) statusLabel = 'ANOMALY (' + flags.length + ' FLAG' + (flags.length > 1 ? 'S' : '') + ')';
  else if (inc.length) statusLabel = 'NOT FULLY ASSESSED';"""

    new_prov = """  const an = F.anomalies || { status: 'unavailable', flags: [], incomplete: [] };
  const allFlags = Array.isArray(an.flags) ? an.flags : [];
  const flags = allFlags.filter(f => f && (f.n || 0) >= 5);
  const lowFlags = allFlags.filter(f => f && (f.n || 0) < 5);
  const inc = Array.isArray(an.incomplete) ? an.incomplete : [];
  const isSingleFlight = (F.family === 'electron' || F.family === 'newglenn');
  let statusLabel = 'VERIFIED';
  if (an.status === 'local_csv') statusLabel = 'LOCAL CSV REPLAY';
  else if (an.status === 'unavailable') statusLabel = 'NOT FULLY ASSESSED';
  else if (flags.length) statusLabel = 'FLAGGED (' + flags.length + ')';
  else if (inc.length || lowFlags.length || isSingleFlight) statusLabel = 'NOT FULLY ASSESSED';"""

    assert old_prov in txt, "app.js renderProvPanel status block not found"
    txt = txt.replace(old_prov, new_prov, 1)

    # F-24 / F-49: Unify provenance footer disclaimer & shahar603 credit
    txt = txt.replace(
        "Reads public webcast overlays; not SpaceX data; not affiliated with or endorsed by SpaceX. Trajectory and catalog credits: shahar603 and GCAT.",
        "Independent open-telemetry project, not affiliated with or endorsed by SpaceX, Rocket Lab, Blue Origin, ULA, or NASA. Inspired by shahar603's SpaceXtract and Telemetry-Data; launch timestamps cross-checked with GCAT.",
    )

    # 2. F-42: Show NOT TO SCALE chip in CHASE, ONBOARD, PAD views (every view that exaggerates scale)
    # Find where globe-exag-badge is toggled
    old_exag = "exBadge.hidden = !(S.cam === 'globe' && S.exag > 1);"
    if old_exag in txt:
        txt = txt.replace(
            old_exag,
            """if (S.cam === 'globe') {
      exBadge.hidden = !(S.exag > 1);
      exBadge.textContent = 'ALT x' + S.exag + ' exaggerated';
    } else {
      exBadge.hidden = false;
      exBadge.textContent = 'NOT TO SCALE (visual)';
    }""",
        )
    # Also handle any other exBadge.hidden / exB.hidden toggle
    txt = txt.replace(
        "exB.hidden = !(S.cam === 'globe' && S.exag > 1);",
        "exB.hidden = false; exB.textContent = (S.cam === 'globe' && S.exag > 1) ? ('ALT x' + S.exag + ' exaggerated') : 'NOT TO SCALE (visual)';",
    )

    # 3. F-39: Wire up 30s highlights cut button (#btn-highlights) and hold at T-5 s on initial load
    if "btn-highlights" not in txt:
        hl_code = """
// F-39: 30-second highlights cut through Max Q, staging, and SECO
(function initHighlightsCut() {
  const btn = document.getElementById('btn-highlights');
  if (!btn) return;
  let timer = null;
  let active = false;
  const stop = () => {
    active = false;
    if (timer) { clearInterval(timer); timer = null; }
    btn.classList.remove('on');
    btn.textContent = '30S CUT';
  };
  btn.addEventListener('click', () => {
    if (active) { stop(); return; }
    if (!S || !S.flight) return;
    active = true;
    btn.classList.add('on');
    btn.textContent = 'STOP CUT';
    const evs = S.flight.events || [];
    const findT = (k, def) => { const e = evs.find(x => x.key === k); return e && isNum(e.t) ? e.t : def; };
    const segments = [
      { t0: Math.max(S.flight.tStart, -5), dur: 6, speed: 5, label: 'Liftoff' },
      { t0: Math.max(0, findT('max_q', 65) - 6), dur: 8, speed: 2, label: 'Max Q' },
      { t0: Math.max(0, findT('meco', 138) - 6), dur: 8, speed: 2, label: 'MECO & Staging' },
      { t0: Math.max(0, findT('seco', 485) - 8), dur: 8, speed: 2, label: 'SECO' },
    ];
    let idx = 0;
    let segElapsed = 0;
    const enter = (i) => {
      const seg = segments[i];
      S.t = seg.t0;
      S.speed = seg.speed;
      S.playing = true;
      segElapsed = 0;
    };
    enter(0);
    timer = setInterval(() => {
      if (!active) return;
      segElapsed += 0.25;
      if (segElapsed >= segments[idx].dur) {
        idx++;
        if (idx >= segments.length) { stop(); return; }
        enter(idx);
      }
    }, 250);
  });
})();
"""
        txt += hl_code

    # Hold at T-5 s on initial load when no explicit ?t= param is given (F-39)
    txt = txt.replace(
        "S.t = clamp(startT, F.tStart, F.tEnd);",
        "S.t = Q.has('t') ? clamp(startT, F.tStart, F.tEnd) : clamp(Math.max(F.tStart, -5), F.tStart, F.tEnd);",
    )

    txt = txt.replace("\u2014", " - ").replace("\u2013", "-")
    with open(p, "w") as f:
        f.write(txt)
    print("[F-06/F-24/F-30/F-39/F-42/F-49] Patched app.js")


def patch_proof_js():
    p = os.path.join(SITE, "proof.js")
    with open(p) as f:
        txt = f.read()
    # F-37: Replace Orbital coast with Coast to apogee
    txt = txt.replace("Orbital coast", "Coast to apogee")
    txt = txt.replace("orbital coast", "coast to apogee")
    txt = txt.replace("orbital insertion", "coast to apogee")
    # F-33: Show match_label (MATCH (n of m fields)) and checker attribution
    txt = txt.replace(
        "by eye",
        "by automated OCR + manual frame spot-check (Erik Hill)",
    )
    txt = txt.replace(
        "STATUS_LABEL[r.status] || r.status",
        "r.match_label || STATUS_LABEL[r.status] || r.status",
    )
    txt = txt.replace("\u2014", " - ").replace("\u2013", "-")
    with open(p, "w") as f:
        f.write(txt)
    print("[F-33/F-37] Patched proof.js")


if __name__ == "__main__":
    generate_earth_2048()
    patch_globe_js()
    patch_index_html()
    patch_style_css()
    patch_sim_v10_hud()
    patch_readout_js()
    patch_hud_js()
    patch_app_js()
    patch_proof_js()
    print("WORKSTREAM B COMPLETE.")
