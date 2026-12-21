// flightreplay viewer - high-detail PBR 3D rockets, volumetric plumes, Max-Q vapor, launchpad architecture & shadows.
import * as THREE from 'three';
import { createPlumeMaterial, createVaporConeMaterial, createReentryPlasmaMaterial, createRcsPuffMaterial } from './sim_shaders.js?v=20261220s';
import { createAllWearMaps } from './sim_pbr_wear.js?v=20261220s';
import {
  createStarshipSteelTextures,
  createHeatShieldTextures,
  createFalconBoosterTextures,
  createSoftParticleTexture,
  createCoastalTerrainTextures,
  createConcreteApronTextures,
  createContactShadowTexture,
  createHorizonFadeAlphaMap,
} from './sim_textures.js?v=20261220s';

const DEG = Math.PI / 180;
const isNum = (x) => typeof x === 'number' && isFinite(x);
const clamp = (x, a, b) => (x < a ? a : x > b ? b : x);
const smooth = (a, b, x) => { const t = clamp((x - a) / (b - a), 0, 1); return t * t * (3 - 2 * t); };

// Visual scale in Earth-radius units for sim camera modes (chase, onboard, pad).
export const SIM_SCALE = {
  starship: { totalH: 0.0024, firstH: 0.00142, upperH: 0.00098, radius: 0.000095 },
  falcon:   { totalH: 0.0020, firstH: 0.00128, upperH: 0.00072, radius: 0.000058 },
  electron: { totalH: 0.00155, firstH: 0.00102, upperH: 0.00053, radius: 0.000036 },
  newglenn: { totalH: 0.00235, firstH: 0.00148, upperH: 0.00087, radius: 0.000082 },
  sls:      { totalH: 0.00238, firstH: 0.00152, upperH: 0.00086, radius: 0.000084 },
  saturnv:  { totalH: 0.00255, firstH: 0.00105, upperH: 0.00150, radius: 0.000098 },
};

// Shared cached procedural PBR textures (built once per session)
let _texCache = null;
export function getSoftTexture() { return getTextures().soft; }

function getTextures() {
  if (!_texCache) {
    _texCache = {
      steel: createStarshipSteelTextures(),
      tiles: createHeatShieldTextures(),
      falcon: createFalconBoosterTextures(),
      soft: createSoftParticleTexture(),
      coastal: createCoastalTerrainTextures(),
      concrete: createConcreteApronTextures(),
      contactShadow: createContactShadowTexture(),
      horizonAlpha: createHorizonFadeAlphaMap(),
      wear: (() => { try { return createAllWearMaps({ THREE, size: 256 }); } catch (_) { return null; } })(),
    };
  }
  return _texCache;
}

function enableShadows(obj, cast = true, receive = true) {
  obj.traverse((o) => {
    if (o.isMesh && !o.userData.noShadow) {
      o.castShadow = cast;
      o.receiveShadow = receive;
    }
  });
  return obj;
}

function makePlume(radius, length, coreHex, outerHex, isMethalox, throatMat, engineCountHint = 0) {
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
  }

  return {
    group,
    // BH-83: optional shape {len, rad, op} scales length, radius and opacity (used for the confined hot staging burn)
    update(thrust, altKm, wall, engines = 33, shape) {
      const active = thrust > 0.01;
      group.visible = active;
      if (throatMat) {
        throatMat.emissiveIntensity = active ? (1.2 + 2.8 * clamp(thrust, 0, 1.2)) : 0.0;
      }
      if (!active) return;
      const vac = smooth(24, 62, altKm);
      const engFrac = clamp((isNum(engines) ? engines : 33) / 33, 0.12, 1.0);
      const engLen = (isNum(engines) && engines <= 13) ? 0.85 : 1.0;
      // Atmospheric column stays long (about 2.0 to 2.5 booster lengths of visible flame);
      // vacuum expansion still widens and lengthens the bell, but the tail fades out instead of ending.
      const lenScale = (0.62 + 0.78 * thrust) * (1.0 + 0.55 * (1.0 - vac) + 0.42 * vac) * engLen;
      // Sea level and lower atmosphere: fuller plume radius; scale by active engine count
      const radScale = (0.92 + 0.12 * thrust) * (1.0 + 0.14 * (1.0 - vac)) * Math.sqrt(engFrac);
      const sLen = shape && isNum(shape.len) ? shape.len : 1;
      const sRad = shape && isNum(shape.rad) ? shape.rad : 1;
      const sOp = shape && isNum(shape.op) ? shape.op : 1;
      group.scale.set(radScale * sRad, lenScale * sLen, radScale * sRad);
      for (const item of uniformsList) {
        item.uniforms.uThrust.value = thrust;
        item.uniforms.uTime.value = wall;
        if (item.uniforms.uOpacity) item.uniforms.uOpacity.value = sOp;
        item.uniforms.uVacuum.value = vac;
        if (item.uniforms.uAltKm) item.uniforms.uAltKm.value = altKm;
      }
    },
  };
}

function makeVaporCone(radius, height) {
  const group = new THREE.Group();
  const mat = createVaporConeMaterial();
  // Primary Prandtl-Glauert condensation cone around upper fuselage shoulder
  const geo1 = new THREE.CylinderGeometry(radius * 0.68, radius * 3.15, height * 0.30, 36, 8, true);
  const cone1 = new THREE.Mesh(geo1, mat);
  cone1.frustumCulled = false;
  cone1.renderOrder = 4;
  group.add(cone1);

  // Secondary interstage condensation collar
  const geo2 = new THREE.CylinderGeometry(radius * 0.95, radius * 2.35, height * 0.16, 32, 6, true);
  const cone2 = new THREE.Mesh(geo2, mat);
  cone2.position.y = -height * 0.22;
  cone2.frustumCulled = false;
  cone2.renderOrder = 4;
  group.add(cone2);

  group.visible = false;
  return {
    mesh: group,
    update(qKpa, wall, mach, altKm) {
      // Transonic condensation peak around Mach 0.85..1.25 and/or Max-Q window below 26 km
      const altMask = isNum(altKm) ? (1 - smooth(18, 28, altKm)) : 1;
      const machPeak = isNum(mach)
        ? smooth(0.76, 0.96, mach) * (1 - smooth(1.16, 1.48, mach))
        : 0;
      const qPeak = isNum(qKpa)
        ? smooth(18, 33, qKpa) * (1 - smooth(52, 78, qKpa) * 0.3)
        : 0;
      const inten = clamp(Math.max(machPeak * 1.0, qPeak * 0.92) * altMask, 0, 1);
      group.visible = inten > 0.015;
      if (!group.visible) return;
      mat.uniforms.uIntensity.value = inten;
      mat.uniforms.uTime.value = wall;
      const s = 0.90 + 0.22 * inten;
      group.scale.set(s, 0.92 + 0.16 * inten, s);
    },
  };
}

/**
 * Cold-gas nitrogen RCS attitude-control thruster puffs (4 radial jets around upper collar).
 */
function makeRcsSystem(radius, height, isUpper) {
  const group = new THREE.Group();
  const jets = [];
  const yPos = isUpper ? height * 0.68 : height * 0.89;
  const jetLen = radius * (isUpper ? 1.55 : 1.95);
  const podMat = new THREE.MeshStandardMaterial({ color: 0x2a303a, metalness: 0.72, roughness: 0.44 });
  const podGeo = new THREE.BoxGeometry(radius * 0.08, radius * 0.12, radius * 0.09);
  // 4 radial thrusters positioned around hull perimeter, all pointing strictly OUTWARD (+X via rotZ = +PI/2)
  const dirs = [
    { rotY: 0, phase: 0.0 },
    { rotY: Math.PI, phase: 1.9 },
    { rotY: Math.PI / 2, phase: 3.4 },
    { rotY: -Math.PI / 2, phase: 5.1 },
  ];
  for (const d of dirs) {
    const pivot = new THREE.Group();
    pivot.position.set(0, yPos, 0);
    pivot.rotation.y = d.rotY;

    const pod = new THREE.Mesh(podGeo, podMat);
    pod.position.set(radius * 1.005, 0, 0);
    pivot.add(pod);

    const mat = createRcsPuffMaterial();
    // Narrow thruster nozzle exit expanding gently into a translucent cold-gas vapor cone
    const geo = new THREE.CylinderGeometry(radius * 0.035, radius * 0.36, jetLen, 16, 4, true);
    geo.translate(0, -jetLen * 0.5, 0);
    const mesh = new THREE.Mesh(geo, mat);
    mesh.position.set(radius * 1.045, 0, 0);
    mesh.rotation.z = Math.PI / 2; // rotates -Y axis cleanly to +X (outward from hull)
    mesh.frustumCulled = false;
    mesh.renderOrder = 5;
    pivot.add(mesh);
    group.add(pivot);
    jets.push({ mesh, mat, phase: d.phase });
  }
  group.visible = false;
  return {
    group,
    update(activity, wall, t) {
      const act = clamp(activity, 0, 1);
      group.visible = act > 0.02;
      if (!group.visible) return;
      const clk = wall * 1.35 + (isNum(t) ? t * 0.65 : 0);
      for (let i = 0; i < jets.length; i++) {
        const j = jets[i];
        // Short, realistic intermittent cold-gas attitude-control bursts (sparse duty cycle)
        const wave = Math.sin(clk * 2.1 + j.phase) * Math.sin(clk * 0.72 + i * 1.7);
        const pulse = smooth(0.32, 0.72, wave) * act;
        j.mesh.visible = pulse > 0.02;
        if (j.mesh.visible) {
          j.mat.uniforms.uIntensity.value = pulse;
          j.mat.uniforms.uTime.value = wall + j.phase;
          const s = 0.72 + 0.42 * pulse;
          j.mesh.scale.set(s, 0.68 + 0.48 * pulse, s);
        }
      }
    },
  };
}

/**
 * Glowing reentry plasma sheath wrapping windward TPS belly (Starship) or aft entry skirt (booster).
 */
function makeReentryPlasma(radius, height, isStarshipUpper) {
  const group = new THREE.Group();
  const mat = createReentryPlasmaMaterial();
  if (isStarshipUpper) {
    // Windward TPS belly bow-shock shell wrapping the black heat-shield hemisphere (+Z belly)
    const geo = new THREE.CylinderGeometry(radius * 1.24, radius * 1.34, height * 0.92, 28, 12, true, -Math.PI * 0.55, Math.PI * 1.1);
    const belly = new THREE.Mesh(geo, mat);
    belly.position.set(0, height * 0.48, radius * 0.08);
    belly.frustumCulled = false;
    belly.renderOrder = 5;
    group.add(belly);

    // Nose stagnation bow cap
    const capGeo = new THREE.SphereGeometry(radius * 1.28, 22, 14, 0, Math.PI * 2, 0, Math.PI * 0.55);
    const cap = new THREE.Mesh(capGeo, mat);
    cap.position.set(0, height * 0.88, 0);
    cap.frustumCulled = false;
    cap.renderOrder = 5;
    group.add(cap);
  } else {
    // Booster / stage 1 aft base & windward fuselage entry plasma envelope (engines-first descent)
    const geo = new THREE.CylinderGeometry(radius * 1.38, radius * 1.52, height * 0.78, 28, 10, true);
    const sheath = new THREE.Mesh(geo, mat);
    sheath.position.set(0, height * 0.34, 0);
    sheath.frustumCulled = false;
    sheath.renderOrder = 5;
    group.add(sheath);

    // Aft engine-skirt bow shock cap
    const aftGeo = new THREE.SphereGeometry(radius * 1.48, 22, 12, 0, Math.PI * 2, Math.PI * 0.45, Math.PI * 0.55);
    const aftCap = new THREE.Mesh(aftGeo, mat);
    aftCap.position.set(0, height * 0.02, 0);
    aftCap.frustumCulled = false;
    aftCap.renderOrder = 5;
    group.add(aftCap);
  }
  group.visible = false;
  return {
    group,
    update(intensity, wall) {
      const inten = clamp(intensity, 0, 1.2);
      group.visible = inten > 0.02;
      if (!group.visible) return;
      mat.uniforms.uIntensity.value = inten;
      mat.uniforms.uTime.value = wall;
    },
  };
}

/**
 * Starship hot-staging vented interstage glow ring on top of Super Heavy.
 */
function makeHotStageGlow(radius, yPos) {
  const grp = new THREE.Group();
  grp.position.y = yPos;
  grp.visible = false;
  const mat = new THREE.MeshBasicMaterial({
    color: 0xff731f,
    transparent: true,
    opacity: 0,
    blending: THREE.AdditiveBlending,
    depthWrite: false,
    side: THREE.DoubleSide,
  });
  const geo = new THREE.CylinderGeometry(radius * 1.12, radius * 1.12, radius * 1.15, 28, 1, true);
  const ring = new THREE.Mesh(geo, mat);
  ring.renderOrder = 5;
  grp.add(ring);
  const jetMat = new THREE.MeshBasicMaterial({
    color: 0xff8228,
    transparent: true,
    opacity: 0,
    blending: THREE.AdditiveBlending,
    depthWrite: false,
    side: THREE.DoubleSide,
  });
  const jetGeo = new THREE.ConeGeometry(radius * 0.13, radius * 0.72, 6, 1, true);
  jetGeo.rotateZ(-Math.PI * 0.5);
  jetGeo.translate(radius * 0.36, 0, 0);
  const jets = [];
  for (let i = 0; i < 16; i++) {
    const a = (i / 16) * Math.PI * 2;
    const j = new THREE.Mesh(jetGeo, jetMat);
    j.position.set(Math.cos(a) * radius * 0.98, 0, Math.sin(a) * radius * 0.98);
    j.rotation.y = -a;
    j.renderOrder = 5;
    grp.add(j);
    jets.push(j);
  }
  return {
    mesh: grp,
    group: grp,
    update(intensity, wall) {
      const inten = clamp(intensity, 0, 1);
      grp.visible = inten > 0.02;
      if (!grp.visible) return;
      const flk = 0.88 + 0.12 * Math.sin(wall * 52.0);
      mat.opacity = inten * 0.40 * flk;
      mat.color.setRGB(1.0, 0.45 + 0.15 * inten, 0.12 + 0.10 * inten);
      jetMat.opacity = inten * 0.55 * flk;
      jetMat.color.setRGB(1.0, 0.52 + 0.16 * inten, 0.14 + 0.10 * inten);
      const s = 1.0 + 0.12 * inten;
      ring.scale.set(s, 1.0 + 0.25 * inten, s);
      const jl = 0.55 + 0.95 * inten * flk;
      for (const j of jets) j.scale.set(jl, 0.85 + 0.25 * inten, 0.85 + 0.25 * inten);
    },
  };
}

/**
 * Build a detailed titanium waffle grid fin with outer frame, inner lattice slats, and actuator pod.
 */
