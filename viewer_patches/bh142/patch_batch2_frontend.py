#!/usr/bin/env python3
"""Apply Round 5 Batch 2 frontend patches (catch leg framing, V-08, U-05, T-12, V-10, T-07, U-07, U-08, F-24/F-49, T-08)
to a Flight Replay site tree. Idempotent."""
import os
import re
import sys

def replace_once(text, old, new, label):
    if new in text:
        print(f"  [skip-already] {label}")
        return text
    if old not in text:
        raise RuntimeError(f"Pattern not found for {label}")
    if text.count(old) > 1:
        raise RuntimeError(f"Pattern matched {text.count(old)} times for {label}")
    print(f"  [patched] {label}")
    return text.replace(old, new, 1)

def patch_globe_js(site):
    p = os.path.join(site, "globe.js")
    s = open(p, encoding="utf-8").read()

    # 1a. Skip artificial pad-recession lift on catch leg so Ship 43 sits directly at the chopsticks (no floating above tower)
    s = replace_once(
        s,
        "    if (!F || !rig || !rig.padGroup || !this.siteDir) return;\n"
        "    const PAD_R = 1.00009;",
        "    if (!F || !rig || !rig.padGroup || !this.siteDir) return;\n"
        "    const PAD_R = 1.00009;\n"
        "    if (F.catchLeg) {\n"
        "      rig.padGroup.position.copy(this.siteDir).multiplyScalar(PAD_R);\n"
        "      rig.padLift = 0;\n"
        "      this._padHeights = 0;\n"
        "      return;\n"
        "    }",
        "globe.js: catch leg skip pad-recession lift",
    )

    # 1b. Exact chopstick positioning & sensible illustrated height for Ship 43 catch leg
    old_catch_block = (
        "    if (isShipCatchLeg) {\n"
        "      const altRaw = tvUpper.v.sample('alt_km', t);\n"
        "      const altS = isNum(altRaw) ? Math.max(0, altRaw) : 0.1;\n"
        "      const spdS = tvUpper.v.sample('speed_kmh', t);\n"
        "      const padBaseR = 1.00009 + rig.dim.firstH * 0.42;\n"
        "      const altAbovePadKm = Math.max(0, altS - 0.1);\n"
        "      const curR = padBaseR + (altAbovePadKm / 6371) * this.exag;\n"
        "      const _pe = new THREE.Vector3().crossVectors(Y_AXIS, this.siteDir).normalize();\n"
        "      const _pn = new THREE.Vector3().crossVectors(this.siteDir, _pe).normalize();\n"
        "      const _pfw = _pn.clone().multiplyScalar(Math.cos(this.az)).addScaledVector(_pe, Math.sin(this.az)).normalize();\n"
        "      const uprightQ = new THREE.Quaternion().setFromUnitVectors(Y_AXIS, this.siteDir);\n"
        "      const flipDone = smooth(81055, 81072, t);\n"
        "      const bellyTilt = (1 - flipDone) * (altS > 25 ? 1.05 : 1.32);\n"
        "      const tiltAxis = new THREE.Vector3().crossVectors(_pfw, this.siteDir).normalize();\n"
        "      const tiltQ = new THREE.Quaternion().setFromAxisAngle(tiltAxis, bellyTilt);\n"
        "      rig.upper.group.position.copy(this.siteDir).multiplyScalar(curR);\n"
        "      rig.upper.group.quaternion.copy(tiltQ).multiply(uprightQ);\n"
        "      rig.upperAtt.up.copy(this.siteDir);\n"
        "      rig.upperAtt.nose.set(0, 1, 0).applyQuaternion(rig.upper.group.quaternion).normalize();\n"
        "      rig.upperAtt.fwdH.copy(_pfw);\n"
        "      rig.upperAtt.right.copy(tiltAxis);\n"
        "      rig.upperAtt.back.copy(_pfw).negate();\n"
        "      rig.upperAtt.quat.copy(rig.upper.group.quaternion);\n"
        "      rig.upperAtt.pitchDeg = 90 - (bellyTilt * 180 / Math.PI);"
    )
    new_catch_block = (
        "    if (isShipCatchLeg) {\n"
        "      const altRaw = tvUpper.v.sample('alt_km', t);\n"
        "      const altS = isNum(altRaw) ? Math.max(0, altRaw) : 0.1;\n"
        "      const spdS = tvUpper.v.sample('speed_kmh', t);\n"
        "      const _pe = new THREE.Vector3().crossVectors(Y_AXIS, this.siteDir).normalize();\n"
        "      const _pn = new THREE.Vector3().crossVectors(this.siteDir, _pe).normalize();\n"
        "      const _pfw = _pn.clone().multiplyScalar(Math.cos(this.az)).addScaledVector(_pe, Math.sin(this.az)).normalize();\n"
        "      const _pr = new THREE.Vector3().crossVectors(_pfw, this.siteDir).normalize();\n"
        "      // Exact chopstick catch height: catchY = totalH * 0.62, forward catch pins at 0.76 * upperH\n"
        "      const catchShipBaseR = 1.00009 + (rig.dim.totalH * 0.62 - rig.dim.upperH * 0.76);\n"
        "      const altAboveCatchKm = Math.max(0, altS - 0.1);\n"
        "      const curR = catchShipBaseR + (altAboveCatchKm / 6371) * this.exag;\n"
        "      const uprightQ = new THREE.Quaternion().setFromUnitVectors(Y_AXIS, this.siteDir);\n"
        "      const flipDone = smooth(81055, 81072, t);\n"
        "      const bellyTilt = (1 - flipDone) * (altS > 25 ? 1.05 : 1.32);\n"
        "      const tiltAxis = _pr.clone();\n"
        "      const tiltQ = new THREE.Quaternion().setFromAxisAngle(tiltAxis, bellyTilt);\n"
        "      // Sit centered inside the twin chopstick arms (X = -R * 0.45 in padGroup local basis)\n"
        "      const armShift = -rig.dim.radius * 0.45 * smooth(81068, 81080, t);\n"
        "      rig.upper.group.position.copy(this.siteDir).multiplyScalar(curR).addScaledVector(_pr, armShift);\n"
        "      rig.upper.group.quaternion.copy(tiltQ).multiply(uprightQ);\n"
        "      rig.upperAtt.up.copy(this.siteDir);\n"
        "      rig.upperAtt.nose.set(0, 1, 0).applyQuaternion(rig.upper.group.quaternion).normalize();\n"
        "      rig.upperAtt.fwdH.copy(_pfw);\n"
        "      rig.upperAtt.right.copy(_pr);\n"
        "      rig.upperAtt.back.copy(_pfw).negate();\n"
        "      rig.upperAtt.quat.copy(rig.upper.group.quaternion);\n"
        "      rig.upperAtt.pitchDeg = 90 - (bellyTilt * 180 / Math.PI);"
    )
    s = replace_once(s, old_catch_block, new_catch_block, "globe.js: exact chopstick catch alignment")

    # 1c. Dedicated CHASE & PAD framing for catch leg so tower + chopsticks + Ship 43 are side-by-side and clear of UI
    s = replace_once(
        s,
        "    if (this.camMode === 'chase') {\n"
        "      const sepFrame = (separated && dtSep >= 0 && dtSep < 42 && rig.first.group.visible)",
        "    if (this.camMode === 'chase' && isShipCatchLeg) {\n"
        "      const _peC = new THREE.Vector3().crossVectors(Y_AXIS, this.siteDir).normalize();\n"
        "      const _pnC = new THREE.Vector3().crossVectors(this.siteDir, _peC).normalize();\n"
        "      const _pfwC = _pnC.clone().multiplyScalar(Math.cos(this.az)).addScaledVector(_peC, Math.sin(this.az)).normalize();\n"
        "      const _prC = new THREE.Vector3().crossVectors(_pfwC, this.siteDir).normalize();\n"
        "      const narrow = (this.camera.aspect || 1.6) < 0.85;\n"
        "      const Hc = rig.dim.totalH;\n"
        "      // Midpoint between tower mast (-4.55*R) and Ship 43 (-0.45*R) so both stand side-by-side\n"
        "      const nearTower = altKm < 1.5;\n"
        "      const midPt = vehCenter.clone().addScaledVector(_prC, nearTower ? -rig.dim.radius * 2.1 : 0);\n"
        "      const dC = Hc * (narrow ? 3.6 : 1.75);\n"
        "      _simCamTgt.copy(midPt)\n"
        "        .addScaledVector(_pfwC, dC * 0.94)\n"
        "        .addScaledVector(_prC, dC * 0.28)\n"
        "        .addScaledVector(this.siteDir, Hc * (narrow ? 0.12 : 0.10));\n"
        "      if (_simCamTgt.length() < 1.00024) _simCamTgt.setLength(1.00024);\n"
        "      // Slight vertical offset keeps ship + tower clear of top header and bottom clock\n"
        "      _simLookTgt.copy(midPt).addScaledVector(this.siteDir, Hc * (narrow ? 0.22 : -0.04));\n"
        "      _simUpTgt.copy(this.siteDir);\n"
        "      const catchFov = narrow ? 50 : 44;\n"
        "      this._shotFov = null;\n"
        "      if (this.camera.fov !== catchFov) { this.camera.fov = catchFov; this.camera.updateProjectionMatrix(); }\n"
        "    } else if (this.camMode === 'pad' && isShipCatchLeg) {\n"
        "      const _peP = new THREE.Vector3().crossVectors(Y_AXIS, this.siteDir).normalize();\n"
        "      const _pnP = new THREE.Vector3().crossVectors(this.siteDir, _peP).normalize();\n"
        "      const _pfwP = _pnP.clone().multiplyScalar(Math.cos(this.az)).addScaledVector(_peP, Math.sin(this.az)).normalize();\n"
        "      const _prP = new THREE.Vector3().crossVectors(_pfwP, this.siteDir).normalize();\n"
        "      const narrow = (this.camera.aspect || 1.6) < 0.85;\n"
        "      const Hp = rig.dim.totalH;\n"
        "      const padPos = this.siteDir.clone().multiplyScalar(1.00009);\n"
        "      _simCamTgt.copy(padPos)\n"
        "        .addScaledVector(_pfwP, Hp * (narrow ? 3.3 : 2.15))\n"
        "        .addScaledVector(_prP, Hp * 0.55)\n"
        "        .addScaledVector(this.siteDir, Hp * 0.38);\n"
        "      if (_simCamTgt.length() < 1.00014) _simCamTgt.setLength(1.00014);\n"
        "      const lookBase = altKm < 1.5\n"
        "        ? padPos.clone().addScaledVector(this.siteDir, Hp * 0.56).addScaledVector(_prP, -rig.dim.radius * 2.0)\n"
        "        : vehCenter.clone();\n"
        "      _simLookTgt.copy(lookBase).addScaledVector(this.siteDir, Hp * (narrow ? 0.2 : 0));\n"
        "      _simUpTgt.copy(this.siteDir);\n"
        "      const padFov = narrow ? 52 : 42;\n"
        "      this._shotFov = null;\n"
        "      if (Math.abs(this.camera.fov - padFov) > 0.05) { this.camera.fov = padFov; this.camera.updateProjectionMatrix(); }\n"
        "    } else if (this.camMode === 'chase') {\n"
        "      const sepFrame = (separated && dtSep >= 0 && dtSep < 42 && rig.first.group.visible)",
        "globe.js: dedicated CHASE & PAD framing for Ship 43 catch leg",
    )

    # Catch leg CHASE: the BH-81 ascent exhaust wake is drawn along the past track. On the descending
    # catch leg the past track is above the ship, so it drew a bright column from the nose to the top
    # of the frame. The landing burn plume below the ship stays. Hide the ascent wake on the catch leg.
    s = replace_once(
        s,
        "      const wakeOn = (this.camMode === 'onboard' || this.camMode === 'chase') && activeTv && activeTv.valid && s.t > 0.5;\n",
        "      const wakeOn = (this.camMode === 'onboard' || this.camMode === 'chase') && activeTv && activeTv.valid && s.t > 0.5 && !(F && F.catchLeg);\n",
        "globe.js: hide ascent exhaust wake on descending catch leg (column above nose)",
    )

    open(p, "w", encoding="utf-8").write(s)

