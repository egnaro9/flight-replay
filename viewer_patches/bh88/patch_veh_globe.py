#!/usr/bin/env python3
import json, sys

SITE = sys.argv[1] if len(sys.argv) > 1 else '/workspace/bh88/site'

# =========================================================================
# 1. Patch sim_vehicles.js
# =========================================================================
p_veh = SITE + '/sim_vehicles.js'
sv = open(p_veh).read()

if 'export function getSoftTexture()' not in sv:
    sv = sv.replace(
        'function getTextures() {',
        'export function getSoftTexture() { return getTextures().soft; }\n\nfunction getTextures() {',
        1
    )

old_plume = '''function makePlume(radius, length, coreHex, outerHex, isMethalox, throatMat) {
  const group = new THREE.Group();
  group.name = 'plume';
  const uniformsList = [];

  // 3 nested volumetric shells: hot Mach-diamond core, turbulent mid plasma, wide vacuum shear halo
  const layers = [
    // v10.1 fuller tail: wider core and mid shells, outer shear tail widened to about 1.5x booster radius
    { rTop: radius * 0.78, rBot: radius * 0.42, len: length * 1.15, layer: 0.0 },
    { rTop: radius * 1.02, rBot: radius * 0.92, len: length * 1.70, layer: 0.5 },
    { rTop: radius * 1.16, rBot: radius * 1.95, len: length * 2.05, layer: 1.0 },
  ];

  for (const cfg of layers) {
    const geo = new THREE.CylinderGeometry(cfg.rTop, cfg.rBot, cfg.len, 28, 12, true);
    geo.translate(0, -cfg.len * 0.5, 0);
    const mat = createPlumeMaterial({
      coreColor: coreHex,
      outerColor: outerHex,
      layer: cfg.layer,
      isMethalox,
    });
    const mesh = new THREE.Mesh(geo, mat);
    mesh.frustumCulled = false;
    mesh.renderOrder = 3;
    group.add(mesh);
    uniformsList.push({ uniforms: mat.uniforms, mesh });
  }'''

new_plume = '''function makePlume(radius, length, coreHex, outerHex, isMethalox, throatMat, engineCountHint = 0) {
  const group = new THREE.Group();
  group.name = 'plume';
  const uniformsList = [];

  // 3 nested volumetric shells (32x24 segs for 3D vertex turbulence): hot core, turbulent mid plasma, shear halo
  const layers = [
    { rTop: radius * 0.78, rBot: radius * 0.44, len: length * 1.18, layer: 0.0 },
    { rTop: radius * 1.02, rBot: radius * 0.96, len: length * 1.72, layer: 0.5 },
    { rTop: radius * 1.18, rBot: radius * 1.98, len: length * 2.05, layer: 1.0 },
  ];

  for (const cfg of layers) {
    const geo = new THREE.CylinderGeometry(cfg.rTop, cfg.rBot, cfg.len, 32, 24, true);
    geo.translate(0, -cfg.len * 0.5, 0);
    const mat = createPlumeMaterial({
      coreColor: coreHex,
      outerColor: outerHex,
      layer: cfg.layer,
      isMethalox,
    });
    const mesh = new THREE.Mesh(geo, mat);
    mesh.frustumCulled = false;
    mesh.renderOrder = 3;
    group.add(mesh);
    uniformsList.push({ uniforms: mat.uniforms, mesh });
  }

  // BH-88: per-engine near-field nozzle cones so multi-engine merge is visible at the skirt
  const nCones = engineCountHint > 1 ? engineCountHint : 0;
  if (nCones > 0) {
    const coneMat = createPlumeMaterial({
      coreColor: coreHex,
      outerColor: outerHex,
      layer: 0.0,
      isMethalox,
    });
    const cLen = length * 0.36;
    const cTop = radius * (nCones >= 12 ? 0.14 : 0.22);
    const cBot = cTop * 0.52;
    const cGeo = new THREE.CylinderGeometry(cTop, cBot, cLen, 10, 8, true);
    cGeo.translate(0, -cLen * 0.5, 0);
    const ringCount = nCones >= 12 ? 12 : nCones;
    const ringR = radius * (nCones >= 12 ? 0.72 : 0.48);
    for (let i = 0; i < ringCount; i++) {
      const a = (i / ringCount) * Math.PI * 2;
      const cm = new THREE.Mesh(cGeo, coneMat);
      cm.position.set(Math.cos(a) * ringR, 0, Math.sin(a) * ringR);
      cm.frustumCulled = false;
      cm.renderOrder = 3;
      group.add(cm);
    }
    if (nCones >= 12) {
      for (let i = 0; i < 3; i++) {
        const a = (i / 3) * Math.PI * 2;
        const cm = new THREE.Mesh(cGeo, coneMat);
        cm.position.set(Math.cos(a) * radius * 0.28, 0, Math.sin(a) * radius * 0.28);
        cm.frustumCulled = false;
        cm.renderOrder = 3;
        group.add(cm);
      }
    }
    uniformsList.push({ uniforms: coneMat.uniforms, mesh: null });
  }'''

