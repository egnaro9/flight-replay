// Dual-vehicle 3D comparison globe for Flight Replay (/compare/).
// Uses read-only shared shaders/textures from the root bundle without modifying globe.js.
import * as THREE from 'three';
import { OrbitControls } from 'three/addons/OrbitControls.js?v=20261231g';
import {
  createEarthMaterial,
  createCloudMaterial,
  createAtmosphereMaterial,
  createStarfieldMaterial,
} from '../sim_shaders.js?v=20261231g';
import { createDefaultEarthMaskTexture } from '../sim_textures.js?v=20261231g';
import { computeSunForFlight, resolveSite } from '../sim_sun.js?v=20261231g';
import { computeSkyForFlight } from '../sim_sky_ephemeris.js?v=20261231g';

const PAD_SAT_BOUNDS = {
  starbase: { latMin: 25.862275744, latMax: 26.132124256, lonMin: -97.291024256, lonMax: -97.021175744 },
  canaveral: { latMin: 28.428938248, latMax: 28.694861752, lonMin: -80.710361752, lonMax: -80.444438248 },
  vandenberg: { latMin: 34.498360698, latMax: 34.765839302, lonMin: -120.744339302, lonMax: -120.476860698 },
};

const REG_SAT_BOUNDS = {
  starbase: { latMin: 24.1972, latMax: 27.7972, lonMin: -98.9561, lonMax: -95.3561 },
  canaveral: { latMin: 26.7619, latMax: 30.3619, lonMin: -82.3774, lonMax: -78.7774 },
  vandenberg: { latMin: 32.8321, latMax: 36.4321, lonMin: -122.4106, lonMax: -118.8106 },
};

const R_KM = 6371;
const DEG = Math.PI / 180;
const EXAG = 5.0; // Visual altitude scale on globe for clear trajectory separation
const Y_AXIS = new THREE.Vector3(0, 1, 0);
const Z_AXIS = new THREE.Vector3(0, 0, 1);

const COLOR_A = 0x38bdf8; // Crisp cyan
const COLOR_B = 0xf59e0b; // Warm amber
const HEX_A = '#38bdf8';
const HEX_B = '#f59e0b';

function isNum(x) {
  return typeof x === 'number' && isFinite(x);
}

function clamp(x, a, b) {
  return x < a ? a : x > b ? b : x;
}

function llToVec(lat, lon, r, out) {
  const la = lat * DEG;
  const lo = lon * DEG;
  const c = Math.cos(la);
  const k = r || 1;
  return (out || new THREE.Vector3()).set(
    k * c * Math.cos(lo),
    k * Math.sin(la),
    -k * c * Math.sin(lo)
  );
}

function kelvinToRgb(K) {
  const t = clamp(K, 2500, 30000) / 100;
  let r, g, b;
  if (t <= 66) {
    r = 1;
    g = clamp(0.3900815787 * Math.log(t) - 0.6318414437, 0, 1);
    b = t <= 19 ? 0 : clamp(0.5432067891 * Math.log(t - 10) - 1.1962540891, 0, 1);
  } else {
    r = clamp(1.292936186 * Math.pow(t - 60, -0.1332047592), 0, 1);
    g = clamp(1.129890861 * Math.pow(t - 60, -0.0755148492), 0, 1);
    b = 1;
  }
  return [r, g, b];
}

function fmtClock(t) {
  if (!isNum(t)) return '--';
  const sec = Math.round(t);
  const sign = sec < 0 ? '-' : '+';
  const a = Math.abs(sec);
  const h = Math.floor(a / 3600);
  const m = Math.floor((a % 3600) / 60);
  const s = a % 60;
  const p = (n) => (n < 10 ? '0' : '') + n;
  return 'T' + sign + p(h) + ':' + p(m) + ':' + p(s);
}

function fmtNum(v, digits) {
  if (!isNum(v)) return '--';
  return Number(v).toLocaleString('en-US', {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  });
}

function fmtDelta(v, digits, unit) {
  if (!isNum(v)) return '--';
  const sign = v > 0 ? '+' : v < 0 ? '-' : '';
  return sign + fmtNum(Math.abs(v), digits) + (unit ? ' ' + unit : '');
}

function shortTitle(t) {
  return String(t || '').replace(/\s*\(.*\)\s*$/, '');
}

function stageLabel(s) {
  return { booster: 'Booster', ship: 'Ship', stage1: 'Stage 1', stage2: 'Stage 2', rocket: 'Rocket' }[s] || s || '--';
}

function glowTexture(hexColor) {
  const c = document.createElement('canvas');
  c.width = c.height = 64;
  const g = c.getContext('2d');
  const grad = g.createRadialGradient(32, 32, 2, 32, 32, 32);
  grad.addColorStop(0, '#ffffff');
  grad.addColorStop(0.28, hexColor);
  grad.addColorStop(1, 'rgba(0,0,0,0)');
  g.fillStyle = grad;
  g.fillRect(0, 0, 64, 64);
  const tex = new THREE.CanvasTexture(c);
  tex.needsUpdate = true;
  return tex;
}