function makeGridFin(w, h, d, mat, darkMat) {
  const fin = new THREE.Group();
  const t = Math.max(w, h) * 0.12;
  // Outer rectangular frame
  const top = new THREE.Mesh(new THREE.BoxGeometry(w, t, d), mat);
  top.position.y = h * 0.5;
  const bot = new THREE.Mesh(new THREE.BoxGeometry(w, t, d), mat);
  bot.position.y = -h * 0.5;
  const left = new THREE.Mesh(new THREE.BoxGeometry(t, h, d), mat);
  left.position.x = -w * 0.5;
  const right = new THREE.Mesh(new THREE.BoxGeometry(t, h, d), mat);
  right.position.x = w * 0.5;
  fin.add(top, bot, left, right);

  // Inner waffle cross slats
  const slatT = t * 0.55;
  for (let i = -1; i <= 1; i++) {
    const vSlat = new THREE.Mesh(new THREE.BoxGeometry(slatT, h * 0.94, d * 0.85), mat);
    vSlat.position.x = i * w * 0.24;
    const hSlat = new THREE.Mesh(new THREE.BoxGeometry(w * 0.94, slatT, d * 0.85), mat);
    hSlat.position.y = i * h * 0.24;
    fin.add(vSlat, hSlat);
  }
  // Root actuator fairing
  const pod = new THREE.Mesh(new THREE.CylinderGeometry(h * 0.34, h * 0.38, d * 1.6, 10), darkMat);
  pod.rotation.z = Math.PI * 0.5;
  pod.position.set(-w * 0.52, 0, 0);
  fin.add(pod);
  return fin;
}

/**
 * Build a sculpted rocket engine bell (nozzle skirt + glowing inner throat).
 */
function makeEngineBell(rTop, rBot, len, bellMat, throatMat) {
  const g = new THREE.Group();
  const outer = new THREE.Mesh(new THREE.CylinderGeometry(rTop, rBot, len, 12, 1, true), bellMat);
  outer.position.y = -len * 0.5;
  g.add(outer);
  // Glowing inner throat disc recessed inside the bell
  const throat = new THREE.Mesh(new THREE.CircleGeometry(rBot * 0.82, 10), throatMat);
  throat.rotation.x = Math.PI * 0.5;
  throat.position.y = -len * 0.72;
  g.add(throat);
  return g;
}

function buildStarshipFirst(dim) {
  const g = new THREE.Group();
  const R = dim.radius, H = dim.firstH;
  const tex = getTextures();

  const wSteel = tex.wear && tex.wear.starshipSteel;
  // BH-89: solid brushed stainless steel (fixes translucent hologram look during descent)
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
  });
  const weldMat = new THREE.MeshStandardMaterial({
    color: 0x8e9aa8,
    metalness: 0.82,
    roughness: 0.38,
  });
  const darkMetal = new THREE.MeshStandardMaterial({
    color: 0x262c36,
    metalness: 0.72,
    roughness: 0.42,
  });
  const titaniumMat = new THREE.MeshStandardMaterial({
    color: 0x454d58,
    metalness: 0.78,
    roughness: 0.38,
  });
  const bellMat = new THREE.MeshStandardMaterial({
    color: 0x353b44,
    metalness: 0.85,
    roughness: 0.32,
    side: THREE.DoubleSide,
  });
  const throatMat = new THREE.MeshStandardMaterial({
    color: 0x1a1e28,
    emissive: new THREE.Color(0x9ec8ff),
    emissiveIntensity: 0.0,
    roughness: 0.4,
    metalness: 0.2,
  });

  // Main Super Heavy cylindrical stainless body
  const bodyH = H * 0.91;
  const body = new THREE.Mesh(new THREE.CylinderGeometry(R, R, bodyH, 36), steelMat);
  body.position.y = bodyH * 0.5;
  g.add(body);

  // Circumferential weld-ring bands along the stainless barrel
  const weldGeo = new THREE.TorusGeometry(R * 1.004, R * 0.008, 6, 36);
  for (let i = 1; i <= 10; i++) {
    const ring = new THREE.Mesh(weldGeo, weldMat);
    ring.rotation.x = Math.PI * 0.5;
    ring.position.y = bodyH * (i / 11);
    g.add(ring);
  }

  // Subtle cryogenic frost bands around LOX (lower) and CH4 (upper) tank barrels
  const frostLower = new THREE.Mesh(new THREE.CylinderGeometry(R * 1.006, R * 1.006, bodyH * 0.34, 32, 1, true), frostMat);
  frostLower.position.y = bodyH * 0.28;
  const frostUpper = new THREE.Mesh(new THREE.CylinderGeometry(R * 1.006, R * 1.006, bodyH * 0.24, 32, 1, true), frostMat);
  frostUpper.position.y = bodyH * 0.68;
  g.add(frostLower, frostUpper);

  // Twin aerodynamic chines & COPV raceway spines along flanks
  for (const sx of [-1, 1]) {
    const chine = new THREE.Mesh(new THREE.BoxGeometry(R * 0.20, bodyH * 0.78, R * 0.24), steelMat);
    chine.position.set(sx * R * 0.97, bodyH * 0.44, 0);
    g.add(chine);
    const raceway = new THREE.Mesh(new THREE.BoxGeometry(R * 0.09, bodyH * 0.86, R * 0.12), darkMetal);
    raceway.position.set(0, bodyH * 0.48, sx * R * 0.99);
    g.add(raceway);
  }

  // Aft engine skirt, reentry soot collar & recessed dark engine bay
  const skirtH = H * 0.075;
  const skirt = new THREE.Mesh(new THREE.CylinderGeometry(R * 1.02, R * 1.05, skirtH, 32, 1, true), darkMetal);
  skirt.position.y = skirtH * 0.5;
  g.add(skirt);
  const sootCollar = new THREE.Mesh(new THREE.CylinderGeometry(R * 1.004, R * 1.008, bodyH * 0.13, 32, 1, true), sootMat);
  sootCollar.position.y = skirtH + bodyH * 0.065;
  g.add(sootCollar);
  const aftPlate = new THREE.Mesh(new THREE.CircleGeometry(R * 1.02, 24), darkMetal);
  aftPlate.rotation.x = Math.PI * 0.5;
  aftPlate.position.y = H * 0.015;
  g.add(aftPlate);

  // Visible Raptor 33-engine cluster: 20 outer ring + 10 middle ring + 3 inner gimbal bells
  const outerThroat = throatMat.clone();
  const midThroat = throatMat.clone();
  const innerThroat = throatMat.clone();
  const nozzleMats = { outer: outerThroat, mid: midThroat, inner: innerThroat };
  const bellLen = R * 0.34;
  for (let i = 0; i < 20; i++) {
    const a = (i / 20) * Math.PI * 2;
    const bell = makeEngineBell(R * 0.07, R * 0.125, bellLen, bellMat, outerThroat);
    bell.position.set(Math.cos(a) * R * 0.84, H * 0.015, Math.sin(a) * R * 0.84);
    g.add(bell);
  }
  for (let i = 0; i < 10; i++) {
    const a = (i / 10) * Math.PI * 2 + 0.15;
    const bell = makeEngineBell(R * 0.07, R * 0.125, bellLen, bellMat, midThroat);
    bell.position.set(Math.cos(a) * R * 0.48, H * 0.012, Math.sin(a) * R * 0.48);
    g.add(bell);
  }
  for (let i = 0; i < 3; i++) {
    const a = (i / 3) * Math.PI * 2;
    const bell = makeEngineBell(R * 0.07, R * 0.125, bellLen, bellMat, innerThroat);
    bell.position.set(Math.cos(a) * R * 0.17, H * 0.010, Math.sin(a) * R * 0.17);
    g.add(bell);
  }

  // Vented hot-stage interstage ring (open vertical truss struts between lower & upper load rings)
  const hsH = H * 0.095;
  const hsBaseY = bodyH;
  const hsLower = new THREE.Mesh(new THREE.CylinderGeometry(R * 1.015, R * 1.015, hsH * 0.22, 32), darkMetal);
  hsLower.position.y = hsBaseY + hsH * 0.11;
  const hsUpper = new THREE.Mesh(new THREE.CylinderGeometry(R * 1.015, R * 1.015, hsH * 0.22, 32), darkMetal);
  hsUpper.position.y = hsBaseY + hsH * 0.89;
  const hsCore = new THREE.Mesh(new THREE.CylinderGeometry(R * 0.88, R * 0.88, hsH * 0.86, 24), darkMetal);
  hsCore.position.y = hsBaseY + hsH * 0.5;
  g.add(hsLower, hsUpper, hsCore);
  const strutGeo = new THREE.BoxGeometry(R * 0.065, hsH * 0.72, R * 0.065);
  for (let i = 0; i < 16; i++) {
    const a = (i / 16) * Math.PI * 2;
    const st = new THREE.Mesh(strutGeo, titaniumMat);
    st.position.set(Math.cos(a) * R * 0.985, hsBaseY + hsH * 0.5, Math.sin(a) * R * 0.985);
    st.rotation.y = -a;
    g.add(st);
  }

  // 4 detailed titanium waffle grid fins near the top of Super Heavy
  for (let i = 0; i < 4; i++) {
    const ang = (i * Math.PI) / 2 + Math.PI / 4;
    const fin = makeGridFin(R * 0.62, R * 0.54, R * 0.11, titaniumMat, darkMetal);
    const pivot = new THREE.Group();
    pivot.position.set(Math.cos(ang) * R * 1.0, bodyH * 0.94, Math.sin(ang) * R * 1.0);
    pivot.rotation.y = -ang;
    fin.position.x = R * 0.34;
    fin.rotation.x = Math.PI * 0.5;
    pivot.add(fin);
    g.add(pivot);
  }

  enableShadows(g, true, true);

  // Volumetric methalox Raptor plume (blue-violet core, warm outer shear)
  const plume = makePlume(R * 1.06, H * 1.85, 0xffe4b8, 0xff8a4c, true, throatMat, 33);
  plume.group.position.y = -bellLen * 0.55;
  g.add(plume.group);

  const rcs = makeRcsSystem(R, H, false);
  g.add(rcs.group);
  const reentry = makeReentryPlasma(R, H, false);
  g.add(reentry.group);
  const hotStage = makeHotStageGlow(R, H * 0.97);
  g.add(hotStage.mesh);
  // BH-89: boil off cryogenic pad frost after early ascent and warm stainless tone on reentry/descent
  const updateSubStages = (t) => {
    const frostVis = t < 75;
    frostLower.visible = frostVis;
    frostUpper.visible = frostVis;
    if (frostVis) frostMat.opacity = 0.22 * (1 - smooth(30, 75, t));
    const descentWarm = smooth(200, 350, t);
    steelMat.color.setRGB(
      0.847 + 0.045 * descentWarm,
      0.816 - 0.030 * descentWarm,
      0.761 - 0.210 * descentWarm
    );
    sootCollar.visible = t > 180;
  };
  return { group: g, plume, nozzleMat: throatMat, nozzleMats, rcs, reentry, hotStage, updateSubStages, height: H, isMethalox: true };
}

/**
 * Create a beveled aerodynamic Starship flap mesh using ExtrudeGeometry.
 */
function makeStarshipFlap(rootH, tipH, span, sweepTop, thick, mat) {
  const shape = new THREE.Shape();
  shape.moveTo(0, 0);
  shape.lineTo(span, sweepTop * 0.35);
  shape.lineTo(span, sweepTop * 0.35 + tipH);
  shape.lineTo(0, rootH);
  shape.closePath();
  const geo = new THREE.ExtrudeGeometry(shape, {
    depth: thick,
    bevelEnabled: true,
    bevelThickness: thick * 0.35,
    bevelSize: thick * 0.35,
    bevelSegments: 2,
  });
  geo.translate(0, 0, -thick * 0.5);
  return new THREE.Mesh(geo, mat);
}

function buildStarshipUpper(dim) {
  const g = new THREE.Group();
  const R = dim.radius, H = dim.upperH;
  const tex = getTextures();

  const wSteelU = tex.wear && tex.wear.starshipSteel;
  const wTilesU = tex.wear && tex.wear.starshipTiles;
  const steelMat = new THREE.MeshStandardMaterial({
    color: 0xe8f0f8,
    map: wSteelU ? wSteelU.albedo : tex.steel.map,
    normalMap: wSteelU ? wSteelU.normal : null,
    normalScale: new THREE.Vector2(0.55, 0.55),
    roughnessMap: wSteelU ? wSteelU.roughness : tex.steel.roughnessMap,
    bumpMap: wSteelU ? null : tex.steel.bumpMap,
    bumpScale: R * 0.04,
    metalness: 0.91,
    roughness: 0.28,
    envMapIntensity: 1.62,
  });
  // Dark graphite hexagonal TPS tile material with PBR normal/roughness wear maps
  const tileMat = new THREE.MeshStandardMaterial({
    color: wTilesU ? 0xffffff : 0x2a2e36,
    map: wTilesU ? wTilesU.albedo : tex.tiles.map,
    normalMap: wTilesU ? wTilesU.normal : null,
    normalScale: new THREE.Vector2(0.75, 0.75),
    roughnessMap: wTilesU ? wTilesU.roughness : null,
    bumpMap: wTilesU ? null : tex.tiles.bumpMap,
    bumpScale: R * 0.055,
    metalness: 0.18,
    roughness: 0.76,
    envMapIntensity: 0.82,
  });
  const bellMat = new THREE.MeshStandardMaterial({
    color: 0x353b44,
    metalness: 0.85,
    roughness: 0.32,
    side: THREE.DoubleSide,
  });
  const throatMat = new THREE.MeshStandardMaterial({
    color: 0x1a1e28,
    emissive: new THREE.Color(0xa6d2ff),
    emissiveIntensity: 0.0,
    roughness: 0.4,
    metalness: 0.2,
  });

  const cylH = H * 0.62;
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
  g.add(nose);

  // Sculpted beveled aft flaps (two-sided: stainless leeward + TPS windward) + hinge aero-fairings
  for (const sx of [-1, 1]) {
    const aftGroup = new THREE.Group();
    const aftSteel = makeStarshipFlap(H * 0.30, H * 0.16, R * 0.92, H * 0.08, R * 0.06, steelMat);
    const aftTps = makeStarshipFlap(H * 0.295, H * 0.155, R * 0.90, H * 0.08, R * 0.03, tileMat);
    aftTps.position.z = -R * 0.035;
    aftGroup.add(aftSteel, aftTps);
    aftGroup.position.set(sx * R * 0.92, H * 0.02, 0);
    if (sx < 0) aftGroup.scale.x = -1;
    g.add(aftGroup);

    // Cylindrical flap hinge fairing along root
    const aftHinge = new THREE.Mesh(new THREE.CylinderGeometry(R * 0.11, R * 0.13, H * 0.31, 12), steelMat);
    aftHinge.position.set(sx * R * 0.97, H * 0.175, 0);
    g.add(aftHinge);

    // Forward aerodynamic flaps (beveled, mounted slightly leeward near nosecone)
    const fwdGroup = new THREE.Group();
    const fwdSteel = makeStarshipFlap(H * 0.18, H * 0.09, R * 0.64, H * 0.05, R * 0.05, steelMat);
    const fwdTps = makeStarshipFlap(H * 0.175, H * 0.085, R * 0.62, H * 0.05, R * 0.025, tileMat);
    fwdTps.position.z = -R * 0.028;
    fwdGroup.add(fwdSteel, fwdTps);
    fwdGroup.position.set(sx * R * 0.64, cylH + noseH * 0.22, R * 0.08);
    if (sx < 0) fwdGroup.scale.x = -1;
    fwdGroup.rotation.z = -sx * 0.26;
    g.add(fwdGroup);

    const fwdHinge = new THREE.Mesh(new THREE.CylinderGeometry(R * 0.08, R * 0.095, H * 0.19, 10), steelMat);
    fwdHinge.position.set(sx * R * 0.68, cylH + noseH * 0.31, R * 0.08);
    fwdHinge.rotation.z = sx * 0.22;
    g.add(fwdHinge);
  }

  // Aft engine bay: 3 center sea-level Raptors + 3 large RVac bells
  const rvacLen = R * 0.44;
  for (let i = 0; i < 3; i++) {
    const a = (i / 3) * Math.PI * 2;
    const rvac = makeEngineBell(R * 0.12, R * 0.28, rvacLen, bellMat, throatMat);
    rvac.position.set(Math.cos(a) * R * 0.56, H * 0.03, Math.sin(a) * R * 0.56);
    g.add(rvac);
    const sl = makeEngineBell(R * 0.07, R * 0.13, R * 0.30, bellMat, throatMat);
    sl.position.set(Math.cos(a + Math.PI / 3) * R * 0.20, H * 0.02, Math.sin(a + Math.PI / 3) * R * 0.20);
    g.add(sl);
  }

  enableShadows(g, true, true);

  // Upper stage methalox vacuum Raptor plume
  const plume = makePlume(R * 0.88, H * 2.1, 0xb8dcff, 0x7a7eff, true, throatMat, 6);
  plume.group.position.y = -rvacLen * 0.55;
  g.add(plume.group);

  const rcs = makeRcsSystem(R, H, true);
  g.add(rcs.group);
  const reentry = makeReentryPlasma(R, H, true);
  g.add(reentry.group);
  return { group: g, plume, nozzleMat: throatMat, rcs, reentry, height: H, isMethalox: true };
}

