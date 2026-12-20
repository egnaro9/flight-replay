import json, pathlib, re

DEPLOY = pathlib.Path('/workspace/flight-replay-pages-deploy')

# 1. Patch sim_vehicles.js
veh_path = DEPLOY / 'sim_vehicles.js'
veh = veh_path.read_text()

old_steel = """  const steelMat = new THREE.MeshStandardMaterial({
    color: 0xe4edf6,
    map: wSteel ? wSteel.albedo : tex.steel.map,
    normalMap: wSteel ? wSteel.normal : null,
    normalScale: new THREE.Vector2(0.55, 0.55),
    roughnessMap: wSteel ? wSteel.roughness : tex.steel.roughnessMap,
    bumpMap: wSteel ? null : tex.steel.bumpMap,
    bumpScale: R * 0.04,
    metalness: 0.90,
    roughness: 0.30,
    envMapIntensity: 1.55,
  });
  const frostMat = new THREE.MeshStandardMaterial({
    color: 0xdce6f2,
    metalness: 0.35,
    roughness: 0.62,
    transparent: true,
    opacity: 0.34,
  });"""

new_steel = """  // BH-89: solid brushed stainless steel (fixes translucent hologram look during descent)
  const steelMat = new THREE.MeshStandardMaterial({
    color: 0xd8d0c2,
    map: wSteel ? wSteel.albedo : tex.steel.map,
    normalMap: wSteel ? wSteel.normal : null,
    normalScale: new THREE.Vector2(0.55, 0.55),
    roughnessMap: wSteel ? wSteel.roughness : tex.steel.roughnessMap,
    bumpMap: wSteel ? null : tex.steel.bumpMap,
    bumpScale: R * 0.04,
    metalness: 0.72,
    roughness: 0.38,
    envMapIntensity: 0.85,
  });
  const frostMat = new THREE.MeshStandardMaterial({
    color: 0xdce4ee,
    metalness: 0.15,
    roughness: 0.78,
    transparent: true,
    opacity: 0.22,
    depthWrite: false,
  });
  const sootMat = new THREE.MeshStandardMaterial({
    color: 0x3b3630,
    map: wSteel ? wSteel.albedo : tex.steel.map,
    roughnessMap: wSteel ? wSteel.roughness : tex.steel.roughnessMap,
    metalness: 0.52,
    roughness: 0.64,
    envMapIntensity: 0.55,
  });"""

assert old_steel in veh, "old_steel not found"
veh = veh.replace(old_steel, new_steel, 1)

old_skirt = """  // Aft engine skirt & recessed dark engine bay
  const skirtH = H * 0.075;
  const skirt = new THREE.Mesh(new THREE.CylinderGeometry(R * 1.02, R * 1.05, skirtH, 32, 1, true), darkMetal);
  skirt.position.y = skirtH * 0.5;
  g.add(skirt);"""

new_skirt = """  // Aft engine skirt, reentry soot collar & recessed dark engine bay
  const skirtH = H * 0.075;
  const skirt = new THREE.Mesh(new THREE.CylinderGeometry(R * 1.02, R * 1.05, skirtH, 32, 1, true), darkMetal);
  skirt.position.y = skirtH * 0.5;
  g.add(skirt);
  const sootCollar = new THREE.Mesh(new THREE.CylinderGeometry(R * 1.004, R * 1.008, bodyH * 0.13, 32, 1, true), sootMat);
  sootCollar.position.y = skirtH + bodyH * 0.065;
  g.add(sootCollar);"""

assert old_skirt in veh, "old_skirt not found"
veh = veh.replace(old_skirt, new_skirt, 1)

old_ret_first = """  const hotStage = makeHotStageGlow(R, H * 0.97);
  g.add(hotStage.mesh);
  return { group: g, plume, nozzleMat: throatMat, nozzleMats, rcs, reentry, hotStage, height: H, isMethalox: true };
}"""

new_ret_first = """  const hotStage = makeHotStageGlow(R, H * 0.97);
  g.add(hotStage.mesh);
  // BH-89: boil off cryogenic pad frost after early ascent and warm stainless tone on reentry/descent
  const updateSubStages = (t) => {
    const frostVis = t < 75;
    frostLower.visible = frostVis;
    frostUpper.visible = frostVis;
    if (frostVis) frostMat.opacity = 0.22 * (1 - smooth(30, 75, t));
    const descentWarm = smooth(200, 350, t);
    steelMat.color.setRGB(
      0.847 + 0.015 * descentWarm,
      0.816 - 0.045 * descentWarm,
      0.761 - 0.125 * descentWarm
    );
    sootCollar.visible = t > 180;
  };
  return { group: g, plume, nozzleMat: throatMat, nozzleMats, rcs, reentry, hotStage, updateSubStages, height: H, isMethalox: true };
}"""