// Build a unified per-second timeline track from a loaded flight object
// (combines lower stage through staging, then upper stage for primary ascent).
function buildTrack(flight) {
  const raw = flight ? (flight.tel || flight.raw || null) : null;
  if (!raw || !raw.vehicles) return null;
  const meta = raw.meta || {};
  const site = meta.site || { lat: 25.9972, lon: -97.156, name: 'Launch Site' };
  const family = (meta.family || 'falcon').toLowerCase();
  const lowerKey = raw.vehicles.booster ? 'booster' : (raw.vehicles.stage1 ? 'stage1' : (raw.vehicles.rocket ? 'rocket' : null));
  const upperKey = raw.vehicles.ship ? 'ship' : (raw.vehicles.stage2 ? 'stage2' : null);

  function extractStage(key) {
    if (!key || !raw.vehicles[key]) return [];
    const v = raw.vehicles[key];
    const ts = v.t || [];
    const lats = v.lat || [];
    const lons = v.lon || [];
    const alts = v.alt_km || [];
    const spds = v.speed_kmh || [];
    const pts = [];
    for (let i = 0; i < ts.length; i++) {
      const t = ts[i];
      if (!isNum(t) || t < -5) continue;
      if (!isNum(lats[i]) || !isNum(lons[i])) continue;
      const altSt = v.alt_status ? v.alt_status[i] : null;
      const spdSt = v.speed_status ? v.speed_status[i] : null;
      const tnt = v.tainted ? !!v.tainted[i] : false;
      const rawAlt = isNum(alts[i]) ? Math.max(0, alts[i]) : null;
      const rawSpd = isNum(spds[i]) ? Math.max(0, spds[i]) : null;
      const altClean = !tnt && rawAlt !== null && (!altSt || altSt === 'read');
      const spdClean = !tnt && rawSpd !== null && (!spdSt || spdSt === 'read');
      const alt = rawAlt !== null ? rawAlt : (pts.length ? pts[pts.length - 1].alt : 0);
      const spd = rawSpd !== null ? rawSpd : (pts.length ? pts[pts.length - 1].spd : 0);
      pts.push({ t, lat: lats[i], lon: lons[i], alt, spd, rawAlt, rawSpd, altStatus: altSt, spdStatus: spdSt, stage: key, altClean, spdClean });
    }
    return pts;
  }

  let lowerPts = extractStage(lowerKey);
  let upperPts = extractStage(upperKey);

  // Determine staging handoff time: prefer first upper-stage point where altitude > 20 km or speed > 4000 km/h,
  // or first staging/meco event time.
  let sepT = Infinity;
  const evs = (raw.events || []).concat(raw.events_withheld || []);
  for (const ev of evs) {
    if ((ev.key === 'stage_sep' || ev.key === 'meco') && isNum(ev.t) && ev.t > 40) {
      sepT = Math.min(sepT, ev.t);
    }
  }
// R6FIX BEGIN w01-compare-staging ICBpZiAoIWlzRmluaXRlKHNlcFQpICYmIHVwcGVyUHRzLmxlbmd0aCA+IDAgJiYgbG93ZXJQdHMubGVuZ3RoID4gMCkgewogICAgc2VwVCA9IGxvd2VyUHRzW2xvd2VyUHRzLmxlbmd0aCAtIDFdLnQ7CiAgfQo=
  if (!isFinite(sepT) && upperPts.length > 0 && lowerPts.length > 0) {
    const lMap = new Map();
    for (const p of lowerPts) { if (isNum(p.spd)) lMap.set(Math.round(p.t), p.spd); }
    for (const p of upperPts) {
      const ti = Math.round(p.t);
      if (ti >= 60 && isNum(p.spd) && lMap.has(ti) && Math.abs(p.spd - lMap.get(ti)) > 150) {
        sepT = p.t; break;
      }
    }
    if (!isFinite(sepT)) sepT = lowerPts[lowerPts.length - 1].t;
  }
// R6FIX END w01-compare-staging

  // V-06: For one-track rocket flights (e.g. Electron), split at sepT into Stage 1 and Stage 2 labels
  if (lowerKey === 'rocket' && !upperPts.length && lowerPts.length && isFinite(sepT)) {
    const s1 = [], s2 = [];
    for (const p of lowerPts) {
      if (p.t <= sepT) { p.stage = 'stage1'; s1.push(p); }
      else { p.stage = 'stage2'; s2.push(p); }
    }
    lowerPts = s1;
    upperPts = s2;
  }

  // Build primary combined track: lower up to sepT, upper after sepT (or whichever is available)
  const primary = [];
  if (lowerPts.length && upperPts.length) {
    for (const p of lowerPts) {
      if (p.t <= sepT) primary.push(p);
    }
    const lastLowerT = primary.length ? primary[primary.length - 1].t : -Infinity;
    for (const p of upperPts) {
      if (p.t > lastLowerT) primary.push(p);
    }
  } else if (upperPts.length) {
    for (const p of upperPts) primary.push(p);
  } else {
    for (const p of lowerPts) primary.push(p);
  }

  primary.sort((a, b) => a.t - b.t);
  if (primary.length < 2) return null;

  // Lightly smooth rendered altitude while preserving exact raw alt/spd for readouts
  const n = primary.length;
  const posArr = new Array(n);
  for (let i = 0; i < n; i++) {
    let sum = 0, cnt = 0;
    for (let k = Math.max(0, i - 2); k <= Math.min(n - 1, i + 2); k++) {
      sum += primary[k].alt;
      cnt++;
    }
    const smAlt = sum / cnt;
    const r = 1.0 + (smAlt * EXAG) / R_KM + 0.0012;
    posArr[i] = llToVec(primary[i].lat, primary[i].lon, r);
  }

  // Detached booster/stage1 tail after separation (for visual context)
  const detached = [];
  if (lowerPts.length && isFinite(sepT)) {
    for (const p of lowerPts) {
      if (p.t >= sepT - 2) {
        const r = 1.0 + (p.alt * EXAG) / R_KM + 0.0010;
        detached.push({ t: p.t, pos: llToVec(p.lat, p.lon, r) });
      }
    }
  }

  return {
    name: flight.name || meta.name || '',
    title: flight.title || meta.title || '',
    shortTitle: shortTitle(flight.title || meta.title || ''),
    family,
    site,
    azimuthDeg: isNum(meta.azimuth_deg) ? meta.azimuth_deg : 90,
    pts: primary,
    pos: posArr,
    detached,
    tMin: Math.max(0, primary[0].t),
    tMax: primary[n - 1].t,
  };
}

