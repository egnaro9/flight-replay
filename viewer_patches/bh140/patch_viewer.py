#!/usr/bin/env python3
"""Apply Round 5 frontend patches (V-01, V-07, V-02 gauge tags, V-03, V-13 end card, V-06 Compare)
to a Flight Replay site tree. Idempotent and checks every replacement."""
import os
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

def patch_app_js(site):
    p = os.path.join(site, "app.js")
    s = open(p, encoding="utf-8").read()

    # V-13: carry lowerBound onto stats.peakAlt for end card >= prefix
    s = replace_once(
        s,
        "      peakAlt: { value: peakAltV.maxAlt, veh: peakAltV, t: peakAltV.maxAltT, model: peakAltV.maxAltModel },",
        "      peakAlt: { value: peakAltV.maxAlt, veh: peakAltV, t: peakAltV.maxAltT, model: peakAltV.maxAltModel, lowerBound: !!events.find((e) => e.key === 'apogee' && (!e.veh || e.veh === peakAltV) && e.bound === 'lower') },",
        "app.js: V-13 stats.peakAlt.lowerBound",
    )

    # V-07a: include leg=catch in SHARE url when catch leg is active
    s = replace_once(
        s,
        "  let url = 'https://flightreplay.org/?flight=' + encodeURIComponent(F.name) +\n"
        "    '&t=' + encodeURIComponent(String(tSec)) +\n"
        "    '&cam=' + encodeURIComponent(S.camMode);\n"
        "  if (S.analysisMode) url += '&mode=analysis';",
        "  let url = 'https://flightreplay.org/?flight=' + encodeURIComponent(F.name) +\n"
        "    '&t=' + encodeURIComponent(String(tSec)) +\n"
        "    '&cam=' + encodeURIComponent(S.camMode);\n"
        "  if (F.catchLeg) url += '&leg=catch';\n"
        "  if (S.analysisMode) url += '&mode=analysis';",
        "app.js: V-07 shareMoment leg=catch",
    )

    # V-07b: show clear message when ?flight=<unknown> is not found
    s = replace_once(
        s,
        "  const want = Q.get('flight');\n"
        "  const entry = S.index.find((e) => e.name === want) || S.index[0];\n"
        "  await loadFlight(entry, true);",
        "  const want = Q.get('flight');\n"
        "  const matched = want ? S.index.find((e) => e.name === want) : null;\n"
        "  const entry = matched || S.index[0];\n"
        "  await loadFlight(entry, true);\n"
        "  if (want && !matched) {\n"
        "    const msg = 'Flight \"' + want + '\" not found in catalog. Showing ' + entry.name + ' instead.';\n"
        "    hud.notice('FLIGHT NOT FOUND', msg, '#ffb03a', S.wall);\n"
        "    let ub = document.getElementById('unknown-flight-banner');\n"
        "    if (!ub) {\n"
        "      ub = document.createElement('div');\n"
        "      ub.id = 'unknown-flight-banner';\n"
        "      ub.setAttribute('role', 'status');\n"
        "      ub.style.cssText = 'position:fixed;top:54px;left:50%;transform:translateX(-50%);z-index:900;background:rgba(30,18,6,0.94);color:#ffd27a;border:1px solid rgba(255,176,58,0.65);border-radius:6px;padding:7px 12px;font:500 12px/1.35 var(--mono,monospace);max-width:min(92vw,520px);text-align:center;box-shadow:0 4px 16px rgba(0,0,0,0.45);';\n"
        "      document.body.appendChild(ub);\n"
        "    }\n"
        "    ub.textContent = msg;\n"
        "  }",
        "app.js: V-07 unknown flight id banner",
    )

    open(p, "w", encoding="utf-8").write(s)