function buildFalconFirst(dim) {
  const g = new THREE.Group();
  const R = dim.radius, H = dim.firstH;
  const tex = getTextures();

  // Slightly toned-down crisp aerospace white so hull never blows out into HDR bloom
  const whiteMat = new THREE.MeshStandardMaterial({
    color: 0xdbe0e6,
    map: tex.falcon.map,
    roughnessMap: tex.falcon.roughnessMap,
    metalness: 0.08,
    roughness: 0.48,
  });
  const blackMat = new THREE.MeshStandardMaterial({
    color: 0x1a1e24,
    metalness: 0.46,
    roughness: 0.34,
    envMapIntensity: 1.28,
  });
  const titaniumMat = new THREE.MeshStandardMaterial({
    color: 0x4b535e,
    metalness: 0.86,
    roughness: 0.26,
    envMapIntensity: 1.45,
  });
  const strutMat = new THREE.MeshStandardMaterial({
    color: 0xbac4cf,
    metalness: 0.86,
    roughness: 0.26,
  });
  const bellMat = new THREE.MeshStandardMaterial({
    color: 0x303640,
    metalness: 0.86,
    roughness: 0.30,
    side: THREE.DoubleSide,
  });
  const throatMat = new THREE.MeshStandardMaterial({
    color: 0x22160c,
    emissive: new THREE.Color(0xffb454),
    emissiveIntensity: 0.0,
    roughness: 0.4,
    metalness: 0.2,
  });

  // Main booster fuselage
  const bodyH = H * 0.84;
  const body = new THREE.Mesh(new THREE.CylinderGeometry(R, R, bodyH, 32), whiteMat);
  body.position.y = bodyH * 0.5;
  g.add(body);

  // Black telemetry / propellant cable raceway along booster side
  const raceway = new THREE.Mesh(new THREE.BoxGeometry(R * 0.14, bodyH * 0.96, R * 0.14), blackMat);
  raceway.position.set(R * 0.98, bodyH * 0.5, 0);
  g.add(raceway);

  // Sculpted Octaweb base shroud + 9 visible Merlin 1D engine bells (8 outer + 1 center)
  const octaH = H * 0.068;
  const octa = new THREE.Mesh(new THREE.CylinderGeometry(R * 1.03, R * 1.12, octaH, 8), blackMat);
  octa.position.y = octaH * 0.5;
  g.add(octa);

  const bellLen = R * 0.42;
  const centerBell = makeEngineBell(R * 0.11, R * 0.22, bellLen, bellMat, throatMat);
  centerBell.position.set(0, H * 0.008, 0);
  g.add(centerBell);
  for (let i = 0; i < 8; i++) {
    const a = (i / 8) * Math.PI * 2;
    const bell = makeEngineBell(R * 0.10, R * 0.20, bellLen, bellMat, throatMat);
    bell.position.set(Math.cos(a) * R * 0.72, H * 0.010, Math.sin(a) * R * 0.72);
    g.add(bell);
  }

  // Crisp black carbon-fiber interstage + metallic separation ring
  const interH = H * 0.16;
  const inter = new THREE.Mesh(new THREE.CylinderGeometry(R * 1.015, R * 1.015, interH, 32), blackMat);
  inter.position.y = bodyH + interH * 0.5;
  g.add(inter);
  const clampRing = new THREE.Mesh(new THREE.TorusGeometry(R * 1.025, R * 0.025, 6, 32), strutMat);
  clampRing.rotation.x = Math.PI * 0.5;
  clampRing.position.y = bodyH + interH * 0.98;
  g.add(clampRing);

  // 4 folded black carbon landing legs with sculpted tapered shells + visible silver hydraulic struts
  const legH = H * 0.26;
  for (let i = 0; i < 4; i++) {
    const ang = (i * Math.PI) / 2;
    const legGroup = new THREE.Group();
    legGroup.rotation.y = ang;
    // Tapered carbon leg fairing
    const legShell = new THREE.Mesh(new THREE.CylinderGeometry(R * 0.16, R * 0.34, legH, 6), blackMat);
    legShell.scale.set(0.45, 1.0, 1.0);
    legShell.position.set(R * 1.06, legH * 0.52, 0);
    legShell.rotation.z = 0.04;
    legGroup.add(legShell);
    // Silver hydraulic telescoping deployment strut visible behind upper leg
    const strut = new THREE.Mesh(new THREE.CylinderGeometry(R * 0.045, R * 0.045, legH * 0.52, 8), strutMat);
    strut.position.set(R * 0.98, legH * 0.84, 0);
    strut.rotation.z = -0.14;
    legGroup.add(strut);
    // Lower hinge bracket
    const hinge = new THREE.Mesh(new THREE.BoxGeometry(R * 0.22, R * 0.22, R * 0.38), titaniumMat);
    hinge.position.set(R * 1.02, R * 0.22, 0);
    legGroup.add(hinge);
    g.add(legGroup);
  }

  // 4 detailed titanium waffle grid fins on the interstage
  for (let i = 0; i < 4; i++) {
    const ang = (i * Math.PI) / 2 + Math.PI / 4;
    const fin = makeGridFin(R * 0.68, R * 0.56, R * 0.12, titaniumMat, blackMat);
    const pivot = new THREE.Group();
    pivot.position.set(Math.cos(ang) * R * 1.02, bodyH + interH * 0.38, Math.sin(ang) * R * 1.02);
    pivot.rotation.y = -ang;
    fin.position.x = R * 0.36;
    fin.rotation.x = Math.PI * 0.5;
    pivot.add(fin);
    g.add(pivot);
  }

  enableShadows(g, true, true);

  // Volumetric kerolox Merlin 9-engine plume (bright gold-white core, rich orange-amber shear)
  const plume = makePlume(R * 1.08, H * 1.85, 0xfff0cc, 0xff8224, false, throatMat);
  plume.group.position.y = -bellLen * 0.55;
  g.add(plume.group);

  const rcs = makeRcsSystem(R, H, false);
  g.add(rcs.group);
  const reentry = makeReentryPlasma(R, H, false);
  g.add(reentry.group);
  return { group: g, plume, nozzleMat: throatMat, rcs, reentry, height: H, isMethalox: false };
}

function buildFalconUpper(dim) {
  const g = new THREE.Group();
  const R = dim.radius, H = dim.upperH;

  const whiteMat = new THREE.MeshStandardMaterial({
    color: 0xdde2e8,
    metalness: 0.08,
    roughness: 0.44,
  });
  const seamMat = new THREE.MeshStandardMaterial({
    color: 0x6c7582,
    metalness: 0.35,
    roughness: 0.6,
  });
  const nozzleMat = new THREE.MeshStandardMaterial({
    color: 0x3b3532,
    metalness: 0.80,
    roughness: 0.38,
    side: THREE.DoubleSide,
  });
  const throatMat = new THREE.MeshStandardMaterial({
    color: 0x2a140c,
    emissive: new THREE.Color(0xff9244),
    emissiveIntensity: 0.0,
    roughness: 0.4,
    metalness: 0.2,
  });

  // Second stage tank
  const s2H = H * 0.40;
  const s2 = new THREE.Mesh(new THREE.CylinderGeometry(R, R, s2H, 32), whiteMat);
  s2.position.y = s2H * 0.5;
  g.add(s2);

  // MVac engine bell tucked below stage 2
  const mvacLen = R * 0.92;
  const mvac = makeEngineBell(R * 0.18, R * 0.60, mvacLen, nozzleMat, throatMat);
  mvac.position.y = 0;
  g.add(mvac);

  // Sculpted payload fairing (tapered boat-tail + bulbous barrel + ogive nose + separation seam)
  const fairBaseH = H * 0.10;
  const fairCylH = H * 0.24;
  const fairNoseH = H * 0.26;
  const fR = R * 1.38;

  const fairBase = new THREE.Mesh(new THREE.CylinderGeometry(fR, R, fairBaseH, 32), whiteMat);
  fairBase.position.y = s2H + fairBaseH * 0.5;
  g.add(fairBase);

  const fairCyl = new THREE.Mesh(new THREE.CylinderGeometry(fR, fR, fairCylH, 32), whiteMat);
  fairCyl.position.y = s2H + fairBaseH + fairCylH * 0.5;
  g.add(fairCyl);

  const pts = [];
  for (let i = 0; i <= 14; i++) {
    const f = i / 14;
    const y = f * fairNoseH;
    const r = fR * Math.pow(Math.cos(f * Math.PI * 0.5), 0.78);
    pts.push(new THREE.Vector2(Math.max(0.000001, r), y));
  }
  const fairNose = new THREE.Mesh(new THREE.LatheGeometry(pts, 32), whiteMat);
  fairNose.position.y = s2H + fairBaseH + fairCylH;
  g.add(fairNose);

  // Subtle vertical fairing-half separation seam lines on +-X
  for (const sx of [-1, 1]) {
    const seam = new THREE.Mesh(new THREE.BoxGeometry(R * 0.03, fairCylH * 1.02, R * 0.03), seamMat);
    seam.position.set(sx * fR * 1.004, s2H + fairBaseH + fairCylH * 0.5, 0);
    g.add(seam);
  }

  enableShadows(g, true, true);

  // MVac vacuum plume
  const plume = makePlume(R * 0.92, H * 2.3, 0xffeed0, 0xff6e28, false, throatMat);
  plume.group.position.y = -mvacLen * 0.65;
  g.add(plume.group);

  const rcs = makeRcsSystem(R, H, true);
  g.add(rcs.group);
  const reentry = makeReentryPlasma(R, H, false);
  g.add(reentry.group);
  return { group: g, plume, nozzleMat: throatMat, rcs, reentry, height: H, isMethalox: false };
}

/**
 * Helper to create a diagonal truss strut between two 3D points.
 */
function makeStrutBetween(p1, p2, thickness, mat) {
  const dir = new THREE.Vector3().subVectors(p2, p1);
  const len = dir.length();
  const mesh = new THREE.Mesh(new THREE.BoxGeometry(thickness, len, thickness), mat);
  mesh.position.addVectors(p1, p2).multiplyScalar(0.5);
  mesh.quaternion.setFromUnitVectors(new THREE.Vector3(0, 1, 0), dir.normalize());
  return mesh;
}

/**
 * Build a detailed grounded launchpad (OLM + Mechazilla + tank farm for Starship,
 * or TEL strongback + 4 lightning masts + tank farm for Falcon 9) on coastal terrain.
 */