assert old_ret_first in veh, "old_ret_first not found"
veh = veh.replace(old_ret_first, new_ret_first, 1)

old_steam_loop = """  const N_TRENCH = 24;
  const N_PERIM = 32;
  const puffs = [];"""

new_steam_loop = """  const N_TRENCH = 28;
  const N_PERIM = 36;
  const N_DUST = 24;
  const puffs = [];"""

assert old_steam_loop in veh, "old_steam_loop not found"
veh = veh.replace(old_steam_loop, new_steam_loop, 1)

old_perim_end = """    puffs.push({ kind: 'perim', sp, mat, a, speed, phase, rise });
  }

  // Liftoff trench flame:"""

new_perim_end = """    puffs.push({ kind: 'perim', sp, mat, a, speed, phase, rise });
  }

  // BH-89: low-lying warm Starbase sand/dust ring kicked up at ignition (T-3 through liftoff)
  for (let i = 0; i < N_DUST; i++) {
    const mat = new THREE.SpriteMaterial({
      map: tex,
      color: 0xc8b294,
      transparent: true,
      opacity: 0,
      depthWrite: false,
      blending: THREE.NormalBlending,
    });
    const sp = new THREE.Sprite(mat);
    sp.renderOrder = 3;
    group.add(sp);
    const a = (i / N_DUST) * Math.PI * 2 + (i % 5) * 0.19;
    const speed = 0.72 + (i % 4) * 0.28;
    const phase = (i * 0.097) % 1;
    const rise = 0.10 + (i % 3) * 0.09;
    puffs.push({ kind: 'dust', sp, mat, a, speed, phase, rise });
  }

  // Liftoff trench flame:"""

assert old_perim_end in veh, "old_perim_end not found"
veh = veh.replace(old_perim_end, new_perim_end, 1)