def patch_globe_js(site):
    p = os.path.join(site, "globe.js")
    s = open(p, encoding="utf-8").read()

    # V-01 & V-03: detect isShipCatchLeg and oneTrackUpper right before '// First stage'
    s = replace_once(
        s,
        "    // First stage\n"
        "    let altFHeld = 0;\n"
        "    if (tvFirst && tvFirst.valid) {",
        "    // V-01 (Ship 43 catch leg) & V-03 (one-track Electron second stage after staging)\n"
        "    const isShipCatchLeg = !!(F && F.catchLeg && tvUpper && tvUpper.valid);\n"
        "    const oneTrackUpper = !!(F && F.vehicles && F.vehicles.length === 1 && tvFirst && tvFirst.valid && tvFirst.v && tvFirst.v.id === 'rocket' && separated);\n\n"
        "    // First stage\n"
        "    let altFHeld = 0;\n"
        "    if (tvFirst && tvFirst.valid && !oneTrackUpper && !isShipCatchLeg) {",
        "globe.js: V-01/V-03 flags and first-stage guard",
    )

    # V-01 & V-03: Upper stage rendering for catch leg and oneTrackUpper
    s = replace_once(
        s,
        "    // Upper stage\n"
        "    if (!separated) {",
        "    // Upper stage\n"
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
        "      rig.upperAtt.pitchDeg = 90 - (bellyTilt * 180 / Math.PI);\n"
        "      const inLandBurn = t >= 81055 && t <= 81081.6 && altS < 3.5;\n"
        "      const thCatch = inLandBurn ? (0.85 * (1 - smooth(81080.5, 81081.6, t))) : 0;\n"
        "      const landShape = inLandBurn ? { len: 0.36, rad: 0.34, op: 0.72, land: 1 } : undefined;\n"
        "      rig.upper.plume.update(thCatch, altS, wall, inLandBurn ? 3 : 0, landShape);\n"
        "      if (rig.upper.rcs) rig.upper.rcs.update((t >= 81040 && t < 81076) ? 0.55 : 0, wall, t);\n"
        "      if (rig.upper.reentry) {\n"
        "        let reInt = 0;\n"
        "        if (altS > 14 && altS < 95 && isNum(spdS) && spdS > 2500) {\n"
        "          const rho = Math.exp(-Math.max(0, altS - 18) / 14.5);\n"
        "          const vNorm = clamp((spdS - 2500) / 8000, 0, 1.5);\n"
        "          reInt = clamp(vNorm * vNorm * (0.45 + 1.8 * rho) * smooth(95, 68, altS) * smooth(14, 24, altS), 0, 1.15);\n"
        "        }\n"
        "        rig.upper.reentry.update(reInt, wall);\n"
        "      }\n"
        "      rig.upper.group.visible = true;\n"
        "      upperThrust = {\n"
        "        thrust: thCatch,\n"
        "        phase: t >= 81081 ? 'TOWER CATCH' : (inLandBurn ? 'LANDING BURN' : (altS < 20 ? 'DESCENT' : 'REENTRY')),\n"
        "        engines: inLandBurn ? 3 : 0,\n"
        "      };\n"
        "    } else if (oneTrackUpper) {\n"
        "      liftPos(tvFirst.pos, _simPos);\n"
        "      const nxt = sampleNext(tvFirst, t, _simNext);\n"
        "      const gDeg = this._gammaAt(tvFirst.v, t);\n"
        "      computeAttitude(_simPos, nxt, this.az, gDeg, rig.upperAtt, 0);\n"
        "      rig.upper.group.position.copy(_simPos);\n"
        "      rig.upper.group.quaternion.copy(rig.upperAtt.quat);\n"
        "      const altU = tvFirst.v.sample('alt_km', t) || 80;\n"
        "      upperThrust = computeThrustAndPhase(F, tvFirst.v, t);\n"
        "      rig.upper.plume.update(upperThrust.thrust, altU, wall, upperThrust.engines);\n"
        "      if (rig.upper.rcs) rig.upper.rcs.update(0, wall, t);\n"
        "      if (rig.upper.reentry) rig.upper.reentry.update(0, wall);\n"
        "      rig.upper.group.visible = true;\n"
        "    } else if (!separated) {",
        "globe.js: V-01 catch leg & V-03 oneTrackUpper ship rendering",
    )

    # V-01 & V-03: active vehicle selection & catch leg illustration note
    s = replace_once(
        s,
        "    const useUpper = !wantBoosterCatch && separated && rig.upper.group.visible && ((active && active.v.role === 'upper') || !rig.first.group.visible);\n"
        "    const activeTv = useUpper ? tvUpper : (wantBoosterCatch ? tvFirst : (tvFirst && tvFirst.valid ? tvFirst : active));",
        "    const useUpper = isShipCatchLeg || oneTrackUpper || (!wantBoosterCatch && separated && rig.upper.group.visible && ((active && active.v.role === 'upper') || !rig.first.group.visible));\n"
        "    const activeTv = oneTrackUpper ? tvFirst : (useUpper ? tvUpper : (wantBoosterCatch ? tvFirst : (tvFirst && tvFirst.valid ? tvFirst : active)));",
        "globe.js: V-01/V-03 useUpper and activeTv",
    )

    s = replace_once(
        s,
        "      isIllustration: isCatchIllustration,\n"
        "      illustrationNote: isCatchIllustration\n"
        "        ? 'ILLUSTRATION, NOT TELEMETRY: booster data ends at ' + fmtMMSS(ciNow.tStart) + ' (source: webcast SUPER HEAVY LANDING marker)'\n"
        "        : '',",
        "      isIllustration: isCatchIllustration || isShipCatchLeg,\n"
        "      illustrationNote: isShipCatchLeg\n"
        "        ? 'ILLUSTRATION, NOT TELEMETRY (NO GROUND TRACK): Ship 43 held above Starbase pad at webcast altitude'\n"
        "        : (isCatchIllustration\n"
        "          ? 'ILLUSTRATION, NOT TELEMETRY: booster data ends at ' + fmtMMSS(ciNow.tStart) + ' (source: webcast SUPER HEAVY LANDING marker)'\n"
        "          : ''),",
        "globe.js: V-01 catch leg illustrationNote",
    )

    # V-01: keep tower/pad visible in CHASE near catch leg landing
    s = replace_once(
        s,
        "    rig.padGroup.visible = this.camMode === 'pad' || altKm < (this.camMode === 'onboard' ? 8.5 : 3.7);",
        "    rig.padGroup.visible = this.camMode === 'pad' || (isShipCatchLeg && altKm < 12.0) || altKm < (this.camMode === 'onboard' ? 8.5 : 3.7);",
        "globe.js: V-01 padGroup visible during catch leg",
    )

    open(p, "w", encoding="utf-8").write(s)