export function buildLaunchPad(family, dim) {
  const g = new THREE.Group();
  const H = dim.totalH;
  const R = dim.radius;

  // Grounded coastal terrain base. Local frame: +Y up, +Z toward land side, -Z toward ocean.
  const ground = new THREE.Group();
  ground.name = 'padCoastalGround';

  const hash2 = (x, y) => { const n = Math.sin(x * 127.1 + y * 311.7 + 13.7) * 43758.5453; return n - Math.floor(n); };
  const vnoise = (x, y) => {
    const xi = Math.floor(x), yi = Math.floor(y), xf = x - xi, yf = y - yi;
    const u = xf * xf * (3 - 2 * xf), v = yf * yf * (3 - 2 * yf);
    const a = hash2(xi, yi), b = hash2(xi + 1, yi), c = hash2(xi, yi + 1), d = hash2(xi + 1, yi + 1);
    return (a + (b - a) * u) + ((c + (d - c) * u) - (a + (b - a) * u)) * v;
  };
  const fbm = (x, y) => vnoise(x, y) * 0.55 + vnoise(x * 2.1 + 5.2, y * 2.1 + 1.3) * 0.3 + vnoise(x * 4.3 + 9.1, y * 4.3 + 7.7) * 0.15;
  const sstep = (a, b, x) => { const t = Math.min(1, Math.max(0, (x - a) / (b - a))); return t * t * (3 - 2 * t); };
  const mix3 = (a, b, t) => [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, a[2] + (b[2] - a[2]) * t];

  const seaX = 0, seaZ = -1;
  const coastOff = -R * 34;
  const surfOff = -R * 40;
  const Rmax = R * 150;

  const topAt = (r) => {
    if (r <= R * 22) return H * 0.018;
    if (r <= R * 90) return H * 0.018 - (H * 0.018 + 0.000012) * sstep(R * 22, R * 90, r);
    return -0.000012 - 0.00007 * sstep(R * 90, Rmax, r);
  };

  const texSet = getTextures();
  const groundFadeUniform = { value: 1.0 };
  // BH-93: static baked aerial imagery (+-1 km around the pad) draped 1:1 on this terrain disc. Off until
  // globe.js hands over a texture through userData.setGroundImagery, so pads without imagery are unchanged.
  const gImg = {
    tex: { value: null }, mix: { value: 0.0 }, k: { value: 1.0 }, azCS: { value: new THREE.Vector2(0, 1) }, half: { value: 1.0 },
  };

  // Richer, warmer natural coastal sand & scrub palette with tiled 1024x1024 PBR micro-detail + seamless radial horizon fade
  const seg = 128, rings = 48;
  const pos = [], col = [], uvs = [], idx = [];
  const sandDry = [0.56, 0.48, 0.35], sandWet = [0.34, 0.28, 0.20], dune = [0.50, 0.42, 0.30];
  const scrub = [0.24, 0.30, 0.18], scrubDark = [0.16, 0.21, 0.13], gravel = [0.44, 0.41, 0.36];
  const tileScale = 1 / (R * 16.0);
  for (let j = 0; j <= rings; j++) {
    const f = j / rings;
    const r = Rmax * Math.pow(f, 1.55);
    for (let i = 0; i <= seg; i++) {
      const a = (i / seg) * Math.PI * 2;
      const x = Math.cos(a) * r, z = Math.sin(a) * r;
      const along = x * seaX + z * seaZ;
      let y = topAt(r);
      const duneN = fbm(x / (R * 6), z / (R * 6));
      if (r > R * 20) y += (duneN - 0.5) * H * 0.012 * sstep(R * 20, R * 34, r) * (1 - sstep(R * 96, Rmax, r));
      const seaSide = sstep(surfOff + R * 3, surfOff - R * 6, along);
      y -= seaSide * 0.00005;
      pos.push(x, y, z);
      uvs.push(x * tileScale, z * tileScale);

      const scrubN = fbm(x / (R * 3.2) + 11, z / (R * 3.2) + 3);
      const fineN = fbm(x / (R * 0.9) + 2, z / (R * 0.9) + 8);
      let c = mix3(scrub, scrubDark, sstep(0.38, 0.66, scrubN));
      c = mix3(c, sandDry, sstep(0.50, 0.78, duneN) * 0.78);
      const beach = sstep(coastOff + R * 14, coastOff - R * 2, along);
      c = mix3(c, mix3(dune, sandDry, fineN), beach);
      c = mix3(c, sandWet, sstep(surfOff + R * 3, surfOff - R * 1, along));
      const padZone = 1 - sstep(R * 15, R * 26, r);
      c = mix3(c, mix3(gravel, sandDry, fineN * 0.45), padZone * 0.68);
      const shade = 0.90 + 0.18 * fineN;
      col.push(c[0] * shade, c[1] * shade, c[2] * shade);
    }
  }
  for (let j = 0; j < rings; j++) {
    for (let i = 0; i < seg; i++) {
      const a0 = j * (seg + 1) + i, b0 = a0 + seg + 1;
      idx.push(a0, a0 + 1, b0, a0 + 1, b0 + 1, b0);
    }
  }
  const terrainGeo = new THREE.BufferGeometry();
  terrainGeo.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3));
  terrainGeo.setAttribute('color', new THREE.Float32BufferAttribute(col, 3));
  terrainGeo.setAttribute('uv', new THREE.Float32BufferAttribute(uvs, 2));
  terrainGeo.setIndex(idx);
  terrainGeo.computeVertexNormals();

  const terrainMat = new THREE.MeshStandardMaterial({
    vertexColors: true,
    map: texSet.coastal.map,
    bumpMap: texSet.coastal.bumpMap,
    bumpScale: H * 0.0085,
    roughnessMap: texSet.coastal.roughnessMap,
    roughness: 0.96,
    metalness: 0.0,
    envMapIntensity: 0.35,
    transparent: true,
    depthWrite: true,
  });
  terrainMat.onBeforeCompile = (shader) => {
    shader.uniforms.uRmax = { value: Rmax };
    shader.uniforms.uGroundFade = groundFadeUniform;
    shader.uniforms.uGndTex = gImg.tex;
    shader.uniforms.uGndMix = gImg.mix;
    shader.uniforms.uGndK = gImg.k;
    shader.uniforms.uGndAS = gImg.azCS;
    shader.uniforms.uGndHalf = gImg.half;
    shader.vertexShader = shader.vertexShader
      .replace('#include <common>', '#include <common>\nvarying vec2 vPadLocalXZ;')
      .replace('#include <begin_vertex>', '#include <begin_vertex>\nvPadLocalXZ = position.xz;');
    shader.fragmentShader = shader.fragmentShader
      .replace('#include <common>', '#include <common>\nuniform float uRmax;\nuniform float uGroundFade;\nvarying vec2 vPadLocalXZ;\nuniform sampler2D uGndTex;\nuniform float uGndMix;\nuniform float uGndK;\nuniform vec2 uGndAS;\nuniform float uGndHalf;')
      .replace('#include <color_fragment>', `#include <color_fragment>
        if (uGndMix > 0.001) {
          // local frame: +Z is opposite the launch azimuth, +X is right of it. uGndAS = (cos az, sin az); uGndK = km per local unit.
          float gFwd = -vPadLocalXZ.y, gRt = vPadLocalXZ.x;
          float gEast = (gFwd * uGndAS.y + gRt * uGndAS.x) * uGndK;
          float gNorth = (gFwd * uGndAS.x - gRt * uGndAS.y) * uGndK;
          vec2 gUv = clamp(vec2(0.5 + gEast / (2.0 * uGndHalf), 0.5 + gNorth / (2.0 * uGndHalf)), 0.002, 0.998);
          vec3 gLin = pow(max(texture2D(uGndTex, gUv).rgb, vec3(0.0)), vec3(2.2)) * 0.5;
          diffuseColor.rgb = mix(diffuseColor.rgb, gLin, clamp(uGndMix, 0.0, 1.0));
        }`)
      .replace(
        '#include <dithering_fragment>',
        `float padRadFrac = length(vPadLocalXZ) / max(uRmax, 1e-6);
        float rimFade = 1.0 - smoothstep(mix(0.40, 0.66, clamp(uGndMix, 0.0, 1.0)), 0.96, padRadFrac);
        rimFade = mix(rimFade * rimFade * rimFade, rimFade * rimFade, clamp(uGndMix, 0.0, 1.0));
        // Natural coastal aerial-perspective haze near outer horizon so ground dissolves seamlessly into sky/ocean
        float hazeAmt = smoothstep(0.20, 0.80, padRadFrac) * mix(0.78, 0.12, clamp(uGndMix, 0.0, 1.0));
        gl_FragColor.rgb = mix(gl_FragColor.rgb, vec3(0.50, 0.61, 0.72), hazeAmt);
        gl_FragColor.a *= rimFade * clamp(uGroundFade, 0.0, 1.0);
        if (gl_FragColor.a < 0.01) discard;
        #include <dithering_fragment>`
      );
  };
  const terrain = new THREE.Mesh(terrainGeo, terrainMat);
  terrain.name = 'padCoastalTerrain';
  terrain.receiveShadow = true;
  ground.add(terrain);

  // Sea surface patch beyond the surf line with smooth radial alpha feather (zero straight/hard edges)
  const seaGeo = new THREE.PlaneGeometry(Rmax * 2.1, Rmax * 1.2, 1, 1);
  seaGeo.rotateX(-Math.PI * 0.5);
  const seaMat = new THREE.MeshStandardMaterial({
    color: 0x1a5070,
    roughness: 0.28,
    metalness: 0.08,
    alphaMap: texSet.horizonAlpha,
    transparent: true,
    opacity: 0.80,
    depthWrite: false,
  });
  const sea = new THREE.Mesh(seaGeo, seaMat);
  sea.position.set(0, 0.000012, surfOff - R * 4 - Rmax * 0.56);
  sea.name = 'padCoastalSea';
  ground.add(sea);

  // Soft surf foam line along the beach, tapered at ends via horizonAlpha
  const foamMat = new THREE.MeshBasicMaterial({
    color: 0xc2d4de,
    alphaMap: texSet.horizonAlpha,
    transparent: true,
    opacity: 0.38,
    depthWrite: false,
  });
  const foam = new THREE.Mesh(new THREE.PlaneGeometry(Rmax * 1.75, R * 3.2), foamMat);
  foam.rotation.x = -Math.PI * 0.5;
  foam.position.set(0, 0.000016, surfOff);
  ground.add(foam);

  const groundTop = H * 0.018;
  const concreteMat = new THREE.MeshStandardMaterial({
    color: 0x9aa09f,
    map: texSet.concrete.map,
    bumpMap: texSet.concrete.bumpMap,
    bumpScale: H * 0.0038,
    roughnessMap: texSet.concrete.roughnessMap,
    metalness: 0.04,
    roughness: 0.92,
    envMapIntensity: 0.42,
  });
  const concreteDark = new THREE.MeshStandardMaterial({
    color: 0x5c6061,
    map: texSet.concrete.map,
    bumpMap: texSet.concrete.bumpMap,
    bumpScale: H * 0.0032,
    metalness: 0.05,
    roughness: 0.94,
    envMapIntensity: 0.38,
  });
  const asphaltMat = new THREE.MeshStandardMaterial({
    color: 0x585f66,
    bumpMap: texSet.coastal.bumpMap,
    bumpScale: H * 0.0022,
    metalness: 0.03,
    roughness: 0.95,
    envMapIntensity: 0.28,
    transparent: true,
    opacity: 0.88,
  });
  const trenchMat = new THREE.MeshStandardMaterial({ color: 0x121519, metalness: 0.2, roughness: 0.85 });
  const _tPad = getTextures(); const wPad = _tPad.wear && _tPad.wear.padSteel;
  const steelMat = new THREE.MeshStandardMaterial({
    color: 0x4b5563,
    map: wPad ? wPad.albedo : null,
    normalMap: wPad ? wPad.normal : null,
    normalScale: new THREE.Vector2(0.6, 0.6),
    roughnessMap: wPad ? wPad.roughness : null,
    metalness: 0.62,
    roughness: 0.56,
  });
  const darkMat = new THREE.MeshStandardMaterial({ color: 0x1d222b, metalness: 0.60, roughness: 0.50 });
  // Physically weathered cryogenic tank paint (toned down from pure white so tanks look grounded, not pasted on)
  const tankWhiteMat = new THREE.MeshStandardMaterial({
    color: 0xbec5cc,
    roughnessMap: texSet.concrete.roughnessMap,
    metalness: 0.10,
    roughness: 0.58,
    envMapIntensity: 0.52,
  });
  const pipeMat = new THREE.MeshStandardMaterial({ color: 0x8f99a3, metalness: 0.70, roughness: 0.38 });

  // Helper to place grounded ambient-occlusion contact shadow decals under pad structures
  const shadowDecalGeo = new THREE.PlaneGeometry(1, 1);
  shadowDecalGeo.rotateX(-Math.PI * 0.5);
  const addContactShadow = (parent, x, y, z, sx, sz, opacity = 0.62) => {
    const m = new THREE.Mesh(
      shadowDecalGeo,
      new THREE.MeshBasicMaterial({
        map: texSet.contactShadow,
        transparent: true,
        opacity,
        depthWrite: false,
        polygonOffset: true,
        polygonOffsetFactor: -1,
      }),
    );
    m.position.set(x, y, z);
    m.scale.set(sx, 1, sz);
    m.userData.noShadow = true;
    m.castShadow = false;
    m.receiveShadow = false;
    parent.add(m);
    return m;
  };

  // Perimeter roadway ring & land-side access road
  const road = new THREE.Mesh(new THREE.RingGeometry(R * 15.5, R * 18.5, 64), asphaltMat);
  road.rotation.x = -Math.PI * 0.5;
  road.position.y = groundTop + H * 0.0015;
  road.receiveShadow = true;
  ground.add(road);

  const access = new THREE.Mesh(new THREE.PlaneGeometry(R * 3.0, R * 68), asphaltMat);
  access.rotation.x = -Math.PI * 0.5;
  access.position.set(R * 9, groundTop + H * 0.0014, R * 48);
  access.receiveShadow = true;
  ground.add(access);

  // Concrete launch apron (weathered poured concrete slabs + expansion joints + blast scorch)
  const apronH = H * 0.012;
  const apron = new THREE.Mesh(new THREE.CylinderGeometry(R * 12.8, R * 13.6, apronH, 48), concreteMat);
  apron.position.y = groundTop + apronH * 0.5;
  apron.receiveShadow = true;
  ground.add(apron);

  // Flame trench opening & deflector walls
  const trench = new THREE.Mesh(new THREE.BoxGeometry(R * 3.6, apronH * 0.6, R * 9.5), trenchMat);
  trench.position.set(0, groundTop + apronH * 0.78, -R * 7.2);
  ground.add(trench);
  const trenchWallGeo = new THREE.BoxGeometry(R * 0.65, apronH * 1.5, R * 9.8);
  for (const sx of [-1, 1]) {
    const w = new THREE.Mesh(trenchWallGeo, concreteDark);
    w.position.set(sx * R * 2.1, groundTop + apronH * 0.9, -R * 7.2);
    w.castShadow = true;
    w.receiveShadow = true;
    ground.add(w);
  }
  const deflector = new THREE.Mesh(new THREE.BoxGeometry(R * 5.2, H * 0.032, R * 2.2), concreteDark);
  deflector.position.set(0, groundTop + H * 0.016, -R * 12.6);
  deflector.castShadow = true;
  deflector.receiveShadow = true;
  ground.add(deflector);

  g.add(ground);
  g.userData.ground = ground;
  g.userData.setGroundImagery = (tex, azRad, kmPerLocal, halfKm) => {
    gImg.tex.value = tex;
    gImg.azCS.value.set(Math.cos(azRad), Math.sin(azRad));
    gImg.k.value = kmPerLocal;
    gImg.half.value = halfKm;
    gImg.mix.value = tex ? 1.0 : 0.0;
  };
  g.userData.setGroundFade = (v) => {
    const f = clamp(v, 0, 1);
    groundFadeUniform.value = f;
    const seaK = gImg.mix.value > 0.5 ? 0.0 : 1.0;   // real imagery already shows the real sea and surf
    seaMat.opacity = 0.80 * f * seaK;
    foamMat.opacity = 0.38 * f * seaK;
    asphaltMat.opacity = 0.88 * f;
    ground.visible = f > 0.015;
  };

  const padBaseY = groundTop + apronH;

  if (family === 'starship') {
    // --- Orbital Launch Mount (OLM): elevated octagonal steel table on 6 heavy angled legs ---
    const olmGroup = new THREE.Group();
    const olmH = H * 0.115;
    const olmTableH = H * 0.030;
    const olmRing = new THREE.Mesh(new THREE.CylinderGeometry(R * 2.35, R * 2.50, olmTableH, 12), darkMat);
    olmRing.position.y = padBaseY + olmH - olmTableH * 0.5;
    olmGroup.add(olmRing);
    // Water-deluge steel blast plate under OLM
    const deluge = new THREE.Mesh(new THREE.CylinderGeometry(R * 2.7, R * 2.9, H * 0.008, 16), steelMat);
    deluge.position.y = padBaseY + H * 0.004;
    olmGroup.add(deluge);
    // 6 heavy angled OLM support legs
    for (let i = 0; i < 6; i++) {
      const a = (i / 6) * Math.PI * 2 + Math.PI / 6;
      const topP = new THREE.Vector3(Math.cos(a) * R * 2.05, padBaseY + olmH - olmTableH * 0.6, Math.sin(a) * R * 2.05);
      const botP = new THREE.Vector3(Math.cos(a) * R * 2.75, padBaseY, Math.sin(a) * R * 2.75);
      const leg = makeStrutBetween(botP, topP, R * 0.44, concreteDark);
      olmGroup.add(leg);
    }
    // Soft grounded AO contact shadows under OLM center & each of the 6 legs
    addContactShadow(olmGroup, 0, padBaseY + H * 0.0006, 0, R * 7.6, R * 7.6, 0.52);
    for (let i = 0; i < 6; i++) {
      const a = (i / 6) * Math.PI * 2 + Math.PI / 6;
      addContactShadow(olmGroup, Math.cos(a) * R * 2.75, padBaseY + H * 0.0007, Math.sin(a) * R * 2.75, R * 2.2, R * 2.2, 0.65);
    }
    enableShadows(olmGroup, true, true);
    g.add(olmGroup);

    // --- Detailed Mechazilla Catch Tower: 4 columns, 10 decks, diagonal X-bracing, chopsticks & QD arm ---
    const tower = new THREE.Group();
    const towerH = H * 1.18;
    const towerW = R * 2.15;
    const towerX = -R * 4.55;
    const halfW = towerW * 0.5;
    const colGeo = new THREE.BoxGeometry(R * 0.24, towerH, R * 0.24);
    for (const sx of [-1, 1]) {
      for (const sz of [-1, 1]) {
        const col = new THREE.Mesh(colGeo, steelMat);
        col.position.set(towerX + sx * halfW, padBaseY + towerH * 0.5, sz * halfW);
        tower.add(col);
      }
    }
    // 10 horizontal deck frames + crisp diagonal X-bracing on all 4 faces
    const bays = 10;
    const bayH = towerH / bays;
    const barThick = R * 0.11;
    const diagThick = R * 0.085;
    for (let b = 0; b < bays; b++) {
      const y0 = padBaseY + b * bayH;
      const y1 = padBaseY + (b + 1) * bayH;
      // Deck ring at y1
      const deckX1 = new THREE.Mesh(new THREE.BoxGeometry(towerW, barThick, barThick), darkMat);
      deckX1.position.set(towerX, y1, halfW);
      const deckX2 = deckX1.clone(); deckX2.position.z = -halfW;
      const deckZ1 = new THREE.Mesh(new THREE.BoxGeometry(barThick, barThick, towerW), darkMat);
      deckZ1.position.set(towerX + halfW, y1, 0);
      const deckZ2 = deckZ1.clone(); deckZ2.position.x = towerX - halfW;
      tower.add(deckX1, deckX2, deckZ1, deckZ2);

      // Diagonal X-bracing on front (+Z), back (-Z), right (+X), left (-X)
      const cFL0 = new THREE.Vector3(towerX - halfW, y0, halfW);
      const cFR0 = new THREE.Vector3(towerX + halfW, y0, halfW);
      const cFL1 = new THREE.Vector3(towerX - halfW, y1, halfW);
      const cFR1 = new THREE.Vector3(towerX + halfW, y1, halfW);
      const cBL0 = new THREE.Vector3(towerX - halfW, y0, -halfW);
      const cBR0 = new THREE.Vector3(towerX + halfW, y0, -halfW);
      const cBL1 = new THREE.Vector3(towerX - halfW, y1, -halfW);
      const cBR1 = new THREE.Vector3(towerX + halfW, y1, -halfW);

      tower.add(
        makeStrutBetween(cFL0, cFR1, diagThick, steelMat),
        makeStrutBetween(cFR0, cFL1, diagThick, steelMat),
        makeStrutBetween(cBL0, cBR1, diagThick, steelMat),
        makeStrutBetween(cBR0, cBL1, diagThick, steelMat),
        makeStrutBetween(cFR0, cBR1, diagThick, steelMat),
        makeStrutBetween(cFL0, cBL1, diagThick, steelMat),
      );
    }
    // Top crane pulley crown & lightning spire
    const crown = new THREE.Mesh(new THREE.BoxGeometry(towerW * 1.15, R * 0.36, towerW * 1.15), darkMat);
    crown.position.set(towerX, padBaseY + towerH + R * 0.18, 0);
    const spire = new THREE.Mesh(new THREE.CylinderGeometry(R * 0.03, R * 0.08, H * 0.09, 6), pipeMat);
    spire.position.set(towerX, padBaseY + towerH + H * 0.045, 0);
    tower.add(crown, spire);

    // Chopstick catch carriage & twin articulated catch arms
    const catchY = padBaseY + H * 0.62;
    const carriage = new THREE.Mesh(new THREE.BoxGeometry(R * 0.72, R * 1.65, towerW * 1.24), darkMat);
    carriage.position.set(towerX + halfW + R * 0.25, catchY, 0);
    tower.add(carriage);
    const armGeo = new THREE.BoxGeometry(R * 4.4, R * 0.34, R * 0.32);
    for (const sz of [-1, 1]) {
      const arm = new THREE.Mesh(armGeo, steelMat);
      arm.position.set(towerX + halfW + R * 2.45, catchY, sz * R * 1.25);
      arm.rotation.y = sz * 0.04;
      tower.add(arm);
    }

    // Quick-Disconnect (QD) umbilical arm reaching to Starship upper stage
    const qdY = padBaseY + H * 0.76;
    const qdArm = new THREE.Mesh(new THREE.BoxGeometry(R * 3.8, R * 0.22, R * 0.36), darkMat);
    qdArm.position.set(towerX + halfW + R * 2.0, qdY, 0);
    const qdHead = new THREE.Mesh(new THREE.BoxGeometry(R * 0.42, R * 0.42, R * 0.62), steelMat);
    qdHead.position.set(towerX + halfW + R * 3.8, qdY, 0);
    tower.add(qdArm, qdHead);

    // Grounded AO contact shadow under Mechazilla catch tower base
    addContactShadow(tower, towerX, padBaseY + H * 0.0007, 0, towerW * 2.35, towerW * 2.35, 0.70);
    enableShadows(tower, true, true);
    g.add(tower);

    // --- Cryogenic Propellant Tank Farm on the land side (+X, slightly back) ---
    const farm = new THREE.Group();
    const farmPad = new THREE.Mesh(new THREE.BoxGeometry(R * 12.5, apronH * 0.9, R * 6.5), concreteMat);
    farmPad.position.set(R * 14.5, groundTop + apronH * 0.45, R * 6.5);
    farmPad.receiveShadow = true;
    farm.add(farmPad);

    // 5 tall white vertical cylindrical cryogenic LOX/CH4/LN2 tanks with domed tops
    const tankR = R * 0.62;
    const tankH = H * 0.165;
    for (let i = 0; i < 5; i++) {
      const tx = R * (10.2 + i * 1.68);
      const tz = R * 5.4;
      const cyl = new THREE.Mesh(new THREE.CylinderGeometry(tankR, tankR, tankH, 16), tankWhiteMat);
      cyl.position.set(tx, padBaseY + tankH * 0.5, tz);
      const dome = new THREE.Mesh(new THREE.SphereGeometry(tankR, 16, 10, 0, Math.PI * 2, 0, Math.PI * 0.5), tankWhiteMat);
      dome.position.set(tx, padBaseY + tankH, tz);
      const skirtT = new THREE.Mesh(new THREE.CylinderGeometry(tankR * 1.04, tankR * 1.08, tankH * 0.12, 16), concreteDark);
      skirtT.position.set(tx, padBaseY + tankH * 0.06, tz);
      farm.add(cyl, dome, skirtT);
    }
    // Large spherical Hortonsphere LOX/CH4 storage tank on 6 support legs
    const sphR = R * 1.45;
    const sphX = R * 18.8, sphZ = R * 7.6;
    const sphY = padBaseY + sphR * 1.38;
    const sphere = new THREE.Mesh(new THREE.SphereGeometry(sphR, 20, 14), tankWhiteMat);
    sphere.position.set(sphX, sphY, sphZ);
    farm.add(sphere);
    for (let i = 0; i < 6; i++) {
      const a = (i / 6) * Math.PI * 2;
      const leg = new THREE.Mesh(new THREE.CylinderGeometry(R * 0.11, R * 0.13, sphR * 1.45, 8), steelMat);
      leg.position.set(sphX + Math.cos(a) * sphR * 0.78, padBaseY + sphR * 0.72, sphZ + Math.sin(a) * sphR * 0.78);
      farm.add(leg);
    }
    // v10.1: the old cryogenic transfer pipe ran from (2.33R, 5.8R) to (11.27R, 1.8R); neither end
    // reached the OLM (outer legs at ~2.75R) or the tank farm (nearest tank base ~9.6R, 5.4R), so it
    // read as a stray silver rod lying loose on the apron. Rebuild it as a grounded manifold that
    // starts at the first vertical tank base and ends against the OLM foundation, on low saddles.
    {
      const pipeY = padBaseY + R * 0.20;
      const aP = new THREE.Vector3(R * 10.2, pipeY, R * 4.78);
      const bDir = new THREE.Vector2(10.2, 4.78).normalize();
      const bP = new THREE.Vector3(bDir.x * R * 2.85, pipeY, bDir.y * R * 2.85);
      farm.add(makeStrutBetween(aP.clone(), bP.clone(), R * 0.26, pipeMat));
      // Short riser into the first tank base so the run is visibly anchored to the tank farm
      const riser = new THREE.Mesh(new THREE.CylinderGeometry(R * 0.13, R * 0.13, R * 0.9, 8), pipeMat);
      riser.position.set(aP.x, padBaseY + R * 0.45, aP.z);
      farm.add(riser);
      // Low concrete saddles under the pipe
      for (const f of [0.22, 0.5, 0.78]) {
        const sp = aP.clone().lerp(bP, f);
        const sad = new THREE.Mesh(new THREE.BoxGeometry(R * 0.42, R * 0.22, R * 0.42), concreteDark);
        sad.position.set(sp.x, padBaseY + R * 0.09, sp.z);
        farm.add(sad);
      }
    }

    // Grounded AO contact shadows under the 5 vertical silos & spherical Hortonsphere LOX tank
    for (let i = 0; i < 5; i++) {
      const tx = R * (10.2 + i * 1.68);
      addContactShadow(farm, tx, padBaseY + H * 0.0007, R * 5.4, tankR * 3.4, tankR * 3.4, 0.64);
    }
    addContactShadow(farm, sphX, padBaseY + H * 0.0007, sphZ, sphR * 3.5, sphR * 3.5, 0.68);
    enableShadows(farm, true, true);
    g.add(farm);
  } else {
    // --- Falcon 9 Launch Pad (SLC-40 / SLC-4E): Mount + Trussed TEL Strongback + 4 Lightning Masts + Tanks ---
    const mount = new THREE.Mesh(new THREE.CylinderGeometry(R * 2.3, R * 2.9, H * 0.085, 12), concreteDark);
    mount.position.y = padBaseY + H * 0.042;
    mount.castShadow = true;
    mount.receiveShadow = true;
    g.add(mount);

    // Trussed TEL Strongback Transporter-Erector tower
    const tel = new THREE.Group();
    const sbH = H * 1.04;
    const sbW = R * 1.35;
    const sbX = -R * 3.1;
    const halfW = sbW * 0.5;
    const colGeo = new THREE.BoxGeometry(R * 0.16, sbH, R * 0.16);
    for (const sx of [-1, 1]) {
      for (const sz of [-1, 1]) {
        const col = new THREE.Mesh(colGeo, steelMat);
        col.position.set(sbX + sx * halfW, padBaseY + sbH * 0.5, sz * halfW);
        tel.add(col);
      }
    }
    const bays = 9;
    const bayH = sbH / bays;
    for (let b = 0; b < bays; b++) {
      const y0 = padBaseY + b * bayH;
      const y1 = padBaseY + (b + 1) * bayH;
      const ring = new THREE.Mesh(new THREE.BoxGeometry(sbW, R * 0.10, sbW), darkMat);
      ring.position.set(sbX, y1, 0);
      tel.add(ring);
      const pL0 = new THREE.Vector3(sbX - halfW, y0, halfW);
      const pR1 = new THREE.Vector3(sbX + halfW, y1, halfW);
      const pR0 = new THREE.Vector3(sbX + halfW, y0, -halfW);
      const pL1 = new THREE.Vector3(sbX - halfW, y1, -halfW);
      tel.add(
        makeStrutBetween(pL0, pR1, R * 0.07, steelMat),
        makeStrutBetween(pR0, pL1, R * 0.07, steelMat),
      );
    }
    // Upper strongback clamp cradle & umbilical arms reaching toward Falcon 9
    for (const frac of [0.58, 0.86]) {
      const arm = new THREE.Mesh(new THREE.BoxGeometry(R * 2.4, R * 0.18, R * 0.34), darkMat);
      arm.position.set(sbX + halfW + R * 1.1, padBaseY + sbH * frac, 0);
      tel.add(arm);
    }
    // Hydraulic tilt base pedestal
    const tiltBase = new THREE.Mesh(new THREE.BoxGeometry(R * 2.4, H * 0.06, R * 2.2), concreteDark);
    tiltBase.position.set(sbX, padBaseY + H * 0.03, 0);
    tel.add(tiltBase);
    enableShadows(tel, true, true);
    g.add(tel);

    // 4 tall slender lightning protection masts around the concrete apron
    const mastH = H * 1.18;
    const mastGeo = new THREE.CylinderGeometry(R * 0.06, R * 0.18, mastH, 8);
    const mastCoords = [
      [-R * 9.8, -R * 8.2],
      [R * 9.8, -R * 8.2],
      [-R * 9.8, R * 8.8],
      [R * 9.8, R * 8.8],
    ];
    for (const [mx, mz] of mastCoords) {
      const mast = new THREE.Mesh(mastGeo, pipeMat);
      mast.position.set(mx, padBaseY + mastH * 0.5, mz);
      mast.castShadow = true;
      g.add(mast);
    }

    // Horizontal white LOX / RP-1 propellant tank farm on the land side
    const f9Farm = new THREE.Group();
    const hTankGeo = new THREE.CylinderGeometry(R * 1.05, R * 1.05, R * 6.8, 16);
    hTankGeo.rotateZ(Math.PI * 0.5);
    for (let i = 0; i < 3; i++) {
      const tMesh = new THREE.Mesh(hTankGeo, tankWhiteMat);
      tMesh.position.set(R * 12.2, padBaseY + R * 1.35, R * (9.5 + i * 2.8));
      f9Farm.add(tMesh);
    }
    // Spherical LOX tank
    const loxSph = new THREE.Mesh(new THREE.SphereGeometry(R * 2.0, 18, 14), tankWhiteMat);
    loxSph.position.set(R * 16.5, padBaseY + R * 2.4, R * 12.0);
    f9Farm.add(loxSph);
    // Grounded AO contact shadows under Falcon 9 mount, TEL base, and propellant tanks
    addContactShadow(f9Farm, 0, padBaseY + H * 0.0007, 0, R * 7.2, R * 7.2, 0.58);
    addContactShadow(f9Farm, sbX, padBaseY + H * 0.0007, 0, R * 4.4, R * 4.2, 0.62);
    for (let i = 0; i < 3; i++) {
      addContactShadow(f9Farm, R * 12.2, padBaseY + H * 0.0007, R * (9.5 + i * 2.8), R * 8.4, R * 3.2, 0.55);
    }
    addContactShadow(f9Farm, R * 16.5, padBaseY + H * 0.0007, R * 12.0, R * 5.4, R * 5.4, 0.65);
    enableShadows(f9Farm, true, true);
    g.add(f9Farm);
  }

  return g;
}