// Sample interpolated position, tangent, altitude, speed, and stage at mission time t
function sampleTrack(track, t) {
  if (!track || !track.pts.length) return null;
  const pts = track.pts;
  const pos = track.pos;
  const n = pts.length;
  if (t <= pts[0].t) {
    const dir = pos[1].clone().sub(pos[0]).normalize();
    return {
      idx: 0,
      pos: pos[0].clone(),
      dir,
      alt: pts[0].alt,
      spd: pts[0].spd,
      rawAlt: pts[0].rawAlt,
      rawSpd: pts[0].rawSpd,
      altClean: pts[0].altClean,
      spdClean: pts[0].spdClean,
      altStatus: pts[0].altStatus,
      spdStatus: pts[0].spdStatus,
      stage: pts[0].stage,
      ended: false,
    };
  }
  if (t >= pts[n - 1].t) {
    const dir = pos[n - 1].clone().sub(pos[n - 2]).normalize();
    return {
      idx: n - 1,
      pos: pos[n - 1].clone(),
      dir,
      alt: pts[n - 1].alt,
      spd: pts[n - 1].spd,
      rawAlt: pts[n - 1].rawAlt,
      rawSpd: pts[n - 1].rawSpd,
      altClean: pts[n - 1].altClean,
      spdClean: pts[n - 1].spdClean,
      altStatus: pts[n - 1].altStatus,
      spdStatus: pts[n - 1].spdStatus,
      stage: pts[n - 1].stage,
      ended: true,
    };
  }
  // Binary search
  let lo = 0, hi = n - 1;
  while (lo + 1 < hi) {
    const mid = (lo + hi) >> 1;
    if (pts[mid].t <= t) lo = mid; else hi = mid;
  }
  const dt = pts[hi].t - pts[lo].t;
  const f = dt > 1e-6 ? clamp((t - pts[lo].t) / dt, 0, 1) : 0;
  const p = pos[lo].clone().lerp(pos[hi], f);
  const i0 = Math.max(0, lo - 1);
  const i1 = Math.min(n - 1, hi + 1);
  const dir = pos[i1].clone().sub(pos[i0]).normalize();
  const near = f < 0.5 ? pts[lo] : pts[hi];
  const altClean = f < 1e-6 ? pts[lo].altClean : (f > 1 - 1e-6 ? pts[hi].altClean : (pts[lo].altClean && pts[hi].altClean));
  const spdClean = f < 1e-6 ? pts[lo].spdClean : (f > 1 - 1e-6 ? pts[hi].spdClean : (pts[lo].spdClean && pts[hi].spdClean));
  const rawAlt = (pts[lo].rawAlt !== null && pts[hi].rawAlt !== null)
    ? (pts[lo].rawAlt + (pts[hi].rawAlt - pts[lo].rawAlt) * f)
    : (f < 1e-6 ? pts[lo].rawAlt : (f > 1 - 1e-6 ? pts[hi].rawAlt : null));
  const rawSpd = (pts[lo].rawSpd !== null && pts[hi].rawSpd !== null)
    ? (pts[lo].rawSpd + (pts[hi].rawSpd - pts[lo].rawSpd) * f)
    : (f < 1e-6 ? pts[lo].rawSpd : (f > 1 - 1e-6 ? pts[hi].rawSpd : null));
  return {
    idx: hi,
    pos: p,
    dir,
    alt: pts[lo].alt + (pts[hi].alt - pts[lo].alt) * f,
    spd: pts[lo].spd + (pts[hi].spd - pts[lo].spd) * f,
    rawAlt,
    rawSpd,
    altClean,
    spdClean,
    altStatus: near.altStatus,
    spdStatus: near.spdStatus,
    stage: pts[lo].stage,
    ended: false,
  };
}

// Build a radial ribbon mesh along a 3D trajectory so arcs stay thick and bright on all GPUs
function buildRibbonMesh(positions, colorHex, width, opacity) {
  const n = positions.length;
  const verts = new Float32Array(n * 2 * 3);
  const indices = [];
  const up = new THREE.Vector3();
  const tang = new THREE.Vector3();
  const side = new THREE.Vector3();

  for (let i = 0; i < n; i++) {
    const p = positions[i];
    up.copy(p).normalize();
    if (i === 0) tang.copy(positions[1]).sub(p);
    else if (i === n - 1) tang.copy(p).sub(positions[n - 2]);
    else tang.copy(positions[i + 1]).sub(positions[i - 1]);
    if (tang.lengthSq() < 1e-12) tang.set(0, 1, 0);
    tang.normalize();
    side.crossVectors(tang, up);
    if (side.lengthSq() < 1e-10) side.set(1, 0, 0);
    side.normalize().multiplyScalar(width * 0.5);

    const k = i * 6;
    verts[k] = p.x - side.x;
    verts[k + 1] = p.y - side.y;
    verts[k + 2] = p.z - side.z;
    verts[k + 3] = p.x + side.x;
    verts[k + 4] = p.y + side.y;
    verts[k + 5] = p.z + side.z;

    if (i < n - 1) {
      const a = i * 2;
      indices.push(a, a + 1, a + 2, a + 1, a + 3, a + 2);
    }
  }

  const geo = new THREE.BufferGeometry();
  geo.setAttribute('position', new THREE.BufferAttribute(verts, 3));
  geo.setIndex(indices);
  const mat = new THREE.MeshBasicMaterial({
    color: colorHex,
    transparent: true,
    opacity,
    side: THREE.DoubleSide,
    depthWrite: false,
  });
  const mesh = new THREE.Mesh(geo, mat);
  mesh.renderOrder = 4;
  return mesh;
}

// Build a compact, recognizable 3D vehicle marker (rocket body + nosecone + engine glow + beacon)
function buildVehicleMarker(colorHex, cssHex, family) {
  const group = new THREE.Group();
  const isStarship = family === 'starship';
  const bodyColor = isStarship ? 0xdbe6f4 : 0xf1f5f9;
  const accentMat = new THREE.MeshStandardMaterial({
    color: colorHex,
    emissive: colorHex,
    emissiveIntensity: 0.55,
    metalness: 0.35,
    roughness: 0.35,
  });
  const bodyMat = new THREE.MeshStandardMaterial({
    color: bodyColor,
    metalness: isStarship ? 0.78 : 0.35,
    roughness: isStarship ? 0.28 : 0.45,
  });

  // Oriented along +Y in local space
  const body = new THREE.Mesh(new THREE.CylinderGeometry(0.0022, 0.0026, 0.014, 12), bodyMat);
  group.add(body);

  const nose = new THREE.Mesh(new THREE.ConeGeometry(0.0022, 0.0055, 12), accentMat);
  nose.position.y = 0.0097;
  group.add(nose);

  const band = new THREE.Mesh(new THREE.CylinderGeometry(0.0027, 0.0027, 0.0026, 12), accentMat);
  band.position.y = -0.0015;
  group.add(band);

  // Glowing exhaust plume cone pointing -Y
  const plumeMat = new THREE.MeshBasicMaterial({
    color: colorHex,
    transparent: true,
    opacity: 0.85,
    blending: THREE.AdditiveBlending,
    depthWrite: false,
  });
  const plume = new THREE.Mesh(new THREE.ConeGeometry(0.0032, 0.016, 10), plumeMat);
  plume.rotation.x = Math.PI;
  plume.position.y = -0.015;
  group.add(plume);

  // Crisp glowing beacon sprite for readability from orbital distance
  const beacon = new THREE.Sprite(
    new THREE.SpriteMaterial({
      map: glowTexture(cssHex),
      transparent: true,
      opacity: 0.92,
      blending: THREE.AdditiveBlending,
      depthWrite: false,
    })
  );
  beacon.scale.setScalar(0.036);
  beacon.renderOrder = 8;
  group.add(beacon);

  group.userData = { plume, beacon };
  return group;
}