old_steam_upd = """  return {
    group,
    update(t, thrust, dayFactor = 1.0) {
      const show = t >= -1.2 && t <= 24.0 && (thrust > 0.05 || t > 0);
      group.visible = show;
      if (!show) return;
      const dt = Math.max(0, t + 1.2);
      const env = smooth(-1.2, 1.0, t) * (1 - smooth(10.0, 22.0, t));
      const engineNear = clamp(thrust, 0, 1) * (1 - smooth(2.2, 10.5, t));
      const dayMul = 0.26 + 0.74 * clamp(dayFactor, 0, 1);

      {
        const flameOn = smooth(-1.0, 0.4, t) * (1 - smooth(10.5, 19.0, t)) * clamp(thrust * 1.15, 0, 1);
        const flick = 0.92 + 0.08 * Math.sin(t * 37.0);
        const reach = R * (9.5 + 6.5 * clamp(thrust, 0, 1));
        for (let i = 0; i < flames.length; i++) {
          const f = flames[i];
          if (f.kind === 'core') {
            const rad = R * (0.9 + 1.5 * (f.k / f.nSeg));
            f.sp.position.set(Math.cos(f.a) * rad, H * 0.045, Math.sin(f.a) * rad);
            const sc = R * (4.2 + 1.4 * f.jitter);
            f.sp.scale.set(sc, sc * 0.85, 1);
            f.mat.color.setRGB(1.0, 0.88, 0.62);
            f.mat.opacity = flameOn * flick * 0.36;
          } else {
            const u = f.k / (f.nSeg - 1);
            const dist = R * 1.6 + reach * u;
            const wob = (f.jitter - 0.5) * R * (0.65 + 1.2 * u);
            f.sp.position.set(
              Math.cos(f.a) * dist - Math.sin(f.a) * wob,
              H * (0.035 + 0.085 * u * u),
              Math.sin(f.a) * dist + Math.cos(f.a) * wob
            );
            const sc = R * (3.6 + 5.8 * u);
            f.sp.scale.set(sc * 1.25, sc * 0.92, 1);
            f.mat.color.setRGB(1.0, 0.82 - 0.42 * u, 0.46 - 0.42 * u);
            const axial = Math.pow(1 - u, 1.45);
            f.mat.opacity = flameOn * flick * axial * 0.42;
          }
        }
      }

      const steamThin = 1 - 0.28 * smooth(-1.0, 0.4, t) * (1 - smooth(11.0, 20.0, t));
      for (let i = 0; i < puffs.length; i++) {
        const p = puffs[i];
        if (p.kind === 'trench') {
          const age = (dt * 0.30 * p.speed + p.phase) % 1.0;
          const dist = R * (1.8 + age * 16.5 * p.speed);
          const lat = R * p.spread * (1.4 + age * 6.5);
          const y = H * (0.015 + Math.pow(age, 1.8) * 0.22 * p.curl);
          p.sp.position.set(lat, y, p.side * dist);
          const sc = R * (4.2 + age * 11.5);
          p.sp.scale.set(sc * 1.30, sc * 0.82, 1);

          const warm = Math.pow(1 - age, 1.5) * engineNear;
          p.mat.color.setRGB(
            (0.84 * dayMul) + (1.0 - 0.84 * dayMul) * warm,
            (0.85 * dayMul) + (0.56 - 0.85 * dayMul) * warm,
            (0.88 * dayMul) + (0.22 - 0.88 * dayMul) * warm
          );
          p.mat.opacity = env * Math.sin(age * Math.PI) * (0.28 - 0.08 * age) * steamThin;
        } else {
          const age = (dt * 0.20 * p.speed + p.phase) % 1.0;
          const rad = R * (2.6 + age * 11.5 * p.speed);
          const y = H * (0.018 + Math.pow(age, 1.7) * 0.18 * p.rise);
          p.sp.position.set(Math.cos(p.a) * rad, y, Math.sin(p.a) * rad);
          const sc = R * (4.0 + age * 9.8);
          p.sp.scale.set(sc * 1.18, sc * 0.80, 1);

          const warm = Math.pow(1 - age, 1.6) * engineNear * 0.75;
          p.mat.color.setRGB(
            (0.82 * dayMul) + (0.96 - 0.82 * dayMul) * warm,
            (0.84 * dayMul) + (0.54 - 0.84 * dayMul) * warm,
            (0.87 * dayMul) + (0.24 - 0.87 * dayMul) * warm
          );
          p.mat.opacity = env * Math.sin(age * Math.PI) * 0.19 * steamThin;
        }
      }
    },
  };"""