def patch_app_js(site):
    p = os.path.join(site, "app.js")
    s = open(p, encoding="utf-8").read()

    # V-08: exclude non-read (frozen) samples from v.maxSpeed so end card peak speed uses read samples only
    s = replace_once(
        s,
        "  const sp = d.speed_kmh || [], al = d.alt_km || [], qq = d.q_kpa || [], st = d.alt_status || [];\n"
        "  let seen = false;\n"
        "  for (let i = 0; i < n; i++) {\n"
        "    const hasS = isNum(sp[i]), hasA = isNum(al[i]);\n"
        "    if (!seen && (hasS || hasA)) { seen = true; v.firstT = t[i]; }\n"
        "    if (hasS && sp[i] > v.maxSpeed) v.maxSpeed = sp[i];",
        "  const sp = d.speed_kmh || [], al = d.alt_km || [], qq = d.q_kpa || [], st = d.alt_status || [], sst = d.speed_status || [];\n"
        "  let seen = false;\n"
        "  for (let i = 0; i < n; i++) {\n"
        "    const hasS = isNum(sp[i]), hasA = isNum(al[i]);\n"
        "    const spRead = !sst.length || sst[i] === 'read';\n"
        "    if (!seen && (hasS || hasA)) { seen = true; v.firstT = t[i]; }\n"
        "    if (hasS && spRead && sp[i] > v.maxSpeed) v.maxSpeed = sp[i];",
        "app.js: V-08 exclude frozen speed samples from v.maxSpeed",
    )

    # U-07: count only alt_status === 'read' in readAlt (not 'filled') and speed_status === 'read' in readSp
    s = replace_once(
        s,
        "    for (let i = 0; i < v.n; i++) {\n"
        "      if (as[i] === 'model') modelAlt++;\n"
        "      else if (isNum(al[i])) readAlt++;\n"
        "      if (ss[i] !== 'model' && isNum(sp[i])) readSp++;\n"
        "    }",
        "    for (let i = 0; i < v.n; i++) {\n"
        "      if (as[i] === 'model') modelAlt++;\n"
        "      else if (isNum(al[i]) && (!as.length || as[i] === 'read')) readAlt++;\n"
        "      if (isNum(sp[i]) && (!ss.length || ss[i] === 'read')) readSp++;\n"
        "    }",
        "app.js: U-07 count only read samples in readAlt and readSp",
    )

    # Catch-leg banner: include ILLUSTRATION, NOT TELEMETRY in #catch-leg-note cleanly & avoid overlapping ship/controls
    s = replace_once(
        s,
        "    n.textContent = 'Ship 43 reentry and tower catch, T+22:00:20 to T+22:31:29. Gap: no telemetry from T+00:10:06 to T+22:00:20 (about 21 hour coast), not interpolated. Speed is not shown on the HUD from T+22:30:37 and is withheld. No ground track is published for this leg. Proof Mode: no synced webcast embed for this leg.';",
        "    const fullCatchTxt = 'ILLUSTRATION, NOT TELEMETRY (NO GROUND TRACK): Ship 43 held above Starbase pad at webcast altitude. T+22:00:20 to T+22:31:29 (21 h 50 min coast gap from T+00:10:06, not interpolated). Speed withheld from T+22:30:37.';\n"
        "    const shortCatchTxt = 'ILLUSTRATION (NO GROUND TRACK): Ship 43 at webcast altitude, T+22:00:20 to T+22:31:29.';\n"
        "    n.dataset.full = fullCatchTxt;\n"
        "    n.dataset.short = shortCatchTxt;\n"
        "    n.style.borderLeft = '3px solid #ffb03a';\n"
        "    const isMob = Math.min(window.innerWidth || 999, document.documentElement.clientWidth || 999) <= 640;\n"
        "    n.textContent = isMob ? shortCatchTxt : fullCatchTxt;\n"
        "    if (isMob) { n.style.fontSize = '10px'; n.style.padding = '4px 8px'; n.style.maxWidth = 'calc(100vw - 24px)'; }",
        "app.js: merge illustration note cleanly into #catch-leg-note",
    )

    # U-07: provenance panel lists only spans inside the vehicle's own data
    s = replace_once(
        s,
        '  const inc = Array.isArray(an.incomplete) ? an.incomplete : [];\n',
        "  let inc = Array.isArray(an.incomplete) ? an.incomplete : [];\n  // U-07: a listed span that lies entirely outside the vehicle's own data is not part of this flight\n  const incInFlight = inc.filter((x) => {\n    if (x && x.vehicle && F.byId && F.byId[x.vehicle] && isNum(x.t0) && isNum(x.t1)) {\n      const vv = F.byId[x.vehicle];\n      if (isNum(vv.t1) && x.t0 > vv.t1) return false;\n      if (isNum(vv.t0) && x.t1 < vv.t0) return false;\n    }\n    return true;\n  });\n  inc = incInFlight;\n",
        "app.js: U-07 provenance panel omits spans outside vehicle data",
    )

    # Catch leg anomaly badge: ss16_catch.json carries no anomaly result, so the badge fell back to
    # ANOMALY CHECK UNAVAILABLE while the Flight 16 ascent view reads NOT FULLY ASSESSED. The catch leg is
    # the same flight, so carry the ascent file's anomaly result onto the catch leg.
    s = replace_once(
        s,
        "  L.insights = null;\n  return L;\n",
        "  L.insights = null;\n  if (F && F.raw && F.raw.anomalies) {\n    L.anomalies = F.anomalies;\n    if (L.raw) L.raw.anomalies = F.raw.anomalies;\n  }\n  return L;\n",
        "app.js: catch leg inherits Flight 16 anomaly result",
    )

    s = replace_once(
        s,
        "    n.style.position = 'fixed';\n    n.style.left = '8px';\n    n.style.right = rightCss;\n    n.style.top = topPx + 'px';",
        "    // Phone catch framing: the band under the control rows is where Ship 43 and the tower are drawn,\n    // so the note goes below the ship, just above the clock, instead of across the ship.\n    const clkTop = clkShown ? cr.top : window.innerHeight;\n    if (!specialMode && clkShown && clkTop - 70 > 440) {\n      n.style.position = 'fixed';\n      n.style.left = '8px';\n      n.style.right = rightCss;\n      n.style.bottom = Math.ceil(window.innerHeight - clkTop + 6) + 'px';\n      n.style.top = 'auto';\n      n.style.maxWidth = 'none';\n      n.style.margin = '0';\n      n.style.padding = '4px 7px';\n      n.style.fontSize = '9.5px';\n      n.style.lineHeight = '1.22';\n      if (n.dataset.short && n.textContent !== n.dataset.short) n.textContent = n.dataset.short;\n      return;\n    }\n    n.style.position = 'fixed';\n    n.style.left = '8px';\n    n.style.right = rightCss;\n    n.style.top = topPx + 'px';",
        "app.js: phone catch note sits below the ship, above the clock",
    )

    open(p, "w", encoding="utf-8").write(s)

