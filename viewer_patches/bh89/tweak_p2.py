import pathlib, json

DEPLOY = pathlib.Path('/workspace/flight-replay-pages-deploy')

# 1. globe.js: make Super Heavy clearly visible below-left of Starship at T+145..155 + realistic narrow landing burn plume
gp = DEPLOY / 'globe.js'
g = gp.read_text()

old_sep2 = """        // In rolled ONBOARD body frame (-nose = aft, -back = down on screen, +right = left on screen)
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

new_sep2 = """        // In rolled ONBOARD body frame (-nose = aft, -back = down on screen, +right = left on screen)
        const kDrift = smooth(0.5, 6.5, dtSep);
        const kinDir = rig.upperAtt.nose.clone().negate()
          .addScaledVector(rig.upperAtt.back, -0.42 * kDrift)
          .addScaledVector(rig.upperAtt.right, 0.34 * kDrift)
          .normalize();
        const dirBlend = hasTel && telDist > 0.25 * H ? smooth(24, SEP_WINDOW_S, dtSep) : 0;
        const sepDir = dirBlend > 0
          ? kinDir.lerp(telVec.clone().normalize(), dirBlend).normalize()
          : kinDir;

        rig.first.group.quaternion.copy(rig.upperAtt.quat);
        const flipAngle = boosterFlipAngle(dtSep, gDeg);
        if (flipAngle > 1e-4) {
          // Pitch booster aft end down-left into clear onboard view below Starship (matches real T+149.2 webcast)
          _sepAxis.copy(rig.upperAtt.right).addScaledVector(rig.upperAtt.back, 0.35).normalize();
          _sepQ.setFromAxisAngle(_sepAxis, flipAngle * 0.85);
          rig.first.group.quaternion.premultiply(_sepQ);
        }"""

assert old_sep2 in g, "old_sep2 not found"
g = g.replace(old_sep2, new_sep2, 1)

# Narrow, realistic landing burn plume when 3..13 engines fire at low altitude (< 3 km) after separation
old_first_plume = "rig.first.plume.update(firstThrust.thrust, altF, wall, firstThrust.engines);"
new_first_plume = """const landShape = (separated && altF < 3.5 && firstThrust.engines > 0 && firstThrust.engines <= 15)
        ? { len: firstThrust.engines <= 5 ? 0.28 : 0.45, rad: firstThrust.engines <= 5 ? 0.32 : 0.56, op: firstThrust.engines <= 5 ? 0.52 : 0.68 }
        : undefined;
      rig.first.plume.update(firstThrust.thrust, altF, wall, firstThrust.engines, landShape);"""

assert old_first_plume in g, "old_first_plume not found"
g = g.replace(old_first_plume, new_first_plume, 1)
gp.write_text(g)

# 2. sim_vehicles.js: slightly warmer sunlit golden stainless on booster descent
vp = DEPLOY / 'sim_vehicles.js'
v = vp.read_text()
old_warm = """    steelMat.color.setRGB(
      0.847 + 0.015 * descentWarm,
      0.816 - 0.045 * descentWarm,
      0.761 - 0.125 * descentWarm
    );"""
new_warm = """    steelMat.color.setRGB(
      0.847 + 0.045 * descentWarm,
      0.816 - 0.030 * descentWarm,
      0.761 - 0.210 * descentWarm
    );"""
assert old_warm in v, "old_warm not found"
v = v.replace(old_warm, new_warm, 1)
vp.write_text(v)

# 3. Calibrate Cue 4 keyframes (dt: 1, dt: 7, dt: 14.6) - flip az sign so tilt matches real webcast
verp = DEPLOY / 'verify/ss15.json'
ver = json.loads(verp.read_text())
for c in ver['camera_cues']:
    if abs(c['t'] - 62.2) < 0.1:
        c['shot']['k'] = [
            {'dt': 1.0, 'az': 17, 'el': -13, 'dist': 30, 'fov': 12, 'sx': -0.02, 'sy': -0.01},
            {'dt': 7.0, 'az': -12, 'el': -11, 'dist': 30, 'fov': 12, 'sx': -0.01, 'sy': -0.01},
            {'dt': 14.6, 'az': -43, 'el': -9, 'dist': 30, 'fov': 12, 'sx': 0.0, 'sy': -0.01},
        ]
verp.write_text(json.dumps(ver, indent=2) + '\n')
print("Tweaks applied")