def patch_sim_vehicles_js(site):
    p = os.path.join(site, "sim_vehicles.js")
    s = open(p, encoding="utf-8").read()

    # V-03: treat one-track rocket vehicle as 'upper' after staging/MECO
    s = replace_once(
        s,
        "  else if (mecoT != null && Math.abs(t - mecoT) <= 3.5 && v.role === 'first') phase = 'MECO';\n"
        "  else if (stagT != null && Math.abs(t - stagT) <= 4.0) phase = 'STAGE SEP';\n"
        "  else if (secoT != null && Math.abs(t - secoT) <= 5.0 && v.role === 'upper') phase = 'SECO';\n"
        "  else if (secoT != null && t > secoT + 5 && v.role === 'upper') phase = 'COAST TO APOGEE';\n"
        "  else if (v.role === 'first' && mecoT != null && t > mecoT + 3.5) {\n"
        "    if (thrust > 0.15) phase = (isNum(altC) && altC < 15) ? 'LANDING BURN' : 'BOOSTBACK / ENTRY';\n"
        "    else phase = 'BALLISTIC COAST';\n"
        "  } else if (v.role === 'upper' && thrust > 0.15) {\n"
        "    phase = F.family === 'starship' ? 'SHIP ASCENT' : (F.family === 'sls' ? 'ICPS / ORION COAST' : (F.family === 'saturnv' ? 'S-II / S-IVB BURN' : 'STAGE 2 BURN'));\n"
        "  } else if (thrust > 0.15) {\n"
        "    phase = isNum(q) && q > 20 ? 'ASCENT (HIGH Q)' : 'ASCENT';\n"
        "  }\n\n"
        "  if (v.role === 'first' && mecoT != null && t > mecoT + 3.5 && thrust > 0.05 && phase === 'COAST') {\n"
        "    phase = 'BOOSTBACK';\n"
        "  }",
        "  else if (mecoT != null && Math.abs(t - mecoT) <= 3.5 && v.role === 'first') phase = 'MECO';\n"
        "  else if (stagT != null && Math.abs(t - stagT) <= 4.0) phase = 'STAGE SEP';\n"
        "  else if (secoT != null && Math.abs(t - secoT) <= 5.0 && (v.role === 'upper' || (v.id === 'rocket' && F.vehicles && F.vehicles.length === 1))) phase = 'SECO';\n"
        "  else if (secoT != null && t > secoT + 5 && (v.role === 'upper' || (v.id === 'rocket' && F.vehicles && F.vehicles.length === 1))) phase = 'COAST TO APOGEE';\n"
        "  else if (v.id === 'rocket' && F.vehicles && F.vehicles.length === 1 && ((stagT != null && t > stagT + 0.5) || (mecoT != null && t > mecoT + 3.5))) {\n"
        "    phase = thrust > 0.05 ? 'STAGE 2 BURN' : 'SECOND STAGE COAST';\n"
        "  } else if (v.role === 'first' && mecoT != null && t > mecoT + 3.5) {\n"
        "    if (thrust > 0.15) phase = (isNum(altC) && altC < 15) ? 'LANDING BURN' : 'BOOSTBACK / ENTRY';\n"
        "    else phase = 'BALLISTIC COAST';\n"
        "  } else if (v.role === 'upper' && thrust > 0.15) {\n"
        "    phase = F.family === 'starship' ? 'SHIP ASCENT' : (F.family === 'sls' ? 'ICPS / ORION COAST' : (F.family === 'saturnv' ? 'S-II / S-IVB BURN' : 'STAGE 2 BURN'));\n"
        "  } else if (thrust > 0.15) {\n"
        "    phase = isNum(q) && q > 20 ? 'ASCENT (HIGH Q)' : 'ASCENT';\n"
        "  }\n\n"
        "  if (v.role === 'first' && !(v.id === 'rocket' && F.vehicles && F.vehicles.length === 1) && mecoT != null && t > mecoT + 3.5 && thrust > 0.05 && phase === 'COAST') {\n"
        "    phase = 'BOOSTBACK';\n"
        "  }",
        "sim_vehicles.js: V-03 Electron stage 2 burn phase",
    )

    open(p, "w", encoding="utf-8").write(s)

