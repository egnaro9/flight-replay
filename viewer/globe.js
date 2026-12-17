// flightreplay viewer - three.js globe scene, trajectories and cinematic camera.
import * as THREE from 'three';
import { OrbitControls } from 'three/addons/OrbitControls.js';
import { modelMask, bridgeGaps } from './track.js';

const R_KM = 6371;
const DEG = Math.PI / 180;
const TRAIL_N = 30;          // trail length in mission seconds
const SMOOTH_HALF = 4;       // render-only altitude smoothing: centred 9 s window, applied twice
const MODEL_DIM = 0.45;      // relative opacity of modelled spans (altitude or ground track, or altitude not read)
const R_COAST = 1.0008, R_GROUND = 1.0016;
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
    this.F = null;
    this.tvs = [];
    this.ems = [];
    this.w = 1; this.h = 1;

    const renderer = new THREE.WebGLRenderer({ antialias: true, powerPreference: 'high-performance' });
    renderer.setClearColor(0x04060b, 1);
    this.renderer = renderer;
    container.appendChild(renderer.domElement);

    this.scene = new THREE.Scene();
    this.camera = new THREE.PerspectiveCamera(40, 1, 0.001, 200);
    this.camera.position.set(0, 0, 3);

    this.shared = { res: { value: new THREE.Vector2(1, 1) }, pr: { value: 1 } };
    this.texGlow = glowTexture();
    this.texDiamond = diamondTexture();

    this._makeStars();
    this._makeEarth();
    this._makeGraticule();
    this._makeSite();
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
    controls.maxDistance = 30;
    controls.addEventListener('start', () => { if (this.mode === 'cine') this._enterFree(); });
    this.controls = controls;

    this.resize();
  }

  // ------------------------------------------------------------ static scene

  _makeStars() {
    const rnd = mulberry32(20240613), N = 3600;
    const pos = new Float32Array(N * 3), col = new Float32Array(N * 3);
    for (let i = 0; i < N; i++) {
      const u = rnd() * 2 - 1, th = rnd() * Math.PI * 2, s = Math.sqrt(1 - u * u);
      pos[3 * i] = 60 * s * Math.cos(th); pos[3 * i + 1] = 60 * u; pos[3 * i + 2] = 60 * s * Math.sin(th);
      const b = 0.18 + 0.82 * Math.pow(rnd(), 3), tint = rnd();
      col[3 * i] = b * (0.82 + 0.18 * tint); col[3 * i + 1] = b * 0.9; col[3 * i + 2] = b * (1.0 - 0.15 * tint);
    }
    const geo = new THREE.BufferGeometry();
    geo.setAttribute('position', new THREE.BufferAttribute(pos, 3));
    geo.setAttribute('color', new THREE.BufferAttribute(col, 3));
    const pts = new THREE.Points(geo, new THREE.PointsMaterial({ size: 1.5, sizeAttenuation: false, vertexColors: true, transparent: true, opacity: 0.9, depthWrite: false }));
    pts.frustumCulled = false;
    this.scene.add(pts);
  }

  _makeEarth() {
    this.uSun = { value: new THREE.Vector3(1, 0.3, 0.2).normalize() };
    this.uAtmo = { value: 1 };
    const earth = new THREE.Mesh(
      new THREE.SphereGeometry(1, 128, 96),
      new THREE.ShaderMaterial({
        uniforms: { uSun: this.uSun },
        vertexShader: `
          varying vec3 vN; varying vec3 vV; varying vec3 vW;
          void main() {
            vec4 mv = modelViewMatrix * vec4(position, 1.0);
            vN = normalize(normalMatrix * normal);
            vV = normalize(-mv.xyz);
            vW = normalize(position);
            gl_Position = projectionMatrix * mv;
          }`,
        fragmentShader: `
          uniform vec3 uSun;
          varying vec3 vN; varying vec3 vV; varying vec3 vW;
          void main() {
            float f = pow(1.0 - max(dot(normalize(vN), normalize(vV)), 0.0), 3.0);
            float d = dot(normalize(vW), uSun) * 0.5 + 0.5;
            vec3 base = mix(vec3(0.012, 0.020, 0.043), vec3(0.030, 0.062, 0.125), d * d);
            vec3 col = base + vec3(0.13, 0.36, 0.70) * f * 0.5;
            gl_FragColor = vec4(col, 1.0);
          }`,
      }),
    );
    this.scene.add(earth);

    // Atmosphere: additive back-side shell, brightest at the limb. uK is lowered
    // when the camera is close to the surface so the shell does not fill the frame.
    const atmo = new THREE.Mesh(
      new THREE.SphereGeometry(1.07, 96, 64),
      new THREE.ShaderMaterial({
        uniforms: { uK: this.uAtmo },
        vertexShader: `
          varying vec3 vN; varying vec3 vV;
          void main() {
            vec4 mv = modelViewMatrix * vec4(position, 1.0);
            vN = normalize(normalMatrix * normal);
            vV = normalize(-mv.xyz);
            gl_Position = projectionMatrix * mv;
          }`,
        fragmentShader: `
          uniform float uK;
          varying vec3 vN; varying vec3 vV;
          void main() {
            float d = -dot(normalize(vN), normalize(vV));
            float i = smoothstep(0.0, 0.36, d) * (1.0 - smoothstep(0.36, 0.8, d));
            i = pow(i, 2.0);
            gl_FragColor = vec4(vec3(0.22, 0.52, 1.0) * i * 0.85 * uK, 1.0);
          }`,
        side: THREE.BackSide, blending: THREE.AdditiveBlending, transparent: true, depthWrite: false,
      }),
    );
    this.scene.add(atmo);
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
    const lines = new THREE.LineSegments(geo, new THREE.LineBasicMaterial({ color: 0x4d76b8, transparent: true, opacity: 0.13, depthWrite: false }));
    this.scene.add(lines);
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
    this.coast = new THREE.LineSegments(geo, new THREE.LineBasicMaterial({ color: 0x86c4e2, transparent: true, opacity: 0.5, depthWrite: false }));
    this.scene.add(this.coast);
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

  // ------------------------------------------------------------ flight data

  _clearFlight() {
    const g = this.flightGroup;
    for (let i = g.children.length - 1; i >= 0; i--) {
      const o = g.children[i];
      g.remove(o);
      if (o.geometry && !o.isSprite) o.geometry.dispose();
      if (o.material) o.material.dispose();
    }
    for (const em of this.ems) em.el.remove();
    this.tvs = []; this.ems = [];
  }

  setFlight(F) {
    this._clearFlight();
    this.F = F;
    llToVec(F.site.lat, F.site.lon, this.siteDir);
    this.az = (isNum(F.azimuth) ? F.azimuth : 90) * DEG;
    this.sitePos.copy(this.siteDir).multiplyScalar(1.0014);
    for (const r of [this.ring1, this.ring2]) {
      r.position.copy(this.sitePos);
      r.quaternion.setFromUnitVectors(Z_AXIS, this.siteDir);
      r.visible = true;
    }
    this.siteDot.position.copy(this.sitePos);
    _e.crossVectors(Y_AXIS, this.siteDir);
    if (_e.lengthSq() < 1e-8) _e.set(0, 0, -1);
    _e.normalize();
    this.uSun.value.copy(this.siteDir).multiplyScalar(0.8).addScaledVector(_e, 0.55).addScaledVector(Y_AXIS, 0.2).normalize();
    this.lastP.copy(this.siteDir);

    this.tvs = F.vehicles.map((v) => this._makeTV(v));
    this.upperTv = this.tvs.find((tv) => tv.v === F.upper) || null;
    const seco = F.events.find((e) => e.key === 'seco');
    this.secoT = seco ? seco.t : Infinity;
    this.sPull = 0;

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
    this._rebuild();
    this._snap = true;
  }

  _makeTV(v) {
    const n = v.n, d = v.d;
    const lat = Array.isArray(d.lat) ? d.lat : [], lon = Array.isArray(d.lon) ? d.lon : [];
    const altA = Array.isArray(d.alt_km) ? d.alt_km : [];
    const dirs = new Float32Array(n * 3), arc = new Float32Array(n);

    // Render-only altitude: the overlay reads integer km above 100 km, which
    // shows as a staircase once exaggerated. Smooth per contiguous run; the
    // HUD and charts keep reading the raw values from v.d.
    const raw = new Float32Array(n);
    for (let i = 0; i < n; i++) raw[i] = isNum(altA[i]) ? Math.max(0, altA[i]) : NaN;
    const sm = smoothRuns(smoothRuns(raw, SMOOTH_HALF), SMOOTH_HALF);
    // round 27 (critic 4 M2): straight across an altitude gap, not held; gaps and modelled
    // altitude or ground track are dimmed (track.js, tested in tests/test_c4_fixes.py)
    const alt = bridgeGaps(sm), model = modelMask(d, n);

    let acc = 0, havePrev = false;
    for (let i = 0; i < n; i++) {
      if (isNum(lat[i]) && isNum(lon[i])) {
        llToVec(lat[i], lon[i], _a);
        dirs[3 * i] = _a.x; dirs[3 * i + 1] = _a.y; dirs[3 * i + 2] = _a.z;
        if (havePrev) acc += _b.distanceTo(_a);
        _b.copy(_a); havePrev = true;
      } else {
        dirs[3 * i] = dirs[3 * i + 1] = dirs[3 * i + 2] = NaN;
      }
      arc[i] = acc;
    }
    const segs = Math.max(1, n - 1);
    const colV = hexVec(v.color);
    const lineGeo = (withColor) => {
      const g = new THREE.BufferGeometry();
      g.setAttribute('position', new THREE.BufferAttribute(new Float32Array(segs * 6), 3));
      if (withColor) g.setAttribute('color', new THREE.BufferAttribute(new Float32Array(segs * 6), 3));
      return g;
    };
    const tv = { v, n, segs, dirs, alt, arc, model, P: new Float32Array(n * 3), pos: new THREE.Vector3(), valid: false, col: new THREE.Color(v.color) };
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
        const ok = P[a] === P[a] && P[b] === P[b];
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
  }

  _posAt(tv, t, out) {
    const f = tv.v.fidx(t);
    if (f < 0) return false;
    const n = tv.n, P = tv.P;
    let i = Math.floor(f);
    if (i > n - 1) i = n - 1;
    const j = Math.min(i + 1, n - 1), u = f - i;
    const ax = P[3 * i];
    if (ax !== ax) return false;
    const bx = P[3 * j];
    if (bx !== bx || u <= 0) { out.set(ax, P[3 * i + 1], P[3 * i + 2]); return true; }
    out.set(ax + (bx - ax) * u, P[3 * i + 1] + (P[3 * j + 1] - P[3 * i + 1]) * u, P[3 * i + 2] + (P[3 * j + 2] - P[3 * i + 2]) * u);
    return true;
  }

  // ------------------------------------------------------------ public controls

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
    c.target.copy(this.sTgt);
    if (c._quat && c._quatInverse) {
      // keep the current local "up" as the orbit axis so there is no roll jump
      c._quat.setFromUnitVectors(this.camera.up, Y_AXIS);
      c._quatInverse.copy(c._quat).invert();
    } else {
      this.camera.up.set(0, 1, 0);
    }
    if (this.onMode) this.onMode('free');
  }

  kick() { this.kickV = 1; }
  snapCamera() { this._snap = true; }
  setViewShift(x, y) { this.shiftTarget.set(x || 0, y || 0); }

  resize() {
    const w = Math.max(1, this.container.clientWidth), h = Math.max(1, this.container.clientHeight);
    const pr = Math.min(window.devicePixelRatio || 1, 2);
    this.w = w; this.h = h;
    this.renderer.setPixelRatio(pr);
    this.renderer.setSize(w, h, false);
    this.shared.pr.value = pr;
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
    cam.lookAt(_look);
  }

  update(s) {
    if (!this.F) return;
    const t = s.t, dt = s.dt, wall = s.wall, cam = this.camera;

    // view shift (keeps the subject clear of the charts panel and the deck)
    if (!this._shiftInit) { this.shift.copy(this.shiftTarget); this._shiftInit = true; }
    else this.shift.lerp(this.shiftTarget, 1 - Math.exp(-dt * 4));
    if (Math.round(this.shift.x) !== this._sx || Math.round(this.shift.y) !== this._sy) this._applyShift();

    // vehicles
    let active = null;
    for (const tv of this.tvs) {
      const v = tv.v;
      const shown = t >= v.showFrom - 1e-6;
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
      tv.glow.scale.setScalar((isA ? 0.085 : 0.06) * pulse);
      tv.core.scale.setScalar(isA ? 0.022 : 0.017);
      tv.glow.material.opacity = isA ? 1 : 0.8;
    }

    // camera
    if (this.mode === 'cine') {
      this._cine(s, active);
    } else {
      if (active && active.valid) this.lastP.copy(active.pos);
      this.controls.update();
      if (cam.position.length() < 1.003) cam.position.setLength(1.003);
    }
    cam.updateMatrixWorld();

    // atmosphere: dim the limb shell while the camera is close to the surface
    this.uAtmo.value = 0.3 + 0.7 * smooth(0.015, 0.22, cam.position.length() - 1);

    // launch site
    const cd = cam.position.distanceTo(this.sitePos);
    const base = clamp(cd * 0.035, 0.0012, 0.06);
    const ph1 = (wall * 0.45) % 1, ph2 = (wall * 0.45 + 0.5) % 1;
    this.ring1.scale.setScalar(base * (0.25 + ph1));
    this.ring1.material.opacity = 0.75 * (1 - ph1) * (1 - ph1);
    this.ring2.scale.setScalar(base * (0.25 + ph2));
    this.ring2.material.opacity = 0.75 * (1 - ph2) * (1 - ph2);
    this.siteDot.visible = !occluded(cam.position, this.sitePos);

    // event markers and labels
    const win = Math.max(5, (s.playing ? s.speed : 1) * 1.6);
    const w = this.w, h = this.h;
    for (const em of this.ems) {
      if (!em.ok) { if (em.on) { em.on = false; em.el.classList.remove('on'); } continue; }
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

    this.renderer.render(this.scene, cam);
  }
}