def patch_sim_v10_hud(site):
    p = os.path.join(site, "sim_v10_hud.js")
    s = open(p, encoding="utf-8").read()

    # Catch leg: hide duplicate #v10-illus-badge (already in #catch-leg-note) and keep NAVBALL active when hasData is true
    s = replace_once(
        s,
        "    if (this.illusEl) {\n"
        "      if (isIllustration && simInfo.illustrationNote) {\n"
        "        this.illusEl.textContent = simInfo.illustrationNote;\n"
        "        this.illusEl.hidden = false;\n"
        "      } else {\n"
        "        this.illusEl.hidden = true;\n"
        "      }\n"
        "    }\n"
        "    const vehInRange = (t <= 0) || (t >= veh.t0 && t <= veh.t1);\n"
        "    const hasData = !isIllustration && vehInRange && (!simInfo || simInfo.hasData !== false);",
        "    const isCatchLeg = !!(F && F.catchLeg);\n"
        "    if (this.illusEl) {\n"
        "      if (isIllustration && !isCatchLeg && simInfo.illustrationNote) {\n"
        "        this.illusEl.textContent = simInfo.illustrationNote;\n"
        "        this.illusEl.hidden = false;\n"
        "      } else {\n"
        "        this.illusEl.hidden = true;\n"
        "      }\n"
        "    }\n"
        "    const vehInRange = (t <= 0) || (t >= veh.t0 && t <= veh.t1);\n"
        "    const hasData = (isCatchLeg || !isIllustration) && vehInRange && (!simInfo || simInfo.hasData !== false);",
        "sim_v10_hud.js: avoid duplicate overlapping banner on catch leg & keep NAVBALL live",
    )

    open(p, "w", encoding="utf-8").write(s)