def patch_hud_and_style(site):
    p = os.path.join(site, "hud.js")
    s = open(p, encoding="utf-8").read()

    # V-02: capture tagEl in gaugeRefs
    s = replace_once(
        s,
        "    unit: el.querySelector('.g-unit'), unit0: (el.querySelector('.g-unit') || {}).textContent || '', gap: false,\n"
        "    txt: null, da: null, vis: null, model: false,",
        "    unit: el.querySelector('.g-unit'), unit0: (el.querySelector('.g-unit') || {}).textContent || '', gap: false,\n"
        "    tagEl: el.querySelector('.g-tag'), txt: null, da: null, vis: null, model: false, filled: false,",
        "hud.js: V-02 gaugeRefs tagEl & filled",
    )

    # V-03: no STAGE 2 TELEMETRY UNAVAILABLE chip for one-track rocket flights
    s = replace_once(
        s,
        "    if (!v) {\n"
        "      if (role === 'upper') {\n"
        "        slot.innerHTML = '<div class=\"veh-unavail\" title=\"No separate upper stage telemetry overlay was published for this flight.\">STAGE 2 TELEMETRY UNAVAILABLE</div>';\n"
        "      }\n"
        "      return;\n"
        "    }",
        "    if (!v) {\n"
        "      const isOneTrackRocket = !!(this.F && this.F.vehicles && this.F.vehicles.length === 1 && this.F.vehicles[0].id === 'rocket');\n"
        "      if (role === 'upper' && !isOneTrackRocket) {\n"
        "        slot.innerHTML = '<div class=\"veh-unavail\" title=\"No separate upper stage telemetry overlay was published for this flight.\">STAGE 2 TELEMETRY UNAVAILABLE</div>';\n"
        "      }\n"
        "      return;\n"
        "    }",
        "hud.js: V-03 suppress STAGE 2 TELEMETRY UNAVAILABLE for one-track rocket",
    )

    # V-02: enable tag element on BOTH speed and altitude gauges
    s = replace_once(
        s,
        "    const gauges = gaugeHTML('SPEED', 'km/h', false) + gaugeHTML('ALTITUDE', 'km', true);",
        "    const gauges = gaugeHTML('SPEED', 'km/h', true) + gaugeHTML('ALTITUDE', 'km', true);",
        "hud.js: V-02 enable g-tag on SPEED gauge too",
    )

    # V-02 & V-04: tag filled values on both gauges & suppress g when speed is not a direct read
    s = replace_once(
        s,
        "      const model = al != null && v.status('alt_status', tRead) === 'model';\n"
        "      if (p.al.model !== model) { p.al.el.classList.toggle('model', model); p.al.model = model; }\n\n"
        "      const atRest = shown && tRead <= 0 && (sp == null || sp <= 1);\n"
        "      const rawG = atRest ? 1.0 : (shown ? v.sample('proper_g', tRead) : null);",
        "      const spSt = sp != null ? v.status('speed_status', tRead) : null;\n"
        "      const alSt = al != null ? v.status('alt_status', tRead) : null;\n"
        "      const spFilled = sp != null && spSt === 'filled';\n"
        "      if (p.sp.filled !== spFilled) {\n"
        "        p.sp.el.classList.toggle('filled', spFilled);\n"
        "        if (p.sp.tagEl) p.sp.tagEl.textContent = spFilled ? 'FILLED' : '';\n"
        "        p.sp.filled = spFilled;\n"
        "      }\n"
        "      const model = al != null && alSt === 'model';\n"
        "      const alFilled = al != null && !model && alSt === 'filled';\n"
        "      if (p.al.model !== model || p.al.filled !== alFilled) {\n"
        "        p.al.el.classList.toggle('model', model);\n"
        "        p.al.el.classList.toggle('filled', alFilled);\n"
        "        if (p.al.tagEl) p.al.tagEl.textContent = model ? 'MODEL' : (alFilled ? 'FILLED' : '');\n"
        "        p.al.model = model;\n"
        "        p.al.filled = alFilled;\n"
        "      }\n\n"
        "      const atRest = shown && tRead <= 0 && (sp == null || sp <= 1) && spSt !== 'filled';\n"
        "      const spIsRead = spSt == null || spSt === 'read';\n"
        "      const rawG = atRest ? 1.0 : (shown && spIsRead ? v.sample('proper_g', tRead) : null);",
        "hud.js: V-02/V-04 filled tags on speed & alt gauges and no g on non-read speed",
    )

    # V-13: carry >= onto end card PEAK ALTITUDE when lower bound
    s = replace_once(
        s,
        "    if (st.peakAlt && st.peakAlt.value > 0) {\n"
        "      g += cell('PEAK ALTITUDE', st.peakAlt.value.toFixed(1), 'km',\n"
        "        esc(st.peakAlt.veh.label) + (st.peakAlt.model ? ' (modelled)' : '') + ' ' + fmtClock(st.peakAlt.t, false));\n"
        "    }",
        "    if (st.peakAlt && st.peakAlt.value > 0) {\n"
        "      g += cell('PEAK ALTITUDE', (st.peakAlt.lowerBound ? '>= ' : '') + st.peakAlt.value.toFixed(1), 'km',\n"
        "        esc(st.peakAlt.veh.label) + (st.peakAlt.model ? ' (modelled)' : '') + ' ' + fmtClock(st.peakAlt.t, false));\n"
        "    }",
        "hud.js: V-13 >= on end card PEAK ALTITUDE lower bound",
    )

    open(p, "w", encoding="utf-8").write(s)

    # style.css: show .g-tag for .gauge.filled too
    cp = os.path.join(site, "style.css")
    cs = open(cp, encoding="utf-8").read()
    cs = replace_once(
        cs,
        ".gauge.model .g-tag { opacity: 1; }",
        ".gauge.model .g-tag, .gauge.filled .g-tag { opacity: 1; }",
        "style.css: V-02 .gauge.filled .g-tag visible",
    )
    open(cp, "w", encoding="utf-8").write(cs)