class DualCompareGlobe {
  constructor() {
    this.stageEl = document.getElementById('compare-3d-stage');
    this.labelLayer = document.getElementById('compare-3d-labels');
    if (!this.stageEl) return;

    this.t = 150;
    this.tMin = 0;
    this.tMax = 600;
    this.playing = true;
    this.speed = 5;
    this.camMode = 'orbit';
    this.trackA = null;
    this.trackB = null;
    this.lastFrameMs = performance.now();
    this.disposed = false;

    this._initScene();
    this._bindControls();
    this._animate();
  }

  _initScene() {
    const w = Math.max(300, this.stageEl.clientWidth || 800);
    const h = Math.max(260, this.stageEl.clientHeight || 440);

    this.scene = new THREE.Scene();
    this.camera = new THREE.PerspectiveCamera(42, w / h, 0.002, 120);
    this.camera.position.set(0.3, 0.65, 1.55);

    this.renderer = new THREE.WebGLRenderer({
      antialias: true,
      alpha: false,
      powerPreference: 'high-performance',
    });
    this.renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    this.renderer.setSize(w, h, false);
    this.renderer.setClearColor(0x03060c, 1);
    this.renderer.toneMapping = THREE.ACESFilmicToneMapping;
    this.renderer.toneMappingExposure = 1.08;
    this.renderer.domElement.style.width = '100%';
    this.renderer.domElement.style.height = '100%';
    this.renderer.domElement.style.display = 'block';
    this.stageEl.appendChild(this.renderer.domElement);

    this.controls = new OrbitControls(this.camera, this.renderer.domElement);
    this.controls.enableDamping = true;
    this.controls.dampingFactor = 0.07;
    this.controls.minDistance = 1.04;
    this.controls.maxDistance = 4.2;
    this.controls.enablePan = false;
    // F-18: Plain wheel / one-finger swipe scrolls the page; Ctrl/Cmd + wheel zooms the globe
    this.controls.enableZoom = false;
    this.renderer.domElement.style.touchAction = 'pan-y';
    this.stageEl.addEventListener('wheel', (e) => {
      if (e.ctrlKey || e.metaKey) {
        this.controls.enableZoom = true;
      } else {
        this.controls.enableZoom = false;
        e.stopPropagation();
      }
    }, { capture: true, passive: true });
    this.includeTainted = false;

    // Lights for 3D vehicle meshes
    this.sunLight = new THREE.DirectionalLight(0xfff5e4, 2.2);
    this.sunLight.position.set(8, 5, 6);
    this.scene.add(this.sunLight);
    this.scene.add(new THREE.AmbientLight(0x6b8cc2, 0.75));

    // Earth + clouds + atmosphere (reusing shared shaders and NASA Earth textures)
    this.uSun = { value: new THREE.Vector3(0.75, 0.35, 0.55).normalize() };
    this.uAtmo = { value: 1.0 };
    const maskTex = createDefaultEarthMaskTexture();
    this.earthMat = createEarthMaterial(this.uSun, maskTex);
    const earth = new THREE.Mesh(new THREE.SphereGeometry(1, 96, 72), this.earthMat);
    earth.renderOrder = 0;
    this.scene.add(earth);

    this.cloudMat = createCloudMaterial(this.uSun);
    this.clouds = new THREE.Mesh(new THREE.SphereGeometry(1.0042, 72, 48), this.cloudMat);
    this.clouds.renderOrder = 1;
    this.scene.add(this.clouds);

    this.atmoMat = createAtmosphereMaterial(this.uSun, this.uAtmo);
    const atmo = new THREE.Mesh(new THREE.SphereGeometry(1.036, 72, 48), this.atmoMat);
    atmo.renderOrder = 2;
    this.scene.add(atmo);

    this._loadNasaEarth();
    this._makeGraticule();
    this._makeStars();

    this.flightGroup = new THREE.Group();
    this.scene.add(this.flightGroup);

    // Floating HTML labels for Flight A and Flight B
    this.labelA = document.createElement('div');
    this.labelA.className = 'c3d-tag c3d-tag-a';
    this.labelB = document.createElement('div');
    this.labelB.className = 'c3d-tag c3d-tag-b';
    if (this.labelLayer) {
      this.labelLayer.appendChild(this.labelA);
      this.labelLayer.appendChild(this.labelB);
    }

    // ResizeObserver for crisp desktop / split-screen / mobile framing
    this._onResize = () => {
      if (!this.stageEl || !this.renderer) return;
      const nw = Math.max(240, this.stageEl.clientWidth);
      const nh = Math.max(240, this.stageEl.clientHeight);
      this.camera.aspect = nw / nh;
      this.camera.updateProjectionMatrix();
      this.renderer.setSize(nw, nh, false);
    };
    if (typeof ResizeObserver !== 'undefined') {
      this._ro = new ResizeObserver(this._onResize);
      this._ro.observe(this.stageEl);
    }
    window.addEventListener('resize', this._onResize);
  }

  _loadNasaEarth() {
    const loader = new THREE.TextureLoader();
    const maxAniso = Math.min(8, this.renderer.capabilities.getMaxAnisotropy ? this.renderer.capabilities.getMaxAnisotropy() : 4);
    const cfg = (tex) => {
      tex.wrapS = THREE.RepeatWrapping;
      tex.wrapT = THREE.ClampToEdgeWrapping;
      tex.minFilter = THREE.LinearMipmapLinearFilter;
      tex.magFilter = THREE.LinearFilter;
      tex.anisotropy = maxAniso;
      tex.flipY = true;
      tex.needsUpdate = true;
      return tex;
    };
    const maxTexSize = (this.renderer.capabilities && this.renderer.capabilities.maxTextureSize) || 4096;
    const load4kFallback = () => {
      loader.load('/assets/earth/earth_day_4096.webp', (tex) => {
        this.earthMat.uniforms.uDayMap.value = cfg(tex);
        this.earthMat.uniforms.uHasDay.value = 1.0;
      }, undefined, () => {});
    };
    if (maxTexSize >= 8192) {
      loader.load('/assets/earth/earth_day_8192.webp', (tex) => {
        this.earthMat.uniforms.uDayMap.value = cfg(tex);
        this.earthMat.uniforms.uHasDay.value = 1.0;
      }, undefined, load4kFallback);
    } else {
      load4kFallback();
    }
    loader.load('/assets/earth/earth_night_2048.webp', (tex) => {
      this.earthMat.uniforms.uNightMap.value = cfg(tex);
      this.earthMat.uniforms.uHasNight.value = 1.0;
    }, undefined, () => {});
    loader.load('/assets/earth/earth_bump_2048.webp', (tex) => {
      this.earthMat.uniforms.uBumpMap.value = cfg(tex);
      this.earthMat.uniforms.uHasBump.value = 1.0;
    }, undefined, () => {});
  }