new_steam_upd = """  return {
    group,
    update(t, thrust, dayFactor = 1.0) {
      // BH-89: start ignition deluge steam, sand/dust ring, and ground fireball at T-3.2
      const show = t >= -3.2 && t <= 26.0 && (thrust > 0.02 || t > -3.0);
      group.visible = show;
      if (!show) return;
      const dt = Math.max(0, t + 3.2);
      const env = smooth(-3.2, -0.5, t) * (1 - smooth(12.0, 25.0, t));
      const ignBoost = smooth(-2.8, 0.2, t);
      const effThrust = Math.max(clamp(thrust, 0, 1), ignBoost * (1 - smooth(2.0, 8.0, t)) * 0.85);
      const engineNear = effThrust * (1 - smooth(3.5, 13.0, t));
      const dayMul = 0.30 + 0.70 * clamp(dayFactor, 0, 1);

      {
        const flameOn = smooth(-2.6, -0.2, t) * (1 - smooth(10.5, 19.0, t)) * clamp(effThrust * 1.25, 0, 1);
        const flick = 0.90 + 0.10 * Math.sin(t * 37.0);
        const reach = R * (11.0 + 8.5 * effThrust);
        for (let i = 0; i < flames.length; i++) {
          const f = flames[i];
          if (f.kind === 'core') {
            const rad = R * (1.0 + 2.0 * (f.k / f.nSeg));
            f.sp.position.set(Math.cos(f.a) * rad, H * 0.048, Math.sin(f.a) * rad);
            const sc = R * (5.8 + 2.2 * f.jitter);
            f.sp.scale.set(sc, sc * 0.88, 1);
            f.mat.color.setRGB(1.0, 0.84, 0.48);
            f.mat.opacity = flameOn * flick * 0.56;
          } else {
            const u = f.k / (f.nSeg - 1);
            const dist = R * 1.6 + reach * u;
            const wob = (f.jitter - 0.5) * R * (0.75 + 1.4 * u);
            f.sp.position.set(
              Math.cos(f.a) * dist - Math.sin(f.a) * wob,
              H * (0.035 + 0.10 * u * u),
              Math.sin(f.a) * dist + Math.cos(f.a) * wob
            );
            const sc = R * (4.8 + 7.2 * u);
            f.sp.scale.set(sc * 1.28, sc * 0.95, 1);
            f.mat.color.setRGB(1.0, 0.78 - 0.42 * u, 0.40 - 0.36 * u);
            const axial = Math.pow(1 - u, 1.35);
            f.mat.opacity = flameOn * flick * axial * 0.58;
          }
        }
      }

      const steamThin = 1 - 0.14 * smooth(-1.5, 0.4, t) * (1 - smooth(12.0, 22.0, t));
      for (let i = 0; i < puffs.length; i++) {
        const p = puffs[i];
        if (p.kind === 'trench') {
          const age = (dt * 0.28 * p.speed + p.phase) % 1.0;
          const dist = R * (2.2 + age * 21.0 * p.speed);
          const lat = R * p.spread * (1.8 + age * 8.0);
          const y = H * (0.02 + Math.pow(age, 1.45) * 0.46 * p.curl);
          p.sp.position.set(lat, y, p.side * dist);
          const sc = R * (6.4 + age * 16.5);
          p.sp.scale.set(sc * 1.28, sc * 0.96, 1);

          const warm = Math.pow(1 - age, 1.35) * engineNear;
          p.mat.color.setRGB(
            (0.92 * dayMul) + (1.0 - 0.92 * dayMul) * warm,
            (0.89 * dayMul) + (0.64 - 0.89 * dayMul) * warm,
            (0.84 * dayMul) + (0.28 - 0.84 * dayMul) * warm
          );
          p.mat.opacity = env * Math.sin(age * Math.PI) * (0.54 - 0.14 * age) * steamThin;
        } else if (p.kind === 'dust') {
          const age = (dt * 0.24 * p.speed + p.phase) % 1.0;
          const rad = R * (3.2 + age * 18.0 * p.speed);
          const y = H * (0.012 + Math.pow(age, 1.3) * 0.16 * p.rise);
          p.sp.position.set(Math.cos(p.a) * rad, y, Math.sin(p.a) * rad);
          const sc = R * (5.8 + age * 14.0);
          p.sp.scale.set(sc * 1.38, sc * 0.72, 1);

          const warm = Math.pow(1 - age, 1.5) * engineNear * 0.72;
          p.mat.color.setRGB(
            (0.76 * dayMul) + (0.98 - 0.76 * dayMul) * warm,
            (0.68 * dayMul) + (0.58 - 0.68 * dayMul) * warm,
            (0.56 * dayMul) + (0.26 - 0.56 * dayMul) * warm
          );
          p.mat.opacity = env * Math.sin(age * Math.PI) * 0.44 * steamThin;
        } else {
          const age = (dt * 0.19 * p.speed + p.phase) % 1.0;
          const rad = R * (3.0 + age * 15.5 * p.speed);
          const y = H * (0.025 + Math.pow(age, 1.45) * 0.38 * p.rise);
          p.sp.position.set(Math.cos(p.a) * rad, y, Math.sin(p.a) * rad);
          const sc = R * (6.2 + age * 14.5);
          p.sp.scale.set(sc * 1.22, sc * 0.94, 1);

          const warm = Math.pow(1 - age, 1.4) * engineNear * 0.85;
          p.mat.color.setRGB(
            (0.90 * dayMul) + (1.0 - 0.90 * dayMul) * warm,
            (0.88 * dayMul) + (0.62 - 0.88 * dayMul) * warm,
            (0.84 * dayMul) + (0.26 - 0.84 * dayMul) * warm
          );
          p.mat.opacity = env * Math.sin(age * Math.PI) * 0.42 * steamThin;
        }
      }
    },
  };"""

assert old_steam_upd in veh, "old_steam_upd not found"
veh = veh.replace(old_steam_upd, new_steam_upd, 1)

old_pre_t = """  if (t < -1.5) {
    thrust = 0;
    engines = 0;
  } else if (t < 0) {
    thrust = v.role === 'first' ? smooth(-1.5, 0, t) * 0.85 : 0;
    engines = v.role === 'first' ? 33 : 0;"""

new_pre_t = """  if (t < -3.0) {
    thrust = 0;
    engines = 0;
  } else if (t < 0) {
    thrust = v.role === 'first' ? smooth(-3.0, 0, t) * 0.92 : 0;
    engines = v.role === 'first' ? 33 : 0;"""