def patch_readout_and_charts(site):
    # V-08: charts.js lab(t) & signed proper_g axis

    # V-08: signed Y-axis for Acceleration chart (proper_g) so negative reentry g (-1.93 g) plots cleanly
    cp = os.path.join(site, "charts.js")
    cs = open(cp, encoding="utf-8").read()
    cs = replace_once(
        cs,
        "        w: 0, h: 0, dpr: 1, max: 1, baseMax: 1, spans: [], ovSpan: null,",
        "        w: 0, h: 0, dpr: 1, min: 0, max: 1, baseMin: 0, baseMax: 1, spans: [], ovSpan: null,",
        "charts.js: V-08 add min/baseMin to chart state",
    )
    cs = replace_once(
        cs,
        "  _y(c, v) {\n"
        "    return c.h - MB - clamp(v / c.max, 0, 1) * (c.h - MT - MB);\n"
        "  }",
        "  _y(c, v) {\n"
        "    const span = Math.max(1e-6, c.max - (c.min || 0));\n"
        "    return c.h - MB - clamp((v - (c.min || 0)) / span, 0, 1) * (c.h - MT - MB);\n"
        "  }",
        "charts.js: V-08 signed _y mapping",
    )
    cs = replace_once(
        cs,
        "    const fr = [0, 0.5, 1];\n"
        "    for (const f of fr) {\n"
        "      const y = Math.round(this._y(c, f * c.max)) + 0.5;\n"
        "      ctx.strokeStyle = f === 0 ? 'rgba(150, 185, 255, 0.22)' : 'rgba(150, 185, 255, 0.08)';\n"
        "      ctx.beginPath(); ctx.moveTo(ML, y); ctx.lineTo(c.w - MR, y); ctx.stroke();\n"
        "      ctx.textBaseline = f === 1 ? 'top' : f === 0 ? 'bottom' : 'middle';\n"
        "      ctx.fillText(axisLabel(f * c.max), ML - 6, f === 1 ? y - 2 : f === 0 ? y + 2 : y);\n"
        "    }",
        "    const lo = c.min || 0, hi = c.max;\n"
        "    const ticks = lo < 0 ? [lo, 0, hi] : [0, hi * 0.5, hi];\n"
        "    for (let ti = 0; ti < ticks.length; ti++) {\n"
        "      const val = ticks[ti];\n"
        "      const y = Math.round(this._y(c, val)) + 0.5;\n"
        "      ctx.strokeStyle = val === 0 ? 'rgba(150, 185, 255, 0.28)' : 'rgba(150, 185, 255, 0.08)';\n"
        "      ctx.beginPath(); ctx.moveTo(ML, y); ctx.lineTo(c.w - MR, y); ctx.stroke();\n"
        "      ctx.textBaseline = ti === ticks.length - 1 ? 'top' : ti === 0 ? 'bottom' : 'middle';\n"
        "      ctx.fillText(axisLabel(val), ML - 6, ti === ticks.length - 1 ? y - 2 : ti === 0 ? y + 2 : y);\n"
        "    }",
        "charts.js: V-08 signed grid ticks for negative proper_g",
    )
    # Compute c.min / c.baseMin for signed proper_g in setFlight + hours on ch-t0/ch-t1 axis
    cs = replace_once(
        cs,
        "      else if (k === 'proper_g') c.max = 6;\n"
        "      else c.max = niceCeil(Math.max(10, F.qPeak || 0) * 1.05);\n"
        "      c.baseMax = c.max;",
        "      else if (k === 'proper_g') c.max = 6;\n"
        "      else c.max = niceCeil(Math.max(10, F.qPeak || 0) * 1.05);\n"
        "      let mn = 0;\n"
        "      if (k === 'proper_g') {\n"
        "        for (const v of F.vehicles) {\n"
        "          const a = v.d.proper_g;\n"
        "          if (Array.isArray(a)) for (let i = 0; i < a.length; i++) if (isNum(a[i]) && a[i] < mn) mn = a[i];\n"
        "        }\n"
        "      }\n"
        "      c.baseMin = mn < 0 ? -niceCeil(Math.abs(mn) * 1.15) : 0;\n"
        "      c.min = c.baseMin;\n"
        "      c.baseMax = c.max;",
        "charts.js: V-08 set signed baseMin/min for proper_g",
    )
    cs = replace_once(
        cs,
        "    const lab = (t) => {\n"
        "      const s = Math.abs(Math.round(t));\n"
        "      const m = Math.floor(s / 60), ss = s % 60;\n"
        "      return 'T' + (t < 0 ? '-' : '+') + (m < 10 ? '0' : '') + m + ':' + (ss < 10 ? '0' : '') + ss;\n"
        "    };",
        "    const lab = (t) => {\n"
        "      const s = Math.abs(Math.round(t));\n"
        "      const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), ss = s % 60;\n"
        "      const body = h > 0\n"
        "        ? ((h < 10 ? '0' : '') + h + ':' + (m < 10 ? '0' : '') + m + ':' + (ss < 10 ? '0' : '') + ss)\n"
        "        : ((m < 10 ? '0' : '') + m + ':' + (ss < 10 ? '0' : '') + ss);\n"
        "      return 'T' + (t < 0 ? '-' : '+') + body;\n"
        "    };",
        "charts.js: V-08 format chart x-axis with hours when >= 3600s",
    )
    open(cp, "w", encoding="utf-8").write(cs)