def patch_compare(site):
    # V-06: Compare with two Electron flights (rocket track in compare3d.js & compare/index.html)
    p3 = os.path.join(site, "compare", "compare3d.js")
    s3 = open(p3, encoding="utf-8").read()
    s3 = replace_once(
        s3,
        "function stageLabel(s) {\n"
        "  return { booster: 'Booster', ship: 'Ship', stage1: 'Stage 1', stage2: 'Stage 2' }[s] || s || '--';\n"
        "}",
        "function stageLabel(s) {\n"
        "  return { booster: 'Booster', ship: 'Ship', stage1: 'Stage 1', stage2: 'Stage 2', rocket: 'Rocket' }[s] || s || '--';\n"
        "}",
        "compare3d.js: V-06 stageLabel rocket",
    )
    s3 = replace_once(
        s3,
        "  const lowerKey = raw.vehicles.booster ? 'booster' : (raw.vehicles.stage1 ? 'stage1' : null);\n"
        "  const upperKey = raw.vehicles.ship ? 'ship' : (raw.vehicles.stage2 ? 'stage2' : null);",
        "  const lowerKey = raw.vehicles.booster ? 'booster' : (raw.vehicles.stage1 ? 'stage1' : (raw.vehicles.rocket ? 'rocket' : null));\n"
        "  const upperKey = raw.vehicles.ship ? 'ship' : (raw.vehicles.stage2 ? 'stage2' : null);",
        "compare3d.js: V-06 lowerKey rocket fallback",
    )
    s3 = replace_once(
        s3,
        "  const lowerPts = extractStage(lowerKey);\n"
        "  const upperPts = extractStage(upperKey);",
        "  let lowerPts = extractStage(lowerKey);\n"
        "  let upperPts = extractStage(upperKey);",
        "compare3d.js: V-06 mutable lowerPts/upperPts",
    )
    s3 = replace_once(
        s3,
        "  // Build primary combined track: lower up to sepT, upper after sepT (or whichever is available)",
        "  // V-06: For one-track rocket flights (e.g. Electron), split at sepT into Stage 1 and Stage 2 labels\n"
        "  if (lowerKey === 'rocket' && !upperPts.length && lowerPts.length && isFinite(sepT)) {\n"
        "    const s1 = [], s2 = [];\n"
        "    for (const p of lowerPts) {\n"
        "      if (p.t <= sepT) { p.stage = 'stage1'; s1.push(p); }\n"
        "      else { p.stage = 'stage2'; s2.push(p); }\n"
        "    }\n"
        "    lowerPts = s1;\n"
        "    upperPts = s2;\n"
        "  }\n\n"
        "  // Build primary combined track: lower up to sepT, upper after sepT (or whichever is available)",
        "compare3d.js: V-06 split one-track rocket at sepT",
    )
    open(p3, "w", encoding="utf-8").write(s3)

    ph = os.path.join(site, "compare", "index.html")
    sh = open(ph, encoding="utf-8").read()
    sh = replace_once(
        sh,
        "  var LOWER = { booster: 1, stage1: 1 };\n"
        "  var STAGE_ORDER = ['booster', 'stage1', 'ship', 'stage2'];",
        "  var LOWER = { booster: 1, stage1: 1, rocket: 1 };\n"
        "  var STAGE_ORDER = ['booster', 'stage1', 'rocket', 'ship', 'stage2'];",
        "compare/index.html: V-06 LOWER & STAGE_ORDER rocket",
    )
    sh = replace_once(
        sh,
        "function stageLabel(s) { return { booster: 'booster', ship: 'ship', stage1: 'stage 1', stage2: 'stage 2' }[s] || s; }",
        "function stageLabel(s) { return { booster: 'booster', ship: 'ship', stage1: 'stage 1', stage2: 'stage 2', rocket: 'rocket' }[s] || s; }",
        "compare/index.html: V-06 stageLabel rocket",
    )
    open(ph, "w", encoding="utf-8").write(sh)

def main():
    if len(sys.argv) < 2:
        print("Usage: patch_viewer.py <site_dir>")
        sys.exit(1)
    site = sys.argv[1]
    print(f"Patching viewer files in {site} ...")
    patch_app_js(site)
    patch_globe_js(site)
    patch_sim_vehicles_js(site)
    patch_hud_and_style(site)
    patch_compare(site)
    print("Viewer patches complete.")

if __name__ == "__main__":
    main()