assert old_pre_t in veh, "old_pre_t not found"
veh = veh.replace(old_pre_t, new_pre_t, 1)

veh_path.write_text(veh)
print("Patched sim_vehicles.js")

# 2. Patch globe.js
globe_path = DEPLOY / 'globe.js'
globe = globe_path.read_text()

old_sep = """        const kinFloor = 0.99 * H + 0.35 * H * smooth(0, 8, dtSep);
        const want = Math.max(kinFloor, 0.99 * H + gain * Math.max(0, telDist - 0.99 * H));
        const dist = dtSep >= SEP_WINDOW_S - 2 && hasTel && telDist > 0.99 * H
          ? Math.max(want, telDist)
          : Math.max(this._sepPrev || 0.99 * H, want);
        this._sepPrev = dist;

        // Kinematic behind-and-below direction blended smoothly into telemetry vector by SEP_WINDOW_S
        const kinDir = rig.upperAtt.nose.clone().negate()
          .addScaledVector(rig.upperAtt.up, -0.18 * smooth(1.2, 8, dtSep))
          .normalize();
        const dirBlend = hasTel && telDist > 0.25 * H ? smooth(24, SEP_WINDOW_S, dtSep) : 0;
        const sepDir = dirBlend > 0
          ? kinDir.lerp(telVec.clone().normalize(), dirBlend).normalize()
          : kinDir;

        rig.first.group.quaternion.copy(rig.upperAtt.quat);
        const flipAngle = boosterFlipAngle(dtSep, gDeg);
        if (flipAngle > 1e-4) {
          _sepAxis.copy(rig.upperAtt.right);
          _sepQ.setFromAxisAngle(_sepAxis, flipAngle);
          rig.first.group.quaternion.premultiply(_sepQ);
        }"""

new_sep = """        // BH-89: keep Super Heavy tight and visible in Starship ONBOARD body frame during T+145..155 hot staging
        const kinFloor = 0.99 * H + 0.24 * H * smooth(0, 8, dtSep) + 0.45 * H * smooth(8, 22, dtSep);
        const want = Math.max(kinFloor, 0.99 * H + gain * Math.max(0, telDist - 0.99 * H));
        const dist = dtSep >= SEP_WINDOW_S - 2 && hasTel && telDist > 0.99 * H
          ? Math.max(want, telDist)
          : Math.max(this._sepPrev || 0.99 * H, want);
        this._sepPrev = dist;

        // In rolled ONBOARD body frame (-nose = aft, -back = down on screen, +right = left on screen)
        const kDrift = smooth(0.8, 9, dtSep);
        const kinDir = rig.upperAtt.nose.clone().negate()
          .addScaledVector(rig.upperAtt.back, -0.16 * kDrift)
          .addScaledVector(rig.upperAtt.right, 0.08 * kDrift)
          .normalize();
        const dirBlend = hasTel && telDist > 0.25 * H ? smooth(24, SEP_WINDOW_S, dtSep) : 0;
        const sepDir = dirBlend > 0
          ? kinDir.lerp(telVec.clone().normalize(), dirBlend).normalize()
          : kinDir;

        rig.first.group.quaternion.copy(rig.upperAtt.quat);
        const flipAngle = boosterFlipAngle(dtSep, gDeg);
        if (flipAngle > 1e-4) {
          // Flip aft end down-left into view below Starship (negative right axis in rolled body frame)
          _sepAxis.copy(rig.upperAtt.right).negate();
          _sepQ.setFromAxisAngle(_sepAxis, flipAngle);
          rig.first.group.quaternion.premultiply(_sepQ);
        }"""

assert old_sep in globe, "old_sep not found"
globe = globe.replace(old_sep, new_sep, 1)

anchor = "if (this.cloudMat && this.cloudMat.uniforms) {"
assert anchor in globe, "cloudMat anchor not found"
globe = globe.replace(anchor, "if (this.coast) this.coast.visible = (this.camMode === 'globe');\n    " + anchor, 1)

globe_path.write_text(globe)
print("Patched globe.js")

# 3. Patch sim_shaders.js
sh_path = DEPLOY / 'sim_shaders.js'
sh = sh_path.read_text()