/**
 * Animated water-deluge liftoff steam cloud using normal alpha blending (no additive white blowout).
 */
export function createLiftoffSteam(dim) {
  const group = new THREE.Group();
  const tex = getTextures().soft;
  const R = dim.radius;
  const H = dim.totalH;

  // 24 directional flame-trench exhaust jets + 32 rolling pad-perimeter deluge billows (NormalBlending)
  const N_TRENCH = 28;
  const N_PERIM = 36;
  const N_DUST = 24;
  const puffs = [];

  for (let i = 0; i < N_TRENCH; i++) {
    const mat = new THREE.SpriteMaterial({
      map: tex,
      color: 0xdbe2ea,
      transparent: true,
      opacity: 0,
      depthWrite: false,
      blending: THREE.NormalBlending,
    });
    const sp = new THREE.Sprite(mat);
    sp.renderOrder = 3;
    group.add(sp);
    const side = i % 2 === 0 ? 1 : -1;
    const spread = ((i % 7) - 3) * 0.14;
    const speed = 1.05 + (i % 4) * 0.34;
    const phase = (i * 0.083) % 1;
    const curl = 0.25 + (i % 5) * 0.18;
    puffs.push({ kind: 'trench', sp, mat, side, spread, speed, phase, curl });
  }

  for (let i = 0; i < N_PERIM; i++) {
    const mat = new THREE.SpriteMaterial({
      map: tex,
      color: 0xd8dfe8,
      transparent: true,
      opacity: 0,
      depthWrite: false,
      blending: THREE.NormalBlending,
    });
    const sp = new THREE.Sprite(mat);
    sp.renderOrder = 3;
    group.add(sp);
    const a = (i / N_PERIM) * Math.PI * 2 + (i % 3) * 0.29;
    const speed = 0.58 + (i % 5) * 0.26;
    const phase = (i * 0.113) % 1;
    const rise = 0.22 + (i % 4) * 0.24;
    puffs.push({ kind: 'perim', sp, mat, a, speed, phase, rise });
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

  // Liftoff trench flame: dense overlapping additive exhaust jets channeled cleanly along
  // the flame trench axis plus an incandescent mount-base core (zero discrete polka-dot gaps).
  const flames = [];
  const TRENCH_ANGLES = [-Math.PI * 0.5, Math.PI * 0.5];
  const N_SEG = 14;
  for (let tIdx = 0; tIdx < TRENCH_ANGLES.length; tIdx++) {
    const a = TRENCH_ANGLES[tIdx];
    for (let k = 0; k < N_SEG; k++) {
      const mat = new THREE.SpriteMaterial({
        map: tex,
        color: 0xffffff,
        transparent: true,
        opacity: 0,
        depthWrite: false,
        blending: THREE.AdditiveBlending,
      });
      const sp = new THREE.Sprite(mat);
      sp.renderOrder = 5;
      sp.name = 'plume';
      group.add(sp);
      flames.push({ kind: 'jet', sp, mat, a, k, nSeg: N_SEG, jitter: ((tIdx * 7 + k * 5) % 7) / 7 });
    }
  }
  for (let c = 0; c < 6; c++) {
    const mat = new THREE.SpriteMaterial({
      map: tex,
      color: 0xffffff,
      transparent: true,
      opacity: 0,
      depthWrite: false,
      blending: THREE.AdditiveBlending,
    });
    const sp = new THREE.Sprite(mat);
    sp.renderOrder = 5;
    sp.name = 'plume';
    group.add(sp);
    flames.push({ kind: 'core', sp, mat, a: (c / 6) * Math.PI * 2, k: c, nSeg: 6, jitter: (c % 3) / 3 });
  }

  return {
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
  };
}

/**
 * Estimate thrust level (0..1) and human-readable flight phase for a vehicle at time t.
 */
export function computeThrustAndPhase(F, v, t) {
  if (!F || !v) return { thrust: 0, phase: 'STANDBY' };
  const pg = v.sample('proper_g', t);
  const ag = v.sample('accel_g', t);
  const q = v.sample('q_kpa', t);
  const alt = v.sample('alt_km', t);

  const findT = (k, role) => {
    const ev = F.events.find((e) => e.key === k && (!role || (e.veh && e.veh.role === role)));
    return ev ? ev.t : null;
  };
  const mecoT = findT('meco', 'first') ?? findT('meco', null);
  const secoT = findT('seco', 'upper') ?? findT('seco', null);
  const maxQT = findT('max_q', null);
  const stagT = isFinite(F.stagingT) ? F.stagingT : null;

  const tClamped = Math.min(t, v.t1);
  const altPrev = v.sample('alt_km', Math.max(v.t0, tClamped - 4));
  const spd = v.sample('speed_kmh', tClamped);
  const altC = isNum(alt) ? alt : v.sample('alt_km', tClamped);
  const descending = isNum(altC) && isNum(altPrev) && (altC < altPrev - 0.03) && tClamped > (v.maxAltT || 180);

  const sampleEngineCue = (role) => {
    const cues = F.engineCues || (F.raw && F.raw.engine_cues);
    if (!Array.isArray(cues)) return null;
    const want = role === 'first' ? ['booster', 'first'] : ['ship', 'upper'];
    const c = cues.find((x) => x && want.includes(String(x.vehicle || '').toLowerCase()));
    if (!c || !Array.isArray(c.t) || !Array.isArray(c.engines) || !c.t.length) return null;
    if (t < c.t[0]) return 0;
    if (t >= c.t[c.t.length - 1]) return c.engines[c.engines.length - 1];
    for (let i = 0; i < c.t.length - 1; i++) {
      if (t >= c.t[i] && t <= c.t[i + 1]) {
        const span = c.t[i + 1] - c.t[i];
        const f = span > 1e-6 ? (t - c.t[i]) / span : 0;
        return c.engines[i] + (c.engines[i + 1] - c.engines[i]) * f;
      }
    }
    return 0;
  };

  let thrust = 0;
  let engines = v.role === 'first' ? 33 : 6;
  if (t < -3.0) {
    thrust = 0;
    engines = 0;
  } else if (t < 0) {
    thrust = v.role === 'first' ? smooth(-3.0, 0, t) * 0.92 : 0;
    engines = v.role === 'first' ? 33 : 0;
  } else if (v.role === 'first') {
    const cueEng = sampleEngineCue('first');
    if (cueEng != null) {
      engines = cueEng;
      thrust = cueEng > 0.25 ? clamp(cueEng / 33, 0.24, 1.0) : 0;
    } else {
      const mecoFade = mecoT != null ? (1 - smooth(mecoT - 0.15, mecoT + 0.85, t)) : 1;
      const pastMeco = mecoT != null && t >= mecoT + 0.85;
      if (!pastMeco) {
        let baseT = 0;
        if (isNum(pg)) baseT = clamp((pg - 0.25) / 2.2, 0.35, 1.0);
        else if (isNum(ag)) baseT = ag > -0.1 ? clamp(0.55 + ag * 0.25, 0.35, 1.0) : 0;
        else baseT = t < 160 ? 0.8 : 0;
        thrust = baseT * mecoFade;
      } else {
        if (isNum(pg) && pg > 0.55) thrust = clamp((pg - 0.4) / 2.2, 0.25, 0.95);
        else thrust = 0;
      }
      engines = thrust > 0.01 ? 33 : 0;
    }
  } else {
    const cueEng = sampleEngineCue('upper');
    const preSep = stagT != null && t < stagT - 1.2;
    const secoFade = secoT != null ? (1 - smooth(secoT - 0.15, secoT + 0.85, t)) : 1;
    const pastSeco = secoT != null && t >= secoT + 0.85;
    if (preSep || pastSeco) {
      thrust = 0;
      engines = 0;
    } else if (cueEng != null) {
      engines = cueEng;
      const pgBoost = isNum(pg) ? clamp((pg - 0.6) / 3.0, 0, 1) : 0.35;
      thrust = cueEng > 0.1 ? (0.90 + 0.10 * pgBoost) * secoFade : 0;
    } else if (F.family === 'starship' && stagT != null && secoT != null) {
      const pgBoost = isNum(pg) ? clamp((pg - 0.6) / 3.0, 0, 1) : 0.35;
      thrust = (0.90 + 0.10 * pgBoost) * secoFade;
      engines = thrust > 0.01 ? 6 : 0;
    } else if (isNum(pg)) {
      thrust = (pg > 0.18 ? clamp((pg - 0.12) / 1.8, 0.35, 1.0) : 0) * secoFade;
      engines = thrust > 0.01 ? 6 : 0;
    } else if (isNum(ag)) {
      thrust = (ag > 0.1 ? clamp(0.45 + ag * 0.25, 0.35, 1.0) : 0) * secoFade;
      engines = thrust > 0.01 ? 6 : 0;
    } else {
      thrust = 0.65 * secoFade;
      engines = thrust > 0.01 ? 6 : 0;
    }
  }

  let phase = 'COAST';
  if (t < -1.5) phase = 'PRE-LAUNCH';
  else if (t < 0) phase = 'IGNITION';
  else if (t < 6) phase = 'LIFTOFF';
  else if (isNum(altC) && altC <= 0.25 && isNum(spd) && spd <= 45 && t > 120) phase = 'LANDED';
  else if (descending && isNum(altC) && altC < 95 && ((isNum(spd) && spd > 1200) || (altC > 12 && isNum(spd) && spd > 400))) phase = 'REENTRY';
  else if (descending && isNum(altC) && altC <= 20) phase = 'DESCENT';
  else if (t >= F.tEnd - 0.5 || t > v.t1 + 0.5) phase = 'REPLAY ENDED';
  else if (maxQT != null && Math.abs(t - maxQT) <= 7) phase = 'MAX Q';
  else if (mecoT != null && Math.abs(t - mecoT) <= 3.5 && v.role === 'first') phase = 'MECO';
  else if (stagT != null && Math.abs(t - stagT) <= 4.0) phase = 'STAGE SEP';
  else if (secoT != null && Math.abs(t - secoT) <= 5.0 && v.role === 'upper') phase = 'SECO';
  else if (secoT != null && t > secoT + 5 && v.role === 'upper') phase = 'ORBITAL COAST';
  else if (v.role === 'first' && mecoT != null && t > mecoT + 3.5) {
    if (thrust > 0.15) phase = (isNum(altC) && altC < 15) ? 'LANDING BURN' : 'BOOSTBACK / ENTRY';
    else phase = 'BALLISTIC COAST';
  } else if (v.role === 'upper' && thrust > 0.15) {
    phase = F.family === 'starship' ? 'SHIP ASCENT' : (F.family === 'sls' ? 'ICPS / ORION COAST' : (F.family === 'saturnv' ? 'S-II / S-IVB BURN' : 'STAGE 2 BURN'));
  } else if (thrust > 0.15) {
    phase = isNum(q) && q > 20 ? 'ASCENT (HIGH Q)' : 'ASCENT';
  }

  if (v.role === 'first' && mecoT != null && t > mecoT + 3.5 && thrust > 0.05 && phase === 'COAST') {
    phase = 'BOOSTBACK';
  }
  return { thrust, phase, engines };
}

const _up = new THREE.Vector3();
const _east = new THREE.Vector3();
const _north = new THREE.Vector3();
const _fwdH = new THREE.Vector3();
const _nose = new THREE.Vector3();
const _right = new THREE.Vector3();
const _back = new THREE.Vector3();
const _mat = new THREE.Matrix4();
const _yAxis = new THREE.Vector3(0, 1, 0);

/**
 * Compute vehicle attitude basis (nose, right, back, up, pitchDeg) from position & telemetry.
 */
const _rRot = new THREE.Vector3();
const _bRot = new THREE.Vector3();

export function computeAttitude(pos, nextPos, azRad, gammaDeg, out, rollDeg = 0) {
  _up.copy(pos).normalize();
  _east.crossVectors(_yAxis, _up);
  if (_east.lengthSq() < 1e-8) _east.set(0, 0, -1);
  _east.normalize();
  _north.crossVectors(_up, _east).normalize();

  _fwdH.set(0, 0, 0);
  if (nextPos) {
    _fwdH.copy(nextPos).sub(pos);
    _fwdH.addScaledVector(_up, -_fwdH.dot(_up));
  }
  if (_fwdH.lengthSq() < 1e-12) {
    _fwdH.copy(_north).multiplyScalar(Math.cos(azRad)).addScaledVector(_east, Math.sin(azRad));
  } else {
    _fwdH.normalize();
  }

  const pitchDeg = isNum(gammaDeg) ? clamp(gammaDeg, -89, 90) : 90;
  const gRad = pitchDeg * DEG;
  _nose.copy(_up).multiplyScalar(Math.sin(gRad)).addScaledVector(_fwdH, Math.cos(gRad));
  if (_nose.lengthSq() < 1e-8) _nose.copy(_up);
  _nose.normalize();

  _right.crossVectors(_fwdH, _up);
  if (_right.lengthSq() < 1e-8) _right.copy(_east);
  _right.normalize();

  _back.crossVectors(_right, _nose).normalize();

  if (isNum(rollDeg) && Math.abs(rollDeg) > 1e-6) {
    const rRad = rollDeg * DEG;
    const c = Math.cos(rRad), s = Math.sin(rRad);
    _rRot.copy(_right).multiplyScalar(c).addScaledVector(_back, s).normalize();
    _bRot.copy(_back).multiplyScalar(c).addScaledVector(_right, -s).normalize();
    _right.copy(_rRot);
    _back.copy(_bRot);
  }

  out.up.copy(_up);
  out.fwdH.copy(_fwdH);
  out.nose.copy(_nose);
  out.right.copy(_right);
  out.back.copy(_back);
  out.pitchDeg = pitchDeg;
  _mat.makeBasis(_right, _nose, _back);
  out.quat.setFromRotationMatrix(_mat);
  return out;
}


function buildSlsFirst(dim) {
  const g = new THREE.Group();
  const R = dim.radius, H = dim.firstH;

  const orangeMat = new THREE.MeshStandardMaterial({
    color: 0xd46224,
    metalness: 0.04,
    roughness: 0.78,
  });
  const intertankMat = new THREE.MeshStandardMaterial({
    color: 0xb64c18,
    metalness: 0.06,
    roughness: 0.82,
  });
  const whiteMat = new THREE.MeshStandardMaterial({
    color: 0xe8edf2,
    metalness: 0.08,
    roughness: 0.44,
  });
  const darkBandMat = new THREE.MeshStandardMaterial({
    color: 0x1b2028,
    metalness: 0.28,
    roughness: 0.56,
  });
  const nozzleMat = new THREE.MeshStandardMaterial({
    color: 0x3b424c,
    metalness: 0.82,
    roughness: 0.28,
  });
  const throatMat = new THREE.MeshStandardMaterial({
    color: 0x181c22,
    emissive: new THREE.Color(0x000000),
    emissiveIntensity: 1.0,
    roughness: 0.5,
  });

  // Main orange SOFI foam core stage
  const coreH = H * 0.84;
  const core = new THREE.Mesh(new THREE.CylinderGeometry(R, R, coreH, 32), orangeMat);
  core.position.y = H * 0.09 + coreH * 0.5;
  g.add(core);

  // Ribbed intertank band
  const inter = new THREE.Mesh(new THREE.CylinderGeometry(R * 1.012, R * 1.012, H * 0.10, 32), intertankMat);
  inter.position.y = H * 0.72;
  g.add(inter);

  // White aft engine section + white forward skirt
  const aft = new THREE.Mesh(new THREE.CylinderGeometry(R * 1.005, R * 1.02, H * 0.09, 32), whiteMat);
  aft.position.y = H * 0.045;
  g.add(aft);

  const fwd = new THREE.Mesh(new THREE.CylinderGeometry(R * 1.005, R * 1.005, H * 0.07, 32), whiteMat);
  fwd.position.y = H * 0.965;
  g.add(fwd);

  // Systems tunnels (port/starboard orange raceways)
  for (const s of [-1, 1]) {
    const tunnel = new THREE.Mesh(new THREE.BoxGeometry(R * 0.14, coreH * 0.92, R * 0.14), intertankMat);
    tunnel.position.set(0, H * 0.51, s * R * 1.02);
    g.add(tunnel);
  }

  // 4 RS-25 nozzles in square cluster
  const bellLen = R * 0.95;
  const bellGeo = new THREE.CylinderGeometry(R * 0.18, R * 0.34, bellLen, 16, 1, true);
  const thrGeo = new THREE.CircleGeometry(R * 0.28, 12);
  const offsets = [[-1, -1], [1, -1], [-1, 1], [1, 1]];
  for (const [ox, oz] of offsets) {
    const bell = new THREE.Mesh(bellGeo, nozzleMat);
    bell.position.set(ox * R * 0.42, -bellLen * 0.38, oz * R * 0.42);
    g.add(bell);
    const thr = new THREE.Mesh(thrGeo, throatMat);
    thr.rotation.x = Math.PI * 0.5;
    thr.position.set(ox * R * 0.42, -bellLen * 0.84, oz * R * 0.42);
    g.add(thr);
  }

  // Core stage RS-25 hydrolox plume (translucent ice-blue / pale white)
  const plume = makePlume(R * 1.02, H * 1.85, 0xe8f7ff, 0x62b4ff, true, throatMat);
  plume.group.position.y = -bellLen * 0.65;
  g.add(plume.group);

  // Twin 5-segment Solid Rocket Boosters (SRBs) with independent separation animation
  const srbR = R * 0.45;
  const srbH = H * 0.84;
  const srbX = R * 1.54;
  const srbThroatMat = new THREE.MeshStandardMaterial({
    color: 0x221a12,
    emissive: new THREE.Color(0x000000),
    emissiveIntensity: 1.0,
    roughness: 0.5,
  });
  const srbs = [];
  for (const side of [-1, 1]) {
    const sg = new THREE.Group();
    sg.position.set(side * srbX, 0, 0);

    const body = new THREE.Mesh(new THREE.CylinderGeometry(srbR, srbR, srbH * 0.86, 22), whiteMat);
    body.position.y = srbH * 0.46;
    sg.add(body);

    // 5-segment black roll stripes & field joints
    for (const frac of [0.16, 0.33, 0.50, 0.67, 0.82]) {
      const band = new THREE.Mesh(new THREE.CylinderGeometry(srbR * 1.02, srbR * 1.02, srbH * 0.022, 22), darkBandMat);
      band.position.y = srbH * frac;
      sg.add(band);
    }

    // Ogive nose cone
    const nose = new THREE.Mesh(new THREE.ConeGeometry(srbR, srbH * 0.14, 22), whiteMat);
    nose.position.y = srbH * 0.96;
    sg.add(nose);

    // Aft skirt & solid nozzle
    const skirt = new THREE.Mesh(new THREE.CylinderGeometry(srbR * 1.02, srbR * 1.32, srbH * 0.08, 22), whiteMat);
    skirt.position.y = srbH * 0.02;
    sg.add(skirt);

    const srbNoz = new THREE.Mesh(new THREE.CylinderGeometry(srbR * 0.45, srbR * 0.72, srbR * 1.1, 16, 1, true), nozzleMat);
    srbNoz.position.y = -srbR * 0.45;
    sg.add(srbNoz);

    // Attach strut to core
    const strut = new THREE.Mesh(new THREE.BoxGeometry(R * 0.45, R * 0.22, R * 0.22), darkBandMat);
    strut.position.set(-side * srbR * 1.05, srbH * 0.76, 0);
    sg.add(strut);

    // Bright aluminized solid-rocket plume
    const srbPlume = makePlume(srbR * 1.35, H * 2.15, 0xfff8dc, 0xff9828, false, srbThroatMat);
    srbPlume.group.position.y = -srbR * 0.85;
    sg.add(srbPlume.group);

    enableShadows(sg, true, true);
    g.add(sg);
    srbs.push({ side, group: sg, plume: srbPlume, baseX: side * srbX });
  }

  enableShadows(g, true, true);
  const rcs = makeRcsSystem(R, H, false);
  g.add(rcs.group);
  const reentry = makeReentryPlasma(R, H, false);
  g.add(reentry.group);

  const updateSubStages = (t, F, altKm, wall, thrust) => {
    const srbEv = F && F.events ? F.events.find((e) => e.key === 'srb_sep') : null;
    const sepT = srbEv ? srbEv.t : 132;
    const dt = t - sepT;
    for (const s of srbs) {
      if (dt < 0) {
        s.group.visible = true;
        s.group.position.set(s.baseX, 0, 0);
        s.group.rotation.set(0, 0, 0);
        const srbFire = (t >= -0.2 && thrust > 0.05) ? Math.min(1.0, thrust * 1.15) : 0;
        s.plume.update(srbFire, altKm, wall);
      } else if (dt < 26) {
        s.group.visible = true;
        const p = dt / 26;
        const spread = R * (1.8 * dt + 0.14 * dt * dt);
        const drop = H * (0.04 * dt + 0.018 * dt * dt);
        s.group.position.set(s.baseX + s.side * Math.min(spread, R * 38), -Math.min(drop, H * 12), 0);
        s.group.rotation.set(0, 0, -s.side * Math.min(1.1, 0.055 * dt));
        // Brief BSM tailoff puff right at separation
        const tail = dt < 1.8 ? (1 - dt / 1.8) * 0.35 : 0;
        s.plume.update(tail, altKm, wall);
      } else {
        s.group.visible = false;
        s.plume.update(0, altKm, wall);
      }
    }
  };

  return { group: g, plume, nozzleMat: throatMat, rcs, reentry, height: H, isMethalox: true, updateSubStages };
}

function buildSlsUpper(dim) {
  const g = new THREE.Group();
  const R = dim.radius, H = dim.upperH;

  const whiteMat = new THREE.MeshStandardMaterial({ color: 0xecf0f5, metalness: 0.08, roughness: 0.42 });
  const orangeMat = new THREE.MeshStandardMaterial({ color: 0xd46224, metalness: 0.04, roughness: 0.78 });
  const darkMat = new THREE.MeshStandardMaterial({ color: 0x202630, metalness: 0.38, roughness: 0.52 });
  const esmMat = new THREE.MeshStandardMaterial({ color: 0xadb8c4, metalness: 0.55, roughness: 0.36 });
  const nozzleMat = new THREE.MeshStandardMaterial({ color: 0x3b424c, metalness: 0.8, roughness: 0.3 });
  const throatMat = new THREE.MeshStandardMaterial({ color: 0x161a20, emissive: new THREE.Color(0x000000), emissiveIntensity: 1.0, roughness: 0.5 });

  // Tapered LVSA (Launch Vehicle Stage Adapter)
  const lvsaH = H * 0.28;
  const icpsR = R * 0.62;
  const lvsa = new THREE.Mesh(new THREE.CylinderGeometry(icpsR, R, lvsaH, 28), whiteMat);
  lvsa.position.y = lvsaH * 0.5;
  g.add(lvsa);

  // ICPS cryo tank (orange + white collar)
  const icpsH = H * 0.24;
  const icps = new THREE.Mesh(new THREE.CylinderGeometry(icpsR, icpsR, icpsH, 26), orangeMat);
  icps.position.y = lvsaH + icpsH * 0.5;
  g.add(icps);

  // Orion Stage Adapter + European Service Module
  const esmH = H * 0.16;
  const esm = new THREE.Mesh(new THREE.CylinderGeometry(icpsR * 0.94, icpsR * 0.98, esmH, 24), esmMat);
  esm.position.y = lvsaH + icpsH + esmH * 0.5;
  g.add(esm);

  // Orion Crew Module (white cone)
  const cmH = H * 0.13;
  const cm = new THREE.Mesh(new THREE.CylinderGeometry(icpsR * 0.34, icpsR * 0.94, cmH, 24), whiteMat);
  cm.position.y = lvsaH + icpsH + esmH + cmH * 0.5;
  g.add(cm);

  // Launch Abort System (LAS) tower (jettisons cleanly at las_sep)
  const lasGroup = new THREE.Group();
  const lasBaseY = lvsaH + icpsH + esmH + cmH;
  const lasOgive = new THREE.Mesh(new THREE.CylinderGeometry(icpsR * 0.16, icpsR * 0.40, H * 0.08, 20), whiteMat);
  lasOgive.position.y = lasBaseY + H * 0.04;
  lasGroup.add(lasOgive);
  const lasTower = new THREE.Mesh(new THREE.CylinderGeometry(icpsR * 0.10, icpsR * 0.15, H * 0.15, 16), whiteMat);
  lasTower.position.y = lasBaseY + H * 0.155;
  lasGroup.add(lasTower);
  const lasTip = new THREE.Mesh(new THREE.ConeGeometry(icpsR * 0.10, H * 0.04, 16), darkMat);
  lasTip.position.y = lasBaseY + H * 0.25;
  lasGroup.add(lasTip);
  g.add(lasGroup);

  // RL10 engine bell (visible after Core Stage / ICPS separation)
  const bellLen = icpsR * 0.9;
  const bell = new THREE.Mesh(new THREE.CylinderGeometry(icpsR * 0.18, icpsR * 0.38, bellLen, 16, 1, true), nozzleMat);
  bell.position.y = -bellLen * 0.45;
  g.add(bell);

  enableShadows(g, true, true);
  const plume = makePlume(icpsR * 0.9, H * 1.9, 0xe6f7ff, 0x62b4ff, true, throatMat);
  plume.group.position.y = -bellLen * 0.7;
  g.add(plume.group);

  const rcs = makeRcsSystem(icpsR, H, true);
  g.add(rcs.group);
  const reentry = makeReentryPlasma(icpsR, H, false);
  g.add(reentry.group);

  const updateSubStages = (t, F) => {
    const lasEv = F && F.events ? F.events.find((e) => e.key === 'las_sep') : null;
    const lasT = lasEv ? lasEv.t : 196;
    const dt = t - lasT;
    if (dt < 0) {
      lasGroup.visible = true;
      lasGroup.position.set(0, 0, 0);
      lasGroup.rotation.set(0, 0, 0);
    } else if (dt < 12) {
      lasGroup.visible = true;
      lasGroup.position.set(R * 0.35 * dt, H * (0.28 * dt + 0.08 * dt * dt), 0);
      lasGroup.rotation.set(0, 0, -0.08 * dt);
    } else {
      lasGroup.visible = false;
    }
  };

  return { group: g, plume, nozzleMat: throatMat, rcs, reentry, height: H, isMethalox: true, updateSubStages };
}

function buildSaturnVFirst(dim) {
  const g = new THREE.Group();
  const R = dim.radius, H = dim.firstH;

  const whiteMat = new THREE.MeshStandardMaterial({ color: 0xedf1f6, metalness: 0.08, roughness: 0.42 });
  const blackMat = new THREE.MeshStandardMaterial({ color: 0x14171c, metalness: 0.18, roughness: 0.54 });
  const redMat = new THREE.MeshStandardMaterial({ color: 0xc92a2a, metalness: 0.12, roughness: 0.45 });
  const nozzleMat = new THREE.MeshStandardMaterial({ color: 0x343a42, metalness: 0.80, roughness: 0.30 });
  const throatMat = new THREE.MeshStandardMaterial({ color: 0x161412, emissive: new THREE.Color(0x000000), emissiveIntensity: 1.0, roughness: 0.5 });

  // White S-IC core cylinder
  const body = new THREE.Mesh(new THREE.CylinderGeometry(R, R, H, 36), whiteMat);
  body.position.y = H * 0.5;
  g.add(body);

  // Iconic Saturn V black-and-white roll pattern: 4 alternating black vertical quadrants on lower third
  const quadH = H * 0.32;
  for (let i = 0; i < 2; i++) {
    const seg = new THREE.Mesh(
      new THREE.CylinderGeometry(R * 1.008, R * 1.008, quadH, 12, 1, true, i * Math.PI, Math.PI * 0.5),
      blackMat
    );
    seg.position.y = quadH * 0.5 + H * 0.04;
    g.add(seg);
  }
  // Black forward intertank / S-IC/S-II interstage collar
  const topBand = new THREE.Mesh(new THREE.CylinderGeometry(R * 1.01, R * 1.01, H * 0.14, 36), blackMat);
  topBand.position.y = H * 0.93;
  g.add(topBand);

  // Red USA accent stripe on upper white section
  const redBand = new THREE.Mesh(new THREE.CylinderGeometry(R * 1.009, R * 1.009, H * 0.025, 36), redMat);
  redBand.position.y = H * 0.62;
  g.add(redBand);

  // 4 swept aerodynamic tail fins + F-1 engine fairings
  for (let i = 0; i < 4; i++) {
    const ang = i * Math.PI * 0.5 + Math.PI * 0.25;
    const piv = new THREE.Group();
    piv.rotation.y = ang;
    const fairing = new THREE.Mesh(new THREE.ConeGeometry(R * 0.26, H * 0.18, 12), blackMat);
    fairing.position.set(R * 1.04, H * 0.09, 0);
    piv.add(fairing);
    const fin = new THREE.Mesh(new THREE.BoxGeometry(R * 0.68, H * 0.11, R * 0.06), blackMat);
    fin.position.set(R * 1.32, H * 0.055, 0);
    fin.rotation.z = -0.22;
    piv.add(fin);
    g.add(piv);
  }

  // 5 massive F-1 engine bells (1 center + 4 outboard)
  const bellLen = R * 0.98;
  const bellGeo = new THREE.CylinderGeometry(R * 0.18, R * 0.36, bellLen, 16, 1, true);
  const thrGeo = new THREE.CircleGeometry(R * 0.30, 12);
  const f1Pos = [[0, 0], [0.68, 0], [-0.68, 0], [0, 0.68], [0, -0.68]];
  for (const [ox, oz] of f1Pos) {
    const bell = new THREE.Mesh(bellGeo, nozzleMat);
    bell.position.set(ox * R, -bellLen * 0.42, oz * R);
    g.add(bell);
    const thr = new THREE.Mesh(thrGeo, throatMat);
    thr.rotation.x = Math.PI * 0.5;
    thr.position.set(ox * R, -bellLen * 0.88, oz * R);
    g.add(thr);
  }

  enableShadows(g, true, true);
  const plume = makePlume(R * 1.24, H * 2.35, 0xfff2c6, 0xff7b1c, false, throatMat);
  plume.group.position.y = -bellLen * 0.62;
  g.add(plume.group);

  const rcs = makeRcsSystem(R, H, false);
  g.add(rcs.group);
  const reentry = makeReentryPlasma(R, H, false);
  g.add(reentry.group);
  return { group: g, plume, nozzleMat: throatMat, rcs, reentry, height: H, isMethalox: false };
}

function buildSaturnVUpper(dim) {
  const g = new THREE.Group();
  const R = dim.radius, H = dim.upperH;

  const whiteMat = new THREE.MeshStandardMaterial({ color: 0xedf1f6, metalness: 0.08, roughness: 0.42 });
  const blackMat = new THREE.MeshStandardMaterial({ color: 0x15181e, metalness: 0.20, roughness: 0.52 });
  const silverMat = new THREE.MeshStandardMaterial({ color: 0xb6c0cc, metalness: 0.72, roughness: 0.28 });
  const cmMat = new THREE.MeshStandardMaterial({ color: 0x7b8594, metalness: 0.68, roughness: 0.30 });
  const nozzleMat = new THREE.MeshStandardMaterial({ color: 0x3b424c, metalness: 0.80, roughness: 0.30 });
  const throatMat = new THREE.MeshStandardMaterial({ color: 0x161a20, emissive: new THREE.Color(0x000000), emissiveIntensity: 1.0, roughness: 0.5 });

  // S-II second stage sub-group (separates cleanly at s2_sep T+549s)
  const s2Group = new THREE.Group();
  const s2H = H * 0.42;
  const s2Body = new THREE.Mesh(new THREE.CylinderGeometry(R, R, s2H, 32), whiteMat);
  s2Body.position.y = s2H * 0.5;
  s2Group.add(s2Body);
  const s2Band = new THREE.Mesh(new THREE.CylinderGeometry(R * 1.008, R * 1.008, s2H * 0.14, 32), blackMat);
  s2Band.position.y = s2H * 0.07;
  s2Group.add(s2Band);
  // S-II / S-IVB tapered interstage
  const s4R = R * 0.66;
  const interH = H * 0.10;
  const inter = new THREE.Mesh(new THREE.CylinderGeometry(s4R, R, interH, 28), blackMat);
  inter.position.y = s2H + interH * 0.5;
  s2Group.add(inter);
  // 5 J-2 engines on S-II
  const j2Len = R * 0.55;
  for (const [ox, oz] of [[0, 0], [0.55, 0], [-0.55, 0], [0, 0.55], [0, -0.55]]) {
    const b = new THREE.Mesh(new THREE.CylinderGeometry(R * 0.10, R * 0.22, j2Len, 12, 1, true), nozzleMat);
    b.position.set(ox * R, -j2Len * 0.45, oz * R);
    s2Group.add(b);
  }
  g.add(s2Group);

  // S-IVB + SLA + Apollo CSM sub-group
  const s4Group = new THREE.Group();
  const s4Base = s2H + interH;
  const s4H = H * 0.20;
  const s4Body = new THREE.Mesh(new THREE.CylinderGeometry(s4R, s4R, s4H, 26), whiteMat);
  s4Body.position.y = s4Base + s4H * 0.5;
  s4Group.add(s4Body);
  // Black Instrument Unit ring
  const iu = new THREE.Mesh(new THREE.CylinderGeometry(s4R * 1.01, s4R * 1.01, H * 0.03, 26), blackMat);
  iu.position.y = s4Base + s4H;
  s4Group.add(iu);
  // Tapered white SLA (Spacecraft-LM Adapter)
  const slaH = H * 0.12;
  const smR = R * 0.40;
  const sla = new THREE.Mesh(new THREE.CylinderGeometry(smR, s4R, slaH, 24), whiteMat);
  sla.position.y = s4Base + s4H + slaH * 0.5;
  s4Group.add(sla);
  // Metallic silver Apollo Service Module
  const smH = H * 0.09;
  const sm = new THREE.Mesh(new THREE.CylinderGeometry(smR, smR, smH, 24), silverMat);
  sm.position.y = s4Base + s4H + slaH + smH * 0.5;
  s4Group.add(sm);
  // Apollo Command Module cone
  const cmH = H * 0.06;
  const cm = new THREE.Mesh(new THREE.CylinderGeometry(smR * 0.28, smR, cmH, 24), cmMat);
  cm.position.y = s4Base + s4H + slaH + smH + cmH * 0.5;
  s4Group.add(cm);

  // Launch Escape System (LES) tower (jettisons cleanly at T+197s)
  const lesGroup = new THREE.Group();
  const lesY = s4Base + s4H + slaH + smH + cmH;
  const lesTower = new THREE.Mesh(new THREE.CylinderGeometry(smR * 0.12, smR * 0.22, H * 0.11, 14), whiteMat);
  lesTower.position.y = lesY + H * 0.055;
  lesGroup.add(lesTower);
  const lesTip = new THREE.Mesh(new THREE.ConeGeometry(smR * 0.12, H * 0.03, 14), blackMat);
  lesTip.position.y = lesY + H * 0.125;
  lesGroup.add(lesTip);
  s4Group.add(lesGroup);

  // S-IVB single J-2 nozzle + hydrolox plume
  const s4Bell = new THREE.Mesh(new THREE.CylinderGeometry(s4R * 0.16, s4R * 0.34, j2Len, 14, 1, true), nozzleMat);
  s4Bell.position.y = s4Base - j2Len * 0.45;
  s4Group.add(s4Bell);
  const s4Plume = makePlume(s4R * 0.95, H * 1.65, 0xe8f7ff, 0x62b4ff, true, throatMat);
  s4Plume.group.position.y = s4Base - j2Len * 0.7;
  s4Group.add(s4Plume.group);

  g.add(s4Group);

  enableShadows(g, true, true);
  // Primary upper plume sits at S-II base (switches to s4Plume after S-II sep)
  const plume = makePlume(R * 1.05, H * 1.75, 0xe8f7ff, 0x62b4ff, true, throatMat);
  plume.group.position.y = -j2Len * 0.65;
  s2Group.add(plume.group);

  const rcs = makeRcsSystem(s4R, H, true);
  g.add(rcs.group);
  const reentry = makeReentryPlasma(R, H, false);
  g.add(reentry.group);

  const updateSubStages = (t, F, altKm, wall, thrust) => {
    const lasEv = F && F.events ? F.events.find((e) => e.key === 'las_sep') : null;
    const lasT = lasEv ? lasEv.t : 197;
    const dtLas = t - lasT;
    if (dtLas < 0) {
      lesGroup.visible = true;
      lesGroup.position.set(0, 0, 0);
      lesGroup.rotation.set(0, 0, 0);
    } else if (dtLas < 12) {
      lesGroup.visible = true;
      lesGroup.position.set(R * 0.3 * dtLas, H * (0.22 * dtLas + 0.06 * dtLas * dtLas), 0);
      lesGroup.rotation.set(0, 0, -0.07 * dtLas);
    } else {
      lesGroup.visible = false;
    }

    const s2Ev = F && F.events ? F.events.find((e) => e.key === 's2_sep') : null;
    const s2T = s2Ev ? s2Ev.t : 549;
    const dtS2 = t - s2T;
    if (dtS2 < 0) {
      s2Group.visible = true;
      s2Group.position.set(0, 0, 0);
      s2Group.rotation.set(0, 0, 0);
      s4Plume.update(0, altKm, wall);
    } else {
      // S-II shuts down and drifts aft; S-IVB single J-2 ignites!
      plume.update(0, altKm, wall);
      s4Plume.update(thrust, altKm, wall);
      if (dtS2 < 35) {
        s2Group.visible = true;
        s2Group.position.set(0, -H * (0.04 * dtS2 + 0.015 * dtS2 * dtS2), 0);
        s2Group.rotation.set(0.012 * dtS2, 0, 0.008 * dtS2);
      } else {
        s2Group.visible = false;
      }
    }
  };

  return { group: g, plume, nozzleMat: throatMat, rcs, reentry, height: H, isMethalox: true, updateSubStages };
}

function applyFamilyStyling(stage, family, dim) {
  if (!stage || !stage.group) return;
  if (family === 'electron') {
    // Rocket Lab Electron: matte black carbon-composite hull with subtle red/silver trim
    stage.group.traverse((o) => {
      if (!o.isMesh || !o.material || o.name === 'plume') return;
      const m = o.material;
      if (m.color && m.color.r > 0.65 && m.color.g > 0.65 && m.color.b > 0.65) {
        const cloned = m.clone();
        cloned.color.setHex(0x1b1e24);
        cloned.roughness = 0.52;
        cloned.metalness = 0.28;
        o.material = cloned;
      }
    });
    const band = new THREE.Mesh(
      new THREE.CylinderGeometry(dim.radius * 1.018, dim.radius * 1.018, stage.height * 0.032, 24),
      new THREE.MeshStandardMaterial({ color: 0xc82828, roughness: 0.42, metalness: 0.22 })
    );
    band.position.y = stage.height * 0.72;
    stage.group.add(band);
  } else if (family === 'newglenn') {
    // Blue Origin New Glenn: bright white hull with deep slate-blue accent bands & BE-4 methalox glow
    const blueBand = new THREE.Mesh(
      new THREE.CylinderGeometry(dim.radius * 1.016, dim.radius * 1.016, stage.height * 0.055, 28),
      new THREE.MeshStandardMaterial({ color: 0x1a4c8a, roughness: 0.44, metalness: 0.26 })
    );
    blueBand.position.y = stage.height * 0.26;
    stage.group.add(blueBand);
    stage.isMethalox = true;
  }
}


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
      const spreadW = H * (0.48 + 0.62 * grow);
      const cloudH = H * (0.38 + 0.42 * grow);

      for (const p of puffs) {
        if (p.kind === 'steam') {
          const r = spreadW * p.radFrac * (0.85 + 0.25 * Math.sin(dtSplash * 0.4 + p.phase * 6.28));
          const y = cloudH * p.rise + R * 0.8;
          p.sp.position.set(Math.cos(p.a) * r, y, Math.sin(p.a) * r);
          const s = H * p.sz * (0.42 + 0.36 * grow);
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
        f.mat.opacity = 0.92 * fireFade * flick;
      }
    },
  };
}