  _makeGraticule() {
    const pts = [];
    const r = 1.0012;
    const a = new THREE.Vector3();
    const b = new THREE.Vector3();
    for (let lon = -180; lon < 180; lon += 15) {
      for (let lat = -75; lat < 75; lat += 3) {
        llToVec(lat, lon, r, a);
        llToVec(lat + 3, lon, r, b);
        pts.push(a.x, a.y, a.z, b.x, b.y, b.z);
      }
    }
    for (let lat = -75; lat <= 75; lat += 15) {
      for (let lon = -180; lon < 180; lon += 3) {
        llToVec(lat, lon, r, a);
        llToVec(lat, lon + 3, r, b);
        pts.push(a.x, a.y, a.z, b.x, b.y, b.z);
      }
    }
    const geo = new THREE.BufferGeometry();
    geo.setAttribute('position', new THREE.BufferAttribute(new Float32Array(pts), 3));
    const lines = new THREE.LineSegments(
      geo,
      new THREE.LineBasicMaterial({ color: 0x4d76b8, transparent: true, opacity: 0.08, depthWrite: false })
    );
    this.scene.add(lines);
  }

  _makeStars() {
    const geo = new THREE.BufferGeometry();
    const mat = createStarfieldMaterial();
    const points = new THREE.Points(geo, mat);
    points.frustumCulled = false;
    this.scene.add(points);
    this._starsPts = points;

    fetch('/assets/stars_bsc2000.json')
      .then((r) => (r.ok ? r.json() : null))
      .then((data) => {
        if (!data || !Array.isArray(data.d) || data.d.length < 4) return;
        const d = data.d;
        const n = Math.floor(d.length / 4);
        const pos = new Float32Array(n * 3);
        const col = new Float32Array(n * 3);
        const sizes = new Float32Array(n);
        const R = 36;
        for (let i = 0; i < n; i++) {
          const ra = (d[4 * i] / 10) * DEG;
          const dec = (d[4 * i + 1] / 10) * DEG;
          const vmag = d[4 * i + 2] / 100;
          const tempK = d[4 * i + 3] * 50;
          const cd = Math.cos(dec);
          pos[3 * i] = R * cd * Math.cos(ra);
          pos[3 * i + 1] = R * Math.sin(dec);
          pos[3 * i + 2] = -R * cd * Math.sin(ra);
          const flux = Math.pow(10, -0.4 * (vmag - 1.5));
          const bright = clamp(0.18 + 0.95 * Math.pow(flux, 0.45), 0.16, 1.25);
          const [r, g, b] = kelvinToRgb(tempK);
          col[3 * i] = bright * r;
          col[3 * i + 1] = bright * g;
          col[3 * i + 2] = bright * b;
          sizes[i] = clamp(1.0 + 2.1 * Math.pow(flux, 0.36), 1.0, 3.8);
        }
        geo.setAttribute('position', new THREE.BufferAttribute(pos, 3));
        geo.setAttribute('color', new THREE.BufferAttribute(col, 3));
        geo.setAttribute('aSize', new THREE.BufferAttribute(sizes, 1));
        geo.computeBoundingSphere();
      })
      .catch(() => {});
  }

  _bindControls() {
    this.elClock = document.getElementById('c3d-clock');
    this.elPlay = document.getElementById('c3d-play');
    this.elScrub = document.getElementById('c3d-scrub');
    this.elScrubT0 = document.getElementById('c3d-t0');
    this.elScrubT1 = document.getElementById('c3d-t1');

    this.elNameA = document.getElementById('c3d-name-a');
    this.elSpdA = document.getElementById('c3d-spd-a');
    this.elAltA = document.getElementById('c3d-alt-a');
    this.elStgA = document.getElementById('c3d-stg-a');

    this.elNameB = document.getElementById('c3d-name-b');
    this.elSpdB = document.getElementById('c3d-spd-b');
    this.elAltB = document.getElementById('c3d-alt-b');
    this.elStgB = document.getElementById('c3d-stg-b');

    this.elDeltaSpd = document.getElementById('c3d-delta-spd');
    this.elDeltaAlt = document.getElementById('c3d-delta-alt');

    if (this.elPlay) {
      this.elPlay.addEventListener('click', () => {
        this.setPlaying(!this.playing);
      });
    }
    if (this.elScrub) {
      this.elScrub.addEventListener('input', () => {
        this.setTime(parseFloat(this.elScrub.value));
      });
    }

    document.querySelectorAll('[data-c3d-speed]').forEach((btn) => {
      btn.addEventListener('click', () => {
        this.setSpeed(parseFloat(btn.getAttribute('data-c3d-speed')) || 5);
      });
    });

    document.querySelectorAll('[data-c3d-cam]').forEach((btn) => {
      btn.addEventListener('click', () => {
        this.setCamera(btn.getAttribute('data-c3d-cam') || 'orbit');
      });
    });
  }

  _clearFlights() {
    while (this.flightGroup.children.length) {
      const obj = this.flightGroup.children[0];
      this.flightGroup.remove(obj);
      obj.traverse((o) => {
        if (o.geometry) o.geometry.dispose();
        if (o.material) {
          if (Array.isArray(o.material)) o.material.forEach((m) => m.dispose());
          else o.material.dispose();
        }
      });
    }
    this.activeMeshA = null;
    this.activeMeshB = null;
    this.markerA = null;
    this.markerB = null;
  }