if old_plume in sv:
    sv = sv.replace(old_plume, new_plume, 1)
else:
    assert 'engineCountHint = 0' in sv, "makePlume block mismatch"

sv = sv.replace(
    'const plume = makePlume(R * 1.06, H * 1.85, 0xa8d8ff, 0x5c8aff, true, throatMat);',
    'const plume = makePlume(R * 1.06, H * 1.85, 0xffe4b8, 0xff8a4c, true, throatMat, 33);',
    1
)
sv = sv.replace(
    'const plume = makePlume(R * 0.88, H * 2.1, 0x9ed2ff, 0x6b6bff, true, throatMat);',
    'const plume = makePlume(R * 0.88, H * 2.1, 0xb8dcff, 0x7a7eff, true, throatMat, 6);',
    1
)

old_upper_body = '''  const cylH = H * 0.62;
  const noseH = H * 0.38;

  // Cylindrical stainless steel leeward hull
  const body = new THREE.Mesh(new THREE.CylinderGeometry(R, R, cylH, 36), steelMat);
  body.position.y = cylH * 0.5;
  g.add(body);

  // Hexagonal TPS heat-shield tiles wrapping the windward (-Z) half of the cylinder
  const shield = new THREE.Mesh(
    new THREE.CylinderGeometry(R * 1.012, R * 1.012, cylH, 28, 1, true, Math.PI * 0.5, Math.PI),
    tileMat
  );
  shield.position.y = cylH * 0.5;
  g.add(shield);

  // Smooth tangent-ogive nosecone built with LatheGeometry
  const pts = [];
  const N = 16;
  for (let i = 0; i <= N; i++) {
    const f = i / N;
    const y = f * noseH;
    const r = R * Math.pow(Math.cos(f * Math.PI * 0.5), 0.72);
    pts.push(new THREE.Vector2(Math.max(0.000001, r), y));
  }
  const nose = new THREE.Mesh(new THREE.LatheGeometry(pts, 36), steelMat);
  nose.position.y = cylH;
  g.add(nose);

  // Windward TPS heat-shield overlay on the ogive nosecone
  const noseShieldPts = pts.map((p) => new THREE.Vector2(p.x * 1.014, p.y));
  const noseShield = new THREE.Mesh(new THREE.LatheGeometry(noseShieldPts, 24, Math.PI * 0.5, Math.PI), tileMat);
  noseShield.position.y = cylH;
  g.add(noseShield);'''