export class SimVehicleRig {
  constructor(family) {
    const f = String(family || 'falcon').toLowerCase();
    this.family = (f === 'starship' || f === 'electron' || f === 'newglenn' || f === 'sls' || f === 'saturnv') ? f : 'falcon';
    this.dim = SIM_SCALE[this.family] || SIM_SCALE.falcon;
    this.root = new THREE.Group();
    this.root.visible = false;

    if (this.family === 'starship') {
      this.first = buildStarshipFirst(this.dim);
      this.upper = buildStarshipUpper(this.dim);
    } else if (this.family === 'sls') {
      this.first = buildSlsFirst(this.dim);
      this.upper = buildSlsUpper(this.dim);
    } else if (this.family === 'saturnv') {
      this.first = buildSaturnVFirst(this.dim);
      this.upper = buildSaturnVUpper(this.dim);
    } else {
      this.first = buildFalconFirst(this.dim);
      this.upper = buildFalconUpper(this.dim);
      if (this.family === 'electron' || this.family === 'newglenn') {
        applyFamilyStyling(this.first, this.family, this.dim);
        applyFamilyStyling(this.upper, this.family, this.dim);
      }
    }

    this.root.add(this.first.group);
    this.root.add(this.upper.group);

    // Pad jump fix: draw the opaque rocket body at renderOrder 2.7, after the sunk pad (2.5), so the
    // depth test disabled pad never paints over the rocket. Plumes (3 and 5) stay above the body.
    for (const vg of [this.first.group, this.upper.group]) {
      vg.traverse((o) => {
        if (!o.isMesh && !o.isSprite) return;
        const mats = Array.isArray(o.material) ? o.material : [o.material];
        if (o.renderOrder === 0 && mats.every((m) => m && !m.transparent)) o.renderOrder = 2.7;
      });
    }

    // Max-Q aerodynamic condensation vapor cone attached to active vehicle
    this.vaporCone = makeVaporCone(this.dim.radius, this.dim.totalH);
    this.root.add(this.vaporCone.mesh);

    // Launchpad architecture & liftoff steam cloud positioned at siteDir by globe.js
    this.padGroup = new THREE.Group();
    this.padMesh = buildLaunchPad(this.family, this.dim);
    this.padSteam = createLiftoffSteam(this.dim);
    this.padGroup.add(this.padMesh);
    this.padGroup.add(this.padSteam.group);
    this.splashCloud = createSplashdownCloud(this.dim);
    this.root.add(this.splashCloud.group);
    this.root.add(this.padGroup);

    // Dynamic engine-plume bounce point light: decay = 0.0 prevents inverse-square blowout at 0.002-unit world scale
    const lightHex = (this.family === 'starship' || this.family === 'newglenn') ? 0x9ec6ff : 0xffa652;
    this.plumeLight = new THREE.PointLight(lightHex, 0, this.dim.totalH * 4.2, 0.0);
    this.root.add(this.plumeLight);

    this.firstAtt = {
      up: new THREE.Vector3(0, 1, 0), fwdH: new THREE.Vector3(1, 0, 0),
      nose: new THREE.Vector3(0, 1, 0), right: new THREE.Vector3(0, 0, 1),
      back: new THREE.Vector3(-1, 0, 0), quat: new THREE.Quaternion(), pitchDeg: 90,
    };
    this.upperAtt = {
      up: new THREE.Vector3(0, 1, 0), fwdH: new THREE.Vector3(1, 0, 0),
      nose: new THREE.Vector3(0, 1, 0), right: new THREE.Vector3(0, 0, 1),
      back: new THREE.Vector3(-1, 0, 0), quat: new THREE.Quaternion(), pitchDeg: 90,
    };
  }

  dispose() {
    this.root.traverse((o) => {
      if (o.geometry) o.geometry.dispose();
      if (o.material) {
        if (Array.isArray(o.material)) o.material.forEach((m) => m.dispose());
        else o.material.dispose();
      }
    });
  }
}
