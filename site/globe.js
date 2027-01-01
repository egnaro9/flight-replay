// flightreplay viewer - three.js globe scene, trajectories and cinematic camera.
import * as THREE from 'three';
import { OrbitControls } from 'three/addons/OrbitControls.js?v=20261231n';
import { padLiftFor, saturnEarlyLift } from './pad_lift.js?v=20261231n';
import { AscentWake, ExhaustSmoke } from './wake.js?v=20261231n';
import { SimVehicleRig, computeAttitude, computeThrustAndPhase, getSoftTexture } from './sim_vehicles.js?v=20261231n';
import {
  createEarthMaterial,
  createCloudMaterial,
  createAtmosphereMaterial,
  createSkyDomeMaterial,
  PLUME_GRADE,
  ORBITAL_EXPOSURE,
  createStarfieldMaterial,
  createBloomMaterials,
} from './sim_shaders.js?v=20261231n';
import { buildEarthMaskTexture, createDefaultEarthMaskTexture, createDaylightEnvTexture, createSpaceEnvTexture } from './sim_textures.js?v=20261231n';
import { resolveShot, num as shotNum, applyScreenShift, rollUp } from './shots.js?v=20261231n';
import { SimVRController } from './sim_vr.js?v=20261231n';
import { computeSunForFlight, resolveSite } from './sim_sun.js?v=20261231n';
import { computeSkyForFlight, NAV_STARS, galacticToRaDec } from './sim_sky_ephemeris.js?v=20261231n';

const PAD_SAT_BOUNDS = {
  starbase: { latMin: 25.862275744, latMax: 26.132124256, lonMin: -97.291024256, lonMax: -97.021175744 },
  canaveral: { latMin: 28.428938248, latMax: 28.694861752, lonMin: -80.710361752, lonMax: -80.444438248 },
  vandenberg: { latMin: 34.498360698, latMax: 34.765839302, lonMin: -120.744339302, lonMax: -120.476860698 },
  mahia: { latMin: -39.395904218, latMax: -39.126095782, lonMin: 177.690766185, lonMax: 178.039233815 },
};

const REG_SAT_BOUNDS = {
  starbase: { latMin: 24.1972, latMax: 27.7972, lonMin: -98.9561, lonMax: -95.3561 },
  canaveral: { latMin: 26.7619, latMax: 30.3619, lonMin: -82.3774, lonMax: -78.7774 },
  vandenberg: { latMin: 32.8321, latMax: 36.4321, lonMin: -122.4106, lonMax: -118.8106 },
  mahia: { latMin: -41.059722907, latMax: -37.462277093, lonMin: 175.774194218, lonMax: 179.955805782 },
};

// BH-97: 60 to 80 km mid regional tier (about 30 to 40 m/px) between the 400 km regional and 27 km pad patches.
const MID_SAT_BOUNDS = {
  starbase: { latMin: 25.637255, latMax: 26.356745, lonMin: -97.410242, lonMax: -96.609758 },
  canaveral: { latMin: 28.200255, latMax: 28.919745, lonMin: -80.909584, lonMax: -80.090416 },
  mahia: { latMin: -39.509808, latMax: -38.970192, lonMin: 177.591637, lonMax: 178.288363 },
  vandenberg: { latMin: 34.200255, latMax: 34.919745, lonMin: -121.076831, lonMax: -120.203169 },
};

// BH-93: sharp RGBA inner tier (3 to 6 m/px, alpha = aerial coverage x border feather) over the 27 km patch.
const TIGHT_SAT_BOUNDS = {
  starbase: { latMin: 25.96, latMax: 26.03, lonMin: -97.19, lonMax: -97.12 },
  canaveral: { latMin: 28.525, latMax: 28.645, lonMin: -80.645, lonMax: -80.535 },
};
// F-34: first load fetches 1024px textures; the 2048px originals replace them after the first user interaction.
const _frUpgrades = [];
let _frUpgraded = false;
function frAfterInteraction(fn) {
  if (_frUpgraded) { fn(); return; }
  _frUpgrades.push(fn);
}
function frRunUpgrades() {
  if (_frUpgraded) return;
  _frUpgraded = true;
  for (const ev of ['pointerdown', 'wheel', 'keydown', 'touchstart']) window.removeEventListener(ev, frRunUpgrades);
  while (_frUpgrades.length) { try { _frUpgrades.shift()(); } catch (e) { /* an upgrade failure must never break the view */ } }
}
if (typeof window !== 'undefined') {
  for (const ev of ['pointerdown', 'wheel', 'keydown', 'touchstart']) window.addEventListener(ev, frRunUpgrades, { passive: true });
}
function frLoadProgressive(loader, url, onLoad, onError) {
  const lo = url.replace('_2048.webp', '_1024.webp');
  if (lo === url) { loader.load(url, onLoad, undefined, onError); return; }
  loader.load(lo, (tex) => {
    onLoad(tex);
    frAfterInteraction(() => loader.load(url, (hi) => onLoad(hi), undefined, () => {}));
  }, undefined, () => loader.load(url, onLoad, undefined, onError));
}
const PAD_ASSET_VER = '?v=20261231n';

// BH-93: pad-scale aerial tiles (+-1 km, about 1 m/px) centred on each launch pad, draped on the 3D pad terrain disc.
const PAD_GROUND = {
  starbase: { lat: 25.996, lon: -97.155 },
  slc40: { lat: 28.5619, lon: -80.5772 },
  lc39a: { lat: 28.6083, lon: -80.6041 },
  lc39b: { lat: 28.6272, lon: -80.6208 },
  lc36: { lat: 28.4696, lon: -80.5393 },
};
const PAD_GROUND_HALF_KM = 1.0;
function resolvePadGroundKey(site) {
  if (!site || !isNum(site.lat) || !isNum(site.lon)) return null;
  let best = null, bd = 1.5;
  for (const k of Object.keys(PAD_GROUND)) {
    const p = PAD_GROUND[k];
    const dy = (site.lat - p.lat) * 111.19, dx = (site.lon - p.lon) * 111.19 * Math.cos(p.lat * Math.PI / 180);
    const d = Math.hypot(dx, dy);
    if (d < bd) { bd = d; best = k; }
  }
  return best;
}

const EOX_S2_TILE_URL = 'https://tiles.maps.eox.at/wmts/1.0.0/s2cloudless-2024_3857/default/g/{z}/{y}/{x}.jpg';

const R_KM = 6371;
const REAL_STACK_H_KM = { starship: 0.121, falcon: 0.070, newglenn: 0.098, electron: 0.018, sls: 0.098, saturnv: 0.1106, shuttle: 0.05614, saturn1: 0.055, saturnib: 0.0683, gemini: 0.0332, atlascentaur: 0.033, h3: 0.063, pslv: 0.044, atlasv: 0.0583 };
const LIFTOFF_CLAMP_R = 1.00014;
const MARINE_GAIN = 1.0;
const DEG = Math.PI / 180;
const _vaporNose = new THREE.Vector3();
const TRAIL_N = 30;          // trail length in mission seconds
const SMOOTH_HALF = 4;       // render-only altitude smoothing: centred 9 s window, applied twice
const GAMMA_BLEND_S = 6;     // attitude-only: seconds used to ease from a carried flight-path angle to the next known one
const MODEL_DIM = 0.45;      // relative opacity of modelled-altitude spans
const R_COAST = 1.0008, R_GROUND = 1.0016;
const _lookM = new THREE.Matrix4();
const _lookQ = new THREE.Quaternion();
const Y_AXIS = new THREE.Vector3(0, 1, 0);
const Z_AXIS = new THREE.Vector3(0, 0, 1);

const isNum = (x) => typeof x === 'number' && isFinite(x);
const clamp = (x, a, b) => (x < a ? a : x > b ? b : x);
const smooth = (a, b, x) => { const t = clamp((x - a) / (b - a), 0, 1); return t * t * (3 - 2 * t); };