def patch_hud_and_sim_hud(site):
    # V-08 signed G gauge + T-07 Apollo 11 chart header + U-07 coverage span filter + T-08 version 1.2
    hp = os.path.join(site, "hud.js")
    hs = open(hp, encoding="utf-8").read()

    hs = replace_once(
        hs,
        "    if (chSub) chSub.textContent = (F && (F.isHistoric || F.family === 'historic')) ? 'NASA flight report' : 'webcast overlay';",
        "    if (chSub) chSub.textContent = (F && (F.isHistoric || F.family === 'historic' || F.family === 'saturnv' || F.family === 'sls')) ? 'NASA flight report' : 'webcast overlay';",
        "hud.js: T-07 NASA flight report chart header for Apollo 11 and Artemis I",
    )

    hs = replace_once(
        hs,
        "      const g = rawG == null ? null : Math.max(0, rawG);\n"
        "      const gTxt = g == null ? '--' : g.toFixed(1);\n"
        "      if (p.gTxt !== gTxt) { p.gmNum.textContent = gTxt; p.gTxt = gTxt; }\n"
        "      const gFrac = g == null ? '0.000' : clamp(g / G_MAX, 0, 1).toFixed(3);",
        "      const g = rawG == null ? null : rawG;\n"
        "      const gTxt = g == null ? '--' : g.toFixed(1);\n"
        "      if (p.gTxt !== gTxt) { p.gmNum.textContent = gTxt; p.gTxt = gTxt; }\n"
        "      const gFrac = g == null ? '0.000' : clamp(Math.abs(g) / G_MAX, 0, 1).toFixed(3);",
        "hud.js: V-08 signed G gauge readout (show -0.6 instead of 0.0)",
    )

    # U-07: drop listed spans that lie entirely outside the vehicle's data [t0, t1], and count only listed spans
    hs = replace_once(
        hs,
        "      if (ainc.length) {\n"
        "        h += '<p>Not assessed (' + ainc.length + '):</p><ul>';\n"
        "        for (const it of ainc.slice(0, 20)) {\n"
        "          let when = '';",
        "        const aincIn = ainc.filter((it) => {\n"
        "          if (it && it.vehicle && F.byId && F.byId[it.vehicle] && isNum(it.t0) && isNum(it.t1)) {\n"
        "            const vv = F.byId[it.vehicle];\n"
        "            if (isNum(vv.t1) && it.t0 > vv.t1) return false;\n"
        "            if (isNum(vv.t0) && it.t1 < vv.t0) return false;\n"
        "          }\n"
        "          return true;\n"
        "        });\n"
        "        if (aincIn.length) {\n"
        "        h += '<p>Not assessed (' + aincIn.length + '):</p><ul>';\n"
        "        for (const it of aincIn.slice(0, 20)) {\n"
        "          let when = '';",
        "hud.js: U-07 omit coverage_gap spans outside vehicle data",
    )

    # T-08: unify version string in help footer to 1.2
    hs = replace_once(
        hs,
        "    const tool = F.meta && F.meta.tool ? String(F.meta.tool) : 'flightreplay';",
        "    const tool = F.meta && F.meta.tool ? String(F.meta.tool).replace(/1\\.1\\.0/g, '1.2') : 'flightreplay 1.2';",
        "hud.js: T-08 unify help footer version to 1.2",
    )
    open(hp, "w", encoding="utf-8").write(hs)

    # T-07: SIM HUD FPA tag matches MODELLED badge when altModelled is true
    sp = os.path.join(site, "sim_hud.js")
    ss = open(sp, encoding="utf-8").read()
    if "altModelled" in ss and "elPitchSub" in ss:
        ss = replace_once(
            ss,
            "if (this.elPitchSub) this.elPitchSub.textContent = hasPitch ? 'DERIVED' : 'UNRESOLVED';",
            "if (this.elPitchSub) this.elPitchSub.textContent = hasPitch ? (altModelled ? 'MODELLED' : 'DERIVED') : 'UNRESOLVED';",
            "sim_hud.js: T-07 FPA tag matches MODELLED when altModelled",
        )
        open(sp, "w", encoding="utf-8").write(ss)

