import * as THREE from 'three';

// ---------------------------------------------------------------------------
// sim_textures.js - procedural textures for the launch / reentry simulation.
// Deterministic (mulberry32), no network access, fast startup.
// ---------------------------------------------------------------------------

function mulberry32(seed) {
  let a = seed >>> 0;
  return function () {
    a = (a + 0x6D2B79F5) >>> 0;
    let t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

function hash2(x, y, seed) {
  let h = (Math.imul(x | 0, 374761393) + Math.imul(y | 0, 668265263) + Math.imul(seed | 0, 2147483647)) | 0;
  h = Math.imul(h ^ (h >>> 13), 1274126177);
  h ^= h >>> 16;
  return (h >>> 0) / 4294967296;
}

function smooth(t) {
  return t * t * (3 - 2 * t);
}

// Tileable value noise on integer period (px, py are lattice periods)
function vnoise(x, y, px, py, seed) {
  const xi = Math.floor(x);
  const yi = Math.floor(y);
  const xf = smooth(x - xi);
  const yf = smooth(y - yi);
  const x0 = ((xi % px) + px) % px;
  const y0 = ((yi % py) + py) % py;
  const x1 = (x0 + 1) % px;
  const y1 = (y0 + 1) % py;
  const a = hash2(x0, y0, seed);
  const b = hash2(x1, y0, seed);
  const c = hash2(x0, y1, seed);
  const d = hash2(x1, y1, seed);
  return a + (b - a) * xf + (c - a) * yf + (a - b - c + d) * xf * yf;
}

function fbm(x, y, px, py, seed, oct) {
  let sum = 0;
  let amp = 0.5;
  let norm = 0;
  let fx = 1;
  for (let i = 0; i < oct; i++) {
    sum += amp * vnoise(x * fx, y * fx, px * fx, py * fx, seed + i * 17);
    norm += amp;
    amp *= 0.5;
    fx *= 2;
  }
  return sum / norm;
}

function clamp01(v) {
  return v < 0 ? 0 : v > 1 ? 1 : v;
}

function makeCanvas(w, h) {
  if (typeof document !== 'undefined') {
    const c = document.createElement('canvas');
    c.width = w;
    c.height = h;
    return c;
  }
  if (typeof OffscreenCanvas !== 'undefined') return new OffscreenCanvas(w, h);
  throw new Error('sim_textures: no canvas available');
}

function finishTexture(tex, srgb, repeat) {
  if (repeat) {
    tex.wrapS = THREE.RepeatWrapping;
    tex.wrapT = THREE.RepeatWrapping;
  }
  if (srgb) tex.colorSpace = THREE.SRGBColorSpace;
  tex.anisotropy = 4;
  tex.generateMipmaps = true;
  tex.minFilter = THREE.LinearMipmapLinearFilter;
  tex.magFilter = THREE.LinearFilter;
  tex.needsUpdate = true;
  return tex;
}

// Build three canvases from per-pixel callback writing into rgb arrays.
// fn(x, y, out) must fill out = [mr, mg, mb, rough, bump] with 0..255 values.
function buildTriplet(size, fn) {
  const cm = makeCanvas(size, size);
  const cr = makeCanvas(size, size);
  const cb = makeCanvas(size, size);
  const gm = cm.getContext('2d');
  const gr = cr.getContext('2d');
  const gb = cb.getContext('2d');
  const im = gm.createImageData(size, size);
  const ir = gr.createImageData(size, size);
  const ib = gb.createImageData(size, size);
  const dm = im.data;
  const dr = ir.data;
  const db = ib.data;
  const out = [0, 0, 0, 0, 0];
  let i = 0;
  for (let y = 0; y < size; y++) {
    for (let x = 0; x < size; x++) {
      fn(x, y, out);
      dm[i] = out[0];
      dm[i + 1] = out[1];
      dm[i + 2] = out[2];
      dm[i + 3] = 255;
      dr[i] = dr[i + 1] = dr[i + 2] = out[3];
      dr[i + 3] = 255;
      db[i] = db[i + 1] = db[i + 2] = out[4];
      db[i + 3] = 255;
      i += 4;
    }
  }
  gm.putImageData(im, 0, 0);
  gr.putImageData(ir, 0, 0);
  gb.putImageData(ib, 0, 0);
  return { cm, cr, cb };
}

function wrapTriplet(t) {
  const map = finishTexture(new THREE.CanvasTexture(t.cm), true, true);
  const roughnessMap = finishTexture(new THREE.CanvasTexture(t.cr), false, true);
  const bumpMap = finishTexture(new THREE.CanvasTexture(t.cb), false, true);
  return { map, roughnessMap, bumpMap };
}

// ---------------------------------------------------------------------------
// 1. Starship stainless steel
// ---------------------------------------------------------------------------
export function createStarshipSteelTextures() {
  const S = 512;
  const rnd = mulberry32(0x5741a5);
  const seed = 1337;

  // Panel rows (circumferential bands) with individual tone offsets
  const bandH = 64; // 8 rings over 512
  const bandTone = [];
  for (let i = 0; i < S / bandH; i++) bandTone.push((rnd() - 0.5) * 0.12);
  // Vertical panel splits inside each band (tileable, 4 panels around)
  const panelW = 128;
  const panelTone = [];
  for (let i = 0; i < (S / bandH) * (S / panelW); i++) panelTone.push((rnd() - 0.5) * 0.08);

  // Precompute horizontal grain per row (anisotropic): high freq along x is low, along y is high
  const rowGrain = new Float32Array(S);
  for (let y = 0; y < S; y++) rowGrain[y] = rnd();

  const t = buildTriplet(S, (x, y, o) => {
    const by = Math.floor(y / bandH);
    const px = Math.floor(x / panelW);
    const pIdx = by * (S / panelW) + px;
    let tone = 0.66 + bandTone[by] + panelTone[pIdx];

    // Anisotropic brush grain: stretched along x
    const g1 = vnoise(x * 0.02, y * 0.9, 10, S * 0.9 | 0, seed);
    const g2 = vnoise(x * 0.06, y * 0.35, 30, 179, seed + 5);
    const streak = (g1 - 0.5) * 0.10 + (g2 - 0.5) * 0.06 + (rowGrain[y] - 0.5) * 0.04;
    const mottled = (fbm(x / 64, y / 64, 8, 8, seed + 9, 3) - 0.5) * 0.10;

    tone += streak + mottled;

    // Weld seams at band boundaries
    const dy = y % bandH;
    const dSeam = Math.min(dy, bandH - dy);
    let weld = 0;
    if (dSeam < 5) {
      const k = 1 - dSeam / 5;
      const ripple = 0.5 + 0.5 * Math.sin(x * 0.9 + (by * 3.1));
      weld = k * (0.5 + 0.5 * ripple);
      tone += weld * 0.10 * (ripple - 0.4);
      // darker heat-affected line right next to bead
      if (dSeam >= 3) tone -= 0.05 * (dSeam - 2) * 0.5;
    }
    // Faint vertical panel seam
    const dx = x % panelW;
    const dxs = Math.min(dx, panelW - dx);
    let vseam = 0;
    if (dxs < 1.5) {
      vseam = 1 - dxs / 1.5;
      tone -= 0.05 * vseam;
    }

    // Cryo frost / heat tint near the bottom (V near 1)
    const v = y / S;
    const low = clamp01((v - 0.62) / 0.38);
    const tintN = fbm(x / 48, y / 48, 10, 10, seed + 21, 3);
    const tint = low * (0.35 + 0.65 * tintN);
    let r = tone;
    let g = tone * 1.005;
    let b = tone * 1.02;
    // cool frost (blue-white) in the middle-low area
    const frost = tint * clamp01(1 - Math.abs(v - 0.78) / 0.22) * 0.9;
    r += frost * 0.04;
    g += frost * 0.07;
    b += frost * 0.12;
    // heat tint (warm brown/blue straw) very bottom
    const heat = clamp01((v - 0.9) / 0.1) * tintN;
    r += heat * 0.10 - heat * 0.0;
    g += heat * 0.03;
    b -= heat * 0.06;
    r -= tint * 0.04;
    g -= tint * 0.04;
    b -= tint * 0.03;

    o[0] = clamp01(r) * 255;
    o[1] = clamp01(g) * 255;
    o[2] = clamp01(b) * 255;

    // Roughness: brushed steel mid, grain modulated, welds rougher, frost rougher
    let rough = 0.36 + streak * 1.4 + (mottled) * 0.8 + weld * 0.22 + frost * 0.25 + heat * 0.15;
    o[3] = clamp01(rough) * 255;

    // Bump: fine grain + weld bead raised
    let bump = 0.5 + streak * 1.1 + weld * 0.45 - vseam * 0.2;
    if (dSeam >= 3 && dSeam < 5) bump -= 0.08;
    o[4] = clamp01(bump) * 255;
  });

  return wrapTriplet(t);
}

// ---------------------------------------------------------------------------
// 2. Heat shield TPS tiles (staggered hex-ish bricks)
// ---------------------------------------------------------------------------
export function createHeatShieldTextures() {
  const S = 512;
  const seed = 9091;
  const cols = 8; // tile columns
  const rows = 12; // tile rows
  const tw = S / cols; // 64
  const th = S / rows; // ~42.67
  const grout = 1.8;

  const tileTone = new Float32Array(cols * rows);
  const tileRough = new Float32Array(cols * rows);
  const rnd = mulberry32(0x7e5a11);
  for (let i = 0; i < tileTone.length; i++) {
    tileTone[i] = (rnd() - 0.5) * 2;
    tileRough[i] = (rnd() - 0.5) * 2;
  }

  const t = buildTriplet(S, (x, y, o) => {
    const row = Math.floor(y / th);
    const rowC = ((row % rows) + rows) % rows;
    const offs = (rowC % 2) * (tw * 0.5);
    const xs = x + offs;
    const col = Math.floor(xs / tw);
    const colC = ((col % cols) + cols) % cols;
    const idx = rowC * cols + colC;

    const lx = xs - col * tw; // 0..tw
    const ly = y - row * th; // 0..th

    // Distance to tile edge with chamfered (hex-like) corners
    const ex = Math.min(lx, tw - lx);
    const ey = Math.min(ly, th - ly);
    const corner = (ex + ey) * 0.7071;
    const d = Math.min(ex, ey, corner * 1.25);

    const n = fbm(x / 20, y / 20, 25, 25, seed, 3);
    const fine = vnoise(x * 0.5, y * 0.5, 256, 256, seed + 3);
    const tt = tileTone[idx];

    let base = 0.115 + tt * 0.030 + (n - 0.5) * 0.04 + (fine - 0.5) * 0.02;
    // slightly lighter, worn tile edges just inside the grout
    let edge = 0;
    if (d > grout && d < grout + 3) edge = 1 - (d - grout) / 3;
    base += edge * 0.012;

    let inGrout = 0;
    if (d < grout) inGrout = 1;
    else if (d < grout + 0.9) inGrout = 1 - (d - grout) / 0.9;
    base = base * (1 - inGrout) + 0.018 * inGrout;

    // Mild warm/cool tint variation
    const warm = tt * 0.004;
    o[0] = clamp01(base + warm) * 255;
    o[1] = clamp01(base) * 255;
    o[2] = clamp01(base - warm * 0.5 + 0.002) * 255;

    let rough = 0.90 + tileRough[idx] * 0.05 + (fine - 0.5) * 0.06;
    rough = rough * (1 - inGrout) + 0.98 * inGrout;
    o[3] = clamp01(rough) * 255;

    // Bump: tile pillow-ish top, deep grout
    const pillow = clamp01(d / 7);
    let bump = 0.62 + pillow * 0.10 + (fine - 0.5) * 0.08 + (n - 0.5) * 0.06;
    bump = bump * (1 - inGrout) + 0.05 * inGrout;
    o[4] = clamp01(bump) * 255;
  });

  return wrapTriplet(t);
}

// ---------------------------------------------------------------------------
// 3. Falcon booster white fuselage with soot
// ---------------------------------------------------------------------------
export function createFalconBoosterTextures() {
  const S = 512;
  const seed = 4242;
  const rnd = mulberry32(0xfa1c0n === undefined ? 0 : 0xfa1c0);

  // Soot streaks: per-column intensity (tileable in x)
  const streakCols = new Float32Array(S);
  const streakLen = new Float32Array(S);
  // Build a coarse set of streak centers with widths
  const nStreaks = 70;
  for (let i = 0; i < nStreaks; i++) {
    const cx = rnd() * S;
    const w = 1.5 + rnd() * 6;
    const amp = 0.25 + rnd() * 0.75;
    const len = 0.25 + rnd() * 0.75;
    for (let dx = -Math.ceil(w * 3); dx <= Math.ceil(w * 3); dx++) {
      const xx = (((Math.floor(cx) + dx) % S) + S) % S;
      const f = Math.exp(-(dx * dx) / (2 * w * w)) * amp;
      if (f > streakCols[xx]) {
        streakCols[xx] = f;
        streakLen[xx] = len;
      }
    }
  }

  const bandH = 128; // tank weld rings
  const gridX = 64;
  const gridY = 128;

  const t = buildTriplet(S, (x, y, o) => {
    const v = y / S; // 0 top, 1 bottom (aft)
    // Base white with very subtle tone variation
    const mott = (fbm(x / 80, y / 80, 6, 6, seed, 3) - 0.5) * 0.04;
    let w = 0.93 + mott;

    // Per-panel tone
    const pxi = Math.floor(x / gridX);
    const pyi = Math.floor(y / gridY);
    w += (hash2(pxi, pyi, seed + 2) - 0.5) * 0.025;

    // Soot: weighted toward aft
    const aft = Math.pow(v, 1.8);
    const col = streakCols[x];
    const len = streakLen[x];
    // streak develops downward, density grows toward bottom
    const run = clamp01((v - (1 - len * 0.95)) / 0.35);
    const wob = vnoise(x * 0.08, y * 0.02, 41, 10, seed + 7);
    let soot = col * run * (0.5 + 0.8 * wob) * (0.35 + 0.9 * aft);
    // broad diffuse grime at the bottom
    const grime = fbm(x / 30, y / 90, 17, 6, seed + 13, 3);
    soot += aft * (0.10 + 0.35 * grime) * 0.9;
    // fine vertical streak texture
    const fineStreak = vnoise(x * 0.9, y * 0.03, 460, 15, seed + 19);
    soot *= 0.7 + 0.6 * fineStreak;
    soot = clamp01(soot);

    let r = w;
    let g = w;
    let b = w * 1.005;

    // Soot color: dark brown-black
    const sr = 0.10;
    const sg = 0.09;
    const sb = 0.085;
    r = r * (1 - soot) + sr * soot;
    g = g * (1 - soot) + sg * soot;
    b = b * (1 - soot) + sb * soot;

    // Weld lines (circumferential, subtle)
    const dy = y % bandH;
    const dSeam = Math.min(dy, bandH - dy);
    let weld = 0;
    if (dSeam < 2.2) weld = 1 - dSeam / 2.2;
    const wr = 0.55 * weld;
    r -= wr * 0.12;
    g -= wr * 0.12;
    b -= wr * 0.12;

    // Dark grid / panel seams
    const gx = Math.min(x % gridX, gridX - (x % gridX));
    const gy = Math.min(y % gridY, gridY - (y % gridY));
    let seam = 0;
    if (gx < 0.9) seam = Math.max(seam, 1 - gx / 0.9);
    if (gy < 0.9) seam = Math.max(seam, 1 - gy / 0.9);
    seam *= 0.6;
    r -= seam * 0.22;
    g -= seam * 0.22;
    b -= seam * 0.22;

    o[0] = clamp01(r) * 255;
    o[1] = clamp01(g) * 255;
    o[2] = clamp01(b) * 255;

    // Roughness: painted satin, soot is rougher
    let rough = 0.42 + soot * 0.40 + weld * 0.10 + seam * 0.15 + mott * 0.5;
    o[3] = clamp01(rough) * 255;

    // Bump
    let bump = 0.55 + weld * 0.18 - seam * 0.30 + (fineStreak - 0.5) * 0.03 * soot;
    o[4] = clamp01(bump) * 255;
  });

  return wrapTriplet(t);
}

// ---------------------------------------------------------------------------
// 4. Soft particle sprite
// ---------------------------------------------------------------------------
// BH-94: baked cumulus billow sprites (lit from the upper left, soft feathered edge) for pad steam, liftoff column and splash spray.
export function createCumulusTextures(count = 4) {
  const out = [];
  for (let v = 0; v < count; v++) {
    const S = 256;
    const c = makeCanvas(S, S);
    const ctx = c.getContext('2d');
    const rnd = mulberry32(0x94c0 + v * 977);
    ctx.clearRect(0, 0, S, S);
    const cx = S / 2, cy = S / 2;
    const lobes = [];
    const n = 26;
    for (let i = 0; i < n; i++) {
      const ang = rnd() * Math.PI * 2;
      const rad = Math.sqrt(rnd()) * 0.34 * S;
      const x = cx + Math.cos(ang) * rad * 1.08;
      const y = cy + Math.sin(ang) * rad * 0.86 - 0.03 * S;
      const r = (0.12 + rnd() * 0.12) * S;
      lobes.push({ x, y, r });
    }
    lobes.sort((a, b) => (b.x + b.y * 1.3) - (a.x + a.y * 1.3));
    for (const l of lobes) {
      const hx = l.x - l.r * 0.34, hy = l.y - l.r * 0.42;
      const g = ctx.createRadialGradient(hx, hy, l.r * 0.04, l.x, l.y, l.r);
      g.addColorStop(0, 'rgba(255,253,248,0.98)');
      g.addColorStop(0.5, 'rgba(236,238,243,0.93)');
      g.addColorStop(0.82, 'rgba(184,194,210,0.62)');
      g.addColorStop(1, 'rgba(166,178,196,0)');
      ctx.fillStyle = g;
      ctx.beginPath();
      ctx.arc(l.x, l.y, l.r, 0, Math.PI * 2);
      ctx.fill();
    }
    const img = ctx.getImageData(0, 0, S, S);
    const d = img.data;
    for (let y = 0; y < S; y++) {
      for (let x = 0; x < S; x++) {
        const i = (y * S + x) * 4;
        const dx = (x + 0.5 - cx) / cx;
        const dy = (y + 0.5 - cy) / cy;
        const rr = Math.sqrt(dx * dx + dy * dy);
        let edge = clamp01((0.98 - rr) / 0.30);
        edge = edge * edge * (3 - 2 * edge);
        const n = fbm(x / 22, y / 22, 8, 8, 300 + v * 17, 3);
        const mod = 0.80 + 0.40 * n;
        d[i + 3] = Math.round(clamp01((d[i + 3] / 255) * mod) * edge * 255);
      }
    }
    ctx.putImageData(img, 0, 0);
    const tex = new THREE.CanvasTexture(c);
    tex.colorSpace = THREE.SRGBColorSpace;
    tex.wrapS = THREE.ClampToEdgeWrapping;
    tex.wrapT = THREE.ClampToEdgeWrapping;
    tex.needsUpdate = true;
    out.push(tex);
  }
  return out;
}

export function createSoftParticleTexture() {
  const S = 128;
  const c = makeCanvas(S, S);
  const ctx = c.getContext('2d');
  const rnd = mulberry32(0xc10d5);

  ctx.clearRect(0, 0, S, S);
  const cx = S / 2;
  const cy = S / 2;

  // Multi-lobe organic puff: a number of radial gradient blobs
  const lobes = 11;
  for (let i = 0; i < lobes; i++) {
    const ang = rnd() * Math.PI * 2;
    const dist = (i === 0 ? 0 : 6 + rnd() * 16);
    const x = cx + Math.cos(ang) * dist;
    const y = cy + Math.sin(ang) * dist * 0.9;
    const r = (i === 0 ? 38 : 16 + rnd() * 18);
    const a = i === 0 ? 0.55 : 0.18 + rnd() * 0.18;
    const g = ctx.createRadialGradient(x, y, 0, x, y, r);
    g.addColorStop(0, 'rgba(255,255,255,' + a.toFixed(3) + ')');
    g.addColorStop(0.45, 'rgba(255,255,255,' + (a * 0.6).toFixed(3) + ')');
    g.addColorStop(1, 'rgba(255,255,255,0)');
    ctx.fillStyle = g;
    ctx.fillRect(0, 0, S, S);
  }

  // Add noise modulation and force alpha to zero at edges
  const img = ctx.getImageData(0, 0, S, S);
  const d = img.data;
  for (let y = 0; y < S; y++) {
    for (let x = 0; x < S; x++) {
      const i = (y * S + x) * 4;
      const dx = (x + 0.5 - cx) / cx;
      const dy = (y + 0.5 - cy) / cy;
      const rr = Math.sqrt(dx * dx + dy * dy);
      let edge = clamp01((1 - rr) / 0.35);
      edge = edge * edge * (3 - 2 * edge);
      const n = fbm(x / 16, y / 16, 8, 8, 77, 3);
      const mod = 0.7 + 0.5 * n;
      const a = clamp01((d[i + 3] / 255) * mod) * edge;
      // slight shading: darker toward lower-right for volume
      const shade = 0.88 + 0.12 * (1 - clamp01(((x - cx) + (y - cy)) / (S * 0.6) * 0.5 + 0.5));
      const col = Math.round(255 * clamp01(shade + n * 0.04));
      d[i] = col;
      d[i + 1] = col;
      d[i + 2] = col;
      d[i + 3] = Math.round(a * 255);
    }
  }
  ctx.putImageData(img, 0, 0);

  const tex = new THREE.CanvasTexture(c);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.wrapS = THREE.ClampToEdgeWrapping;
  tex.wrapT = THREE.ClampToEdgeWrapping;
  tex.needsUpdate = true;
  return tex;
}

// ---------------------------------------------------------------------------
// 5. Earth mask (R land, G coastal halo, B city proximity)
// ---------------------------------------------------------------------------
function buildPolylineSegments(lines, W, H) {
  // Returns array of polylines in pixel space; antimeridian splits create
  // separate polylines, with interpolated edge points so shapes close cleanly.
  const out = [];
  for (let li = 0; li < lines.length; li++) {
    const arr = lines[li];
    if (!arr || arr.length < 4) continue;
    let cur = [];
    let prevLon = arr[0];
    let prevLat = arr[1];
    cur.push([(prevLon + 180) / 360 * W, (90 - prevLat) / 180 * H]);
    for (let i = 2; i + 1 < arr.length; i += 2) {
      const lon = arr[i];
      const lat = arr[i + 1];
      if (Math.abs(lon - prevLon) > 180) {
        // Crossing the antimeridian: unwrap lon relative to prev, split.
        const lonU = lon > prevLon ? lon - 360 : lon + 360; // unwrapped near prev
        const edge = lonU < -180 ? -180 : 180;
        const t = (edge - prevLon) / (lonU - prevLon);
        const latEdge = prevLat + (lat - prevLat) * t;
        const yE = (90 - latEdge) / 180 * H;
        const xPrevEdge = edge === 180 ? W : 0;
        const xNextEdge = edge === 180 ? 0 : W;
        cur.push([xPrevEdge, yE]);
        out.push(cur);
        cur = [[xNextEdge, yE]];
      }
      cur.push([(lon + 180) / 360 * W, (90 - lat) / 180 * H]);
      prevLon = lon;
      prevLat = lat;
    }
    out.push(cur);
  }
  return out;
}

function tracePath(ctx, polys) {
  ctx.beginPath();
  for (let i = 0; i < polys.length; i++) {
    const p = polys[i];
    if (p.length < 2) continue;
    ctx.moveTo(p[0][0], p[0][1]);
    for (let j = 1; j < p.length; j++) ctx.lineTo(p[j][0], p[j][1]);
  }
}

function stitchCoastLines(lines) {
  const segs = [];
  for (let i = 0; i < lines.length; i++) {
    const arr = lines[i];
    if (!arr || arr.length < 4) continue;
    const pts = [];
    for (let j = 0; j + 1 < arr.length; j += 2) pts.push([arr[j], arr[j + 1]]);
    segs.push(pts);
  }
  const closed = [];
  const open = [];
  const eps = 0.09;
  const near = (a, b) => Math.abs(a[0] - b[0]) < eps && Math.abs(a[1] - b[1]) < eps;
  for (const s of segs) {
    if (near(s[0], s[s.length - 1])) closed.push(s);
    else open.push(s);
  }
  // Greedily chain open segments whose endpoints meet (e.g. North+South America split into 2 segments)
  let changed = true;
  while (changed && open.length > 1) {
    changed = false;
    for (let i = 0; i < open.length; i++) {
      const a = open[i];
      if (!a) continue;
      for (let j = i + 1; j < open.length; j++) {
        const b = open[j];
        if (!b) continue;
        let merged = null;
        if (near(a[a.length - 1], b[0])) merged = a.concat(b.slice(1));
        else if (near(b[b.length - 1], a[0])) merged = b.concat(a.slice(1));
        else if (near(a[a.length - 1], b[b.length - 1])) merged = a.concat(b.slice(0, -1).reverse());
        else if (near(a[0], b[0])) merged = b.slice(1).reverse().concat(a);
        if (merged) {
          open[i] = merged;
          open[j] = null;
          changed = true;
          break;
        }
      }
      if (changed) break;
    }
    for (let k = open.length - 1; k >= 0; k--) {
      if (!open[k]) { open.splice(k, 1); continue; }
      if (near(open[k][0], open[k][open[k].length - 1])) {
        closed.push(open[k]);
        open.splice(k, 1);
      }
    }
  }
  // Convert stitched rings back to flat [lon, lat, ...] arrays
  const flat = [];
  for (const list of [closed, open]) {
    for (const s of list) {
      const f = new Array(s.length * 2);
      for (let i = 0; i < s.length; i++) { f[2 * i] = s[i][0]; f[2 * i + 1] = s[i][1]; }
      flat.push(f);
    }
  }
  return flat;
}

export function createDaylightEnvTexture() {
  const W = 512, H = 256;
  const c = makeCanvas(W, H);
  const ctx = c.getContext('2d');

  // Rich coastal sky-to-horizon-to-ocean equirectangular environment for realistic metallic reflections
  const g = ctx.createLinearGradient(0, 0, 0, H);
  g.addColorStop(0.00, '#0c2754');  // deep cobalt zenith
  g.addColorStop(0.24, '#2f6ab8');  // clear mid-altitude sky
  g.addColorStop(0.43, '#88bce8');  // bright lower sky
  g.addColorStop(0.485, '#e8f3ff'); // crisp Mie horizon haze
  g.addColorStop(0.505, '#ffe3be'); // warm coastal horizon shimmer
  g.addColorStop(0.525, '#3b739e'); // sunlit Gulf / Atlantic ocean surface
  g.addColorStop(0.68, '#1e4868');  // deeper ocean nadir
  g.addColorStop(0.86, '#283d4d');  // coastal sand/land bounce
  g.addColorStop(1.00, '#162432');
  ctx.fillStyle = g;
  ctx.fillRect(0, 0, W, H);

  // Subtle sunlit cumulus cloud bands near horizon for specular streaks on stainless steel
  const rng = mulberry32(8421);
  for (let i = 0; i < 42; i++) {
    const cx = rng() * W;
    const cy = H * (0.36 + rng() * 0.13);
    const rx = 18 + rng() * 68;
    const ry = 3 + rng() * 9;
    const cg = ctx.createRadialGradient(cx, cy, 1, cx, cy, rx);
    cg.addColorStop(0.0, 'rgba(255, 252, 246, 0.34)');
    cg.addColorStop(0.55, 'rgba(220, 236, 255, 0.14)');
    cg.addColorStop(1.0, 'rgba(220, 236, 255, 0.0)');
    ctx.save();
    ctx.translate(cx, cy);
    ctx.scale(1, ry / rx);
    ctx.fillStyle = cg;
    ctx.beginPath();
    ctx.arc(0, 0, rx, 0, Math.PI * 2);
    ctx.fill();
    ctx.restore();
  }

  // Coastal shoreline / warm sunlit land band on one hemisphere
  const landG = ctx.createRadialGradient(W * 0.72, H * 0.56, 8, W * 0.72, H * 0.56, 130);
  landG.addColorStop(0.0, 'rgba(186, 158, 120, 0.42)');
  landG.addColorStop(0.6, 'rgba(110, 126, 98, 0.22)');
  landG.addColorStop(1.0, 'rgba(40, 72, 104, 0.0)');
  ctx.fillStyle = landG;
  ctx.fillRect(0, H * 0.50, W, H * 0.50);

  // Bright solar specular disc and aureole
  const sunG = ctx.createRadialGradient(W * 0.24, H * 0.30, 1, W * 0.24, H * 0.30, 56);
  sunG.addColorStop(0.00, 'rgba(255, 255, 248, 1.0)');
  sunG.addColorStop(0.14, 'rgba(255, 248, 224, 0.92)');
  sunG.addColorStop(0.45, 'rgba(255, 226, 178, 0.35)');
  sunG.addColorStop(1.00, 'rgba(255, 215, 160, 0.0)');
  ctx.fillStyle = sunG;
  ctx.fillRect(0, 0, W, H);

  // Ocean sun-glint reflection directly below the solar azimuth
  const glintG = ctx.createRadialGradient(W * 0.24, H * 0.55, 2, W * 0.24, H * 0.55, 42);
  glintG.addColorStop(0.0, 'rgba(255, 246, 220, 0.72)');
  glintG.addColorStop(0.4, 'rgba(210, 232, 255, 0.28)');
  glintG.addColorStop(1.0, 'rgba(160, 200, 240, 0.0)');
  ctx.fillStyle = glintG;
  ctx.fillRect(0, H * 0.49, W, H * 0.30);

  const tex = new THREE.CanvasTexture(c);
  tex.mapping = THREE.EquirectangularReflectionMapping;
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.needsUpdate = true;
  return tex;
}

export function createSpaceEnvTexture() {
  const W = 512, H = 256;
  const c = makeCanvas(W, H);
  const ctx = c.getContext('2d');

  // Deep orbital space zenith, sharp atmospheric horizon limb, and blue Earthshine nadir
  const g = ctx.createLinearGradient(0, 0, 0, H);
  g.addColorStop(0.00, '#02040a');  // deep space zenith
  g.addColorStop(0.43, '#050a16');  // upper space hemisphere
  g.addColorStop(0.49, '#1f64b8');  // thin orbital atmospheric limb
  g.addColorStop(0.515, '#72c2ff'); // luminous cyan Earth horizon
  g.addColorStop(0.58, '#2c68a8');  // sunlit ocean Earthshine
  g.addColorStop(0.78, '#1a3f72');  // mid Earthshine bounce
  g.addColorStop(1.00, '#0e2444');  // deep nadir Earthshine
  ctx.fillStyle = g;
  ctx.fillRect(0, 0, W, H);

  // Subtle orbital cloud-deck reflection patches on lower hemisphere
  const rng = mulberry32(4109);
  for (let i = 0; i < 28; i++) {
    const cx = rng() * W;
    const cy = H * (0.56 + rng() * 0.36);
    const rx = 24 + rng() * 64;
    const cg = ctx.createRadialGradient(cx, cy, 2, cx, cy, rx);
    cg.addColorStop(0.0, 'rgba(200, 228, 255, 0.30)');
    cg.addColorStop(1.0, 'rgba(130, 180, 240, 0.0)');
    ctx.fillStyle = cg;
    ctx.beginPath();
    ctx.arc(cx, cy, rx, 0, Math.PI * 2);
    ctx.fill();
  }

  // Warm sunset limb accent on one horizon edge
  const twiG = ctx.createRadialGradient(W * 0.62, H * 0.50, 2, W * 0.62, H * 0.50, 62);
  twiG.addColorStop(0.0, 'rgba(255, 138, 62, 0.55)');
  twiG.addColorStop(0.5, 'rgba(255, 96, 36, 0.18)');
  twiG.addColorStop(1.0, 'rgba(255, 96, 36, 0.0)');
  ctx.fillStyle = twiG;
  ctx.fillRect(0, H * 0.36, W, H * 0.28);

  // Crisp unfiltered orbital solar specular disc
  const sunG = ctx.createRadialGradient(W * 0.24, H * 0.30, 1, W * 0.24, H * 0.30, 32);
  sunG.addColorStop(0.00, 'rgba(255, 255, 255, 1.0)');
  sunG.addColorStop(0.22, 'rgba(255, 250, 236, 0.90)');
  sunG.addColorStop(0.55, 'rgba(255, 236, 200, 0.22)');
  sunG.addColorStop(1.00, 'rgba(255, 225, 180, 0.0)');
  ctx.fillStyle = sunG;
  ctx.fillRect(0, 0, W, H);

  const tex = new THREE.CanvasTexture(c);
  tex.mapping = THREE.EquirectangularReflectionMapping;
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.needsUpdate = true;
  return tex;
}

export function buildEarthMaskTexture(coastJson) {
  const W = 2048;
  const H = 1024;
  const rawLines = (coastJson && coastJson.lines) || [];
  const lines = stitchCoastLines(rawLines);
  const polys = buildPolylineSegments(lines, W, H);

  // Land layer (white on black)
  const landC = makeCanvas(W, H);
  const lctx = landC.getContext('2d');
  lctx.fillStyle = '#000';
  lctx.fillRect(0, 0, W, H);
  lctx.fillStyle = '#fff';
  lctx.strokeStyle = '#fff';
  lctx.lineJoin = 'round';
  lctx.lineCap = 'round';
  lctx.lineWidth = 1.0;

  // Fill closed rings (polylines whose endpoints nearly coincide)
  const closedPolys = [];
  const openPolys = [];
  for (let i = 0; i < polys.length; i++) {
    const p = polys[i];
    if (p.length < 3) continue;
    const first = p[0], last = p[p.length - 1];
    const dist = Math.hypot(first[0] - last[0], first[1] - last[1]);
    if (dist < 18) closedPolys.push(p);
    else openPolys.push(p);
  }

  lctx.beginPath();
  for (let i = 0; i < closedPolys.length; i++) {
    const p = closedPolys[i];
    lctx.moveTo(p[0][0], p[0][1]);
    for (let j = 1; j < p.length; j++) lctx.lineTo(p[j][0], p[j][1]);
    lctx.closePath();
  }
  lctx.fill('evenodd');

  // Close open polar/antimeridian coastlines cleanly
  for (let i = 0; i < openPolys.length; i++) {
    const p = openPolys[i];
    const first = p[0], last = p[p.length - 1];
    lctx.beginPath();
    lctx.moveTo(first[0], first[1]);
    for (let j = 1; j < p.length; j++) lctx.lineTo(p[j][0], p[j][1]);
    if (first[1] > H * 0.82 && last[1] > H * 0.82) {
      lctx.lineTo(last[0], H);
      lctx.lineTo(first[0], H);
      lctx.closePath();
      lctx.fill();
    } else if ((first[0] <= 2 && last[0] <= 2) || (first[0] >= W - 2 && last[0] >= W - 2)) {
      lctx.closePath();
      lctx.fill();
    } else {
      lctx.stroke();
    }
  }
  // Ensure Antarctica polar cap south of -72 deg is filled
  lctx.fillRect(0, Math.floor((90 + 72) / 180 * H), W, H);

  // Coastal shelf / shallow bathymetry halo via canvas blur on G channel
  const shelfC = makeCanvas(W, H);
  const sctx = shelfC.getContext('2d');
  sctx.fillStyle = '#000';
  sctx.fillRect(0, 0, W, H);
  sctx.save();
  sctx.filter = 'blur(8px)';
  sctx.drawImage(landC, 0, 0);
  sctx.restore();

  // Coastal outline stroke for city-light proximity weight
  const coastC = makeCanvas(W, H);
  const cctx = coastC.getContext('2d');
  cctx.fillStyle = '#000';
  cctx.fillRect(0, 0, W, H);
  cctx.save();
  cctx.filter = 'blur(6px)';
  cctx.strokeStyle = '#fff';
  cctx.lineWidth = 5;
  tracePath(cctx, polys);
  cctx.stroke();
  cctx.restore();

  // Combine into single RGB canvas: R = land, G = coastal shelf, B = city proximity
  const outC = makeCanvas(W, H);
  const octx = outC.getContext('2d');
  const landD = lctx.getImageData(0, 0, W, H).data;
  const shelfD = sctx.getImageData(0, 0, W, H).data;
  const coastD = cctx.getImageData(0, 0, W, H).data;
  const outImg = octx.createImageData(W, H);
  const od = outImg.data;

  for (let y = 0; y < H; y++) {
    const lat = 90 - (y + 0.5) / H * 180;
    const absLat = Math.abs(lat);
    const latPop = clamp01(1 - Math.abs(absLat - 34) / 30) * (absLat < 66 ? 1 : 0);
    for (let x = 0; x < W; x++) {
      const idx = (y * W + x) * 4;
      const land = landD[idx];
      const shelf = shelfD[idx];
      const coast = coastD[idx];
      const shelfVal = land > 128 ? 0 : Math.min(255, Math.round(shelf * 1.45));
      const cityVal = land > 128
        ? Math.min(255, Math.round((coast * 0.85 + 55) * latPop))
        : 0;
      od[idx] = land;
      od[idx + 1] = shelfVal;
      od[idx + 2] = cityVal;
      od[idx + 3] = 255;
    }
  }
  octx.putImageData(outImg, 0, 0);

  const tex = new THREE.CanvasTexture(outC);
  tex.wrapS = THREE.RepeatWrapping;
  tex.wrapT = THREE.ClampToEdgeWrapping;
  tex.minFilter = THREE.LinearMipmapLinearFilter;
  tex.magFilter = THREE.LinearFilter;
  tex.generateMipmaps = true;
  tex.needsUpdate = true;
  return tex;
}

export function createDefaultEarthMaskTexture() {
  const data = new Uint8Array([0, 0, 0, 255, 0, 0, 0, 255, 0, 0, 0, 255, 0, 0, 0, 255]);
  const tex = new THREE.DataTexture(data, 2, 2, THREE.RGBAFormat);
  tex.needsUpdate = true;
  return tex;
}

// ---------------------------------------------------------------------------
// High-detail coastal launchpad terrain PBR maps (1024x1024 tileable)
// Sand ripples, gravel/shell grit, dry coastal scrub mottling + bump/roughness
// ---------------------------------------------------------------------------
export function createCoastalTerrainTextures() {
  const S = 1024;
  const cMap = makeCanvas(S, S);
  const cBump = makeCanvas(S, S);
  const cRough = makeCanvas(S, S);
  const ctxMap = cMap.getContext('2d');
  const ctxBump = cBump.getContext('2d');
  const ctxRough = cRough.getContext('2d');

  const imgMap = ctxMap.createImageData(S, S);
  const imgBump = ctxBump.createImageData(S, S);
  const imgRough = ctxRough.createImageData(S, S);
  const dM = imgMap.data, dB = imgBump.data, dR = imgRough.data;

  // Precompute tileable 256x256 macro/mid fbm field for fast 1024x1024 upsampling + crisp pixel grain
  const G = 256;
  const macro = new Float32Array(G * G);
  const scrubF = new Float32Array(G * G);
  const rippleF = new Float32Array(G * G);
  for (let y = 0; y < G; y++) {
    for (let x = 0; x < G; x++) {
      const idx = y * G + x;
      const u = x / G, v = y / G;
      macro[idx] = fbm(u * 8, v * 8, 8, 8, 301, 3);
      scrubF[idx] = fbm(u * 16, v * 16, 16, 16, 409, 3);
      // Organic irregular coastal gravel/clump/salt-flat mottling (zero repeating stripes)
      const clump = fbm(u * 28, v * 28, 28, 28, 521, 3);
      const ridge = Math.abs(fbm(u * 14, v * 14, 14, 14, 613, 2) - 0.5) * 2.0;
      rippleF[idx] = clump * 0.68 + (1.0 - ridge) * 0.32;
    }
  }

  const sampleBilin = (arr, fx, fy) => {
    const x0 = Math.floor(fx) & 255, y0 = Math.floor(fy) & 255;
    const x1 = (x0 + 1) & 255, y1 = (y0 + 1) & 255;
    const tx = fx - Math.floor(fx), ty = fy - Math.floor(fy);
    const a = arr[y0 * G + x0], b = arr[y0 * G + x1];
    const c = arr[y1 * G + x0], d = arr[y1 * G + x1];
    return a + (b - a) * tx + (c - a) * ty + (a - b - c + d) * tx * ty;
  };

  for (let y = 0; y < S; y++) {
    const fy = (y / S) * G;
    for (let x = 0; x < S; x++) {
      const fx = (x / S) * G;
      const m = sampleBilin(macro, fx, fy);
      const sc = sampleBilin(scrubF, fx, fy);
      const rip = sampleBilin(rippleF, fx, fy);

      // High-frequency crisp sand, shell, and gravel grit at full 1024 resolution
      const g1 = hash2(x, y, 701);
      const g2 = hash2(x >> 1, y >> 1, 733);
      const pebble = g1 > 0.965 ? 0.18 : (g1 < 0.03 ? -0.14 : 0.0);
      const grit = (g1 - 0.5) * 0.16 + (g2 - 0.5) * 0.12 + pebble;

      // Neutral-warm multiplicative detail texture (modulates vertex colors cleanly!)
      // Brighter sandy/gravel ridges, darker dry scrub/salt-pan depressions
      const scrubMask = clamp01((sc - 0.44) * 2.6);
      const lum = clamp01(0.76 + (m - 0.5) * 0.24 + (rip - 0.5) * 0.11 * (1 - scrubMask * 0.6) + grit - scrubMask * 0.12);

      // Subtle warm sand vs olive-tan dry coastal scrub chromatic variation
      const rCol = clamp01(lum * (1.03 - scrubMask * 0.07) + pebble * 0.25);
      const gCol = clamp01(lum * (1.00 + scrubMask * 0.02) + pebble * 0.22);
      const bCol = clamp01(lum * (0.93 - scrubMask * 0.04) + pebble * 0.18);

      const h = clamp01(0.45 + (m - 0.5) * 0.26 + (rip - 0.5) * 0.18 * (1 - scrubMask * 0.5) + (sc - 0.5) * 0.22 + grit * 0.85);
      const rough = clamp01(0.84 + scrubMask * 0.10 - (rip - 0.5) * 0.06 + (g2 - 0.5) * 0.08);

      const o = (y * S + x) * 4;
      dM[o] = (rCol * 255) | 0;
      dM[o + 1] = (gCol * 255) | 0;
      dM[o + 2] = (bCol * 255) | 0;
      dM[o + 3] = 255;

      const bv = (h * 255) | 0;
      dB[o] = dB[o + 1] = dB[o + 2] = bv;
      dB[o + 3] = 255;

      const rv = (rough * 255) | 0;
      dR[o] = dR[o + 1] = dR[o + 2] = rv;
      dR[o + 3] = 255;
    }
  }
  ctxMap.putImageData(imgMap, 0, 0);
  ctxBump.putImageData(imgBump, 0, 0);
  ctxRough.putImageData(imgRough, 0, 0);

  const cfg = (canvas, isColor) => {
    const tex = new THREE.CanvasTexture(canvas);
    tex.wrapS = THREE.RepeatWrapping;
    tex.wrapT = THREE.RepeatWrapping;
    tex.minFilter = THREE.LinearMipmapLinearFilter;
    tex.magFilter = THREE.LinearFilter;
    tex.anisotropy = 8;
    tex.generateMipmaps = true;
    if (isColor) tex.colorSpace = THREE.SRGBColorSpace;
    tex.needsUpdate = true;
    return tex;
  };
  return {
    map: cfg(cMap, true),
    bumpMap: cfg(cBump, false),
    roughnessMap: cfg(cRough, false),
  };
}

// ---------------------------------------------------------------------------
// Weathered poured concrete launchpad apron PBR maps (1024x1024)
// Slab expansion joints, aggregate grain, blast scorch patina & markings
// ---------------------------------------------------------------------------
export function createConcreteApronTextures() {
  const S = 1024;
  const cMap = makeCanvas(S, S);
  const cBump = makeCanvas(S, S);
  const cRough = makeCanvas(S, S);
  const ctxMap = cMap.getContext('2d');
  const ctxBump = cBump.getContext('2d');
  const ctxRough = cRough.getContext('2d');

  const imgMap = ctxMap.createImageData(S, S);
  const imgBump = ctxBump.createImageData(S, S);
  const imgRough = ctxRough.createImageData(S, S);
  const dM = imgMap.data, dB = imgBump.data, dR = imgRough.data;

  const G = 256;
  const stainF = new Float32Array(G * G);
  for (let y = 0; y < G; y++) {
    for (let x = 0; x < G; x++) {
      stainF[y * G + x] = fbm((x / G) * 10, (y / G) * 10, 10, 10, 811, 3);
    }
  }

  for (let y = 0; y < S; y++) {
    const sy = ((y / S) * G) | 0;
    const dy = (y / S) * 2 - 1;
    for (let x = 0; x < S; x++) {
      const sx = ((x / S) * G) | 0;
      const dx = (x / S) * 2 - 1;
      const r = Math.sqrt(dx * dx + dy * dy);
      const st = stainF[sy * G + sx];
      const g1 = hash2(x, y, 863);
      const g2 = hash2(x >> 1, y >> 1, 887);

      // Slab grid variation (16x16 poured concrete slabs)
      const slabX = x >> 6, slabY = y >> 6;
      const slabTone = (hash2(slabX, slabY, 907) - 0.5) * 0.08;

      // Central blast-pad exhaust scorch & weathered tire/water patina
      const scorch = clamp01(1.0 - r * 2.15);
      const scorchAmt = scorch * scorch * (0.34 + 0.14 * st);

      let lum = 0.56 + slabTone + (st - 0.5) * 0.14 + (g1 - 0.5) * 0.09 + (g2 - 0.5) * 0.07 - scorchAmt;
      lum = clamp01(lum);

      let cr = lum * 1.01, cg = lum * 1.00, cb = lum * 0.96;
      let h = clamp01(0.55 + (g1 - 0.5) * 0.24 + (g2 - 0.5) * 0.18 + (st - 0.5) * 0.12);
      let rough = clamp01(0.86 + (g2 - 0.5) * 0.10 + scorch * 0.08 - st * 0.06);

      // Crisp slab expansion joints every 64 px
      const mx = x & 63, my = y & 63;
      if (mx <= 1 || my <= 1) {
        cr *= 0.56; cg *= 0.56; cb *= 0.58;
        h = 0.12;
        rough = 0.97;
      }

      const o = (y * S + x) * 4;
      dM[o] = (clamp01(cr) * 255) | 0;
      dM[o + 1] = (clamp01(cg) * 255) | 0;
      dM[o + 2] = (clamp01(cb) * 255) | 0;
      dM[o + 3] = 255;

      const bv = (clamp01(h) * 255) | 0;
      dB[o] = dB[o + 1] = dB[o + 2] = bv;
      dB[o + 3] = 255;

      const rv = (clamp01(rough) * 255) | 0;
      dR[o] = dR[o + 1] = dR[o + 2] = rv;
      dR[o + 3] = 255;
    }
  }
  ctxMap.putImageData(imgMap, 0, 0);
  ctxBump.putImageData(imgBump, 0, 0);
  ctxRough.putImageData(imgRough, 0, 0);

  // Subtle weathered yellow safety perimeter ring & pad markings
  ctxMap.save();
  ctxMap.strokeStyle = 'rgba(198, 162, 74, 0.34)';
  ctxMap.lineWidth = 4;
  ctxMap.setLineDash([18, 12]);
  ctxMap.beginPath();
  ctxMap.arc(S * 0.5, S * 0.5, S * 0.435, 0, Math.PI * 2);
  ctxMap.stroke();
  ctxMap.strokeStyle = 'rgba(190, 195, 198, 0.22)';
  ctxMap.lineWidth = 2;
  ctxMap.setLineDash([]);
  ctxMap.beginPath();
  ctxMap.arc(S * 0.5, S * 0.5, S * 0.24, 0, Math.PI * 2);
  ctxMap.stroke();
  ctxMap.restore();

  const cfg = (canvas, isColor) => {
    const tex = new THREE.CanvasTexture(canvas);
    tex.wrapS = THREE.ClampToEdgeWrapping;
    tex.wrapT = THREE.ClampToEdgeWrapping;
    tex.minFilter = THREE.LinearMipmapLinearFilter;
    tex.magFilter = THREE.LinearFilter;
    tex.anisotropy = 8;
    tex.generateMipmaps = true;
    if (isColor) tex.colorSpace = THREE.SRGBColorSpace;
    tex.needsUpdate = true;
    return tex;
  };
  return {
    map: cfg(cMap, true),
    bumpMap: cfg(cBump, false),
    roughnessMap: cfg(cRough, false),
  };
}

// ---------------------------------------------------------------------------
// Soft radial ambient-occlusion contact shadow decal (256x256)
// ---------------------------------------------------------------------------
export function createContactShadowTexture() {
  const S = 256;
  const c = makeCanvas(S, S);
  const ctx = c.getContext('2d');
  const g = ctx.createRadialGradient(S * 0.5, S * 0.5, S * 0.04, S * 0.5, S * 0.5, S * 0.5);
  g.addColorStop(0.0, 'rgba(12, 14, 18, 0.68)');
  g.addColorStop(0.42, 'rgba(14, 16, 20, 0.44)');
  g.addColorStop(0.75, 'rgba(16, 18, 22, 0.14)');
  g.addColorStop(1.0, 'rgba(16, 18, 22, 0.0)');
  ctx.fillStyle = g;
  ctx.fillRect(0, 0, S, S);
  const tex = new THREE.CanvasTexture(c);
  tex.minFilter = THREE.LinearMipmapLinearFilter;
  tex.magFilter = THREE.LinearFilter;
  tex.generateMipmaps = true;
  tex.needsUpdate = true;
  return tex;
}

// ---------------------------------------------------------------------------
// Smooth radial horizon alpha feather map (512x512) for seamless pad sea blend
// ---------------------------------------------------------------------------
export function createHorizonFadeAlphaMap() {
  const S = 512;
  const c = makeCanvas(S, S);
  const ctx = c.getContext('2d');
  const img = ctx.createImageData(S, S);
  const d = img.data;
  for (let y = 0; y < S; y++) {
    const ny = (y / (S - 1)) * 2 - 1;
    for (let x = 0; x < S; x++) {
      const nx = (x / (S - 1)) * 2 - 1;
      const r = Math.sqrt(nx * nx + ny * ny);
      const t = clamp01((r - 0.38) / (0.96 - 0.38));
      const a = 1.0 - t * t * (3 - 2 * t);
      const v = (a * a * 255) | 0;
      const o = (y * S + x) * 4;
      d[o] = d[o + 1] = d[o + 2] = v;
      d[o + 3] = 255;
    }
  }
  ctx.putImageData(img, 0, 0);
  const tex = new THREE.CanvasTexture(c);
  tex.wrapS = THREE.ClampToEdgeWrapping;
  tex.wrapT = THREE.ClampToEdgeWrapping;
  tex.minFilter = THREE.LinearMipmapLinearFilter;
  tex.magFilter = THREE.LinearFilter;
  tex.generateMipmaps = true;
  tex.needsUpdate = true;
  return tex;
}