function mulberry32(a) {
  return function () {
    a |= 0; a = (a + 0x6d2b79f5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

function llToVec(lat, lon, out, r) {
  const la = lat * DEG, lo = lon * DEG, c = Math.cos(la), k = r || 1;
  return out.set(k * c * Math.cos(lo), k * Math.sin(la), -k * c * Math.sin(lo));
}

function hexVec(hex) {
  const n = parseInt(String(hex).slice(1), 16) || 0xffffff;
  return new THREE.Vector3(((n >> 16) & 255) / 255, ((n >> 8) & 255) / 255, (n & 255) / 255);
}

// Centred moving average inside each contiguous non-NaN run. The window shrinks
// symmetrically at run ends so the first and last sample of a run are preserved.
function smoothRuns(src, half) {
  const n = src.length, out = new Float32Array(n);
  let i = 0;
  while (i < n) {
    if (src[i] !== src[i]) { out[i] = NaN; i++; continue; }
    let j = i;
    while (j + 1 < n && src[j + 1] === src[j + 1]) j++;
    for (let k = i; k <= j; k++) {
      const h = Math.min(half, k - i, j - k);
      let sum = 0;
      for (let m = k - h; m <= k + h; m++) sum += src[m];
      out[k] = sum / (2 * h + 1);
    }
    i = j + 1;
  }
  return out;
}

function glowTexture() {
  const c = document.createElement('canvas');
  c.width = c.height = 128;
  const g = c.getContext('2d');
  const gr = g.createRadialGradient(64, 64, 0, 64, 64, 64);
  gr.addColorStop(0, 'rgba(255,255,255,1)');
  gr.addColorStop(0.1, 'rgba(255,255,255,0.9)');
  gr.addColorStop(0.28, 'rgba(255,255,255,0.32)');
  gr.addColorStop(0.6, 'rgba(255,255,255,0.07)');
  gr.addColorStop(1, 'rgba(255,255,255,0)');
  g.fillStyle = gr;
  g.fillRect(0, 0, 128, 128);
  const t = new THREE.CanvasTexture(c);
  t.colorSpace = THREE.SRGBColorSpace;
  return t;
}

function diamondTexture() {
  const c = document.createElement('canvas');
  c.width = c.height = 64;
  const g = c.getContext('2d');
  g.strokeStyle = '#fff'; g.lineWidth = 5; g.lineJoin = 'miter';
  g.beginPath(); g.moveTo(32, 6); g.lineTo(58, 32); g.lineTo(32, 58); g.lineTo(6, 32); g.closePath(); g.stroke();
  g.fillStyle = 'rgba(255,255,255,0.9)';
  g.beginPath(); g.arc(32, 32, 5, 0, Math.PI * 2); g.fill();
  const t = new THREE.CanvasTexture(c);
  t.colorSpace = THREE.SRGBColorSpace;
  return t;
}

// ---- screen-space ribbon (fat line) --------------------------------------

const RIBBON_VS = `
attribute vec3 other;
attribute float side;
attribute float alpha;
attribute float dash;
uniform vec2 uRes;
uniform float uPr;
uniform float uWidth;
varying float vA;
varying float vS;
varying float vD;
void main() {
  vec4 a = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
  vec4 b = projectionMatrix * modelViewMatrix * vec4(other, 1.0);
  vec2 sa = a.xy / max(a.w, 1e-5) * uRes;
  vec2 sb = b.xy / max(b.w, 1e-5) * uRes;
  vec2 d = sb - sa;
  float l = length(d);
  d = l > 1e-4 ? d / l : vec2(1.0, 0.0);
  if (abs(side) > 1.5) d = -d;
  float s = sign(side);
  vec2 n = vec2(-d.y, d.x);
  a.xy += n * s * (uWidth * uPr * 0.5) / uRes * a.w;
  gl_Position = a;
  vA = alpha;
  vS = s;
  vD = dash;
}`;

// Modelled spans (vD = 1): continuous line at reduced opacity plus a fine
// screen-space dot pattern (3 px cells), so it reads as "estimated".
const RIBBON_FS = `
uniform vec3 uColor;
uniform float uOpacity;
uniform float uPr;
varying float vA;
varying float vS;
varying float vD;
void main() {
  float x = abs(vS);
  float core = 1.0 - smoothstep(0.16, 0.42, x);
  float halo = (1.0 - x) * (1.0 - x);
  float a = vA * uOpacity;
  if (vD > 0.5) {
    vec2 c = floor(gl_FragCoord.xy / (3.0 * uPr));
    a *= 0.38 + 0.30 * mod(c.x + c.y, 2.0);
  }
  vec3 col = uColor * (core * 0.9 + halo * 0.45) * a + vec3(1.0) * core * a * 0.28;
  gl_FragColor = vec4(col, 1.0);
}`;

function makeRibbon(nSeg, colorVec, width, shared) {
  const pos = new Float32Array(nSeg * 12), oth = new Float32Array(nSeg * 12);
  const side = new Float32Array(nSeg * 4), alpha = new Float32Array(nSeg * 4), dash = new Float32Array(nSeg * 4);
  const idx = nSeg * 4 > 65535 ? new Uint32Array(nSeg * 6) : new Uint16Array(nSeg * 6);
  for (let s = 0; s < nSeg; s++) {
    const v = s * 4, k = s * 6;
    side[v] = 1; side[v + 1] = -1; side[v + 2] = 2; side[v + 3] = -2;
    idx[k] = v; idx[k + 1] = v + 1; idx[k + 2] = v + 2;
    idx[k + 3] = v + 2; idx[k + 4] = v + 1; idx[k + 5] = v + 3;
  }
  const geo = new THREE.BufferGeometry();
  const aPos = new THREE.BufferAttribute(pos, 3), aOth = new THREE.BufferAttribute(oth, 3);
  const aAl = new THREE.BufferAttribute(alpha, 1), aDash = new THREE.BufferAttribute(dash, 1);
  geo.setAttribute('position', aPos);
  geo.setAttribute('other', aOth);
  geo.setAttribute('side', new THREE.BufferAttribute(side, 1));
  geo.setAttribute('alpha', aAl);
  geo.setAttribute('dash', aDash);
  geo.setIndex(new THREE.BufferAttribute(idx, 1));
  const mat = new THREE.ShaderMaterial({
    uniforms: { uRes: shared.res, uPr: shared.pr, uWidth: { value: width }, uColor: { value: colorVec }, uOpacity: { value: 1 } },
    vertexShader: RIBBON_VS, fragmentShader: RIBBON_FS,
    transparent: true, depthWrite: false, blending: THREE.AdditiveBlending, side: THREE.DoubleSide,
  });
  const mesh = new THREE.Mesh(geo, mat);
  mesh.frustumCulled = false;
  let dashDirty = true;
  return {
    mesh, geo,
    set(s, ax, ay, az, bx, by, bz, a0, a1, dsh) {
      const o = s * 12, q = s * 4;
      pos[o] = pos[o + 3] = ax; pos[o + 1] = pos[o + 4] = ay; pos[o + 2] = pos[o + 5] = az;
      pos[o + 6] = pos[o + 9] = bx; pos[o + 7] = pos[o + 10] = by; pos[o + 8] = pos[o + 11] = bz;
      oth[o] = oth[o + 3] = bx; oth[o + 1] = oth[o + 4] = by; oth[o + 2] = oth[o + 5] = bz;
      oth[o + 6] = oth[o + 9] = ax; oth[o + 7] = oth[o + 10] = ay; oth[o + 8] = oth[o + 11] = az;
      alpha[q] = alpha[q + 1] = a0; alpha[q + 2] = alpha[q + 3] = a1;
      const d = dsh ? 1 : 0;
      if (dash[q] !== d) { dash[q] = dash[q + 1] = dash[q + 2] = dash[q + 3] = d; dashDirty = true; }
    },
    commit() {
      aPos.needsUpdate = true; aOth.needsUpdate = true; aAl.needsUpdate = true;
      if (dashDirty) { aDash.needsUpdate = true; dashDirty = false; }
    },
  };
}

// scratch vectors
const _a = new THREE.Vector3(), _b = new THREE.Vector3(), _p = new THREE.Vector3(), _dir = new THREE.Vector3();
const _e = new THREE.Vector3(), _n = new THREE.Vector3(), _fw = new THREE.Vector3(), _t = new THREE.Vector3();
const _tgt = new THREE.Vector3(), _up = new THREE.Vector3(), _f = new THREE.Vector3(), _r = new THREE.Vector3();
const _c = new THREE.Vector3(), _look = new THREE.Vector3(), _v = new THREE.Vector3();
const _shakeLook = new THREE.Vector3(), _simPos = new THREE.Vector3(), _simNext = new THREE.Vector3(), _simCamTgt = new THREE.Vector3(), _simLookTgt = new THREE.Vector3(), _simUpTgt = new THREE.Vector3();
const _folAtt = { nose: new THREE.Vector3(), right: new THREE.Vector3(), up: new THREE.Vector3(), fwdH: new THREE.Vector3(), back: new THREE.Vector3() };
const _shotC = new THREE.Vector3(), _shotD = new THREE.Vector3(), _shotTmp = { f: new THREE.Vector3(), r: new THREE.Vector3(), u: new THREE.Vector3(), asp: 1.78 };
const _skyCol = new THREE.Color(), _spaceCol = new THREE.Color(0x04060b), _twilightCol = new THREE.Color(0x0b1d45), _dayCol = new THREE.Color(0x2563a8);

// BH-66: rig altitude (km) for the sim cameras from the render altitude (km, before exaggeration).
// Slope is the exaggeration below SIM_ALT_KEEP_KM, blends smoothly to 1 by SIM_ALT_BLEND_KM, then stays 1.
// BH-81: the sim vehicle is drawn ~126x oversize, so at 1:1 the Earth below a 15 km tall stack barely moves (the
// camera sat ~57 km up at T+56 while the real stage was at 7 km, 0.4 percent per second of apparent range change
// against about 4 percent in the real webcast). Keep the readable exaggerated climb through the whole troposphere
// and stratosphere ascent (to 16 km real, Max Q and beyond) and only then blend down to 1:1 by 56 km.
const SIM_ALT_KEEP_KM = 16, SIM_ALT_BLEND_KM = 56;
function simRigAltKm(a, ex) {
  if (a <= SIM_ALT_KEEP_KM) return ex * a;
  const w = SIM_ALT_BLEND_KM - SIM_ALT_KEEP_KM;
  const u = Math.min(1, (a - SIM_ALT_KEEP_KM) / w);
  const g = u - u * u * u + 0.5 * u * u * u * u;
  return ex * SIM_ALT_KEEP_KM + (a - SIM_ALT_KEEP_KM) + (ex - 1) * w * g;
}

function occluded(cam, p) {
  // true when the segment camera -> p passes through the Earth
  const dx = p.x - cam.x, dy = p.y - cam.y, dz = p.z - cam.z;
  const a = dx * dx + dy * dy + dz * dz;
  const b = 2 * (cam.x * dx + cam.y * dy + cam.z * dz);
  const c = cam.x * cam.x + cam.y * cam.y + cam.z * cam.z - 0.996 * 0.996;
  const disc = b * b - 4 * a * c;
  if (disc <= 0 || a <= 0) return false;
  const t = (-b - Math.sqrt(disc)) / (2 * a);
  return t > 0 && t < 1;
}

export class Globe {
  constructor(container, labelLayer) {
    this.container = container;
    this.labelLayer = labelLayer;
    this.exag = 6;
    this.mode = 'cine';
    this.onMode = null;
    this.camMode = 'globe';
    this.padTelephoto = true;
    this._padFov = 48;
    this.onCamMode = null;
    this.simRig = null;
    this.simInfo = null;
    this.simCamPos = new THREE.Vector3();
    this.simCamLook = new THREE.Vector3();
    this.simCamUp = new THREE.Vector3(0, 1, 0);
    this.F = null;
    this.tvs = [];
    this.ems = [];
    this.trackVisible = true;
    this.trackGroup = null;
    this.w = 1; this.h = 1;

    const renderer = new THREE.WebGLRenderer({ antialias: true, powerPreference: 'high-performance', preserveDrawingBuffer: true });
    renderer.setClearColor(0x03050a, 1);
    renderer.toneMapping = THREE.ACESFilmicToneMapping;
    renderer.toneMappingExposure = 1.12;
    renderer.outputColorSpace = THREE.SRGBColorSpace;
    renderer.xr.enabled = true;
    renderer.shadowMap.enabled = true;
    renderer.shadowMap.type = THREE.PCFShadowMap;
    this.renderer = renderer;
    container.appendChild(renderer.domElement);

    this.scene = new THREE.Scene();
    // Procedural sky-to-horizon daylight & orbital space PMREM environments for realistic metallic reflections
    this.envDay = null;
    this.envSpace = null;
    try {
      const pmrem = new THREE.PMREMGenerator(renderer);
      const dayTex = createDaylightEnvTexture();
      const spaceTex = createSpaceEnvTexture();
      this.envDay = pmrem.fromEquirectangular(dayTex).texture;
      this.envSpace = pmrem.fromEquirectangular(spaceTex).texture;
      this.scene.environment = this.envDay;
      if ('environmentIntensity' in this.scene) this.scene.environmentIntensity = 1.15;
      dayTex.dispose();
      spaceTex.dispose();
      pmrem.dispose();
    } catch (_) {}
    this.camera = new THREE.PerspectiveCamera(40, 1, 0.001, 200);
    this.camera.position.set(0, 0, 3);
    this._lastState = null;
    this.vr = new SimVRController(renderer, this.scene, this.camera, container);
    this.vr.onFrame = () => { if (this._lastState) this.update(this._lastState); };

    this.shared = { res: { value: new THREE.Vector2(1, 1) }, pr: { value: 1 } };
    this.texGlow = glowTexture();
    this.texDiamond = diamondTexture();

    this._makeStars();
    this._makeEarth();
    this._makeHeavenlyBodies();
    this._makeGraticule();
    this._makeSite();
    this._makeSimAtmosphere();
    this._initBloom();
    this.flightGroup = new THREE.Group();
    this.scene.add(this.flightGroup);

    // camera state
    this.siteDir = new THREE.Vector3(1, 0, 0);
    this.az = 90 * DEG;
    this.lastP = new THREE.Vector3(1, 0, 0);
    this.sTgt = new THREE.Vector3(1, 0, 0);
    this.sFwd = new THREE.Vector3(0, 0, -1);
    this.sUp = new THREE.Vector3(1, 0, 0);
    this.sCam = new THREE.Vector3(1.05, 0, 0);
    this.sDist = 0.06;
    this.sPull = 0;            // 0 = chase shot, 1 = pulled back to frame site -> vehicle
    this.upperTv = null;
    this.secoT = Infinity;
    this.kickV = 0;
    this._snap = true;
    this.ret = 1;
    this.retDur = 1.3;
    this.fromPos = new THREE.Vector3(); this.fromLook = new THREE.Vector3(); this.fromUp = new THREE.Vector3(0, 1, 0);
    this.shift = new THREE.Vector2(); this.shiftTarget = new THREE.Vector2();
    this._shiftInit = false;

    const controls = new OrbitControls(this.camera, renderer.domElement);
    controls.enableDamping = true;
    controls.dampingFactor = 0.08;
    controls.rotateSpeed = 0.6;
    controls.zoomSpeed = 0.8;
    controls.minDistance = 0.01;
    controls.maxDistance = 120; // v9: zoom out far enough to frame Earth + Moon/ISS context
    controls.target.set(0, 0, 0);
    controls.saveState();
    controls.addEventListener('start', () => {
      if (this.mode === 'cine') this._enterFree();
      // v9: user drag takes over from any Look At sky jump
      if (this._lookTarget) { this._lookTarget = null; this._lookZoom = 1; }
    });
    this._initRoam();
    this._telFirstPos = new THREE.Vector3();
    this._telFirstQuat = new THREE.Quaternion();
    this._sepPrev = 0;
    this._lastSimT = -9999;
    this._lastValidAltF = null;
    this._lastValidAltFT = -9999;
    this._lastValidSpdF = null;
    this._lastValidSpdFT = -9999;
    this._initUserDrag();
    // BH-57: in GLOBE the wheel uses the same dolly as the + and - buttons. OrbitControls' own wheel dolly
    // jumped straight to the 1.003 surface guard in one notch and left the orbit target behind.
    renderer.domElement.addEventListener('wheel', (e) => {
      if (this.camMode !== 'globe') return;
      e.preventDefault();
      e.stopImmediatePropagation();
      if (!e.deltaY || this._zoomIsLocked()) return;
      this.setViewZoom(e.deltaY < 0 ? 1.15 : 1 / 1.15);
    }, { passive: false, capture: true });
    this.controls = controls;

    this.resize();
  }

  // ------------------------------------------------------------ static scene

  _makeStars() {
    // Convert effective star color temperature (Kelvin) to linear RGB (Tanner Helland / blackbody fit)
    const kelvinToRgb = (K) => {
      const t = clamp(K, 2400, 30000) / 100;
      let r, g, b;
      if (t <= 66) {
        r = 1.0;
        g = clamp((99.4708 * Math.log(t) - 161.1196) / 255, 0, 1);
        b = t <= 19 ? 0 : clamp((138.5177 * Math.log(t - 10) - 305.0448) / 255, 0, 1);
      } else {
        r = clamp((329.6987 * Math.pow(t - 60, -0.1332)) / 255, 0, 1);
        g = clamp((288.1222 * Math.pow(t - 60, -0.0755)) / 255, 0, 1);
        b = 1.0;
      }
      // Subtle desaturation toward natural astronomical visual appearance
      return [0.22 + 0.78 * r, 0.22 + 0.78 * g, 0.22 + 0.78 * b];
    };

    const geo = new THREE.BufferGeometry();
    // Placeholder buffer until real 2,000-star Yale Bright Star Catalog JSON resolves
    geo.setAttribute('position', new THREE.BufferAttribute(new Float32Array(3), 3));
    geo.setAttribute('color', new THREE.BufferAttribute(new Float32Array(3), 3));
    geo.setAttribute('aSize', new THREE.BufferAttribute(new Float32Array(1), 1));

    this.starsMat = createStarfieldMaterial();
    const pts = new THREE.Points(geo, this.starsMat);
    pts.frustumCulled = false;
    pts.renderOrder = -3;
    this.scene.add(pts);
    this._starsPts = pts;

    fetch('./assets/stars_bsc2000.json')
      .then((r) => (r.ok ? r.json() : null))
      .then((cat) => {
        if (!cat || !Array.isArray(cat.d) || cat.d.length < 4) return;
        const d = cat.d;
        const N = Math.floor(d.length / 4);
        const pos = new Float32Array(N * 3);
        const col = new Float32Array(N * 3);
        const sizes = new Float32Array(N);
        const R = 72;
        for (let i = 0; i < N; i++) {
          const ra = (d[4 * i] / 10) * DEG;
          const dec = (d[4 * i + 1] / 10) * DEG;
          const mag = d[4 * i + 2] / 100;
          const tempK = d[4 * i + 3] * 50;
          const cd = Math.cos(dec);
          pos[3 * i] = R * cd * Math.cos(ra);
          pos[3 * i + 1] = R * Math.sin(dec);
          pos[3 * i + 2] = -R * cd * Math.sin(ra);

          // Pogson flux mapping compressed gently for display dynamic range
          const flux = Math.pow(10, -0.32 * (mag + 1.5));
          const bright = clamp(0.18 + 1.05 * Math.pow(flux, 0.45), 0.16, 1.35);
          const [r, g, b] = kelvinToRgb(tempK);
          col[3 * i] = bright * r;
          col[3 * i + 1] = bright * g;
          col[3 * i + 2] = bright * b;
          // Brightest stars (Sirius, Rigel, Vega, Betelgeuse) stand out crisply
          sizes[i] = clamp(1.05 + 2.4 * Math.pow(flux, 0.38), 1.0, 4.2);
        }
        geo.setAttribute('position', new THREE.BufferAttribute(pos, 3));
        geo.setAttribute('color', new THREE.BufferAttribute(col, 3));
        geo.setAttribute('aSize', new THREE.BufferAttribute(sizes, 1));
        geo.computeBoundingSphere();
      })
      .catch(() => {});
  }

  _makeHeavenlyBodies() {
    // Procedural lunar albedo map (maria basins + highland crater micro-contrast, zero external files)
    const cw = 512, ch = 256;
    const canvas = document.createElement('canvas');
    canvas.width = cw;
    canvas.height = ch;
    const ctx = canvas.getContext('2d');
    const img = ctx.createImageData(cw, ch);
    const data = img.data;
    const hash2 = (x, y) => {
      const h = Math.sin(x * 127.1 + y * 311.7) * 43758.5453123;
      return h - Math.floor(h);
    };
    const vnoise = (x, y) => {
      const xi = Math.floor(x), yi = Math.floor(y);
      const xf = x - xi, yf = y - yi;
      const u = xf * xf * (3 - 2 * xf), v = yf * yf * (3 - 2 * yf);
      const a = hash2(xi, yi), b = hash2(xi + 1, yi);
      const c = hash2(xi, yi + 1), d = hash2(xi + 1, yi + 1);
      return a + (b - a) * u + (c - a) * v + (a - b - c + d) * u * v;
    };
    for (let j = 0; j < ch; j++) {
      const lat = (j / (ch - 1) - 0.5) * Math.PI;
      const cl = Math.cos(lat);
      for (let i = 0; i < cw; i++) {
        const lon = (i / cw) * Math.PI * 2;
        const sx = cl * Math.cos(lon) * 3.2;
        const sy = Math.sin(lat) * 3.2;
        const sz = cl * Math.sin(lon) * 3.2;
        const n1 = vnoise(sx + 4.1, sy + sz + 2.3);
        const n2 = vnoise(sx * 2.7 + 9.2, sy * 2.7 - sz * 1.9 + 5.7);
        const n3 = vnoise(sx * 7.5 + 1.4, sy * 7.5 + sz * 6.3 + 8.1);
        const maria = smooth(0.36, 0.62, n1 * 0.72 + n2 * 0.28);
        const base = 0.36 + 0.44 * maria + 0.14 * (n3 - 0.5);
        const v = clamp(base, 0.22, 0.92);
        const idx = (j * cw + i) * 4;
        data[idx] = Math.round(v * 242);
        data[idx + 1] = Math.round(v * 238);
        data[idx + 2] = Math.round(v * 230);
        data[idx + 3] = 255;
      }
    }
    ctx.putImageData(img, 0, 0);
    const moonTex = new THREE.CanvasTexture(canvas);
    moonTex.colorSpace = THREE.SRGBColorSpace;
    moonTex.wrapS = THREE.RepeatWrapping;
    moonTex.wrapT = THREE.ClampToEdgeWrapping;

    this._moonDir = new THREE.Vector3(-0.7, 0.3, 0.6).normalize();
    this._moonMat = new THREE.ShaderMaterial({
      uniforms: {
        uSun: this.uSun,
        uTex: { value: moonTex },
        uOpacity: { value: 1.0 },
      },
      vertexShader: `
        varying vec2 vUv;
        varying vec3 vWorldNormal;
        void main() {
          vUv = uv;
          vWorldNormal = normalize(mat3(modelMatrix) * normal);
          gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
        }
      `,
      fragmentShader: `
        uniform vec3 uSun;
        uniform sampler2D uTex;
        uniform float uOpacity;
        varying vec2 vUv;
        varying vec3 vWorldNormal;
        void main() {
          vec3 N = normalize(vWorldNormal);
          vec3 L = normalize(uSun);
          float ndl = dot(N, L);
          // Soft lunar regolith opposition / Lommel-Seeliger-like shading
          float lit = smoothstep(-0.04, 0.08, ndl) * pow(max(ndl, 0.0), 0.72);
          vec3 albedo = texture2D(uTex, vUv).rgb;
          vec3 sunTint = vec3(1.04, 1.01, 0.96);
          vec3 earthshine = vec3(0.032, 0.042, 0.062) * (1.0 - smoothstep(-0.15, 0.15, ndl));
          vec3 col = albedo * (lit * 1.45 * sunTint + earthshine);
          gl_FragColor = vec4(col, uOpacity);
          #include <tonemapping_fragment>
          #include <colorspace_fragment>
        }
      `,
      transparent: true,
      depthWrite: false,
      depthTest: true,
      toneMapped: true,
    });
    // ~1.15 deg apparent angular diameter at R = 60 (radius = 60 * tan(0.575 deg) = 0.602)
    this._moonMesh = new THREE.Mesh(new THREE.SphereGeometry(0.602, 40, 28), this._moonMat);
    this._moonMesh.frustumCulled = false;
    this._moonMesh.renderOrder = -3;
    this._moonMesh.position.copy(this._moonDir).multiplyScalar(60);
    this.scene.add(this._moonMesh);

    // 7 planets (Mercury, Venus, Mars, Jupiter, Saturn, Uranus, Neptune) on sky dome
    const pGeo = new THREE.BufferGeometry();
    pGeo.setAttribute('position', new THREE.BufferAttribute(new Float32Array(7 * 3), 3));
    pGeo.setAttribute('color', new THREE.BufferAttribute(new Float32Array(7 * 3), 3));
    pGeo.setAttribute('aSize', new THREE.BufferAttribute(new Float32Array(7), 1));
    this._makeMilkyWay();
    this._makeIssOrbit();
    this.planetsMat = createStarfieldMaterial();
    this._planetsPts = new THREE.Points(pGeo, this.planetsMat);
    this._planetsPts.frustumCulled = false;
    this._planetsPts.renderOrder = -3;
    this.scene.add(this._planetsPts);
  }


  // ------------------------------------------------------------ v9 sky polish

  _makeMilkyWay() {
    // Procedural equirectangular Milky Way band in the fixed J2000 celestial frame
    // (same frame as stars_bsc2000.json), rotated each update by starfieldRotationY(GMST).
    const W = 1024, H = 512;
    const canvas = document.createElement('canvas');
    canvas.width = W; canvas.height = H;
    const ctx = canvas.getContext('2d');
    const img = ctx.createImageData(W, H);
    const data = img.data;
    const D = Math.PI / 180;
    const hash2 = (x, y) => { const h = Math.sin(x * 127.1 + y * 311.7) * 43758.5453123; return h - Math.floor(h); };
    const vn = (x, y) => {
      const xi = Math.floor(x), yi = Math.floor(y), xf = x - xi, yf = y - yi;
      const u = xf * xf * (3 - 2 * xf), v = yf * yf * (3 - 2 * yf);
      const a = hash2(xi, yi), b = hash2(xi + 1, yi), c = hash2(xi, yi + 1), d = hash2(xi + 1, yi + 1);
      return a + (b - a) * u + (c - a) * v + (a - b - c + d) * u * v;
    };
    const fbm = (x, y) => 0.55 * vn(x, y) + 0.3 * vn(x * 2.3 + 5.1, y * 2.3 + 1.7) + 0.15 * vn(x * 5.1 + 9.3, y * 5.1 + 3.9);
    // Galactic basis in globe celestial coords: globe = (Xeq, Zeq, -Yeq)
    const eq2g = (ra, dec) => { const cd = Math.cos(dec); return [cd * Math.cos(ra), Math.sin(dec), -cd * Math.sin(ra)]; };
    const GZ = eq2g(192.85948 * D, 27.12825 * D);
    const GX = eq2g(266.405 * D, -28.936 * D);
    for (let j = 0; j < H; j++) {
      const dec = (0.5 - (j + 0.5) / H) * Math.PI;
      const cd = Math.cos(dec);
      for (let i = 0; i < W; i++) {
        const ra = ((i + 0.5) / W) * Math.PI * 2;
        const px = cd * Math.cos(ra), py = Math.sin(dec), pz = -cd * Math.sin(ra);
        const gz = px * GZ[0] + py * GZ[1] + pz * GZ[2];
        const gx = px * GX[0] + py * GX[1] + pz * GX[2];
        const gyv = GX[1] * GZ[2] - GX[2] * GZ[1], gyv2 = GX[2] * GZ[0] - GX[0] * GZ[2], gyv3 = GX[0] * GZ[1] - GX[1] * GZ[0];
        const gy = px * gyv + py * gyv2 + pz * gyv3;
        const b = Math.asin(clamp(gz, -1, 1)) / D;          // galactic latitude deg
        let l = Math.atan2(gy, gx) / D; if (l < 0) l += 360; // galactic longitude deg
        const lc = Math.cos(l * D);
        // Broad diffuse band, wider and brighter toward the Galactic Center bulge
        const width = 7.5 + 6.0 * Math.pow(Math.max(0, lc), 2.0) * (lc > 0 ? 1 : 0.35);
        let band = Math.exp(-0.5 * (b / width) * (b / width));
        const bulge = 1.0 + 1.1 * Math.exp(-0.5 * Math.pow(Math.min(l, 360 - l) / 28, 2)) * Math.exp(-0.5 * (b / 9) * (b / 9));
        // Soft star-cloud structure (Cygnus, Carina, Sagittarius star clouds)
        const clouds = 0.72 + 0.56 * fbm(l / 22, b / 6 + 3.0);
        // Great Rift: dark dust lane along the plane from Cygnus (~l 90) through Aquila to Sagittarius
        const riftCenter = 1.2 * Math.sin((l - 20) * D);
        const riftSpan = smooth(10, 30, l) * (1 - smooth(95, 125, l));
        const rift = 1 - 0.62 * riftSpan * Math.exp(-0.5 * Math.pow((b - riftCenter) / 2.4, 2)) * (0.7 + 0.3 * fbm(l / 9, b / 3));
        // Patchy dust absorption elsewhere along the plane
        const dust = 1 - 0.28 * smooth(0.55, 0.8, fbm(l / 13 + 7.7, b / 3.5 + 2.2)) * Math.exp(-0.5 * (b / 5) * (b / 5));
        let v = band * bulge * clouds * rift * dust;
        v += 0.05 * Math.exp(-0.5 * (b / 30) * (b / 30)); // very faint diffuse galactic glow
        v = clamp(v, 0, 2.6) / 2.6;
        const warm = Math.exp(-0.5 * Math.pow(Math.min(l, 360 - l) / 35, 2)); // bulge slightly warmer
        const idx = (j * W + i) * 4;
        data[idx] = Math.round(255 * v * (0.86 + 0.12 * warm));
        data[idx + 1] = Math.round(255 * v * (0.89 + 0.05 * warm));
        data[idx + 2] = Math.round(255 * v * (1.0 - 0.08 * warm));
        data[idx + 3] = Math.round(255 * v);
      }
    }
    ctx.putImageData(img, 0, 0);
    const tex = new THREE.CanvasTexture(canvas);
    tex.colorSpace = THREE.SRGBColorSpace;
    tex.wrapS = THREE.RepeatWrapping;
    tex.minFilter = THREE.LinearFilter;
    tex.generateMipmaps = false;
    // Build sphere with UVs mapped so u = RA / 360, v = 0.5 + Dec / 180 in the globe celestial frame
    const geo = new THREE.SphereGeometry(70, 96, 64);
    const pos = geo.attributes.position;
    const uv = geo.attributes.uv;
    for (let k = 0; k < pos.count; k++) {
      const x = pos.getX(k) / 70, y = pos.getY(k) / 70, z = pos.getZ(k) / 70;
      const dec = Math.asin(clamp(y, -1, 1));
      let ra = Math.atan2(-z, x); if (ra < 0) ra += Math.PI * 2;
      uv.setXY(k, ra / (Math.PI * 2), 0.5 + dec / Math.PI);
    }
    // Fix the RA = 0 seam: SphereGeometry duplicates seam vertices; the first column gets u = 0,
    // the last column (same positions) gets u = 1.
    const idx = geo.index ? geo.index.array : null;
    if (idx) {
      const wSeg = 96;
      for (let t = 0; t < idx.length; t += 3) {
        const tri = [idx[t], idx[t + 1], idx[t + 2]];
        const us = tri.map((k) => uv.getX(k));
        if (Math.max(...us) - Math.min(...us) > 0.5) {
          for (const k of tri) if (uv.getX(k) < 0.5) uv.setX(k, uv.getX(k) + 1);
        }
      }
      void wSeg;
    }
    uv.needsUpdate = true;
    this._milkyWayMat = new THREE.ShaderMaterial({
      uniforms: { uTex: { value: tex }, uOpacity: { value: 0.0 } },
      vertexShader: 'varying vec2 vUv; void main() { vUv = uv; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }',
      fragmentShader: `uniform sampler2D uTex; uniform float uOpacity; varying vec2 vUv;
void main() {
  vec4 t = texture2D(uTex, vUv);
  float a = t.a * uOpacity;
  if (a < 0.002) discard;
  gl_FragColor = vec4(t.rgb * 0.34, a * 0.55);
  #include <tonemapping_fragment>
  #include <colorspace_fragment>
}`,
      transparent: true,
      depthWrite: false,
      depthTest: true,
      side: THREE.BackSide,
      blending: THREE.AdditiveBlending,
      toneMapped: true,
    });
    this._milkyWay = new THREE.Mesh(geo, this._milkyWayMat);
    this._milkyWay.frustumCulled = false;
    this._milkyWay.renderOrder = -4;
    this._milkyWayOn = true;
    this.scene.add(this._milkyWay);
    this._milkyWayTex = tex;
  }

  _makeIssOrbit() {
    // ISS reference orbit: circular, 51.64 deg inclination, ~420 km altitude, in the inertial
    // J2000 frame (fixed RAAN reference), rotated into Earth-fixed globe coords by GMST.
    const R = (6371 + 420) / 6371;
    const inc = 51.64 * DEG;
    const raan = 0;
    const N = 256;
    const pts = new Float32Array((N + 1) * 3);
    for (let k = 0; k <= N; k++) {
      const u = (k / N) * Math.PI * 2;
      const v = this._issOrbitPoint(u, R, inc, raan);
      pts[3 * k] = v[0]; pts[3 * k + 1] = v[1]; pts[3 * k + 2] = v[2];
    }
    const geo = new THREE.BufferGeometry();
    geo.setAttribute('position', new THREE.BufferAttribute(pts, 3));
    const mat = new THREE.LineBasicMaterial({ color: 0x9fe3ff, transparent: true, opacity: 0.55, depthWrite: false });
    this._issRing = new THREE.Line(geo, mat);
    // ISS marker
    const mGeo = new THREE.SphereGeometry(0.0075, 12, 8);
    const mMat = new THREE.MeshBasicMaterial({ color: 0xe8fbff });
    this._issMarker = new THREE.Mesh(mGeo, mMat);
    // Subtle LEO reference shell at 420 km
    const shell = new THREE.Mesh(
      new THREE.SphereGeometry(R, 48, 32),
      new THREE.MeshBasicMaterial({ color: 0x4aa8d8, transparent: true, opacity: 0.035, depthWrite: false, side: THREE.FrontSide })
    );
    this._issGroup = new THREE.Group();
    this._issGroup.add(this._issRing);
    this._issGroup.add(this._issMarker);
    this._issGroup.add(shell);
    this._issGroup.visible = false;
    this._issOn = false;
    this._issR = R; this._issInc = inc; this._issRaan = raan;
    this.scene.add(this._issGroup);
  }

  _issOrbitPoint(u, R, inc, raan) {
    // Perifocal -> equatorial (i, RAAN), then equatorial -> globe celestial (gmst = 0)
    const xo = Math.cos(u), yo = Math.sin(u);
    const cO = Math.cos(raan), sO = Math.sin(raan), cI = Math.cos(inc), sI = Math.sin(inc);
    const X = cO * xo - sO * yo * cI;
    const Y = sO * xo + cO * yo * cI;
    const Z = yo * sI;
    return [R * X, R * Z, -R * Y];
  }

  _updateIssMarker(sky) {
    if (!this._issMarker) return;
    const period = 5560; // ~92.7 min ISS orbital period
    const met = isNum(this._lastSkyT) ? this._lastSkyT : 0;
    const u = ((met / period) % 1) * Math.PI * 2 + 0.6;
    const v = this._issOrbitPoint(u, this._issR, this._issInc, this._issRaan);
    this._issMarker.position.set(v[0], v[1], v[2]);
  }


  setSceneLayers(opts = {}) {
    this._layers = Object.assign({ trajectory: true, events: true, nightLights: true, plume: true }, this._layers || {}, opts);
    const L = this._layers;
    if (this.earthMat && this.earthMat.uniforms && this.earthMat.uniforms.uHasNight) {
      if (this._nightOrig == null) this._nightOrig = this.earthMat.uniforms.uHasNight.value;
      this.earthMat.uniforms.uHasNight.value = L.nightLights ? (this._nightTexLoaded ? 1.0 : this._nightOrig) : 0.0;
      if (this.earthMat.uniforms.uShowNight) {
        this.earthMat.uniforms.uShowNight.value = L.nightLights ? 1.0 : 0.0;
      }
    }
    for (const o of this.scene.children) {
      if (o.isMesh && o.material === this.atmoMat) o.visible = L.nightLights;
    }
    this._applySceneLayers();
  }

  _applySceneLayers() {
    const L = this._layers;
    if (!L) return;
    if (!L.trajectory) {
      for (const tv of this.tvs || []) {
        tv.full.visible = false;
        tv.flown.mesh.visible = false;
        tv.trail.mesh.visible = false;
        tv.ground.visible = false;
        tv.drop.visible = false;
      }
      if (this.trackGroup) this.trackGroup.visible = false; if (this.overlayGroup) this.overlayGroup.visible = this.trackGroup ? this.trackGroup.visible : false;
    }
    if (!L.events) {
      for (const em of this.ems || []) {
        em.sprite.visible = false;
        if (em.el) em.el.classList.remove('on');
      }
    }
    // Plume objects render on camera layer 1, so the LAYERS plume toggle can hide and restore
    // them (including the liftoff trench flame sprites) without fighting per-frame visibility.
    if (this.simRig && this.simRig.root) {
      this.simRig.root.traverse((o) => {
        if (o.name === 'plume') o.traverse((c) => { c.layers.set(1); });
      });
    }
    if (this.camera) {
      if (L.plume) this.camera.layers.enable(1); else this.camera.layers.disable(1);
    }
    if (!L.plume && this.simRig && this.simRig.plumeLight) this.simRig.plumeLight.intensity = 0;
  }


  _globeLike() {
    return this.camMode === 'globe' || this.camMode === 'free';
  }

  // ------------------------------------------------------------ BH-69 FREE planetary + rocket explorer camera
  _initRoam() {
    this._fx = {
      active: false,
      follow: true,
      pivot: new THREE.Vector3(1.01, 0, 0),
      goal: new THREE.Vector3(1.01, 0, 0),
      az: 0.55,
      el: 0.42,
      dist: 0.08,
      targetDist: 0.08,
      s: 0,
      vAz: 0,
      vEl: 0,
      lastEast: new THREE.Vector3(1, 0, 0),
      pointers: new Map(),
      lastPinchDist: 0,
      keys: new Set(),
      tween: null,
    };
    const el = this.renderer.domElement;
    el.addEventListener('contextmenu', (e) => {
      if (this.camMode === 'free') e.preventDefault();
    });
    el.addEventListener('dblclick', (e) => {
      if (this.camMode !== 'free') return;
      e.preventDefault();
      this.focusRocket();
    });
    el.addEventListener('pointerdown', (e) => {
      if (this.camMode !== 'free') return;
      const fx = this._fx;
      fx.tween = null;
      fx.vAz = 0; fx.vEl = 0;
      fx.pointers.set(e.pointerId, { x: e.clientX, y: e.clientY, button: e.button, shift: !!e.shiftKey });
      if (fx.pointers.size === 2) {
        const pts = [...fx.pointers.values()];
        fx.lastPinchDist = Math.hypot(pts[1].x - pts[0].x, pts[1].y - pts[0].y);
      }
      try { el.setPointerCapture(e.pointerId); } catch (_) {}
    });
    el.addEventListener('pointermove', (e) => {
      const fx = this._fx;
      if (this.camMode !== 'free' || !fx.pointers.has(e.pointerId)) return;
      const prev = fx.pointers.get(e.pointerId);
      const dx = e.clientX - prev.x;
      const dy = e.clientY - prev.y;
      prev.x = e.clientX; prev.y = e.clientY;
      if (this._lookTarget) { this._lookTarget = null; this._lookZoom = 1; }
      const ch = Math.max(1, el.clientHeight || window.innerHeight || 600);
      const fovRad = (this.camera.fov || 40) * Math.PI / 180;
      const pxAngle = (2 * Math.tan(fovRad * 0.5)) / ch;

      if (fx.pointers.size === 1) {
        const isPan = prev.button === 2 || prev.button === 1 || prev.shift || e.shiftKey;
        if (isPan) {
          this._panFreeByPixels(dx, dy, pxAngle);
        } else {
          const dTheta = clamp(Math.max(0.004, pxAngle * Math.max(0, fx.dist - 1)), 0.004, 0.05);
          fx.az -= dx * dTheta;
          fx.el = clamp(fx.el + dy * dTheta, -1.50, 1.50);
          fx.vAz = clamp(-dx * dTheta * 18, -3.5, 3.5);
          fx.vEl = clamp(dy * dTheta * 18, -3.5, 3.5);
        }
      } else if (fx.pointers.size === 2) {
        const pts = [...fx.pointers.values()];
        const pinch = Math.hypot(pts[1].x - pts[0].x, pts[1].y - pts[0].y);
        if (fx.lastPinchDist > 4 && pinch > 4 && !this._zoomIsLocked()) {
          const ratio = fx.lastPinchDist / pinch;
          fx.targetDist = clamp(fx.targetDist * ratio, 0.0004, 60);
        }
        fx.lastPinchDist = pinch;
        this._panFreeByPixels(dx * 0.5, dy * 0.5, pxAngle);
      }
    });
    const endPtr = (e) => {
      const fx = this._fx;
      fx.pointers.delete(e.pointerId);
      if (fx.pointers.size < 2) fx.lastPinchDist = 0;
    };
    el.addEventListener('pointerup', endPtr);
    el.addEventListener('pointercancel', endPtr);
    el.addEventListener('wheel', (e) => {
      if (this.camMode !== 'free') return;
      e.preventDefault();
      if (this._zoomIsLocked()) return;
      const fx = this._fx;
      fx.tween = null;
      let delta = e.deltaY;
      if (e.deltaMode === 1) delta *= 16;
      else if (e.deltaMode === 2) delta *= 100;
      if (Math.abs(delta) < 1) return;
      const k = e.ctrlKey ? 0.01 : 0.0012;
      fx.targetDist = clamp(fx.targetDist * Math.exp(delta * k), 0.0004, 60);
    }, { passive: false });
    const roamKey = (k) => ['w', 'a', 's', 'd', 'q', 'e', 'shift', 'arrowup', 'arrowdown', 'arrowleft', 'arrowright', '+', '=', '-', '_', 'home'].includes(k);
    window.addEventListener('keydown', (e) => {
      if (this.camMode !== 'free') return;
      const tag = (e.target && e.target.tagName) || '';
      if (tag === 'INPUT' || tag === 'SELECT' || tag === 'TEXTAREA') return;
      const k = String(e.key).toLowerCase();
      if (!roamKey(k)) return;
      const fx = this._fx;
      if (k === '+' || k === '=') { this.setViewZoom(1.18); return; }
      if (k === '-' || k === '_') { this.setViewZoom(1 / 1.18); return; }
      if (k === 'home') { this.frameWholeEarth(); return; }
      fx.keys.add(k);
    });
    window.addEventListener('keyup', (e) => { this._fx.keys.delete(String(e.key).toLowerCase()); });
    window.addEventListener('blur', () => { this._fx.keys.clear(); this._fx.pointers.clear(); });
  }

  // v10.1 click-and-drag offsets for CHASE, ONBOARD and PAD. They persist after release and are cleared by RESET.
  _initUserDrag() {
    this._ud = { chaseAz: 0, chaseEl: 0, chaseDist: 1, yaw: 0, pitch: 0, padYaw: 0, padPitch: 0 };
    this._udDrag = null;
    const el = this.renderer.domElement;
    el.addEventListener('pointerdown', (e) => {
      if (e.button !== 0) return;
      const m = this.camMode;
      if (m !== 'chase' && m !== 'onboard' && m !== 'pad') return;
      this._udDrag = { x: e.clientX, y: e.clientY, id: e.pointerId };
      try { el.setPointerCapture(e.pointerId); } catch (_) {}
    });
    el.addEventListener('pointermove', (e) => {
      const d = this._udDrag;
      if (!d || d.id !== e.pointerId) return;
      const m = this.camMode;
      if (m !== 'chase' && m !== 'onboard' && m !== 'pad') { this._udDrag = null; return; }
      const dx = e.clientX - d.x, dy = e.clientY - d.y;
      d.x = e.clientX; d.y = e.clientY;
      if (this.tuneOn && this._tnActive) { this._tuneDrag(m, dx, dy); return; }
      const U = this._ud;
      if (m === 'chase') {
        U.chaseAz -= dx * 0.006;
        U.chaseEl = clamp(U.chaseEl + dy * 0.005, -1.25, 1.35);
      } else if (m === 'onboard') {
        U.yaw -= dx * 0.0045;
        U.pitch = clamp(U.pitch - dy * 0.0045, -1.45, 1.45);
      } else {
        U.padYaw -= dx * 0.0045;
        U.padPitch = clamp(U.padPitch - dy * 0.0045, -1.2, 1.3);
      }
      if (this._lookTarget) { this._lookTarget = null; this._lookZoom = 1; }
    });
    const end = (e) => { if (this._udDrag && this._udDrag.id === e.pointerId) this._udDrag = null; };
    el.addEventListener('pointerup', end);
    el.addEventListener('pointercancel', end);
    el.addEventListener('wheel', (e) => {
      const m = this.camMode;
      if (m !== 'chase' && m !== 'pad' && m !== 'onboard') return;
      e.preventDefault();
      if (this._zoomIsLocked()) return;
      const f = e.deltaY < 0 ? 1.12 : 1 / 1.12;
      if (this.tuneOn && this._tnActive) { this._tuneZoom(m, f); return; }
      if (m === 'chase') this._ud.chaseDist = clamp(this._ud.chaseDist / f, 0.35, 6);
      else this.setViewZoom(f);
    }, { passive: false });
  }

  _resetUserDrag() {
    if (this._ud) this._ud = { chaseAz: 0, chaseEl: 0, chaseDist: 1, yaw: 0, pitch: 0, padYaw: 0, padPitch: 0 };
    if (this.tuneOn) this._tn = { az: 0, el: 0, dist: 1, sx: 0, sy: 0, fov: null };
  }

  enableTune() { this.tuneOn = true; this._tn = { az: 0, el: 0, dist: 1, sx: 0, sy: 0, fov: null }; this._tuneState = null; }

  // BH-92 (?tune=1 only): drag and wheel edit the resolved shot. CHASE orbits (az, el, dist); ONBOARD and PAD pan the aim point
  // with sx, sy (the scene follows the pointer) and the wheel changes fov.
  _tuneDrag(m, dx, dy) {
    const T = this._tn;
    if (m === 'chase') { T.az -= dx * 0.006 * 57.2958; T.el = clamp(T.el - dy * 0.005 * 57.2958, -85, 85); }
    else { T.sx += 2 * dx / Math.max(1, this.w || 1); T.sy -= 2 * dy / Math.max(1, this.h || 1); }
  }
  _tuneZoom(m, f) {
    const T = this._tn;
    if (m === 'chase') T.dist = clamp(T.dist / f, 0.05, 40);
    else { const base = T.fov !== null ? T.fov : (this._tuneState && this._tuneState.shot && isFinite(this._tuneState.shot.fov) ? this._tuneState.shot.fov : this.camera.fov); T.fov = clamp(base / f, 2, 110); }
  }

  // BH-175: stable chase heading during liftoff, when horizontal telemetry noise dominates direction.
  _liftoffChaseAttitude(att, tv, s, separated) {
    const t = s.t, F = this.F;
    if (!att || !F || F.catchLeg || separated || t >= 60) {
      this._liftoffChase = null;
      this._chaseLiftDebug = null;
      return att;
    }
    const up = att.up.clone().normalize();
    const project = (v) => v.addScaledVector(up, -v.dot(up));
    const east = new THREE.Vector3().crossVectors(Y_AXIS, up);
    if (east.lengthSq() < 1e-12) {
      east.crossVectors(Y_AXIS, this.siteDir);
    }
    east.normalize();
    const north = new THREE.Vector3().crossVectors(up, east).normalize();
    const launch = project(north.multiplyScalar(Math.cos(this.az)).addScaledVector(east, Math.sin(this.az))).normalize();

    let horizontal = 0;
    if (tv && t > 0) {
      const a = new THREE.Vector3(), b = new THREE.Vector3();
      const t0 = Math.max(0, t - 2.0), t1 = t + 2.0;
      if (this._posAt(tv, t0, a) && this._posAt(tv, t1, b)) {
        a.normalize(); b.normalize();
        horizontal = b.sub(a).length() * R_KM * 1000 / Math.max(0.001, t1 - t0);
      }
    }
    const heading = project(att.fwdH.clone());
    if (heading.lengthSq() < 1e-12) return att;
    heading.normalize();
    const angle = (a, b) => Math.atan2(new THREE.Vector3().crossVectors(a, b).dot(up), a.dot(b));
    const rotate = (v, q) => v.clone().applyAxisAngle(up, q);

    // Hold the launch azimuth through the initial climb, then ease into heading following.
    let weight = smooth(12, 34, t) * smooth(28, 48, horizontal);
    if (t > 40) weight = Math.max(weight, smooth(40, 50, t));
    const target = rotate(launch, angle(launch, heading) * weight).normalize();

    const prev = this._liftoffChase;
    let current = target.clone();
    if (prev && prev.F === F && !this._snap && t >= prev.t - 1e-6 && t - prev.t <= 5) {
      const previous = project(prev.dir.clone());
      if (previous.lengthSq() > 1e-12) {
        previous.normalize();
        const elapsed = Math.max(0, t - prev.t);
        const k = 1 - Math.exp(-elapsed / 1.5);
        current = rotate(previous, angle(previous, target) * k).normalize();
      }
    }
    if (weight <= 0) current.copy(launch);
    this._liftoffChase = { F, t, dir: current.clone() };

    // Return exactly to the existing chase camera before staging.
    const restore = smooth(50, 60, t);
    const delta = angle(heading, current) * (1 - restore);
    this._chaseLiftDebug = { weight, horizontal, delta: delta / DEG };
    const out = { ...att };
    for (const key of ['nose', 'right', 'fwdH', 'back']) out[key] = rotate(att[key], delta);
    return out;
  }

  // Apply the user drag offsets on top of the default sim camera framing.
  _applyUserDrag(cam, activeAtt) {
    const U = this._ud;
    const m = this.camMode;
    if (!U || (m !== 'chase' && m !== 'onboard' && m !== 'pad')) return;
    if (m === 'chase') {
      const pivot = this.simCamLook;
      const off = cam.position.clone().sub(pivot);
      const up = this.simCamUp.clone().normalize();
      if (U.chaseAz) off.applyAxisAngle(up, U.chaseAz);
      if (U.chaseEl) {
        let right = new THREE.Vector3().crossVectors(off, up);
        if (right.lengthSq() > 1e-10) {
          right.normalize();
          const trial = off.clone().applyAxisAngle(right, U.chaseEl);
          // keep the camera from flipping over the poles of the orbit
          if (Math.abs(trial.clone().normalize().dot(up)) < 0.985) off.copy(trial);
        }
      }
      off.multiplyScalar(U.chaseDist);
      cam.position.copy(pivot).add(off);
      if (cam.position.length() < 1.00012) cam.position.setLength(1.00012);
      cam.lookAt(pivot);
    } else {
      const yaw = m === 'onboard' ? U.yaw : U.padYaw;
      const pitch = m === 'onboard' ? U.pitch : U.padPitch;
      if (!yaw && !pitch) return;
      const up = this.simCamUp.clone().normalize();
      const dir = this.simCamLook.clone().sub(cam.position);
      const len = Math.max(1e-6, dir.length());
      dir.applyAxisAngle(up, yaw);
      let right = new THREE.Vector3().crossVectors(dir, up);
      if (right.lengthSq() > 1e-10) {
        right.normalize();
        const trial = dir.clone().applyAxisAngle(right, pitch);
        if (Math.abs(trial.clone().normalize().dot(up)) < 0.99) dir.copy(trial);
      }
      cam.up.copy(up);
      cam.lookAt(cam.position.clone().add(dir.normalize().multiplyScalar(len)));
    }
  }

  _buildFreeBasis(upEff) {
    const up = upEff.clone().normalize();
    const east = new THREE.Vector3().crossVectors(Y_AXIS, up);
    if (east.lengthSq() < 1e-6) {
      east.copy(this._fx ? this._fx.lastEast : new THREE.Vector3(1, 0, 0));
      east.addScaledVector(up, -east.dot(up));
      if (east.lengthSq() < 1e-6) east.set(1, 0, 0);
    }
    east.normalize();
    if (this._fx) this._fx.lastEast.copy(east);
    // Right-handed basis: det([east, up, zAxis]) = +1 (zAxis = east x up = -north)
    const zAxis = new THREE.Vector3().crossVectors(east, up).normalize();
    return { east, up, zAxis };
  }

  _buildRoamBasis(pos) {
    const { east, up, zAxis } = this._buildFreeBasis(pos.clone().normalize());
    const m = new THREE.Matrix4().makeBasis(east, up, zAxis);
    return new THREE.Quaternion().setFromRotationMatrix(m);
  }

  _panFreeByPixels(dx, dy, pxAngle) {
    const fx = this._fx;
    if (fx.follow) {
      fx.follow = false;
      if (this.onFreeFollow) this.onFreeFollow(false);
    }
    const pivotDir = fx.goal.lengthSq() > 1e-6 ? fx.goal.clone().normalize() : Y_AXIS.clone();
    const { east, zAxis } = this._buildFreeBasis(pivotDir);
    const north = zAxis.clone().negate();
    const step = pxAngle * Math.max(0.005, fx.dist);
    // Rotate pan vector by camera azimuth so drag direction matches screen space
    const c = Math.cos(fx.az), s = Math.sin(fx.az);
    const scrRight = east.clone().multiplyScalar(c).addScaledVector(zAxis, -s).normalize();
    const scrUp = north.clone().multiplyScalar(c).addScaledVector(east, -s).normalize();
    const prevLen = Math.max(1.0004, fx.goal.length());
    fx.goal.addScaledVector(scrRight, -dx * step).addScaledVector(scrUp, dy * step);
    if (fx.goal.lengthSq() > 1e-6) fx.goal.setLength(prevLen);
  }

  _computeFreePose(pivot, az, el, dist, outPos, outPivot, outUp) {
    const s = smooth(2.5, 6.0, dist);
    outPivot.copy(pivot).multiplyScalar(1 - s);
    const pDir = pivot.lengthSq() > 1e-6 ? pivot.clone().normalize() : Y_AXIS.clone();
    outUp.copy(pDir).lerp(Y_AXIS, s).normalize();
    const { east, up, zAxis } = this._buildFreeBasis(outUp);
    let clEl = clamp(el, -1.50, 1.50);
    if (s < 0.99 && outPivot.length() > 1.0001) {
      const minEl = -Math.acos(Math.min(1, 1 / outPivot.length())) + 0.02;
      clEl = clamp(clEl, Math.max(-1.50, minEl), 1.50);
    }
    const cEl = Math.cos(clEl), sEl = Math.sin(clEl);
    const dir = east.clone().multiplyScalar(cEl * Math.sin(az))
      .addScaledVector(up, sEl)
      .addScaledVector(zAxis, cEl * Math.cos(az));
    outPos.copy(outPivot).addScaledVector(dir, dist);
    const minR = 1 + 2.0 / 6371.0; // ~2 km altitude floor
    if (outPos.length() < minR) outPos.setLength(minR);
    return { s, el: clEl, east, up, zAxis };
  }

  _enterRoam(prevMode) {
    const cam = this.camera;
    const fx = this._fx;
    this._roamFrom = prevMode;
    this.controls.enabled = false;
    fx.active = true;
    fx.follow = true;
    fx.vAz = 0; fx.vEl = 0;
    fx.pointers.clear();
    fx.keys.clear();

    const rocket = (this.lastP && this.lastP.lengthSq() > 0.5)
      ? this.lastP.clone()
      : (this.sitePos && this.sitePos.lengthSq() > 0.5 ? this.sitePos.clone() : new THREE.Vector3(1.01, 0, 0));
    fx.pivot.copy(rocket);
    fx.goal.copy(rocket);

    const startPos = cam.position.clone();
    const startQ = cam.quaternion.clone();
    const rel = startPos.clone().sub(rocket);
    const rAlt = Math.max(0, rocket.length() - 1);
    const defDist = rAlt > 0.03 ? clamp(rAlt * 1.3, 0.08, 0.35) : clamp(0.035 + rAlt * 1.2, 0.015, 0.16);

    if (prevMode === 'globe' && rel.length() > 0.002 && rel.length() < 30) {
      fx.dist = clamp(rel.length(), 0.006, 8.0);
      fx.targetDist = fx.dist;
      const s0 = smooth(2.5, 6.0, fx.dist);
      const pEff = rocket.clone().multiplyScalar(1 - s0);
      const uEff = rocket.clone().normalize().lerp(Y_AXIS, s0).normalize();
      const { east, up, zAxis } = this._buildFreeBasis(uEff);
      const r2 = startPos.clone().sub(pEff).normalize();
      fx.az = Math.atan2(r2.dot(east), r2.dot(zAxis));
      fx.el = clamp(Math.asin(clamp(r2.dot(up), -1, 1)), 0.18, 1.42);
      fx.tween = { t: 0, dur: 0.45, startPos, startQ };
    } else {
      fx.dist = defDist;
      fx.targetDist = defDist;
      fx.az = 0.55;
      fx.el = 0.38;
      fx.tween = null;
      const p = new THREE.Vector3(), pe = new THREE.Vector3(), ue = new THREE.Vector3();
      this._computeFreePose(fx.pivot, fx.az, fx.el, fx.dist, p, pe, ue);
      cam.up.copy(ue);
      cam.position.copy(p);
      cam.lookAt(pe);
    }
    if (this.onFreeFollow) this.onFreeFollow(true);
  }

  _exitRoam() {
    this._fx.active = false;
    this._fx.keys.clear();
    this._fx.pointers.clear();
    this._fx.tween = null;
    this.camera.up.set(0, 1, 0);
  }

  focusRocket() {
    const fx = this._fx;
    if (!fx) return;
    const rocket = (this.lastP && this.lastP.lengthSq() > 0.5)
      ? this.lastP.clone()
      : (this.sitePos && this.sitePos.lengthSq() > 0.5 ? this.sitePos.clone() : new THREE.Vector3(1.01, 0, 0));
    fx.follow = true;
    fx.vAz = 0; fx.vEl = 0;
    const rAlt = Math.max(0, rocket.length() - 1);
    const wantDist = rAlt > 0.03 ? clamp(rAlt * 1.4, 0.08, 0.35) : clamp(0.035 + rAlt * 1.2, 0.015, 0.15);
    const startPos = this.camera.position.clone();
    const startQ = this.camera.quaternion.clone();
    fx.goal.copy(rocket);
    fx.pivot.copy(rocket);
    fx.dist = wantDist;
    fx.targetDist = wantDist;
    fx.el = 0.36;
    fx.tween = { t: 0, dur: 0.45, startPos, startQ };
    if (this.onFreeFollow) this.onFreeFollow(true);
  }

  frameWholeEarth() {
    const fx = this._fx;
    if (!fx) return;
    fx.follow = false;
    fx.vAz = 0; fx.vEl = 0;
    fx.targetDist = 4.0;
    fx.el = 0.35;
    fx.tween = null;
    if (this.onFreeFollow) this.onFreeFollow(false);
  }

  setFreeFollow(on) {
    const fx = this._fx;
    if (!fx) return;
    if (on) this.focusRocket();
    else {
      fx.follow = false;
      if (this.onFreeFollow) this.onFreeFollow(false);
    }
  }

  getFreeState() {
    const fx = this._fx;
    if (!fx) return null;
    return { follow: fx.follow, az: fx.az, el: fx.el, dist: fx.dist, targetDist: fx.targetDist, s: fx.s, pivot: fx.pivot.toArray() };
  }

  _updateRoam(dt) {
    const cam = this.camera;
    const fx = this._fx;
    const dts = clamp(dt || 0.016, 0.001, 0.1);
    const shift = fx.keys.has('shift') ? 3 : 1;

    // Keyboard orbit (arrows)
    const orbStep = 1.2 * dts * shift;
    if (fx.keys.has('arrowleft')) { fx.az += orbStep; fx.tween = null; }
    if (fx.keys.has('arrowright')) { fx.az -= orbStep; fx.tween = null; }
    if (fx.keys.has('arrowup')) { fx.el = clamp(fx.el + orbStep, -1.50, 1.50); fx.tween = null; }
    if (fx.keys.has('arrowdown')) { fx.el = clamp(fx.el - orbStep, -1.50, 1.50); fx.tween = null; }

    // Keyboard pan (WASD)
    const panX = (fx.keys.has('d') ? 1 : 0) - (fx.keys.has('a') ? 1 : 0);
    const panY = (fx.keys.has('w') ? 1 : 0) - (fx.keys.has('s') ? 1 : 0);
    if (panX !== 0 || panY !== 0) {
      fx.tween = null;
      this._panFreeByPixels(-panX * 260 * dts * shift, panY * 260 * dts * shift, 0.0018);
    }

    // Keyboard radial altitude (Q lower, E raise along local radial without changing sub-camera direction)
    const radDir = (fx.keys.has('e') ? 1 : 0) - (fx.keys.has('q') ? 1 : 0);
    if (radDir !== 0) {
      fx.tween = null;
      const curPos = cam.position.clone();
      const curLen = Math.max(1.000314, curPos.length());
      const curAlt = Math.max(0.003, curLen - 1);
      const minR = 1 + 2.0 / 6371.0;
      const newLen = clamp(curLen + radDir * curAlt * 0.85 * dts * shift, minR, 60);
      const newPos = curPos.normalize().multiplyScalar(newLen);
      const sTmp = smooth(2.5, 6.0, fx.dist);
      const pEff = fx.pivot.clone().multiplyScalar(1 - sTmp);
      const uEff = (fx.pivot.lengthSq() > 1e-6 ? fx.pivot.clone().normalize() : Y_AXIS.clone()).lerp(Y_AXIS, sTmp).normalize();
      const { east, up, zAxis } = this._buildFreeBasis(uEff);
      const rel = newPos.clone().sub(pEff);
      const nd = clamp(rel.length(), 0.0004, 60);
      fx.dist = nd;
      fx.targetDist = nd;
      if (nd > 1e-6) {
        rel.multiplyScalar(1 / nd);
        fx.az = Math.atan2(rel.dot(east), rel.dot(zAxis));
        fx.el = clamp(Math.asin(clamp(rel.dot(up), -1, 1)), -1.50, 1.50);
      }
    }

    // Inertia decay when no pointer is dragging
    if (fx.pointers.size === 0 && (Math.abs(fx.vAz) > 1e-4 || Math.abs(fx.vEl) > 1e-4)) {
      fx.az += fx.vAz * dts;
      fx.el = clamp(fx.el + fx.vEl * dts, -1.50, 1.50);
      const decay = Math.exp(-dts * 6);
      fx.vAz *= decay;
      fx.vEl *= decay;
      if (Math.abs(fx.vAz) < 1e-4) fx.vAz = 0;
      if (Math.abs(fx.vEl) < 1e-4) fx.vEl = 0;
    }

    // Smooth distance & pivot tracking
    fx.dist += (fx.targetDist - fx.dist) * (1 - Math.exp(-dts * 12));
    if (fx.follow && this.lastP && this.lastP.lengthSq() > 0.5) {
      fx.goal.copy(this.lastP);
    }
    fx.pivot.lerp(fx.goal, 1 - Math.exp(-dts * 10));

    const wantPos = new THREE.Vector3();
    const pivotEff = new THREE.Vector3();
    const upEff = new THREE.Vector3();
    const pose = this._computeFreePose(fx.pivot, fx.az, fx.el, fx.dist, wantPos, pivotEff, upEff);
    fx.s = pose.s;
    fx.el = pose.el;

    cam.up.copy(upEff);
    cam.position.copy(wantPos);
    if (!this._lookTarget) cam.lookAt(pivotEff);

    // Smooth entry / focus tween
    if (fx.tween) {
      fx.tween.t += dts / Math.max(0.05, fx.tween.dur);
      const a = smooth(0, 1, Math.min(1, fx.tween.t));
      const endQ = cam.quaternion.clone();
      const endPos = cam.position.clone();
      cam.position.copy(fx.tween.startPos).lerp(endPos, a);
      cam.quaternion.copy(fx.tween.startQ).slerp(endQ, a);
      if (fx.tween.t >= 1) fx.tween = null;
    }
  }

  setSkyOptions(opts = {}) {
    if (typeof opts.milkyWay === 'boolean') {
      this._milkyWayOn = opts.milkyWay;
      if (this._milkyWay) this._milkyWay.visible = opts.milkyWay;
    }
    if (typeof opts.iss === 'boolean') {
      this._issOn = opts.iss;
      if (this._issGroup) this._issGroup.visible = opts.iss;
    }
    if (typeof opts.labels === 'boolean') this._skyLabelsOn = opts.labels;
  }

  // Direction (globe frame) of a named sky target at the current sky time.
  getSkyTargetDir(name) {
    const sky = this._lastSky;
    if (!sky) return null;
    const key = String(name || '').toLowerCase();
    let d = null;
    if (key === 'sun') d = sky.sun.dir;
    else if (key === 'moon') d = sky.moon.dir;
    else if (key === 'iss') {
      if (!this._issMarker || !this._issGroup) return null;
      const w = new THREE.Vector3();
      this._issMarker.getWorldPosition(w);
      return w.normalize();
    } else {
      const p = (sky.planets || []).find((q) => q.id === key);
      if (p) d = p.dir;
    }
    return d ? new THREE.Vector3(d.x, d.y, d.z).normalize() : null;
  }

  lookAtSkyTarget(name) {
    const key = String(name || 'rocket').toLowerCase();
    this._lookGoal = null;
    if (key === 'rocket' || key === 'none') {
      this._lookTarget = null;
      this._lookZoom = 1;
      this._snap = true;
      return { ok: true, target: 'rocket' };
    }
    if (key === 'iss' && !this._issOn) this.setSkyOptions({ iss: true });
    const d = this.getSkyTargetDir(key);
    if (!d) return { ok: false, target: key };
    this._lookTarget = key;
    this._lookZoom = key === 'moon' || key === 'sun' ? 2.4 : (key === 'iss' ? 1.0 : 1.9);
    return { ok: true, target: key };
  }

  // BH-57: closest dolly radius per view. GLOBE may come in to 1.003 Earth radii (about 19 km, the same
  // floor the cinematic camera uses); FREE uses the same floor (free-roam movement clamp aligned to it).
  _dollyMinRadius() {
    return 1.003;
  }

  // BH-57: radius after one dolly step. The old fixed 1.04 floor sat outside the default GLOBE framing
  // (about 1.0217), so zoom in from the default view pushed the camera out to 1.04. Zoom in now never
  // increases the radius and zoom out never decreases it. Near the floor, zoom in steps on altitude above
  // the surface so repeated presses approach the floor smoothly instead of jumping onto it.
  _dollyTargetRadius(len, factor) {
    const minR = this._dollyMinRadius();
    if (!Number.isFinite(len) || !Number.isFinite(factor) || factor <= 0) return len;
    if (factor > 1) {
      let target = len / factor;
      if (target < minR) target = 1 + Math.max(0, len - 1) / factor;
      const floor = Math.min(len, minR); // never push a camera that is already inside the floor outward
      return clamp(target, floor, len);
    }
    if (factor < 1) {
      const target = len / factor;
      if (!Number.isFinite(target)) return Math.max(len, 50);
      return clamp(target, len, Math.max(len, 50));
    }
    return len;
  }

  // v10.1 FREE dolly: exponential steps on altitude above the surface, from about 0.02 Earth radii
  // (roughly 130 km, never into pixelated surface) out to 110 Earth radii, past the Moon at 60.
  // v10.1: dolly along the camera look direction (not radially from Earth's center) so whatever the
  // camera is looking at stays in frame while the distance changes. Distance from Earth's center is
  // clamped between the per-view floor (_dollyMinRadius) and 50 Earth radii.
  _viewDollyShift(factor) {
    const cam = this.camera;
    cam.updateMatrixWorld();
    const fwd = new THREE.Vector3();
    cam.getWorldDirection(fwd);
    const len = cam.position.length();
    const target = this._dollyTargetRadius(len, factor);
    const move = target - len; // positive: farther from Earth
    if (Math.abs(move) < 1e-9) return new THREE.Vector3();
    const radial = cam.position.clone().normalize();
    // backward is -fwd; use it when it changes the distance in the wanted direction, else fall back to radial
    let dir;
    if (move > 0) {
      dir = fwd.clone().negate();
      if (dir.dot(radial) < 0.15) dir = radial.clone();
    } else {
      // zoom in: move radially toward Earth's center so the view direction is kept and Earth grows in frame
      dir = radial.clone().negate();
    }
    const b = cam.position.dot(dir);
    const c = len * len - target * target;
    const disc = b * b - c;
    if (disc < 0) return new THREE.Vector3();
    const sq = Math.sqrt(disc);
    const roots = [-b - sq, -b + sq].filter((x) => x > 1e-9).sort((x, y) => x - y);
    if (!roots.length) return new THREE.Vector3();
    let t = roots[0];
    if (move < 0) {
      // stop at the closest approach to Earth's center along this line so the camera cannot fly through
      const tClose = -b;
      if (tClose > 0) t = Math.min(t, tClose * 0.98);
    }
    return dir.multiplyScalar(t);
  }

  // v10.1: zoom in retraces the path that zoom out took, so out then in returns to the same framing.
  _dollyStep(factor, key) {
    if (!this._dollyHist) this._dollyHist = {};
    const h = this._dollyHist[key] || (this._dollyHist[key] = []);
    if (factor > 1 && h.length) return h.pop().negate();
    const shift = this._viewDollyShift(factor);
    if (factor < 1 && shift.lengthSq() > 0) h.push(shift.clone());
    if (factor > 1) h.length = 0;
    return shift;
  }

  _freeDolly(factor) {
    const cam = this.camera;
    const before = cam.position.length();
    cam.position.add(this._dollyStep(factor, 'free'));
    let l = cam.position.length();
    if (!Number.isFinite(l)) { cam.position.setLength(Math.max(before, 1.003)); l = cam.position.length(); }
    const freeFloor = Math.min(before, 1.003);
    if (l < freeFloor) cam.position.setLength(freeFloor);
    if (l > 50) cam.position.setLength(50);
    this._viewZoom = 1;
  }

  // BH-91: Proof Mode AUTO CAM owns the framing. app.js sets zoomLocked to a callback that is true while the split
  // is open with AUTO CAM on, and every zoom path (wheel, pinch, + and - buttons, keys) checks it here.
  _zoomIsLocked() {
    try { return !!(this.zoomLocked && this.zoomLocked()); } catch (_) { return false; }
  }

  // Drop any user zoom back to the shot's own framing without touching drag orbit offsets or the shot itself.
  clearZoom() {
    this._viewZoom = 1;
    if (this._ud) this._ud.chaseDist = 1;
    this._globeDolly = 1;
    if (this._globeShift) this._globeShift.set(0, 0, 0);
    if (this._dollyHist) this._dollyHist = {};
    if (this._fx && this.camMode === 'free') this._fx.targetDist = this._fx.dist;
  }

  setViewZoom(factor) {
    if (this.tuneOn && this._tnActive && (this.camMode === 'chase' || this.camMode === 'onboard' || this.camMode === 'pad')) { this._tuneZoom(this.camMode, factor); return 1; }
    if (this._zoomIsLocked()) return this.camMode === 'chase' && this._ud ? this._ud.chaseDist : (this._viewZoom || 1);
    if (this.camMode === 'free') {
      if (this._fx && Number.isFinite(factor) && factor > 0) {
        this._fx.tween = null;
        this._fx.targetDist = clamp(this._fx.targetDist / factor, 0.0004, 60);
      }
      return 1;
    }
    if (this.camMode === 'globe') {
      // v10.1: GLOBE + and - move the camera radially. The cinematic camera rewrites its position every
      // frame, so store a radial factor that is applied after the cinematic placement.
      if (!this._globeShift) this._globeShift = new THREE.Vector3();
      const shift = this._dollyStep(factor, 'globe');
      this._globeShift.add(shift);
      this.camera.position.add(shift);
      this._viewZoom = 1;
      return 1;
    }
    if (this.camMode === 'chase' && this._ud) {
      this._ud.chaseDist = clamp(this._ud.chaseDist / factor, 0.35, 6);
      return this._ud.chaseDist;
    }
    this._viewZoom = clamp((this._viewZoom || 1) * factor, 0.45, 6);
    if (this._globeLike() && this.camMode !== 'free' && this.controls) {
      const cam = this.camera;
      const off = cam.position.clone().sub(this.controls.target);
      const len = clamp(off.length() / factor, this.controls.minDistance, this.controls.maxDistance);
      cam.position.copy(this.controls.target).add(off.setLength(len));
      this.controls.update();
    }
    return this._viewZoom;
  }

  resetView() {
    this._viewZoom = 1;
    this._lookTarget = null;
    this._lookZoom = 1;
    this._snap = true;
    this._resetUserDrag();
    this._globeDolly = 1;
    if (this._globeShift) this._globeShift.set(0, 0, 0);
    if (this._dollyHist) this._dollyHist = {};
    if (this.camMode === 'free') {
      this.focusRocket();
    } else if (this.camMode === 'globe' && this.controls) {
      this.controls.target.set(0, 0, 0);
      this.setMode('cine');
    }
  }

  _applyLookAndZoom() {
    const cam = this.camera;
    const globeLook = this._lookTarget && this._globeLike() && this.camMode !== 'free';
    if (globeLook) {
      const d = this.getSkyTargetDir(this._lookTarget);
      if (d) {
        // Pull back along the opposite sky direction: Earth in the foreground, target centred beyond it.
        const dist = this._lookTarget === 'iss' ? 3.4 : 3.1;
        // Offset sideways so the line of sight to the sky object passes beside Earth, not through it.
        let side = new THREE.Vector3().crossVectors(d, Y_AXIS);
        if (side.lengthSq() < 1e-6) side.set(1, 0, 0);
        side.normalize();
        const goalPos = this._lookTarget === 'iss'
          ? d.clone().multiplyScalar(-dist)
          : d.clone().multiplyScalar(-dist * 0.55).addScaledVector(side, dist * 0.84);
        const k = this._lookInit ? 0.12 : 0.12;
        if (!this._lookInit) this._lookCurPos = cam.position.clone();
        this._lookCurPos.lerp(goalPos, k);
        if (this._lookCurPos.length() < 1.05) this._lookCurPos.setLength(1.05);
        cam.position.copy(this._lookCurPos);
        cam.up.set(0, 1, 0);
        // Aim at Earth's centre so Earth stays in frame with the sky object beside it.
        const aim = this._lookTarget === 'iss' ? d.clone().multiplyScalar(this._issR || 1.066) : new THREE.Vector3(0, 0, 0);
        cam.lookAt(aim);
        this._lookInit = true;
        cam.updateMatrixWorld();
      }
    } else if (this._lookTarget) {
      const d = this.getSkyTargetDir(this._lookTarget);
      if (d) {
        const up = cam.position.clone().normalize();
        const savedUp = cam.up.clone();
        cam.up.copy(up);
        const q0 = cam.quaternion.clone();
        cam.lookAt(cam.position.clone().add(d));
        _lookQ.copy(cam.quaternion);
        cam.quaternion.copy(q0);
        cam.up.copy(savedUp);
        if (!this._lookInit) this._lookCurQ = q0.clone();
        this._lookCurQ.slerp(_lookQ, 0.14);
        cam.quaternion.copy(this._lookCurQ);
        this._lookInit = true;
        cam.updateMatrixWorld();
      }
    } else {
      this._lookInit = false;
    }
    // Base FOV per camera mode so zoom never compounds frame to frame.
    const baseFov = this._shotFov && (this.camMode === 'chase' || this.camMode === 'onboard' || this.camMode === 'pad') ? this._shotFov : this.camMode === 'globe' || this.camMode === 'free' ? 40 : this.camMode === 'onboard' ? 58 : this.camMode === 'pad' ? cam.fov : 48;
    if (this.camMode === 'pad' && !this._lookTarget && (!this._viewZoom || this._viewZoom === 1)) return;
    let z = this._viewZoom || 1;
    if (this._lookTarget && !globeLook) z *= this._lookZoom || 1;
    if (globeLook) z *= 1.0;
    if (this.camMode === 'free' && this._viewZoom) z = this._viewZoom;
    const want = clamp(baseFov / z, 4, 110);
    if (Math.abs(cam.fov - want) > 0.01) { cam.fov = want; cam.updateProjectionMatrix(); }
  }

  _updateSkyVisibilityExtras(starVis) {
    if (this._milkyWayMat) {
      this._milkyWayMat.uniforms.uOpacity.value = this._milkyWayOn === false ? 0 : starVis;
      this._milkyWay.visible = this._milkyWayOn !== false;
    }
  }

  // Screen-space label anchors for the optional SKY labels overlay.
  getSkyLabelAnchors() {
    const sky = this._lastSky;
    if (!sky || !this._skyLabelsOn) return [];
    const cam = this.camera;
    const out = [];
    const w = this.w, h = this.h;
    const push = (id, text, dir, kind, prio) => {
      const D = new THREE.Vector3(dir.x, dir.y, dir.z).normalize();
      // Occlusion by Earth: ray from camera along D hits the unit sphere in front
      const C = cam.position;
      const b = C.dot(D);
      const disc = b * b - (C.lengthSq() - 0.999 * 0.999);
      if (disc > 0 && (-b - Math.sqrt(disc)) > 0) return;
      // Above local horizon check for ground-level cameras is implicit via Earth occlusion
      const P = C.clone().addScaledVector(D, 50).project(cam);
      if (P.z < -1 || P.z > 1 || Math.abs(P.x) > 0.98 || Math.abs(P.y) > 0.96) return;
      out.push({ id, text, kind, prio, x: (P.x * 0.5 + 0.5) * w, y: (-P.y * 0.5 + 0.5) * h });
    };
    push('sun', 'Sun', sky.sun.dir, 'sun', 0);
    push('moon', 'Moon ' + Math.round(sky.moon.illumination * 100) + '%', sky.moon.dir, 'moon', 1);
    (sky.planets || []).forEach((p, i) => push(p.id, p.name, p.dir, 'planet', 2 + i * 0.01));
    if (this._issOn && this._issMarker) {
      const wp = new THREE.Vector3();
      this._issMarker.getWorldPosition(wp);
      push('iss', 'ISS', wp.normalize(), 'iss', 3);
    }
    const rot = sky.starfieldRotationY;
    for (const s of NAV_STARS) {
      const ra = s.raDeg * DEG, dec = s.decDeg * DEG, cd = Math.cos(dec);
      const x0 = cd * Math.cos(ra), y0 = Math.sin(dec), z0 = -cd * Math.sin(ra);
      const v = { x: x0 * Math.cos(rot) + z0 * Math.sin(rot), y: y0, z: -x0 * Math.sin(rot) + z0 * Math.cos(rot) };
      push('star-' + s.name, s.name, v, 'star', 4 + (s.mag + 2) * 0.01);
    }
    out.sort((a, b) => a.prio - b.prio);
    return out;
  }

  _resolveSiteKey(F) {
    const s = F && F.site;
    if (s && isNum(s.lat) && isNum(s.lon)) {
      if (s.lat < -30 && s.lon > 150) return 'mahia';
      if (s.lat > 35 && s.lon > -85 && s.lon < -70) return 'wallops';
      if (s.lat > 31) return 'vandenberg';
      if (s.lon > -86) return 'canaveral';
      return 'starbase';
    }
    return 'starbase';
  }

  _applyExactSky(F, metSec) {
    const sky = computeSkyForFlight(F, metSec);
    this._lastSky = sky;
    this._lastSkyT = metSec;

    this.uSun.value.set(sky.sun.dir.x, sky.sun.dir.y, sky.sun.dir.z).normalize();
    const elev = isNum(sky.sun.elevationDeg) ? sky.sun.elevationDeg : 45;
    const lowSun = 1 - smooth(6, 26, elev);
    const nightSun = 1 - smooth(-8, 4, elev);

    if (this.simSunLight) {
      if (!this.simSunLight.castShadow) {
        this.simSunLight.position.copy(this.uSun.value).multiplyScalar(12);
      }
      this.simSunLight.color.setRGB(1.0, 0.97 - 0.16 * lowSun, 0.92 - 0.34 * lowSun);
      this.simSunLight.intensity = 2.45 * (1 - 0.94 * nightSun);
    }
    if (this.simHemiLight) {
      this.simHemiLight.intensity = 0.78 * (1 - 0.72 * nightSun);
    }

    // Rotate 2,000-star Yale BSC5 sphere by exact GMST
    if (this._starsPts) {
      this._starsPts.rotation.y = sky.starfieldRotationY;
    }
    if (this._milkyWay) {
      this._milkyWay.rotation.y = sky.starfieldRotationY;
    }
    if (this._issGroup) {
      this._issGroup.rotation.y = sky.starfieldRotationY;
      this._updateIssMarker(sky);
    }

    // Position sunlit Moon along exact geocentric direction
    if (this._moonMesh && sky.moon && sky.moon.dir) {
      this._moonDir.set(sky.moon.dir.x, sky.moon.dir.y, sky.moon.dir.z).normalize();
      if (this.camMode === 'globe') {
        this._moonMesh.position.copy(this._moonDir).multiplyScalar(60);
      }
    }

    // Update 5 naked-eye planets
    if (this._planetsPts && Array.isArray(sky.planets)) {
      const geo = this._planetsPts.geometry;
      const pos = geo.attributes.position.array;
      const col = geo.attributes.color.array;
      const sz = geo.attributes.aSize.array;
      const R = 68;
      const n = Math.min(7, sky.planets.length);
      for (let i = 0; i < n; i++) {
        const p = sky.planets[i];
        pos[3 * i] = p.dir.x * R;
        pos[3 * i + 1] = p.dir.y * R;
        pos[3 * i + 2] = p.dir.z * R;
        const flux = Math.pow(10, -0.28 * (p.mag + 1.5));
        // Uranus and Neptune are faint (mag ~5.7 and ~7.8): render as dim, small points
        const faint = p.nakedEye === false;
        const bright = faint ? clamp(0.22 + 0.4 * Math.pow(flux, 0.35), 0.18, 0.5) : clamp(0.45 + 0.95 * Math.pow(flux, 0.35), 0.45, 1.85);
        col[3 * i] = p.colorRgb[0] * bright;
        col[3 * i + 1] = p.colorRgb[1] * bright;
        col[3 * i + 2] = p.colorRgb[2] * bright;
        sz[i] = p.nakedEye === false ? 1.4 : clamp(2.6 + 2.4 * Math.pow(flux, 0.28), 2.5, 6.4);
      }
      geo.attributes.position.needsUpdate = true;
      geo.attributes.color.needsUpdate = true;
      geo.attributes.aSize.needsUpdate = true;
    }
    return sky;
  }

  _makeEarth() {
    this.uSun = { value: new THREE.Vector3(1, 0.3, 0.2).normalize() };
    this.uAtmo = { value: 1 };
    this.earthMaskTex = createDefaultEarthMaskTexture();
    this.earthMat = createEarthMaterial(this.uSun, this.earthMaskTex);
    const earth = new THREE.Mesh(
      new THREE.SphereGeometry(1, 128, 96),
      this.earthMat,
    );
    earth.renderOrder = 0;
    this.scene.add(earth);

    // Semi-transparent procedural cloud layer slightly above surface
    this.cloudMat = createCloudMaterial(this.uSun);
    this.clouds = new THREE.Mesh(
      new THREE.SphereGeometry(1.0045, 96, 64),
      this.cloudMat,
    );
    this.clouds.renderOrder = 1;
    this.scene.add(this.clouds);

    // Vivid thin blue Rayleigh atmospheric scattering limb
    this.atmoMat = createAtmosphereMaterial(this.uSun, this.uAtmo);
    const atmo = new THREE.Mesh(
      new THREE.SphereGeometry(1.036, 96, 64),
      this.atmoMat,
    );
    atmo.renderOrder = 2;
    this.scene.add(atmo);

    // Load real public-domain NASA Visible Earth textures asynchronously (graceful procedural fallback)
    this._loadNasaEarthTextures();
    this._padSatCache = {};
    this._regSatCache = {};
    this._midSatCache = {};
    this._tightSatCache = {};
    this._padGroundCache = {};
    this._imageryMode = 'offline';
    this._customTileUrl = '';
    this._imageryLockedOffline = false;
    this._liveTileToken = 0;
  }

  _loadNasaEarthTextures() {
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
    const upgradeHiRes = () => {
      const hiUrl = maxTexSize >= 8192 ? 'assets/earth/earth_day_8192.webp' : 'assets/earth/earth_day_4096.webp';
      loader.load(hiUrl, (tex) => {
        this._dayHiResApplied = true;
        this.earthMat.uniforms.uDayMap.value = cfg(tex);
        this.earthMat.uniforms.uHasDay.value = 1.0;
      }, undefined, () => {});
    };
    // F-34: Load lightweight 2048px texture first (<2 MB initial page load), upgrade to 8K/4K on first interaction
    frLoadProgressive(loader, 'assets/earth/earth_day_2048.webp', (tex) => {
      if (this._dayHiResApplied) return;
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
    }, undefined, upgradeHiRes);
    frLoadProgressive(loader, 'assets/earth/earth_night_2048.webp', (tex) => {
      this.earthMat.uniforms.uNightMap.value = cfg(tex);
      this.earthMat.uniforms.uHasNight.value = 1.0;
      this._nightTexLoaded = true;
    }, undefined, () => {});
    frLoadProgressive(loader, 'assets/earth/earth_bump_2048.webp', (tex) => {
      this.earthMat.uniforms.uBumpMap.value = cfg(tex);
      this.earthMat.uniforms.uHasBump.value = 1.0;
    }, undefined, () => {});
  }

  _makeGraticule() {
    const pts = [];
    const r = R_COAST - 0.0002;
    const push = (la0, lo0, la1, lo1) => {
      llToVec(la0, lo0, _a, r); llToVec(la1, lo1, _b, r);
      pts.push(_a.x, _a.y, _a.z, _b.x, _b.y, _b.z);
    };
    for (let lon = -180; lon < 180; lon += 10) for (let lat = -80; lat < 80; lat += 2) push(lat, lon, lat + 2, lon);
    for (let lat = -80; lat <= 80; lat += 10) for (let lon = -180; lon < 180; lon += 2) push(lat, lon, lat, lon + 2);
    const geo = new THREE.BufferGeometry();
    geo.setAttribute('position', new THREE.BufferAttribute(new Float32Array(pts), 3));
    const lines = new THREE.LineSegments(geo, new THREE.LineBasicMaterial({ color: 0x4d76b8, transparent: true, opacity: 0.09, depthWrite: false }));
    this.graticuleLines = lines;
    this.scene.add(lines);
  }

  _loadPadSatPatch(siteKey) {
    if (!this.earthMat || !this.earthMat.uniforms) return;
    const u = this.earthMat.uniforms;
    const b = PAD_SAT_BOUNDS[siteKey];
    if (!b) {
      u.uPadSatMix.value = 0.0;
      return;
    }
    const apply = (tex) => {
      u.uPadSatTex.value = tex;
      u.uPadBounds.value.set(b.latMin * DEG, b.latMax * DEG, b.lonMin * DEG, b.lonMax * DEG);
      u.uPadSatMix.value = 1.0;
    };
    if (this._padSatCache[siteKey]) {
      apply(this._padSatCache[siteKey]);
      return;
    }
    const loader = new THREE.TextureLoader();
    const maxAniso = Math.min(8, this.renderer.capabilities.getMaxAnisotropy ? this.renderer.capabilities.getMaxAnisotropy() : 4);
    frLoadProgressive(loader, './assets/pads/' + siteKey + '_sat_2048.webp' + PAD_ASSET_VER, (tex) => {
      tex.wrapS = THREE.ClampToEdgeWrapping;
      tex.wrapT = THREE.ClampToEdgeWrapping;
      tex.minFilter = THREE.LinearMipmapLinearFilter;
      tex.magFilter = THREE.LinearFilter;
      tex.anisotropy = maxAniso;
      tex.flipY = true;
      tex.needsUpdate = true;
      this._padSatCache[siteKey] = tex;
      if (this._activeSiteKey === siteKey) apply(tex);
    }, undefined, () => {
      if (this._activeSiteKey === siteKey) u.uPadSatMix.value = 0.0;
    });
  }

  _loadRegSatPatch(siteKey) {
    if (!this.earthMat || !this.earthMat.uniforms) return;
    const u = this.earthMat.uniforms;
    const b = REG_SAT_BOUNDS[siteKey];
    if (!b) {
      u.uRegSatMix.value = 0.0;
      return;
    }
    const apply = (tex) => {
      u.uRegSatTex.value = tex;
      u.uRegBounds.value.set(b.latMin * DEG, b.latMax * DEG, b.lonMin * DEG, b.lonMax * DEG);
      u.uRegSatMix.value = 1.0;
    };
    if (this._regSatCache[siteKey]) {
      apply(this._regSatCache[siteKey]);
      return;
    }
    const loader = new THREE.TextureLoader();
    const maxAniso = Math.min(8, this.renderer.capabilities.getMaxAnisotropy ? this.renderer.capabilities.getMaxAnisotropy() : 4);
    frLoadProgressive(loader, './assets/pads/' + siteKey + '_regional_2048.webp' + PAD_ASSET_VER, (tex) => {
      tex.wrapS = THREE.ClampToEdgeWrapping;
      tex.wrapT = THREE.ClampToEdgeWrapping;
      tex.minFilter = THREE.LinearMipmapLinearFilter;
      tex.magFilter = THREE.LinearFilter;
      tex.anisotropy = maxAniso;
      tex.flipY = true;
      tex.needsUpdate = true;
      this._regSatCache[siteKey] = tex;
      if (this._activeSiteKey === siteKey) apply(tex);
    }, undefined, () => {
      if (this._activeSiteKey === siteKey) u.uRegSatMix.value = 0.0;
    });
  }

  _loadMidSatPatch(siteKey) {
    if (!this.earthMat || !this.earthMat.uniforms) return;
    const u = this.earthMat.uniforms;
    const b = MID_SAT_BOUNDS[siteKey];
    if (!b) {
      u.uMidSatMix.value = 0.0;
      return;
    }
    const apply = (tex) => {
      u.uMidSatTex.value = tex;
      u.uMidBounds.value.set(b.latMin * DEG, b.latMax * DEG, b.lonMin * DEG, b.lonMax * DEG);
      u.uMidSatMix.value = 1.0;
    };
    if (this._midSatCache[siteKey]) {
      apply(this._midSatCache[siteKey]);
      return;
    }
    u.uMidSatMix.value = 0.0;
    const loader = new THREE.TextureLoader();
    const maxAniso = Math.min(8, this.renderer.capabilities.getMaxAnisotropy ? this.renderer.capabilities.getMaxAnisotropy() : 4);
    frLoadProgressive(loader, './assets/pads/' + siteKey + '_mid_2048.webp' + PAD_ASSET_VER, (tex) => {
      tex.wrapS = THREE.ClampToEdgeWrapping;
      tex.wrapT = THREE.ClampToEdgeWrapping;
      tex.minFilter = THREE.LinearMipmapLinearFilter;
      tex.magFilter = THREE.LinearFilter;
      tex.anisotropy = maxAniso;
      tex.flipY = true;
      tex.needsUpdate = true;
      this._midSatCache[siteKey] = tex;
      if (this._activeSiteKey === siteKey) apply(tex);
    }, undefined, () => {
      if (this._activeSiteKey === siteKey) u.uMidSatMix.value = 0.0;
    });
  }

  _loadTightSatPatch(siteKey) {
    if (!this.earthMat || !this.earthMat.uniforms) return;
    const u = this.earthMat.uniforms;
    const b = TIGHT_SAT_BOUNDS[siteKey];
    if (!b) {
      u.uTightSatMix.value = 0.0;
      return;
    }
    const apply = (tex) => {
      u.uTightSatTex.value = tex;
      u.uTightBounds.value.set(b.latMin * DEG, b.latMax * DEG, b.lonMin * DEG, b.lonMax * DEG);
      u.uTightSatMix.value = 1.0;
    };
    if (this._tightSatCache[siteKey]) {
      apply(this._tightSatCache[siteKey]);
      return;
    }
    u.uTightSatMix.value = 0.0;
    const loader = new THREE.TextureLoader();
    const maxAniso = Math.min(8, this.renderer.capabilities.getMaxAnisotropy ? this.renderer.capabilities.getMaxAnisotropy() : 4);
    frLoadProgressive(loader, './assets/pads/' + siteKey + '_tight_2048.webp' + PAD_ASSET_VER, (tex) => {
      tex.wrapS = THREE.ClampToEdgeWrapping;
      tex.wrapT = THREE.ClampToEdgeWrapping;
      tex.minFilter = THREE.LinearMipmapLinearFilter;
      tex.magFilter = THREE.LinearFilter;
      tex.anisotropy = maxAniso;
      tex.flipY = true;
      tex.needsUpdate = true;
      this._tightSatCache[siteKey] = tex;
      if (this._activeSiteKey === siteKey) apply(tex);
    }, undefined, () => {
      if (this._activeSiteKey === siteKey) u.uTightSatMix.value = 0.0;
    });
  }

  _loadPadGround(F, rig) {
    const key = resolvePadGroundKey(F && F.site);
    const setter = rig && rig.padMesh && rig.padMesh.userData ? rig.padMesh.userData.setGroundImagery : null;
    if (!key || !setter) return;
    const stackKm = (F && F.meta && isNum(F.meta.stack_height_km)) ? F.meta.stack_height_km : (REAL_STACK_H_KM[F.family] || REAL_STACK_H_KM.falcon);
    const kmPerLocal = stackKm / rig.dim.totalH;
    const az = isNum(F.azimuth) ? F.azimuth * DEG : this.az;
    const apply = (tex) => { if (this.simRig === rig) setter(tex, az, kmPerLocal, PAD_GROUND_HALF_KM); };
    if (this._padGroundCache[key]) { apply(this._padGroundCache[key]); return; }
    const loader = new THREE.TextureLoader();
    const maxAniso = Math.min(8, this.renderer.capabilities.getMaxAnisotropy ? this.renderer.capabilities.getMaxAnisotropy() : 4);
    frLoadProgressive(loader, './assets/pads/' + key + '_ground_2048.webp' + PAD_ASSET_VER, (tex) => {
      tex.wrapS = THREE.ClampToEdgeWrapping;
      tex.wrapT = THREE.ClampToEdgeWrapping;
      tex.minFilter = THREE.LinearMipmapLinearFilter;
      tex.magFilter = THREE.LinearFilter;
      tex.anisotropy = maxAniso;
      tex.flipY = true;
      tex.needsUpdate = true;
      this._padGroundCache[key] = tex;
      apply(tex);
    }, undefined, () => {});
  }

  setImageryMode(mode, customUrl, lockedOffline) {
    this._imageryLockedOffline = Boolean(lockedOffline);
    if (mode === 'blue') {
      this._imageryMode = 'blue';
      this._liveTileToken++;
      if (this.earthMat && this.earthMat.uniforms) {
        this.earthMat.uniforms.uLiveSatMix.value = 0.0;
        if (this.earthMat.uniforms.uTelemetryBlue) this.earthMat.uniforms.uTelemetryBlue.value = 1.0;
      }
      return { ok: true, mode: 'blue' };
    }
    if (this._imageryLockedOffline || mode === 'offline') {
      this._imageryMode = 'offline';
      this._liveTileToken++;
      if (this.earthMat && this.earthMat.uniforms) {
        this.earthMat.uniforms.uLiveSatMix.value = 0.0;
        if (this.earthMat.uniforms.uTelemetryBlue) this.earthMat.uniforms.uTelemetryBlue.value = 0.0;
      }
      return { ok: true, mode: 'offline' };
    }
    if (mode === 'custom') {
      const tpl = String(customUrl || '').trim();
      if (!/^https?:\/\//i.test(tpl) || !tpl.includes('{z}') || !tpl.includes('{x}') || !tpl.includes('{y}')) {
        return { ok: false, error: 'URL must start with http(s):// and include {z}, {x}, and {y}' };
      }
      this._customTileUrl = tpl;
      this._imageryMode = 'custom';
      if (this.earthMat && this.earthMat.uniforms && this.earthMat.uniforms.uTelemetryBlue) {
        this.earthMat.uniforms.uTelemetryBlue.value = 0.0;
      }
      this._loadLiveTileOverlay(tpl);
      return { ok: true, mode: 'custom' };
    }
    if (mode === 'eox') {
      this._imageryMode = 'eox';
      if (this.earthMat && this.earthMat.uniforms && this.earthMat.uniforms.uTelemetryBlue) {
        this.earthMat.uniforms.uTelemetryBlue.value = 0.0;
      }
      this._loadLiveTileOverlay(EOX_S2_TILE_URL);
      return { ok: true, mode: 'eox' };
    }
    return { ok: false, error: 'Unknown imagery mode' };
  }

  _loadLiveTileOverlay(templateUrl) {
    if (this._imageryLockedOffline || this._imageryMode === 'offline' || this._imageryMode === 'blue') return;
    if (!this.F || !this.F.site || !this.earthMat || !this.earthMat.uniforms) return;
    const token = ++this._liveTileToken;
    const clat = this.F.site.lat;
    const clon = this.F.site.lon;
    const z = 7;
    const n = 1 << z;
    const lonToTileX = (lon) => Math.floor(((lon + 180) / 360) * n);
    const latToTileY = (lat) => {
      const r = lat * DEG;
      return Math.floor((1 - Math.log(Math.tan(r) + 1 / Math.cos(r)) / Math.PI) / 2 * n);
    };
    const tileXToLon = (x) => (x / n) * 360 - 180;
    const tileYToLat = (y) => Math.atan(Math.sinh(Math.PI * (1 - (2 * y) / n))) / DEG;

    const cx = lonToTileX(clon);
    const cy = latToTileY(clat);
    const x0 = cx - 2, x1 = cx + 1;
    const y0 = Math.max(0, cy - 2), y1 = Math.min(n - 1, cy + 1);
    const cols = x1 - x0 + 1;
    const rows = y1 - y0 + 1;

    const mercCanvas = document.createElement('canvas');
    mercCanvas.width = cols * 256;
    mercCanvas.height = rows * 256;
    const mctx = mercCanvas.getContext('2d');
    if (!mctx) return;

    const loadTile = (tx, ty) => new Promise((resolve) => {
      const wx = ((tx % n) + n) % n;
      const url = templateUrl
        .replace(/\{z\}/g, String(z))
        .replace(/\{x\}/g, String(wx))
        .replace(/\{y\}/g, String(ty));
      const img = new Image();
      img.crossOrigin = 'anonymous';
      img.onload = () => resolve({ img, tx, ty });
      img.onerror = () => resolve({ img: null, tx, ty });
      img.src = url;
    });

    const jobs = [];
    for (let ty = y0; ty <= y1; ty++) {
      for (let tx = x0; tx <= x1; tx++) jobs.push(loadTile(tx, ty));
    }

    Promise.all(jobs).then((tiles) => {
      if (token !== this._liveTileToken || this._imageryLockedOffline || this._imageryMode === 'offline' || this._imageryMode === 'blue') return;
      let loaded = 0;
      for (const t of tiles) {
        if (t.img) {
          mctx.drawImage(t.img, (t.tx - x0) * 256, (t.ty - y0) * 256, 256, 256);
          loaded++;
        }
      }
      if (!loaded) {
        this.earthMat.uniforms.uLiveSatMix.value = 0.0;
        return;
      }
      // Reproject Web Mercator rows to linear equirectangular latitude for exact spherical alignment
      const lonMin = tileXToLon(x0);
      const lonMax = tileXToLon(x1 + 1);
      const latMax = tileYToLat(y0);
      const latMin = tileYToLat(y1 + 1);
      const mercYTop = Math.log(Math.tan(Math.PI / 4 + (latMax * DEG) / 2));
      const mercYBot = Math.log(Math.tan(Math.PI / 4 + (latMin * DEG) / 2));

      const eqCanvas = document.createElement('canvas');
      eqCanvas.width = mercCanvas.width;
      eqCanvas.height = mercCanvas.height;
      const ectx = eqCanvas.getContext('2d');
      if (!ectx) return;
      const H = eqCanvas.height;
      const W = eqCanvas.width;
      for (let row = 0; row < H; row++) {
        const lat = latMax - (row / Math.max(1, H - 1)) * (latMax - latMin);
        const my = Math.log(Math.tan(Math.PI / 4 + (lat * DEG) / 2));
        const srcRow = clamp(((mercYTop - my) / Math.max(1e-9, mercYTop - mercYBot)) * (H - 1), 0, H - 1);
        ectx.drawImage(mercCanvas, 0, Math.floor(srcRow), W, 1, 0, row, W, 1);
      }

      const prevTex = this.earthMat.uniforms.uLiveSatTex.value;
      const tex = new THREE.CanvasTexture(eqCanvas);
      tex.wrapS = THREE.ClampToEdgeWrapping;
      tex.wrapT = THREE.ClampToEdgeWrapping;
      tex.minFilter = THREE.LinearMipmapLinearFilter;
      tex.magFilter = THREE.LinearFilter;
      tex.flipY = true;
      tex.needsUpdate = true;
      this.earthMat.uniforms.uLiveSatTex.value = tex;
      this.earthMat.uniforms.uLiveBounds.value.set(latMin * DEG, latMax * DEG, lonMin * DEG, lonMax * DEG);
      this.earthMat.uniforms.uLiveSatMix.value = 1.0;
      if (prevTex && prevTex.dispose) prevTex.dispose();
    });
  }

  setCoastlines(json) {
    if (!json || !Array.isArray(json.lines)) return;
    let segs = 0;
    for (const l of json.lines) if (Array.isArray(l) && l.length >= 4) segs += (l.length >> 1) - 1;
    if (!segs) return;
    const pos = new Float32Array(segs * 6);
    let o = 0;
    for (const l of json.lines) {
      if (!Array.isArray(l) || l.length < 4) continue;
      const n = l.length >> 1;
      for (let i = 0; i < n - 1; i++) {
        const lo0 = l[2 * i], la0 = l[2 * i + 1], lo1 = l[2 * i + 2], la1 = l[2 * i + 3];
        if (!isNum(lo0) || !isNum(la0) || !isNum(lo1) || !isNum(la1)) continue;
        llToVec(la0, lo0, _a, R_COAST); llToVec(la1, lo1, _b, R_COAST);
        pos[o++] = _a.x; pos[o++] = _a.y; pos[o++] = _a.z;
        pos[o++] = _b.x; pos[o++] = _b.y; pos[o++] = _b.z;
      }
    }
    const geo = new THREE.BufferGeometry();
    geo.setAttribute('position', new THREE.BufferAttribute(pos.subarray(0, o), 3));
    if (this.coast) { this.scene.remove(this.coast); this.coast.geometry.dispose(); this.coast.material.dispose(); }
    this.coast = new THREE.LineSegments(geo, new THREE.LineBasicMaterial({ color: 0x86c4e2, transparent: true, opacity: 0.16, depthWrite: false }));
    this.coastLines = this.coast;
    this.scene.add(this.coast);
    if (this.earthMat) {
      const maskTex = buildEarthMaskTexture(json);
      if (this.earthMaskTex) this.earthMaskTex.dispose();
      this.earthMaskTex = maskTex;
      this.earthMat.uniforms.uLand.value = maskTex;
    }
  }

  _makeSite() {
    const mk = () => {
      const m = new THREE.Mesh(
        new THREE.RingGeometry(0.88, 1, 64),
        new THREE.MeshBasicMaterial({ color: 0xbfe6ff, transparent: true, opacity: 0, side: THREE.DoubleSide, depthWrite: false, blending: THREE.AdditiveBlending }),
      );
      m.visible = false;
      this.scene.add(m);
      return m;
    };
    this.ring1 = mk(); this.ring2 = mk();
    this.siteDot = new THREE.Sprite(new THREE.SpriteMaterial({ map: this.texGlow, color: 0xcfeaff, transparent: true, depthTest: false, depthWrite: false, sizeAttenuation: false, blending: THREE.AdditiveBlending }));
    this.siteDot.scale.setScalar(0.022);
    this.siteDot.visible = false;
    this.siteDot.renderOrder = 4;
    this.scene.add(this.siteDot);
    this.sitePos = new THREE.Vector3(1, 0, 0);
  }

  _makeSimAtmosphere() {
    this.simSunLight = new THREE.DirectionalLight(0xfff8ef, 2.45);
    this.simSunLight.position.set(10, 4, 3);
    this.simSunLight.castShadow = false;
    this.simSunLight.shadow.mapSize.set(1024, 1024);
    this.simSunLight.shadow.bias = -0.0005;
    this.simSunLight.shadow.normalBias = 0.000035;
    this.scene.add(this.simSunLight);
    this.scene.add(this.simSunLight.target);
    this._lastShadowSpan = 0;
    this.simHemiLight = new THREE.HemisphereLight(0x9bc8ff, 0x1b2e4c, 0.78);
    this.scene.add(this.simHemiLight);
    // Cool blue earthshine fill light from below
    this.simFillLight = new THREE.DirectionalLight(0x7eb8ff, 0.95);
    this.simFillLight.position.set(-8, -4, -5);
    this.scene.add(this.simFillLight);

    this.uSkyUp = { value: new THREE.Vector3(0, 1, 0) };
    this.uSkyAlt = { value: 0 };
    this.skyDomeMat = createSkyDomeMaterial(this.uSkyUp, this.uSkyAlt, this.uSun);
    this.skyDome = new THREE.Mesh(
      new THREE.SphereGeometry(28, 40, 28),
      this.skyDomeMat,
    );
    this.skyDome.visible = true;
    this.skyDome.frustumCulled = false;
    this.skyDome.renderOrder = -2;
    this.scene.add(this.skyDome);
  }

  _initBloom() {
    try {
      const isWebGL2 = this.renderer.capabilities && this.renderer.capabilities.isWebGL2;
      const rtType = isWebGL2 ? THREE.HalfFloatType : THREE.UnsignedByteType;
      const opts = {
        type: rtType,
        minFilter: THREE.LinearFilter,
        magFilter: THREE.LinearFilter,
        format: THREE.RGBAFormat,
        depthBuffer: false,
        stencilBuffer: false,
      };
      const sceneOpts = {
        type: rtType,
        minFilter: THREE.LinearFilter,
        magFilter: THREE.LinearFilter,
        format: THREE.RGBAFormat,
        depthBuffer: true,
        stencilBuffer: false,
        samples: isWebGL2 ? 4 : 0,
      };
      const mats = createBloomMaterials();
      const fsScene = new THREE.Scene();
      const fsCam = new THREE.OrthographicCamera(-1, 1, 1, -1, 0, 1);
      const fsQuad = new THREE.Mesh(new THREE.PlaneGeometry(2, 2), mats.composite);
      fsQuad.frustumCulled = false;
      fsScene.add(fsQuad);

      this._bloom = {
        sceneRT: new THREE.WebGLRenderTarget(2, 2, sceneOpts),
        rtA: new THREE.WebGLRenderTarget(2, 2, opts),
        rtB: new THREE.WebGLRenderTarget(2, 2, opts),
        mats,
        fsScene,
        fsCam,
        fsQuad,
        bw: 2,
        bh: 2,
      };
    } catch (_) {
      this._bloom = null;
    }
  }

  _resizeBloom(pw, ph) {
    if (!this._bloom) return;
    const w = Math.max(2, pw | 0);
    const h = Math.max(2, ph | 0);
    const bw = Math.max(2, (w * 0.5) | 0);
    const bh = Math.max(2, (h * 0.5) | 0);
    this._bloom.sceneRT.setSize(w, h);
    this._bloom.rtA.setSize(bw, bh);
    this._bloom.rtB.setSize(bw, bh);
    this._bloom.bw = bw;
    this._bloom.bh = bh;
  }

  _renderWithBloom(cam) {
    const b = this._bloom;
    const r = this.renderer;
    // 1. Render main scene in linear HDR
    r.setRenderTarget(b.sceneRT);
    r.clear();
    r.render(this.scene, cam);

    // 2. Half-res bright-pass extract (threshold 0.88)
    b.mats.extract.uniforms.uScene.value = b.sceneRT.texture;
    b.fsQuad.material = b.mats.extract;
    r.setRenderTarget(b.rtA);
    r.render(b.fsScene, b.fsCam);

    // 3. Two-iteration separable 9-tap Gaussian blur (tight + wide halo)
    b.fsQuad.material = b.mats.blur;
    for (const spread of [1.0, 2.0]) {
      b.mats.blur.uniforms.uTex.value = b.rtA.texture;
      b.mats.blur.uniforms.uDir.value.set(spread / b.bw, 0);
      r.setRenderTarget(b.rtB);
      r.render(b.fsScene, b.fsCam);

      b.mats.blur.uniforms.uTex.value = b.rtB.texture;
      b.mats.blur.uniforms.uDir.value.set(0, spread / b.bh);
      r.setRenderTarget(b.rtA);
      r.render(b.fsScene, b.fsCam);
    }

    // 4. Composite HDR scene + selective bloom to screen with ACESFilmic + sRGB
    b.mats.composite.uniforms.uScene.value = b.sceneRT.texture;
    b.mats.composite.uniforms.uBloom.value = b.rtA.texture;
    b.fsQuad.material = b.mats.composite;
    r.setRenderTarget(null);
    r.render(b.fsScene, b.fsCam);
  }

  // ------------------------------------------------------------ flight data

  _disposeGroup(grp) {
    if (!grp) return;
    for (let i = grp.children.length - 1; i >= 0; i--) {
      const o = grp.children[i];
      grp.remove(o);
      if (o.isGroup) this._disposeGroup(o);
      if (o.geometry && !o.isSprite) o.geometry.dispose();
      if (o.material) o.material.dispose();
    }
  }

  _clearFlight() {
    this.overlayGroup = null;
    if (this.simRig) { this.flightGroup.remove(this.simRig.root); this.simRig.dispose(); this.simRig = null; }
    if (this.trackGroup) { this.flightGroup.remove(this.trackGroup); this._disposeGroup(this.trackGroup); this.trackGroup = null; }
    const g = this.flightGroup;
    for (let i = g.children.length - 1; i >= 0; i--) {
      const o = g.children[i];
      g.remove(o);
      if (o.isGroup) this._disposeGroup(o);
      if (o.geometry && !o.isSprite) o.geometry.dispose();
      if (o.material) o.material.dispose();
    }
// ENDINGS BEGIN clear-orbit ICAgIGZvciAoY29uc3QgZW0gb2YgdGhpcy5lbXMpIGVtLmVsLnJlbW92ZSgpOwogICAgdGhpcy50dnMgPSBbXTsgdGhpcy5lbXMgPSBbXTsKICB9Cg==
    for (const em of this.ems) em.el.remove();
    this.tvs = []; this.ems = [];
    if (this._endingOrbitGroup) {
      this.scene.remove(this._endingOrbitGroup);
      this._disposeGroup(this._endingOrbitGroup);
      this._endingOrbitGroup = null;
      this._endingOrbitMats = null;
    }
  }
// ENDINGS END clear-orbit

// ENDINGS BEGIN build-orbit-fn ICBzZXRGbGlnaHQoRikgewo=
  _buildEndingOrbit(F) {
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
// ENDINGS END build-orbit-fn
// R8FIX BEGIN y02-helper ICAgIHRoaXMuX2NsZWFyRmxpZ2h0KCk7CiAgICB0aGlzLkYgPSBGOwo=
    this._clearFlight();
    this.F = F;
    this._lastKnownAltKm = null;
// R8FIX END y02-helper
    llToVec(F.site.lat, F.site.lon, this.siteDir);
    this.az = (isNum(F.azimuth) ? F.azimuth : 90) * DEG;
    this.sitePos.copy(this.siteDir).multiplyScalar(1.0014);
    for (const r of [this.ring1, this.ring2]) {
      r.position.copy(this.sitePos);
      r.quaternion.setFromUnitVectors(Z_AXIS, this.siteDir);
      r.visible = true;
    }
    this.siteDot.position.copy(this.sitePos);
    // Exact-time astronomical sky (Sun, GMST starfield, sunlit Moon, 5 planets) & satellite patch
    let siteKey = this._resolveSiteKey(F);
    try {
      this._applyExactSky(F, 0);
    } catch (_) {
      _e.crossVectors(Y_AXIS, this.siteDir);
      if (_e.lengthSq() < 1e-8) _e.set(0, 0, -1);
      _e.normalize();
      this.uSun.value.copy(this.siteDir).multiplyScalar(0.8).addScaledVector(_e, 0.55).addScaledVector(Y_AXIS, 0.2).normalize();
      if (this.simSunLight) this.simSunLight.position.copy(this.uSun.value).multiplyScalar(12);
    }
    this._activeSiteKey = siteKey;
    this._loadRegSatPatch(siteKey);
    this._loadMidSatPatch(siteKey);
    this._loadPadSatPatch(siteKey);
    this._loadTightSatPatch(siteKey);
    if (!this._imageryLockedOffline && this._imageryMode === 'eox') {
      this._loadLiveTileOverlay(EOX_S2_TILE_URL);
    } else if (!this._imageryLockedOffline && this._imageryMode === 'custom' && this._customTileUrl) {
      this._loadLiveTileOverlay(this._customTileUrl);
    } else if (this.earthMat && this.earthMat.uniforms) {
      this.earthMat.uniforms.uLiveSatMix.value = 0.0;
    }
    this.lastP.copy(this.siteDir);

    this.tvs = F.vehicles.map((v) => this._makeTV(v));
    this.upperTv = this.tvs.find((tv) => tv.v === F.upper) || null;
    const seco = F.events.find((e) => e.key === 'seco');
    this.secoT = seco ? seco.t : Infinity;
// ENDINGS BEGIN set-orbit ICAgIHRoaXMuc1B1bGwgPSAwOwo=
    this.sPull = 0;
    this._buildEndingOrbit(F);
// ENDINGS END set-orbit

    for (const ev of F.events) {
      if (ev.key === 'liftoff') continue;
      const sprite = new THREE.Sprite(new THREE.SpriteMaterial({ map: this.texDiamond, color: ev.color, transparent: true, opacity: 0.3, depthTest: false, depthWrite: false, sizeAttenuation: false }));
      sprite.scale.setScalar(ev.quiet ? 0.011 : 0.016);
      sprite.renderOrder = 5;
      this.flightGroup.add(sprite);
      const el = document.createElement('div');
      el.className = 'evl';
      el.style.setProperty('--c', ev.color);
      const inner = document.createElement('div');
      inner.className = 'evl-in';
      const b = document.createElement('b');
      b.textContent = ev.title;
      inner.appendChild(b);
      if (ev.valueText) { const sp = document.createElement('span'); sp.textContent = ev.valueText; inner.appendChild(sp); }
      el.appendChild(inner);
      this.labelLayer.appendChild(el);
      this.ems.push({ ev, sprite, el, pos: new THREE.Vector3(), ok: false, on: false });
    }
    this.simRig = new SimVehicleRig(F.family, F.name);
    this.simWake = new AscentWake();
    this.simRig.root.add(this.simWake.mesh);
    this.simSmoke = new ExhaustSmoke(getSoftTexture());
    this.simRig.root.add(this.simSmoke.group);
    // Place launchpad silhouette & liftoff steam at siteDir aligned with launch azimuth
    const _pe = new THREE.Vector3().crossVectors(Y_AXIS, this.siteDir);
    if (_pe.lengthSq() < 1e-8) _pe.set(0, 0, -1);
    _pe.normalize();
    const _pn = new THREE.Vector3().crossVectors(this.siteDir, _pe).normalize();
    const _pfw = _pn.clone().multiplyScalar(Math.cos(this.az)).addScaledVector(_pe, Math.sin(this.az)).normalize();
    const _pr = new THREE.Vector3().crossVectors(_pfw, this.siteDir).normalize();
    const _pmat = new THREE.Matrix4().makeBasis(_pr, this.siteDir, _pfw.clone().negate());
    this.simRig.padGroup.position.copy(this.siteDir).multiplyScalar(1.00009);
    this.simRig.padGroup.quaternion.setFromRotationMatrix(_pmat);
    this.flightGroup.add(this.simRig.root);
    this._loadPadGround(F, this.simRig);
    this._rebuild();
    this._snap = true;
  }

  _makeTV(v) {
    const n = v.n, d = v.d;
    const lat = Array.isArray(d.lat) ? d.lat : [], lon = Array.isArray(d.lon) ? d.lon : [];
    const altA = Array.isArray(d.alt_km) ? d.alt_km : [], st = Array.isArray(d.alt_status) ? d.alt_status : [];
    const dirs = new Float32Array(n * 3), alt = new Float32Array(n), arc = new Float32Array(n), model = new Uint8Array(n);

    // Render-only altitude: the overlay reads integer km above 100 km, which
    // shows as a staircase once exaggerated. Smooth per contiguous run; the
    // HUD and charts keep reading the raw values from v.d.
    const raw = new Float32Array(n);
    for (let i = 0; i < n; i++) raw[i] = isNum(altA[i]) ? Math.max(0, altA[i]) : NaN;
    const sm = smoothRuns(smoothRuns(raw, SMOOTH_HALF), SMOOTH_HALF);

    // Render-only gap bridge: inside an internal altitude dropout, interpolate linearly between the
    // smoothed samples on both sides instead of holding the last altitude (which froze the climb and
    // made the vehicle fly level, looking stopped, until the data returned). Leading and trailing
    // dropouts keep the previous behaviour. HUD and charts still read the raw values.
    const rb = new Float32Array(sm);
    for (let i = 0; i < n; i++) {
      if (rb[i] === rb[i]) continue;
      let j = i;
      while (j + 1 < n && rb[j + 1] !== rb[j + 1]) j++;
      let isPartialGap = false;
      for (let k = i; k <= j; k++) if (st[k] === 'gap') { isPartialGap = true; break; }
      if (i > 0 && j + 1 < n && !isPartialGap) {
        const a0 = rb[i - 1], a1 = rb[j + 1], span = (j + 1) - (i - 1);
        for (let k = i; k <= j; k++) rb[k] = a0 + (a1 - a0) * ((k - (i - 1)) / span);
      }
      i = j + 1;
    }

    // Compute default launch azimuth tangent vector for extrapolating missing lat/lon spans (e.g. ussf-317)
    const _extE = new THREE.Vector3().crossVectors(Y_AXIS, this.siteDir);
    if (_extE.lengthSq() < 1e-8) _extE.set(0, 0, -1);
    _extE.normalize();
    const _extN = new THREE.Vector3().crossVectors(this.siteDir, _extE).normalize();
    const _extTang = new THREE.Vector3().copy(_extN).multiplyScalar(Math.cos(this.az)).addScaledVector(_extE, Math.sin(this.az)).normalize();
    const _prevDir = new THREE.Vector3();
    const _lastStep = new THREE.Vector3();
    const spdArr = d.speed_kmh || [];

    let lastAlt = 0, acc = 0, havePrev = false, haveStep = false;
    for (let i = 0; i < n; i++) {
      if (isNum(lat[i]) && isNum(lon[i])) {
        llToVec(lat[i], lon[i], _a);
        dirs[3 * i] = _a.x; dirs[3 * i + 1] = _a.y; dirs[3 * i + 2] = _a.z;
        if (havePrev) {
          const stepLen = _b.distanceTo(_a);
          acc += stepLen;
          if (stepLen > 1e-7) {
            _lastStep.subVectors(_a, _b).normalize();
            haveStep = true;
          }
        }
        _b.copy(_a); havePrev = true;
      } else if (havePrev) {
        // Extrapolate smoothly along last valid horizontal direction using speed_kmh (or hold last position)
        const dtS = i > 0 ? Math.max(0, Math.min(5, v.t[i] - v.t[i - 1])) : 1;
        const vKmh = isNum(spdArr[i]) ? Math.max(0, spdArr[i]) : 0;
        const dsRad = ((vKmh / 3600) * dtS * 0.65) / R_KM;
        _prevDir.copy(_b);
        if (dsRad > 1e-8) {
          const tang = haveStep ? _lastStep : _extTang;
          _a.copy(_prevDir).addScaledVector(tang, dsRad).normalize();
          acc += _prevDir.distanceTo(_a);
        } else {
          _a.copy(_prevDir);
        }
        dirs[3 * i] = _a.x; dirs[3 * i + 1] = _a.y; dirs[3 * i + 2] = _a.z;
        _b.copy(_a);
      } else {
        // Before first valid lat/lon (e.g. late-start telemetry): anchor at launch site
        _a.copy(this.siteDir);
        dirs[3 * i] = _a.x; dirs[3 * i + 1] = _a.y; dirs[3 * i + 2] = _a.z;
        _b.copy(_a); havePrev = true;
      }
      arc[i] = acc;
      if (rb[i] === rb[i]) lastAlt = Math.max(0, rb[i]);
      alt[i] = lastAlt;
      const ts_m = Array.isArray(v.d.track_status) ? v.d.track_status : []; model[i] = (st[i] === 'model' || ts_m[i] === 'model' || !(typeof (v.d.alt_km && v.d.alt_km[i]) === 'number' && isFinite(v.d.alt_km[i]))) ? 1 : 0;
    }
    const segs = Math.max(1, n - 1);
    const colV = hexVec(v.color);
    const lineGeo = (withColor) => {
      const g = new THREE.BufferGeometry();
      g.setAttribute('position', new THREE.BufferAttribute(new Float32Array(segs * 6), 3));
      if (withColor) g.setAttribute('color', new THREE.BufferAttribute(new Float32Array(segs * 6), 3));
      return g;
    };
    const gap = new Uint8Array(n); for (let i = 0; i < n; i++) gap[i] = (st[i] === 'gap') ? 1 : 0;
    const tv = { v, n, segs, dirs, alt, arc, model, gap, P: new Float32Array(n * 3), pos: new THREE.Vector3(), valid: false, col: new THREE.Color(v.color) };
    const f0 = v.fidx(v.showFrom);
    tv.i0 = f0 > 0 ? Math.min(segs, Math.floor(f0)) : 0;

    // full path: continuous; modelled spans are dimmed through vertex colours
    tv.full = new THREE.LineSegments(lineGeo(true), new THREE.LineBasicMaterial({ color: 0xffffff, vertexColors: true, transparent: true, opacity: 0.3, depthWrite: false }));
    tv.ground = new THREE.LineSegments(lineGeo(false), new THREE.LineBasicMaterial({ color: v.color, transparent: true, opacity: 0.2, depthWrite: false }));
    tv.full.geometry.setDrawRange(tv.i0 * 2, (segs - tv.i0) * 2);
    tv.ground.geometry.setDrawRange(tv.i0 * 2, (segs - tv.i0) * 2);
    tv.flown = makeRibbon(segs, colV, 5, this.shared);
    tv.trail = makeRibbon(TRAIL_N, colV, 9, this.shared);
    const dg = new THREE.BufferGeometry();
    dg.setAttribute('position', new THREE.BufferAttribute(new Float32Array(6), 3));
    tv.drop = new THREE.Line(dg, new THREE.LineBasicMaterial({ color: v.color, transparent: true, opacity: 0.45, depthWrite: false }));
    const smt = (color, op) => new THREE.SpriteMaterial({ map: this.texGlow, color, opacity: op, transparent: true, depthTest: false, depthWrite: false, sizeAttenuation: false, blending: THREE.AdditiveBlending });
    tv.glow = new THREE.Sprite(smt(v.color, 1));
    tv.core = new THREE.Sprite(smt(0xffffff, 1));
    tv.glow.renderOrder = 6; tv.core.renderOrder = 7;
    tv.core.scale.setScalar(0.02);
    for (const o of [tv.ground, tv.full, tv.flown.mesh, tv.trail.mesh, tv.drop, tv.glow, tv.core]) {
      o.frustumCulled = false;
      this.flightGroup.add(o);
    }
    tv.flown.geo.setDrawRange(0, 0);
    return tv;
  }

  // Attitude-only flight-path angle. Returns the sampled gamma when present. Inside a gamma dropout
  // (for example OCR altitude or speed missing around hot staging) it carries the last known gamma and eases into the next
  // known gamma near the end of the dropout, or carries the nearest valid gamma when the dropout
  // runs to an end of the data, so the vehicle keeps its flight-path attitude instead of snapping to
  // the 90 deg vertical fallback in computeAttitude. HUD readouts of raw telemetry are not changed.
  _buildSmoothGamma(v) {
    if (v._smoothGamma) return v._smoothGamma;
    const raw = (v.d && Array.isArray(v.d.gamma_deg)) ? v.d.gamma_deg : [];
    const alt = (v.d && Array.isArray(v.d.alt_km)) ? v.d.alt_km : [];
    const spd = (v.d && Array.isArray(v.d.speed_kmh)) ? v.d.speed_kmh : [];
    const n = v.n;
    const out = new Float32Array(n);
    // Helper: 13-second linear regression FPA from altitude and speed (F-35 / R-04)
    const regFpa = (idx, minSpan = 0.4) => {
      const sp = isNum(spd[idx]) ? spd[idx] : null;
      if (sp === null || sp < 100) return NaN;
      const t0 = v.t[idx];
      let sumT = 0, sumA = 0, sumTT = 0, sumTA = 0, cnt = 0;
      let minA = Infinity, maxA = -Infinity;
      for (let k = Math.max(0, idx - 8); k <= Math.min(n - 1, idx + 8); k++) {
        const dt = v.t[k] - t0;
        if (Math.abs(dt) > 6.5) continue;
        const a = alt[k];
        if (isNum(a)) {
          sumT += dt; sumA += a; sumTT += dt * dt; sumTA += dt * a; cnt++;
          if (a < minA) minA = a;
          if (a > maxA) maxA = a;
        }
      }
      if (cnt < 5 || (maxA - minA) < minSpan) return NaN;
      const denom = cnt * sumTT - sumT * sumT;
      if (Math.abs(denom) < 1e-9) return NaN;
      const dAlt = (cnt * sumTA - sumT * sumA) / denom;
      const vKms = sp / 3600.0;
      if (vKms <= 1e-4) return NaN;
      return Math.asin(clamp(dAlt / vKms, -1, 1)) * (180 / Math.PI);
    };

    // Pass 1: derive first-minute angle from flight data (F-35 / R-04).
    // Below 1 km stay strictly vertical (90 deg); above 1 km follow the 13 s altitude-rate line fit.
    const clean = new Float32Array(n);
    for (let i = 0; i < n; i++) {
      const tt = v.t[i];
      let g = isNum(raw[i]) ? clamp(raw[i], -89, 90) : NaN;
      const al = isNum(alt[i]) ? alt[i] : null;
      if (tt <= 0 || (tt < 45 && (al === null || al < 1.0))) {
        g = 90;
      } else if (tt > 0 && tt < 95 && v.role === 'first') {
        const rf = regFpa(i, 0.4);
        if (isNum(rf)) {
          g = clamp(rf, 10, 90);
        } else if (isNum(g) && g < 10) {
          g = NaN;
        }
      } else if (tt >= 15 && tt < 75 && v.role === 'first' && isNum(g) && g < 10) {
        g = NaN;
      }
      clean[i] = g;
    }
    // Fill NaN gaps via smoothstep blend (preserving dropout hold behavior)
    for (let i = 0; i < n; i++) {
      if (clean[i] === clean[i]) continue;
      let p = i - 1;
      while (p >= 0 && clean[p] !== clean[p]) p--;
      let q = i + 1;
      while (q < n && clean[q] !== clean[q]) q++;
      if (p >= 0 && q < n) {
        const tp = v.t[p], tq = v.t[q];
        const w = Math.min(GAMMA_BLEND_S, (tq - tp) / 3);
        let u = (w > 0 && v.t[i] > tq - w) ? clamp((v.t[i] - (tq - w)) / w, 0, 1) : 0;
        u = u * u * (3 - 2 * u);
        clean[i] = clean[p] + (clean[q] - clean[p]) * u;
      } else if (p >= 0) {
        clean[i] = clean[p];
      } else if (q < n) {
        clean[i] = clean[q];
      } else {
        clean[i] = 90;
      }
    }
    if (v.role === 'first') {
      // Pass 2: Pool Adjacent Violators (isotonic non-increasing regression) over T+0..90 s
      // so quantized altitude dips never bias the monotonic curve downward, keeping below 1 km anchored at 90 deg.
      const eIdx = [];
      for (let i = 0; i < n; i++) {
        if (v.t[i] >= 0 && v.t[i] <= 90) eIdx.push(i);
      }
      if (eIdx.length > 1) {
        const blocks = [];
        for (let j = 0; j < eIdx.length; j++) {
          const idx = eIdx[j], tt = v.t[idx], al = isNum(alt[idx]) ? alt[idx] : null;
          const wt = (tt <= 0 || (tt < 45 && (al === null || al < 1.0))) ? 1e6 : 1;
          blocks.push({ sw: clean[idx] * wt, w: wt, cnt: 1 });
          while (blocks.length >= 2 && (blocks[blocks.length - 2].sw / blocks[blocks.length - 2].w) < (blocks[blocks.length - 1].sw / blocks[blocks.length - 1].w)) {
            const b2 = blocks.pop();
            const b1 = blocks[blocks.length - 1];
            b1.sw += b2.sw; b1.w += b2.w; b1.cnt += b2.cnt;
          }
        }
        let pos = 0;
        for (const b of blocks) {
          const val = b.sw / b.w;
          for (let k = 0; k < b.cnt; k++) clean[eIdx[pos++]] = val;
        }
      }
    }
    // Pass 3: 5-point median filter outside early ascent (early ascent already isotonic)
    const med = new Float32Array(n);
    const win = [];
    for (let i = 0; i < n; i++) {
      if (v.role === 'first' && v.t[i] >= 0 && v.t[i] <= 90) {
        med[i] = clean[i];
        continue;
      }
      win.length = 0;
      for (let k = Math.max(0, i - 2); k <= Math.min(n - 1, i + 2); k++) win.push(clean[k]);
      win.sort((a, b) => a - b);
      med[i] = win[win.length >> 1];
    }
    // Pass 4: rate-limited smoothing (<= 1.8 deg/s before Max Q, monotonic non-increasing liftoff..Max Q, strictly 90 deg below 1 km)
    out[0] = med[0];
    for (let i = 1; i < n; i++) {
      const tt = v.t[i];
      const al = isNum(alt[i]) ? alt[i] : null;
      const dtS = Math.max(0.2, Math.min(5, tt - v.t[i - 1]));
      const earlyAscent = (tt > 0 && tt <= 90 && v.role === 'first');
      const maxStep = (earlyAscent ? 1.8 : 3.0) * dtS;
      let target = med[i];
      if (tt <= 0 || (tt < 45 && (al === null || al < 1.0))) {
        target = 90;
      }
      if (earlyAscent && target > out[i - 1]) {
        target = out[i - 1];
      }
      const diff = target - out[i - 1];
      out[i] = out[i - 1] + clamp(diff, -maxStep, maxStep);
      if (tt <= 0 || (tt < 45 && (al === null || al < 1.0))) {
        out[i] = 90;
      }
    }
    // Guarantee pad vertical at t<=0
    for (let i = 0; i < n && v.t[i] <= 0.5; i++) out[i] = 90;
    v._smoothGamma = out;
    return out;
  }

  // BH-88: webcast-measured ship body roll schedule from attitude_cues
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

  _gammaAt(v, t) {
    if (!v) return 90;
    if (t <= 0) return 90;
    const sg = this._buildSmoothGamma(v);
    const n = v.n;
    if (!n) return 90;
    if (t < v.t0) {
      // Smoothly bridge from 90 deg at T+0 to first known gamma at v.t0 (e.g. Crew-12 T+32s)
      const u = clamp(t / Math.max(1, v.t0), 0, 1);
      const su = u * u * (3 - 2 * u);
      return 90 + (sg[0] - 90) * su;
    }
    if (t >= v.t1) return sg[n - 1];
    const f = v.fidx(t);
    if (f < 0) return sg[n - 1];
    const i = Math.min(n - 1, Math.floor(f));
    const j = Math.min(n - 1, i + 1);
    const u = f - i;
    return sg[i] + (sg[j] - sg[i]) * u;
  }

  // Recompute all altitude-dependent geometry (called on flight load and exaggeration change).
  _rebuild() {
    const k = this.exag / R_KM;
    for (const tv of this.tvs) {
      const { n, dirs, alt, model, P, col } = tv;
      for (let i = 0; i < n; i++) {
        const r = 1 + alt[i] * k;
        P[3 * i] = dirs[3 * i] * r; P[3 * i + 1] = dirs[3 * i + 1] * r; P[3 * i + 2] = dirs[3 * i + 2] * r;
      }
      const fp = tv.full.geometry.attributes.position.array;
      const fc = tv.full.geometry.attributes.color.array;
      const gp = tv.ground.geometry.attributes.position.array;
      for (let i = 0; i < n - 1; i++) {
        const a = 3 * i, b = a + 3, o = 6 * i;
        const ok = P[a] === P[a] && P[b] === P[b] && !(tv.gap && (tv.gap[i] || tv.gap[i + 1]));
        const isModel = !!(model[i] || model[i + 1]);
        const dim = isModel ? MODEL_DIM : 1;
        fc[o] = fc[o + 3] = col.r * dim; fc[o + 1] = fc[o + 4] = col.g * dim; fc[o + 2] = fc[o + 5] = col.b * dim;
        if (ok) {
          gp[o] = dirs[a] * R_GROUND; gp[o + 1] = dirs[a + 1] * R_GROUND; gp[o + 2] = dirs[a + 2] * R_GROUND;
          gp[o + 3] = dirs[b] * R_GROUND; gp[o + 4] = dirs[b + 1] * R_GROUND; gp[o + 5] = dirs[b + 2] * R_GROUND;
          fp[o] = P[a]; fp[o + 1] = P[a + 1]; fp[o + 2] = P[a + 2];
          fp[o + 3] = P[b]; fp[o + 4] = P[b + 1]; fp[o + 5] = P[b + 2];
          tv.flown.set(i, P[a], P[a + 1], P[a + 2], P[b], P[b + 1], P[b + 2], 1, 1, isModel);
        } else {
          gp[o] = gp[o + 1] = gp[o + 2] = gp[o + 3] = gp[o + 4] = gp[o + 5] = 0;
          fp[o] = fp[o + 1] = fp[o + 2] = fp[o + 3] = fp[o + 4] = fp[o + 5] = 0;
          tv.flown.set(i, 0, 0, 0, 0, 0, 0, 0, 0, false);
        }
      }
      tv.full.geometry.attributes.position.needsUpdate = true;
      tv.full.geometry.attributes.color.needsUpdate = true;
      tv.ground.geometry.attributes.position.needsUpdate = true;
      tv.flown.commit();
    }
    for (const em of this.ems) {
      em.ok = false;
      const own = this.tvs.find((tv) => tv.v === em.ev.veh);
      const cands = own ? [own, ...this.tvs.filter((tv) => tv !== own)] : this.tvs;
      for (const tv of cands) {
        if (this._posAt(tv, em.ev.t, em.pos)) { em.ok = true; break; }
      }
      em.sprite.position.copy(em.pos);
      em.sprite.visible = em.ok;
    }
    this._buildGroundTrack(this.F);
  }

  _posAt(tv, t, out) {
    const v = tv.v, n = tv.n, P = tv.P;
    if (!n) return false;
    let f = v.fidx(t);
    if (f < 0) {
      // Pre-liftoff countdown or pre-telemetry hold (e.g. Crew-12 before T+32s): hold first stage upright on pad
      if (t < v.t0 && v.role === 'first') {
        out.copy(this.siteDir).multiplyScalar(1.00014);
        return true;
      }
      // At/after end of vehicle telemetry: keep the final/latest stage drawn at its last valid sample through T_end
// SHUTTLE ETSEP BEGIN hold-position ICAgICAgaWYgKHQgPiB2LnQxICYmIHRoaXMuRiAmJiB2LnQxID49IHRoaXMuRi50RW5kIC0gMTUpIHsK
      if (t > v.t1 && this.F && (v.t1 >= this.F.tEnd - 15 || (this.F.shuttleEt && v === this.F.upper))) {
// SHUTTLE ETSEP END hold-position
        f = n - 1;
      } else {
        return false;
      }
    }
    let i = Math.floor(f);
    if (i > n - 1) i = n - 1;
    if (i < 0) i = 0;
    const j = Math.min(i + 1, n - 1), u = clamp(f - i, 0, 1);
    const ax = P[3 * i];
    if (ax !== ax) return false;
    const bx = P[3 * j];
    if (bx !== bx || u <= 0) { out.set(ax, P[3 * i + 1], P[3 * i + 2]); return true; }
    out.set(ax + (bx - ax) * u, P[3 * i + 1] + (P[3 * j + 1] - P[3 * i + 1]) * u, P[3 * i + 2] + (P[3 * j + 2] - P[3 * i + 2]) * u);
    return true;
  }

  // ------------------------------------------------------------ public controls

  // BH-105: Sim vs Real ground track (surface projected, magenta dashed, same radius family as the observed track). lat/lon in degrees.
  setOverlayTrack(lat, lon) {
    if (this.overlayGroup) {
      this.flightGroup.remove(this.overlayGroup);
      this._disposeGroup(this.overlayGroup);
      this.overlayGroup = null;
    }
    if (!lat || !lon || !this.flightGroup) return 0;
    const pts = [];
    const v = new THREE.Vector3();
    for (let i = 0; i < lat.length; i++) {
      if (!isFinite(lat[i]) || !isFinite(lon[i])) continue;
      pts.push(llToVec(lat[i], lon[i], v.clone(), 1.0026));
    }
    if (pts.length < 2) return 0;
    const grp = new THREE.Group();
    const geo = new THREE.BufferGeometry().setFromPoints(pts);
    const mat = new THREE.LineDashedMaterial({ color: 0xff5ad8, dashSize: 0.01, gapSize: 0.006, transparent: true, opacity: 0.95, depthWrite: false });
    const line = new THREE.Line(geo, mat);
    line.computeLineDistances();
    line.renderOrder = 5;
    line.frustumCulled = false;
    grp.add(line);
    grp.visible = !!(this.trackGroup ? this.trackGroup.visible : this.trackVisible && this._globeLike());
    this.overlayGroup = grp;
    this.flightGroup.add(grp);
    return pts.length;
  }

  setTrackVisible(on) {
    this.trackVisible = !!on;
    if (this.trackGroup) this.trackGroup.visible = this.trackVisible && this._globeLike(); if (this.overlayGroup) this.overlayGroup.visible = this.trackGroup ? this.trackGroup.visible : false;
  }

  renderNow() {
    const cam = this.camera;
    this._updateMarine(cam);
    const inVR = this.renderer.xr && this.renderer.xr.isPresenting;
    if (inVR || !this._bloom) {
      this.renderer.render(this.scene, cam);
    } else {
      this._renderWithBloom(cam);
    }
    return this.renderer.domElement;
  }

  // BH-94: camera-ray marine backdrop. A flat sea and hazy sky split exactly at the local horizontal, so Super Heavy landing
  // and splashdown close-ups read as a low, flat ocean horizon instead of the curved globe limb.
  _ensureFlare() {
    if (this._flare) return this._flare;
    const grp = new THREE.Group();
    grp.name = 'nozzleFlare';
    const mk = (col, order) => {
      const m = new THREE.SpriteMaterial({ map: getSoftTexture(), color: col, transparent: true, opacity: 0, depthWrite: false, depthTest: false, blending: THREE.AdditiveBlending });
      const sp = new THREE.Sprite(m);
      sp.renderOrder = order;
      sp.frustumCulled = false;
      return sp;
    };
    grp.add(mk(new THREE.Color(1.0, 0.86, 0.52).multiplyScalar(1.5), 6));
    grp.add(mk(new THREE.Color(1.0, 0.97, 0.86).multiplyScalar(3.2), 6.1));
    grp.visible = false;
    this.scene.add(grp);
    this._flare = grp;
    return grp;
  }

  _ensureMarine() {
    if (this._marine) return this._marine;
    const mat = new THREE.ShaderMaterial({
      uniforms: {
        uInvProj: { value: new THREE.Matrix4() },
        uInvView: { value: new THREE.Matrix4() },
        uUp: { value: new THREE.Vector3(0, 1, 0) },
        uSkyHor: { value: new THREE.Vector3(1, 1, 1) },
        uSkyZen: { value: new THREE.Vector3(1, 1, 1) },
        uSeaFar: { value: new THREE.Vector3(0.3, 0.4, 0.4) },
        uSeaNear: { value: new THREE.Vector3(0.2, 0.3, 0.35) },
        uGain: { value: 1.0 },
        uRip: { value: 1.0 },
        uTime: { value: 0 },
      },
      vertexShader: 'varying vec2 vNdc;\nvoid main(){ vNdc = position.xy; gl_Position = vec4(position.xy, 1.0, 1.0); }',
      fragmentShader: [
        'precision highp float;',
        'uniform mat4 uInvProj; uniform mat4 uInvView; uniform vec3 uUp;',
        'uniform vec3 uSkyHor; uniform vec3 uSkyZen; uniform vec3 uSeaFar; uniform vec3 uSeaNear;',
        'uniform float uGain; uniform float uTime; uniform float uRip;',
        'varying vec2 vNdc;',
        'float h21(vec2 p){ return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453); }',
        'float vn(vec2 p){ vec2 i = floor(p); vec2 f = fract(p); f = f*f*(3.0-2.0*f);',
        '  return mix(mix(h21(i), h21(i+vec2(1,0)), f.x), mix(h21(i+vec2(0,1)), h21(i+vec2(1,1)), f.x), f.y); }',
        'void main(){',
        '  vec4 vp = uInvProj * vec4(vNdc, 1.0, 1.0);',
        '  vec3 dv = normalize(vp.xyz / vp.w);',
        '  vec3 d = normalize((uInvView * vec4(dv, 0.0)).xyz);',
        '  vec3 u = normalize(uUp);',
        '  float e = dot(d, u);',
        '  vec3 col;',
        '  if (e >= 0.0) {',
        '    float k = pow(smoothstep(0.0, 0.62, e), 0.75);',
        '    col = mix(uSkyHor, uSkyZen, k);',
        '    col += (uSkyHor - uSkyZen) * 0.10 * exp(-e * 26.0);',
        '  } else {',
        '    float ne = -e;',
        '    float far = exp(-ne * 9.0);',
        '    vec3 r1 = normalize(cross(u, abs(u.y) > 0.9 ? vec3(1.0, 0.0, 0.0) : vec3(0.0, 1.0, 0.0)));',
        '    vec3 f1 = cross(r1, u);',
        '    vec2 q = vec2(dot(d, r1), dot(d, f1)) / max(ne, 0.012);',
        '    float w = vn(q * 0.55 + vec2(uTime * 0.02, 0.0)) * 0.6 + vn(q * 1.7 - vec2(0.0, uTime * 0.03)) * 0.4;',
        '    float ripple = (w - 0.5) * 0.16 * (1.0 - far * 0.85) * uRip;',
        '    col = mix(uSeaNear, uSeaFar, far);',
        '    col *= 1.0 + ripple;',
        '    float glint = pow(max(w - 0.62, 0.0) * 2.6, 2.0) * (1.0 - far);',
        '    col += uSkyHor * glint * 0.10 * uRip;',
        '    col = mix(col, uSkyHor * 0.88, smoothstep(0.0, 0.05, 0.05 - ne) * 0.55 * uRip);',
        '  }',
        '  gl_FragColor = vec4(col * uGain, 1.0);',
        '}',
      ].join('\n'),
      depthTest: false,
      depthWrite: false,
      transparent: false,
    });
    const mesh = new THREE.Mesh(new THREE.PlaneGeometry(2, 2), mat);
    mesh.frustumCulled = false;
    mesh.renderOrder = 1.2;
    mesh.visible = false;
    mesh.name = 'marineBackdrop';
    this.scene.add(mesh);
    this._marine = mesh;
    return mesh;
  }

// R8FIX BEGIN y02-last-known-fn ICBfdXBkYXRlTWFyaW5lKGNhbSkgewo=
  _lastKnownAlt(v, t) {
    if (!v || !v.d || !Array.isArray(v.d.alt_km) || !v.n) return null;
    const idx = Math.min(v.n - 1, Math.max(0, Math.floor(v.fidx(t))));
    const alts = v.d.alt_km;
    for (let i = idx; i >= 0; i--) {
      if (isNum(alts[i])) return alts[i];
    }
    return null;
  }

  _updateMarine(cam) {
// R8FIX END y02-last-known-fn
    const want = this._marineWant;
    const m = want ? this._ensureMarine() : this._marine;
    if (!m) return;
    if (!want) {
      if (m.visible) { m.visible = false; this.cloudMat.visible = true; this.atmoMat.visible = true; }
      return;
    }
    const u = m.material.uniforms;
    cam.updateMatrixWorld(true);
    u.uInvProj.value.copy(cam.projectionMatrixInverse);
    u.uInvView.value.copy(cam.matrixWorld);
    u.uUp.value.copy(want.up);
    u.uTime.value = want.t;
    // Cue 8 landing burn: uniform olive-green marine haze; Cue 10 splashdown: pale grey-blue sky over a slate-teal sea
    const k = smooth(402.0, 407.0, want.t);
    const k7 = 1 - smooth(374.5, 378.5, want.t);
    const hz = [0.292, 0.398, 0.357], hz10 = [0.405, 0.468, 0.470];
    const slate = [0.13, 0.205, 0.275];
    const zen10 = [0.43, 0.495, 0.49];
    const far10 = [0.290, 0.420, 0.480], near10 = [0.235, 0.345, 0.400];
    const L = (c) => [Math.pow(c[0], 2.2), Math.pow(c[1], 2.2), Math.pow(c[2], 2.2)];
    const mix3 = (a, b, x) => [a[0] + (b[0] - a[0]) * x, a[1] + (b[1] - a[1]) * x, a[2] + (b[2] - a[2]) * x];
    const sH = mix3(mix3(hz, slate, k7), hz10, k), sZ = mix3(mix3(hz, slate, k7), zen10, k), sF = mix3(mix3(hz, slate, k7), far10, k), sN = mix3(mix3(hz, slate, k7), near10, k);
    const lH = L(sH), lZ = L(sZ), lF = L(sF), lN = L(sN);
    u.uSkyHor.value.set(lH[0], lH[1], lH[2]);
    u.uSkyZen.value.set(lZ[0], lZ[1], lZ[2]);
    u.uSeaFar.value.set(lF[0], lF[1], lF[2]);
    u.uSeaNear.value.set(lN[0], lN[1], lN[2]);
    u.uRip.value = k;
    u.uGain.value = MARINE_GAIN;
    m.visible = true;
    this.cloudMat.visible = false;
    this.atmoMat.visible = false;
    if (this.skyDome) this.skyDome.visible = false;
  }

  _makeSurfaceRing(dir, radiusRad, colorHex, opacity, rSurf) {
    const segs = 48;
    const pts = new Float32Array((segs + 1) * 3);
    const e1 = new THREE.Vector3().crossVectors(Math.abs(dir.y) > 0.95 ? Z_AXIS : Y_AXIS, dir).normalize();
    const e2 = new THREE.Vector3().crossVectors(dir, e1).normalize();
    const cosR = Math.cos(radiusRad), sinR = Math.sin(radiusRad);
    const v = new THREE.Vector3();
    for (let i = 0; i <= segs; i++) {
      const a = (i / segs) * Math.PI * 2;
      v.copy(dir).multiplyScalar(cosR)
        .addScaledVector(e1, sinR * Math.cos(a))
        .addScaledVector(e2, sinR * Math.sin(a))
        .normalize()
        .multiplyScalar(rSurf);
      pts[3 * i] = v.x; pts[3 * i + 1] = v.y; pts[3 * i + 2] = v.z;
    }
    const geo = new THREE.BufferGeometry();
    geo.setAttribute('position', new THREE.BufferAttribute(pts, 3));
    const mat = new THREE.LineBasicMaterial({ color: colorHex, transparent: true, opacity, depthWrite: false });
    const line = new THREE.Line(geo, mat);
    line.renderOrder = 4;
    line.frustumCulled = false;
    return line;
  }

  _buildGroundTrack(F) {
    if (this.trackGroup) {
      this.flightGroup.remove(this.trackGroup);
      this._disposeGroup(this.trackGroup);
      this.trackGroup = null;
    }
    if (!F || !this.tvs.length) return;
    const grp = new THREE.Group();
    const R_TRACK = 1.0024;
    const R_PRED = 1.0021;
    const R_RING = 1.0027;
    const k = this.exag / R_KM;

    // 1. Launch site range ring + azimuth heading tick
    grp.add(this._makeSurfaceRing(this.siteDir, 0.011, 0x54d8ff, 0.65, R_RING));
    const pe = new THREE.Vector3().crossVectors(Y_AXIS, this.siteDir);
    if (pe.lengthSq() < 1e-8) pe.set(0, 0, -1);
    pe.normalize();
    const pn = new THREE.Vector3().crossVectors(this.siteDir, pe).normalize();
    const azDir = pn.clone().multiplyScalar(Math.cos(this.az)).addScaledVector(pe, Math.sin(this.az)).normalize();
    const tickPts = new Float32Array(6);
    const p0 = this.siteDir.clone().multiplyScalar(R_RING);
    const p1 = this.siteDir.clone().multiplyScalar(Math.cos(0.022)).addScaledVector(azDir, Math.sin(0.022)).normalize().multiplyScalar(R_RING);
    tickPts[0] = p0.x; tickPts[1] = p0.y; tickPts[2] = p0.z;
    tickPts[3] = p1.x; tickPts[4] = p1.y; tickPts[5] = p1.z;
    const tickGeo = new THREE.BufferGeometry();
    tickGeo.setAttribute('position', new THREE.BufferAttribute(tickPts, 3));
    const tickLine = new THREE.Line(tickGeo, new THREE.LineBasicMaterial({ color: 0x54d8ff, transparent: true, opacity: 0.75, depthWrite: false }));
    tickLine.renderOrder = 4;
    grp.add(tickLine);

    // 2. Surface-projected ground tracks + downrange / apogee footprint rings per vehicle
    for (const tv of this.tvs) {
      const pts = [];
      let peakAlt = -1;
      let peakDir = null;
      let lastDir = null;
      for (let i = tv.i0; i < tv.n; i++) {
        const dx = tv.dirs[3 * i], dy = tv.dirs[3 * i + 1], dz = tv.dirs[3 * i + 2];
        if (dx !== dx) continue;
        const d = new THREE.Vector3(dx, dy, dz);
        pts.push(d.clone().multiplyScalar(R_TRACK));
        lastDir = d;
        if (tv.alt[i] > peakAlt) { peakAlt = tv.alt[i]; peakDir = d; }
      }
      if (pts.length >= 2) {
        const geo = new THREE.BufferGeometry().setFromPoints(pts);
        const col = tv.v.role === 'first' ? 0xffb03a : 0x38e8ff;
        const mat = new THREE.LineDashedMaterial({
          color: col, dashSize: 0.008, gapSize: 0.004,
          transparent: true, opacity: 0.88, depthWrite: false,
        });
        const line = new THREE.Line(geo, mat);
        line.computeLineDistances();
        line.renderOrder = 4;
        line.frustumCulled = false;
        grp.add(line);
      }
      // Landing / impact / final telemetry footprint ring
      if (lastDir) {
        const col = tv.v.role === 'first' ? 0xffb03a : 0x54d8ff;
        grp.add(this._makeSurfaceRing(lastDir, 0.010, col, 0.85, R_RING));
        grp.add(this._makeSurfaceRing(lastDir, 0.0045, col, 0.9, R_RING));
      }
      // Apogee ground projection marker (gold ring)
      if (peakDir && peakAlt > 1.0) {
        grp.add(this._makeSurfaceRing(peakDir, 0.0075, 0xffd166, 0.82, R_RING));
      }
    }

    // 3. Predicted orbital insertion / ballistic continuation arc from primary upper stage
    const primary = this.upperTv || this.tvs[0];
    if (primary) {
      let lastIdx = -1;
      for (let i = primary.n - 1; i >= primary.i0; i--) {
        if (primary.dirs[3 * i] === primary.dirs[3 * i]) { lastIdx = i; break; }
      }
      if (lastIdx >= 1) {
        const pLast = new THREE.Vector3(primary.dirs[3 * lastIdx], primary.dirs[3 * lastIdx + 1], primary.dirs[3 * lastIdx + 2]).normalize();
        let pPrev = null;
        for (let i = lastIdx - 1; i >= primary.i0; i--) {
          if (primary.dirs[3 * i] !== primary.dirs[3 * i]) continue;
          const cand = new THREE.Vector3(primary.dirs[3 * i], primary.dirs[3 * i + 1], primary.dirs[3 * i + 2]).normalize();
          if (cand.distanceTo(pLast) >= 0.0025) { pPrev = cand; break; }
        }
        let tangent = null;
        if (pPrev) {
          const normal = new THREE.Vector3().crossVectors(pPrev, pLast);
          if (normal.lengthSq() > 1e-10) {
            normal.normalize();
            tangent = new THREE.Vector3().crossVectors(normal, pLast).normalize();
          }
        }
        if (!tangent) tangent = azDir.clone();

        const isOrbital = primary.v.maxSpeed >= 18000;
        if (isOrbital) {
          // Full 360-degree predicted orbital ground track with westward Earth rotation drift
          const segs = 180;
          const gPts = [];
          const rotAxis = Y_AXIS;
          for (let s = 0; s <= segs; s++) {
            const frac = s / segs;
            const theta = frac * Math.PI * 2;
            const pt = pLast.clone().multiplyScalar(Math.cos(theta)).addScaledVector(tangent, Math.sin(theta)).normalize();
            // Earth rotates eastward ~22.5 deg per 90-min orbit -> ground track shifts westward
            pt.applyAxisAngle(rotAxis, -22.5 * DEG * frac);
            gPts.push(pt.multiplyScalar(R_PRED));
          }
          const gGeo = new THREE.BufferGeometry().setFromPoints(gPts);
          const gMat = new THREE.LineDashedMaterial({
            color: 0xffd166, dashSize: 0.015, gapSize: 0.011,
            transparent: true, opacity: 0.62, depthWrite: false,
          });
          const gLine = new THREE.Line(gGeo, gMat);
          gLine.computeLineDistances();
          gLine.renderOrder = 3;
          gLine.frustumCulled = false;
          grp.add(gLine);

          // Elevated orbital insertion arc extending 75 deg ahead
          const rElev = 1 + Math.max(0, primary.alt[lastIdx]) * k;
          const ePts = [];
          const eSegs = 48;
          for (let s = 0; s <= eSegs; s++) {
            const theta = (s / eSegs) * (75 * DEG);
            const pt = pLast.clone().multiplyScalar(Math.cos(theta)).addScaledVector(tangent, Math.sin(theta)).normalize();
            ePts.push(pt.multiplyScalar(rElev));
          }
          const eGeo = new THREE.BufferGeometry().setFromPoints(ePts);
          const eMat = new THREE.LineDashedMaterial({
            color: 0x8ce8ff, dashSize: 0.014, gapSize: 0.010,
            transparent: true, opacity: 0.48, depthWrite: false,
          });
          const eLine = new THREE.Line(eGeo, eMat);
          eLine.computeLineDistances();
          eLine.renderOrder = 3;
          eLine.frustumCulled = false;
          grp.add(eLine);
        } else {
          // Suborbital / ballistic continuation arc + predicted downrange footprint ring
          const arcLen = 0.032;
          const bPts = [];
          const bSegs = 24;
          let endDir = pLast.clone();
          for (let s = 0; s <= bSegs; s++) {
            const theta = (s / bSegs) * arcLen;
            const pt = pLast.clone().multiplyScalar(Math.cos(theta)).addScaledVector(tangent, Math.sin(theta)).normalize();
            endDir = pt.clone();
            bPts.push(pt.multiplyScalar(R_PRED));
          }
          const bGeo = new THREE.BufferGeometry().setFromPoints(bPts);
          const bMat = new THREE.LineDashedMaterial({
            color: 0xffd166, dashSize: 0.006, gapSize: 0.005,
            transparent: true, opacity: 0.65, depthWrite: false,
          });
          const bLine = new THREE.Line(bGeo, bMat);
          bLine.computeLineDistances();
          bLine.renderOrder = 3;
          bLine.frustumCulled = false;
          grp.add(bLine);
          grp.add(this._makeSurfaceRing(endDir, 0.006, 0xffd166, 0.7, R_RING));
        }
      }
    }

    grp.visible = this.trackVisible && this._globeLike();
    this.trackGroup = grp;
    this.flightGroup.add(grp);
  }

  setExag(x) {
    if (!isNum(x) || x <= 0) return;
    this.exag = x;
    if (this.F) this._rebuild();
  }

  setMode(m) {
    if (m === 'cine') {
      if (this.mode === 'cine') return;
      this.fromPos.copy(this.camera.position);
      this.fromLook.copy(this.controls.target);
      this.fromUp.copy(this.camera.up);
      this.ret = 0;
      this.retDur = 1.3;
      this._snap = true;
      this.mode = 'cine';
      if (this.onMode) this.onMode('cine');
    } else if (this.mode === 'cine') {
      this._enterFree();
    }
  }

  setPadTelephoto(on) {
    this.padTelephoto = !!on;
  }

  setCamMode(m) {
    const valid = m === 'chase' || m === 'onboard' || m === 'pad' || m === 'free' ? m : 'globe';
    if (this.camMode === valid) return;
    const prevMode = this.camMode;
    this.camMode = valid;
    const isGlobe = valid === 'globe' || valid === 'free';
    if (valid === 'free') this._enterRoam(prevMode);
    else if (prevMode === 'free') this._exitRoam();
    this.controls.enabled = isGlobe;
    this.camera.near = isGlobe ? 0.001 : 0.00004;
    this.camera.far = isGlobe ? 200 : 160;
    this.camera.fov = isGlobe ? 40 : valid === 'onboard' ? 56 : valid === 'pad' ? 38 : 48;
    this.camera.updateProjectionMatrix();
    if (isGlobe) {
      this.renderer.setClearColor(0x04060b, 1);
      if (this.starsMat && this.starsMat.uniforms) this.starsMat.uniforms.uOpacity.value = 0.9;
      if (this.planetsMat && this.planetsMat.uniforms) this.planetsMat.uniforms.uOpacity.value = 0.95;
      if (this._moonMat && this._moonMat.uniforms) this._moonMat.uniforms.uOpacity.value = 1.0;
      if (this._moonMesh && this._moonDir) this._moonMesh.position.copy(this._moonDir).multiplyScalar(60);
      if (this.skyDome) this.skyDome.visible = false;
      if (this.simRig) this.simRig.root.visible = false;
      if (valid === 'free') {
        this.mode = 'free';
        this.controls.enabled = false;
        if (this.onMode) this.onMode('free');
      } else {
        this.mode = 'cine';
        this.camera.up.set(0, 1, 0);
        this.controls.target.set(0, 0, 0);
        if (this.onMode) this.onMode('cine');
      }
    }
    this._snap = true;
    if (this.onCamMode) this.onCamMode(valid);
  }


  // Intro: start high above the launch region and descend to the cinematic shot.
  // Progress is advanced only by the dt handed to update().
  startIntro(dur) {
    if (this.mode !== 'cine' || !this.F) return;
    this.fromPos.copy(this.siteDir).multiplyScalar(2.3);
    this.fromLook.copy(this.sitePos);
    this.fromUp.copy(Math.abs(this.siteDir.y) > 0.98 ? Z_AXIS : Y_AXIS);
    this.ret = 0;
    this.retDur = Math.max(0.1, isNum(dur) ? dur : 2.5);
    this._snap = true;
  }

  _enterFree() {
    this.mode = 'free';
    this.ret = 1;
    const c = this.controls;
    // v9: free orbit around the planet centre with world +Y as the orbit axis,
    // so dragging can circle the whole planet (360 deg longitude, full polar range).
    c.target.set(0, 0, 0);
    this.camera.up.set(0, 1, 0);
    if (c._quat && c._quatInverse) {
      c._quat.identity();
      c._quatInverse.identity();
    }
    if (this.onMode) this.onMode('free');
  }

  kick() { this.kickV = 1; }
  snapCamera() { this._snap = true; }
  // BH-105: compile-ahead for camera cuts. The first time a camera mode (or a pad, plume or shadow state inside it) is drawn,
  // three.js links its shader programs on the spot, which froze the replay for up to several seconds right at an AUTO CAM cut.
  // This poses the rig in the given mode at the given replay time, kicks the program builds without drawing, then restores the
  // exact previous camera state before the next real frame. Returns true when the variant was posed.
  prewarmVariant(mode, snap) {
    if (!this.F || !this.renderer || this.tuneOn || this.camMode === 'free') return false;
    if (mode !== 'chase' && mode !== 'onboard' && mode !== 'pad' && mode !== 'globe') return false;
    const r = this.renderer;
    if (r.xr && r.xr.isPresenting) return false;
    const keep = { mode: this.camMode, last: this._lastState, snap: this._snap, shot: this._shotSpec, shotT: this._shotT0 };
    const realRender = r.render;
    const prevRT = r.getRenderTarget();
    let ok = true;
    r.render = function () {};
    try {
      this.setCamMode(mode);
      this._shotSpec = null;
      this.update(snap);
      r.setRenderTarget(this._bloom ? this._bloom.sceneRT : null);
      r.compile(this.scene, this.camera);
    } catch (e) { ok = false; }
    r.render = realRender;
    r.setRenderTarget(prevRT);
    try { this.setCamMode(keep.mode); } catch (e) { /* ignore */ }
    this._shotSpec = keep.shot; this._shotT0 = keep.shotT; this._lastState = keep.last;
    this._lastSkyT = null;      // the next real frame recomputes the exact sky for the real replay time
    this._snap = true;
    return ok;
  }
  // BH-105: second half of the compile-ahead. Programs kicked off by prewarmVariant are only linked lazily on first use, so finish
  // them here a few at a time (skipping programs the GPU is still building in parallel). Returns how many are still unlinked.
  linkWarmPrograms(budgetMs) {
    const list = this.renderer && this.renderer.info ? this.renderer.info.programs : null;
    if (!list) return 0;
    if (!this._warmLinked) this._warmLinked = new WeakSet();
    const t0 = performance.now();
    let left = 0;
    for (let i = 0; i < list.length; i++) {
      const pr = list[i];
      if (!pr || this._warmLinked.has(pr)) continue;
      if (performance.now() - t0 > budgetMs) { left++; continue; }
      try {
        if (pr.isReady && !pr.isReady()) { left++; continue; }
        pr.getUniforms();
      } catch (e) { /* ignore */ }
      this._warmLinked.add(pr);
    }
    return left;
  }
  // BH-84: optional per-cue shot from verify/<flight>.json camera_cues[].shot (AUTO CAM). null restores the default framing.
  setShot(spec, cueT) {
    const same = (spec || null) === (this._shotSpec || null) && (cueT || 0) === (this._shotT0 || 0);
    if (same) return;
    this._shotSpec = spec && typeof spec === 'object' ? spec : null;
    this._shotT0 = isFinite(cueT) ? cueT : 0;
    this._snap = true;
    if (this.tuneOn) this._tn = { az: 0, el: 0, dist: 1, sx: 0, sy: 0, fov: null };
  }
  setViewShift(x, y) { this.shiftTarget.set(x || 0, y || 0); }

  resize() {
    const w = Math.max(1, this.container.clientWidth), h = Math.max(1, this.container.clientHeight);
    const pr = Math.min(window.devicePixelRatio || 1, window.innerWidth <= 640 ? 3 : 2);
    this.w = w; this.h = h;
    this.renderer.setPixelRatio(pr);
    this.renderer.setSize(w, h, false);
    this._resizeBloom(Math.round(w * pr), Math.round(h * pr));
    this.shared.pr.value = pr;
    if (this.starsMat && this.starsMat.uniforms && this.starsMat.uniforms.uPixelRatio) {
      this.starsMat.uniforms.uPixelRatio.value = pr;
    }
    if (this.planetsMat && this.planetsMat.uniforms && this.planetsMat.uniforms.uPixelRatio) {
      this.planetsMat.uniforms.uPixelRatio.value = pr;
    }
    this.shared.res.value.set(w * pr * 0.5, h * pr * 0.5);
    this.camera.aspect = w / h;
    this._applyShift();
  }

  _applyShift() {
    const sx = Math.round(this.shift.x), sy = Math.round(this.shift.y);
    if (sx === 0 && sy === 0) this.camera.clearViewOffset();
    else this.camera.setViewOffset(this.w, this.h, sx, sy, this.w, this.h);
    this.camera.updateProjectionMatrix();
    this._sx = sx; this._sy = sy;
  }

  // ------------------------------------------------------------ per frame

  _updateTrail(tv, t) {
    const rb = tv.trail, from = tv.v.showFrom;
    let have = tv.valid;
    if (have) _a.copy(tv.pos);
    for (let k = 0; k < TRAIL_N; k++) {
      const tb = Math.max(t - (k + 1), from);
      const okB = have && this._posAt(tv, tb, _b);
      if (have && okB) {
        const a0 = Math.pow(1 - k / TRAIL_N, 1.6), a1 = Math.pow(1 - (k + 1) / TRAIL_N, 1.6);
        rb.set(k, _a.x, _a.y, _a.z, _b.x, _b.y, _b.z, a0, a1, false);
      } else {
        rb.set(k, 0, 0, 0, 0, 0, 0, 0, 0, false);
      }
      if (okB) _a.copy(_b);
      have = okB;
    }
    rb.commit();
  }

  // 0..1: how far the camera should pull back to show the whole flown path.
  _pullTarget(s, active) {
    const u = this.upperTv;
    if (!u || active !== u) return 0;
    if (s.t >= this.secoT) return 1;
    const total = u.arc[u.n - 1];
    const f = u.v.fidx(s.t);
    if (f < 0 || !(total > 1e-4)) return 0;
    return smooth(0.6, 0.85, u.arc[Math.min(u.n - 1, Math.floor(f))] / total);
  }

  _cine(s, active) {
    const dt = s.dt;
    if (active && active.valid) this.lastP.copy(active.pos);
    const p = _p.copy(this.lastP);
    const r = Math.max(1e-6, p.length());
    _dir.copy(p).divideScalar(r);
    const hA = Math.max(0, r - 1);

    let sep = 0, other = null;
    for (const tv of this.tvs) {
      if (tv === active || !tv.valid) continue;
      const d = tv.pos.distanceTo(p);
      if (d > sep) { sep = d; other = tv; }
    }
    const ang = Math.acos(clamp(_dir.dot(this.siteDir), -1, 1));
    const ext = Math.max(0.016, hA * 1.5, Math.min(sep, 0.45) * 1.15, Math.min(ang, 0.9) * 0.85);
    let dist = 0.02 + ext * 2.3;

    _tgt.copy(_dir).multiplyScalar(1 + hA * 0.5);
    if (other) _tgt.lerp(other.pos, 0.3 * (1 - smooth(0.25, 0.45, sep)));

    // late-flight pull back: aim at the middle of the site -> vehicle span, side on
    const pullT = this._pullTarget(s, active);
    if (this._snap) this.sPull = pullT;
    else this.sPull += (pullT - this.sPull) * (1 - Math.exp(-dt * 0.7));
    const w = this.sPull;
    if (w > 0.001) {
      _v.copy(this.siteDir).add(_dir);
      if (_v.lengthSq() > 1e-8) {
        _v.normalize().multiplyScalar(1 + hA * 0.35);
        _tgt.lerp(_v, w);
      }
      const chord = p.distanceTo(this.sitePos);
      dist += (Math.max(dist, chord * 1.35 + 0.04) - dist) * w;
    }

    // forward: launch azimuth near the pad, "away from the site" further downrange
    _e.crossVectors(Y_AXIS, _dir);
    if (_e.lengthSq() < 1e-8) _e.set(0, 0, -1);
    _e.normalize();
    _n.crossVectors(_dir, _e);
    _fw.copy(_n).multiplyScalar(Math.cos(this.az)).addScaledVector(_e, Math.sin(this.az));
    _t.copy(_dir).multiplyScalar(_dir.dot(this.siteDir)).sub(this.siteDir);
    const tl = _t.length();
    if (tl > 1e-6) {
      _t.divideScalar(tl);
      _fw.lerp(_t, smooth(0.002, 0.03, ang));
      if (_fw.lengthSq() < 1e-8) _fw.copy(_t);
      _fw.normalize();
    }

    if (this._snap) {
      this.sTgt.copy(_tgt); this.sFwd.copy(_fw); this.sDist = dist;
      this._snap = false;
    } else {
      this.sTgt.lerp(_tgt, 1 - Math.exp(-dt * 5));
      this.sFwd.lerp(_fw, 1 - Math.exp(-dt * 1.5));
      if (this.sFwd.lengthSq() < 1e-8) this.sFwd.copy(_fw);
      this.sFwd.normalize();
      this.sDist += (dist - this.sDist) * (1 - Math.exp(-dt * 1.4));
    }

    // camera frame around the smoothed target
    _up.copy(this.sTgt).normalize();
    _f.copy(this.sFwd).addScaledVector(_up, -this.sFwd.dot(_up));
    if (_f.lengthSq() < 1e-8) _f.copy(_e);
    _f.normalize();
    _r.crossVectors(_f, _up).normalize();

    this.kickV = Math.max(0, this.kickV - dt / 1.4);
    const bump = Math.sin(Math.PI * this.kickV);
    const d = this.sDist * (1 - 0.09 * bump * bump);
    const thChase = 0.62 + 0.32 * Math.sin(s.wall * 0.07);
    const thWide = 1.2 + 0.08 * Math.sin(s.wall * 0.07);
    const th = thChase + (thWide - thChase) * w;
    const el = 0.3 + 0.26 * smooth(0.05, 1.2, this.sDist);
    const ce = Math.cos(el);
    _c.copy(this.sTgt)
      .addScaledVector(_f, -d * Math.cos(th) * ce)
      .addScaledVector(_r, d * Math.sin(th) * ce)
      .addScaledVector(_up, d * Math.sin(el));
    if (_c.length() < 1.003) _c.setLength(1.003);
    this.sCam.copy(_c);
    this.sUp.copy(_up);

    const cam = this.camera;
    if (this.ret < 1) {
      this.ret = Math.min(1, this.ret + dt / this.retDur);
      const e = this.ret * this.ret * (3 - 2 * this.ret);
      cam.position.copy(this.fromPos).lerp(_c, e);
      _look.copy(this.fromLook).lerp(this.sTgt, e);
      _v.copy(this.fromUp).lerp(_up, e);
      if (_v.lengthSq() < 1e-8) _v.copy(_up);
      cam.up.copy(_v.normalize());
      if (cam.position.length() < 1.003) cam.position.setLength(1.003);
    } else {
      cam.position.copy(_c);
      cam.up.copy(_up);
      _look.copy(this.sTgt);
    }
// ENDINGS BEGIN epilogue-cam ICAgIGNhbS5sb29rQXQoX2xvb2spOwogIH0K
    if (this._endingOrbitGroup && this._endingOrbitMats) {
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
// ENDINGS END epilogue-cam


  // v10.1 pad recession. The vehicle and pad are drawn ~126x larger than true scale while
  // altitude is exaggerated only this.exag (6x), so at 1.2 km the stack sits under half a
  // visual stack height above the OLM and the pad swallows the exhaust. In ONBOARD and CHASE
  // (never PAD) slide padGroup down along the site vertical so the gap equals the real climb
  // measured in real stack heights, expressed in visual stack heights.
  _applyPadRecession(rig, activeGroup) {
    const F = this.F;
    if (!F || !rig || !rig.padGroup || !this.siteDir) return;
    const PAD_R = 1.00009;
// R8FIX BEGIN y01-no-pad-recession ICAgIGlmIChGLmNhdGNoTGVnKSB7CiAgICAgIHJpZy5wYWRHcm91cC5wb3NpdGlvbi5jb3B5KHRoaXMuc2l0ZURpcikubXVsdGlwbHlTY2FsYXIoUEFEX1IpOwogICAgICByaWcucGFkTGlmdCA9IDA7CiAgICAgIHRoaXMuX3BhZEhlaWdodHMgPSAwOwogICAgICByZXR1cm47CiAgICB9Cg==
    if (F.catchLeg || this._inBoosterCatchScene) {
      rig.padGroup.position.copy(this.siteDir).multiplyScalar(PAD_R);
      rig.padGroup.scale.setScalar(1);
      for (const ch of rig.padGroup.children) { ch.scale.setScalar(1); ch.visible = true; }
      rig.padLift = 0;
      this._padHeights = 0;
      return;
    }
// R8FIX END y01-no-pad-recession
    const stackKm = (F && F.meta && isNum(F.meta.stack_height_km)) ? F.meta.stack_height_km : (REAL_STACK_H_KM[F.family] || REAL_STACK_H_KM.falcon);
    const visualH = rig.dim.totalH;
    let recess = 0;
    let gapRatio = 1;   // BH-91: rendered gap over the true gap, see the structure scale below
    this._padHeights = 0;
    // v10.1: PAD view gets the same real-altitude recession, otherwise at 1.2 km the rocket still sits beside the tower
    if ((this.camMode === 'onboard' || this.camMode === 'chase' || this.camMode === 'pad') && activeGroup) {
      const vehR = activeGroup.position.length();
      // Rendered climb above the liftoff clamp, converted back to real km (immune to the 0.1 km overlay floor)
      const climbKm = Math.max(0, vehR - LIFTOFF_CLAMP_R) * R_KM / Math.max(0.1, this.exag || 6);
      this._padHeights = climbKm / stackKm;
      // BH-76: monotone lift (see pad_lift.js). Rendered radius vehR + lift never decreases with altitude.
      recess = padLiftFor(vehR, visualH, stackKm, this.exag);
      // BH-175 SATURN LIFTOFF: raise Saturn I, IB and V from the first metres of the actual climb.
      if (['saturn1', 'saturnib', 'saturnv'].includes(F.family) && this._saturnNow && this._saturnNow.F === F && this._saturnNow.active) {
        const a = this._saturnNow.alt;
        if (isNum(a) || !this._saturnNow.launched) {
          recess = saturnEarlyLift(recess, vehR, visualH, stackKm, this._saturnNow.launched && isNum(a) ? a : 0);
        }
      }
      // BH-91: the monotone lift caps the rendered gap at ~2 stack heights, while the true gap at 1 km is ~8. Without a
      // correction the tower and OLM keep their full size right behind the exhaust (and in a zoomed out CHASE they
      // sit at the horizon beside the rocket). Shrink the standing structures toward their base by the ratio of
      // rendered gap to true gap so their angular size matches a pad that really is that far below. CHASE and
      // ONBOARD only; PAD is a ground spectator view and keeps the full size pad.
      if (this.camMode !== 'pad' && this._padHeights > 0.5) {
        const trueGap = this._padHeights * visualH;
        const renderedGap = (vehR - PAD_R) + recess;
        gapRatio = clamp(renderedGap / Math.max(1e-9, trueGap), 0, 1);
      }
    }
    // Grounded pad fix: never sink the pad or hide its coastal ground. Keep padGroup on the surface and
    // give the stack the recession gap by lifting the vehicle groups along the site vertical instead.
    // The pad to vehicle gap and the CHASE framing stay the same, but the ground stays under the pad.
    const lift = recess;
    recess = 0;
    rig.padGroup.position.copy(this.siteDir).multiplyScalar(PAD_R);
    if (lift > 0) {
      if (rig.first && rig.first.group) rig.first.group.position.addScaledVector(this.siteDir, lift);
      if (rig.upper && rig.upper.group) rig.upper.group.position.addScaledVector(this.siteDir, lift);
    }
    rig.padLift = lift;
    // Once the pad drops under the Earth surface it would be depth occluded by the globe.
    // Draw it over the globe (but before the vehicle and plume) so it reads as the pad far below.
    const sunk = (PAD_R - recess) < 0.99996;
    // The wide coastal terrain disc (radius ~150 R) would blanket the view as a gray sheet once the pad
    // is drawn over the globe, so hide it while sunk and keep the apron, OLM, tower and tank farm.
    const padGroundGrp = rig.padMesh && rig.padMesh.userData ? rig.padMesh.userData.ground : null;
    if (padGroundGrp) {
      for (const ch of padGroundGrp.children) {
        if (ch.name === 'padCoastalTerrain' || ch.name === 'padCoastalSea') ch.visible = !sunk;
      }
    }
    if (rig._padSunk !== sunk) {
      rig._padSunk = sunk;
      rig.padGroup.traverse((o) => {
        if (!o.isMesh && !o.isSprite) return;
        const mats = Array.isArray(o.material) ? o.material : [o.material];
        for (const m of mats) {
          if (!m) continue;
          if (m.userData._dt0 === undefined) { m.userData._dt0 = m.depthTest; m.userData._dw0 = m.depthWrite; }
          m.depthTest = sunk ? false : m.userData._dt0;
          m.depthWrite = sunk ? false : m.userData._dw0;
          m.needsUpdate = true;
        }
        if (o.userData._ro0 === undefined) o.userData._ro0 = o.renderOrder;
        // Pad jump fix: the sunk pad must draw after the Earth (0), clouds (1) and atmosphere (2) but before
        // the rocket body (2.7) and plumes (3 and 5). At -0.5 it was drawn first and the Earth painted over it.
        o.renderOrder = sunk ? 2.5 : o.userData._ro0;
      });
    }
    rig.padRecess = recess;
    // Distance-based pad visibility: keep pad at true 1:1 scale while visible and hide once far below.
    rig.padGroup.scale.setScalar(1);
    rig.padScale = 1;
    const structS = gapRatio >= 0.999 ? 1 : Math.max(0.02, gapRatio);
    const steamGrp = rig.padSteam && rig.padSteam.group;
    for (const ch of rig.padGroup.children) {
      if (ch === padGroundGrp || ch === steamGrp) continue;
      if (ch.scale.x !== structS) ch.scale.setScalar(structS);
      ch.visible = structS > 0.035;
    }
    rig.padStructScale = structS;
  }

  _updateSim(s, active) {
    const F = this.F, t = s.t, dt = s.dt, wall = s.wall, rig = this.simRig;
    if (!F || !rig) return;
    // MODELS BUILD H3 STAGING BEGIN (apply_models.py): h3 family only.
    // H3 flights carry no stage_sep or meco event, so stagingT is infinite and the second stage was never
    // drawn on its own. Use the start of the H3 second stage track, which is the planned stage split.
    if (F && F.family === 'h3' && !isFinite(F.stagingT) && F.upper && isNum(F.upper.t0)) {
      F.stagingT = F.upper.t0;
    }
    // MODELS BUILD H3 STAGING END
    // MODELS BUILD H3 FAIRING BEGIN: keep the payload fairing state correct when the view starts after staging,
    // where the generic path no longer calls the upper stage update.
    if (F && F.family === 'h3' && rig && rig.upper && rig.upper.updateSubStages && isFinite(F.stagingT) && t >= F.stagingT) {
      rig.upper.updateSubStages(t, F, 0, s.wall, 0);
    }
    // MODELS BUILD H3 FAIRING END

    const tvFirst = this.tvs.find((tv) => tv.v.role === 'first') || null;
    const tvUpper = this.tvs.find((tv) => tv.v.role === 'upper') || null;
    const separated = isFinite(F.stagingT) && t >= F.stagingT;
    const isSimCam = !this._globeLike();

    // BH-66: the globe views draw altitude exaggerated (x6 by default) so the arc is readable, but the sim rig
    // (CHASE, ONBOARD, PAD) used the same exaggerated radius, which put the vehicle ~6x too high above the Earth
    // at orbital altitudes and cut the apparent ground motion to a sixth of the real angular rate. Below
    // SIM_ALT_KEEP_KM the climb stays exaggerated (pad recession and liftoff framing depend on it); above
    // SIM_ALT_BLEND_KM the rig altitude advances 1:1 with the telemetry, with a smooth slope blend in between.
    const exagK = Math.max(1, this.exag || 1);
    const liftPos = (pos, out) => {
      out.copy(pos);
      let r = out.length();
      if (exagK > 1.001 && r > 1 + 1e-9) {
        const hE = simRigAltKm((r - 1) * R_KM / exagK, exagK);
        out.multiplyScalar((1 + hE / R_KM) / r);
        r = out.length();
      }
      if (r < 1.00014 && r > 1e-6) out.multiplyScalar(1.00014 / r);
      return out;
    };

    const sampleNext = (tv, tt, out) => {
      if (this._posAt(tv, tt + 1.2, out)) return out;
      if (this._posAt(tv, tt - 1.2, out)) {
        out.subVectors(tv.pos, out).add(tv.pos);
        return out;
      }
      return null;
    };

    let firstThrust = { thrust: 0, phase: 'STANDBY' };
    let upperThrust = { thrust: 0, phase: 'STANDBY' };

    const dtSep = isFinite(F.stagingT) ? (t - F.stagingT) : -999;
    const _sepQ = new THREE.Quaternion();
    const _sepAxis = new THREE.Vector3();

    // Reset monotone separation tracker on seek or pre-staging
    if (dtSep < 0 || Math.abs(t - this._lastSimT) > 5) {
      this._sepPrev = 0;
      this._lastValidAltF = null;
      this._lastValidSpdF = null;
    }
    this._lastSimT = t;

    const boosterFlipAngle = (dtS, gD) => {
      if (dtS <= 3.2) return 0;
      const flipProgress = smooth(3.2, 22.0, dtS);
      const baseAngle = Math.PI * (F.family === 'starship' ? 0.82 : 0.70);
      if (F.family === 'starship') {
        const tailFirst = clamp(Math.PI + 2 * (isNum(gD) ? gD : 0) * Math.PI / 180, 0.55 * Math.PI, Math.PI);
        const blend = smooth(38.0, 58.0, dtS);
        return flipProgress * (tailFirst * (1 - blend) + baseAngle * blend);
      }
      return flipProgress * baseAngle;
    };

    const applyCgPivotFlip = (grp, oldNose, axis, angle, height) => {
      _sepQ.setFromAxisAngle(axis, angle);
      grp.quaternion.premultiply(_sepQ);
      const newNose = new THREE.Vector3(0, 1, 0).applyQuaternion(grp.quaternion);
      grp.position.addScaledVector(oldNose.clone().sub(newNose), 0.38 * height);
    };

    const lightFirstNozzles = (th, eng) => {
      const n = isNum(eng) ? eng : 33;
      if (rig.first.nozzleMats) {
        const nm = rig.first.nozzleMats;
        const innerOn = th > 0.01 && n > 0.2 ? Math.max(0.55, th) : 0;
        const midOn = th > 0.01 && n > 4.5 ? Math.max(0.45, th) : 0;
        const outerOn = th > 0.01 && n > 13.5 ? th : 0;
        nm.inner.emissive.setRGB(0.55 * innerOn, 0.72 * innerOn, 1.0 * innerOn);
        nm.inner.emissiveIntensity = innerOn > 0 ? 1.5 + 2.5 * innerOn : 0;
        nm.mid.emissive.setRGB(0.55 * midOn, 0.72 * midOn, 1.0 * midOn);
        nm.mid.emissiveIntensity = midOn > 0 ? 1.4 + 2.4 * midOn : 0;
        nm.outer.emissive.setRGB(0.55 * outerOn, 0.72 * outerOn, 1.0 * outerOn);
        nm.outer.emissiveIntensity = outerOn > 0 ? 1.2 + 2.4 * outerOn : 0;
      } else if (rig.first.nozzleMat) {
        if (rig.first.isMethalox) rig.first.nozzleMat.emissive.setRGB(0.55 * th, 0.72 * th, 1.0 * th);
        else rig.first.nozzleMat.emissive.setRGB(1.0 * th, 0.55 * th, 0.16 * th);
      }
    };

    // BH-83: the Starship hot staging burn fires into the hot stage ring with the booster right behind it, so the
    // ship plume starts short, narrow and faint and only grows to its free flight size as the booster falls away.
    const hotShape = (dt) => {
      const k = smooth(2, 24, dt);
      return { len: 0.05 + 0.95 * Math.pow(k, 1.5), rad: 0.7 + 0.3 * smooth(0, 24, dt), op: 0.45 + 0.55 * k };
    };

    // V-01 (Ship 43 catch leg) & V-03 (one-track Electron second stage after staging)
    const isShipCatchLeg = !!(F && F.catchLeg && tvUpper && tvUpper.valid);
    const oneTrackUpper = !!(F && F.vehicles && F.vehicles.length === 1 && tvFirst && tvFirst.valid && tvFirst.v && tvFirst.v.id === 'rocket' && separated);

// R7FIX BEGIN x01-stack-tv-first ICAgIC8vIEZpcnN0IHN0YWdlCiAgICBsZXQgYWx0RkhlbGQgPSAwOwogICAgaWYgKHR2Rmlyc3QgJiYgdHZGaXJzdC52YWxpZCAmJiAhb25lVHJhY2tVcHBlciAmJiAhaXNTaGlwQ2F0Y2hMZWcpIHsKICAgICAgbGlmdFBvcyh0dkZpcnN0LnBvcywgX3NpbVBvcyk7CiAgICAgIGNvbnN0IG54dCA9IHNhbXBsZU5leHQodHZGaXJzdCwgdCwgX3NpbU5leHQpOwogICAgICBjb25zdCBnRGVnID0gdGhpcy5fZ2FtbWFBdCh0dkZpcnN0LnYsIHQpOwo=
    // R10FIX Z-02: detect leading altitude dropout from liftoff (t >= 0 before first real altitude sample)
    const _z02ActiveV = (!separated && tvFirst && tvFirst.v) ? tvFirst.v : ((tvUpper && tvUpper.v) ? tvUpper.v : (tvFirst ? tvFirst.v : null));
    const _z02RawAlt = (_z02ActiveV && t >= _z02ActiveV.t0 && t <= _z02ActiveV.t1) ? _z02ActiveV.sample('alt_km', clamp(t, _z02ActiveV.t0, _z02ActiveV.t1)) : null;
    const _z02LastAlt = (_z02ActiveV && !isNum(_z02RawAlt) && t >= _z02ActiveV.t0) ? this._lastKnownAlt(_z02ActiveV, clamp(t, _z02ActiveV.t0, _z02ActiveV.t1)) : null;
    const leadingNoData = !!(_z02ActiveV && t >= 0 && !separated && !isShipCatchLeg && !isNum(_z02RawAlt) && !isNum(_z02LastAlt) && (t < _z02ActiveV.t0 || t <= _z02ActiveV.t1));
    // First stage (X-01: fall back to tvUpper when unseparated full stack loses booster telemetry)
    const stackTv = (!separated && (!tvFirst || !tvFirst.valid) && tvUpper && tvUpper.valid) ? tvUpper : tvFirst;
    let altFHeld = 0;
    if (stackTv && stackTv.valid && !oneTrackUpper && !isShipCatchLeg) {
      liftPos(stackTv.pos, _simPos);
      const nxt = sampleNext(stackTv, t, _simNext);
      const gDeg = this._gammaAt(stackTv.v, t);
// R7FIX END x01-stack-tv-first
      const stackRoll = !separated ? this._shipRollAt(F, t) : 0;
      computeAttitude(_simPos, nxt, this.az, gDeg, rig.firstAtt, stackRoll);
      rig.first.group.position.copy(_simPos);
      rig.first.group.quaternion.copy(rig.firstAtt.quat);

      // Controlled, physically paced booster pitch-over flip about CG
      if (separated && dtSep > 3.2) {
        const flipAngle = boosterFlipAngle(dtSep, gDeg);
        _sepAxis.copy(rig.firstAtt.right);
        applyCgPivotFlip(rig.first.group, rig.firstAtt.nose, _sepAxis, flipAngle, rig.first.height);
      }

      // Late booster attitude cue (e.g. ss15 T+350..410 nose-down descent instead of frozen nose-up pose)
      const attCues = F.attitudeCues || (F.raw && F.raw.attitude_cues);
      if (separated && Array.isArray(attCues)) {
        // BH-84: several booster attitude cues are keyframes (smooth blend between them, last one holds); one cue behaves as before
        const bcs = attCues.filter((x) => x && (x.vehicle === 'booster' || x.vehicle === 'first') && isNum(x.t) && isNum(x.nose_elev_deg)).sort((a, b) => a.t - b.t);
        const bc0 = bcs.length ? bcs[0] : null;
        if (bc0 && t > bc0.t - 25) {
          const w = smooth(bc0.t - 20, bc0.t, t);
          let kA = 0;
          while (kA < bcs.length - 1 && bcs[kA + 1].t <= t) kA++;
          const cA = bcs[kA], cB = bcs[kA + 1] || null;
          const bc = { t: bc0.t, nose_elev_deg: (cB && t > cA.t) ? cA.nose_elev_deg + (cB.nose_elev_deg - cA.nose_elev_deg) * smooth(cA.t, cB.t, t) : cA.nose_elev_deg };
          const curNose = new THREE.Vector3(0, 1, 0).applyQuaternion(rig.first.group.quaternion).normalize();
          const upV = rig.first.group.position.clone().normalize();
          const horiz = curNose.clone().addScaledVector(upV, -curNose.dot(upV));
          if (horiz.lengthSq() < 1e-6) horiz.copy(rig.firstAtt.fwdH);
          horiz.normalize();
          const tgtElev = bc.nose_elev_deg * Math.PI / 180;
          const tgtNose = horiz.clone().multiplyScalar(Math.cos(tgtElev)).addScaledVector(upV, Math.sin(tgtElev)).normalize();
          const rotQ = new THREE.Quaternion().setFromUnitVectors(curNose, tgtNose);
          const blendQ = new THREE.Quaternion().identity().slerp(rotQ, w);
          rig.first.group.quaternion.premultiply(blendQ);
          const newNose = new THREE.Vector3(0, 1, 0).applyQuaternion(rig.first.group.quaternion);
          rig.first.group.position.addScaledVector(curNose.clone().sub(newNose), 0.38 * rig.first.height);
        }
      }
      if (rig.first.group.position.length() < 1.00008) rig.first.group.position.setLength(1.00008);

      // T-03 / F-27: Data-driven tower-catch illustration window (never keyed to a flight name).
      // Active only when a Starship booster has an engine cue mentioning a catch/landing after its telemetry ends.
      let catchIllus = null;
      if (F && F.family === 'starship' && tvFirst && tvFirst.v && isNum(tvFirst.v.t1)) {
        const cues = (F.raw && Array.isArray(F.raw.engine_cues)) ? F.raw.engine_cues : (Array.isArray(F.engineCues) ? F.engineCues : []);
        for (const c of cues) {
          if (c && c.vehicle === 'booster' && typeof c.source === 'string' && /catch|mechazilla|tower/i.test(c.source) && Array.isArray(c.t) && c.t.length >= 2) {
            const lastCueT = c.t[c.t.length - 1];
            const endOnIdx = Array.isArray(c.engines) ? c.engines.reduce((acc, e, idx) => (e > 0 ? idx : acc), -1) : c.t.length - 1;
            const tEnd = endOnIdx >= 0 ? c.t[endOnIdx] : lastCueT;
            if (tEnd > tvFirst.v.t1 + 5) {
              const startAlt = tvFirst.v.sample('alt_km', tvFirst.v.t1);
              catchIllus = { tStart: tvFirst.v.t1, tEnd, startAltKm: isNum(startAlt) ? startAlt : 16.9, source: c.source };
              break;
            }
          }
        }
      }
      this._catchIllus = catchIllus;

// R8FIX BEGIN y01-booster-catch-pose ICAgICAgaWYgKGNhdGNoSWxsdXMgJiYgc2VwYXJhdGVkICYmIHQgPj0gY2F0Y2hJbGx1cy50U3RhcnQpIHsKICAgICAgICBjb25zdCB1Q2F0Y2ggPSBzbW9vdGgoY2F0Y2hJbGx1cy50U3RhcnQsIGNhdGNoSWxsdXMudEVuZCwgdCk7CiAgICAgICAgY29uc3QgcGFkQ2F0Y2hQb3MgPSB0aGlzLnNpdGVEaXIuY2xvbmUoKS5tdWx0aXBseVNjYWxhcigxLjAwMDA5ICsgcmlnLmRpbS5maXJzdEggKiAwLjE0KTsKICAgICAgICByaWcuZmlyc3QuZ3JvdXAucG9zaXRpb24ubGVycChwYWRDYXRjaFBvcywgdUNhdGNoKTsKICAgICAgICBjb25zdCB1cHJpZ2h0USA9IG5ldyBUSFJFRS5RdWF0ZXJuaW9uKCkuc2V0RnJvbVVuaXRWZWN0b3JzKFlfQVhJUywgdGhpcy5zaXRlRGlyKTsKICAgICAgICByaWcuZmlyc3QuZ3JvdXAucXVhdGVybmlvbi5zbGVycCh1cHJpZ2h0USwgc21vb3RoKGNhdGNoSWxsdXMudEVuZCAtIDIwLCBjYXRjaElsbHVzLnRFbmQgLSA2LCB0KSk7CiAgICAgIH0K
      const _bcEnd = (F && F.family === 'starship' && F.ending && F.ending.booster_ending && F.ending.booster_ending.type === 'catch') ? F.ending.booster_ending : null;
      const _bcT = (_bcEnd && isNum(_bcEnd.t)) ? _bcEnd.t : null;
      const _inBcTower = !!(separated && _bcT != null && t >= _bcT - 45 && t <= _bcT + 14);
      this._boosterCatchFlight = (_bcT != null);
      this._boosterCatchT = _bcT;
      this._inBoosterCatchScene = _inBcTower;
      if (catchIllus && separated && t >= catchIllus.tStart) {
        const uCatch = smooth(catchIllus.tStart, catchIllus.tEnd, t);
        const padCatchPos = this.siteDir.clone().multiplyScalar(1.00009 + rig.dim.firstH * 0.14);
        rig.first.group.position.lerp(padCatchPos, uCatch);
        const uprightQ = new THREE.Quaternion().setFromUnitVectors(Y_AXIS, this.siteDir);
        rig.first.group.quaternion.slerp(uprightQ, smooth(catchIllus.tEnd - 20, catchIllus.tEnd - 6, t));
      } else if (_inBcTower) {
        const _peB = new THREE.Vector3().crossVectors(Y_AXIS, this.siteDir).normalize();
        const _pnB = new THREE.Vector3().crossVectors(this.siteDir, _peB).normalize();
        const _pfwB = _pnB.clone().multiplyScalar(Math.cos(this.az)).addScaledVector(_peB, Math.sin(this.az)).normalize();
        const _prB = new THREE.Vector3().crossVectors(_pfwB, this.siteDir).normalize();
        const _rawAltB = tvFirst.v.sample('alt_km', t);
        const _altB = isNum(_rawAltB) ? Math.max(0, _rawAltB) : (t >= _bcT ? 0 : Math.max(0, (_bcT - t) * 0.08));
        const _padBaseR = 1.00009 + rig.dim.firstH * 0.14;
        const _curR = _padBaseR + (_altB / 6371) * this.exag;
        const _armShift = -rig.dim.radius * 0.45 * smooth(_bcT - 14, _bcT - 1, t);
        const _towerPos = this.siteDir.clone().multiplyScalar(_curR).addScaledVector(_prB, _armShift);
        const _uT = smooth(_bcT - 35, _bcT - 8, t);
        rig.first.group.position.lerp(_towerPos, _uT);
        const uprightQ = new THREE.Quaternion().setFromUnitVectors(Y_AXIS, this.siteDir);
        rig.first.group.quaternion.slerp(uprightQ, smooth(_bcT - 20, _bcT - 4, t));
        rig.firstAtt.up.copy(this.siteDir);
        rig.firstAtt.nose.set(0, 1, 0).applyQuaternion(rig.first.group.quaternion).normalize();
        rig.firstAtt.fwdH.copy(_pfwB);
        rig.firstAtt.right.copy(_prB);
        rig.firstAtt.back.copy(_pfwB).negate();
        rig.firstAtt.quat.copy(rig.first.group.quaternion);
      }
// R8FIX END y01-booster-catch-pose

      // Save telemetry pose before separation window can blend it
      this._telFirstPos.copy(rig.first.group.position);
      this._telFirstQuat.copy(rig.first.group.quaternion);

// R7FIX BEGIN x01-stack-tv-thrust ICAgICAgZmlyc3RUaHJ1c3QgPSBjb21wdXRlVGhydXN0QW5kUGhhc2UoRiwgdHZGaXJzdC52LCB0KTsKICAgICAgY29uc3QgcmF3QWx0RiA9IHR2Rmlyc3Qudi5zYW1wbGUoJ2FsdF9rbScsIHQpOwo=
      firstThrust = computeThrustAndPhase(F, stackTv.v, t);
      const rawAltF = stackTv.v.sample('alt_km', t);
// R7FIX END x01-stack-tv-thrust
      if (isNum(rawAltF)) { this._lastValidAltF = rawAltF; this._lastValidAltFT = t; }
      const altF = isNum(rawAltF)
        ? rawAltF
        : (this._lastValidAltF != null && Math.abs(t - this._lastValidAltFT) <= 25
          ? this._lastValidAltF
          : (tvUpper && tvUpper.valid ? (tvUpper.v.sample('alt_km', t) || 65) : 0));
      altFHeld = altF;
// R7FIX BEGIN x01-stack-tv-spd ICAgICAgY29uc3QgcmF3U3BkRiA9IHR2Rmlyc3Qudi5zYW1wbGUoJ3NwZWVkX2ttaCcsIHQpOwo=
      const rawSpdF = stackTv.v.sample('speed_kmh', t);
// R7FIX END x01-stack-tv-spd
      if (isNum(rawSpdF)) { this._lastValidSpdF = rawSpdF; this._lastValidSpdFT = t; }
      const spdF = isNum(rawSpdF)
        ? rawSpdF
        : (this._lastValidSpdF != null && Math.abs(t - this._lastValidSpdFT) <= 25 ? this._lastValidSpdF : 0);
      const landShape = (separated && altF < 3.5 && firstThrust.engines > 0 && firstThrust.engines <= 15)
        ? { len: firstThrust.engines <= 5 ? 0.26 : 0.40, rad: firstThrust.engines <= 5 ? 0.30 : 0.50, op: firstThrust.engines <= 5 ? 0.62 : 0.74, land: 1 }
        : undefined;
// R8FIX BEGIN y01-catch-plume ICAgICAgcmlnLmZpcnN0LnBsdW1lLnVwZGF0ZShmaXJzdFRocnVzdC50aHJ1c3QsIGFsdEYsIHdhbGwsIGZpcnN0VGhydXN0LmVuZ2luZXMsIGxhbmRTaGFwZSk7Cg==
      const _bcCut = (this._inBoosterCatchScene && isNum(this._boosterCatchT)) ? (1 - smooth(this._boosterCatchT - 0.8, this._boosterCatchT + 0.2, t)) : 1;
      rig.first.plume.update(firstThrust.thrust * _bcCut, altF, wall, _bcCut > 0.02 ? firstThrust.engines : 0, landShape);
// R8FIX END y01-catch-plume
      if (rig.first.updateSubStages) rig.first.updateSubStages(t, F, altF, wall, firstThrust.thrust);
      lightFirstNozzles(firstThrust.thrust, firstThrust.engines);
      // Starship hot-staging vented interstage ring glow
      if (rig.first.hotStage) {
        const hsInt = F.family === 'starship' && isFinite(F.stagingT)
          ? smooth(-1.5, -0.1, dtSep) * (1 - smooth(1.6, 5.2, dtSep))
          : 0;
        rig.first.hotStage.update(hsInt, wall);
      }
      // Cold-gas nitrogen RCS thruster puffs during separation flip & high-altitude ballistic coast
      if (rig.first.rcs) {
        const sepRcs = separated ? smooth(0, 0.8, dtSep) * (1 - smooth(24, 34, dtSep)) : 0;
        const coastRcs = (separated && altF > 32 && firstThrust.thrust < 0.08) ? 0.65 * smooth(32, 52, altF) : 0;
        rig.first.rcs.update(Math.max(sepRcs, coastRcs), wall, t);
      }
      // Booster atmospheric entry plasma sheath (descending below ~88 km after apogee at high speed)
      if (rig.first.reentry) {
        const altPrev = tvFirst.v.sample('alt_km', Math.max(tvFirst.v.t0, t - 2));
        const descending = isNum(altPrev) && altF < altPrev - 0.05 && t > (tvFirst.v.maxAltT || 180);
        let reInt = 0;
        if (descending && altF < 88 && altF > 14 && spdF > 2200) {
          const rho = Math.exp(-Math.max(0, altF - 18) / 14.5);
          const vNorm = clamp((spdF - 2200) / 3800, 0, 1.5);
          reInt = clamp(vNorm * vNorm * (0.45 + 1.8 * rho) * smooth(88, 62, altF) * smooth(14, 24, altF), 0, 1.15);
        }
        rig.first.reentry.update(reInt, wall);
      }
      rig.first.group.visible = true;
    } else if (separated && F && F.family === 'starship' && tvFirst && tvFirst.v && t > tvFirst.v.t1 && (() => {
      const cues = (F.raw && Array.isArray(F.raw.engine_cues)) ? F.raw.engine_cues : (Array.isArray(F.engineCues) ? F.engineCues : []);
      for (const c of cues) {
        if (c && c.vehicle === 'booster' && typeof c.source === 'string' && /catch|mechazilla|tower/i.test(c.source) && Array.isArray(c.t) && c.t.length >= 2) {
          const endOnIdx = Array.isArray(c.engines) ? c.engines.reduce((acc, e, idx) => (e > 0 ? idx : acc), -1) : c.t.length - 1;
          const tEnd = endOnIdx >= 0 ? c.t[endOnIdx] : c.t[c.t.length - 1];
          if (tEnd > tvFirst.v.t1 + 5) {
            const startAlt = tvFirst.v.sample('alt_km', tvFirst.v.t1);
            this._catchIllus = { tStart: tvFirst.v.t1, tEnd, startAltKm: isNum(startAlt) ? startAlt : 16.9, source: c.source };
            return true;
          }
        }
      }
      this._catchIllus = null;
      return false;
    })()) {
      // T-03: Data-driven tower-catch illustration after booster telemetry ends (tagged on screen as illustration, not telemetry)
      const ci = this._catchIllus;
      const u = smooth(ci.tStart, ci.tEnd, t);
      const altVisKm = ci.startAltKm * Math.pow(1 - u, 2.2);
      const padBaseR = 1.00009 + rig.dim.firstH * 0.12;
      const startR = padBaseR + (ci.startAltKm / 6371) * this.exag;
      const curR = padBaseR + (startR - padBaseR) * Math.pow(1 - u, 2.2);
      const _pe = new THREE.Vector3().crossVectors(Y_AXIS, this.siteDir).normalize();
      const _pn = new THREE.Vector3().crossVectors(this.siteDir, _pe).normalize();
      const _pfw = _pn.clone().multiplyScalar(Math.cos(this.az)).addScaledVector(_pe, Math.sin(this.az)).normalize();
      const latOff = (1 - u) * 0.0022;
      const posC = this.siteDir.clone().multiplyScalar(curR).addScaledVector(_pfw, latOff);
      rig.first.group.position.copy(posC);
      const uprightQ = new THREE.Quaternion().setFromUnitVectors(Y_AXIS, this.siteDir);
      const leanRad = (1 - smooth(ci.tEnd - 16, ci.tEnd - 2, t)) * 0.16 * smooth(ci.tStart, ci.tStart + 25, t);
      const leanAxis = new THREE.Vector3().crossVectors(_pfw, this.siteDir).normalize();
      const leanQ = new THREE.Quaternion().setFromAxisAngle(leanAxis, leanRad);
      rig.first.group.quaternion.copy(leanQ).multiply(uprightQ);
      rig.firstAtt.up.copy(this.siteDir);
      rig.firstAtt.nose.set(0, 1, 0).applyQuaternion(rig.first.group.quaternion).normalize();
      rig.firstAtt.fwdH.copy(_pfw);
      rig.firstAtt.right.copy(leanAxis);
      rig.firstAtt.back.copy(_pfw).negate();
      rig.firstAtt.quat.copy(rig.first.group.quaternion);
      altFHeld = altVisKm;
      // 13->3 Raptor landing burn plume T+374..392, cutoff once caught in chopsticks
      const inBurn = t >= 374 && t <= 392.2;
      const eng = inBurn ? (t < 385 ? 13 : 3) : 0;
      const th = inBurn ? (t < 385 ? 0.78 : 0.42) * (1 - smooth(391.2, 392.3, t)) : 0;
      const landShape = inBurn ? { len: eng <= 5 ? 0.28 : 0.42, rad: eng <= 5 ? 0.30 : 0.48, op: eng <= 5 ? 0.65 : 0.76, land: 1 } : undefined;
      rig.first.plume.update(th, altVisKm, wall, eng, landShape);
      lightFirstNozzles(th, eng);
      if (rig.first.hotStage) rig.first.hotStage.update(0, wall);
      if (rig.first.rcs) rig.first.rcs.update(t < 375 ? 0.35 : 0, wall, t);
      rig.first.group.visible = true;
// R8FIX BEGIN y01-keep-visible-after-t1 ICAgIH0gZWxzZSB7CiAgICAgIHJpZy5maXJzdC5ncm91cC52aXNpYmxlID0gZmFsc2U7CiAgICB9CgogICAgLy8gVXBwZXIgc3RhZ2UK
    } else if (separated && F && F.family === 'starship' && F.ending && F.ending.booster_ending && F.ending.booster_ending.type === 'catch' && isNum(F.ending.booster_ending.t) && t >= F.ending.booster_ending.t - 45 && t <= F.ending.booster_ending.t + 14) {
      const _bcT2 = F.ending.booster_ending.t;
      this._boosterCatchFlight = true;
      this._boosterCatchT = _bcT2;
      this._inBoosterCatchScene = true;
      const _peB2 = new THREE.Vector3().crossVectors(Y_AXIS, this.siteDir).normalize();
      const _pnB2 = new THREE.Vector3().crossVectors(this.siteDir, _peB2).normalize();
      const _pfwB2 = _pnB2.clone().multiplyScalar(Math.cos(this.az)).addScaledVector(_peB2, Math.sin(this.az)).normalize();
      const _prB2 = new THREE.Vector3().crossVectors(_pfwB2, this.siteDir).normalize();
      const _padBaseR2 = 1.00009 + rig.dim.firstH * 0.14;
      const _armShift2 = -rig.dim.radius * 0.45;
      rig.first.group.position.copy(this.siteDir).multiplyScalar(_padBaseR2).addScaledVector(_prB2, _armShift2);
      rig.first.group.quaternion.setFromUnitVectors(Y_AXIS, this.siteDir);
      rig.firstAtt.up.copy(this.siteDir);
      rig.firstAtt.nose.copy(this.siteDir);
      rig.firstAtt.fwdH.copy(_pfwB2);
      rig.firstAtt.right.copy(_prB2);
      rig.firstAtt.back.copy(_pfwB2).negate();
      rig.firstAtt.quat.copy(rig.first.group.quaternion);
      altFHeld = 0;
      rig.first.plume.update(0, 0, wall, 0);
      lightFirstNozzles(0, 0);
      if (rig.first.hotStage) rig.first.hotStage.update(0, wall);
      if (rig.first.rcs) rig.first.rcs.update(0, wall, t);
      rig.first.group.visible = true;
    } else if (leadingNoData) {
      this._boosterCatchFlight = !!(F && F.family === 'starship' && F.ending && F.ending.booster_ending && F.ending.booster_ending.type === 'catch');
      this._inBoosterCatchScene = false;
      const _peL = new THREE.Vector3().crossVectors(Y_AXIS, this.siteDir).normalize();
      const _pnL = new THREE.Vector3().crossVectors(this.siteDir, _peL).normalize();
      const _pfwL = _pnL.clone().multiplyScalar(Math.cos(this.az)).addScaledVector(_peL, Math.sin(this.az)).normalize();
      const _prL = new THREE.Vector3().crossVectors(_pfwL, this.siteDir).normalize();
      rig.first.group.position.copy(this.siteDir).multiplyScalar(1.00014);
      rig.first.group.quaternion.setFromUnitVectors(Y_AXIS, this.siteDir);
      rig.firstAtt.up.copy(this.siteDir);
      rig.firstAtt.nose.copy(this.siteDir);
      rig.firstAtt.fwdH.copy(_pfwL);
      rig.firstAtt.right.copy(_prL);
      rig.firstAtt.back.copy(_pfwL).negate();
      rig.firstAtt.quat.copy(rig.first.group.quaternion);
      rig.firstAtt.pitchDeg = 90;
      altFHeld = 0;
      rig.first.plume.update(0, 0, wall, 0);
      lightFirstNozzles(0, 0);
      if (rig.first.hotStage) rig.first.hotStage.update(0, wall);
      if (rig.first.rcs) rig.first.rcs.update(0, wall, t);
      rig.first.group.visible = true;
    } else {
      this._boosterCatchFlight = !!(F && F.family === 'starship' && F.ending && F.ending.booster_ending && F.ending.booster_ending.type === 'catch');
      this._inBoosterCatchScene = false;
      rig.first.group.visible = false;
    }

    // Upper stage
// R8FIX END y01-keep-visible-after-t1
    if (isShipCatchLeg) {
      const altRaw = tvUpper.v.sample('alt_km', t);
      const altS = isNum(altRaw) ? Math.max(0, altRaw) : 0.1;
      const spdS = tvUpper.v.sample('speed_kmh', t);
      const _pe = new THREE.Vector3().crossVectors(Y_AXIS, this.siteDir).normalize();
      const _pn = new THREE.Vector3().crossVectors(this.siteDir, _pe).normalize();
      const _pfw = _pn.clone().multiplyScalar(Math.cos(this.az)).addScaledVector(_pe, Math.sin(this.az)).normalize();
      const _pr = new THREE.Vector3().crossVectors(_pfw, this.siteDir).normalize();
      // Exact chopstick catch height: catchY = totalH * 0.62, forward catch pins at 0.76 * upperH
      const catchShipBaseR = 1.00009 + (rig.dim.totalH * 0.62 - rig.dim.upperH * 0.76);
      const altAboveCatchKm = Math.max(0, altS - 0.1);
      const curR = catchShipBaseR + (altAboveCatchKm / 6371) * this.exag;
      const uprightQ = new THREE.Quaternion().setFromUnitVectors(Y_AXIS, this.siteDir);
      const flipDone = smooth(81055, 81072, t);
      const bellyTilt = (1 - flipDone) * (altS > 25 ? 1.05 : 1.32);
      const tiltAxis = _pr.clone();
      const tiltQ = new THREE.Quaternion().setFromAxisAngle(tiltAxis, bellyTilt);
      // Sit centered inside the twin chopstick arms (X = -R * 0.45 in padGroup local basis)
      const armShift = -rig.dim.radius * 0.45 * smooth(81068, 81080, t);
      rig.upper.group.position.copy(this.siteDir).multiplyScalar(curR).addScaledVector(_pr, armShift);
      rig.upper.group.quaternion.copy(tiltQ).multiply(uprightQ);
      rig.upperAtt.up.copy(this.siteDir);
      rig.upperAtt.nose.set(0, 1, 0).applyQuaternion(rig.upper.group.quaternion).normalize();
      rig.upperAtt.fwdH.copy(_pfw);
      rig.upperAtt.right.copy(_pr);
      rig.upperAtt.back.copy(_pfw).negate();
      rig.upperAtt.quat.copy(rig.upper.group.quaternion);
      rig.upperAtt.pitchDeg = 90 - (bellyTilt * 180 / Math.PI);
      const inLandBurn = t >= 81055 && t <= 81081.6 && altS < 3.5;
      const thCatch = inLandBurn ? (0.85 * (1 - smooth(81080.5, 81081.6, t))) : 0;
      const landShape = inLandBurn ? { len: 0.36, rad: 0.34, op: 0.72, land: 1 } : undefined;
      rig.upper.plume.update(thCatch, altS, wall, inLandBurn ? 3 : 0, landShape);
      if (rig.upper.rcs) rig.upper.rcs.update((t >= 81040 && t < 81076) ? 0.55 : 0, wall, t);
      if (rig.upper.reentry) {
        let reInt = 0;
        if (altS > 14 && altS < 95 && isNum(spdS) && spdS > 2500) {
          const rho = Math.exp(-Math.max(0, altS - 18) / 14.5);
          const vNorm = clamp((spdS - 2500) / 8000, 0, 1.5);
          reInt = clamp(vNorm * vNorm * (0.45 + 1.8 * rho) * smooth(95, 68, altS) * smooth(14, 24, altS), 0, 1.15);
        }
        rig.upper.reentry.update(reInt, wall);
      }
      rig.upper.group.visible = true;
      upperThrust = {
        thrust: thCatch,
        phase: t >= 81081 ? 'TOWER CATCH' : (inLandBurn ? 'LANDING BURN' : (altS < 20 ? 'DESCENT' : 'REENTRY')),
        engines: inLandBurn ? 3 : 0,
      };
    } else if (oneTrackUpper) {
      liftPos(tvFirst.pos, _simPos);
      const nxt = sampleNext(tvFirst, t, _simNext);
      const gDeg = this._gammaAt(tvFirst.v, t);
      computeAttitude(_simPos, nxt, this.az, gDeg, rig.upperAtt, 0);
      rig.upper.group.position.copy(_simPos);
      rig.upper.group.quaternion.copy(rig.upperAtt.quat);
      const altU = tvFirst.v.sample('alt_km', t) || 80;
      upperThrust = computeThrustAndPhase(F, tvFirst.v, t);
      rig.upper.plume.update(upperThrust.thrust, altU, wall, upperThrust.engines);
      if (rig.upper.rcs) rig.upper.rcs.update(0, wall, t);
      if (rig.upper.reentry) rig.upper.reentry.update(0, wall);
      rig.upper.group.visible = true;
// R7FIX BEGIN x01-stack-tv-upper ICAgIH0gZWxzZSBpZiAoIXNlcGFyYXRlZCkgewogICAgICBpZiAodHZGaXJzdCAmJiB0dkZpcnN0LnZhbGlkKSB7Cg==
    } else if (!separated) {
      if ((stackTv && stackTv.valid) || leadingNoData) {
// R7FIX END x01-stack-tv-upper
        rig.upper.group.position.copy(rig.first.group.position).addScaledVector(rig.firstAtt.nose, rig.first.height * 0.99);
        rig.upper.group.quaternion.copy(rig.firstAtt.quat);
        rig.upperAtt.up.copy(rig.firstAtt.up);
        rig.upperAtt.fwdH.copy(rig.firstAtt.fwdH);
        rig.upperAtt.nose.copy(rig.firstAtt.nose);
        rig.upperAtt.right.copy(rig.firstAtt.right);
        rig.upperAtt.back.copy(rig.firstAtt.back);
        rig.upperAtt.quat.copy(rig.firstAtt.quat);
        rig.upperAtt.pitchDeg = rig.firstAtt.pitchDeg;
        // Starship hot-staging pre-ignition 1s before sep
        const hotPre = F.family === 'starship' && isFinite(F.stagingT) && t >= F.stagingT - 1.2;
// R7FIX BEGIN x01-stack-tv-upper-alt ICAgICAgICBjb25zdCBhbHRGID0gdHZGaXJzdC52LnNhbXBsZSgnYWx0X2ttJywgdCkgfHwgMDsK
        const altF = (stackTv && stackTv.v) ? (stackTv.v.sample('alt_km', t) || 0) : 0;
// R7FIX END x01-stack-tv-upper-alt
        rig.upper.plume.update(hotPre ? 0.55 : 0, altF, wall, 33, hotPre ? hotShape(0) : undefined);
        if (rig.upper.updateSubStages) rig.upper.updateSubStages(t, F, altF, wall, hotPre ? 0.55 : 0);
        if (rig.upper.nozzleMat) rig.upper.nozzleMat.emissive.setRGB(0, 0, 0);
        if (rig.upper.rcs) rig.upper.rcs.update(0, wall, t);
        if (rig.upper.reentry) rig.upper.reentry.update(0, wall);
        rig.upper.group.visible = true;
      } else {
        rig.upper.group.visible = false;
      }
    } else if (tvUpper && tvUpper.valid) {
      liftPos(tvUpper.pos, _simPos);
// SHUTTLE ETSEP BEGIN hold-attitude ICAgICAgY29uc3Qgbnh0ID0gc2FtcGxlTmV4dCh0dlVwcGVyLCB0LCBfc2ltTmV4dCk7Cg==
      let nxt = sampleNext(tvUpper, t, _simNext);
      if (F.shuttleEt && t > tvUpper.v.t1 - 1.2) {
        const prevPos = new THREE.Vector3();
        if (this._posAt(tvUpper, tvUpper.v.t1 - 1.2, prevPos)) {
          _simNext.subVectors(tvUpper.pos, prevPos).add(tvUpper.pos);
          nxt = _simNext;
        }
      }
// SHUTTLE ETSEP END hold-attitude
      const gDeg = this._gammaAt(tvUpper.v, t);
      const shipRoll = this._shipRollAt(F, t);
      computeAttitude(_simPos, nxt, this.az, gDeg, rig.upperAtt, shipRoll);
      // BH-70: continuous, telemetry-anchored stage separation (zero teleport, realistic spacing, boostback plume preserved)
      const SEP_WINDOW_S = 40;
      if (dtSep >= 0 && dtSep < SEP_WINDOW_S) {
        const H = rig.first.height;
        const hasTel = !!(tvFirst && tvFirst.valid && this._telFirstPos.lengthSq() > 0.5);
        const telVec = hasTel ? this._telFirstPos.clone().sub(_simPos) : new THREE.Vector3();
        const telDist = hasTel ? telVec.length() : 0;
        const gain = 1 + 0.5 * (1 - smooth(22, SEP_WINDOW_S, dtSep));
        // BH-89: keep Super Heavy tight and visible in Starship ONBOARD body frame during T+145..155 hot staging
        const kinFloor = 0.99 * H + 0.24 * H * smooth(0, 8, dtSep) + 0.45 * H * smooth(8, 22, dtSep);
        const want = Math.max(kinFloor, 0.99 * H + gain * Math.max(0, telDist - 0.99 * H));
        const dist = dtSep >= SEP_WINDOW_S - 2 && hasTel && telDist > 0.99 * H
          ? Math.max(want, telDist)
          : Math.max(this._sepPrev || 0.99 * H, want);
        this._sepPrev = dist;

        // In rolled ONBOARD body frame (-nose = aft, -back = down on screen, +right = left on screen)
        const kDrift = smooth(0.5, 6.5, dtSep);
        const kinDir = rig.upperAtt.nose.clone().negate()
          .addScaledVector(rig.upperAtt.back, -0.52 * kDrift)
          .addScaledVector(rig.upperAtt.right, 0.50 * kDrift)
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
          _sepQ.setFromAxisAngle(_sepAxis, flipAngle * 1.18);
          rig.first.group.quaternion.premultiply(_sepQ);
        }
        if (hasTel && dirBlend > 0) {
          rig.first.group.quaternion.slerp(this._telFirstQuat, dirBlend);
        }
        // Place booster so center-to-center distance along sepDir is strictly monotone while pivoting cleanly around CG
        const flippedNose = new THREE.Vector3(0, 1, 0).applyQuaternion(rig.first.group.quaternion);
        const cgOffset = rig.upperAtt.nose.clone().sub(flippedNose).multiplyScalar(0.38 * H * (1 - dirBlend));
        const placed = _simPos.clone().addScaledVector(sepDir, dist).add(cgOffset);
        const effDist = placed.distanceTo(_simPos);
        if (effDist < dist) {
          const dirOut = placed.clone().sub(_simPos);
          if (dirOut.lengthSq() > 1e-12) dirOut.normalize();
          else dirOut.copy(sepDir);
          placed.copy(_simPos).addScaledVector(dirOut, dist);
        }
        rig.first.group.position.copy(placed);
        // Keep real booster thrust & boostback plume lit instead of forcing dark
        const sepAlt = altFHeld > 0 ? altFHeld : (tvUpper.v.sample('alt_km', t) || 65);
        if (rig.first.updateSubStages) rig.first.updateSubStages(t, F, sepAlt, wall, firstThrust ? firstThrust.thrust : 0);
        // BH-86: the boostback burn fires forward after the flip; at vacuum scale it drew a beam several stack
        // heights long past the ship. Keep it a short, narrower reduced engine burn tied to the booster.
        const boostShape = (dtSep > 3.2 && sepAlt > 30)
          ? { len: 1 - 0.80 * smooth(3.2, 9, dtSep), rad: 1 - 0.30 * smooth(3.2, 9, dtSep), op: 1 - 0.35 * smooth(3.2, 9, dtSep) }
          : undefined;
        rig.first.plume.update(firstThrust.thrust, sepAlt, wall, firstThrust.engines, boostShape);
        lightFirstNozzles(firstThrust.thrust, firstThrust.engines);
        if (rig.first.hotStage && F.family === 'starship') {
          rig.first.hotStage.update(smooth(-1.0, 0.15, dtSep) * (1 - smooth(2.2, 6.8, dtSep)), wall);
        }
        if (rig.first.rcs) {
          const flipRcs = smooth(2.5, 4.5, dtSep) * (1 - smooth(20, 26, dtSep)) * 0.72;
          rig.first.rcs.update(flipRcs, wall, t);
        }
        rig.first.group.visible = true;
      }
      rig.upper.group.position.copy(_simPos);
      rig.upper.group.quaternion.copy(rig.upperAtt.quat);
      upperThrust = computeThrustAndPhase(F, tvUpper.v, t);
      const altU = tvUpper.v.sample('alt_km', t) || 0;
      const spdU = tvUpper.v.sample('speed_kmh', t) || 0;
      rig.upper.plume.update(upperThrust.thrust, altU, wall, 33, (F.family === 'starship' && dtSep >= 0 && dtSep < 24) ? hotShape(dtSep) : undefined);
      if (rig.upper.nozzleMat) {
        const th = upperThrust.thrust;
        rig.upper.nozzleMat.emissive.setRGB(0.85 * th, 0.22 * th, 0.04 * th);
      }
      if (rig.upper.rcs) {
        const sepRcs = smooth(0.4, 1.8, dtSep) * (1 - smooth(6, 12, dtSep)) * 0.55;
        const orbWindow = (altU > 110 && upperThrust.thrust < 0.05) ? smooth(0.75, 0.95, Math.sin(t * 0.45)) * 0.22 : 0;
        rig.upper.rcs.update(Math.max(sepRcs, orbWindow), wall, t);
      }
      if (rig.upper.reentry) {
        const altPrev = tvUpper.v.sample('alt_km', Math.max(tvUpper.v.t0, t - 2));
        const descending = isNum(altPrev) && altU < altPrev - 0.05;
        let reInt = 0;
        if (descending && altU < 95 && altU > 18 && spdU > 7200) {
          const vKms = spdU / 3600;
          const rho = Math.exp(-Math.max(0, altU - 30) / 13.0);
          reInt = clamp(((vKms - 2.0) / 4.5) * (0.55 + 1.8 * rho) * smooth(95, 72, altU) * smooth(18, 32, altU), 0, 1.2);
        }
        rig.upper.reentry.update(reInt, wall);
      }
      rig.upper.group.visible = true;
    } else if (tvFirst && tvFirst.valid && dtSep >= 0 && dtSep < 35) {
      // Single-stage telemetry flights (e.g. f9a/nrol/u432): still show upper stage pulling away with ignition
      const drift = rig.first.height * (1.05 + dtSep * 0.42);
      rig.upper.group.position.copy(rig.first.group.position).addScaledVector(rig.firstAtt.nose, drift);
      rig.upper.group.quaternion.copy(rig.firstAtt.quat);
      const altF = tvFirst.v.sample('alt_km', t) || 65;
      rig.upper.plume.update(smooth(0.8, 2.5, dtSep) * 0.85, altF, wall);
      if (rig.upper.rcs) rig.upper.rcs.update(0, wall, t);
      if (rig.upper.reentry) rig.upper.reentry.update(0, wall);
      rig.upper.group.visible = true;
    } else {
      rig.upper.group.visible = false;
    }

    rig.root.visible = isSimCam;

    // Active vehicle telemetry summary for SimHud & SimAudio (T-03: data-driven catch illustration & no-data blanking)
    const ciNow = this._catchIllus || null;
    const followFirst = (s.follow === 'booster' || s.follow === 'first' || (F.first && s.follow === F.first.name));
    const wantBoosterCatch = !!(ciNow && separated && rig.first && rig.first.group.visible && followFirst && t >= ciNow.tStart);
    const isCatchIllustration = !!(ciNow && wantBoosterCatch && tvFirst && tvFirst.v && t > tvFirst.v.t1);
    const useUpper = isShipCatchLeg || oneTrackUpper || (!wantBoosterCatch && separated && rig.upper.group.visible && ((active && active.v.role === 'upper') || !rig.first.group.visible));
    const activeTv = oneTrackUpper ? tvFirst : (useUpper ? tvUpper : (wantBoosterCatch ? tvFirst : (tvFirst && tvFirst.valid ? tvFirst : active)));
    const activeV = activeTv ? activeTv.v : (F.first || F.vehicles[0]);
    const activeAtt = useUpper ? rig.upperAtt : rig.firstAtt;
    const activeTp = useUpper ? upperThrust : firstThrust;
    const activeGroup = useUpper ? rig.upper.group : rig.first.group;
    const activeH = useUpper ? rig.upper.height : (separated ? rig.first.height : rig.dim.totalH);

    const hasVehData = !!(activeV && !isCatchIllustration && (t <= 0 || (t >= activeV.t0 && t <= activeV.t1)));
    const tSample = activeV ? clamp(t, activeV.t0, activeV.t1) : t;
// SHUTTLE ETSEP BEGIN visual-lighting ICAgIGNvbnN0IGFsdEttID0gaGFzVmVoRGF0YSA/ICgoYWN0aXZlViAmJiB0ID49IGFjdGl2ZVYudDApID8gKGFjdGl2ZVYuc2FtcGxlKCdhbHRfa20nLCB0U2FtcGxlKSB8fCAwKSA6IDApIDogKHdhbnRCb29zdGVyQ2F0Y2ggPyBhbHRGSGVsZCA6IDApOwo=
// R8FIX BEGIN y02-alt-fallback ICAgIGNvbnN0IGFsdEttID0gaGFzVmVoRGF0YSA/ICgoYWN0aXZlViAmJiB0ID49IGFjdGl2ZVYudDApID8gKGFjdGl2ZVYuc2FtcGxlKCdhbHRfa20nLCB0U2FtcGxlKSB8fCAwKSA6IDApIDogKEYgJiYgRi5zaHV0dGxlRXQgJiYgRi51cHBlciAmJiB0ID4gRi51cHBlci50MSA/IChGLnVwcGVyLnNhbXBsZSgnYWx0X2ttJywgRi51cHBlci50MSkgfHwgMCkgOiAod2FudEJvb3N0ZXJDYXRjaCA/IGFsdEZIZWxkIDogMCkpOwo=
    const _rawActiveAlt = (hasVehData && activeV && t >= activeV.t0) ? activeV.sample('alt_km', tSample) : null;
    if (t <= 0) this._lastKnownAltKm = 0;
    else if (isNum(_rawActiveAlt)) this._lastKnownAltKm = _rawActiveAlt;
    const _isBcNow = !!(this._inBoosterCatchScene && !useUpper);
    const altMissing = !!(leadingNoData || (hasVehData && t > 0 && !isNum(_rawActiveAlt) && !isCatchIllustration && !isShipCatchLeg && !_isBcNow));
    const _lastAlt = altMissing ? this._lastKnownAlt(activeV, tSample) : null;
    const altKm = leadingNoData
      ? 0
      : (hasVehData
        ? (t <= 0 ? 0 : (isNum(_rawActiveAlt) ? _rawActiveAlt : (isNum(_lastAlt) ? _lastAlt : (isNum(this._lastKnownAltKm) && this._lastKnownAltKm > 0 ? this._lastKnownAltKm : 100))))
        : (F && F.shuttleEt && F.upper && t > F.upper.t1 ? (F.upper.sample('alt_km', F.upper.t1) || 0) : ((wantBoosterCatch || _isBcNow) ? altFHeld : (isNum(this._lastKnownAltKm) ? this._lastKnownAltKm : 100))));
// R8FIX END y02-alt-fallback
// SHUTTLE ETSEP END visual-lighting
    const speedKmh = hasVehData ? ((activeV && t >= activeV.t0) ? activeV.sample('speed_kmh', tSample) : (t <= 0 ? 0 : null)) : null;
    const atPadRest = hasVehData && t <= 0 && (!isNum(speedKmh) || speedKmh <= 1);
    const rawG = atPadRest ? 1.0 : (hasVehData && activeV && t >= activeV.t0 ? activeV.sample('proper_g', tSample) : null);
    const properG = isNum(rawG) ? Math.max(0, rawG) : null;
    const qKpa = hasVehData ? ((activeV && t >= activeV.t0) ? activeV.sample('q_kpa', tSample) : (t <= 0 ? 0 : null)) : null;
    const altModelled = !!(hasVehData && activeV && typeof activeV.status === 'function' && activeV.status('alt_status', tSample) === 'model');
    const isHistoric = !!(F && (F.isHistoric || F.family === 'historic'));

    const fmtMMSS = (sec) => {
      const m = Math.floor(sec / 60), r = Math.round(sec % 60);
      return 'T+' + m + ':' + (r < 10 ? '0' : '') + r;
    };
    this.simInfo = {
      camMode: this.camMode,
      phase: hasVehData ? activeTp.phase : (isCatchIllustration ? 'ILLUSTRATION' : ''),
      pitchDeg: hasVehData ? activeAtt.pitchDeg : null,
      speedKmh,
// R8FIX BEGIN y02-siminfo-flag ICAgICAgYWx0S206IGhhc1ZlaERhdGEgPyBhbHRLbSA6IG51bGwsCg==
      altKm: (hasVehData && !altMissing) ? altKm : null,
      altMissing,
// R8FIX END y02-siminfo-flag
      properG,
      qKpa,
      qPeak: F.qPeak,
      thrust: activeTp.thrust,
      playing: s.playing,
      hasData: hasVehData,
      altModelled,
      isHistoric,
      isIllustration: isCatchIllustration || isShipCatchLeg,
      illustrationNote: isShipCatchLeg
        ? 'ILLUSTRATION, NOT TELEMETRY (NO GROUND TRACK): Ship 43 held above Starbase pad at webcast altitude'
        : (isCatchIllustration
          ? 'ILLUSTRATION, NOT TELEMETRY: booster data ends at ' + fmtMMSS(ciNow.tStart) + ' (source: webcast SUPER HEAVY LANDING marker)'
          : ''),
    };

// SHUTTLE ETSEP BEGIN illustration ICAgIGlmICghaXNTaW1DYW0pIHsKICAgICAgaWYgKHRoaXMuc2ltU3VuTGlnaHQgJiYgdGhpcy5zaW1TdW5MaWdodC5jYXN0U2hhZG93KSB7Cg==
    {
      const shExt = !!(F && F.shuttleEt && F.upper && t > F.upper.t1 && t <= F.tEnd);
      let badge = document.getElementById('shuttle-etsep-note');
      if (shExt && !badge) {
        badge = document.createElement('div');
        badge.id = 'shuttle-etsep-note';
        badge.style.cssText = 'position:fixed;left:50%;top:30%;transform:translateX(-50%);z-index:40;max-width:92vw;box-sizing:border-box;padding:5px 10px;border-radius:8px;background:rgba(8,14,26,.78);color:#dce8f5;font:600 11px/1.35 system-ui,sans-serif;text-align:center;pointer-events:none;letter-spacing:.03em;';
        document.body.appendChild(badge);
      }
      if (badge) {
        badge.hidden = !shExt;
        if (shExt) {
          badge.style.top = window.innerWidth <= 600 ? '59%' : '20%';
          const txt = t >= F.shuttleEt.t
            ? 'ET SEP' + (F.shuttleEt.timing === 'nominal' ? ' (NOMINAL TIME)' : '') + ' | ILLUSTRATION, NOT TELEMETRY'
            : 'END OF TELEMETRY | ILLUSTRATION: last state held';
          if (badge.textContent !== txt) badge.textContent = txt;
        }
      }
      if (shExt) {
        this.simInfo.phase = t >= F.shuttleEt.t ? 'ET SEP (ILLUSTRATION)' : 'END OF TELEMETRY';
        this.simInfo.shuttleHeldAltKm = F.upper.sample('alt_km', F.upper.t1);
      }
    }
    if (!isSimCam) {
      if (this.simSunLight && this.simSunLight.castShadow) {
// SHUTTLE ETSEP END illustration
        this.simSunLight.castShadow = false;
        this.simSunLight.position.copy(this.uSun.value).multiplyScalar(12);
        this.simSunLight.target.position.set(0, 0, 0);
        this.simSunLight.target.updateMatrixWorld();
      }
      return;
    }

    // Altitude- and solar-elevation-adaptive PMREM environment: dark space env at night or orbit
    const skyElevEnv = (this._lastSky && this._lastSky.sun && isNum(this._lastSky.sun.elevationDeg)) ? this._lastSky.sun.elevationDeg : 45;
    const dayEnvFactor = smooth(-10, 6, skyElevEnv);
    if (this.envDay && this.envSpace) {
      const targetEnv = (altKm < 32 && dayEnvFactor > 0.25) ? this.envDay : this.envSpace;
      if (this.scene.environment !== targetEnv) this.scene.environment = targetEnv;
      if ('environmentIntensity' in this.scene) {
        const baseEnv = altKm < 32
          ? 1.12 - 0.16 * smooth(10, 32, altKm)
          : 0.88 + 0.18 * smooth(32, 95, altKm);
        const minFloor = (this.camMode === 'onboard' || this.camMode === 'chase') ? 0.58 : 0.20;
        this.scene.environmentIntensity = Math.max(minFloor, baseEnv * (0.35 + 0.65 * dayEnvFactor));
      }
    }

    // Warm orange plume bounce light on hull & launch tower at liftoff, smoothly decayed so pad ground never blows out
    const flicker = 0.92 + 0.08 * Math.sin(wall * 47.0) * Math.cos(wall * 31.0);
    const lowWarm = 1 - smooth(1.5, 16.0, altKm);
    if (F.family === 'starship' && altKm > 16.0) {
      rig.plumeLight.color.setHex(0x9ec6ff);
    } else {
      // Warm amber-orange liftoff bounce light (engine afterburning + steam scatter)
      rig.plumeLight.color.setRGB(1.0, 0.56 + 0.16 * (1 - lowWarm), 0.24 + 0.54 * (1 - lowWarm));
    }
    rig.plumeLight.position.copy(activeGroup.position).addScaledVector(activeAtt.nose, -activeH * 0.18);
    // Clamp distance & fade cleanly as rocket climbs past the pad (zero ground blowout at T+28s)
    const padClamp = this.camMode === 'pad' ? (1 - smooth(14, 24, t)) : 1.0;
    const skyElev = (this._lastSky && this._lastSky.sun && isNum(this._lastSky.sun.elevationDeg)) ? this._lastSky.sun.elevationDeg : 45;
    const nightBoost = 1.0 + 0.55 * (1 - smooth(-8, 6, skyElev));
    rig.plumeLight.intensity = clamp(activeTp.thrust, 0, 1.1) * (1.28 * lowWarm + 0.85 * (1 - lowWarm)) * flicker * padClamp * nightBoost;

    // Approximate transonic Mach number from standard atmosphere speed of sound
    const soundKmh = altKm < 11 ? (1225 - 14.8 * altKm) : (altKm < 25 ? 1062 : 1095);
    const machNum = isNum(speedKmh) ? (speedKmh / soundKmh) : null;

    // Transonic Max-Q condensation vapor cone around active vehicle nose/interstage
    const vaporCam = this.camMode === 'onboard' ? 0.18 : (this.camMode === 'pad' ? 0.72 : 0.55);
    rig.vaporCone.update(qKpa, wall, machNum, altKm, vaporCam);

    // Launchpad & liftoff steam visibility keyed to real altitude (km) so exaggerated pad never
    // lingers beneath high-altitude Max-Q ONBOARD or CHASE views.
// R8FIX BEGIN y02-y01-pad-visible ICAgIHJpZy5wYWRHcm91cC52aXNpYmxlID0gdGhpcy5jYW1Nb2RlID09PSAncGFkJyB8fCAoaXNTaGlwQ2F0Y2hMZWcgJiYgYWx0S20gPCAxMi4wKSB8fCBhbHRLbSA8ICh0aGlzLmNhbU1vZGUgPT09ICdvbmJvYXJkJyA/IDguNSA6IDMuNyk7Cg==
    rig.padGroup.visible = (leadingNoData || !altMissing) && (this.camMode === 'pad' || (isShipCatchLeg && altKm < 12.0) || (!!this._inBoosterCatchScene && altFHeld < 12.0) || altKm < (this.camMode === 'onboard' ? 8.5 : 3.7));
// R8FIX END y02-y01-pad-visible
    this._saturnNow = {
      F,
      active: !separated && !F.catchLeg && !this._inBoosterCatchScene,
      launched: t > 0,
      alt: tvFirst && tvFirst.v ? tvFirst.v.sample('alt_km', t) : null,
    };
    this._applyPadRecession(rig, activeGroup);
    // SHUTTLE MODEL HOOK BEGIN (apply_shuttle_model.py): shuttle family only.
    if (F && F.family === 'shuttle' && rig.first && rig.first.shuttle && rig.upper && rig.upper.shuttle) {
      const shSep = isFinite(F.stagingT) ? (t - F.stagingT) : -1;
      const shFirst = rig.first.group, shUpper = rig.upper.group;
      if (shSep < 0) {
        // Full stack: orbiter and ET sit beside the SRBs on the same pose as the SRB group.
        if (shFirst.visible) {
          shUpper.position.copy(shFirst.position);
          shUpper.quaternion.copy(shFirst.quaternion);
          shUpper.visible = true;
          rig.upperAtt.quat.copy(shUpper.quaternion);
        }
        rig.first.setSep(-1);
        // SSMEs burn from liftoff together with the SRBs (the generic path leaves the upper plume off before staging).
        const shAlt = tvFirst && tvFirst.v ? (tvFirst.v.sample('alt_km', Math.max(0, t)) || 0) : 0;
        const shTh = t > 0 ? Math.max(firstThrust && firstThrust.thrust ? firstThrust.thrust : 0, 0.85) : 0;
        rig.upper.plume.update(shTh, shAlt, wall, 3);
      } else {
        // After SRB separation the SRB track has ended, so the two SRBs are drawn on the orbiter and ET pose
        // and fall away as a visual separation; they are hidden 30 s later.
        if (shUpper.visible && shSep < 30) {
          shFirst.position.copy(shUpper.position);
          shFirst.quaternion.copy(shUpper.quaternion);
          shFirst.visible = true;
        } else {
          shFirst.visible = false;
        }
        rig.first.setSep(shSep);
        rig.first.plume.update(0, 0, wall);
      }
    }
// SHUTTLE ORBIT BEGIN oms-plume ICAgIC8vIFNIVVRUTEUgTU9ERUwgSE9PSyBFTkQK
    if (F && F.family === 'shuttle' && rig.upper && rig.upper.shuttle && F.meta && F.meta.orbit_insert && !F.meta.orbit_insert.held) {
      const etOrb = rig.upper.orbiter || rig.upper.group.getObjectByName('shuttleOrbiter');
      if (etOrb) {
        let oms = rig.upper._omsPlume;
        if (!oms) {
          const U = 0.0020 / 70;
          const group = new THREE.Group();
          group.name = 'shuttleOmsPlumes';
          const canvas = document.createElement('canvas');
          canvas.width = 64; canvas.height = 128;
          const cx = canvas.getContext('2d');
          const grad = cx.createLinearGradient(0, 0, 0, 128);
          grad.addColorStop(0, 'rgba(255,244,214,0.95)');
          grad.addColorStop(0.4, 'rgba(255,186,90,0.8)');
          grad.addColorStop(1, 'rgba(255,120,40,0)');
          cx.fillStyle = grad;
          cx.beginPath();
          cx.moveTo(24, 0); cx.lineTo(40, 0); cx.lineTo(54, 128); cx.lineTo(10, 128); cx.closePath();
          cx.fill();
          const tex = new THREE.CanvasTexture(canvas);
          let hullY = 0;
          const hull = etOrb.getObjectByName('shuttleOrbiterHull');
          if (hull) { hull.geometry.computeBoundingBox(); hullY = hull.geometry.boundingBox.min.y; }
          const fH = 3.1 * U;
          for (const side of [-1, 1]) {
            const mat = new THREE.SpriteMaterial({ map: tex, color: 0xffffff, transparent: true, opacity: 0.95, depthWrite: false });
            const sp = new THREE.Sprite(mat);
            sp.center.set(0.5, 1.0);
            sp.position.set(side * 2.35 * U, hullY + 0.4 * U, -fH * 0.72);
            sp.scale.set(2.2 * U, 9.0 * U, 1);
            sp.renderOrder = 21;
            group.add(sp);
          }
          group.visible = false;
          etOrb.add(group);
          oms = rig.upper._omsPlume = { group: group };
        }
        const burns = F.meta.orbit_insert.burns || [];
        oms.group.visible = burns.some((b) => t >= b.ign && t <= b.cut);
      }
      const mecoT = F.shuttleEt ? F.shuttleEt.meco_t : null;
      if (mecoT != null && t >= mecoT && rig.upper.plume) rig.upper.plume.update(0, 0, wall);
    }
    // SHUTTLE MODEL HOOK END
// SHUTTLE ORBIT END oms-plume
// SHUTTLE ETSEP BEGIN separate ICAgIC8vIEJILTg2L0JILTEwNjogcGxhY2UgdGhlIE1heCBRIHZhcG9yIGNvbmUgQUZURVIgdGhlIHBhZCByZWNlc3Npb24gbGlmdCwgdXNpbmcgdGhlIGxpdmUgaHVsbCBwb3NlLgo=
    if (F && (F.family === 'shuttle') && rig.upper && rig.upper.shuttle) {
      const etOrb = rig.upper.orbiter || rig.upper.group.getObjectByName('shuttleOrbiter');
      if (etOrb && etOrb.parent) {
        const etParent = etOrb.parent;
        let st = rig.upper._etSep;
        if (!st) {
          const U = 0.0020 / 70;
          const tank = new THREE.Group();
          tank.name = 'shuttleExternalTank';
          for (const child of [...etParent.children]) {
            if (child !== etOrb) tank.add(child);
          }
          // Pivot the tank around its middle so a small rotation does not swing it through the orbiter.
          const pivot = new THREE.Group();
          pivot.name = 'shuttleExternalTankPivot';
          const mid = 32.8 * U;
          pivot.position.y = mid;
          tank.position.y = -mid;
          pivot.add(tank);
          etParent.add(pivot);

          const rcs = new THREE.Group();
          rcs.name = 'shuttleEtRcs';
          const canvas = document.createElement('canvas');
          canvas.width = canvas.height = 64;
          const cx = canvas.getContext('2d');
          const grad = cx.createRadialGradient(32, 32, 0, 32, 32, 32);
          grad.addColorStop(0, 'rgba(255,255,255,1)');
          grad.addColorStop(0.35, 'rgba(235,244,255,0.85)');
          grad.addColorStop(0.7, 'rgba(150,175,205,0.35)');
          grad.addColorStop(1, 'rgba(220,235,255,0)');
          cx.fillStyle = grad;
          cx.fillRect(0, 0, 64, 64);
          const tex = new THREE.CanvasTexture(canvas);
          const mat = new THREE.SpriteMaterial({ map: tex, color: 0xffffff, transparent: true, opacity: 0, depthWrite: false });
          const orbLen = 37.2 * U;
          let hullY = 0;
          const hull = etOrb.getObjectByName('shuttleOrbiterHull');
          if (hull) {
            hull.geometry.computeBoundingBox();
            hullY = hull.geometry.boundingBox.min.y;
          }
          for (const along of [6.0, 31.0]) {
            for (const side of [-1, 1]) {
              for (let k = 0; k < 3; k++) {
                const sp = new THREE.Sprite(mat);
                sp.userData.puff = { along, side, k };
                sp.renderOrder = 20;
                rcs.add(sp);
              }
            }
          }
          rcs.visible = false;
          etOrb.add(rcs);
          st = rig.upper._etSep = { pivot, rcs, mat, U, mid, hullY, orbLen };
        }
        const et = F.shuttleEt;
        const dtEt = et ? t - et.t : -1;
        if (dtEt >= 0) {
          // SHUTTLE ETDRIFT BEGIN motion
          const U = st.U;
          {
            // Visual illustration only. Every value below depends on the current replay time.
            const s = dtEt;
            const ease = (a, b, x) => {
              const u = Math.max(0, Math.min(1, (x - a) / (b - a)));
              return u * u * (3 - 2 * u);
            };
            const oi = F.meta && F.meta.orbit_insert;
            let hide = 95;
            if (oi && !oi.held) {
              for (const b of (oi.burns || [])) {
                if (b && Number.isFinite(b.ign) && b.ign >= et.t) hide = Math.min(hide, b.ign - et.t);
              }
              if (Number.isFinite(oi.end_t) && oi.end_t >= et.t) hide = Math.min(hide, oi.end_t - et.t);
            }
            const fadeLen = Math.min(22, Math.max(0.001, hide * 0.3));
            const alpha = s >= hide ? 0 : 1 - ease(hide - fadeLen, hide, s);

            // First 10 s: about 2.2 m/s away from the orbiter belly and aft.
            // Later the tank falls behind, and drops toward the Earth.
            // Freeze the hidden tank's visual offset once it has faded out.
            const v = Math.min(s, hide);
            const late = Math.max(0, v - 10);
            const initial = Math.min(v, 10);
            // Keep the initial clearance from the orbiter, then move aft and toward the Earth.
            const aft = 0.8 * v + 0.024 * late * late;
            const lower = Math.max(0, v - 10);
            const drop = 0.025 * lower * lower * (0.65 + 0.35 * ease(45, 90, v));
            const away = v <= 10 ? 2.0 * initial : 20.0;
            const side = 0;

            if (!st.driftDown) st.driftDown = new THREE.Vector3();
            const down = st.driftDown.copy(rig.upper.group.position).multiplyScalar(-1);
            if (down.lengthSq() > 1e-12) {
              const chain = [];
              let node = etParent;
              while (node && node !== rig.upper.group) {
                chain.push(node);
                node = node.parent;
              }
              if (node === rig.upper.group) {
                chain.push(rig.upper.group);
                const q = st.driftQuat || (st.driftQuat = new THREE.Quaternion());
                for (let i = chain.length - 1; i >= 0; i--) {
                  const o = chain[i];
                  down.applyQuaternion(q.copy(o.quaternion).invert());
                  if (o.scale.x) down.x /= o.scale.x;
                  if (o.scale.y) down.y /= o.scale.y;
                  if (o.scale.z) down.z /= o.scale.z;
                }
                down.normalize();
              } else {
                down.set(0, 0, 1);
              }
            } else {
              down.set(0, 0, 1);
            }
            st.pivot.position.set(
              side * U + down.x * drop * U,
              st.mid - aft * U + down.y * drop * U,
              away * U + down.z * drop * U
            );
            st.pivot.rotation.set(0, 0, 0);
            st.pivot.rotateX(-Math.min(0.45, 0.006 * late));
            st.pivot.visible = alpha > 0;
            st.driftAlpha = alpha;
          }
          // SHUTTLE ETDRIFT END motion
        } else {
          st.pivot.position.set(0, st.mid, 0);
          st.pivot.rotation.set(0, 0, 0);
        }
        // SHUTTLE ETDRIFT BEGIN fade
        {
          const alpha = dtEt < 0 ? 1 : (st.driftAlpha == null ? 1 : st.driftAlpha);
          if (dtEt < 0) {
            st.pivot.position.set(0, st.mid, 0);
            st.pivot.rotation.set(0, 0, 0);
            st.pivot.visible = true;
            st.driftAlpha = 1;
          }
          if (!st.fade && alpha < 1) {
            st.fade = [];
            const clones = new Map();
            const faded = (m) => {
              if (!clones.has(m)) {
                const c = m.clone();
                if (Object.prototype.hasOwnProperty.call(m, 'onBeforeCompile')) c.onBeforeCompile = m.onBeforeCompile;
                if (Object.prototype.hasOwnProperty.call(m, 'customProgramCacheKey')) c.customProgramCacheKey = m.customProgramCacheKey;
                c.transparent = true;
                c.depthWrite = false;
                c.userData = { ...c.userData, etDriftOpacity: m.opacity };
                clones.set(m, c);
              }
              return clones.get(m);
            };
            st.pivot.traverse((o) => {
              if (!o.material) return;
              const original = o.material;
              const translucent = Array.isArray(original) ? original.map(faded) : faded(original);
              st.fade.push({ o, original, translucent, castShadow: o.castShadow });
            });
          }
          if (st.fade) {
            for (const f of st.fade) {
              f.o.material = alpha < 1 ? f.translucent : f.original;
              f.o.castShadow = alpha < 1 ? false : f.castShadow;
              const mats = Array.isArray(f.translucent) ? f.translucent : [f.translucent];
              for (const m of mats) m.opacity = m.userData.etDriftOpacity * alpha;
            }
          }
        }
        // SHUTTLE ETDRIFT END fade
        const puffOn = dtEt >= 0 && dtEt < 4.0;
        st.rcs.visible = puffOn;
        if (puffOn) {
          const U = st.U;
          const u = dtEt / 4.0;
          st.mat.opacity = Math.min(1, 0.6 + dtEt * 2) * (u < 0.65 ? 1 : (1 - u) / 0.35);
          for (const sp of st.rcs.children) {
            const q = sp.userData.puff;
            const reach = 0.6 + (0.8 + 0.85 * q.k) * (0.45 + u);
            sp.position.set(q.side * (0.7 + reach * 0.75) * U, st.hullY + q.along * U, (2.7 + reach) * U);
            const size = (2.0 + 0.7 * q.k + 3.5 * u) * U;
            sp.scale.set(size, size, 1);
          }
        }
        if (et && t >= et.meco_t && F.upper && t > F.upper.t1) {
          rig.upper.plume.update(0, 0, wall);
        }
      }
    }
    // BH-86/BH-106: place the Max Q vapor cone AFTER the pad recession lift, using the live hull pose.
// SHUTTLE ETSEP END separate
    // Copying the vehicle group quaternion (not a stale attitude cache) keeps the collar on the skin
    // through pad lift, pitch-over, and camera cuts, with no leftover world-space beams.
    if (rig.vaporCone.mesh.visible && activeGroup.visible) {
      const hullNose = activeGroup.quaternion;
      _vaporNose.set(0, 1, 0).applyQuaternion(hullNose).normalize();
      rig.vaporCone.mesh.quaternion.copy(activeGroup.quaternion);
      rig.vaporCone.mesh.position.copy(activeGroup.position).addScaledVector(_vaporNose, activeH * 0.60);
    } else {
      rig.vaporCone.mesh.visible = false;
    }
    const setGroundFade = rig.padMesh && rig.padMesh.userData ? rig.padMesh.userData.setGroundFade : null;
    const padGround = rig.padMesh && rig.padMesh.userData ? rig.padMesh.userData.ground : null;
    if (setGroundFade) {
      const gs = this.camMode === 'pad' ? 1 : 1 - smooth(0.8, 3.6, altKm);
      setGroundFade(gs);
    } else if (padGround) {
      const gs = this.camMode === 'pad' ? 1 : 1 - smooth(0.8, 3.6, altKm);
      padGround.visible = gs > 0.01;
      padGround.scale.setScalar(Math.max(0.01, gs));
    }
// R8FIX BEGIN y01-no-marine-no-splash ICAgIHJpZy5wYWRTdGVhbS51cGRhdGUodCwgZmlyc3RUaHJ1c3QudGhydXN0LCBkYXlFbnZGYWN0b3IpOwogICAgLy8gQkgtOTQ6IGZsYXQgaGF6eSBtYXJpbmUgYmFja2Ryb3AgZm9yIHRoZSBTdXBlciBIZWF2eSBsYW5kaW5nIGFuZCBzcGxhc2hkb3duIGNsb3NlLXVwcyAoU3RhcnNoaXAgZmFtaWx5IG9ubHkpCiAgICB7CiAgICAgIGNvbnN0IHdhbnRNYXJpbmUgPSAhISh0aGlzLmNhbU1vZGUgPT09ICdjaGFzZScgJiYgRi5mYW1pbHkgPT09ICdzdGFyc2hpcCcgJiYgc2VwYXJhdGVkICYmIHR2Rmlyc3QgJiYgdHZGaXJzdC52YWxpZCAmJiBpc0Zpbml0ZShGLnN0YWdpbmdUKSAmJiB0ID4gRi5zdGFnaW5nVCArIDE4MCAmJiBhbHRGSGVsZCA8IDEyKTsKICAgICAgdGhpcy5fbWFyaW5lV2FudCA9IHdhbnRNYXJpbmUgPyB7IHVwOiByaWcuZmlyc3QuZ3JvdXAucG9zaXRpb24uY2xvbmUoKS5ub3JtYWxpemUoKSwgdCB9IDogbnVsbDsKICAgIH0KICAgIGlmIChyaWcuc3BsYXNoQ2xvdWQpIHsKICAgICAgY29uc3QgaXNUb3dlckNhdGNoID0gISF0aGlzLl9jYXRjaElsbHVzOwogICAgICBjb25zdCBpc1NwbGFzaCA9ICEhKHNlcGFyYXRlZCAmJiAhaXNUb3dlckNhdGNoICYmIHR2Rmlyc3QgJiYgdHZGaXJzdC52YWxpZCAmJiBhbHRGSGVsZCA8PSAwLjA4ICYmIGlzRmluaXRlKEYuc3RhZ2luZ1QpICYmIHQgPiBGLnN0YWdpbmdUICsgMTgwKTsK
    rig.padSteam.update(t, this._inBoosterCatchScene ? 0 : firstThrust.thrust, dayEnvFactor);
    // BH-94: flat hazy marine backdrop for ocean splashdowns only (never for tower-catch flights)
    {
      const _isTowerCatchFlight = !!(this._catchIllus || this._boosterCatchFlight);
      const wantMarine = !!(!_isTowerCatchFlight && this.camMode === 'chase' && F.family === 'starship' && separated && tvFirst && tvFirst.valid && isFinite(F.stagingT) && t > F.stagingT + 180 && altFHeld < 12);
      this._marineWant = wantMarine ? { up: rig.first.group.position.clone().normalize(), t } : null;
    }
    if (rig.splashCloud) {
      const isTowerCatch = !!(this._catchIllus || this._boosterCatchFlight);
      const isSplash = !!(separated && !isTowerCatch && tvFirst && tvFirst.valid && altFHeld <= 0.08 && isFinite(F.stagingT) && t > F.stagingT + 180);
// R8FIX END y01-no-marine-no-splash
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
    }

    // Real-time directional pad shadows during low-altitude PAD & CHASE views (< 5 km)
    if (this.simSunLight) {
      const wantShadow = (this.camMode === 'pad' || this.camMode === 'chase') && altKm < 5.0 && rig.padGroup.visible;
      this.simSunLight.castShadow = wantShadow;
      if (wantShadow) {
        const span = rig.dim.totalH * 4.5;
        const focus = (this.camMode === 'pad' || altKm < 0.35) ? rig.padGroup.position : activeGroup.position;
        this.simSunLight.target.position.copy(focus);
        this.simSunLight.target.updateMatrixWorld();
        this.simSunLight.position.copy(focus).addScaledVector(this.uSun.value, rig.dim.totalH * 7.5);
        if (Math.abs(span - this._lastShadowSpan) > 1e-6) {
          this._lastShadowSpan = span;
          const sc = this.simSunLight.shadow.camera;
          sc.left = -span; sc.right = span; sc.top = span; sc.bottom = -span;
          sc.near = rig.dim.totalH * 0.5; sc.far = rig.dim.totalH * 16.0;
          sc.updateProjectionMatrix();
        }
      } else {
        this.simSunLight.position.copy(this.uSun.value).multiplyScalar(12);
        this.simSunLight.target.position.set(0, 0, 0);
        this.simSunLight.target.updateMatrixWorld();
      }
    }

    // Subtle blue Earthshine illuminating the vehicle's shadow side from sunlit Earth below
    if (this.simFillLight) {
      this.simFillLight.position.copy(activeAtt.up).multiplyScalar(-10).addScaledVector(this.uSun.value, 2.5);
      const dayLit = smooth(-0.25, 0.35, activeAtt.up.dot(this.uSun.value));
      const orbFactor = smooth(18, 90, altKm);
      this.simFillLight.color.setHex(orbFactor > 0.35 ? 0x5aa6ff : 0x7eb8ff);
      this.simFillLight.intensity = (0.62 + 0.48 * orbFactor) * (0.12 + 0.88 * dayLit);
    }

    // Keep sim cameras visually clean: hide globe glow sprites & noisy guide lines
    for (const tv of this.tvs) {
      tv.glow.visible = false;
      tv.core.visible = false;
      tv.full.visible = false;
      tv.flown.mesh.visible = false;
      tv.ground.visible = false;
      tv.drop.visible = false;
      tv.trail.mesh.visible = false;
    }

    // BH-81: world-anchored exhaust wake so the climb reads as speed in ONBOARD and CHASE
    if (this.simWake) {
// R8FIX BEGIN y01-no-catch-smoke ICAgICAgY29uc3Qgd2FrZU9uID0gKHRoaXMuY2FtTW9kZSA9PT0gJ29uYm9hcmQnIHx8IHRoaXMuY2FtTW9kZSA9PT0gJ2NoYXNlJykgJiYgYWN0aXZlVHYgJiYgYWN0aXZlVHYudmFsaWQgJiYgcy50ID4gMC41ICYmICEoRiAmJiBGLmNhdGNoTGVnKTsK
      const wakeOn = (this.camMode === 'onboard' || this.camMode === 'chase') && activeTv && activeTv.valid && s.t > 0.5 && !(F && F.catchLeg) && !this._inBoosterCatchScene && !altMissing;
// R8FIX END y01-no-catch-smoke
      if (!wakeOn) {
        this.simWake.hide();
        if (this.simSmoke) this.simSmoke.hide();
      } else {
        const wtv = activeTv;
        const stackKm = (F && F.meta && isNum(F.meta.stack_height_km)) ? F.meta.stack_height_km : (REAL_STACK_H_KM[F.family] || REAL_STACK_H_KM.falcon);
        const visualH = rig.dim.totalH;
        if (!this._wakeFill || this._wakeFill.tv !== wtv) {
          const sp = new THREE.Vector3();
          const fn = (tau, out) => {
            if (!this._posAt(wtv, tau, sp)) return -1;
            liftPos(sp, out);
            const vr = out.length();
            let wakeLift = padLiftFor(vr, visualH, stackKm, this.exag);
            if (['saturn1', 'saturnib', 'saturnv'].includes(F.family) && tau > 0 && tau < F.stagingT) {
              wakeLift = saturnEarlyLift(wakeLift, vr, visualH, stackKm, wtv.v.sample('alt_km', clamp(tau, wtv.v.t0, wtv.v.t1)));
            }
            out.addScaledVector(this.siteDir, wakeLift);
            const a = wtv.v.sample('alt_km', clamp(tau, wtv.v.t0, wtv.v.t1));
            return isNum(a) ? Math.max(0, a) : 0;
          };
          fn.tv = wtv;
          this._wakeFill = fn;
        }
        const thrustK = smooth(0.05, 0.4, activeTp.thrust);
        this.simWake.update(this.camera.position, activeGroup.position, altKm, rig.dim.radius, 0.72 * thrustK, 0.25 + 0.75 * dayEnvFactor, this._wakeFill, t, activeAtt.nose, rig.dim.totalH);
        if (this.simSmoke) this.simSmoke.update(activeGroup.position, altKm, rig.dim.radius, (F.family === 'starship' && altKm > 4.5) ? 0 : activeTp.thrust, 0.30 + 0.70 * dayEnvFactor, this._wakeFill, t, activeAtt.nose, rig.dim.totalH);
      }
    }

    // BH-94: overexposed telephoto nozzle flare at Max Q (webcast shows a white-yellow circular flare on the ship nozzle)
    {
      const fl = this._ensureFlare();
      const flOn = this.camMode === 'chase' && F.family === 'starship' && activeTv && activeTv.valid && t > 52 && t < 104 && activeTp.thrust > 0.2 && this.camera.fov < 22;
      if (!flOn) {
        fl.visible = false;
      } else {
        const amt = smooth(52, 60, t) * (1 - smooth(92, 103, t)) * clamp(activeTp.thrust, 0, 1);
        const nz = activeGroup.position.clone().addScaledVector(activeAtt.nose, -rig.dim.totalH * 0.015);
        const d = this.camera.position.distanceTo(nz);
        fl.visible = amt > 0.02;
        fl.position.copy(nz);
        const pulse = 0.94 + 0.06 * Math.sin(wall * 23.0);
        fl.children[0].scale.setScalar(d * 0.028 * pulse);
        fl.children[0].material.opacity = 0.42 * amt;
        fl.children[1].scale.setScalar(d * 0.013 * pulse);
        fl.children[1].material.opacity = 0.98 * amt;
      }
    }

    // Compute target camera pos, lookAt, up for chase / onboard / pad
    // BH-84: resolve the per-cue shot once; 'follow: booster' aims the shot camera at the booster after separation
    let shotNow = this._shotSpec && (this.camMode === 'chase' || this.camMode === 'onboard' || this.camMode === 'pad') ? resolveShot(this._shotSpec, t - this._shotT0) : null;
    // BH-92: ?tune=1 only. The user drag and zoom edit the shot numbers themselves so the HUD can copy exactly what is on screen.
    this._tnActive = false;
    if (this.tuneOn) {
      if (shotNow && this._tn) {
        const T = this._tn;
        shotNow = Object.assign({}, shotNow);
        if (this.camMode === 'chase') {
          shotNow.az = shotNum(shotNow.az, 30) + T.az; shotNow.el = shotNum(shotNow.el, 10) + T.el;
          shotNow.dist = shotNum(shotNow.dist, 2.9) * T.dist;
        }
        shotNow.sx = shotNum(shotNow.sx, 0) + T.sx; shotNow.sy = shotNum(shotNow.sy, 0) + T.sy;
        if (this.camMode !== 'chase' && T.fov !== null) shotNow.fov = T.fov;
        this._tnActive = true;
      }
      this._tuneState = { t, mode: this.camMode, cueT: this._shotT0 || 0, shot: shotNow, fov: this.camera.fov, hasShot: !!shotNow };
    }
    const folBoost = !!(shotNow && shotNow.follow === 'booster' && separated && rig.first && rig.first.group && (rig.first.group.visible || (rig.splashCloud && rig.splashCloud.group.visible)));
    const camGroup = folBoost ? rig.first.group : activeGroup;
    // the booster pose can differ from its telemetry attitude (CG flip, attitude cues), so a follow shot reads the nose from the group itself
    let camAtt = activeAtt;
    if (folBoost) {
      _folAtt.nose.set(0, 1, 0).applyQuaternion(rig.first.group.quaternion).normalize();
      _folAtt.right.copy(rig.firstAtt.right); _folAtt.up.copy(rig.firstAtt.up); _folAtt.fwdH.copy(rig.firstAtt.fwdH);
      _folAtt.back.crossVectors(_folAtt.right, _folAtt.nose).normalize();
      camAtt = _folAtt;
    }
    if (this.camMode === 'chase' && !folBoost && !isShipCatchLeg) {
      camAtt = this._liftoffChaseAttitude(camAtt, activeTv, s, separated);
    } else {
      this._liftoffChase = null;
    }
    const camH = folBoost ? rig.first.height : activeH;
    const vehCenter = _v.copy(camGroup.position).addScaledVector(camAtt.nose, camH * 0.52);

// R8FIX BEGIN y01-catch-camera ICAgIGlmICh0aGlzLmNhbU1vZGUgPT09ICdjaGFzZScgJiYgaXNTaGlwQ2F0Y2hMZWcpIHsK
    if (this.camMode === 'chase' && (isShipCatchLeg || (this._inBoosterCatchScene && (!useUpper || folBoost)))) {
// R8FIX END y01-catch-camera
      const _peC = new THREE.Vector3().crossVectors(Y_AXIS, this.siteDir).normalize();
      const _pnC = new THREE.Vector3().crossVectors(this.siteDir, _peC).normalize();
      const _pfwC = _pnC.clone().multiplyScalar(Math.cos(this.az)).addScaledVector(_peC, Math.sin(this.az)).normalize();
      const _prC = new THREE.Vector3().crossVectors(_pfwC, this.siteDir).normalize();
      const narrow = (this.camera.aspect || 1.6) < 0.85;
      const Hc = rig.dim.totalH;
      // Midpoint between tower mast (-4.55*R) and Ship 43 (-0.45*R) so both stand side-by-side
      const nearTower = altKm < 1.5;
      const midPt = vehCenter.clone().addScaledVector(_prC, nearTower ? -rig.dim.radius * 2.1 : 0);
      const dC = Hc * (narrow ? 3.6 : 1.75);
      _simCamTgt.copy(midPt)
        .addScaledVector(_pfwC, dC * 0.94)
        .addScaledVector(_prC, dC * 0.28)
        .addScaledVector(this.siteDir, Hc * (narrow ? 0.12 : 0.10));
      if (_simCamTgt.length() < 1.00024) _simCamTgt.setLength(1.00024);
      // Slight vertical offset keeps ship + tower clear of top header and bottom clock
      _simLookTgt.copy(midPt).addScaledVector(this.siteDir, Hc * (narrow ? 0.22 : -0.04));
      _simUpTgt.copy(this.siteDir);
      const catchFov = narrow ? 50 : 44;
      this._shotFov = null;
      if (this.camera.fov !== catchFov) { this.camera.fov = catchFov; this.camera.updateProjectionMatrix(); }
    } else if (this.camMode === 'pad' && isShipCatchLeg) {
      const _peP = new THREE.Vector3().crossVectors(Y_AXIS, this.siteDir).normalize();
      const _pnP = new THREE.Vector3().crossVectors(this.siteDir, _peP).normalize();
      const _pfwP = _pnP.clone().multiplyScalar(Math.cos(this.az)).addScaledVector(_peP, Math.sin(this.az)).normalize();
      const _prP = new THREE.Vector3().crossVectors(_pfwP, this.siteDir).normalize();
      const narrow = (this.camera.aspect || 1.6) < 0.85;
      const Hp = rig.dim.totalH;
      const padPos = this.siteDir.clone().multiplyScalar(1.00009);
      _simCamTgt.copy(padPos)
        .addScaledVector(_pfwP, Hp * (narrow ? 3.3 : 2.15))
        .addScaledVector(_prP, Hp * 0.55)
        .addScaledVector(this.siteDir, Hp * 0.38);
      if (_simCamTgt.length() < 1.00014) _simCamTgt.setLength(1.00014);
      const lookBase = altKm < 1.5
        ? padPos.clone().addScaledVector(this.siteDir, Hp * 0.56).addScaledVector(_prP, -rig.dim.radius * 2.0)
        : vehCenter.clone();
      _simLookTgt.copy(lookBase).addScaledVector(this.siteDir, Hp * (narrow ? 0.2 : 0));
      _simUpTgt.copy(this.siteDir);
      const padFov = narrow ? 52 : 42;
      this._shotFov = null;
      if (Math.abs(this.camera.fov - padFov) > 0.05) { this.camera.fov = padFov; this.camera.updateProjectionMatrix(); }
    } else if (this.camMode === 'chase') {
      const sepFrame = (separated && dtSep >= 0 && dtSep < 42 && rig.first.group.visible)
        ? smooth(0, 1.5, dtSep) * (1 - smooth(28, 42, dtSep))
        : 0;
      const sepDistH = (sepFrame > 0 && rig.first.height > 0)
        ? Math.min(4.5, rig.upper.group.position.distanceTo(rig.first.group.position) / rig.first.height)
        : 0;
      const liftoffBlend = 1 - smooth(0.4, 2.8, altKm);
      const famDistScale = F.family === 'electron' ? 0.78 : 1.0;
      const sideStart = (F.family === 'electron' || F.family === 'newglenn') ? liftoffBlend : 0;
      const d = camH * famDistScale * (2.85 + 0.85 * liftoffBlend + sepFrame * Math.min(3.5, 0.9 + 0.75 * sepDistH));
      const focusCenter = vehCenter.clone();
      if (sepFrame > 0) {
        const bCenter = rig.first.group.position.clone().addScaledVector(rig.firstAtt.nose, rig.first.height * 0.5);
        focusCenter.lerp(bCenter, 0.36 * sepFrame);
      }
      _simCamTgt.copy(focusCenter)
        .addScaledVector(camAtt.nose, -d * (0.62 - 0.26 * liftoffBlend - 0.12 * sideStart))
        .addScaledVector(camAtt.up, d * (0.26 + 0.08 * liftoffBlend))
        .addScaledVector(camAtt.right, d * (0.66 + 0.24 * liftoffBlend + 0.18 * sideStart));
      if (_simCamTgt.length() < 1.00028) _simCamTgt.setLength(1.00028);
      _simLookTgt.copy(focusCenter).addScaledVector(camAtt.nose, camH * (0.08 * liftoffBlend - 0.20 * (1 - liftoffBlend)));
      _simUpTgt.copy(camAtt.up);
      let chaseFov = 48;
      const shC = shotNow;
      if (shC) {
        const Dm = camH * shotNum(shC.dist, 2.9), azr = shotNum(shC.az, 30) * Math.PI / 180, elr = shotNum(shC.el, 10) * Math.PI / 180;
        _shotC.copy(vehCenter).addScaledVector(camAtt.nose, camH * shotNum(shC.look, 0));
        if (shC.frame === 'vehicle') {
          _shotD.copy(camAtt.right).multiplyScalar(Math.cos(azr)).addScaledVector(camAtt.back, Math.sin(azr)).multiplyScalar(Math.cos(elr)).addScaledVector(camAtt.nose, -Math.sin(elr));
        } else {
          _shotD.copy(camAtt.fwdH).multiplyScalar(-Math.cos(azr)).addScaledVector(camAtt.right, Math.sin(azr)).multiplyScalar(Math.cos(elr)).addScaledVector(camAtt.up, Math.sin(elr));
        }
        _simCamTgt.copy(_shotC).addScaledVector(_shotD, Dm);
        if (_simCamTgt.length() < 1.00028) _simCamTgt.setLength(1.00028);
        _simLookTgt.copy(_shotC);
        _simUpTgt.copy(camAtt.up);
        chaseFov = shotNum(shC.fov, 48);
        _shotTmp.asp = this.camera.aspect || 1.78;
        applyScreenShift(_simCamTgt, _simLookTgt, _simUpTgt, chaseFov, _shotTmp.asp, shotNum(shC.sx, 0), shotNum(shC.sy, 0), _shotTmp);
        rollUp(_simCamTgt, _simLookTgt, _simUpTgt, shotNum(shC.roll, 0), _shotTmp);
      }
      /* HOME INTRO CAM BEGIN */
      const hi = this._homeIntro;
      if (hi && hi.active) {
        const hiH = (!separated && rig.dim && rig.dim.totalH) ? rig.dim.totalH * 0.72 : camH;
        const Dm = hiH * (isFinite(hi.distH) ? hi.distH : 2.5);
        const azr = (isFinite(hi.azDeg) ? hi.azDeg : 40) * Math.PI / 180;
        const elr = (isFinite(hi.elDeg) ? hi.elDeg : 17) * Math.PI / 180;
        const noseShift = isFinite(hi.lookNose) ? hi.lookNose : (!separated ? 0.30 : 0.0);
        _shotC.copy(vehCenter).addScaledVector(camAtt.nose, camH * noseShift);
        // Three-quarter front camera: ahead (+fwdH) and starboard (+right) so rocket flies right to left
        _shotD.copy(camAtt.fwdH).multiplyScalar(Math.cos(azr))
          .addScaledVector(camAtt.right, Math.sin(azr))
          .multiplyScalar(Math.cos(elr))
          .addScaledVector(camAtt.up, Math.sin(elr))
          .normalize();
        _simCamTgt.copy(_shotC).addScaledVector(_shotD, Dm);
        if (_simCamTgt.length() < 1.00028) _simCamTgt.setLength(1.00028);
        _simLookTgt.copy(_shotC);
        _simUpTgt.copy(camAtt.up);
        chaseFov = isFinite(hi.fov) ? hi.fov : (narrow ? 56 : 44);
        _shotTmp.asp = this.camera.aspect || 1.78;
        applyScreenShift(_simCamTgt, _simLookTgt, _simUpTgt, chaseFov, _shotTmp.asp, hi.sx || 0, hi.sy || 0, _shotTmp);
        if (hi.roll) rollUp(_simCamTgt, _simLookTgt, _simUpTgt, hi.roll, _shotTmp);
        if (hi.snap !== false) this._snap = true;
      }
      /* HOME INTRO CAM END */
      this._shotFov = (hi && hi.active) ? chaseFov : (shC ? chaseFov : null);
      if (this.camera.fov !== chaseFov) { this.camera.fov = chaseFov; this.camera.updateProjectionMatrix(); }
    } else if (this.camMode === 'onboard') {
      const rad = rig.dim.radius;
      const shO = shotNow;
      // BH-100: Anchor Starship onboard camera to Ship 42 (rig.upper) both before and after staging
      // so the physical forward-flap camera mount stays identical across T+42, T+140, T+149, and T+486.
      const shipOb = !!(F.family === 'starship' && rig.upper && rig.upper.group && rig.upper.group.visible && !folBoost);
      const obGroup = shipOb ? rig.upper.group : camGroup;
      const obAtt = shipOb ? rig.upperAtt : camAtt;
      const obH = shipOb ? rig.upper.height : camH;
      _simCamTgt.copy(obGroup.position)
        .addScaledVector(obAtt.nose, obH * shotNum(shO && shO.along, 0.96))
        .addScaledVector(obAtt.right, rad * shotNum(shO && shO.side, 3.1))
        .addScaledVector(obAtt.back, -rad * shotNum(shO && shO.out, 1.05));
      if (_simCamTgt.length() < 1.00018) _simCamTgt.setLength(1.00018);
      _simLookTgt.copy(obGroup.position)
        .addScaledVector(obAtt.nose, obH * shotNum(shO && shO.lookAlong, -0.45))
        .addScaledVector(obAtt.right, rad * shotNum(shO && shO.lookSide, 0.35));
      // Orthogonal to nose -> zero gimbal lock even at 90 deg vertical liftoff
      _simUpTgt.copy(obAtt.back);
      const obFov = shotNum(shO && shO.fov, 58);
      if (shO) {
        _shotTmp.asp = this.camera.aspect || 1.78;
        applyScreenShift(_simCamTgt, _simLookTgt, _simUpTgt, obFov, _shotTmp.asp, shotNum(shO.sx, 0), shotNum(shO.sy, 0), _shotTmp);
        rollUp(_simCamTgt, _simLookTgt, _simUpTgt, shotNum(shO.roll, 0), _shotTmp);
      }
      this._shotFov = shO ? obFov : null;
      if (this.camera.fov !== obFov) { this.camera.fov = obFov; this.camera.updateProjectionMatrix(); }
    } else if (this.camMode === 'pad') {
      _e.crossVectors(Y_AXIS, this.siteDir);
      if (_e.lengthSq() < 1e-8) _e.set(0, 0, -1);
      _e.normalize();
      _n.crossVectors(this.siteDir, _e).normalize();
      _fw.copy(_n).multiplyScalar(Math.cos(this.az)).addScaledVector(_e, Math.sin(this.az)).normalize();
      _r.crossVectors(_fw, this.siteDir).normalize();

      // Ground-level spectator / press-site vantage on the land side (opposite
      // downrange), offset to one side, looking slightly upward across the coastal
      // ground and launchpad toward the rocket. Ocean sits on the downrange horizon.
      const padH = rig.dim.totalH;
      const shP = shotNow;
      _simCamTgt.copy(this.siteDir).multiplyScalar(1.00009)
        .addScaledVector(this.siteDir, padH * shotNum(shP && shP.height, 0.30))
        .addScaledVector(_fw, -padH * shotNum(shP && shP.dist, 2.9))
        .addScaledVector(_r, padH * shotNum(shP && shP.side, 1.45));
      if (_simCamTgt.length() < 1.00012) _simCamTgt.setLength(1.00012);
      _simLookTgt.copy(vehCenter).addScaledVector(camAtt.nose, -camH * shotNum(shP && shP.lookAlong, 0.18) * (shP && shP.lookAlong !== undefined ? -1 : 1));
      _simUpTgt.copy(this.siteDir);

      // Smooth damped telephoto ground-tracker lens as rocket climbs downrange
      const dist = _simCamTgt.distanceTo(vehCenter);
      const minFov = this.padTelephoto ? 3.8 : 22.0;
      let wantFov = this.padTelephoto
        ? clamp(48 - smooth(0.0022, 0.032, dist) * (48 - minFov), minFov, 48)
        : clamp(50 - smooth(0.004, 0.045, dist) * (50 - minFov), minFov, 50);
      if (shP && shP.fov !== undefined) wantFov = shotNum(shP.fov, wantFov);
      if (shP) {
        _shotTmp.asp = this.camera.aspect || 1.78;
        applyScreenShift(_simCamTgt, _simLookTgt, _simUpTgt, wantFov, _shotTmp.asp, shotNum(shP.sx, 0), shotNum(shP.sy, 0), _shotTmp);
        rollUp(_simCamTgt, _simLookTgt, _simUpTgt, shotNum(shP.roll, 0), _shotTmp);
      }
      this._shotFov = shP && shP.fov !== undefined ? wantFov : null;
      if (this._snap || !isFinite(this._padFov)) {
        this._padFov = wantFov;
      } else {
        const fk = 1 - Math.exp(-dt * 4.0);
        this._padFov += (wantFov - this._padFov) * fk;
      }
      if (Math.abs(this.camera.fov - this._padFov) > 0.05) {
        this.camera.fov = this._padFov;
        this.camera.updateProjectionMatrix();
      }
    }

    // Guard against any NaN
    if (!isFinite(_simCamTgt.x) || !isFinite(_simLookTgt.x) || !isFinite(_simUpTgt.x)) return;

    const cam = this.camera;
    if (this._snap || this.camMode === 'onboard') {
      this.simCamPos.copy(_simCamTgt);
      this.simCamLook.copy(_simLookTgt);
      this.simCamUp.copy(_simUpTgt).normalize();
      this._snap = false;
    } else {
      const k = 1 - Math.exp(-dt * 6.5);
      this.simCamPos.lerp(_simCamTgt, k);
      this.simCamLook.lerp(_simLookTgt, k);
      this.simCamUp.lerp(_simUpTgt, k);
      if (this.simCamUp.lengthSq() < 1e-8) this.simCamUp.copy(_simUpTgt);
      this.simCamUp.normalize();
    }
    if (this.simCamPos.length() < 1.00018) this.simCamPos.setLength(1.00018);
    const inVR = this.renderer.xr && this.renderer.xr.isPresenting;
    if (inVR) {
      // Zero camera shake & horizon-stabilized orientation in VR comfort rig
      this.vr.updateRig(this.simCamPos, this.simCamLook, activeAtt.up, this.simInfo, F.name || F.title, wall);
    } else {
      cam.position.copy(this.simCamPos);
      // Gentle, damped procedural camera micro-vibration in Chase & Onboard proportional to thrust + Max-Q
      // BH-66: the shake is engine and airflow buffeting, so it fades out with air density (gone by 75 km, where
      // there is no airflow and the old thrust term made the whole Earth sway behind a steady vehicle), and the
      // look target moves with the camera (a rigid mount shift) so the background never swings.
      _shakeLook.copy(this.simCamLook);
      const rigidOnboard = this.camMode === 'onboard';
      const shakeScale = shotNum(shotNow && shotNow.shake, rigidOnboard ? 0 : 0.35);
      if (s.playing && shakeScale > 0 && (this.camMode === 'chase' || this.camMode === 'onboard')) {
        const airFade = 1 - smooth(30, 75, altKm);
        const qShake = isNum(qKpa) ? smooth(14, 36, qKpa) * 0.65 : 0;
        const amp = (activeTp.thrust * 0.55 * airFade + qShake) * activeH * 0.0065 * shakeScale;
        if (amp > 1e-8) {
          const sx = (Math.sin(wall * 37.3) + 0.5 * Math.sin(wall * 83.1)) * amp;
          const sy = (Math.cos(wall * 43.7) + 0.5 * Math.sin(wall * 71.9)) * amp;
          cam.position.addScaledVector(activeAtt.right, sx).addScaledVector(activeAtt.up, sy);
          _shakeLook.addScaledVector(activeAtt.right, sx).addScaledVector(activeAtt.up, sy);
        }
      }
      cam.up.copy(this.simCamUp);
      cam.lookAt(_shakeLook);
      if (!this._tnActive) this._applyUserDrag(cam, activeAtt);
    }

    // BH-84: per-cue colour grade (webcast look): CSS filter on the canvas plus sky clarity/gain uniforms
    {
      const gs = shotNow ? 'contrast(' + shotNum(shotNow.gC, 1).toFixed(3) + ') saturate(' + shotNum(shotNow.gS, 1).toFixed(3) + ') brightness(' + shotNum(shotNow.gB, 1).toFixed(3) + ')' : '';
      const gstr = shotNow && (shotNow.gC !== undefined || shotNow.gS !== undefined || shotNow.gB !== undefined) ? gs : '';
      if (gstr !== this._gradeStr) { this._gradeStr = gstr; if (this.renderer && this.renderer.domElement) this.renderer.domElement.style.filter = gstr; }
      this._skyGain = shotNow ? shotNum(shotNow.skyGain, 1) : 1;
      if (this.skyDomeMat && this.skyDomeMat.uniforms) {
        this.skyDomeMat.uniforms.uSkyGain.value = this._skyGain;
        this.skyDomeMat.uniforms.uSkyDeep.value = shotNow ? shotNum(shotNow.skyDeep, 0) : 0;
        this.skyDomeMat.uniforms.uSkyTint.value.set(shotNow ? shotNum(shotNow.tR, 1) : 1, shotNow ? shotNum(shotNow.tG, 1) : 1, shotNow ? shotNum(shotNow.tB, 1) : 1);
      }
      PLUME_GRADE.tint.value.set(shotNow ? shotNum(shotNow.pR, 1) : 1, shotNow ? shotNum(shotNow.pG, 1) : 1, shotNow ? shotNum(shotNow.pB, 1) : 1);
      this._skyTint = shotNow && (shotNow.tR !== undefined || shotNow.tG !== undefined || shotNow.tB !== undefined) ? [shotNum(shotNow.tR, 1), shotNum(shotNow.tG, 1), shotNum(shotNow.tB, 1)] : null;
    }
    // Sky-to-space atmosphere transition
    // BH-84: a shot that follows the booster after separation takes its sky altitude from the booster, not the ship
    const bSkyAlt = folBoost && tvFirst && tvFirst.valid ? tvFirst.v.sample('alt_km', t) : NaN;
    const camAltKm = this.camMode === 'pad' ? 0.15 : Math.max(0, isNum(bSkyAlt) ? bSkyAlt : altKm);
    if (this.skyDome) {
      this.skyDome.visible = true;
      this.skyDome.position.copy(cam.position);
      this.uSkyUp.value.copy(cam.position).normalize();
      this.uSkyAlt.value = camAltKm;
    }
    // Clear color: true night launches stay dark space-indigo at ground level;
    // daytime launches fade from sky blue -> twilight indigo -> space black with altitude.
    const sunElevNow = (this._lastSky && this._lastSky.sun && isNum(this._lastSky.sun.elevationDeg)) ? this._lastSky.sun.elevationDeg : 45;
    const dayClearFactor = smooth(-10, 8, sunElevNow);
    if (camAltKm < 35) {
      _skyCol.copy(_dayCol).lerp(_twilightCol, smooth(0, 35, camAltKm));
    } else {
      _skyCol.copy(_twilightCol).lerp(_spaceCol, smooth(35, 90, camAltKm));
    }
    _skyCol.lerp(_spaceCol, 1 - dayClearFactor);
    if (this._skyGain !== undefined && this._skyGain !== 1) _skyCol.multiplyScalar(this._skyGain);
    if (this._skyTint) { _skyCol.r *= this._skyTint[0]; _skyCol.g *= this._skyTint[1]; _skyCol.b *= this._skyTint[2]; }
    this.renderer.setClearColor(_skyCol, 1);
    // BH-94: brighter sunlit blue Earth limb for the orbital ONBOARD camera (T+405 to T+555 and the T+149 staging view)
    ORBITAL_EXPOSURE.value = this.camMode === 'onboard' ? smooth(80, 130, camAltKm) : 0;

    // Stars & planets shine crisply at night or above the bright atmosphere; washed out in daytime blue sky
    const starVis = Math.max(smooth(35, 72, camAltKm), 1 - smooth(-12, 2, sunElevNow));
    const planetVis = Math.max(smooth(22, 60, camAltKm), 1 - smooth(-6, 6, sunElevNow));
    const moonVis = Math.max(0.28, Math.max(smooth(12, 42, camAltKm), 1 - smooth(-4, 14, sunElevNow)));
    if (this.starsMat && this.starsMat.uniforms) {
      this.starsMat.uniforms.uOpacity.value = 0.90 * starVis;
    }
    this._updateSkyVisibilityExtras(starVis);
    if (this.planetsMat && this.planetsMat.uniforms) {
      this.planetsMat.uniforms.uOpacity.value = 0.95 * planetVis;
    }
    if (this._moonMat && this._moonMat.uniforms) {
      this._moonMat.uniforms.uOpacity.value = moonVis;
    }
    if (this._moonMesh && this._moonDir) {
      this._moonMesh.position.copy(cam.position).addScaledVector(this._moonDir, 60);
    }
  }

  update(s) {
    if (!this.F) return;
    this._lastState = s;
    const t = s.t, dt = s.dt, wall = s.wall, cam = this.camera;
    if (Math.abs(t - (this._lastSkyT == null ? -1e9 : this._lastSkyT)) >= 1.0) {
      try { this._applyExactSky(this.F, t); } catch (_) {}
    }

    // view shift (keeps the subject clear of the charts panel and the deck)
    if (!this._shiftInit) { this.shift.copy(this.shiftTarget); this._shiftInit = true; }
    else this.shift.lerp(this.shiftTarget, 1 - Math.exp(-dt * 4));
    if (Math.round(this.shift.x) !== this._sx || Math.round(this.shift.y) !== this._sy) this._applyShift();

    // vehicles
    let active = null;
    for (const tv of this.tvs) {
      const v = tv.v;
      const shown = v.role === 'first' ? true : (t >= v.showFrom - 1e-6);
      tv.valid = shown && this._posAt(tv, t, tv.pos);
      if (s.active && s.active === v) active = tv;

      let cnt = 0;
      if (shown) {
        const f = v.fidx(t);
        const iEnd = f < 0 ? (t > v.t1 ? tv.segs : 0) : Math.min(tv.segs, Math.floor(f));
        cnt = Math.max(0, iEnd - tv.i0);
      }
      tv.flown.geo.setDrawRange(tv.i0 * 6, cnt * 6);

      tv.trail.mesh.visible = tv.valid;
      tv.drop.visible = tv.valid;
      tv.glow.visible = tv.valid;
      tv.core.visible = tv.valid;
      if (tv.valid) {
        this._updateTrail(tv, t);
        const dp = tv.drop.geometry.attributes.position.array;
        const rl = Math.max(1e-6, tv.pos.length()), g = R_GROUND / rl;
        dp[0] = tv.pos.x; dp[1] = tv.pos.y; dp[2] = tv.pos.z;
        dp[3] = tv.pos.x * g; dp[4] = tv.pos.y * g; dp[5] = tv.pos.z * g;
        tv.drop.geometry.attributes.position.needsUpdate = true;
        tv.glow.position.copy(tv.pos);
        tv.core.position.copy(tv.pos);
      }
    }
    if (!active) active = this.tvs.find((tv) => tv.valid) || null;
    for (const tv of this.tvs) {
      if (!tv.valid) continue;
      const isA = tv === active;
      const pulse = 1 + 0.08 * Math.sin(wall * 5.0 + (isA ? 0 : 1.7));
      tv.glow.scale.setScalar((isA ? 0.036 : 0.026) * pulse);
      tv.core.scale.setScalar(isA ? 0.013 : 0.010);
      tv.glow.material.opacity = isA ? 0.58 : 0.44;
    }

    // sim rig + camera
    this._updateSim(s, active);
    if (this._globeLike()) {
      for (const tv of this.tvs) {
        tv.full.visible = true;
        tv.flown.mesh.visible = true;
        tv.ground.visible = true;
      }
      if (this.skyDome) {
        this.skyDome.visible = true;
        this.skyDome.position.copy(cam.position);
        this.uSkyUp.value.copy(cam.position).normalize();
        this.uSkyAlt.value = 220;
      }
      if (this.starsMat && this.starsMat.uniforms) this.starsMat.uniforms.uOpacity.value = 0.88;
      this._updateSkyVisibilityExtras(1.0);
      this.renderer.setClearColor(0x03050a, 1);
      if (this.camMode === 'free') {
        if (active && active.valid) this.lastP.copy(active.pos);
        this._updateRoam(dt);
      } else if (this.mode === 'cine') {
        this._cine(s, active);
        if (this.camMode === 'globe' && this._globeShift && this._globeShift.lengthSq() > 0) {
          cam.position.add(this._globeShift);
          const gl = cam.position.length();
          if (!Number.isFinite(gl)) this._globeShift.set(0, 0, 0);
          else if (gl < 1.003) cam.position.setLength(1.003);
          if (gl > 50) cam.position.setLength(50);
        }
      } else {
        if (active && active.valid) this.lastP.copy(active.pos);
        this.controls.update();
        if (cam.position.length() < 1.003) cam.position.setLength(1.003);
      }
    }
    this._applyLookAndZoom();
    // v10.1 depth precision: in GLOBE and FREE scale the near plane with altitude above the surface so the
    // 24-bit depth buffer keeps enough precision to stop Earth, cloud and overlay z-fighting when zoomed out.
    if (this._globeLike()) {
      const camAlt = Math.max(0.0002, cam.position.length() - 1);
      const minNear = this.camMode === 'free' ? 0.00012 : 0.0008;
      const wantNear = clamp(camAlt * 0.05, minNear, 4.0);
      const wantFar = Math.max(200, cam.position.length() + 140);
      if (Math.abs(cam.near - wantNear) > wantNear * 0.02 || Math.abs(cam.far - wantFar) > 1) {
        cam.near = wantNear;
        cam.far = wantFar;
        cam.updateProjectionMatrix();
      }
    }
    cam.updateMatrixWorld();

    // Update Earth camera uniform for specular sunglint, animate cloud layer, hide vector overlays in close-up sim views
    if (this.earthMat && this.earthMat.uniforms && this.earthMat.uniforms.uCamPos) {
      this.earthMat.uniforms.uCamPos.value.copy(cam.position);
    }
    if (this.coast) this.coast.visible = (this.camMode === 'globe');
    const isGlobe = this._globeLike();
    // BH-91: in sim cameras (CHASE, ONBOARD, PAD) the Earth cloud shell and its surface shadows only exist once the
    // vehicle's real telemetry altitude is above the low cloud deck (3 to 6 km). Zooming out the chase camera at
    // 1 km used to lift the camera into the shell's fade band and smear a streaked white sheet over the ground.
// SHUTTLE ETSEP BEGIN hold-clouds ICAgIGNvbnN0IHNpbUNsb3VkRmFkZSA9ICghaXNHbG9iZSAmJiB0aGlzLnNpbUluZm8pID8gc21vb3RoKDMuMCwgNi4wLCB0aGlzLnNpbUluZm8uYWx0S20gfHwgMCkgOiAxOwo=
    const simCloudFade = (!isGlobe && this.simInfo) ? smooth(3.0, 6.0, (this.simInfo.shuttleHeldAltKm ?? this.simInfo.altKm) || 0) : 1;
// SHUTTLE ETSEP END hold-clouds
    if (this.cloudMat && this.cloudMat.uniforms) {
      this.cloudMat.uniforms.uTime.value = wall * 0.08;
      if (this.cloudMat.uniforms.uSimFade) this.cloudMat.uniforms.uSimFade.value = simCloudFade;
    }
    if (this.earthMat && this.earthMat.uniforms && this.earthMat.uniforms.uCloudFade) this.earthMat.uniforms.uCloudFade.value = simCloudFade;
    // BH-66: above ~35 km the CHASE and ONBOARD views have no near reference, so the real coastlines and the
    // 10 degree lat/lon graticule fade in (full by ~80 km). They are fixed to the Earth, so their drift under the
    // vehicle is the true ground motion, and they sit at Earth scale so they never jitter against the surface.
// SHUTTLE ETSEP BEGIN hold-graticule ICAgIGNvbnN0IHNpbUFsdFJlZiA9ICghaXNHbG9iZSAmJiAodGhpcy5jYW1Nb2RlID09PSAnY2hhc2UnIHx8IHRoaXMuY2FtTW9kZSA9PT0gJ29uYm9hcmQnKSAmJiB0aGlzLnNpbUluZm8pCiAgICAgID8gc21vb3RoKDM1LCA4MCwgdGhpcy5zaW1JbmZvLmFsdEttIHx8IDApIDogMDsK
    const simAltRef = (!isGlobe && (this.camMode === 'chase' || this.camMode === 'onboard') && this.simInfo)
      ? smooth(35, 80, (this.simInfo.shuttleHeldAltKm ?? this.simInfo.altKm) || 0) : 0;
// SHUTTLE ETSEP END hold-graticule
    if (this.graticuleLines) {
      this.graticuleLines.visible = isGlobe || simAltRef > 0.01;
      this.graticuleLines.material.opacity = isGlobe ? 0.09 : 0.16 * simAltRef;
    }
    if (this.coastLines) {
      this.coastLines.visible = (isGlobe || simAltRef > 0.01) && !this._marineWant;
      this.coastLines.material.opacity = isGlobe ? 0.16 : 0.42 * simAltRef;
    }

    // atmosphere: dim the limb shell slightly when camera is right on the pad
    this.uAtmo.value = 0.35 + 0.65 * smooth(0.008, 0.18, cam.position.length() - 1);

    // Dynamic ACES exposure compression & subtle flame-trench heat shimmer near liftoff
    const simInfo = this.simInfo;
    const liftoffGlow = (!isGlobe && simInfo && simInfo.altKm < 1.2)
      ? (1 - smooth(0.15, 1.2, simInfo.altKm)) * clamp(simInfo.thrust || 0, 0, 1)
      : 0;
    this.renderer.toneMappingExposure = 1.08 - 0.16 * liftoffGlow;
    if (this._bloom && this._bloom.composite && this._bloom.composite.uniforms) {
      const cu = this._bloom.composite.uniforms;
      if (cu.uShimmer) cu.uShimmer.value = liftoffGlow * (this.camMode === 'pad' ? 1.0 : 0.65);
      if (cu.uTime) cu.uTime.value = wall;
    }

    // launch site
    const cd = cam.position.distanceTo(this.sitePos);
    const base = clamp(cd * 0.035, 0.0012, 0.06);
    const ph1 = (wall * 0.45) % 1, ph2 = (wall * 0.45 + 0.5) % 1;
    this.ring1.scale.setScalar(base * (0.25 + ph1));
    this.ring1.material.opacity = 0.75 * (1 - ph1) * (1 - ph1);
    this.ring2.scale.setScalar(base * (0.25 + ph2));
    this.ring2.material.opacity = 0.75 * (1 - ph2) * (1 - ph2);
    const showSite = this._globeLike();
    this.ring1.visible = showSite;
    this.ring2.visible = showSite;
    this.siteDot.visible = showSite && !occluded(cam.position, this.sitePos);
    if (this.trackGroup) this.trackGroup.visible = this.trackVisible && showSite; if (this.overlayGroup) this.overlayGroup.visible = this.trackGroup ? this.trackGroup.visible : false;

    // event markers and labels (only in Globe engineering mode; sim modes use toasts + Sim HUD)
    const win = Math.max(5, (s.playing ? s.speed : 1) * 1.6);
    const w = this.w, h = this.h;
    const hideLabels = !this._globeLike();
    for (const em of this.ems) {
      if (!em.ok || hideLabels) { em.sprite.visible = false; if (em.on) { em.on = false; em.el.classList.remove('on'); } continue; }
      const past = t >= em.ev.t;
      const hid = occluded(cam.position, em.pos);
      const near = Math.abs(t - em.ev.t) <= win;
      em.sprite.visible = !hid;
      em.sprite.material.opacity = past ? (near ? 1 : 0.8) : 0.3;
      _v.copy(em.pos).project(cam);
      const inView = _v.z > -1 && _v.z < 1 && Math.abs(_v.x) < 1.1 && Math.abs(_v.y) < 1.1;
      const on = near && !hid && inView && !em.ev.quiet;
      if (on || em.on) {
        const x = (_v.x * 0.5 + 0.5) * w, y = (-_v.y * 0.5 + 0.5) * h;
        if (isFinite(x) && isFinite(y)) em.el.style.transform = 'translate(' + x.toFixed(1) + 'px,' + y.toFixed(1) + 'px)';
      }
      if (on !== em.on) { em.on = on; em.el.classList.toggle('on', on); }
    }

    this._applySceneLayers();
    this._updateMarine(cam);

    const inVR = this.renderer.xr && this.renderer.xr.isPresenting;
    if (inVR || !this._bloom) {
      this.renderer.render(this.scene, cam);
    } else {
      this._renderWithBloom(cam);
    }
  }
}
