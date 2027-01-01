// flightreplay viewer - high-detail PBR 3D rockets, volumetric plumes, Max-Q vapor, launchpad architecture & shadows.
import * as THREE from 'three';
import { createPlumeMaterial, createVaporConeMaterial, createReentryPlasmaMaterial, createRcsPuffMaterial, createHotStageMaterial } from './sim_shaders.js?v=20261231o';
import { createAllWearMaps, createStarshipHullMaps } from './sim_pbr_wear.js?v=20261231o';
import {
  createStarshipSteelTextures,
  createHeatShieldTextures,
  createFalconBoosterTextures,
  createSoftParticleTexture,
  createCumulusTextures,
  createCoastalTerrainTextures,
  createConcreteApronTextures,
  createContactShadowTexture,
  createHorizonFadeAlphaMap,
} from './sim_textures.js?v=20261231o';

const DEG = Math.PI / 180;
const isNum = (x) => typeof x === 'number' && isFinite(x);
const clamp = (x, a, b) => (x < a ? a : x > b ? b : x);
const smooth = (a, b, x) => { const t = clamp((x - a) / (b - a), 0, 1); return t * t * (3 - 2 * t); };

// Visual scale in Earth-radius units for sim camera modes (chase, onboard, pad).
export const SIM_SCALE = {
  starship: { totalH: 0.0024, firstH: 0.001394, upperH: 0.001006, radius: 0.000095 },
  falcon:   { totalH: 0.0020, firstH: 0.00128, upperH: 0.00072, radius: 0.000058 },
  electron: { totalH: 0.00155, firstH: 0.00102, upperH: 0.00053, radius: 0.0000517 },
  newglenn: { totalH: 0.00235, firstH: 0.00148, upperH: 0.00087, radius: 0.000082 },
  sls:      { totalH: 0.00238, firstH: 0.00152, upperH: 0.00086, radius: 0.000084 },
  saturnv:  { totalH: 0.00255, firstH: 0.00105, upperH: 0.00150, radius: 0.000098 },
  shuttle:  { totalH: 0.001604, firstH: 0.001300, upperH: 0.001604, radius: 0.000120 },
};

// BH-98: public dimensional references the procedural geometry is checked against (metres). The height split and
// the length to diameter ratio of every family come from this table. See docs/VEHICLE_REFERENCES.md for sources.
// starship: V3 booster 72.3 m + ship 52.1 m = 124.4 m, 9 m diameter. The visual beam stays 9.4 percent wide on purpose:
// the ss15 Proof Mode camera cues were calibrated against that hull width.
// falcon: 70 m, 3.7 m, fairing 5.2 m. electron: 18 m, 1.2 m. newglenn: 98 m, 7 m, first stage 57.5 m, 7 m fairing.
export const VEHICLE_REFERENCE = {
  starship: { heightM: 124.4, diameterM: 9.0, firstM: 72.3, upperM: 52.1 },
  falcon: { heightM: 70.0, diameterM: 3.7, fairingDiameterM: 5.2 },
  electron: { heightM: 18.0, diameterM: 1.2 },
  newglenn: { heightM: 98.0, diameterM: 7.0, firstM: 57.5 },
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
      cumulus: createCumulusTextures(4),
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
    { rTop: radius * 0.70, rBot: radius * 0.38, len: length * 1.32, layer: 0.0 },
    { rTop: radius * 0.96, rBot: radius * 0.88, len: length * 1.88, layer: 0.5 },
    { rTop: radius * 1.12, rBot: radius * 2.15, len: length * 2.18, layer: 1.0 },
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
      // Pressure-driven expansion: starts as soon as ambient pressure falls, fully open by the upper atmosphere.
      const vac = smooth(7, 56, altKm);
      const sea = 1.0 - vac;
      const engFrac = clamp((isNum(engines) ? engines : 33) / 33, 0.12, 1.0);
      const engLen = (isNum(engines) && engines <= 13) ? 0.85 : 1.0;
      // Sea-level column stays long and high-energy; vacuum keeps a shorter bright core while the bell widens.
      const lenScale = (0.80 + 0.95 * thrust) * (1.22 * sea + 0.90 * vac) * engLen;
      const radScale = (0.84 + 0.10 * thrust) * (0.90 * sea + 1.38 * vac) * Math.sqrt(engFrac);
      const sLen = shape && isNum(shape.len) ? shape.len : 1;
      const sRad = shape && isNum(shape.rad) ? shape.rad : 1;
      const sOp = shape && isNum(shape.op) ? shape.op : 1;
      group.scale.set(radScale * sRad, lenScale * sLen, radScale * sRad);
      for (const item of uniformsList) {
        item.uniforms.uThrust.value = thrust;
        item.uniforms.uTime.value = wall;
        if (item.uniforms.uOpacity) item.uniforms.uOpacity.value = sOp;
        if (item.uniforms.uLand) item.uniforms.uLand.value = shape && isNum(shape.land) ? shape.land : 0;
        item.uniforms.uVacuum.value = vac;
        if (item.uniforms.uAltKm) item.uniforms.uAltKm.value = altKm;
      }
    },
  };
}