def patch_sim_physics(site):
    # U-05: Fix first-step circularization throttle bug (apply maxG clamp on ignition step)
    p = os.path.join(site, "sim", "sim-physics.js")
    s = open(p, encoding="utf-8").read()
    s = replace_once(
        s,
        "      if (vUp <= 0 || tToAp <= 0.55 * tBurn + 2.0) {\n"
        "        this.status = \"circularize\";\n"
        "        this.pitch_deg = 0.0;\n"
        "        this.throttle = 1.0;\n"
        "        this.events.push({ t: this.t, label: \"Stage 2 Circularization Ignition\" });\n"
        "      }",
        "      if (vUp <= 0 || tToAp <= 0.55 * tBurn + 2.0) {\n"
        "        this.status = \"circularize\";\n"
        "        this.pitch_deg = 0.0;\n"
        "        const maxThr = (stage.maxG && stage.maxG > 0)\n"
        "          ? Math.min(1.0, (stage.maxG * G0 * curMass) / Math.max(1.0, stage.thrustVac))\n"
        "          : 1.0;\n"
        "        this.throttle = Math.max(0.05, maxThr);\n"
        "        this.events.push({ t: this.t, label: \"Stage 2 Circularization Ignition\" });\n"
        "      }",
        "sim-physics.js: U-05 clamp circularization ignition throttle by stage.maxG",
    )
    open(p, "w", encoding="utf-8").write(s)