  setFlights(flightA, flightB) {
    this._clearFlights();
    this.trackA = buildTrack(flightA);
    this.trackB = buildTrack(flightB);
    if (!this.trackA && !this.trackB) return;

    const maxA = this.trackA ? this.trackA.tMax : 0;
    const maxB = this.trackB ? this.trackB.tMax : 0;
    this.tMin = 0;
    this.tMax = Math.max(60, Math.ceil(Math.max(maxA, maxB)));
    this.t = Math.min(180, Math.round(this.tMax * 0.28));

    if (this.elScrub) {
      this.elScrub.min = String(this.tMin);
      this.elScrub.max = String(this.tMax);
      this.elScrub.value = String(this.t);
    }
    if (this.elScrubT0) this.elScrubT0.textContent = fmtClock(this.tMin);
    if (this.elScrubT1) this.elScrubT1.textContent = fmtClock(this.tMax);

    // Astronomical launch-date sun lighting + local satellite patch for Flight A launch site
    const refTrack = this.trackA || this.trackB;
    this.siteDirA = llToVec(refTrack.site.lat, refTrack.site.lon, 1.0);
    try {
      const refFlight = flightA || flightB;
      const sky = computeSkyForFlight(refFlight, this.t);
      this.uSun.value.set(sky.sun.dir.x, sky.sun.dir.y, sky.sun.dir.z).normalize();
      if (this.sunLight) this.sunLight.position.copy(this.uSun.value).multiplyScalar(12);
      if (this._starsPts) this._starsPts.rotation.y = sky.starfieldRotationY;
      const siteInfo = resolveSite(refTrack);
      const sKey = siteInfo && siteInfo.key;
      const rb = sKey && REG_SAT_BOUNDS[sKey];
      const b = sKey && PAD_SAT_BOUNDS[sKey];
      if (this.earthMat && this.earthMat.uniforms) {
        const loader = new THREE.TextureLoader();
        if (rb) {
          loader.load('/assets/pads/' + sKey + '_regional_2048.webp', (tex) => {
            tex.wrapS = THREE.ClampToEdgeWrapping;
            tex.wrapT = THREE.ClampToEdgeWrapping;
            tex.minFilter = THREE.LinearMipmapLinearFilter;
            tex.magFilter = THREE.LinearFilter;
            tex.flipY = true;
            tex.needsUpdate = true;
            this.earthMat.uniforms.uRegSatTex.value = tex;
            this.earthMat.uniforms.uRegBounds.value.set(rb.latMin * DEG, rb.latMax * DEG, rb.lonMin * DEG, rb.lonMax * DEG);
            this.earthMat.uniforms.uRegSatMix.value = 1.0;
          });
        } else {
          this.earthMat.uniforms.uRegSatMix.value = 0.0;
        }
        if (b) {
          loader.load('/assets/pads/' + sKey + '_sat_2048.webp', (tex) => {
            tex.wrapS = THREE.ClampToEdgeWrapping;
            tex.wrapT = THREE.ClampToEdgeWrapping;
            tex.minFilter = THREE.LinearMipmapLinearFilter;
            tex.magFilter = THREE.LinearFilter;
            tex.flipY = true;
            tex.needsUpdate = true;
            this.earthMat.uniforms.uPadSatTex.value = tex;
            this.earthMat.uniforms.uPadBounds.value.set(b.latMin * DEG, b.latMax * DEG, b.lonMin * DEG, b.lonMax * DEG);
            this.earthMat.uniforms.uPadSatMix.value = 1.0;
          });
        } else {
          this.earthMat.uniforms.uPadSatMix.value = 0.0;
        }
      }
    } catch (_) {
      const east = new THREE.Vector3().crossVectors(Y_AXIS, this.siteDirA);
      if (east.lengthSq() < 1e-8) east.set(0, 0, -1);
      east.normalize();
      this.uSun.value.copy(this.siteDirA).multiplyScalar(0.82).addScaledVector(east, 0.48).addScaledVector(Y_AXIS, 0.22).normalize();
    }
    this.sunLight.position.copy(this.uSun.value).multiplyScalar(12);

    // Pad rings
    const addPadRing = (site, colorHex) => {
      const dir = llToVec(site.lat, site.lon, 1.0);
      const ring = new THREE.Mesh(
        new THREE.RingGeometry(0.008, 0.0125, 32),
        new THREE.MeshBasicMaterial({ color: colorHex, transparent: true, opacity: 0.72, side: THREE.DoubleSide, depthWrite: false })
      );
      ring.position.copy(dir).multiplyScalar(1.0018);
      ring.quaternion.setFromUnitVectors(Z_AXIS, dir);
      ring.renderOrder = 3;
      this.flightGroup.add(ring);
    };
    if (this.trackA) addPadRing(this.trackA.site, COLOR_A);
    if (this.trackB) {
      const sameSite = this.trackA &&
        Math.abs(this.trackA.site.lat - this.trackB.site.lat) < 0.05 &&
        Math.abs(this.trackA.site.lon - this.trackB.site.lon) < 0.05;
      if (!sameSite) addPadRing(this.trackB.site, COLOR_B);
    }

    // Build preview arcs + dynamic active trails + 3D vehicle markers
    if (this.trackA) {
      this.flightGroup.add(buildRibbonMesh(this.trackA.pos, COLOR_A, 0.0042, 0.24));
      this.activeMeshA = buildRibbonMesh(this.trackA.pos, COLOR_A, 0.0088, 0.94);
      this.flightGroup.add(this.activeMeshA);
      if (this.trackA.detached.length > 2) {
        const dPos = this.trackA.detached.map((d) => d.pos);
        this.flightGroup.add(buildRibbonMesh(dPos, COLOR_A, 0.0028, 0.22));
      }
      this.markerA = buildVehicleMarker(COLOR_A, HEX_A, this.trackA.family);
      this.flightGroup.add(this.markerA);
      if (this.elNameA) this.elNameA.textContent = this.trackA.shortTitle;
      this.labelA.textContent = 'A: ' + this.trackA.shortTitle;
    }

    if (this.trackB) {
      this.flightGroup.add(buildRibbonMesh(this.trackB.pos, COLOR_B, 0.0042, 0.24));
      this.activeMeshB = buildRibbonMesh(this.trackB.pos, COLOR_B, 0.0088, 0.94);
      this.flightGroup.add(this.activeMeshB);
      if (this.trackB.detached.length > 2) {
        const dPos = this.trackB.detached.map((d) => d.pos);
        this.flightGroup.add(buildRibbonMesh(dPos, COLOR_B, 0.0028, 0.22));
      }
      this.markerB = buildVehicleMarker(COLOR_B, HEX_B, this.trackB.family);
      this.flightGroup.add(this.markerB);
      if (this.elNameB) this.elNameB.textContent = this.trackB.shortTitle;
      this.labelB.textContent = 'B: ' + this.trackB.shortTitle;
    }

    this._positionCameraForPreset(this.camMode, true);
    this._updateAtTime();
  }