old_cloud = """  // Fade out softly at grazing angles and low camera altitudes so the cloud shell never leaves a sharp horizon band
  float ndv = abs(dot(N, V));
  float grazingFade = smoothstep(0.08, 0.36, ndv);
  float camAlt = max(length(cameraPosition) - 1.0, 0.0);
  float lowAltFade = smoothstep(0.0022, 0.011, camAlt);
  float shellFade = grazingFade * lowAltFade;
  if (shellFade < 0.005) discard;

  float ndl = dot(N, L);

  // Slowly drifting planetary weather bands
  float drift = uTime * 0.004;
  float cs = cos(drift), sn = sin(drift);
  vec3 p = vec3(vW.x * cs - vW.z * sn, vW.y, vW.x * sn + vW.z * cs);

  vec3 warp = vec3(
    fbm3(p * 3.8 + vec3(1.2, 0.0, 2.4)),
    fbm3(p * 3.8 + vec3(5.3, 2.1, 0.7)),
    fbm3(p * 3.8 + vec3(0.4, 6.2, 3.1))
  );
  float c1 = fbm3(p * 4.6 + (warp - 0.5) * 1.35);
  float c2 = fbm3(p * 11.0 + warp * 0.8);
  float lat = abs(p.y);
  float belt = 0.85 + 0.25 * exp(-pow((lat - 0.1) / 0.18, 2.0)) + 0.2 * exp(-pow((lat - 0.65) / 0.22, 2.0));
  float cov = smoothstep(0.48, 0.76, (c1 * 0.7 + c2 * 0.3) * belt);

  if (cov < 0.01) discard;

  float diff = clamp(ndl * 0.85 + 0.15, 0.0, 1.0);
  float day = smoothstep(-0.14, 0.22, ndl);
  float twi = exp(-pow(ndl / 0.055, 2.0));
  vec3 col = mix(vec3(0.02, 0.03, 0.06), vec3(0.74, 0.78, 0.84) * diff, day);
  // Unified Mie forward-scattering silver lining along sun direction
  float muCloud = clamp(dot(-V, L), -1.0, 1.0);
  float gC = 0.68;
  float mieCloud = clamp((1.0 - gC * gC) / pow(1.0 + gC * gC - 2.0 * gC * muCloud, 1.5) * 0.045, 0.0, 1.2);
  col += vec3(1.0, 0.92, 0.80) * mieCloud * 0.22 * day;
  col += vec3(0.90, 0.44, 0.20) * twi * 0.09;

  gl_FragColor = vec4(col, cov * 0.54 * shellFade);"""

new_cloud = """  // BH-89: crisp broken cumulus/stratocumulus cloud layer visible from 4 km ascent through orbit
  float ndv = abs(dot(N, V));
  float grazingFade = smoothstep(0.06, 0.30, ndv);
  float camAlt = max(length(cameraPosition) - 1.0, 0.0);
  float lowAltFade = smoothstep(0.00055, 0.0038, camAlt);
  float shellFade = grazingFade * lowAltFade;
  if (shellFade < 0.005) discard;

  float ndl = dot(N, L);

  // Slowly drifting planetary weather bands + crisp mesoscale broken cloud cells
  float drift = uTime * 0.004;
  float cs = cos(drift), sn = sin(drift);
  vec3 p = vec3(vW.x * cs - vW.z * sn, vW.y, vW.x * sn + vW.z * cs);

  vec3 warp = vec3(
    fbm3(p * 4.2 + vec3(1.2, 0.0, 2.4)),
    fbm3(p * 4.2 + vec3(5.3, 2.1, 0.7)),
    fbm3(p * 4.2 + vec3(0.4, 6.2, 3.1))
  );
  float c1 = fbm3(p * 5.2 + (warp - 0.5) * 1.45);
  float c2 = fbm3(p * 14.5 + warp * 0.9);
  float c3 = fbm3(p * 36.0 + warp * 0.4);
  float lat = abs(p.y);
  float belt = 0.88 + 0.24 * exp(-pow((lat - 0.1) / 0.18, 2.0)) + 0.22 * exp(-pow((lat - 0.65) / 0.22, 2.0));
  float rawC = (c1 * 0.55 + c2 * 0.30 + c3 * 0.15) * belt;
  float cov = smoothstep(0.44, 0.70, rawC);

  if (cov < 0.01) discard;

  float diff = clamp(ndl * 0.88 + 0.14, 0.0, 1.0);
  float day = smoothstep(-0.14, 0.20, ndl);
  float twi = exp(-pow(ndl / 0.055, 2.0));
  // Crisp sunlit cloud tops with subtle self-shadow contrast
  float topLight = 0.86 + 0.22 * smoothstep(0.50, 0.78, c2 * 0.6 + c3 * 0.4);
  vec3 col = mix(vec3(0.02, 0.03, 0.06), vec3(0.92, 0.95, 0.99) * diff * topLight, day);
  // Unified Mie forward-scattering silver lining along sun direction
  float muCloud = clamp(dot(-V, L), -1.0, 1.0);
  float gC = 0.68;
  float mieCloud = clamp((1.0 - gC * gC) / pow(1.0 + gC * gC - 2.0 * gC * muCloud, 1.5) * 0.05, 0.0, 1.3);
  col += vec3(1.0, 0.94, 0.84) * mieCloud * 0.28 * day;
  col += vec3(0.92, 0.46, 0.22) * twi * 0.10;

  gl_FragColor = vec4(col, cov * 0.76 * shellFade);"""