def patch_tlm_panel(site):
    # V-10: Use exact USSA76 speedOfSoundKmh matching NAVBALL, DERIVED/MODELLED tag, pad-rest 1.00 g, and z-index below endcard/help
    p = os.path.join(site, "tlm_panel.js")
    s = open(p, encoding="utf-8").read()
    s = replace_once(
        s,
        "function soundKmh(altKm) {\n"
        "  const a = Math.max(0, altKm);\n"
        "  if (a < 11) return 1225.0 - 14.8 * a;\n"
        "  if (a < 25) return 1062.0;\n"
        "  return 1095.0;\n"
        "}",
        "function soundKmh(altKm) {\n"
        "  if (!isNum(altKm) || altKm >= 86.0) return null;\n"
        "  const h = Math.max(0, altKm);\n"
        "  let T;\n"
        "  if (h < 11) T = 288.15 - 6.5 * h;\n"
        "  else if (h < 20) T = 216.65;\n"
        "  else if (h < 32) T = 216.65 + 1.0 * (h - 20);\n"
        "  else if (h < 47) T = 228.65 + 2.8 * (h - 32);\n"
        "  else if (h < 51) T = 270.65;\n"
        "  else if (h < 71) T = 270.65 - 2.8 * (h - 51);\n"
        "  else T = 214.65 - 2.0 * (h - 71);\n"
        "  return Math.sqrt(1.4 * 287.05287 * Math.max(150, T)) * 3.6;\n"
        "}",
        "tlm_panel.js: V-10 exact USSA76 speedOfSoundKmh matching NAVBALL",
    )
    s = replace_once(
        s,
        "    const sp = byKey.speed_kmh, al = byKey.alt_km;\n"
        "    if (sp && al && sp.value != null && al.value != null && al.value < 80) this._setCell('mach', (sp.value / soundKmh(al.value)).toFixed(2), 'MODEL');\n"
        "    else this._setCell('mach', '--', sp && al && sp.value != null && al.value != null ? 'N/A ABOVE 80 KM' : 'WITHHELD');",
        "    const sp = byKey.speed_kmh, al = byKey.alt_km;\n"
        "    if (t <= 0 && (!sp || sp.value == null || sp.value <= 1)) {\n"
        "      if (!sp || sp.value == null) this._setCell('speed_kmh', '0', 'PAD');\n"
        "      if (!byKey.proper_g || byKey.proper_g.value == null) this._setCell('proper_g', '1.00', 'PAD');\n"
        "    }\n"
        "    const sos = (sp && al && sp.value != null && al.value != null) ? soundKmh(al.value) : null;\n"
        "    const machTag = (al && String(al.status || '').toLowerCase() === 'model') ? 'MODELLED' : 'DERIVED';\n"
        "    if (sos && sos > 0) this._setCell('mach', (sp.value / sos).toFixed(2), machTag);\n"
        "    else this._setCell('mach', '--', sp && al && sp.value != null && al.value != null ? 'N/A ABOVE 86 KM' : 'WITHHELD');",
        "tlm_panel.js: V-10 Mach parity + DERIVED/MODELLED tag + pad rest",
    )
    open(p, "w", encoding="utf-8").write(s)

    cp = os.path.join(site, "tlm.css")
    cs = open(cp, encoding="utf-8").read()
    cs = replace_once(
        cs,
        "  width: 214px; padding: 8px 10px 7px; border-radius: 10px; z-index: 17;",
        "  width: 214px; padding: 8px 10px 7px; border-radius: 10px; z-index: 6;",
        "tlm.css: V-10 z-index below endcard (7) and help panel (30)",
    )
    open(cp, "w", encoding="utf-8").write(cs)