  setPlaying(flag) {
    this.playing = !!flag;
    if (this.elPlay) {
      this.elPlay.textContent = this.playing ? 'Pause' : 'Play';
      this.elPlay.setAttribute('aria-pressed', this.playing ? 'true' : 'false');
    }
  }

  setSpeed(spd) {
    this.speed = spd;
    document.querySelectorAll('[data-c3d-speed]').forEach((btn) => {
      const on = parseFloat(btn.getAttribute('data-c3d-speed')) === spd;
      btn.classList.toggle('on', on);
      btn.setAttribute('aria-pressed', on ? 'true' : 'false');
    });
  }

  setCamera(mode) {
    this.camMode = mode;
    document.querySelectorAll('[data-c3d-cam]').forEach((btn) => {
      const on = btn.getAttribute('data-c3d-cam') === mode;
      btn.classList.toggle('on', on);
      btn.setAttribute('aria-pressed', on ? 'true' : 'false');
    });
    this._positionCameraForPreset(mode, true);
  }

  setTime(t) {
    this.t = clamp(t, this.tMin, this.tMax);
    if (this.elScrub) this.elScrub.value = String(this.t);
    this._updateAtTime();
  }

  _positionCameraForPreset(mode, snap) {
    const ref = this.trackA || this.trackB;
    if (!ref) return;
    const siteDir = llToVec(ref.site.lat, ref.site.lon, 1.0);
    const east = new THREE.Vector3().crossVectors(Y_AXIS, siteDir).normalize();
    const north = new THREE.Vector3().crossVectors(siteDir, east).normalize();
    const az = ref.azimuthDeg * DEG;
    const downrange = north.clone().multiplyScalar(Math.cos(az)).addScaledVector(east, Math.sin(az)).normalize();
    const side = new THREE.Vector3().crossVectors(downrange, siteDir).normalize();

    if (mode === 'orbit') {
      // Elevated orbital view framing launch site and both ascending arcs
      const midIdx = Math.min(ref.pos.length - 1, Math.floor(ref.pos.length * 0.34));
      const midPos = ref.pos[midIdx].clone();
      const target = midPos.clone().multiplyScalar(0.97);
      const camPos = siteDir.clone().multiplyScalar(1.24)
        .addScaledVector(downrange, 0.28)
        .addScaledVector(side, 0.32);
      if (snap) {
        this.camera.position.copy(camPos);
        this.controls.target.copy(target);
        this.controls.update();
      }
    } else if (mode === 'pad') {
      // Low-angle pad view looking up and downrange along the launch corridor
      const target = siteDir.clone().multiplyScalar(1.06).addScaledVector(downrange, 0.14);
      const camPos = siteDir.clone().multiplyScalar(1.035)
        .addScaledVector(downrange, -0.095)
        .addScaledVector(side, 0.085);
      if (snap) {
        this.camera.position.copy(camPos);
        this.controls.target.copy(target);
        this.controls.update();
      }
    } else if (mode === 'chase') {
      const sA = sampleTrack(this.trackA || this.trackB, this.t);
      if (sA) {
        const radial = sA.pos.clone().normalize();
        const right = new THREE.Vector3().crossVectors(sA.dir, radial).normalize();
        const camPos = sA.pos.clone()
          .addScaledVector(sA.dir, -0.14)
          .addScaledVector(radial, 0.075)
          .addScaledVector(right, 0.095);
        if (snap) {
          this.camera.position.copy(camPos);
          this.controls.target.copy(sA.pos);
          this.controls.update();
        } else {
          this.camera.position.lerp(camPos, 0.12);
          this.controls.target.lerp(sA.pos, 0.16);
        }
      }
    }
  }

  _updateMarker(marker, activeMesh, sample) {
    if (!marker || !sample) return;
    marker.position.copy(sample.pos);
    marker.quaternion.setFromUnitVectors(Y_AXIS, sample.dir);
    if (marker.userData && marker.userData.plume) {
      const active = sample.spd > 50 && !sample.ended;
      marker.userData.plume.visible = active;
      if (active) {
        const pulse = 0.88 + 0.24 * Math.sin(performance.now() * 0.025);
        marker.userData.plume.scale.set(1, pulse, 1);
      }
    }
    if (activeMesh && activeMesh.geometry) {
      const segs = Math.max(1, sample.idx);
      activeMesh.geometry.setDrawRange(0, segs * 6);
    }
  }

  _projectLabel(el, worldPos) {
    if (!el || !worldPos || !this.stageEl) return;
    // Check horizon occlusion against unit Earth sphere
    const camPos = this.camera.position;
    const toPt = worldPos.clone().sub(camPos);
    const len = toPt.length();
    const dir = toPt.divideScalar(len || 1);
    const b = camPos.dot(dir);
    const c = camPos.lengthSq() - 0.992;
    const disc = b * b - c;
    let occluded = false;
    if (disc > 0) {
      const hitT = -b - Math.sqrt(disc);
      if (hitT > 0 && hitT < len - 0.005) occluded = true;
    }
    const ndc = worldPos.clone().project(this.camera);
    if (occluded || ndc.z > 1 || ndc.x < -1.05 || ndc.x > 1.05 || ndc.y < -1.05 || ndc.y > 1.05) {
      el.style.opacity = '0';
      return;
    }
    const w = this.stageEl.clientWidth;
    const h = this.stageEl.clientHeight;
    const x = (ndc.x * 0.5 + 0.5) * w;
    const y = (-ndc.y * 0.5 + 0.5) * h;
    el.style.opacity = '1';
    el.style.transform = 'translate(' + Math.round(x) + 'px,' + Math.round(y) + 'px)';
  }