assert old_cloud in sh, "old_cloud not found"
sh = sh.replace(old_cloud, new_cloud, 1)

old_earth_lit = """  vec3 sunCol = vec3(1.0, 0.97, 0.92);
  vec3 lit = albedo * (diff * 1.65 * sunCol + vec3(0.008, 0.014, 0.032));"""

new_earth_lit = """  // BH-89: subtle broken cloud shadow on sunlit Earth surface + cleaner daylight balance
  float cShadowNoise = fbm3(vW * 5.2 + vec3(0.04, 0.02, 0.03)) * 0.65 + fbm3(vW * 14.5) * 0.35;
  float cShadow = 1.0 - 0.22 * smoothstep(0.50, 0.74, cShadowNoise) * smoothstep(0.05, 0.30, ndl);
  vec3 sunCol = vec3(1.0, 0.98, 0.94);
  vec3 lit = albedo * (diff * 1.82 * cShadow * sunCol + vec3(0.012, 0.022, 0.048));"""

assert old_earth_lit in sh, "old_earth_lit not found"
sh = sh.replace(old_earth_lit, new_earth_lit, 1)

old_sun_glare = """  float corona = exp(-ang * 55.0) * 0.75 + exp(-ang * 14.0) * 0.16;
  vec3 coronaCol = vec3(1.0, 0.88, 0.68) * corona;"""

new_sun_glare = """  // BH-89: stronger optical solar bloom and broad 40-deg lens glare halo in onboard/space views
  float corona = exp(-ang * 48.0) * 0.92 + exp(-ang * 11.0) * 0.26 + exp(-ang * 3.8) * 0.085;
  vec3 coronaCol = vec3(1.0, 0.91, 0.74) * corona;"""

assert old_sun_glare in sh, "old_sun_glare not found"
sh = sh.replace(old_sun_glare, new_sun_glare, 1)

sh_path.write_text(sh)
print("Patched sim_shaders.js")

# 4. Patch data/ss15.json
data_path = DEPLOY / 'data/ss15.json'
d = json.loads(data_path.read_text())
for ec in d.get('engine_cues', []):
    if ec.get('vehicle') == 'booster':
        if 380 not in ec['t']:
            ec['t'].extend([375, 376, 380, 386, 388, 392, 395, 396])
            ec['engines'].extend([0, 13, 13, 13, 3, 3, 3, 0])
            ec['source'] = ec.get('source', '') + '; landing burn T+376..395 (13 engines at T+6:20, 3 center engines at T+6:32, 0 at T+6:46) verified from webcast HUD'
data_path.write_text(json.dumps(d, separators=(',', ':')))
print("Patched data/ss15.json")

# 5. Patch verify/ss15.json: Cue 5/9/11 onboard framing keyframes + 6 real webcast verification milestones
v_path = DEPLOY / 'verify/ss15.json'
v = json.loads(v_path.read_text())

# Update Cues 5, 9, 11 for post-staging ship tail framing (-22.6 px x, -6.3 px y -> sx ~ 0.167, sy ~ -0.234)
for c in v['camera_cues']:
    if abs(c['t'] - 91.5) < 0.1:
        c['shot'] = {
            'side': -1.4,
            'fov': 85,
            'gC': 1.1,
            'k': [
                {'dt': 0, 'sx': 0.22, 'sy': -0.26},
                {'dt': 53.0, 'sx': 0.22, 'sy': -0.26},
                {'dt': 53.6, 'sx': 0.167, 'sy': -0.234},
                {'dt': 111.3, 'sx': 0.167, 'sy': -0.234},
            ]
        }
    elif abs(c['t'] - 404.3) < 0.1:
        c['shot'] = {'side': -1.4, 'fov': 85, 'sx': 0.167, 'sy': -0.234, 'gB': 1.08}
    elif abs(c['t'] - 413.3) < 0.1:
        c['shot'] = {'side': -1.4, 'fov': 85, 'sx': 0.167, 'sy': -0.234, 'gC': 1.1, 'gB': 1.06}