function makeVaporCone(radius, height) {
  const group = new THREE.Group();
  group.name = 'vaporCone';
  const mat = createVaporConeMaterial();
  // Hull-hugging Prandtl-Glauert collar: inner radius stays on the skin so the cone cannot float off the vehicle.
  const geo1 = new THREE.CylinderGeometry(radius * 1.03, radius * 2.05, height * 0.24, 36, 8, true);
  const cone1 = new THREE.Mesh(geo1, mat);
  cone1.frustumCulled = false;
  cone1.renderOrder = 4;
  group.add(cone1);

  // Secondary interstage condensation collar, still anchored to the hull
  const geo2 = new THREE.CylinderGeometry(radius * 1.02, radius * 1.62, height * 0.12, 32, 6, true);
  const cone2 = new THREE.Mesh(geo2, mat);
  cone2.position.y = -height * 0.16;
  cone2.frustumCulled = false;
  cone2.renderOrder = 4;
  group.add(cone2);

  group.visible = false;
  return {
    mesh: group,
    update(qKpa, wall, mach, altKm, camScale) {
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
      // BH-98: the ONBOARD camera sits inside the cone, so it is thinned there to a faint haze (no white-out)
      mat.uniforms.uIntensity.value = inten * (isNum(camScale) ? camScale : 1);
      mat.uniforms.uTime.value = wall;
      // Keep scale close to 1 so the collar stays glued to the hull instead of ballooning off the vehicle.
      const s = 0.99 + 0.06 * inten;
      group.scale.set(s, 0.98 + 0.05 * inten, s);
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
  const mat = createHotStageMaterial(false);
  const geo = new THREE.CylinderGeometry(radius * 1.08, radius * 1.10, radius * 1.22, 28, 1, true);
  const ring = new THREE.Mesh(geo, mat);
  ring.frustumCulled = false;
  ring.renderOrder = 5;
  grp.add(ring);
  const jetMat = createHotStageMaterial(true);
  const jetGeo = new THREE.ConeGeometry(radius * 0.11, radius * 0.78, 7, 1, true);
  jetGeo.rotateZ(-Math.PI * 0.5);
  jetGeo.translate(radius * 0.40, 0, 0);
  const jets = [];
  for (let i = 0; i < 16; i++) {
    const a = (i / 16) * Math.PI * 2;
    const j = new THREE.Mesh(jetGeo, jetMat);
    j.position.set(Math.cos(a) * radius * 0.99, 0, Math.sin(a) * radius * 0.99);
    j.rotation.y = -a;
    j.frustumCulled = false;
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
      const flk = 0.86 + 0.14 * Math.sin(wall * 52.0);
      mat.uniforms.uIntensity.value = inten * 0.92 * flk;
      mat.uniforms.uTime.value = wall;
      jetMat.uniforms.uIntensity.value = inten * 0.78 * flk;
      jetMat.uniforms.uTime.value = wall;
      const s = 1.0 + 0.08 * inten;
      ring.scale.set(s, 1.0 + 0.18 * inten, s);
      const jl = 0.55 + 0.55 * inten * flk;
      for (const j of jets) j.scale.set(jl, 0.90 + 0.22 * inten, 0.90 + 0.22 * inten);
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

// BH-98: one draw call ring stacks and strut sets (InstancedMesh) so the added detail costs almost nothing.
function instRings(parent, radius, y0, y1, n, tube, mat, seg = 40) {
  const im = new THREE.InstancedMesh(new THREE.TorusGeometry(radius, tube, 4, seg), mat, n);
  const m = new THREE.Matrix4();
  const q = new THREE.Quaternion().setFromEuler(new THREE.Euler(Math.PI * 0.5, 0, 0));
  const one = new THREE.Vector3(1, 1, 1);
  for (let i = 0; i < n; i++) {
    const y = n === 1 ? (y0 + y1) * 0.5 : y0 + (y1 - y0) * (i / (n - 1));
    m.compose(new THREE.Vector3(0, y, 0), q, one);
    im.setMatrixAt(i, m);
  }
  im.instanceMatrix.needsUpdate = true;
  im.frustumCulled = false;
  parent.add(im);
  return im;
}

// Thin struts between point pairs [[x,y,z],[x,y,z]] using one unit box scaled per instance.
function instStruts(parent, pairs, thick, mat) {
  const im = new THREE.InstancedMesh(new THREE.BoxGeometry(thick, 1, thick), mat, pairs.length);
  const m = new THREE.Matrix4();
  const a = new THREE.Vector3(), b = new THREE.Vector3(), d = new THREE.Vector3(), mid = new THREE.Vector3();
  const q = new THREE.Quaternion();
  const up = new THREE.Vector3(0, 1, 0);
  for (let i = 0; i < pairs.length; i++) {
    a.set(pairs[i][0][0], pairs[i][0][1], pairs[i][0][2]);
    b.set(pairs[i][1][0], pairs[i][1][1], pairs[i][1][2]);
    d.subVectors(b, a);
    const len = d.length();
    mid.addVectors(a, b).multiplyScalar(0.5);
    q.setFromUnitVectors(up, d.normalize());
    m.compose(mid, q, new THREE.Vector3(1, len, 1));
    im.setMatrixAt(i, m);
  }
  im.instanceMatrix.needsUpdate = true;
  im.frustumCulled = false;
  parent.add(im);
  return im;
}

// Radial boxes around the hull at the given angles (box local x is radial).
function instRadialBoxes(parent, geo, mat, radius, y, angles) {
  const im = new THREE.InstancedMesh(geo, mat, angles.length);
  const m = new THREE.Matrix4();
  const q = new THREE.Quaternion();
  const ax = new THREE.Vector3(0, 1, 0);
  const one = new THREE.Vector3(1, 1, 1);
  for (let i = 0; i < angles.length; i++) {
    q.setFromAxisAngle(ax, -angles[i]);
    m.compose(new THREE.Vector3(Math.cos(angles[i]) * radius, y, Math.sin(angles[i]) * radius), q, one);
    im.setMatrixAt(i, m);
  }
  im.instanceMatrix.needsUpdate = true;
  im.frustumCulled = false;
  parent.add(im);
  return im;
}

function lettersTexture(text, w, h, color) {
  const c = document.createElement('canvas');
  c.width = w; c.height = h;
  const ctx = c.getContext('2d');
  ctx.clearRect(0, 0, w, h);
  ctx.translate(w * 0.5, h * 0.5);
  ctx.rotate(-Math.PI * 0.5);
  ctx.fillStyle = color;
  ctx.font = '700 ' + Math.round(w * 0.62) + 'px Arial, Helvetica, sans-serif';
  ctx.textAlign = 'center';
  ctx.textBaseline = 'middle';
  ctx.fillText(text, 0, 0);
  const tex = new THREE.CanvasTexture(c);
  tex.anisotropy = 4;
  return tex;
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

  // BH-98: V3 barrel is 36 stacked rings of about 1.8 m, so 35 shallow seam rings in one draw call
  instRings(g, R * 1.003, H * 0.075 + bodyH * 0.01, bodyH * 0.995, 35, R * 0.0042, weldMat, 48);

  // Subtle cryogenic frost bands around LOX (lower) and CH4 (upper) tank barrels
  const frostLower = new THREE.Mesh(new THREE.CylinderGeometry(R * 1.006, R * 1.006, bodyH * 0.34, 32, 1, true), frostMat);
  frostLower.position.y = bodyH * 0.28;
  const frostUpper = new THREE.Mesh(new THREE.CylinderGeometry(R * 1.006, R * 1.006, bodyH * 0.24, 32, 1, true), frostMat);
  frostUpper.position.y = bodyH * 0.68;
  g.add(frostLower, frostUpper);

  // BH-98: V3 layout. Rudder grid fin on +Z (azimuth 0), catch fins on +X and -X, single external raceway on the
  // tower side (-Z), four chines on the LOX tank mirrored about the rudder to tower line.
  instRadialBoxes(g, new THREE.BoxGeometry(R * 0.20, bodyH * 0.47, R * 0.24), steelMat, R * 0.97, bodyH * 0.31,
    [Math.PI * 0.25, Math.PI * 0.75, Math.PI * 1.25, Math.PI * 1.75]);
  const raceway = new THREE.Mesh(new THREE.BoxGeometry(R * 0.09, bodyH * 0.52, R * 0.12), darkMetal);
  raceway.position.set(0, bodyH * 0.73, -R * 0.99);
  raceway.rotation.y = Math.PI * 0.5;
  g.add(raceway);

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

  // BH-98: open vented hot-stage truss (20 brackets, 20 ring points, 40 zig-zag struts), forward dome below it,
  // and a staging ring with vent slots on top. V3 has no separate solid interstage.
  const hsH = H * 0.095;
  const hsBaseY = bodyH;
  const hsDome = new THREE.Mesh(new THREE.SphereGeometry(R * 0.97, 28, 8, 0, Math.PI * 2, 0, Math.PI * 0.5), darkMetal);
  hsDome.scale.y = 0.30;
  hsDome.position.y = hsBaseY;
  g.add(hsDome);
  const hsLower = new THREE.Mesh(new THREE.CylinderGeometry(R * 1.012, R * 1.012, hsH * 0.10, 40), darkMetal);
  hsLower.position.y = hsBaseY + hsH * 0.05;
  const hsUpper = new THREE.Mesh(new THREE.CylinderGeometry(R * 1.015, R * 1.015, hsH * 0.26, 40), titaniumMat);
  hsUpper.position.y = hsBaseY + hsH * 0.87;
  g.add(hsLower, hsUpper);
  const pairs = [];
  const yB = hsBaseY + hsH * 0.10, yT = hsBaseY + hsH * 0.74, rr = R * 0.985;
  for (let k = 0; k < 20; k++) {
    const a0 = (k / 20) * Math.PI * 2, a1 = ((k + 0.5) / 20) * Math.PI * 2, a2 = ((k + 1) / 20) * Math.PI * 2;
    pairs.push([[Math.cos(a0) * rr, yB, Math.sin(a0) * rr], [Math.cos(a1) * rr, yT, Math.sin(a1) * rr]]);
    pairs.push([[Math.cos(a1) * rr, yT, Math.sin(a1) * rr], [Math.cos(a2) * rr, yB, Math.sin(a2) * rr]]);
  }
  instStruts(g, pairs, R * 0.05, titaniumMat);
  const slotAngles = [];
  for (let k = 0; k < 20; k++) slotAngles.push(((k + 0.5) / 20) * Math.PI * 2);
  instRadialBoxes(g, new THREE.BoxGeometry(R * 0.03, hsH * 0.15, R * 0.10), new THREE.MeshStandardMaterial({ color: 0x07090c, metalness: 0.3, roughness: 0.7 }),
    R * 1.016, hsBaseY + hsH * 0.87, slotAngles);

  // Aft skirt: 20 dark engine inlet housings
  const housingAngles = [];
  for (let k = 0; k < 20; k++) housingAngles.push((k / 20) * Math.PI * 2 + Math.PI / 20);
  instRadialBoxes(g, new THREE.BoxGeometry(R * 0.05, skirtH * 0.55, R * 0.12), darkMetal, R * 1.03, skirtH * 0.55, housingAngles);

  // V3: 3 grid fins about 1.5 times the old size, spaced 90, 90 and 180 degrees (T shape), mounted lower on the barrel.
  // The two side fins (+X, -X) are the catch fins with a heavier root pod.
  const finAngles = [Math.PI * 0.5, 0, Math.PI];
  finAngles.forEach((ang, idx) => {
    const fin = makeGridFin(R * 0.93, R * 0.81, R * 0.14, titaniumMat, darkMetal);
    const pivot = new THREE.Group();
    pivot.position.set(Math.cos(ang) * R * 1.0, bodyH * 0.86, Math.sin(ang) * R * 1.0);
    pivot.rotation.y = -ang;
    fin.position.x = R * 0.52;
    fin.rotation.x = Math.PI * 0.5;
    pivot.add(fin);
    if (idx > 0) {
      const pod = new THREE.Mesh(new THREE.BoxGeometry(R * 0.34, R * 0.26, R * 0.30), darkMetal);
      pod.position.set(R * 0.10, 0, 0);
      const pin = new THREE.Mesh(new THREE.CylinderGeometry(R * 0.04, R * 0.04, R * 0.36, 8), titaniumMat);
      pin.rotation.x = Math.PI * 0.5;
      pin.position.set(R * 0.10, R * 0.20, 0);
      pivot.add(pod, pin);
    }
    g.add(pivot);
  });

  enableShadows(g, true, true);

  // Volumetric methalox Raptor plume (blue-violet core, warm outer shear)
  const plume = makePlume(R * 1.18, H * 2.15, 0xfff0dc, 0xd874b8, true, throatMat, 33);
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

function buildStarshipUpper(dim, flightName) {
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

  const darkMetalU = new THREE.MeshStandardMaterial({ color: 0x262c36, metalness: 0.72, roughness: 0.42 });
  const cylH = H * 0.62;
  const noseH = H * 0.38;

  // BH-88: unified single-mesh Starship S42 hull (hex-staircase TPS + brushed stainless steel + S42 decal)
  const wantS43 = flightName === 'ss16';
  if (wantS43 && tex.wear && !tex.wear.starshipNoseHullS43) {
    tex.wear.starshipNoseHullS43 = createStarshipHullMaps({ THREE, withDecal: true, shipDecal: 'S43' });
    tex.wear.starshipHullS43 = createStarshipHullMaps({ THREE, withDecal: true, shipDecal: 'S43' });
  }
  const wHullU = tex.wear && (wantS43 && tex.wear.starshipHullS43 ? tex.wear.starshipHullS43 : tex.wear.starshipHull);
  const wNoseHullU = tex.wear && (wantS43 && tex.wear.starshipNoseHullS43 ? tex.wear.starshipNoseHullS43 : tex.wear.starshipNoseHull);
  const hullMat = wHullU ? new THREE.MeshStandardMaterial({
    color: 0xffffff,
    map: wHullU.albedo,
    normalMap: wHullU.normal,
    normalScale: new THREE.Vector2(0.45, 0.45),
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
    normalScale: new THREE.Vector2(0.45, 0.45),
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

  // BH-100: Align aft flaps exactly onto the TPS-to-stainless seams (u=0.62 and u=0.12)
  // so they sit cleanly on the heat-shield boundary in onboard and exterior views.
  const aftSeamThetas = [0.62 * Math.PI * 2, 0.12 * Math.PI * 2];
  aftSeamThetas.forEach((th, idx) => {
    const dx = Math.sin(th), dz = Math.cos(th);
    const pivot = new THREE.Group();
    pivot.rotation.y = Math.atan2(-dz, dx);
    const aftGroup = new THREE.Group();
    const aftSteel = makeStarshipFlap(H * 0.28, H * 0.15, R * 0.88, H * 0.075, R * 0.055, steelMat);
    const aftTps = makeStarshipFlap(H * 0.275, H * 0.145, R * 0.86, H * 0.075, R * 0.028, tileMat);
    aftTps.position.z = idx === 0 ? -R * 0.032 : R * 0.032;
    aftGroup.add(aftSteel, aftTps);
    aftGroup.position.set(R * 0.92, H * 0.02, 0);
    pivot.add(aftGroup);

    const aftHinge = new THREE.Mesh(new THREE.CylinderGeometry(R * 0.10, R * 0.12, H * 0.29, 12), tileMat);
    aftHinge.position.set(R * 0.96, H * 0.165, 0);
    pivot.add(aftHinge);
    g.add(pivot);
  });

  // BH-98: forward flaps about 140 degrees apart, shifted to the leeward (unshielded) side. In this hull texture the
  // tile band centre sits at u 0.37 and the leeward centre at u 0.87, so the flaps go at 70 degrees either side of it.
  const leewardTheta = 0.87 * Math.PI * 2;
  for (const off of [-1, 1]) {
    const th = leewardTheta + off * 70 * DEG;
    const dx = Math.sin(th), dz = Math.cos(th);
    const pivot = new THREE.Group();
    pivot.rotation.y = Math.atan2(-dz, dx);
    const fwdGroup = new THREE.Group();
    const fwdSteel = makeStarshipFlap(H * 0.18, H * 0.09, R * 0.64, H * 0.05, R * 0.05, steelMat);
    const fwdTps = makeStarshipFlap(H * 0.175, H * 0.085, R * 0.62, H * 0.05, R * 0.025, tileMat);
    fwdTps.position.z = -R * 0.028;
    fwdGroup.add(fwdSteel, fwdTps);
    fwdGroup.position.set(R * 0.64, cylH + noseH * 0.22, 0);
    fwdGroup.rotation.z = -0.26;
    if (off < 0) fwdGroup.scale.z = -1;
    pivot.add(fwdGroup);
    const fwdHinge = new THREE.Mesh(new THREE.CylinderGeometry(R * 0.08, R * 0.095, H * 0.19, 10), steelMat);
    fwdHinge.position.set(R * 0.68, cylH + noseH * 0.31, 0);
    fwdHinge.rotation.z = 0.22;
    const fwdActuator = new THREE.Mesh(new THREE.BoxGeometry(R * 0.16, H * 0.05, R * 0.14), darkMetalU);
    fwdActuator.position.set(R * 0.93, cylH + noseH * 0.20, 0);
    pivot.add(fwdHinge, fwdActuator);
    g.add(pivot);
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
  // BH-98: panel seam rings on the white barrel, a grey reuse soot band above the octaweb, a second thin conduit
  // beside the LOX raceway and a lower flange ring on the octaweb skirt.
  instRings(g, R * 1.003, H * 0.09, bodyH * 0.985, 13, R * 0.0055, new THREE.MeshStandardMaterial({ color: 0x9aa3ad, metalness: 0.5, roughness: 0.55 }), 40);
  const sootBand = new THREE.Mesh(new THREE.CylinderGeometry(R * 1.004, R * 1.004, bodyH * 0.14, 32, 1, true),
    new THREE.MeshStandardMaterial({ color: 0x77726c, metalness: 0.1, roughness: 0.9 }));
  sootBand.position.y = H * 0.068 + bodyH * 0.07;
  g.add(sootBand);
  const conduit = new THREE.Mesh(new THREE.BoxGeometry(R * 0.06, bodyH * 0.9, R * 0.06), blackMat);
  conduit.position.set(R * 0.97, bodyH * 0.5, R * 0.17);
  g.add(conduit);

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
    // BH-98: A-frame brace and a feet pad so the folded leg reads as a tapered black carbon leg
    const brace = new THREE.Mesh(new THREE.CylinderGeometry(R * 0.03, R * 0.03, legH * 0.62, 6), strutMat);
    brace.position.set(R * 1.0, legH * 0.42, R * 0.10);
    brace.rotation.z = 0.10;
    legGroup.add(brace);
    const foot = new THREE.Mesh(new THREE.BoxGeometry(R * 0.20, R * 0.10, R * 0.20), titaniumMat);
    foot.position.set(R * 1.08, legH * 0.02 + R * 0.12, 0);
    legGroup.add(foot);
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

  // BH-98: stage 2 panel rings, fairing separation ring and a dark nose cap
  instRings(g, R * 1.003, H * 0.04, s2H * 0.96, 3, R * 0.006, seamMat, 32);
  const fairRing = new THREE.Mesh(new THREE.TorusGeometry(fR * 1.002, fR * 0.006, 4, 40), seamMat);
  fairRing.rotation.x = Math.PI * 0.5;
  fairRing.position.y = s2H + fairBaseH + fairCylH;
  g.add(fairRing);
  const fairCap = new THREE.Mesh(new THREE.SphereGeometry(fR * 0.11, 12, 8), new THREE.MeshStandardMaterial({ color: 0x2b2f36, metalness: 0.3, roughness: 0.5 }));
  fairCap.position.y = s2H + fairBaseH + fairCylH + fairNoseH * 0.985;
  g.add(fairCap);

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

// BH-98: dedicated Electron geometry. 1.2 m carbon composite body (matte black), Rutherford octaweb skirt with 9 small
// nozzles, silver stage separation ring, white Rocket Lab band markings and vertical lettering.
function buildElectronFirst(dim) {
  const g = new THREE.Group();
  const R = dim.radius, H = dim.firstH;
  const carbon = new THREE.MeshStandardMaterial({ color: 0x15181d, metalness: 0.34, roughness: 0.46, envMapIntensity: 1.2 });
  const whiteMat = new THREE.MeshStandardMaterial({ color: 0xe9edf0, metalness: 0.1, roughness: 0.5 });
  const silver = new THREE.MeshStandardMaterial({ color: 0xa4acb6, metalness: 0.85, roughness: 0.3 });
  const darkMetal = new THREE.MeshStandardMaterial({ color: 0x20252c, metalness: 0.7, roughness: 0.4 });
  const bellMat = new THREE.MeshStandardMaterial({ color: 0x353a42, metalness: 0.86, roughness: 0.3, side: THREE.DoubleSide });
  const throatMat = new THREE.MeshStandardMaterial({ color: 0x22160c, emissive: new THREE.Color(0xffb454), emissiveIntensity: 0.0, roughness: 0.4, metalness: 0.2 });

  const bodyH = H * 0.955;
  const body = new THREE.Mesh(new THREE.CylinderGeometry(R, R, bodyH, 36), carbon);
  body.position.y = bodyH * 0.5;
  g.add(body);
  instRings(g, R * 1.004, H * 0.10, bodyH * 0.97, 5, R * 0.01, darkMetal, 36);

  const skirtH = H * 0.05;
  const skirt = new THREE.Mesh(new THREE.CylinderGeometry(R * 1.01, R * 1.07, skirtH, 24), darkMetal);
  skirt.position.y = skirtH * 0.5;
  g.add(skirt);
  const bellLen = R * 0.52;
  const centerBell = makeEngineBell(R * 0.10, R * 0.21, bellLen, bellMat, throatMat);
  centerBell.position.set(0, H * 0.008, 0);
  g.add(centerBell);
  for (let i = 0; i < 8; i++) {
    const a = (i / 8) * Math.PI * 2;
    const bell = makeEngineBell(R * 0.09, R * 0.19, bellLen, bellMat, throatMat);
    bell.position.set(Math.cos(a) * R * 0.64, H * 0.010, Math.sin(a) * R * 0.64);
    g.add(bell);
  }

  // White Rocket Lab markings: two bands and vertical lettering on opposite sides
  for (const f of [0.90, 0.18]) {
    const band = new THREE.Mesh(new THREE.CylinderGeometry(R * 1.006, R * 1.006, H * 0.028, 36, 1, true), whiteMat);
    band.position.y = bodyH * f;
    g.add(band);
  }
  const letterTex = lettersTexture('ROCKET LAB', 128, 640, '#f4f6f8');
  const letterMat = new THREE.MeshBasicMaterial({ map: letterTex, transparent: true, depthWrite: false, toneMapped: false });
  for (const th0 of [Math.PI * 0.5 - 0.2, Math.PI * 1.5 - 0.2]) {
    const letters = new THREE.Mesh(new THREE.CylinderGeometry(R * 1.007, R * 1.007, bodyH * 0.5, 16, 1, true, th0, 0.4), letterMat);
    letters.position.y = bodyH * 0.55;
    letters.userData.noShadow = true;
    letters.renderOrder = 3;
    g.add(letters);
  }

  // Silver stage separation ring on top
  const sepRing = new THREE.Mesh(new THREE.CylinderGeometry(R * 1.012, R * 1.012, H * 0.045, 36), silver);
  sepRing.position.y = bodyH + H * 0.0225;
  g.add(sepRing);

  enableShadows(g, true, true);
  const plume = makePlume(R * 1.08, H * 1.85, 0xfff0cc, 0xff8224, false, throatMat);
  plume.group.position.y = -bellLen * 0.55;
  g.add(plume.group);
  const rcs = makeRcsSystem(R, H, false);
  g.add(rcs.group);
  const reentry = makeReentryPlasma(R, H, false);
  g.add(reentry.group);
  return { group: g, plume, nozzleMat: throatMat, rcs, reentry, height: H, isMethalox: false };
}

function buildElectronUpper(dim) {
  const g = new THREE.Group();
  const R = dim.radius, H = dim.upperH;
  const carbon = new THREE.MeshStandardMaterial({ color: 0x15181d, metalness: 0.34, roughness: 0.46, envMapIntensity: 1.2 });
  const whiteMat = new THREE.MeshStandardMaterial({ color: 0xe9edf0, metalness: 0.1, roughness: 0.5 });
  const silver = new THREE.MeshStandardMaterial({ color: 0xa4acb6, metalness: 0.85, roughness: 0.3 });
  const nozzleMat = new THREE.MeshStandardMaterial({ color: 0x3b3532, metalness: 0.8, roughness: 0.38, side: THREE.DoubleSide });
  const throatMat = new THREE.MeshStandardMaterial({ color: 0x2a140c, emissive: new THREE.Color(0xff9244), emissiveIntensity: 0.0, roughness: 0.4, metalness: 0.2 });

  const s2H = H * 0.46;
  const s2 = new THREE.Mesh(new THREE.CylinderGeometry(R, R, s2H, 32), carbon);
  s2.position.y = s2H * 0.5;
  g.add(s2);
  // Rutherford vacuum bell
  const mvacLen = R * 0.95;
  const mvac = makeEngineBell(R * 0.20, R * 0.52, mvacLen, nozzleMat, throatMat);
  g.add(mvac);
  // Kick stage ring and carbon fairing (same 1.2 m diameter) with ogive nose
  const kick = new THREE.Mesh(new THREE.CylinderGeometry(R * 0.98, R * 1.0, H * 0.05, 32), silver);
  kick.position.y = s2H + H * 0.025;
  g.add(kick);
  const fairCylH = H * 0.30, fairNoseH = H * 0.19;
  const fairBase = s2H + H * 0.05;
  const fairCyl = new THREE.Mesh(new THREE.CylinderGeometry(R, R, fairCylH, 32), carbon);
  fairCyl.position.y = fairBase + fairCylH * 0.5;
  g.add(fairCyl);
  const pts = [];
  for (let i = 0; i <= 14; i++) {
    const f = i / 14;
    pts.push(new THREE.Vector2(Math.max(0.000001, R * Math.pow(Math.cos(f * Math.PI * 0.5), 0.62)), f * fairNoseH));
  }
  const fairNose = new THREE.Mesh(new THREE.LatheGeometry(pts, 32), carbon);
  fairNose.position.y = fairBase + fairCylH;
  g.add(fairNose);
  const band = new THREE.Mesh(new THREE.CylinderGeometry(R * 1.006, R * 1.006, H * 0.03, 32, 1, true), whiteMat);
  band.position.y = s2H * 0.55;
  g.add(band);
  const fairRing = new THREE.Mesh(new THREE.TorusGeometry(R * 1.004, R * 0.01, 4, 32), silver);
  fairRing.rotation.x = Math.PI * 0.5;
  fairRing.position.y = fairBase + fairCylH * 0.04;
  g.add(fairRing);

  enableShadows(g, true, true);
  const plume = makePlume(R * 0.92, H * 2.3, 0xffeed0, 0xff6e28, false, throatMat);
  plume.group.position.y = -mvacLen * 0.65;
  g.add(plume.group);
  const rcs = makeRcsSystem(R, H, true);
  g.add(rcs.group);
  const reentry = makeReentryPlasma(R, H, false);
  g.add(reentry.group);
  return { group: g, plume, nozzleMat: throatMat, rcs, reentry, height: H, isMethalox: false };
}

// BH-98: dedicated New Glenn geometry. 7 m blue first stage with a white interstage band, four actuated aft fins,
// two wing-like strakes, six folded landing legs on the aft module and 7 BE-4 bells; white 7 m fairing upper stack.
function buildNewGlennFirst(dim) {
  const g = new THREE.Group();
  const R = dim.radius, H = dim.firstH;
  const blue = new THREE.MeshStandardMaterial({ color: 0x1b3f86, metalness: 0.22, roughness: 0.42, envMapIntensity: 1.2 });
  const deepBlue = new THREE.MeshStandardMaterial({ color: 0x0f2350, metalness: 0.3, roughness: 0.45 });
  const whiteMat = new THREE.MeshStandardMaterial({ color: 0xe6eaee, metalness: 0.1, roughness: 0.48 });
  const darkMetal = new THREE.MeshStandardMaterial({ color: 0x1b2028, metalness: 0.7, roughness: 0.42 });
  const silver = new THREE.MeshStandardMaterial({ color: 0xa8b0ba, metalness: 0.85, roughness: 0.3 });
  const bellMat = new THREE.MeshStandardMaterial({ color: 0x353b44, metalness: 0.85, roughness: 0.32, side: THREE.DoubleSide });
  const throatMat = new THREE.MeshStandardMaterial({ color: 0x22160c, emissive: new THREE.Color(0xffb454), emissiveIntensity: 0.0, roughness: 0.4, metalness: 0.2 });

  const bodyH = H * 0.92;
  const body = new THREE.Mesh(new THREE.CylinderGeometry(R, R, bodyH, 40), blue);
  body.position.y = bodyH * 0.5;
  g.add(body);
  instRings(g, R * 1.003, H * 0.16, bodyH * 0.985, 14, R * 0.0045, deepBlue, 48);
  // White interstage and a white band low on the barrel
  const inter = new THREE.Mesh(new THREE.CylinderGeometry(R * 1.01, R * 1.01, H * 0.08, 40), whiteMat);
  inter.position.y = bodyH + H * 0.04;
  g.add(inter);
  const sepRing = new THREE.Mesh(new THREE.TorusGeometry(R * 1.012, R * 0.012, 5, 48), silver);
  sepRing.rotation.x = Math.PI * 0.5;
  sepRing.position.y = bodyH;
  g.add(sepRing);
  const lowBand = new THREE.Mesh(new THREE.CylinderGeometry(R * 1.006, R * 1.006, H * 0.03, 40, 1, true), whiteMat);
  lowBand.position.y = H * 0.44;
  g.add(lowBand);

  // Aft module with 6 folded landing legs and 7 BE-4 bells
  const aftH = H * 0.14;
  const aft = new THREE.Mesh(new THREE.CylinderGeometry(R * 1.02, R * 1.08, aftH, 40), darkMetal);
  aft.position.y = aftH * 0.5;
  g.add(aft);
  const legGeo = new THREE.BoxGeometry(R * 0.10, aftH * 1.55, R * 0.20);
  const legAngles = [];
  for (let i = 0; i < 6; i++) legAngles.push((i / 6) * Math.PI * 2 + Math.PI / 6);
  instRadialBoxes(g, legGeo, darkMetal, R * 1.10, aftH * 0.85, legAngles);
  const bellLen = R * 0.34;
  const centerBell = makeEngineBell(R * 0.12, R * 0.24, bellLen, bellMat, throatMat);
  centerBell.position.set(0, H * 0.008, 0);
  g.add(centerBell);
  for (let i = 0; i < 6; i++) {
    const a = (i / 6) * Math.PI * 2;
    const bell = makeEngineBell(R * 0.12, R * 0.24, bellLen, bellMat, throatMat);
    bell.position.set(Math.cos(a) * R * 0.60, H * 0.010, Math.sin(a) * R * 0.60);
    g.add(bell);
  }

  // Four aft aerodynamic fins at 45 degrees and two wing-like strakes on +X and -X near the top of the barrel
  const finGeo = new THREE.BoxGeometry(R * 0.78, H * 0.085, R * 0.07);
  instRadialBoxes(g, finGeo, whiteMat, R * 1.30, H * 0.20, [Math.PI * 0.25, Math.PI * 0.75, Math.PI * 1.25, Math.PI * 1.75]);
  const strakeGeo = new THREE.BoxGeometry(R * 0.42, H * 0.20, R * 0.06);
  instRadialBoxes(g, strakeGeo, whiteMat, R * 1.14, H * 0.70, [0, Math.PI]);

  enableShadows(g, true, true);
  const plume = makePlume(R * 1.08, H * 1.85, 0xfff0cc, 0xff8224, false, throatMat);
  plume.group.position.y = -bellLen * 0.55;
  g.add(plume.group);
  const rcs = makeRcsSystem(R, H, false);
  g.add(rcs.group);
  const reentry = makeReentryPlasma(R, H, false);
  g.add(reentry.group);
  return { group: g, plume, nozzleMat: throatMat, rcs, reentry, height: H, isMethalox: true };
}

function buildNewGlennUpper(dim) {
  const g = new THREE.Group();
  const R = dim.radius, H = dim.upperH;
  const whiteMat = new THREE.MeshStandardMaterial({ color: 0xe6eaee, metalness: 0.1, roughness: 0.45 });
  const blue = new THREE.MeshStandardMaterial({ color: 0x1b3f86, metalness: 0.22, roughness: 0.42 });
  const seamMat = new THREE.MeshStandardMaterial({ color: 0x6c7582, metalness: 0.35, roughness: 0.6 });
  const nozzleMat = new THREE.MeshStandardMaterial({ color: 0x3b3532, metalness: 0.8, roughness: 0.38, side: THREE.DoubleSide });
  const throatMat = new THREE.MeshStandardMaterial({ color: 0x2a140c, emissive: new THREE.Color(0xff9244), emissiveIntensity: 0.0, roughness: 0.4, metalness: 0.2 });

  const s2H = H * 0.36;
  const s2 = new THREE.Mesh(new THREE.CylinderGeometry(R * 0.98, R * 0.98, s2H, 40), whiteMat);
  s2.position.y = s2H * 0.5;
  g.add(s2);
  const mvacLen = R * 0.50;
  const mvac = makeEngineBell(R * 0.14, R * 0.40, mvacLen, nozzleMat, throatMat);
  g.add(mvac);
  // 7 m fairing: same diameter as the booster, white cylinder with a blue band and an ogive nose
  const fairCylH = H * 0.40, fairNoseH = H * 0.24;
  const fairCyl = new THREE.Mesh(new THREE.CylinderGeometry(R, R, fairCylH, 40), whiteMat);
  fairCyl.position.y = s2H + fairCylH * 0.5;
  g.add(fairCyl);
  const pts = [];
  for (let i = 0; i <= 16; i++) {
    const f = i / 16;
    pts.push(new THREE.Vector2(Math.max(0.000001, R * Math.pow(Math.cos(f * Math.PI * 0.5), 0.70)), f * fairNoseH));
  }
  const fairNose = new THREE.Mesh(new THREE.LatheGeometry(pts, 40), whiteMat);
  fairNose.position.y = s2H + fairCylH;
  g.add(fairNose);
  const blueBand = new THREE.Mesh(new THREE.CylinderGeometry(R * 1.006, R * 1.006, H * 0.05, 40, 1, true), blue);
  blueBand.position.y = s2H + fairCylH * 0.30;
  g.add(blueBand);
  const fairRing = new THREE.Mesh(new THREE.TorusGeometry(R * 1.004, R * 0.008, 4, 48), seamMat);
  fairRing.rotation.x = Math.PI * 0.5;
  fairRing.position.y = s2H + fairCylH * 0.02;
  g.add(fairRing);
  for (const sx of [-1, 1]) {
    const seam = new THREE.Mesh(new THREE.BoxGeometry(R * 0.02, fairCylH * 1.0, R * 0.02), seamMat);
    seam.position.set(sx * R * 1.004, s2H + fairCylH * 0.5, 0);
    g.add(seam);
  }

  enableShadows(g, true, true);
  const plume = makePlume(R * 0.92, H * 2.3, 0xffeed0, 0xff6e28, false, throatMat);
  plume.group.position.y = -mvacLen * 0.65;
  g.add(plume.group);
  const rcs = makeRcsSystem(R, H, true);
  g.add(rcs.group);
  const reentry = makeReentryPlasma(R, H, false);
  g.add(reentry.group);
  return { group: g, plume, nozzleMat: throatMat, rcs, reentry, height: H, isMethalox: true };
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
    if (family === 'saturn1' || family === 'saturnib' || family === 'saturnv') {
      // BH-175: open steel launch pedestal (the Milkstool at LC-39 A/B for Saturn IB).
      // The Saturn base rests on this deck before liftoff.
      const stool = new THREE.Group();
      stool.name = family === 'saturnib' ? 'saturnMilkstool' : 'saturnLaunchPedestal';
      const top = padBaseY + H * 0.0845;
      const deckH = H * 0.015;
      const under = top - deckH;
      const red = new THREE.MeshStandardMaterial({ color: 0x8e5b45, metalness: 0.35, roughness: 0.72 });
      const frame = new THREE.MeshStandardMaterial({ color: 0x777b7c, metalness: 0.45, roughness: 0.62 });
      const half = family === 'saturnv' ? R * 2.15 : R * 1.85;
      const beam = R * 0.34;
      const box = (w, h, d, x, y, z, mat) => {
        const m = new THREE.Mesh(new THREE.BoxGeometry(w, h, d), mat);
        m.position.set(x, y, z);
        stool.add(m);
        return m;
      };
      // Open central exhaust hole framed by four deck plates.
      const inner = R * 1.10;
      const outer = half + beam * 0.65;
      const plate = outer - inner;
      const mid = (outer + inner) * 0.5;
      for (const k of [-1, 1]) {
        box(plate, deckH, outer * 2, k * mid, top - deckH * 0.5, 0, frame);
        box(inner * 2, deckH, plate, 0, top - deckH * 0.5, k * mid, frame);
      }
      const corners = [[-1, -1], [1, -1], [1, 1], [-1, 1]];
      const v = (x, y, z) => new THREE.Vector3(x, y, z);
      for (let i = 0; i < 4; i++) {
        const [x, z] = corners[i], [x2, z2] = corners[(i + 1) % 4];
        stool.add(makeStrutBetween(v(x * half * 1.12, padBaseY, z * half * 1.12), v(x * half, under, z * half), beam, red));
        box(R * 0.85, H * 0.006, R * 0.85, x * half * 1.12, padBaseY + H * 0.003, z * half * 1.12, concreteDark);
        const lo = padBaseY + H * 0.006;
        stool.add(makeStrutBetween(v(x * half * 1.10, lo, z * half * 1.10), v(x2 * half, under, z2 * half), R * 0.13, red));
        stool.add(makeStrutBetween(v(x2 * half * 1.10, lo, z2 * half * 1.10), v(x * half, under, z * half), R * 0.13, red));
      }
      enableShadows(stool, true, true);
      g.add(stool);
    } else {
    const mount = new THREE.Mesh(new THREE.CylinderGeometry(R * 2.3, R * 2.9, H * 0.085, 12), concreteDark);
    mount.position.y = padBaseY + H * 0.042;
    mount.castShadow = true;
    mount.receiveShadow = true;
    g.add(mount);
    }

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
  const cum = getTextures().cumulus;
  const R = dim.radius;
  const H = dim.totalH;

  // 24 directional flame-trench exhaust jets + 32 rolling pad-perimeter deluge billows (NormalBlending)
  const N_TRENCH = 28;
  const N_PERIM = 56;
  const N_DUST = 24;
  const puffs = [];

  for (let i = 0; i < N_TRENCH; i++) {
    const mat = new THREE.SpriteMaterial({
      map: cum[(i + 0) % cum.length],
      color: 0xdbe2ea,
      transparent: true,
      opacity: 0,
      depthWrite: false,
      blending: THREE.NormalBlending,
    });
    const sp = new THREE.Sprite(mat);
    sp.renderOrder = 3;
    group.add(sp);
    mat.rotation = ((i * 2.399) % 6.283);
    const side = i % 2 === 0 ? 1 : -1;
    const spread = ((i % 7) - 3) * 0.14;
    const speed = 1.05 + (i % 4) * 0.34;
    const phase = (i * 0.083) % 1;
    const curl = 0.25 + (i % 5) * 0.18;
    puffs.push({ kind: 'trench', sp, mat, side, spread, speed, phase, curl });
  }

  for (let i = 0; i < N_PERIM; i++) {
    const mat = new THREE.SpriteMaterial({
      map: cum[(i + 1) % cum.length],
      color: 0xd8dfe8,
      transparent: true,
      opacity: 0,
      depthWrite: false,
      blending: THREE.NormalBlending,
    });
    const sp = new THREE.Sprite(mat);
    sp.renderOrder = 3;
    group.add(sp);
    mat.rotation = ((i * 1.713) % 6.283);
    const a = (i / N_PERIM) * Math.PI * 2 + (i % 3) * 0.29;
    const speed = 0.58 + (i % 5) * 0.26;
    const phase = (i * 0.113) % 1;
    const rise = 0.22 + (i % 4) * 0.24;
    puffs.push({ kind: 'perim', sp, mat, a, speed, phase, rise });
  }

  // BH-89: low-lying warm Starbase sand/dust ring kicked up at ignition (T-3 through liftoff)
  for (let i = 0; i < N_DUST; i++) {
    const mat = new THREE.SpriteMaterial({
      map: cum[(i + 2) % cum.length],
      color: 0xc8b294,
      transparent: true,
      opacity: 0,
      depthWrite: false,
      blending: THREE.NormalBlending,
    });
    const sp = new THREE.Sprite(mat);
    sp.renderOrder = 3;
    group.add(sp);
    mat.rotation = ((i * 0.917) % 6.283);
    const a = (i / N_DUST) * Math.PI * 2 + (i % 5) * 0.19;
    const speed = 0.72 + (i % 4) * 0.28;
    const phase = (i * 0.097) % 1;
    const rise = 0.10 + (i % 3) * 0.09;
    puffs.push({ kind: 'dust', sp, mat, a, speed, phase, rise });
  }

  // BH-94: tall rising sunlit liftoff smoke column that climbs and drifts downwind after ignition (T-2 to T+26)
  const N_COL = 52;
  const COL_LIFE = 12.5;
  for (let i = 0; i < N_COL; i++) {
    const mat = new THREE.SpriteMaterial({
      map: cum[(i * 3 + 1) % cum.length],
      color: 0xfff4e4,
      transparent: true,
      opacity: 0,
      depthWrite: false,
      blending: THREE.NormalBlending,
    });
    mat.rotation = ((i * 2.173) % 6.283);
    const sp = new THREE.Sprite(mat);
    sp.renderOrder = 3.1;
    group.add(sp);
    const j1 = (((i * 37) % 17) / 17) - 0.5;
    const j2 = (((i * 53) % 13) / 13) - 0.5;
    puffs.push({ kind: 'column', sp, mat, tb: -2.2 + (i / N_COL) * 14.4, life: COL_LIFE * (0.86 + 0.28 * ((i * 11) % 7) / 7), j1, j2, sz: 0.82 + 0.5 * (((i * 29) % 11) / 11) });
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
      const show = t >= -6.5 && t <= 26.0;
      group.visible = show;
      if (!show) return;
      const dt = Math.max(0, t + 3.2) + 1.2 * smooth(-6.5, -3.2, t) * (1 - smooth(-3.2, -3.0, t));
      const env = (0.16 * smooth(-6.5, -4.0, t) + 0.84 * smooth(-3.2, -0.5, t)) * (1 - smooth(12.0, 25.0, t));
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

      const wide = 0.50 + 0.36 * smooth(-5.5, -0.5, t);
      // T-05: keep launch cloud low and translucent during the first 10 s so the vehicle outline stays clearly visible on desktop and phone
      const earlyClear = smooth(-1.5, 0.4, t) * (1 - smooth(10.0, 18.0, t));
      const steamThin = 0.36 - 0.23 * earlyClear;
      for (let i = 0; i < puffs.length; i++) {
        const p = puffs[i];
        if (p.kind === 'column') {
          const age = (t - p.tb) / p.life;
          if (age <= 0 || age >= 1) { p.mat.opacity = 0; p.sp.visible = false; continue; }
          p.sp.visible = true;
          const rise = Math.pow(age, 0.72);
          const swirl = Math.sin(p.tb * 1.7 + age * 4.6);
          // Push smoke column downwind and behind the pad so it frames the vehicle rather than occluding it
          const lateral = R * (7.5 + 3.0 * rise) + H * (0.48 * rise) + R * (p.j1 * 5.0 * (0.4 + age) + swirl * 1.8 * age);
          const depth = -R * 6.0 + H * (-1.15 * rise) + R * (p.j2 * 5.0 * (0.4 + age));
          p.sp.position.set(lateral, H * (0.04 + 1.10 * rise), depth);
          const sc = R * (4.2 + 8.5 * Math.sqrt(age)) * p.sz;
          p.sp.scale.set(sc * 1.1, sc * 0.92, 1);
          p.sp.position.y = Math.max(p.sp.position.y, sc * 0.22);
          const warm = Math.pow(1 - age, 2.2) * 0.85;
          const k = (0.74 + 0.52 * dayMul) * (1 - 0.12 * age);
          p.mat.color.setRGB(k * (1.0 + 0.12 * warm), k * (0.96 - 0.10 * warm), k * (0.90 - 0.30 * warm));
          p.mat.opacity = smooth(-1.6, 0.6, t) * smooth(0.0, 0.10, age) * (1 - smooth(0.45, 1.0, age)) * (0.18 + 0.22 * (1 - earlyClear)) * (1 - smooth(11.0, 19.0, t));
          continue;
        }
        if (p.kind === 'trench') {
          const age = (dt * 0.28 * p.speed + p.phase) % 1.0;
          const dist = wide * R * (3.2 + age * 22.0 * p.speed);
          const lat = R * p.spread * (1.8 + age * 8.0);
          const y = H * (0.015 + Math.pow(age, 1.45) * 0.22 * p.curl);
          p.sp.position.set(lat, y, p.side * dist);
          const sc = R * (3.8 + age * 9.5);
          p.sp.scale.set(sc * 1.28, sc * 0.96, 1);
          p.sp.position.y = Math.max(p.sp.position.y, sc * 0.30);

          const warm = Math.pow(1 - age, 1.35) * engineNear;
          p.mat.color.setRGB(
            (1.12 * dayMul) + (1.0 - 1.12 * dayMul) * warm,
            (1.07 * dayMul) + (0.64 - 1.07 * dayMul) * warm,
            (0.97 * dayMul) + (0.28 - 0.97 * dayMul) * warm
          );
          p.mat.opacity = env * Math.sin(age * Math.PI) * (0.62 - 0.18 * age) * steamThin;
        } else if (p.kind === 'dust') {
          const age = (dt * 0.24 * p.speed + p.phase) % 1.0;
          const rad = wide * R * (3.2 + age * 18.0 * p.speed);
          const y = H * (0.012 + Math.pow(age, 1.3) * 0.16 * p.rise);
          p.sp.position.set(Math.cos(p.a) * rad, y, Math.sin(p.a) * rad);
          const sc = R * (5.8 + age * 14.0);
          p.sp.scale.set(sc * 1.38, sc * 0.72, 1);
          p.sp.position.y = Math.max(p.sp.position.y, sc * 0.16);

          const warm = Math.pow(1 - age, 1.5) * engineNear * 0.72;
          p.mat.color.setRGB(
            (0.76 * dayMul) + (0.98 - 0.76 * dayMul) * warm,
            (0.68 * dayMul) + (0.58 - 0.68 * dayMul) * warm,
            (0.56 * dayMul) + (0.26 - 0.56 * dayMul) * warm
          );
          p.mat.opacity = env * Math.sin(age * Math.PI) * 0.52 * steamThin;
        } else {
          const age = (dt * 0.19 * p.speed + p.phase) % 1.0;
          const rad = wide * R * (3.0 + age * 15.5 * p.speed);
          const y = H * (0.025 + Math.pow(age, 1.45) * 0.38 * p.rise);
          p.sp.position.set(Math.cos(p.a) * rad, y, Math.sin(p.a) * rad);
          const sc = R * (5.4 + age * 12.0);
          p.sp.scale.set(sc * 1.22, sc * 0.94, 1);
          p.sp.position.y = Math.max(p.sp.position.y, sc * 0.30);

          const warm = Math.pow(1 - age, 1.4) * engineNear * 0.85;
          p.mat.color.setRGB(
            (1.12 * dayMul) + (1.0 - 1.12 * dayMul) * warm,
            (1.07 * dayMul) + (0.62 - 1.07 * dayMul) * warm,
            (0.97 * dayMul) + (0.26 - 0.97 * dayMul) * warm
          );
          p.mat.opacity = env * Math.sin(age * Math.PI) * 0.62 * steamThin;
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
  else if (secoT != null && Math.abs(t - secoT) <= 5.0 && (v.role === 'upper' || (v.id === 'rocket' && F.vehicles && F.vehicles.length === 1))) phase = 'SECO';
  else if (secoT != null && t > secoT + 5 && (v.role === 'upper' || (v.id === 'rocket' && F.vehicles && F.vehicles.length === 1))) phase = 'COAST TO APOGEE';
  else if (v.id === 'rocket' && F.vehicles && F.vehicles.length === 1 && ((stagT != null && t > stagT + 0.5) || (mecoT != null && t > mecoT + 3.5))) {
    phase = thrust > 0.05 ? 'STAGE 2 BURN' : 'SECOND STAGE COAST';
  } else if (v.role === 'first' && mecoT != null && t > mecoT + 3.5) {
    if (thrust > 0.15) phase = (isNum(altC) && altC < 15) ? 'LANDING BURN' : 'BOOSTBACK / ENTRY';
    else phase = 'BALLISTIC COAST';
  } else if (v.role === 'upper' && thrust > 0.15) {
    phase = F.family === 'starship' ? 'SHIP ASCENT' : (F.family === 'sls' ? 'ICPS / ORION COAST' : (F.family === 'saturnv' ? 'S-II / S-IVB BURN' : 'STAGE 2 BURN'));
  } else if (thrust > 0.15) {
    phase = isNum(q) && q > 20 ? 'ASCENT (HIGH Q)' : 'ASCENT';
  }

  if (v.role === 'first' && !(v.id === 'rocket' && F.vehicles && F.vehicles.length === 1) && mecoT != null && t > mecoT + 3.5 && thrust > 0.05 && phase === 'COAST') {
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

  // Systems tunnels (fore/aft orange raceways, perpendicular to lateral SRB plane)
  for (const s of [-1, 1]) {
    const tunnel = new THREE.Mesh(new THREE.BoxGeometry(R * 0.14, coreH * 0.92, R * 0.14), intertankMat);
    tunnel.position.set(s * R * 1.02, H * 0.51, 0);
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

  // Twin 5-segment Solid Rocket Boosters (SRBs) mounted laterally on local Z so both flank the orange core in chase/pad views
  const srbR = R * 0.46;
  const srbH = H * 0.85;
  const srbZ = R * 1.56;
  const srbThroatMat = new THREE.MeshStandardMaterial({
    color: 0x221a12,
    emissive: new THREE.Color(0x000000),
    emissiveIntensity: 1.0,
    roughness: 0.5,
  });
  const srbs = [];
  for (const side of [-1, 1]) {
    const sg = new THREE.Group();
    sg.position.set(0, 0, side * srbZ);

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
    const strut = new THREE.Mesh(new THREE.BoxGeometry(R * 0.22, R * 0.22, R * 0.48), darkBandMat);
    strut.position.set(0, srbH * 0.76, -side * srbR * 1.05);
    sg.add(strut);

    // Bright aluminized solid-rocket plume
    const srbPlume = makePlume(srbR * 1.35, H * 2.15, 0xfff8dc, 0xff9828, false, srbThroatMat);
    srbPlume.group.position.y = -srbR * 0.85;
    sg.add(srbPlume.group);

    enableShadows(sg, true, true);
    g.add(sg);
    srbs.push({ side, group: sg, plume: srbPlume, baseZ: side * srbZ });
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
        s.group.position.set(0, 0, s.baseZ);
        s.group.rotation.set(0, 0, 0);
        const srbFire = (t >= -0.2 && thrust > 0.05) ? Math.min(1.0, thrust * 1.15) : 0;
        s.plume.update(srbFire, altKm, wall);
      } else if (dt < 26) {
        s.group.visible = true;
        const p = dt / 26;
        const spread = R * (1.8 * dt + 0.14 * dt * dt);
        const drop = H * (0.04 * dt + 0.018 * dt * dt);
        s.group.position.set(0, -Math.min(drop, H * 12), s.baseZ + s.side * Math.min(spread, R * 38));
        s.group.rotation.set(s.side * Math.min(1.1, 0.055 * dt), 0, 0);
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

// BH-175 MODEL FIXES
// Apollo launch escape tower: four titanium legs attached to the command module shoulders,
// with horizontal and diagonal bracing up to the skirt below the escape motor.
// Reference: NASA Apollo 15 CSM handbook, Launch Escape Subsystem, p. 137.
function buildApolloLesTruss(top, cmH, smR, cmTopR, motorBase, motorR, mat) {
  const truss = new THREE.Group();
  truss.name = 'apolloLesTruss';
  const length = motorBase - top;
  const anchor = 0.40;
  const baseR = cmTopR + (smR - cmTopR) * anchor;
  const baseY = top - cmH * anchor - 0.03 * cmH;
  const topR = motorR;
  const legR = smR * 0.052;
  const braceR = smR * 0.030;
  const point = (f, i) => {
    const a = i / 4 * Math.PI * 2 + Math.PI / 4;
    const y = baseY + (motorBase - baseY) * f;
    // Taper quickly near the capsule, then run nearly parallel toward the motor.
    const q = Math.min(1, f / 0.34);
    const shoulderR = Math.max(topR * 1.75, smR * 0.36);
    const r = f < 0.34 ? baseR + (shoulderR - baseR) * q : shoulderR + (topR - shoulderR) * ((f - 0.34) / 0.66);
    return new THREE.Vector3(Math.cos(a) * r, y, Math.sin(a) * r);
  };
  const tube = (a, b, radius, name) => {
    const d = new THREE.Vector3().subVectors(b, a);
    const len = d.length();
    const m = new THREE.Mesh(new THREE.CylinderGeometry(radius, radius, len + radius, 8), mat);
    m.name = name;
    m.position.addVectors(a, b).multiplyScalar(0.5);
    m.quaternion.setFromUnitVectors(new THREE.Vector3(0, 1, 0), d.normalize());
    truss.add(m);
  };
  const levels = [0, 0.34, 0.67, 1];
  for (let i = 0; i < 4; i++) {
    for (let k = 0; k < levels.length - 1; k++) {
      tube(point(levels[k], i), point(levels[k + 1], i), legR, 'apolloLesLeg');
    }
    for (let k = 1; k < levels.length; k++) {
      tube(point(levels[k], i), point(levels[k], (i + 1) % 4), braceR, 'apolloLesBrace');
    }
    for (let k = 1; k < levels.length - 1; k++) {
      tube(point(levels[k], i), point(levels[k + 1], (i + 1) % 4), braceR, 'apolloLesBrace');
      tube(point(levels[k], (i + 1) % 4), point(levels[k + 1], i), braceR, 'apolloLesBrace');
    }
  }
  return truss;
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
  lesGroup.name = 'apolloLes';
  const lesMotorBase = lesY + H * 0.045;
  const lesHeight = H * 0.065;
  lesGroup.add(buildApolloLesTruss(lesY, cmH, smR, smR * 0.28, lesMotorBase, smR * 0.16,
    new THREE.MeshStandardMaterial({ color: 0xc8cdd2, metalness: 0.25, roughness: 0.55 })));
  const lesTower = new THREE.Mesh(new THREE.CylinderGeometry(smR * 0.12, smR * 0.12, lesHeight, 14), whiteMat);
  lesTower.name = 'apolloLesMotor';
  lesTower.position.y = lesMotorBase + lesHeight * 0.5;
  lesGroup.add(lesTower);
  const lesSkirt = new THREE.Mesh(new THREE.CylinderGeometry(smR * 0.12, smR * 0.20, H * 0.008, 16), whiteMat);
  lesSkirt.position.y = lesMotorBase + H * 0.004;
  lesGroup.add(lesSkirt);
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


// BH-88/BH-94: booster ocean-splashdown spray. Low wide white spray mound that touches the sea, a tall turbulent
// white spray column, an upper dark orange-brown smoke puff, and a flickering surface fire glow (Cue 10).
export function createSplashdownCloud(dim) {
  const group = new THREE.Group();
  group.name = 'splashdownCloud';
  group.visible = false;
  const tex = getTextures().soft;
  const cum = getTextures().cumulus;
  const R = dim.radius;
  const H = dim.firstH || dim.totalH * 0.58;
  const puffs = [];
  const mk = (color, order, i) => {
    const mat = new THREE.SpriteMaterial({
      map: cum[i % cum.length],
      color,
      transparent: true,
      opacity: 0,
      depthWrite: false,
      blending: THREE.NormalBlending,
    });
    mat.rotation = (i * 2.399) % 6.283;
    const sp = new THREE.Sprite(mat);
    sp.renderOrder = order;
    group.add(sp);
    return { sp, mat };
  };

  // Low spray mound hugging the sea, spreading radially
  const N_BASE = 64;
  for (let i = 0; i < N_BASE; i++) {
    const { sp, mat } = mk(0xf4f7fa, 3.2, i);
    const a = (i / N_BASE) * Math.PI * 2 + (i % 5) * 0.21;
    const radFrac = Math.sqrt((((i * 29) % 64) + 0.5) / 64);
    puffs.push({ kind: 'base', sp, mat, a, radFrac, sz: 0.62 + ((i * 3) % 7) / 7 * 0.46, phase: (i * 0.19) % 1 });
  }
  // Tall turbulent white spray column
  const N_COL = 26;
  for (let i = 0; i < N_COL; i++) {
    const { sp, mat } = mk(0xffffff, 3.3, i + 1);
    const a = (i * 2.399) % 6.283;
    puffs.push({ kind: 'col', sp, mat, a, u: (i + 0.5) / N_COL, sz: 0.60 + ((i * 5) % 9) / 9 * 0.42, jit: ((i * 11) % 7) / 7, phase: (i * 0.37) % 1 });
  }
  // Upper dark orange-brown smoke puff
  const N_TOP = 10;
  for (let i = 0; i < N_TOP; i++) {
    const { sp, mat } = mk(0x8a6244, 3.1, i + 2);
    const a = (i / N_TOP) * Math.PI * 2;
    puffs.push({ kind: 'top', sp, mat, a, u: (i % 5) / 5, sz: 0.46 + (i % 3) * 0.12, phase: i * 0.13 });
  }

  const fires = [];
  for (let i = 0; i < 5; i++) {
    const mat = new THREE.SpriteMaterial({
      map: tex,
      color: i < 2 ? 0xffc27a : 0xff7a22,
      transparent: true,
      opacity: 0,
      depthWrite: false,
      blending: THREE.AdditiveBlending,
    });
    const sp = new THREE.Sprite(mat);
    sp.renderOrder = 3.8;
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
      const lit = 0.58 + 0.42 * clamp(dayFactor, 0, 1);
      const mound = H * (0.72 + 1.55 * grow);
      const colH = H * (0.35 + 0.62 * grow);

      for (const p of puffs) {
        const sw = Math.sin(dtSplash * 0.45 + p.phase * 6.28);
        if (p.kind === 'base') {
          const r = mound * p.radFrac * (0.92 + 0.10 * sw);
          const dome = Math.sqrt(Math.max(0, 1 - p.radFrac * p.radFrac * 0.9));
          const s = H * p.sz * (0.32 + 0.28 * grow) * (0.70 + 0.40 * dome);
          p.sp.scale.set(s * 1.8, s * 0.85, 1);
          p.sp.position.set(Math.cos(p.a) * r, s * 0.14 + H * 0.14 * dome * grow * (0.2 + 0.8 * p.phase), Math.sin(p.a) * r);
          const c = 0.78 * lit;
          p.mat.color.setRGB(c, c * 1.0, c * 1.01);
          p.mat.opacity = 0.66 * grow * fade * (1 - 0.35 * p.radFrac);
        } else if (p.kind === 'col') {
          const y = colH * (0.10 + 0.95 * p.u) + H * 0.05 * dtSplash * 0.05;
          const w = H * (0.04 + 0.30 * (1 - p.u * 0.5)) * (0.8 + 0.5 * p.jit);
          const s = H * p.sz * (0.30 + 0.38 * grow) * (1.0 + 0.28 * p.u);
          p.sp.scale.set(s * 1.25, s * 1.0, 1);
          p.sp.position.set(Math.cos(p.a + dtSplash * 0.04) * w, Math.max(y, s * 0.30), Math.sin(p.a + dtSplash * 0.04) * w);
          const c = (0.80 - 0.14 * p.u) * lit;
          p.mat.color.setRGB(c, c * 0.995, c * 0.99);
          p.mat.opacity = 0.68 * grow * fade * (1 - 0.35 * smooth(0.55, 1.0, p.u));
        } else {
          const y = colH * (2.10 + 0.45 * p.u) + H * 0.012 * dtSplash;
          const w = H * (0.12 + 0.30 * p.u) * (1 + 0.2 * sw);
          const s = H * p.sz * (0.70 + 0.30 * grow);
          p.sp.scale.set(s * 1.45, s * 0.95, 1);
          p.sp.position.set(Math.cos(p.a) * w, y, Math.sin(p.a) * w);
          p.mat.color.setRGB(0.60 * lit, 0.40 * lit, 0.26 * lit);
          p.mat.opacity = 0.46 * grow * fade * (1 - 0.35 * p.u);
        }
      }

      const fireFade = smooth(0, 1.2, dtSplash) * (1 - smooth(8, 22, dtSplash));
      for (const f of fires) {
        const flick = 0.82 + 0.18 * Math.sin(dtSplash * 13.0 + f.idx * 2.1);
        const s = H * (0.34 + 0.09 * f.idx) * flick;
        f.sp.position.set((f.idx - 1.2) * R * 3.2, Math.max(R * (1.2 + f.idx * 0.35), s * 0.45), (f.idx % 2 - 0.5) * R * 2.0 + H * 0.45);
        f.sp.scale.set(s, s * 1.2, 1);
        f.mat.opacity = 1.0 * fireFade * flick;
      }
    },
  };
}

// SHUTTLE MODEL BEGIN (apply_shuttle_model.py). Procedural Space Shuttle stack for the shuttle family only.
// Real proportions in metres: stack 56.14, ET 46.9 x 8.4, SRB 45.5 x 3.7, orbiter 37.2 long, 23.8 wingspan.
// Model revision 2: closed solids and a continuous rounded orbiter nose.
const SHUTTLE_M = 0.0020 / 70; // world units per metre, same metre scale as the Falcon 9 model (70 m = 0.0020)
function shuttleOgivePoints(R, L, n) {
  // Closed tangent ogive: base center, base rim, rounded body, then the tip on the axis.
  const rho = (R * R + L * L) / (2 * R);
  const pts = [new THREE.Vector2(0, 0)];
  for (let i = 0; i < n; i++) {
    const y = L * i / n;
    const r = Math.sqrt(Math.max(0, rho * rho - y * y)) + R - rho;
    pts.push(new THREE.Vector2(Math.max(0.0005 * R, r), y));
  }
  pts.push(new THREE.Vector2(0, L));
  return pts;
}
function shuttleNozzleGeometry(U, len, topR, exitR) {
  // Closed solid bell with a recessed, dark-looking exit. Profile runs from the bottom axis upward.
  const pts = [
    new THREE.Vector2(0, len * 0.28),
    new THREE.Vector2(exitR * 0.84, 0),
    new THREE.Vector2(exitR, 0),
    new THREE.Vector2(exitR * 0.88, len * 0.28),
    new THREE.Vector2(exitR * 0.70, len * 0.58),
    new THREE.Vector2(topR, len),
    new THREE.Vector2(0, len),
  ];
  return new THREE.LatheGeometry(pts, 24);
}
function shuttleMirror(geo, sx, sz) {
  const out = geo.index ? geo.toNonIndexed() : geo.clone();
  out.scale(sx, 1, sz);
  for (const name of Object.keys(out.attributes)) {
    const a = out.attributes[name];
    for (let i = 0; i < a.count; i += 3) {
      for (let k = 0; k < a.itemSize; k++) {
        const q = a.array[(i + 1) * a.itemSize + k];
        a.array[(i + 1) * a.itemSize + k] = a.array[(i + 2) * a.itemSize + k];
        a.array[(i + 2) * a.itemSize + k] = q;
      }
    }
    a.needsUpdate = true;
  }
  out.computeVertexNormals();
  out.computeBoundingSphere();
  return out;
}
function shuttlePlumeRig(plumes) {
  return {
    group: plumes[0] ? plumes[0].group : new THREE.Group(),
    update(thrust, altKm, wall, engines, shape) {
      for (const p of plumes) p.update(thrust, altKm, wall, engines, shape);
    },
  };
}
function buildShuttleSrbs(dim) {
  const g = new THREE.Group();
  const U = SHUTTLE_M;
  const whiteMat = new THREE.MeshStandardMaterial({ color: 0xe9edf1, metalness: 0.06, roughness: 0.48 });
  const bandMat = new THREE.MeshStandardMaterial({ color: 0x2a2f38, metalness: 0.25, roughness: 0.55 });
  const skirtMat = new THREE.MeshStandardMaterial({ color: 0xd9dee4, metalness: 0.08, roughness: 0.5 });
  const nozzleMat = new THREE.MeshStandardMaterial({ color: 0x3a3f47, metalness: 0.8, roughness: 0.3 });
  const throatMat = new THREE.MeshStandardMaterial({ color: 0x1a1410, emissive: new THREE.Color(0x000000), roughness: 0.5 });
  const srbR = 1.85 * U;
  const srbLen = 45.5 * U;
  const srbX = (4.2 + 1.85 + 0.25) * U;
  const nozLen = 2.6 * U;
  const body0 = nozLen;               // aft skirt base
  const noseLen = 6.2 * U;
  const bodyLen = srbLen - nozLen - noseLen;
  const srbs = [];
  const plumes = [];
  for (const side of [-1, 1]) {
    const sg = new THREE.Group();
    sg.name = side < 0 ? 'shuttleSrbLeft' : 'shuttleSrbRight';
    const body = new THREE.Mesh(new THREE.CylinderGeometry(srbR, srbR, bodyLen, 28), whiteMat);
    body.position.y = body0 + bodyLen * 0.5;
    sg.add(body);
    for (const f of [0.2, 0.4, 0.6, 0.8]) {
      const band = new THREE.Mesh(new THREE.CylinderGeometry(srbR * 1.025, srbR * 1.025, 0.55 * U, 28), bandMat);
      band.position.y = body0 + bodyLen * f;
      sg.add(band);
    }
    const fwd = new THREE.Mesh(new THREE.CylinderGeometry(srbR * 0.98, srbR, 1.6 * U, 28), whiteMat);
    fwd.position.y = body0 + bodyLen - 0.8 * U;
    sg.add(fwd);
    const nose = new THREE.Mesh(new THREE.LatheGeometry(shuttleOgivePoints(srbR * 0.98, noseLen, 18), 28), whiteMat);
    nose.position.y = body0 + bodyLen;
    sg.add(nose);
    const tip = new THREE.Mesh(new THREE.ConeGeometry(srbR * 0.2, 1.0 * U, 16), bandMat);
    tip.position.y = body0 + bodyLen + noseLen + 0.3 * U;
    sg.add(tip);
    const skirt = new THREE.Mesh(new THREE.CylinderGeometry(srbR * 1.12, srbR * 1.2, 2.2 * U, 28), skirtMat);
    skirt.position.y = body0 + 1.1 * U;
    sg.add(skirt);
    const noz = new THREE.Mesh(shuttleNozzleGeometry(U, nozLen, srbR * 0.42, srbR * 0.78), nozzleMat);
    noz.position.y = 0;
    sg.add(noz);
    const plume = makePlume(srbR * 0.95, 30 * U, 0xfff4d6, 0xffa23a, false, throatMat);
    plume.group.position.y = 0.1 * U;
    sg.add(plume.group);
    sg.position.set(side * srbX, 0, 0);
    enableShadows(sg, true, true);
    g.add(sg);
    srbs.push({ side, group: sg, baseX: side * srbX });
    plumes.push(plume);
  }
  const setSep = (dt) => {
    for (const s of srbs) {
      if (dt < 0) {
        s.group.visible = true;
        s.group.position.set(s.baseX, 0, 0);
        s.group.rotation.set(0, 0, 0);
      } else if (dt < 30) {
        s.group.visible = true;
        const spread = Math.min(40, 1.1 * dt + 0.10 * dt * dt) * U;
        const drop = Math.min(90, 0.9 * dt + 0.16 * dt * dt) * U;
        s.group.position.set(s.baseX + s.side * spread, -drop, 0);
        s.group.rotation.set(0, 0, s.side * Math.min(0.9, 0.035 * dt));
      } else {
        s.group.visible = false;
      }
    }
  };
  const yawS = new THREE.Group();
  while (g.children.length) yawS.add(g.children[0]);
  yawS.rotation.y = -Math.PI / 2;
  g.add(yawS);
  return { group: g, plume: shuttlePlumeRig(plumes), srbs, setSep, height: 45.5 * U, isMethalox: false, shuttle: true };
}
function buildShuttleOrbiterEt(dim) {
  const g = new THREE.Group();
  const U = SHUTTLE_M;
  const stackH = 56.14 * U;
  const etLen = 46.9 * U, etR = 4.2 * U;
  const etBase = stackH - etLen;
  const orangeMat = new THREE.MeshStandardMaterial({ color: 0xc8642a, metalness: 0.03, roughness: 0.82 });
  const orangeDarkMat = new THREE.MeshStandardMaterial({ color: 0xa84e1e, metalness: 0.04, roughness: 0.84 });
  const whiteMat = new THREE.MeshStandardMaterial({ color: 0xeceff2, metalness: 0.05, roughness: 0.46 });
  const whiteWingMat = new THREE.MeshStandardMaterial({ color: 0xe3e7eb, metalness: 0.05, roughness: 0.5, side: THREE.FrontSide });
  const blackMat = new THREE.MeshStandardMaterial({ color: 0x141518, metalness: 0.1, roughness: 0.7, side: THREE.FrontSide });
  const nozzleMat = new THREE.MeshStandardMaterial({ color: 0x4a4f58, metalness: 0.82, roughness: 0.28, side: THREE.FrontSide });
  const throatMat = new THREE.MeshStandardMaterial({ color: 0x15100c, emissive: new THREE.Color(0x000000), roughness: 0.5 });
  const greyMat = new THREE.MeshStandardMaterial({ color: 0x9aa1a9, metalness: 0.2, roughness: 0.5 });

  // External tank: aft dome, barrel, ogive nose up to the top of the stack
  const etNoseLen = 9.6 * U;
  const barrelLen = etLen - etNoseLen - 1.6 * U;
  const domePts = [];
  for (let i = 16; i >= 0; i--) {
    const a = (i / 16) * Math.PI * 0.5;
    domePts.push(new THREE.Vector2(i === 16 ? 0 : etR * Math.cos(a), -1.6 * U * Math.sin(a)));
  }
  domePts.push(new THREE.Vector2(0, 0));
  const aftDome = new THREE.Mesh(new THREE.LatheGeometry(domePts, 40), orangeMat);
  aftDome.position.y = etBase + 1.6 * U;
  g.add(aftDome);
  const barrel = new THREE.Mesh(new THREE.CylinderGeometry(etR, etR, barrelLen, 40), orangeMat);
  barrel.position.y = etBase + 1.6 * U + barrelLen * 0.5;
  g.add(barrel);
  const intertank = new THREE.Mesh(new THREE.CylinderGeometry(etR * 1.006, etR * 1.006, 6.9 * U, 40), orangeDarkMat);
  intertank.position.y = etBase + 1.6 * U + barrelLen - 3.45 * U;
  g.add(intertank);
  const etNose = new THREE.Mesh(new THREE.LatheGeometry(shuttleOgivePoints(etR, etNoseLen, 22), 40), orangeMat);
  etNose.position.y = etBase + 1.6 * U + barrelLen;
  g.add(etNose);
  const etTip = new THREE.Mesh(new THREE.SphereGeometry(0.35 * U, 12, 8), greyMat);
  etTip.position.y = stackH - 0.2 * U;
  g.add(etTip);

  // Orbiter: one continuous closed hull. Local +Z is the belly (toward the tank), -Z is the white top.
  const orb = new THREE.Group();
  orb.name = 'shuttleOrbiter';
  const orbLen = 37.2 * U;
  const tailY = etBase + 0.4 * U;
  const fW = 2.75 * U;   // fuselage half width
  const fH = 3.1 * U;    // fuselage half height
  const zb = 1.55 * U;
  const zc = -(etR + 0.55 * U + fH); // orbiter axis offset from tank axis
  orb.position.set(0, 0, zc);

  const smooth01 = (v) => { const x = Math.max(0, Math.min(1, v)); return x * x * (3 - 2 * x); };
  // Section at distance m metres forward of the orbiter tail.
  const section = (m) => {
    let k = 1;
    if (m < 1.6) k = 0.90 + 0.10 * smooth01(m / 1.6);
    let drop = 0;
    if (m > 25.5) {
      const t = Math.max(0, Math.min(1, (m - 25.5) / (37.2 - 25.5)));
      // Full width at the start, then a smooth taper into a rounded, blunt tip.
      k = Math.sqrt(Math.max(0, 1 - Math.pow(t, 2.15)));
      drop = 1.05 * smooth01(t);
    }
    return { w: 2.75 * k, h: 3.1 * k, c: drop };
  };
  const spow = (v, e) => Math.sign(v) * Math.pow(Math.abs(v), e);
  const surface = (m, th, lift) => {
    const s = section(m);
    const sn = Math.sin(th), cs = Math.cos(th);
    // Slightly squared cross section, typical of the orbiter mid fuselage.
    const x = s.w * spow(sn, 0.88);
    const z = s.c + s.h * spow(cs, 0.88);
    return new THREE.Vector3(
      (x + (lift || 0) * sn) * U,
      tailY + m * U,
      (z + (lift || 0) * cs) * U
    );
  };

  const whiteC = new THREE.Color(0xeceff2);
  const blackC = new THREE.Color(0x17181b);
  const hullMat = new THREE.MeshStandardMaterial({ color: 0xffffff, vertexColors: true, metalness: 0.05, roughness: 0.55, side: THREE.FrontSide });
  {
    const stations = [0, 0.4, 0.8, 1.2, 1.6, 4, 8, 12, 16, 20, 23, 25.5];
    // Denser rings toward the rounded tip.
    const noseSteps = 48;
    for (let i = 1; i < noseSteps; i++) {
      const a = (i / noseSteps) * Math.PI * 0.5;
      stations.push(25.5 + (37.2 - 25.5) * Math.sin(a));
    }
    const seg = 96;
    const rings = stations.map((m) => {
      const ring = [];
      for (let j = 0; j < seg; j++) ring.push(surface(m, -Math.PI + 2 * Math.PI * j / seg, 0));
      return ring;
    });
    const normals = stations.map((m, i) => rings[i].map((p, j) => {
      const along = rings[Math.min(i + 1, rings.length - 1)][j].clone().sub(rings[Math.max(i - 1, 0)][j]);
      const around = rings[i][(j + 1) % seg].clone().sub(rings[i][(j - 1 + seg) % seg]);
      const n = new THREE.Vector3().crossVectors(around, along);
      return n.lengthSq() > 0 ? n.normalize() : new THREE.Vector3(0, 1, 0);
    }));
    const pos = [], nor = [], col = [];
    const put = (p, n, c) => {
      pos.push(p.x, p.y, p.z); nor.push(n.x, n.y, n.z); col.push(c.r, c.g, c.b);
    };
    // Positive values are black thermal tiles: belly, sides of the forward fuselage, and the whole nose cap.
    const tileField = (m, th) => {
      const a = Math.abs(Math.atan2(Math.sin(th), Math.cos(th))); // 0 belly, PI top
      // Blend the black belly into a rounded nose cap without a sharp corner.
      const belly = 1.42 + 0.20 * smooth01((m - 29.0) / 5.0) - a;
      const cap = (m - 35.75) * 0.70;
      const k = 0.65;
      const h = Math.max(k - Math.abs(belly - cap), 0) / k;
      return Math.max(belly, cap) + h * h * k * 0.25;
    };
    const vertex = (i, j) => {
      const jj = j % seg;
      const th = -Math.PI + 2 * Math.PI * j / seg;
      return { p: rings[i][jj], n: normals[i][jj], f: tileField(stations[i], th) };
    };
    // Cut each triangle along the tile boundary so the black and white paint meet along a smooth line.
    const clip = (tri, black) => {
      const out = [];
      for (let e = 0; e < 3; e++) {
        const a = tri[e], b = tri[(e + 1) % 3];
        const ai = black ? a.f >= 0 : a.f < 0;
        const bi = black ? b.f >= 0 : b.f < 0;
        if (ai) out.push(a);
        if (ai !== bi) {
          const t = a.f / (a.f - b.f);
          const n = a.n.clone().lerp(b.n, t);
          out.push({ p: a.p.clone().lerp(b.p, t), n: n.lengthSq() > 0 ? n.normalize() : a.n.clone(), f: 0 });
        }
      }
      return out;
    };
    const paint = (tri) => {
      for (const black of [true, false]) {
        const poly = clip(tri, black);
        const c = black ? blackC : whiteC;
        for (let k = 1; k + 1 < poly.length; k++) {
          const a = poly[0], b = poly[k], d = poly[k + 1];
          const area = new THREE.Vector3().subVectors(b.p, a.p).cross(new THREE.Vector3().subVectors(d.p, a.p));
          if (area.lengthSq() === 0) continue;
          put(a.p, a.n, c); put(b.p, b.n, c); put(d.p, d.n, c);
        }
      }
    };
    for (let i = 0; i < rings.length - 1; i++) {
      for (let j = 0; j < seg; j++) {
        const a = vertex(i, j), b = vertex(i, j + 1);
        const c = vertex(i + 1, j + 1), d = vertex(i + 1, j);
        paint([a, b, c]);
        paint([a, c, d]);
      }
    }
    const last = rings.length - 1;
    const tip = new THREE.Vector3(0, tailY + 37.2 * U, section(37.2).c * U);
    const tipN = new THREE.Vector3(0, 1, 0);
    const aftN = new THREE.Vector3(0, -1, 0);
    const aft = new THREE.Vector3(0, tailY, 0);
    for (let j = 0; j < seg; j++) {
      const j1 = (j + 1) % seg;
      put(rings[last][j], normals[last][j], blackC);
      put(rings[last][j1], normals[last][j1], blackC);
      put(tip, tipN, blackC);
      const a = vertex(0, j1), b = vertex(0, j);
      const edge = [a.p];
      if ((a.f >= 0) !== (b.f >= 0)) {
        const t = a.f / (a.f - b.f);
        edge.push(a.p.clone().lerp(b.p, t));
      }
      edge.push(b.p);
      for (let e = 0; e + 1 < edge.length; e++) {
        put(aft, aftN, blackC);
        put(edge[e], aftN, blackC);
        put(edge[e + 1], aftN, blackC);
      }
    }
    const hullGeo = new THREE.BufferGeometry();
    hullGeo.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3));
    hullGeo.setAttribute('normal', new THREE.Float32BufferAttribute(nor, 3));
    hullGeo.setAttribute('color', new THREE.Float32BufferAttribute(col, 3));
    hullGeo.computeBoundingSphere();
    const hull = new THREE.Mesh(hullGeo, hullMat);
    hull.name = 'shuttleOrbiterHull';
    orb.add(hull);
  }

  // Forward cockpit windows: six dark panes in a band across the upper forward fuselage, behind the nose.
  {
    const windowMat = new THREE.MeshStandardMaterial({ color: 0x0b1119, metalness: 0.25, roughness: 0.25, side: THREE.FrontSide });
    const pos = [];
    // Each pane is a thin closed slab conforming to the hull.
    const panes = [
      [-1.48, -1.02, 31.85, 32.65],
      [-0.96, -0.51, 32.05, 33.00],
      [-0.45, -0.05, 32.20, 33.20],
      [0.05, 0.45, 32.20, 33.20],
      [0.51, 0.96, 32.05, 33.00],
      [1.02, 1.48, 31.85, 32.65],
    ];
    for (const [a0, a1, rear, front] of panes) {
      const nu = 4, nv = 3;
      const grid = (lift) => {
        const out = [];
        for (let v = 0; v <= nv; v++) {
          const row = [];
          for (let u = 0; u <= nu; u++) {
            const fu = u / nu, fv = v / nv;
            const a = a0 + (a1 - a0) * fu;
            // Forward edge sweeps downward toward the sides.
            const sweep = (Math.abs(a) - Math.abs((a0 + a1) * 0.5)) * 0.35;
            const m = rear + (front - rear) * fv - sweep;
            // Keep angle continuous across the top (theta = PI).
            row.push(surface(m, Math.PI + a, lift));
          }
          out.push(row);
        }
        return out;
      };
      const outer = grid(0.09), inner = grid(-0.04);
      const tri = (a, b, c) => pos.push(a.x, a.y, a.z, b.x, b.y, b.z, c.x, c.y, c.z);
      for (let v = 0; v < nv; v++) {
        for (let u = 0; u < nu; u++) {
          tri(outer[v][u], outer[v][u + 1], outer[v + 1][u + 1]);
          tri(outer[v][u], outer[v + 1][u + 1], outer[v + 1][u]);
          tri(inner[v][u], inner[v + 1][u + 1], inner[v][u + 1]);
          tri(inner[v][u], inner[v + 1][u], inner[v + 1][u + 1]);
        }
      }
      // Perimeter, counterclockwise in (u, v): bottom, right, top, left.
      const edge = [];
      for (let u = 0; u < nu; u++) edge.push([u, 0]);
      for (let v = 0; v < nv; v++) edge.push([nu, v]);
      for (let u = nu; u > 0; u--) edge.push([u, nv]);
      for (let v = nv; v > 0; v--) edge.push([0, v]);
      for (let e = 0; e < edge.length; e++) {
        const [u0, v0] = edge[e], [u1, v1] = edge[(e + 1) % edge.length];
        tri(inner[v0][u0], inner[v1][u1], outer[v1][u1]);
        tri(inner[v0][u0], outer[v1][u1], outer[v0][u0]);
      }
    }
    const wg = new THREE.BufferGeometry();
    wg.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3));
    wg.computeVertexNormals();
    const windows = new THREE.Mesh(wg, windowMat);
    windows.name = 'shuttleCockpitWindows';
    orb.add(windows);
  }

  // Payload bay door seam along the white top, closed thin strip.
  {
    const seamMat = new THREE.MeshStandardMaterial({ color: 0xaeb5bd, metalness: 0.05, roughness: 0.6, side: THREE.FrontSide });
    const seam = new THREE.Mesh(new THREE.BoxGeometry(0.10 * U, 17.0 * U, 0.06 * U), seamMat);
    seam.name = 'shuttleBaySeam';
    seam.position.set(0, tailY + 18.0 * U, -fH - 0.005 * U);
    orb.add(seam);
  }

  // Delta wings. Planform: span along X, chord along the body (Y), thin along Z.
  const halfSpan = 23.8 * U * 0.5;
  const wingShape = new THREE.Shape();
  wingShape.moveTo(fW * 0.6, 22.0 * U);
  wingShape.lineTo(fW * 1.65, 14.0 * U);
  wingShape.lineTo(halfSpan, 3.2 * U);
  wingShape.lineTo(halfSpan, 0.4 * U);
  wingShape.lineTo(fW * 0.6, 0.0);
  wingShape.closePath();
  const wingGeo = new THREE.ExtrudeGeometry(wingShape, { depth: 0.5 * U, bevelEnabled: false });
  wingGeo.translate(0, 0, -0.25 * U);
  const leftWingGeo = shuttleMirror(wingGeo, -1, 1);
  const wingZ = fH * 0.48;
  for (const side of [-1, 1]) {
    const wg = side < 0 ? leftWingGeo : wingGeo;
    // BH-175: the white and black slabs meet at one plane. Previously their side edges overlapped
    // over 0.17 m on exactly the same planes, causing z-fighting as the camera moved.
    const wing = new THREE.Mesh(wg, whiteWingMat);
    wing.name = 'shuttleWing';
    wing.scale.z = 0.66;
    wing.position.set(0, tailY + 0.2 * U, wingZ - 0.085 * U);
    orb.add(wing);
    const under = new THREE.Mesh(wg, blackMat);
    under.name = 'shuttleWingTiles';
    under.scale.z = 0.4;
    under.position.set(0, tailY + 0.2 * U, wingZ + 0.18 * U);
    orb.add(under);
  }
  // Elevon trailing edge dark strip is skipped; wing underside carries the black.
  // Body flap under the main engines
  const flap = new THREE.Mesh(new THREE.BoxGeometry(fW * 1.5, 2.2 * U, 0.3 * U), blackMat);
  flap.position.set(0, tailY + 0.6 * U, zb - 0.1 * U);
  orb.add(flap);

  // Vertical tail on the top (-Z, away from the tank), swept
  const tailShape = new THREE.Shape();
  tailShape.moveTo(tailY + 8.6 * U, fH * 0.75);
  tailShape.lineTo(tailY + 1.6 * U, fH + 8.0 * U);
  tailShape.lineTo(tailY + 0.2 * U, fH + 8.0 * U);
  tailShape.lineTo(tailY + 0.2 * U, fH * 0.75);
  tailShape.closePath();
  const tailGeo = new THREE.ExtrudeGeometry(tailShape, { depth: 0.5 * U, bevelEnabled: false });
  // shape x = along body (world y), shape y = up (world z); extrude along shape z -> world x
  tailGeo.rotateY(Math.PI / 2);
  tailGeo.rotateX(Math.PI / 2);
  tailGeo.translate(0.25 * U, 0, 0);
  const tail = new THREE.Mesh(shuttleMirror(tailGeo, 1, -1), whiteWingMat);
  tail.name = 'shuttleVerticalTail';
  orb.add(tail);

  // Three SSMEs in a triangle at the tail, bells pointing aft (-Y)
  const ssmeLen = 3.1 * U;
  const ssmePos = [[0, -1.35], [-1.25, 0.75], [1.25, 0.75]];
  const ssmePlumes = [];
  for (const [ex, ez] of ssmePos) {
    const bell = new THREE.Mesh(shuttleNozzleGeometry(U, ssmeLen, 0.62 * U, 1.2 * U), nozzleMat);
    bell.position.set(ex * U, tailY - ssmeLen + 0.2 * U, ez * U);
    orb.add(bell);
    const p = makePlume(1.15 * U, 20 * U, 0xdff1ff, 0x7cc4ff, true, throatMat);
    p.group.position.set(ex * U, tailY - ssmeLen + 0.2 * U, ez * U);
    orb.add(p.group);
    ssmePlumes.push(p);
  }
  // OMS pods either side of the tail top
  for (const side of [-1, 1]) {
    const pod = new THREE.Mesh(new THREE.SphereGeometry(1, 18, 12), whiteMat);
    pod.scale.set(1.25 * U, 3.6 * U, 1.35 * U);
    pod.position.set(side * 2.35 * U, tailY + 3.2 * U, -fH * 0.72);
    orb.add(pod);
  }
  enableShadows(orb, true, true);
  g.add(orb);
  enableShadows(g, true, true);
  const yawO = new THREE.Group();
  while (g.children.length) yawO.add(g.children[0]);
  yawO.rotation.y = -Math.PI / 2;
  g.add(yawO);
  return { group: g, plume: shuttlePlumeRig(ssmePlumes), height: stackH, isMethalox: true, shuttle: true, orbiter: orb };
}
// SHUTTLE MODEL END

// MODELS BUILD BEGIN (apply_models.py): procedural models for gemini, saturn1, saturnib, atlascentaur and h3.
// Visual units follow the Saturn V entry of SIM_SCALE (0.00255 for 110.6 m), so these stacks keep real proportions.
const MB_U = 0.00255 / 110.6;
const MB_FAMILIES = ['gemini', 'saturn1', 'saturnib', 'atlascentaur', 'h3'];
// Metres. Sources are listed in /workspace/flight-replay-archive/models_build/REPORT.md.
const MB_DIMS = {
  gemini:       { totalM: 33.2, firstM: 19.0, diaM: 3.05 },
  saturn1:      { totalM: 57.3, firstM: 24.4, diaM: 6.52 },
  saturnib:     { totalM: 68.0, firstM: 24.4, diaM: 6.60 },
  atlascentaur: { totalM: 35.0, firstM: 3.0,  diaM: 3.05 },
  h3:           { totalM: 57.0, firstM: 37.0, diaM: 5.20 },
};
function mbScaleFor(family, flightName) {
  const d = MB_DIMS[family];
  if (!d) return null;
  let totalM = d.totalM, firstM = d.firstM;
  const n = String(flightName || '').toLowerCase();
  if (family === 'saturn1' && (n === 'sa8' || n === 'sa9' || n === 'sa10')) totalM = 50.0;
  if (family === 'saturnib' && n === 'as203') totalM = 52.0;
  if (family === 'h3' && (n === 'h3f7' || n === 'h3f10')) { totalM = 63.0; firstM = 37.6; }
  if (family === 'gemini') {
    const existingGeometryM = 19.0 + 13.9;
    const launcherM = existingGeometryM - (2.286 + 3.450);
    firstM = 19.0 * launcherM / (19.0 + 5.8);
  }
  const totalH = totalM * MB_U;
  const firstH = firstM * MB_U;
  return { totalH, firstH, upperH: totalH - firstH, radius: d.diaM * 0.5 * MB_U };
}

function mbMat(color, metalness, roughness) {
  return new THREE.MeshStandardMaterial({ color, metalness: metalness == null ? 0.1 : metalness, roughness: roughness == null ? 0.45 : roughness });
}
function mbCyl(rTop, rBot, h, mat, seg) {
  return new THREE.Mesh(new THREE.CylinderGeometry(rTop, rBot, h, seg || 28), mat);
}
function mbBell(rTop, rBot, len, mat, throat) {
  const g = new THREE.Group();
  const b = new THREE.Mesh(new THREE.CylinderGeometry(rTop, rBot, len, 16, 1, true), mat);
  b.position.y = -len * 0.5;
  g.add(b);
  if (throat) {
    const c = new THREE.Mesh(new THREE.CircleGeometry(rBot * 0.92, 14), throat);
    c.rotation.x = Math.PI * 0.5;
    c.position.y = -len * 0.98;
    g.add(c);
  }
  return g;
}
// Flat fin in the radial plane: root chord along Y at the body, tip further out.
function mbFin(rootChord, tipChord, span, thick, sweep, mat) {
  const s = new THREE.Shape();
  s.moveTo(0, 0);
  s.lineTo(span, sweep);
  s.lineTo(span, sweep + tipChord);
  s.lineTo(0, rootChord);
  s.closePath();
  const geo = new THREE.ExtrudeGeometry(s, { depth: thick, bevelEnabled: false });
  geo.translate(0, 0, -thick * 0.5);
  const m = new THREE.Mesh(geo, mat);
  m.rotation.y = -Math.PI * 0.5;
  return m;
}
function mbRing(count, fn, phase) {
  for (let i = 0; i < count; i++) {
    const piv = new THREE.Group();
    piv.rotation.y = (i / count) * Math.PI * 2 + (phase || 0);
    fn(piv, i);
  }
}
function mbNozzleMat() {
  return new THREE.MeshStandardMaterial({ color: 0x3a3f47, metalness: 0.82, roughness: 0.3 });
}
function mbThroatMat() {
  return new THREE.MeshStandardMaterial({ color: 0x161412, emissive: new THREE.Color(0x000000), emissiveIntensity: 1.0, roughness: 0.5 });
}
function mbFinish(g) {
  enableShadows(g, true, true);
  g.traverse((o) => {
    if (!o.isMesh) return;
    const mats = Array.isArray(o.material) ? o.material : [o.material];
    if (o.renderOrder === 0 && mats.every((m) => m && !m.transparent)) o.renderOrder = 2.7;
  });
}

// ---------------------------------------------------------------- Saturn I and Saturn IB clustered first stage
function addSaturnSeaFlame(plume, R, length) {
  // A normally blended inner flame keeps the kerosene exhaust readable against bright sky and steam.
  const uniforms = { uStrength: { value: 0 }, uTime: { value: 0 } };
  const material = new THREE.ShaderMaterial({
    uniforms,
    transparent: true,
    depthWrite: false,
    side: THREE.DoubleSide,
    blending: THREE.NormalBlending,
    vertexShader: [
      'uniform float uTime;',
      'varying float vAlong;',
      'varying float vFacing;',
      'void main() {',
      '  vAlong = clamp(1.0 - uv.y, 0.0, 1.0);',
      '  vec3 p = position;',
      '  p.xz *= 1.0 + 0.06 * sin(vAlong * 19.0 - uTime * 27.0) * vAlong;',
      '  vec4 mv = modelViewMatrix * vec4(p, 1.0);',
      '  vFacing = abs(dot(normalize(normalMatrix * normal), normalize(-mv.xyz)));',
      '  gl_Position = projectionMatrix * mv;',
      '}'
    ].join('\n'),
    fragmentShader: [
      'uniform float uStrength;',
      'varying float vAlong;',
      'varying float vFacing;',
      'void main() {',
      '  float side = smoothstep(0.0, 0.7, vFacing);',
      '  float core = (1.0 - smoothstep(0.15, 0.85, vAlong)) * side;',
      '  vec3 c = mix(vec3(1.0, 0.25, 0.02), vec3(1.0, 0.58, 0.08), smoothstep(0.0, 0.6, core));',
      '  c = mix(c, vec3(1.0, 0.92, 0.62), smoothstep(0.65, 1.0, core));',
      '  float a = side * (1.0 - smoothstep(0.45, 1.0, vAlong)) * uStrength;',
      '  gl_FragColor = vec4(c, a);',
      '  #include <colorspace_fragment>',
      '}'
    ].join('\n')
  });
  const geo = new THREE.CylinderGeometry(R * 0.72, R * 0.20, length, 24, 8, true);
  geo.translate(0, -length * 0.5, 0);
  const flame = new THREE.Mesh(geo, material);
  flame.name = 'saturnSeaFlame';
  flame.frustumCulled = false;
  flame.renderOrder = 3.1;
  plume.group.add(flame);
  const original = plume.update;
  plume.update = function(thrust, altKm, wall, engines, shape) {
    const sea = 1 - smooth(1.0, 4.0, isNum(altKm) ? altKm : 0);
    const shown = thrust > 0.01 && !(shape && shape.land) ? Math.max(thrust, Math.min(1, thrust + 0.4) * sea) : thrust;
    original(shown, altKm, wall, engines, shape);
    uniforms.uTime.value = wall || 0;
    uniforms.uStrength.value = thrust > 0.01 ? sea * smooth(0.01, 0.2, thrust) * (shape && isNum(shape.op) ? shape.op : 1) : 0;
    flame.visible = uniforms.uStrength.value > 0;
  };
}

function mbBuildSaturnClusterFirst(dim, isIB) {
  const g = new THREE.Group();
  const R = dim.radius, H = dim.firstH, U = MB_U;
  const white = mbMat(0xe9edf1, 0.08, 0.46);
  const black = mbMat(0x15181d, 0.18, 0.52);
  const silver = mbMat(0xaeb6bf, 0.7, 0.32);
  const nozzle = mbNozzleMat();
  const throat = mbThroatMat();

  const rOut = 0.89 * U;          // 70 inch outer tank
  const rCen = 1.335 * U;         // 105 inch centre tank
  const ring = rCen + rOut;       // outer tank centre circle
  const tankH = 20.4 * U;
  const baseY = 2.6 * U;

  // Centre LOX tank with rounded top
  const cen = mbCyl(rCen, rCen, tankH + 1.2 * U, white, 28);
  cen.position.y = baseY + (tankH + 1.2 * U) * 0.5;
  g.add(cen);
  const cenTop = new THREE.Mesh(new THREE.SphereGeometry(rCen, 24, 12, 0, Math.PI * 2, 0, Math.PI * 0.5), white);
  cenTop.scale.y = 0.55;
  cenTop.position.y = baseY + tankH + 1.2 * U;
  g.add(cenTop);

  // Eight outer tanks, alternating black and white
  for (let i = 0; i < 8; i++) {
    const a = (i / 8) * Math.PI * 2 + Math.PI / 8;
    const mat = (i % 2 === 0) ? black : white;
    const x = Math.cos(a) * ring, z = Math.sin(a) * ring;
    const t = mbCyl(rOut, rOut, tankH, mat, 20);
    t.position.set(x, baseY + tankH * 0.5, z);
    g.add(t);
    const dome = new THREE.Mesh(new THREE.SphereGeometry(rOut, 18, 10, 0, Math.PI * 2, 0, Math.PI * 0.5), mat);
    dome.scale.y = 0.8;
    dome.position.set(x, baseY + tankH, z);
    g.add(dome);
    const bot = new THREE.Mesh(new THREE.SphereGeometry(rOut, 18, 10, 0, Math.PI * 2, 0, Math.PI * 0.5), mat);
    bot.scale.y = 0.7;
    bot.rotation.x = Math.PI;
    bot.position.set(x, baseY, z);
    g.add(bot);
  }

  // Tail section: engine compartment shroud and heat shield
  const tail = mbCyl(R * 0.99, R * 0.93, baseY, isIB ? white : silver, 32);
  tail.position.y = baseY * 0.5;
  g.add(tail);
  const shield = mbCyl(R * 0.93, R * 0.9, 0.5 * U, black, 32);
  shield.position.y = 0.25 * U;
  g.add(shield);

  // Spider beam: tapered upper shroud from the tank tops to the upper stage, with the tank tops showing
  const topY = baseY + tankH + 0.6 * U;
  const spiderH = H - topY;
  const upR = isIB ? R : R * 0.845;
  const spider = mbCyl(upR, R * 1.0, spiderH, black, 32);
  spider.position.y = topY + spiderH * 0.5;
  g.add(spider);
  if (isIB) {
    const stripe = mbCyl(upR * 1.005, R * 1.005, spiderH * 0.16, white, 32);
    stripe.position.y = topY + spiderH * 0.5;
    g.add(stripe);
  }

  // Eight fins on the tail, one at each outer tank
  for (let i = 0; i < 8; i++) {
    const a = (i / 8) * Math.PI * 2 + Math.PI / 8;
    const piv = new THREE.Group();
    piv.rotation.y = -a;
    const fin = mbFin(3.0 * U, 1.3 * U, 1.55 * U, 0.12 * U, 1.5 * U, black);
    fin.position.set(R * 0.9, 0.1 * U, 0);
    piv.add(fin);
    g.add(piv);
  }

  // Eight H-1 engines: four inboard, four outboard
  const bellLen = 1.9 * U;
  for (let i = 0; i < 4; i++) {
    const a = (i / 4) * Math.PI * 2 + Math.PI / 4;
    const b1 = mbBell(0.28 * U, 0.52 * U, bellLen, nozzle, throat);
    b1.position.set(Math.cos(a) * 0.75 * U, 0.1 * U, Math.sin(a) * 0.75 * U);
    g.add(b1);
    const b2 = mbBell(0.28 * U, 0.56 * U, bellLen * 1.05, nozzle, throat);
    b2.position.set(Math.cos(a) * 2.25 * U, 0.1 * U, Math.sin(a) * 2.25 * U);
    g.add(b2);
  }

  mbFinish(g);
  const plume = makePlume(R * 1.05, H * 1.6, 0xfff1c4, 0xff7a1a, false, throat, 8);
  plume.group.position.y = -bellLen * 0.9;
  addSaturnSeaFlame(plume, R, H * 0.85);
  g.add(plume.group);
  const rcs = makeRcsSystem(R, H, false);
  g.add(rcs.group);
  const reentry = makeReentryPlasma(R, H, false);
  g.add(reentry.group);
  return { group: g, plume, nozzleMat: throat, rcs, reentry, height: H, isMethalox: false };
}

// Apollo boilerplate / CSM with optional launch escape tower, built upward from y0.
function mbApolloTop(parent, y0, smR, U, withLes, bpOnly) {
  const white = mbMat(0xe9edf1, 0.08, 0.46);
  const silver = mbMat(0xb9c1cb, 0.72, 0.28);
  const cmMat = mbMat(bpOnly ? 0xdfe4ea : 0x8b95a3, 0.55, 0.34);
  const dark = mbMat(0x1a1d22, 0.2, 0.5);
  const smH = (bpOnly ? 6.0 : 7.0) * U;
  const sm = mbCyl(smR, smR, smH, bpOnly ? white : silver, 26);
  sm.position.y = y0 + smH * 0.5;
  parent.add(sm);
  if (bpOnly) {
    const band = mbCyl(smR * 1.01, smR * 1.01, smH * 0.12, dark, 26);
    band.position.y = y0 + smH * 0.2;
    parent.add(band);
  }
  const cmH = 3.5 * U;
  const cm = mbCyl(smR * 0.2, smR, cmH, cmMat, 26);
  cm.position.y = y0 + smH + cmH * 0.5;
  parent.add(cm);
  let top = y0 + smH + cmH;
  if (withLes) {
  // Lattice tower: four legs from the command module shoulders up to the escape motor, with cross braces
  const towerH = 3.1 * U;
  parent.add(buildApolloLesTruss(top, cmH, smR, smR * 0.2, top + towerH, 0.43 * U,
    mbMat(0xc8cdd2, 0.25, 0.55)));
    const motorH = 4.6 * U;
    const motor = mbCyl(0.38 * U, 0.38 * U, motorH, white, 14);
    motor.name = 'apolloLesMotor';
    motor.position.y = top + towerH + motorH * 0.5;
    parent.add(motor);
    const skirt = mbCyl(0.33 * U, 0.5 * U, 0.6 * U, white, 14);
    skirt.position.y = top + towerH + 0.3 * U;
    parent.add(skirt);
    const nose = new THREE.Mesh(new THREE.ConeGeometry(0.33 * U, 1.6 * U, 14), white);
    nose.position.y = top + towerH + motorH + 0.8 * U;
    parent.add(nose);
    const tip = mbCyl(0.05 * U, 0.05 * U, 1.2 * U, dark, 6);
    tip.position.y = top + towerH + motorH + 1.6 * U + 0.6 * U;
    parent.add(tip);
    top = top + towerH + motorH + 2.8 * U;
  }
  return top;
}

function mbBuildSaturnUpper(dim, family, flightName) {
  const g = new THREE.Group();
  const R = dim.radius, H = dim.upperH, U = MB_U;
  const n = String(flightName || '').toLowerCase();
  const white = mbMat(0xe9edf1, 0.08, 0.46);
  const black = mbMat(0x15181d, 0.18, 0.52);
  const nozzle = mbNozzleMat();
  const throat = mbThroatMat();
  const isIB = family === 'saturnib';
  let y = 0;
  let plumeR;

  if (!isIB) {
    // S-IV stage, 5.5 m diameter, six RL10 engines
    const s4R = 2.75 * U;
    const s4H = 12.2 * U;
    const body = mbCyl(s4R, s4R, s4H, white, 30);
    body.position.y = y + s4H * 0.5;
    g.add(body);
    const band = mbCyl(s4R * 1.01, s4R * 1.01, s4H * 0.16, black, 30);
    band.position.y = y + s4H * 0.1;
    g.add(band);
    for (let i = 0; i < 6; i++) {
      const a = (i / 6) * Math.PI * 2;
      const b = mbBell(0.12 * U, 0.3 * U, 1.3 * U, nozzle, throat);
      b.position.set(Math.cos(a) * s4R * 0.55, y + 0.1 * U, Math.sin(a) * s4R * 0.55);
      g.add(b);
    }
    plumeR = s4R;
    y += s4H;
    const pegasus = (n === 'sa8' || n === 'sa9' || n === 'sa10');
    if (pegasus) {
      // Pegasus meteoroid satellite inside its shroud, conical nose
      const shH = 6.2 * U;
      const sh = mbCyl(s4R, s4R, shH, white, 30);
      sh.position.y = y + shH * 0.5;
      g.add(sh);
      const noseH = 4.6 * U;
      const nose = new THREE.Mesh(new THREE.ConeGeometry(s4R, noseH, 30), white);
      nose.position.y = y + shH + noseH * 0.5;
      g.add(nose);
    } else {
      // Instrument unit, adapter, Apollo boilerplate and LES
      const iuH = 0.9 * U;
      const iu = mbCyl(s4R * 1.01, s4R * 1.01, iuH, black, 30);
      iu.position.y = y + iuH * 0.5;
      g.add(iu);
      y += iuH;
      const adH = 2.4 * U;
      const smR = 1.95 * U;
      const ad = mbCyl(smR, s4R, adH, white, 30);
      ad.position.y = y + adH * 0.5;
      g.add(ad);
      y += adH;
      mbApolloTop(g, y, smR, U, true, true);
    }
  } else {
    // S-IVB stage, 6.6 m diameter, single J-2
    const s4R = R;
    const s4H = 17.8 * U;
    const body = mbCyl(s4R, s4R, s4H, white, 32);
    body.position.y = y + s4H * 0.5;
    g.add(body);
    const aft = mbCyl(s4R * 1.005, s4R * 1.005, 1.2 * U, black, 32);
    aft.position.y = y + 0.6 * U;
    g.add(aft);
    const j2 = mbBell(0.45 * U, 1.0 * U, 2.6 * U, nozzle, throat);
    j2.position.y = y + 0.1 * U;
    g.add(j2);
    plumeR = s4R * 0.8;
    y += s4H;
    const iuH = 0.91 * U;
    const iu = mbCyl(s4R * 1.01, s4R * 1.01, iuH, black, 32);
    iu.position.y = y + iuH * 0.5;
    g.add(iu);
    y += iuH;
    if (n === 'as203') {
      const noseC = mbCyl(s4R * 0.98, s4R, 1.5 * U, white, 32);
      noseC.position.y = y + 0.75 * U;
      g.add(noseC);
      const cone = new THREE.Mesh(new THREE.SphereGeometry(s4R, 28, 14, 0, Math.PI * 2, 0, Math.PI * 0.5), white);
      cone.scale.y = 0.9;
      cone.position.y = y + 1.5 * U;
      g.add(cone);
    } else {
      const slaH = 8.5 * U;
      const smR = 1.95 * U;
      const sla = mbCyl(smR, s4R, slaH, white, 32);
      sla.position.y = y + slaH * 0.5;
      g.add(sla);
      y += slaH;
      mbApolloTop(g, y, smR, U, true, false);
    }
  }

  mbFinish(g);
  const plume = makePlume(plumeR * 0.9, H * 0.9, 0xe8f7ff, 0x62b4ff, true, throat);
  plume.group.position.y = -1.6 * U;
  g.add(plume.group);
  const rcs = makeRcsSystem(R, H, true);
  g.add(rcs.group);
  const reentry = makeReentryPlasma(R, H, false);
  g.add(reentry.group);
  return { group: g, plume, nozzleMat: throat, rcs, reentry, height: H, isMethalox: true };
}

// ---------------------------------------------------------------- Titan II GLV with Gemini
function mbBuildGeminiFirst(dim) {
  const g = new THREE.Group();
  const R = dim.radius, H = dim.firstH, U = MB_U;
  const white = mbMat(0xe8e6df, 0.06, 0.5);
  const black = mbMat(0x141518, 0.15, 0.5);
  const nozzle = mbNozzleMat();
  const throat = mbThroatMat();
  const body = mbCyl(R, R, H, white, 32);
  body.position.y = H * 0.5;
  g.add(body);
  // Black roll pattern bands on the Titan II GLV first stage
  const bands = [[0.06, 0.05], [0.40, 0.07], [0.86, 0.06]];
  for (const [c, w] of bands) {
    const b = mbCyl(R * 1.008, R * 1.008, H * w, black, 32);
    b.position.y = H * c;
    g.add(b);
  }
  // Two LR-87 bells
  const bellLen = 1.8 * U;
  for (const s of [-1, 1]) {
    const b = mbBell(0.42 * U, 0.72 * U, bellLen, nozzle, throat);
    b.position.set(s * R * 0.46, 0.05 * U, 0);
    g.add(b);
  }
  mbFinish(g);
  const plume = makePlume(R * 1.0, H * 1.5, 0xffe2b0, 0xff6a1e, false, throat, 2);
  plume.group.position.y = -bellLen * 0.9;
  g.add(plume.group);
  const rcs = makeRcsSystem(R, H, false);
  g.add(rcs.group);
  const reentry = makeReentryPlasma(R, H, false);
  g.add(reentry.group);
  return { group: g, plume, nozzleMat: throat, rcs, reentry, height: H, isMethalox: false };
}

function mbBuildGeminiUpper(dim) {
  const g = new THREE.Group();
  const R = dim.radius, H = dim.upperH, U = MB_U;
  const white = mbMat(0xe8e6df, 0.06, 0.5);
  const black = mbMat(0x141518, 0.15, 0.5);
  const dark = mbMat(0x2a2c30, 0.35, 0.45);
  const nozzle = mbNozzleMat();
  const throat = mbThroatMat();
  let y = 0;
  // NASA NSSDCA Gemini 12: adapter 228.6 cm high, 304.8 to 228.6 cm diameter;
  // reentry module 345.0 cm high, 228.6 to 98.2 cm, short cylinder, then 74.6 cm nose.
  const eqH = 2.286 * U;
  const reentryH = 3.450 * U;
  const s2H = (MB_DIMS.gemini.totalM - 0.3) * U - MB_DIMS.gemini.firstM * U
    * ((MB_DIMS.gemini.totalM - 0.3 - 2.286 - 3.450) / (19.0 + 5.8)) - eqH - reentryH;
  const s2 = mbCyl(R, R, s2H, white, 32);
  s2.name = 'geminiSecondStage';
  s2.position.y = y + s2H * 0.5;
  g.add(s2);
  const s2b = mbCyl(R * 1.008, R * 1.008, 5.8 * U * 0.22, black, 32);
  s2b.position.y = y + 5.8 * U * 0.14;
  g.add(s2b);
  const lr91 = mbBell(0.35 * U, 0.85 * U, 1.6 * U, nozzle, throat);
  lr91.position.y = y;
  g.add(lr91);
  y += s2H;
  const payload = new THREE.Group();
  payload.name = 'geminiPayload';
  g.add(payload);
  const adapterRadius = (f) => R * (1.0 - (1.0 - 2.286 / 3.048) * f);
  const part = (name, rTop, rBot, h, mat) => {
    const m = mbCyl(rTop, rBot, h, mat, 48);
    m.name = name;
    m.position.y = y + h * 0.5;
    payload.add(m);
    y += h;
    return m;
  };
  const capsuleMat = mbMat(0x292b2e, 0.12, 0.72);
  const rrMat = mbMat(0x3b3d40, 0.18, 0.65);
  part('geminiAdapter', adapterRadius(1), R, eqH, white);
  // Closed, shallow heat shield at the base of the reentry module.
  part('geminiHeatShield', R * 2.286 / 3.048, R * 2.286 / 3.048, 0.12 * U, black);
  part('geminiCapsule', R * 0.982 / 3.048, R * 2.286 / 3.048, 2.55 * U, capsuleMat);
  part('geminiRendezvousRecovery', R * 0.982 / 3.048, R * 0.982 / 3.048, 0.48 * U, rrMat);
  part('geminiNose', R * 0.746 / 3.048, R * 0.982 / 3.048, 0.30 * U, capsuleMat);

  mbFinish(g);
  const plume = makePlume(R * 0.9, H * 1.1, 0xffe2b0, 0xff6a1e, false, throat);
  plume.group.position.y = -1.5 * U;
  g.add(plume.group);
  const rcs = makeRcsSystem(R, H, true);
  g.add(rcs.group);
  const reentry = makeReentryPlasma(R, H, false);
  g.add(reentry.group);
  return { group: g, plume, nozzleMat: throat, rcs, reentry, height: H, isMethalox: false };
}

// ---------------------------------------------------------------- Atlas-Centaur
// The first group holds only the booster package (skirt and two booster engines), which drops at BECO.
// Its height is the skirt height, and the upper group (Atlas tank, sustainer, Centaur, fairing) is shifted
// down by that height so the stack base lines up.
function mbBuildAtlasBooster(dim) {
  const g = new THREE.Group();
  const R = dim.radius, H = dim.firstH, U = MB_U;
  const steel = mbMat(0xb8bec6, 0.85, 0.28);
  const skirtMat = mbMat(0x9aa2ab, 0.8, 0.34);
  const nozzle = mbNozzleMat();
  const throat = mbThroatMat();
  const skirt = mbCyl(R * 1.03, R * 1.06, H, skirtMat, 32);
  skirt.position.y = H * 0.5;
  g.add(skirt);
  const bellLen = 1.7 * U;
  const pods = [];
  for (const s of [-1, 1]) {
    const pod = new THREE.Group();
    const nac = mbCyl(0.62 * U, 0.7 * U, 1.6 * U, steel, 18);
    nac.position.set(s * R * 1.02, 1.0 * U, 0);
    pod.add(nac);
    const b = mbBell(0.36 * U, 0.66 * U, bellLen, nozzle, throat);
    b.position.set(s * R * 1.02, 0.3 * U, 0);
    pod.add(b);
    g.add(pod);
    pods.push({ group: pod, side: s });
  }
  mbFinish(g);
  const plume = makePlume(R * 1.25, H * 9.0, 0xfff1c4, 0xff7a1a, false, throat, 3);
  plume.group.position.y = -bellLen * 0.9;
  g.add(plume.group);
  const rcs = makeRcsSystem(R, H * 4, false);
  g.add(rcs.group);
  const reentry = makeReentryPlasma(R, H * 4, false);
  g.add(reentry.group);
  return { group: g, plume, nozzleMat: throat, rcs, reentry, height: H, isMethalox: false, atlasBooster: true };
}

function mbBuildAtlasCentaurUpper(dim) {
  const g = new THREE.Group();
  const R = dim.radius, U = MB_U;
  const H = dim.firstH + dim.upperH;
  const steel = mbMat(0xc3c9d0, 0.88, 0.26);
  const white = mbMat(0xe9edf1, 0.08, 0.46);
  const dark = mbMat(0x2b2f35, 0.3, 0.5);
  const nozzle = mbNozzleMat();
  const throat = mbThroatMat();
  const y0 = -dim.firstH * 0.99;
  let y = y0;
  // Atlas booster section and tank, stainless steel, about 21 m to the Centaur adapter
  const atlH = 20.6 * U;
  const atl = mbCyl(R, R, atlH, steel, 32);
  atl.position.y = y + atlH * 0.5;
  g.add(atl);
  const sust = mbBell(0.3 * U, 0.55 * U, 1.5 * U, nozzle, throat);
  sust.position.y = y + 0.2 * U;
  g.add(sust);
  y += atlH;
  // Interstage adapter
  const adH = 1.4 * U;
  const ad = mbCyl(R, R * 1.01, adH, dark, 32);
  ad.position.y = y + adH * 0.5;
  g.add(ad);
  y += adH;
  // Centaur, 3.05 m, stainless, with insulation panels look
  const cenH = 8.6 * U;
  const cen = mbCyl(R, R, cenH, steel, 32);
  cen.position.y = y + cenH * 0.5;
  g.add(cen);
  y += cenH;
  // Nose fairing
  const fH = 2.2 * U;
  const fb = mbCyl(R, R, fH, white, 32);
  fb.position.y = y + fH * 0.5;
  g.add(fb);
  const coneH = 3.2 * U;
  const cone = new THREE.Mesh(new THREE.ConeGeometry(R, coneH, 32), white);
  cone.position.y = y + fH + coneH * 0.5;
  g.add(cone);
  mbFinish(g);
  const plume = makePlume(R * 0.8, H * 0.8, 0xfff1c4, 0xff7a1a, false, throat);
  plume.group.position.y = y0 - 1.4 * U;
  g.add(plume.group);
  const rcs = makeRcsSystem(R, H, true);
  g.add(rcs.group);
  const reentry = makeReentryPlasma(R, H, false);
  g.add(reentry.group);
  return { group: g, plume, nozzleMat: throat, rcs, reentry, height: H, isMethalox: false };
}

// ---------------------------------------------------------------- JAXA H3
// Planned times from the JAXA launch preparation briefings (flight plan tables):
// F2 (H3-22S): SRB-3 separation 116 s, fairing 210 s, stage separation 302 s.
// F7 (H3-24W): SRB-3 first pair 116 s, second pair 118 s, fairing 175 s, stage separation 299 s.
// F6 (H3-30S): no SRB-3, fairing 192 s, stage separation 223 s.
const MB_H3_PLAN = {
  h3f2: { srbs: 2, wide: false, srbSep: [116], fairing: 210 },
  h3f5: { srbs: 2, wide: false, srbSep: [117], fairing: 225 },
  h3f8: { srbs: 2, wide: false, srbSep: [117], fairing: 225 },
  h3f9: { srbs: 2, wide: false, srbSep: [116], fairing: 224 },
  h3f10: { srbs: 4, wide: false, long: true, srbSep: [116, 118], fairing: 197 },
  h3f6: { srbs: 0, wide: false, srbSep: [], fairing: 192 },
  h3f7: { srbs: 4, wide: true, srbSep: [116, 118], fairing: 175 },
};
function mbH3Plan(flightName, F) {
  const n = String((F && F.meta && F.meta.name) || flightName || '').toLowerCase();
  if (MB_H3_PLAN[n]) return MB_H3_PLAN[n];
  const v = String((F && F.meta && F.meta.vehicle) || '');
  if (/H3-24L/.test(v)) return MB_H3_PLAN.h3f10;
  if (/H3-24/.test(v)) return MB_H3_PLAN.h3f7;
  if (/H3-30/.test(v)) return MB_H3_PLAN.h3f6;
  return MB_H3_PLAN.h3f2;
}

function mbBuildH3First(dim, flightName) {
  const g = new THREE.Group();
  const R = dim.radius, H = dim.firstH, U = MB_U;
  const plan = mbH3Plan(flightName, null);
  const tan = mbMat(0xc98a4b, 0.05, 0.62);
  const white = mbMat(0xe9edf1, 0.08, 0.46);
  const dark = mbMat(0x2b2f35, 0.3, 0.5);
  const nozzle = mbNozzleMat();
  const throat = mbThroatMat();
  const engH = 3.2 * U;
  const eng = mbCyl(R, R * 0.98, engH, white, 32);
  eng.position.y = engH * 0.5;
  g.add(eng);
  const tank = mbCyl(R, R, H - engH, tan, 36);
  tank.position.y = engH + (H - engH) * 0.5;
  g.add(tank);
  const top = mbCyl(R * 1.004, R * 1.004, 0.8 * U, tan, 36);
  top.position.y = H - 0.4 * U;
  g.add(top);
  // LE-9 engines: 2 on 22 and 24 configurations, 3 on the 30 configuration
  const nEng = plan.srbs === 0 ? 3 : 2;
  const bellLen = 2.4 * U;
  for (let i = 0; i < nEng; i++) {
    const b = mbBell(0.45 * U, 0.95 * U, bellLen, nozzle, throat);
    if (nEng === 2) b.position.set((i === 0 ? -1 : 1) * R * 0.42, 0.1 * U, 0);
    else { const a = (i / 3) * Math.PI * 2; b.position.set(Math.cos(a) * R * 0.45, 0.1 * U, Math.sin(a) * R * 0.45); }
    g.add(b);
  }

  // SRB-3 boosters, 2.5 m diameter, about 14.6 m long
  const srbR = 1.25 * U;
  const srbLen = 14.6 * U;
  const srbs = [];
  const mkSrb = (ang, pair) => {
    const piv = new THREE.Group();
    piv.rotation.y = -ang;
    const s = new THREE.Group();
    const bodyH = srbLen - 3.2 * U;
    const body = mbCyl(srbR, srbR, bodyH, white, 22);
    body.position.y = 1.2 * U + bodyH * 0.5;
    s.add(body);
    const nose = new THREE.Mesh(new THREE.ConeGeometry(srbR, 3.2 * U, 22), white);
    nose.position.y = 1.2 * U + bodyH + 1.6 * U;
    s.add(nose);
    const noz = mbBell(0.35 * U, 0.8 * U, 1.3 * U, nozzle, throat);
    noz.position.y = 1.2 * U;
    s.add(noz);
    const pl = makePlume(srbR * 1.1, srbLen * 1.3, 0xfff0c0, 0xffa040, false, null);
    pl.group.position.y = 0;
    s.add(pl.group);
    s.position.x = R + srbR * 0.96;
    piv.add(s);
    g.add(piv);
    srbs.push({ piv, group: s, plume: pl, ang, pair });
  };
  if (plan.srbs === 2) {
    mkSrb(0, 0);
    mkSrb(Math.PI, 0);
  } else if (plan.srbs === 4) {
    mkSrb(Math.PI * 0.25, 0);
    mkSrb(Math.PI * 1.25, 0);
    mkSrb(Math.PI * 0.75, 1);
    mkSrb(Math.PI * 1.75, 1);
  }

  mbFinish(g);
  const plume = makePlume(R * 0.95, H * 1.3, 0xe8f7ff, 0x7fb8ff, true, throat, nEng);
  plume.group.position.y = -bellLen * 0.9;
  g.add(plume.group);
  const rcs = makeRcsSystem(R, H, false);
  g.add(rcs.group);
  const reentry = makeReentryPlasma(R, H, false);
  g.add(reentry.group);

  const updateSubStages = (t, F, altKm, wall, thrust) => {
    const p = mbH3Plan(flightName, F);
    for (const s of srbs) {
      const sepT = p.srbSep.length ? p.srbSep[Math.min(s.pair, p.srbSep.length - 1)] : Infinity;
      const dt = t - sepT;
      const dir = new THREE.Vector3(Math.cos(s.ang), 0, -Math.sin(s.ang));
      if (dt < 0) {
        s.group.visible = true;
        s.group.position.set(R + srbR * 0.96, 0, 0);
        s.group.rotation.set(0, 0, 0);
        s.plume.update(t >= 0 ? 0.95 : 0, altKm || 0, wall);
      } else if (dt < 24) {
        s.group.visible = true;
        const out = R * (0.25 * dt + 0.03 * dt * dt);
        const drop = H * (0.01 * dt + 0.004 * dt * dt);
        s.group.position.set(R + srbR * 0.96 + Math.min(out, R * 14), -Math.min(drop, H * 4), 0);
        s.group.rotation.z = Math.min(0.6, 0.03 * dt);
        s.plume.update(0, altKm || 0, wall);
      } else {
        s.group.visible = false;
        s.plume.update(0, altKm || 0, wall);
      }
      void dir;
    }
  };
  updateSubStages(-5, null, 0, 0, 0);
  return { group: g, plume, nozzleMat: throat, rcs, reentry, height: H, isMethalox: true, updateSubStages };
}

function mbBuildH3Upper(dim, flightName) {
  const g = new THREE.Group();
  const R = dim.radius, H = dim.upperH, U = MB_U;
  const plan = mbH3Plan(flightName, null);
  const tan = mbMat(0xc98a4b, 0.05, 0.62);
  const white = mbMat(0xe9edf1, 0.08, 0.46);
  const dark = mbMat(0x2b2f35, 0.3, 0.5);
  const nozzle = mbNozzleMat();
  const throat = mbThroatMat();
  // Interstage
  const isH = 4.0 * U;
  const inter = mbCyl(R, R, isH, white, 32);
  inter.position.y = isH * 0.5;
  g.add(inter);
  let y = isH;
  const s2H = 9.4 * U;
  const s2 = mbCyl(R, R, s2H, tan, 32);
  s2.position.y = y + s2H * 0.5;
  g.add(s2);
  const le5 = mbBell(0.3 * U, 0.8 * U, 2.2 * U, nozzle, throat);
  le5.position.y = 0.6 * U;
  g.add(le5);
  y += s2H;
  // Fairing: short 5.2 m, wide 5.4 m diameter. Two halves for jettison.
  const fR = plan.wide ? 2.7 * U : R;
  const fairingH = H - y;
  const halves = [];
  for (let k = 0; k < 2; k++) {
    const half = new THREE.Group();
    const barrelH = fairingH * (plan.wide ? 0.62 : (plan.long ? 0.66 : 0.5));
    const barrel = new THREE.Mesh(new THREE.CylinderGeometry(fR, fR, barrelH, 32, 1, false, k * Math.PI, Math.PI), white);
    barrel.position.y = barrelH * 0.5;
    half.add(barrel);
    const noseH = fairingH - barrelH;
    const nose = new THREE.Mesh(new THREE.CylinderGeometry(fR * 0.08, fR, noseH, 32, 1, false, k * Math.PI, Math.PI), white);
    nose.position.y = barrelH + noseH * 0.5;
    half.add(nose);
    if (fR > R) {
      const cone = new THREE.Mesh(new THREE.CylinderGeometry(fR, R, 1.6 * U, 32, 1, true, k * Math.PI, Math.PI), white);
      cone.position.y = 0.8 * U;
      half.add(cone);
    }
    half.position.y = y;
    g.add(half);
    halves.push({ group: half, side: k === 0 ? 1 : -1 });
  }
  const seam = mbCyl(fR * 1.003, fR * 1.003, 0.25 * U, dark, 32);
  seam.position.y = y + 0.12 * U;
  g.add(seam);
  mbFinish(g);
  const plume = makePlume(R * 0.8, H * 1.2, 0xe8f7ff, 0x62b4ff, true, throat);
  plume.group.position.y = -1.6 * U;
  g.add(plume.group);
  const rcs = makeRcsSystem(R, H, true);
  g.add(rcs.group);
  const reentry = makeReentryPlasma(R, H, false);
  g.add(reentry.group);

  const updateSubStages = (t, F) => {
    const p = mbH3Plan(flightName, F);
    const dt = t - p.fairing;
    for (const h of halves) {
      if (dt < 0) {
        h.group.visible = true;
        h.group.position.x = 0;
        h.group.rotation.z = 0;
      } else if (dt < 14) {
        h.group.visible = true;
        h.group.position.x = h.side * R * (0.25 * dt + 0.03 * dt * dt);
        h.group.rotation.z = -h.side * Math.min(0.7, 0.05 * dt);
      } else {
        h.group.visible = false;
      }
    }
    seam.visible = dt < 0;
  };
  return { group: g, plume, nozzleMat: throat, rcs, reentry, height: H, isMethalox: true, updateSubStages };
}

function mbBuildFamily(family, dim, flightName) {
  if (family === 'gemini') return { first: mbBuildGeminiFirst(dim), upper: mbBuildGeminiUpper(dim) };
  if (family === 'saturn1' || family === 'saturnib') return { first: mbBuildSaturnClusterFirst(dim, family === 'saturnib'), upper: mbBuildSaturnUpper(dim, family, flightName) };
  if (family === 'atlascentaur') return { first: mbBuildAtlasBooster(dim), upper: mbBuildAtlasCentaurUpper(dim) };
  if (family === 'h3') return { first: mbBuildH3First(dim, flightName), upper: mbBuildH3Upper(dim, flightName) };
  return null;
}
// MODELS BUILD END

export class SimVehicleRig {
  constructor(family, flightName) {
    const f = String(family || 'falcon').toLowerCase();
    this.family = (f === 'starship' || f === 'electron' || f === 'newglenn' || f === 'sls' || f === 'saturnv' || f === 'shuttle') ? f : 'falcon';
    this.dim = SIM_SCALE[this.family] || SIM_SCALE.falcon;
    // MODELS BUILD SELECT BEGIN
    if (MB_FAMILIES.indexOf(f) >= 0) {
      this.family = f;
      const mbDim = mbScaleFor(f, flightName);
      if (mbDim) this.dim = mbDim;
    }
    // MODELS BUILD SELECT END
    this.root = new THREE.Group();
    this.root.visible = false;

    if (this.family === 'starship') {
      this.first = buildStarshipFirst(this.dim);
      this.upper = buildStarshipUpper(this.dim, flightName);
    } else if (this.family === 'sls') {
      this.first = buildSlsFirst(this.dim);
      this.upper = buildSlsUpper(this.dim);
    } else if (this.family === 'saturnv') {
      this.first = buildSaturnVFirst(this.dim);
      this.upper = buildSaturnVUpper(this.dim);
    } else if (this.family === 'shuttle') {
      this.first = buildShuttleSrbs(this.dim);
      this.upper = buildShuttleOrbiterEt(this.dim);
    } else if (this.family === 'electron') {
      this.first = buildElectronFirst(this.dim);
      this.upper = buildElectronUpper(this.dim);
    } else if (this.family === 'newglenn') {
      this.first = buildNewGlennFirst(this.dim);
      this.upper = buildNewGlennUpper(this.dim);
    } else if (MB_FAMILIES.indexOf(this.family) >= 0 && mbBuildFamily(this.family, this.dim, flightName)) {
      // MODELS BUILD BRANCH
      const mbBuilt = mbBuildFamily(this.family, this.dim, flightName);
      this.first = mbBuilt.first;
      this.upper = mbBuilt.upper;
    } else {
      this.first = buildFalconFirst(this.dim);
      this.upper = buildFalconUpper(this.dim);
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