new_upper_body = '''  const cylH = H * 0.62;
  const noseH = H * 0.38;

  // BH-88: unified single-mesh Starship S42 hull (hex-staircase TPS + brushed stainless steel + S42 decal)
  const wHullU = tex.wear && tex.wear.starshipHull;
  const wNoseHullU = tex.wear && tex.wear.starshipNoseHull;
  const hullMat = wHullU ? new THREE.MeshStandardMaterial({
    color: 0xffffff,
    map: wHullU.albedo,
    normalMap: wHullU.normal,
    normalScale: new THREE.Vector2(0.85, 0.85),
    roughnessMap: wHullU.roughness,
    metalnessMap: wHullU.metalness,
    metalness: 1.0,
    roughness: 1.0,
    envMapIntensity: 1.75,
  }) : steelMat;
  const noseHullMat = wNoseHullU ? new THREE.MeshStandardMaterial({
    color: 0xffffff,
    map: wNoseHullU.albedo,
    normalMap: wNoseHullU.normal,
    normalScale: new THREE.Vector2(0.85, 0.85),
    roughnessMap: wNoseHullU.roughness,
    metalnessMap: wNoseHullU.metalness,
    metalness: 1.0,
    roughness: 1.0,
    envMapIntensity: 1.75,
  }) : hullMat;

  const body = new THREE.Mesh(new THREE.CylinderGeometry(R, R, cylH, 48, 1), hullMat);
  body.position.y = cylH * 0.5;
  g.add(body);

  // Smooth tangent-ogive nosecone with unified hex-staircase TPS + stainless steel
  const pts = [];
  const N = 18;
  for (let i = 0; i <= N; i++) {
    const f = i / N;
    const y = f * noseH;
    const r = R * Math.pow(Math.cos(f * Math.PI * 0.5), 0.72);
    pts.push(new THREE.Vector2(Math.max(0.000001, r), y));
  }
  const nose = new THREE.Mesh(new THREE.LatheGeometry(pts, 48), noseHullMat);
  nose.position.y = cylH;
  g.add(nose);'''

if old_upper_body in sv:
    sv = sv.replace(old_upper_body, new_upper_body, 1)
else:
    assert 'starshipHull' in sv, "buildStarshipUpper block mismatch"

if 'export function computeAttitude(pos, nextPos, azRad, gammaDeg, out) {' in sv:
    sv = sv.replace(
        'export function computeAttitude(pos, nextPos, azRad, gammaDeg, out) {',
        'const _rRot = new THREE.Vector3();\nconst _bRot = new THREE.Vector3();\n\nexport function computeAttitude(pos, nextPos, azRad, gammaDeg, out, rollDeg = 0) {',
        1
    )
    sv = sv.replace(
        '  _back.crossVectors(_right, _nose).normalize();\n\n  out.up.copy(_up);',
        '''  _back.crossVectors(_right, _nose).normalize();

  if (isNum(rollDeg) && Math.abs(rollDeg) > 1e-6) {
    const rRad = rollDeg * DEG;
    const c = Math.cos(rRad), s = Math.sin(rRad);
    _rRot.copy(_right).multiplyScalar(c).addScaledVector(_back, s).normalize();
    _bRot.copy(_back).multiplyScalar(c).addScaledVector(_right, -s).normalize();
    _right.copy(_rRot);
    _back.copy(_bRot);
  }

  out.up.copy(_up);''',
        1
    )