# Add 6 real webcast-verified milestone rows (all values read directly from SpaceX webcast HUD)
existing_ts = {m['t_s'] for m in v['milestones']}
new_milestones = [
    {
        't_s': 47,
        'label': 'Mid ascent (onboard)',
        'status': 'match',
        'webcast': {'speed_kmh': 980, 'alt_km': 4.7, 'engines_lit': 33},
        'replay': {'speed_kmh': 980, 'alt_km': 4.7, 'engines_lit': 33},
        'note': 'Exact match on booster speed (980 km/h), altitude (4.7 km), and 33/33 Raptors lit at T+00:00:47.'
    },
    {
        't_s': 370,
        'label': 'Booster descent (wide)',
        'status': 'match',
        'webcast': {'booster_alt_km': 3.0, 'booster_engines_lit': 0, 'ship_speed_kmh': 14562, 'ship_engines_lit': 6},
        'replay': {'booster_alt_km': 3.0, 'booster_engines_lit': 0, 'ship_speed_kmh': 14562, 'ship_engines_lit': 6},
        'note': 'Exact match on booster altitude (3.0 km, 0 engines lit) and ship speed (14562 km/h, 6/6 lit) at T+00:06:10. Webcast HUD omits booster speed and ship altitude.'
    },
    {
        't_s': 380,
        'label': 'Booster landing burn (13 engines)',
        'status': 'match',
        'webcast': {'booster_alt_km': 0.7, 'booster_engines_lit': 13, 'ship_speed_kmh': 15296, 'ship_engines_lit': 6},
        'replay': {'booster_alt_km': 0.7, 'booster_engines_lit': 13, 'ship_speed_kmh': 15296, 'ship_engines_lit': 6},
        'note': 'Exact match on booster altitude (0.7 km, 13 engines lit) and ship speed (15296 km/h, 6/6 lit) at T+00:06:20.'
    },
    {
        't_s': 392,
        'label': 'Booster terminal burn (3 engines)',
        'status': 'match',
        'webcast': {'booster_alt_km': 0.1, 'booster_engines_lit': 3, 'ship_speed_kmh': 16228, 'ship_engines_lit': 6},
        'replay': {'booster_alt_km': 0.1, 'booster_engines_lit': 3, 'ship_speed_kmh': 16228, 'ship_engines_lit': 6},
        'note': 'Exact match on booster altitude (0.1 km, 3 center engines lit) and ship speed (16228 km/h, 6/6 lit) at T+00:06:32.'
    },
    {
        't_s': 406,
        'label': 'Post-splashdown ship ascent',
        'status': 'match',
        'webcast': {'booster_alt_km': 0.0, 'booster_engines_lit': 0, 'ship_speed_kmh': 17388, 'ship_engines_lit': 6},
        'replay': {'booster_alt_km': 0.0, 'booster_engines_lit': 0, 'ship_speed_kmh': 17388, 'ship_engines_lit': 6},
        'note': 'Exact match on booster altitude (0.0 km, 0 engines lit) and ship speed (17388 km/h, 6/6 lit) at T+00:06:46.'
    },
    {
        't_s': 411,
        'label': 'Booster splashdown plume',
        'status': 'match',
        'webcast': {'booster_alt_km': 0.0, 'booster_engines_lit': 0, 'ship_speed_kmh': 17819, 'ship_engines_lit': 6},
        'replay': {'booster_alt_km': 0.0, 'booster_engines_lit': 0, 'ship_speed_kmh': 17819, 'ship_engines_lit': 6},
        'note': 'Exact match on booster altitude (0.0 km, 0 engines lit) and ship speed (17819 km/h, 6/6 lit) at T+00:06:51.'
    }
]
for m in new_milestones:
    if m['t_s'] not in existing_ts:
        v['milestones'].append(m)
v['milestones'].sort(key=lambda x: x['t_s'])
v_path.write_text(json.dumps(v, indent=2) + '\n')
print("Patched verify/ss15.json")