  _updateAtTime() {
    const sA = sampleTrack(this.trackA, this.t);
    const sB = sampleTrack(this.trackB, this.t);

    this._updateMarker(this.markerA, this.activeMeshA, sA);
    this._updateMarker(this.markerB, this.activeMeshB, sB);

    if (this.elClock) this.elClock.textContent = fmtClock(this.t);
    // T-01 & F-36: Never display a held, missing, or modelled value as a clean read.
    // With includeTainted clear, show '--' and no delta wherever a reading is not clean.
    // With includeTainted ticked, show the value tagged with its status (modelled/tainted) or '-- (missing)'.
    const r0 = (v) => Math.round(v + (v >= 0 ? 1e-9 : -1e-9));
    const r1 = (v) => Math.round((v + (v >= 0 ? 1e-9 : -1e-9)) * 10) / 10;
    const tagOf = (st) => st === 'model' ? 'modelled' : (st && st !== 'read' ? st : 'tainted');

    const showAltA = !!(sA && sA.rawAlt !== null && (this.includeTainted || sA.altClean));
    const showAltB = !!(sB && sB.rawAlt !== null && (this.includeTainted || sB.altClean));
    const showSpdA = !!(sA && sA.rawSpd !== null && (this.includeTainted || sA.spdClean));
    const showSpdB = !!(sB && sB.rawSpd !== null && (this.includeTainted || sB.spdClean));

    const dispSpdA = showSpdA ? r0(sA.rawSpd) : null;
    const dispSpdB = showSpdB ? r0(sB.rawSpd) : null;
    const dispAltA = showAltA ? r1(sA.rawAlt) : null;
    const dispAltB = showAltB ? r1(sB.rawAlt) : null;

    const fmtCardVal = (s, disp, rawVal, clean, st, digits, unit) => {
      if (disp !== null) {
        return fmtNum(disp, digits) + ' ' + unit + (clean ? '' : ' (' + tagOf(st) + ')');
      }
      if (s && this.includeTainted && rawVal === null) return '-- (missing)';
      return '--';
    };

    if (this.elSpdA) this.elSpdA.textContent = fmtCardVal(sA, dispSpdA, sA ? sA.rawSpd : null, sA ? sA.spdClean : false, sA ? sA.spdStatus : null, 0, 'km/h');
    if (this.elAltA) this.elAltA.textContent = fmtCardVal(sA, dispAltA, sA ? sA.rawAlt : null, sA ? sA.altClean : false, sA ? sA.altStatus : null, 1, 'km');
    if (this.elStgA) this.elStgA.textContent = sA ? stageLabel(sA.stage) : '--';

    if (this.elSpdB) this.elSpdB.textContent = fmtCardVal(sB, dispSpdB, sB ? sB.rawSpd : null, sB ? sB.spdClean : false, sB ? sB.spdStatus : null, 0, 'km/h');
    if (this.elAltB) this.elAltB.textContent = fmtCardVal(sB, dispAltB, sB ? sB.rawAlt : null, sB ? sB.altClean : false, sB ? sB.altStatus : null, 1, 'km');
    if (this.elStgB) this.elStgB.textContent = sB ? stageLabel(sB.stage) : '--';

    const dSpd = (dispSpdA !== null && dispSpdB !== null) ? (dispSpdB - dispSpdA) : null;
    const dAlt = (dispAltA !== null && dispAltB !== null) ? r1(dispAltB - dispAltA) : null;
    if (this.elDeltaSpd) this.elDeltaSpd.textContent = fmtDelta(dSpd, 0, 'km/h');
    if (this.elDeltaAlt) this.elDeltaAlt.textContent = fmtDelta(dAlt, 1, 'km');

    this._lastSampleA = sA;
    this._lastSampleB = sB;
  }

  setIncludeTainted(on) { this.includeTainted = !!on; this._updateAtTime(); }

  getState() {
    return {
      t: this.t,
      tMin: this.tMin,
      tMax: this.tMax,
      playing: this.playing,
      speed: this.speed,
      camMode: this.camMode,
      flightA: this.trackA ? this.trackA.name : null,
      flightB: this.trackB ? this.trackB.name : null,
      sampleA: this._lastSampleA ? { spd: this._lastSampleA.spd, alt: this._lastSampleA.alt, stage: this._lastSampleA.stage } : null,
      sampleB: this._lastSampleB ? { spd: this._lastSampleB.spd, alt: this._lastSampleB.alt, stage: this._lastSampleB.stage } : null,
    };
  }

  _animate() {
    if (this.disposed) return;
    requestAnimationFrame(() => this._animate());

    const now = performance.now();
    const dt = Math.min(0.1, (now - this.lastFrameMs) / 1000);
    this.lastFrameMs = now;

    if (this.playing && (this.trackA || this.trackB)) {
      this.t += dt * this.speed;
      if (this.t > this.tMax) this.t = this.tMin;
      if (this.elScrub) this.elScrub.value = String(this.t);
      this._updateAtTime();
    }

    if (this.camMode === 'chase') {
      this._positionCameraForPreset('chase', false);
    }

    if (this.clouds) this.clouds.rotation.y += dt * 0.0012;
    this.controls.update();
    this.camera.updateMatrixWorld();
    if (this.earthMat && this.earthMat.uniforms && this.earthMat.uniforms.uCamPos) {
      this.earthMat.uniforms.uCamPos.value.copy(this.camera.position);
    }
    if (this.cloudMat && this.cloudMat.uniforms && this.cloudMat.uniforms.uTime) {
      this.cloudMat.uniforms.uTime.value = now * 0.00008;
    }
    if (this.uAtmo) {
      const camAlt = Math.max(0, this.camera.position.length() - 1);
      const tAtmo = Math.max(0, Math.min(1, (camAlt - 0.008) / (0.18 - 0.008)));
      this.uAtmo.value = 0.35 + 0.65 * tAtmo * tAtmo * (3 - 2 * tAtmo);
    }
    this.renderer.render(this.scene, this.camera);

    if (this._lastSampleA) this._projectLabel(this.labelA, this._lastSampleA.pos);
    if (this._lastSampleB) this._projectLabel(this.labelB, this._lastSampleB.pos);
  }
}

const globe = new DualCompareGlobe();
window.__compare3d = globe;

window.addEventListener('compare:flights-ready', (ev) => {
  const detail = ev && ev.detail ? ev.detail : null;
  if (detail && detail.a && detail.b) {
    globe.setFlights(detail.a, detail.b);
  }
});

// If compare page already finished loading flights before this module initialized
if (window.__compareFlightsPair && window.__compareFlightsPair.a && window.__compareFlightsPair.b) {
  globe.setFlights(window.__compareFlightsPair.a, window.__compareFlightsPair.b);
}