splash_fn = '''
// BH-88: booster ocean-splashdown billowing steam/spray cloud and subtle surface fire glow (Cue 10)
export function createSplashdownCloud(dim) {
  const group = new THREE.Group();
  group.name = 'splashdownCloud';
  group.visible = false;
  const tex = getTextures().soft;
  const R = dim.radius;
  const H = dim.firstH || dim.totalH * 0.58;
  const puffs = [];

  for (let i = 0; i < 42; i++) {
    const mat = new THREE.SpriteMaterial({
      map: tex,
      color: 0xd8dfe6,
      transparent: true,
      opacity: 0,
      depthWrite: false,
      blending: THREE.NormalBlending,
    });
    const sp = new THREE.Sprite(mat);
    sp.renderOrder = 3.2;
    group.add(sp);
    const a = (i / 42) * Math.PI * 2 + (i % 5) * 0.17;
    const radFrac = 0.25 + ((i * 7) % 13) / 13 * 1.15;
    const rise = 0.12 + ((i * 5) % 9) / 9 * 0.55;
    const sz = 0.55 + ((i * 3) % 7) / 7 * 0.75;
    puffs.push({ kind: 'steam', sp, mat, a, radFrac, rise, sz, phase: (i * 0.19) % 1 });
  }

  for (let i = 0; i < 8; i++) {
    const mat = new THREE.SpriteMaterial({
      map: tex,
      color: 0x6e5e50,
      transparent: true,
      opacity: 0,
      depthWrite: false,
      blending: THREE.NormalBlending,
    });
    const sp = new THREE.Sprite(mat);
    sp.renderOrder = 3.1;
    group.add(sp);
    const a = (i / 8) * Math.PI * 2;
    puffs.push({ kind: 'top', sp, mat, a, radFrac: 0.2 + (i % 3) * 0.15, rise: 1.55 + (i % 4) * 0.14, sz: 0.48 + (i % 3) * 0.16, phase: i * 0.13 });
  }

  const fires = [];
  for (let i = 0; i < 5; i++) {
    const mat = new THREE.SpriteMaterial({
      map: tex,
      color: i < 2 ? 0xffdfa8 : 0xff7b28,
      transparent: true,
      opacity: 0,
      depthWrite: false,
      blending: THREE.AdditiveBlending,
    });
    const sp = new THREE.Sprite(mat);
    sp.renderOrder = 3.5;
    group.add(sp);
    fires.push({ sp, mat, idx: i });
  }

  return {
    group,
    update(dtSplash, dayFactor) {
      const on = dtSplash >= 0 && dtSplash <= 45;
      group.visible = on;
      if (!on) return;
      const grow = smooth(0, 4.5, dtSplash);
      const fade = 1 - smooth(24, 45, dtSplash);
      const lit = 0.45 + 0.55 * clamp(dayFactor, 0, 1);
      const spreadW = H * (0.9 + 1.45 * grow);
      const cloudH = H * (0.45 + 0.55 * grow);

      for (const p of puffs) {
        if (p.kind === 'steam') {
          const r = spreadW * p.radFrac * (0.85 + 0.25 * Math.sin(dtSplash * 0.4 + p.phase * 6.28));
          const y = cloudH * p.rise + R * 0.8;
          p.sp.position.set(Math.cos(p.a) * r, y, Math.sin(p.a) * r);
          const s = H * p.sz * (0.65 + 0.55 * grow);
          p.sp.scale.set(s * 1.45, s * 1.05, 1);
          const c = 0.82 * lit;
          p.mat.color.setRGB(c * 0.96, c * 0.99, c * 1.02);
          p.mat.opacity = 0.44 * grow * fade;
        } else {
          const r = spreadW * 0.28 * p.radFrac;
          const y = H * (p.rise + 0.04 * dtSplash);
          p.sp.position.set(Math.cos(p.a) * r, y, Math.sin(p.a) * r);
          const s = H * p.sz * (0.8 + 0.3 * grow);
          p.sp.scale.set(s * 1.6, s * 0.85, 1);
          p.mat.color.setRGB(0.46 * lit, 0.38 * lit, 0.32 * lit);
          p.mat.opacity = 0.28 * grow * fade;
        }
      }

      const fireFade = smooth(0, 1.2, dtSplash) * (1 - smooth(8, 22, dtSplash));
      for (const f of fires) {
        const flick = 0.82 + 0.18 * Math.sin(dtSplash * 13.0 + f.idx * 2.1);
        f.sp.position.set((f.idx - 2) * R * 1.1, R * (1.2 + f.idx * 0.35), (f.idx % 2 - 0.5) * R * 0.8);
        const s = H * (0.18 + 0.06 * f.idx) * flick;
        f.sp.scale.set(s, s * 1.35, 1);
        f.mat.opacity = 0.65 * fireFade * flick;
      }
    },
  };
}
'''