def patch_compare_html(site):
    # T-12 (time_uncertainty_s), F-24/F-49 (no SpaceX-only disclaimer), U-08 (tag modelled/tainted deltas)
    p = os.path.join(site, "compare", "index.html")
    s = open(p, encoding="utf-8").read()

    # T-12: read time_uncertainty_s from data file
    s = replace_once(
        s,
        "var uSec = (ev && ev.uncertainty_s != null) ? ev.uncertainty_s : ((ev && ev._fid === 'ss16' && ev.t >= 455) ? 3 : 2);",
        "var uSec = (ev && ev.time_uncertainty_s != null) ? ev.time_uncertainty_s : ((ev && ev.uncertainty_s != null) ? ev.uncertainty_s : ((ev && ev._fid === 'ss16' && ev.t >= 455) ? 3 : 2));",
        "compare/index.html: T-12 read ev.time_uncertainty_s",
    )

    # F-24/F-49: no SpaceX-only disclaimer in meta description
    s = s.replace("not SpaceX data", "not official launch provider data")
    print("  [patched] compare/index.html: F-24/F-49 multi-provider disclaimer")

    # U-08: add tagged delta (B - A) in chart hover readout when both sides have values, marking modelled/tainted
    s = replace_once(
        s,
        "      groups.forEach(function (g) {\n"
        "        var p = null;\n"
        "        for (var i = 0; i < g.s.pts.length; i++) { if (g.s.pts[i].t === state.cursorT) { p = g.s.pts[i]; break; } }\n"
        "        var color = FLIGHT_COLORS[g.side][g.s.lower ? 'lower' : 'upper'];\n"
        "        var txt;\n"
        "        if (!p || p.v === null) txt = 'no data';\n"
        "        else if (!usable(p)) txt = fmtNum(p.v, m.digits) + ' ' + m.unit + ' (tainted: speed ' + p.ss + ', alt ' + p.as + '; hidden)';\n"
        "        else {\n"
        "          txt = fmtNum(p.v, m.digits) + ' ' + m.unit + (p.clean ? '' : ' (tainted: speed ' + p.ss + ', alt ' + p.as + ')');\n"
        "          svg.appendChild(svgEl('circle', { cx: cx, cy: Y(p.v), r: 4, fill: color, stroke: '#04060b', 'stroke-width': 1.5 }));\n"
        "        }\n"
        "        lines.push('<span style=\"color:' + color + '\">' + g.side.toUpperCase() + ' ' + esc(stageLabel(g.s.stage)) + '</span>: ' + esc(txt));\n"
        "      });",
        "      var sidePt = { a: null, b: null };\n"
        "      groups.forEach(function (g) {\n"
        "        var p = null;\n"
        "        for (var i = 0; i < g.s.pts.length; i++) { if (g.s.pts[i].t === state.cursorT) { p = g.s.pts[i]; break; } }\n"
        "        var color = FLIGHT_COLORS[g.side][g.s.lower ? 'lower' : 'upper'];\n"
        "        var txt;\n"
        "        if (!p || p.v === null) txt = 'no data';\n"
        "        else if (!usable(p)) txt = fmtNum(p.v, m.digits) + ' ' + m.unit + ' (tainted: speed ' + p.ss + ', alt ' + p.as + '; hidden)';\n"
        "        else {\n"
        "          if (!sidePt[g.side]) sidePt[g.side] = p;\n"
        "          txt = fmtNum(p.v, m.digits) + ' ' + m.unit + (p.clean ? '' : (p.as === 'model' ? ' (modelled)' : ' (tainted: speed ' + p.ss + ', alt ' + p.as + ')'));\n"
        "          svg.appendChild(svgEl('circle', { cx: cx, cy: Y(p.v), r: 4, fill: color, stroke: '#04060b', 'stroke-width': 1.5 }));\n"
        "        }\n"
        "        lines.push('<span style=\"color:' + color + '\">' + g.side.toUpperCase() + ' ' + esc(stageLabel(g.s.stage)) + '</span>: ' + esc(txt));\n"
        "      });\n"
        "      if (sidePt.a && sidePt.b) {\n"
        "        var dv = sidePt.b.v - sidePt.a.v;\n"
        "        var dTag = (!sidePt.a.clean || !sidePt.b.clean) ? ((sidePt.a.as === 'model' || sidePt.b.as === 'model') ? ' (modelled)' : ' (tainted)') : '';\n"
        "        lines.push('<span style=\"color:#9fb4d6\">DELTA (B - A)</span>: ' + (dv >= 0 ? '+' : '') + fmtNum(dv, m.digits) + ' ' + m.unit + dTag);\n"
        "      }",
        "compare/index.html: U-08 tag delta when either side is modelled or tainted",
    )

    open(p, "w", encoding="utf-8").write(s)

def main():
    if len(sys.argv) < 2:
        print("Usage: patch_batch2_frontend.py <site_dir>")
        sys.exit(1)
    site = sys.argv[1]
    print(f"Applying Batch 2 frontend patches in {site} ...")
    patch_globe_js(site)
    patch_app_js(site)
    patch_sim_v10_hud(site)
    patch_readout_and_charts(site)
    patch_hud_and_sim_hud(site)
    patch_sim_physics(site)
    patch_tlm_panel(site)
    patch_compare_html(site)
    print("Batch 2 frontend patches complete.")

if __name__ == "__main__":
    main()