if 'export function createSplashdownCloud' not in sv:
    sv = sv.replace('export class SimVehicleRig {', splash_fn + '\nexport class SimVehicleRig {', 1)
if 'this.splashCloud = createSplashdownCloud' not in sv:
    sv = sv.replace(
        'this.padGroup.add(this.padSteam.group);',
        'this.padGroup.add(this.padSteam.group);\n    this.splashCloud = createSplashdownCloud(this.dim);\n    this.root.add(this.splashCloud.group);',
        1
    )

open(p_veh, 'w').write(sv)
print("Patched sim_vehicles.js OK")

# =========================================================================
# 2. Patch globe.js
# =========================================================================
p_gl = SITE + '/globe.js'
gl = open(p_gl).read()

# 2a. Import ExhaustSmoke and getSoftTexture
gl = gl.replace(
    "import { AscentWake } from './wake.js",
    "import { AscentWake, ExhaustSmoke } from './wake.js",
    1
)
gl = gl.replace(
    "import { SimVehicleRig, computeAttitude, computeThrustAndPhase } from './sim_vehicles.js",
    "import { SimVehicleRig, computeAttitude, computeThrustAndPhase, getSoftTexture } from './sim_vehicles.js",
    1
)

# 2b. Instantiate this.simSmoke alongside this.simWake
if 'this.simSmoke =' not in gl:
    gl = gl.replace(
        "    this.simWake = new AscentWake();\n    this.simRig.root.add(this.simWake.mesh);",
        "    this.simWake = new AscentWake();\n    this.simRig.root.add(this.simWake.mesh);\n    this.simSmoke = new ExhaustSmoke(getSoftTexture());\n    this.simRig.root.add(this.simSmoke.group);",
        1
    )

# 2c. Add _shipRollAt helper method on GlobeView
if '_shipRollAt(F, t)' not in gl:
    gl = gl.replace(
        "  _gammaAt(v, t) {",
        '''  // BH-88: webcast-measured ship body roll schedule from attitude_cues
  _shipRollAt(F, t) {
    const cues = F && (F.attitudeCues || (F.raw && F.raw.attitude_cues));
    if (!Array.isArray(cues)) return 0;
    const scs = cues.filter((x) => x && (x.vehicle === 'ship' || x.vehicle === 'upper') && isNum(x.t) && isNum(x.roll_deg)).sort((a, b) => a.t - b.t);
    if (!scs.length) return 0;
    if (t <= scs[0].t) return scs[0].roll_deg;
    const last = scs[scs.length - 1];
    if (t >= last.t) return last.roll_deg;
    let i = 0;
    while (i < scs.length - 2 && scs[i + 1].t <= t) i++;
    const a = scs[i], b = scs[i + 1];
    const u = (t - a.t) / Math.max(1e-6, b.t - a.t);
    const s = u * u * (3 - 2 * u);
    return a.roll_deg + (b.roll_deg - a.roll_deg) * s;
  }

  _gammaAt(v, t) {''',
        1
    )

# 2d. Pass shipRoll into computeAttitude for stacked ascent and separated ship
gl = gl.replace(
    "      const gDeg = this._gammaAt(tvFirst.v, t);\n      computeAttitude(_simPos, nxt, this.az, gDeg, rig.firstAtt);",
    "      const gDeg = this._gammaAt(tvFirst.v, t);\n      const stackRoll = !separated ? this._shipRollAt(F, t) : 0;\n      computeAttitude(_simPos, nxt, this.az, gDeg, rig.firstAtt, stackRoll);",
    1
)
gl = gl.replace(
    "      const gDeg = this._gammaAt(tvUpper.v, t);\n      computeAttitude(_simPos, nxt, this.az, gDeg, rig.upperAtt);",
    "      const gDeg = this._gammaAt(tvUpper.v, t);\n      const shipRoll = this._shipRollAt(F, t);\n      computeAttitude(_simPos, nxt, this.az, gDeg, rig.upperAtt, shipRoll);",
    1
)

# 2e. Raise environmentIntensity floor in orbit/ascent so brushed stainless reflects lit Earth/sky
gl = gl.replace(
    "        this.scene.environmentIntensity = baseEnv * (0.20 + 0.80 * dayEnvFactor);",
    "        const minFloor = (this.camMode === 'onboard' || this.camMode === 'chase') ? 0.58 : 0.20;\n        this.scene.environmentIntensity = Math.max(minFloor, baseEnv * (0.35 + 0.65 * dayEnvFactor));",
    1
)

# 2f. Keep pad steam/fireball visible in ONBOARD up to 8.5 km (instead of hard cut at 3.7 km)
gl = gl.replace(
    "    rig.padGroup.visible = this.camMode === 'pad' || altKm < 3.7;",
    "    rig.padGroup.visible = this.camMode === 'pad' || altKm < (this.camMode === 'onboard' ? 8.5 : 3.7);",
    1
)

# 2g. Update rig.splashCloud for Cue 10 booster ocean splashdown
if 'rig.splashCloud' not in gl:
    gl = gl.replace(
        "    rig.padSteam.update(t, firstThrust.thrust, dayEnvFactor);",
        '''    rig.padSteam.update(t, firstThrust.thrust, dayEnvFactor);
    if (rig.splashCloud) {
      const isSplash = !!(separated && tvFirst && tvFirst.valid && altFHeld <= 0.08 && isFinite(F.stagingT) && t > F.stagingT + 180);
      if (isSplash) {
        const bPos = rig.first.group.position;
        const bUp = bPos.clone().normalize();
        rig.splashCloud.group.position.copy(bUp).multiplyScalar(1.00005);
        rig.splashCloud.group.quaternion.setFromUnitVectors(Y_AXIS, bUp);
        const dtSplash = Math.max(0, t - 397.0);
        rig.splashCloud.update(dtSplash, dayEnvFactor);
        // Submerge intact booster cylinder under the splashdown steam cloud once splashdown is underway
        if (dtSplash > 4.0 && altFHeld <= 0.02) rig.first.group.visible = false;
      } else {
        rig.splashCloud.group.visible = false;
      }
    }''',
        1
    )

# 2h. Update this.simSmoke alongside this.simWake
if 'this.simSmoke.update(' not in gl:
    gl = gl.replace(
        "        this.simWake.hide();",
        "        this.simWake.hide();\n        if (this.simSmoke) this.simSmoke.hide();",
        1
    )
    gl = gl.replace(
        "        this.simWake.update(this.camera.position, activeGroup.position, altKm, rig.dim.radius, 0.72 * thrustK, 0.25 + 0.75 * dayEnvFactor, this._wakeFill, t, activeAtt.nose, rig.dim.totalH);",
        "        this.simWake.update(this.camera.position, activeGroup.position, altKm, rig.dim.radius, 0.72 * thrustK, 0.25 + 0.75 * dayEnvFactor, this._wakeFill, t, activeAtt.nose, rig.dim.totalH);\n        if (this.simSmoke) this.simSmoke.update(activeGroup.position, altKm, rig.dim.radius, activeTp.thrust, 0.30 + 0.70 * dayEnvFactor, this._wakeFill, t, activeAtt.nose, rig.dim.totalH);",
        1
    )

# 2i. Allow follow: 'booster' during Cue 10 splashdown even when booster mesh is hidden under splashCloud
gl = gl.replace(
    "    const folBoost = !!(shotNow && shotNow.follow === 'booster' && separated && rig.first && rig.first.group && rig.first.group.visible);",
    "    const folBoost = !!(shotNow && shotNow.follow === 'booster' && separated && rig.first && rig.first.group && (rig.first.group.visible || (rig.splashCloud && rig.splashCloud.group.visible)));",
    1
)

# 2j. Zero synthetic camera shake on ONBOARD by default (P0-2)
old_shake = '''      if (s.playing && (this.camMode === 'chase' || this.camMode === 'onboard')) {
        const airFade = 1 - smooth(30, 75, altKm);
        const qShake = isNum(qKpa) ? smooth(14, 36, qKpa) * 0.65 : 0;
        const amp = (activeTp.thrust * 0.55 * airFade + qShake) * activeH * (this.camMode === 'onboard' ? 0.0045 : 0.0065);'''
new_shake = '''      const rigidOnboard = this.camMode === 'onboard';
      const shakeScale = shotNum(shotNow && shotNow.shake, rigidOnboard ? 0 : 0.35);
      if (s.playing && shakeScale > 0 && (this.camMode === 'chase' || this.camMode === 'onboard')) {
        const airFade = 1 - smooth(30, 75, altKm);
        const qShake = isNum(qKpa) ? smooth(14, 36, qKpa) * 0.65 : 0;
        const amp = (activeTp.thrust * 0.55 * airFade + qShake) * activeH * 0.0065 * shakeScale;'''
assert old_shake in gl, "old_shake not found in globe.js"
gl = gl.replace(old_shake, new_shake, 1)

open(p_gl, 'w').write(gl)
print("Patched globe.js OK")

# =========================================================================
# 3. Patch data/ss15.json
# =========================================================================
p_data = SITE + '/data/ss15.json'
d = json.load(open(p_data))
cues = [c for c in d.get('attitude_cues', []) if c.get('vehicle') != 'ship']
cues.extend([
    {
        "vehicle": "ship",
        "t": 33.3,
        "roll_deg": 139.0,
        "source": "webcast onboard T+33.3..T+149.2 (roll_from_frames.py, Earth upper-right)"
    },
    {
        "vehicle": "ship",
        "t": 149.2,
        "roll_deg": 139.1,
        "source": "webcast onboard T+149.2 limb normal (roll_from_frames.py)"
    },
    {
        "vehicle": "ship",
        "t": 202.8,
        "roll_deg": 133.7,
        "source": "webcast onboard T+202.8 limb normal (roll_from_frames.py)"
    },
    {
        "vehicle": "ship",
        "t": 405.3,
        "roll_deg": 207.1,
        "source": "webcast onboard T+405.3 limb normal (roll_from_frames.py)"
    },
    {
        "vehicle": "ship",
        "t": 414.3,
        "roll_deg": 208.2,
        "source": "webcast onboard T+414.3 limb normal (roll_from_frames.py)"
    },
    {
        "vehicle": "ship",
        "t": 486.1,
        "roll_deg": 230.6,
        "source": "webcast onboard T+486.0 limb normal (roll_from_frames.py)"
    },
    {
        "vehicle": "ship",
        "t": 554.8,
        "roll_deg": 230.0,
        "source": "webcast onboard T+554.8 blue limb upper-left (roll_from_frames.py)"
    }
])
d['attitude_cues'] = cues
open(p_data, 'w').write(json.dumps(d, separators=(',', ':')))
print("Patched data/ss15.json OK (attitude_cues count:", len(cues), ")")

# =========================================================================
# 4. Patch verify/ss15.json (Cue 10 booster splashdown)
# =========================================================================
p_ver = SITE + '/verify/ss15.json'
v = json.load(open(p_ver))
found_c10 = False
for c in v.get('camera_cues', []):
    if abs(c.get('t', 0) - 408.4) < 0.5:
        c['shot'] = {
            "follow": "booster",
            "frame": "world",
            "az": 90,
            "el": 4,
            "dist": 5.5,
            "fov": 26,
            "look": 0.15,
            "sx": 0.0,
            "sy": -0.05,
            "skyDeep": 0.35,
            "gC": 1.0,
            "gS": 0.65,
            "gB": 0.92,
            "tR": 0.85,
            "tG": 0.92,
            "tB": 0.98
        }
        found_c10 = True
assert found_c10, "Cue 10 not found in verify/ss15.json"
open(p_ver, 'w').write(json.dumps(v, indent=2) + '\n')
print("Patched verify/ss15.json OK")
