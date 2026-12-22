// sim_pbr_wear.js
// Procedural PBR surface wear maps for Flight Replay v6 photoreal upgrade.
// Zero dependency ES module. Generates reusable canvas backed textures at startup.
//
// Each generator returns { albedo, normal, roughness, orm } where each entry is a
// canvas (HTMLCanvasElement or OffscreenCanvas). If a Three.js namespace is passed
// as options.THREE, the entries are wrapped in THREE.CanvasTexture instead, with
// sensible defaults (RepeatWrapping, sRGB for albedo, linear for data maps).
//
// UV convention assumed: u wraps around the vehicle circumference, v runs from
// the base (v = 0) to the nose (v = 1). Textures tile seamlessly in u.

const DEFAULT_SIZE = 512;

function makeCanvas(w, h) {
  if (typeof OffscreenCanvas !== 'undefined') return new OffscreenCanvas(w, h);
  if (typeof document !== 'undefined') {
    const c = document.createElement('canvas');
    c.width = w; c.height = h;
    return c;
  }
  throw new Error('sim_pbr_wear: no canvas implementation available');
}

// Deterministic PRNG so maps are identical on every load.
function mulberry32(seed) {
  let a = seed >>> 0;
  return function () {
    a |= 0; a = (a + 0x6D2B79F5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

// Tileable value noise on a lattice that wraps in x.
function makeNoise(seed, periodX, periodY) {
  const rnd = mulberry32(seed);
  const g = new Float32Array(periodX * periodY);
  for (let i = 0; i < g.length; i++) g[i] = rnd();
  const fade = (t) => t * t * (3 - 2 * t);
  return function (x, y) {
    const xi = Math.floor(x), yi = Math.floor(y);
    const xf = x - xi, yf = y - yi;
    const x0 = ((xi % periodX) + periodX) % periodX;
    const x1 = (x0 + 1) % periodX;
    const y0 = Math.min(Math.max(yi, 0), periodY - 1);
    const y1 = Math.min(Math.max(yi + 1, 0), periodY - 1);
    const u = fade(xf), v = fade(yf);
    const a = g[y0 * periodX + x0], b = g[y0 * periodX + x1];
    const c = g[y1 * periodX + x0], d = g[y1 * periodX + x1];
    return (a * (1 - u) + b * u) * (1 - v) + (c * (1 - u) + d * u) * v;
  };
}

function fbm(noises, x, y, octaves = 4) {
  let sum = 0, amp = 0.5, f = 1, norm = 0;
  for (let o = 0; o < octaves; o++) {
    sum += amp * noises[o](x * f, y * f);
    norm += amp; amp *= 0.5; f *= 2;
  }
  return sum / norm;
}

function noiseStack(seed, base) {
  const out = [];
  for (let o = 0; o < 5; o++) out.push(makeNoise(seed + o * 101, base * (1 << o), base * (1 << o)));
  return out;
}

const clamp01 = (v) => (v < 0 ? 0 : v > 1 ? 1 : v);
const smooth = (a, b, x) => { const t = clamp01((x - a) / (b - a)); return t * t * (3 - 2 * t); };

function imageOf(w, h) {
  const c = makeCanvas(w, h);
  const ctx = c.getContext('2d');
  return { canvas: c, ctx, img: ctx.createImageData(w, h) };
}

// Build a tangent space normal map from a height field (tileable in x).
function normalFromHeight(height, w, h, strength) {
  const { canvas, ctx, img } = imageOf(w, h);
  const d = img.data;
  for (let y = 0; y < h; y++) {
    const ym = Math.max(0, y - 1), yp = Math.min(h - 1, y + 1);
    for (let x = 0; x < w; x++) {
      const xm = (x - 1 + w) % w, xp = (x + 1) % w;
      const dx = (height[y * w + xp] - height[y * w + xm]) * strength;
      const dy = (height[yp * w + x] - height[ym * w + x]) * strength;
      let nx = -dx, ny = -dy, nz = 1;
      const len = Math.hypot(nx, ny, nz);
      nx /= len; ny /= len; nz /= len;
      const i = (y * w + x) * 4;
      d[i] = Math.round((nx * 0.5 + 0.5) * 255);
      d[i + 1] = Math.round((ny * 0.5 + 0.5) * 255);
      d[i + 2] = Math.round((nz * 0.5 + 0.5) * 255);
      d[i + 3] = 255;
    }
  }
  ctx.putImageData(img, 0, 0);
  return canvas;
}

function grayCanvas(values, w, h) {
  const { canvas, ctx, img } = imageOf(w, h);
  const d = img.data;
  for (let i = 0; i < w * h; i++) {
    const v = Math.round(clamp01(values[i]) * 255);
    d[i * 4] = v; d[i * 4 + 1] = v; d[i * 4 + 2] = v; d[i * 4 + 3] = 255;
  }
  ctx.putImageData(img, 0, 0);
  return canvas;
}

function rgbCanvas(rgb, w, h) {
  const { canvas, ctx, img } = imageOf(w, h);
  const d = img.data;
  for (let i = 0; i < w * h; i++) {
    d[i * 4] = Math.round(clamp01(rgb[i * 3]) * 255);
    d[i * 4 + 1] = Math.round(clamp01(rgb[i * 3 + 1]) * 255);
    d[i * 4 + 2] = Math.round(clamp01(rgb[i * 3 + 2]) * 255);
    d[i * 4 + 3] = 255;
  }
  ctx.putImageData(img, 0, 0);
  return canvas;
}

// ORM packing: R = ambient occlusion, G = roughness, B = metalness.
function ormCanvas(ao, rough, metal, w, h) {
  const rgb = new Float32Array(w * h * 3);
  for (let i = 0; i < w * h; i++) {
    rgb[i * 3] = ao ? ao[i] : 1;
    rgb[i * 3 + 1] = rough[i];
    rgb[i * 3 + 2] = typeof metal === 'number' ? metal : metal[i];
  }
  return rgbCanvas(rgb, w, h);
}

function wrap(result, THREE, repeat) {
  if (!THREE || !THREE.CanvasTexture) return result;
  const out = {};
  for (const k of Object.keys(result)) {
    const t = new THREE.CanvasTexture(result[k]);
    if (THREE.RepeatWrapping) { t.wrapS = THREE.RepeatWrapping; t.wrapT = THREE.RepeatWrapping; }
    if (repeat) t.repeat.set(repeat[0], repeat[1]);
    if (k === 'albedo' && THREE.SRGBColorSpace) t.colorSpace = THREE.SRGBColorSpace;
    t.needsUpdate = true;
    out[k] = t;
  }
  out.canvases = result;
  return out;
}

// ---------------------------------------------------------------------------
// Starship stainless steel: ring weld seams, vertical panel variation,
// brushed micro grain, cryo frost band roughness.
// ---------------------------------------------------------------------------
export function createStarshipSteelMaps(options = {}) {
  const w = options.size || DEFAULT_SIZE, h = options.size || DEFAULT_SIZE;
  const seed = options.seed || 1337;
  const rings = options.ringCount || 18;      // horizontal weld seams along the barrel
  const panels = options.panelCount || 12;    // vertical panel seams around the barrel
  const n1 = noiseStack(seed, 4);
  const n2 = noiseStack(seed + 77, 8);
  const rnd = mulberry32(seed + 5);
  const panelTint = [];
  for (let p = 0; p < panels; p++) panelTint.push((rnd() - 0.5) * 0.06);
  const ringJitter = [];
  for (let r = 0; r <= rings; r++) ringJitter.push((rnd() - 0.5) * 0.004);

  const height = new Float32Array(w * h);
  const rough = new Float32Array(w * h);
  const alb = new Float32Array(w * h * 3);
  const ao = new Float32Array(w * h);

  for (let y = 0; y < h; y++) {
    const v = (y + 0.5) / h;
    // ring seam distance
    const rf = v * rings;
    const rIdx = Math.round(rf);
    const rDist = Math.abs(rf - rIdx) / rings - (ringJitter[Math.min(rIdx, rings)] || 0);
    const ringSeam = 1 - smooth(0.0015, 0.006, Math.abs(rDist));
    // cryo frost bands: frost collects near lower barrel and below ring seams
    const frostBand = (1 - smooth(0.15, 0.55, v)) * 0.6 + ringSeam * 0.2;
    for (let x = 0; x < w; x++) {
      const u = (x + 0.5) / w;
      const pf = u * panels;
      const pDist = Math.abs(pf - Math.round(pf)) / panels;
      const panelSeam = 1 - smooth(0.001, 0.004, pDist);
      const panel = Math.floor(pf + 0.5) % panels;
      // brushed grain: stretched horizontally
      const brush = fbm(n2, u * 60, v * 6, 3) - 0.5;
      const blotch = fbm(n1, u * 3, v * 3, 4) - 0.5;
      const i = y * w + x;
      height[i] = 0.5 + brush * 0.08 + blotch * 0.05 - ringSeam * 0.35 - panelSeam * 0.25;
      const base = 0.74 + panelTint[panel] + blotch * 0.05 + brush * 0.03;
      const frost = frostBand * (0.5 + 0.5 * fbm(n2, u * 5, v * 5, 3));
      const shade = base - ringSeam * 0.10 - panelSeam * 0.06 + frost * 0.10;
      alb[i * 3] = shade * 0.98;
      alb[i * 3 + 1] = shade * 0.99;
      alb[i * 3 + 2] = shade * 1.0;
      // steel roughness low, frost raises it, seams slightly rougher
      rough[i] = clamp01(0.28 + brush * 0.06 + blotch * 0.08 + frost * 0.35 + ringSeam * 0.12 + panelSeam * 0.08);
      ao[i] = clamp01(1 - ringSeam * 0.25 - panelSeam * 0.18);
    }
  }
  const result = {
    albedo: rgbCanvas(alb, w, h),
    normal: normalFromHeight(height, w, h, 2.2),
    roughness: grayCanvas(rough, w, h),
    orm: ormCanvas(ao, rough, 0.95, w, h),
  };
  return wrap(result, options.THREE, options.repeat);
}

// ---------------------------------------------------------------------------
// Starship TPS heat shield: hexagonal black ceramic tile grid.
// ---------------------------------------------------------------------------
export function createStarshipTileMaps(options = {}) {
  const w = options.size || DEFAULT_SIZE, h = options.size || DEFAULT_SIZE;
  const seed = options.seed || 4242;
  const cols = options.tileColumns || 152; // BH-100: dense real-world S42 hex TPS tile density
  const n1 = noiseStack(seed, 8);
  const rnd = mulberry32(seed + 9);
  const sx = 1 / cols;
  const sy = sx * Math.sqrt(3) / 2;
  const rows = Math.max(1, Math.round(1 / sy));
  const syf = 1 / rows;
  const tileTone = new Map();
  function tone(a, b) {
    const key = a + ',' + b;
    if (!tileTone.has(key)) {
      const r = rnd();
      tileTone.set(key, r < 0.012 ? (0.045 + rnd() * 0.035) : (rnd() - 0.5) * 0.028);
    }
    return tileTone.get(key);
  }
  const height = new Float32Array(w * h);
  const rough = new Float32Array(w * h);
  const alb = new Float32Array(w * h * 3);
  const ao = new Float32Array(w * h);

  const SQ3_2 = 0.86602540378;
  for (let y = 0; y < h; y++) {
    const v = (y + 0.5) / h;
    for (let x = 0; x < w; x++) {
      const u = (x + 0.5) / w;
      let bestHex = 1e9, bid = null;
      const ry = Math.round(v / syf);
      for (let j = ry - 1; j <= ry + 1; j++) {
        const cy = j * syf;
        const offset = (((j % 2) + 2) % 2) * 0.5;
        const rx = Math.round(u / sx - offset);
        for (let i2 = rx - 1; i2 <= rx + 1; i2++) {
          const cx = (i2 + offset) * sx;
          let dx = u - cx; dx -= Math.round(dx);
          const dy = v - cy;
          const ax = Math.abs(dx), ay = Math.abs(dy);
          const hd = Math.max(ax, ax * 0.5 + ay * SQ3_2);
          if (hd < bestHex) { bestHex = hd; bid = [((i2 % cols) + cols) % cols, j]; }
        }
      }
      const normDist = bestHex / (sx * 0.5);
      const gap = smooth(0.88, 0.965, normDist);
      const bevel = smooth(0.79, 0.90, normDist) * (1.0 - gap);
      const t = tone(bid[0], bid[1]);
      const grain = fbm(n1, u * 36, v * 36, 3) - 0.5;
      const i = y * w + x;
      height[i] = 0.72 - bevel * 0.16 - gap * 0.45 + grain * 0.02;
      const tileBase = clamp01(0.036 + t + grain * 0.014);
      const gapBase = 0.016 + grain * 0.008;
      const col = tileBase * (1 - gap) + gapBase * gap + bevel * 0.026;
      alb[i * 3] = clamp01(col * 0.98);
      alb[i * 3 + 1] = clamp01(col * 0.99);
      alb[i * 3 + 2] = clamp01(col * 1.03);
      rough[i] = clamp01((0.68 + t * 0.25 + grain * 0.05) * (1 - gap) + 0.86 * gap - bevel * 0.08);
      ao[i] = clamp01(1 - gap * 0.45);
    }
  }
  const result = {
    albedo: rgbCanvas(alb, w, h),
    normal: normalFromHeight(height, w, h, 2.4),
    roughness: grayCanvas(rough, w, h),
    orm: ormCanvas(ao, rough, 0.07, w, h),
  };
  return wrap(result, options.THREE, options.repeat);
}

// ---------------------------------------------------------------------------
// Unified Starship S42 upper hull: single mesh texture combining dense
// matte-black hex TPS heat shield on the windward half, dark transition band
// with vent ports, upright onboard-readable DON'T PANIC / S42 plate, subtle
// brushed stainless steel weld rings, and cryo frost band (BH-100).
// ---------------------------------------------------------------------------
export function createStarshipHullMaps(options = {}) {
  const w = options.hullSize || 1536, h = options.hullSize || 1536;
  const seed = options.seed || 4288;
  const cols = options.tileColumns || 136;
  const withDecal = options.withDecal !== false;
  const n1 = noiseStack(seed, 8);
  const n2 = noiseStack(seed + 19, 16);
  const rnd = mulberry32(seed + 7);
  const sx = 1 / cols;
  const sy = sx * Math.sqrt(3) / 2;
  const rows = Math.max(1, Math.round(1 / sy));
  const syf = 1 / rows;
  const tileTone = new Map();
  function tone(a, b) {
    const key = a + ',' + b;
    if (!tileTone.has(key)) {
      const r = rnd();
      tileTone.set(key, r < 0.012 ? (0.045 + rnd() * 0.035) : (rnd() - 0.5) * 0.028);
    }
    return tileTone.get(key);
  }
  const height = new Float32Array(w * h);
  const rough = new Float32Array(w * h);
  const metal = new Float32Array(w * h);
  const alb = new Float32Array(w * h * 3);
  const SQ3_2 = 0.86602540378;
  const ringCount = 16;

  for (let y = 0; y < h; y++) {
    const v = 1.0 - (y + 0.5) / h;
    const bandLo = 0.12;
    const bandHi = 0.62;
    const rf = v * ringCount;
    const ringDist = Math.abs(rf - Math.round(rf)) / ringCount;
    const ringSeam = 1.0 - smooth(0.0007, 0.0020, ringDist);
    // Bright white-silver cryogenic LOX/CH4 frost band on mid-aft stainless barrel
    const frostEnv = smooth(0.14, 0.24, v) * (1.0 - smooth(0.46, 0.58, v));

    for (let x = 0; x < w; x++) {
      const u = (x + 0.5) / w;
      let bestHex = 1e9, bid = null, bestCx = 0;
      const ry = Math.round(v / syf);
      for (let j = ry - 1; j <= ry + 1; j++) {
        const cy = j * syf;
        const offset = (((j % 2) + 2) % 2) * 0.5;
        const rx = Math.round(u / sx - offset);
        for (let i2 = rx - 1; i2 <= rx + 1; i2++) {
          const cx = (i2 + offset) * sx;
          let dx = u - cx; dx -= Math.round(dx);
          const dy = v - cy;
          const ax = Math.abs(dx), ay = Math.abs(dy);
          const hd = Math.max(ax, ax * 0.5 + ay * SQ3_2);
          if (hd < bestHex) {
            bestHex = hd;
            bid = [((i2 % cols) + cols) % cols, j];
            bestCx = ((cx % 1) + 1) % 1;
          }
        }
      }
      const isTile = bestCx >= bandLo && bestCx <= bandHi;
      const i = y * w + x;
      const grain = fbm(n1, u * 32, v * 32, 3) - 0.5;

      if (isTile) {
        const normDist = bestHex / (sx * 0.5);
        const gap = smooth(0.88, 0.965, normDist);
        const bevel = smooth(0.79, 0.90, normDist) * (1.0 - gap);
        const t = tone(bid[0], bid[1]);
        height[i] = 0.74 - bevel * 0.16 - gap * 0.44 + grain * 0.02;
        const tileBase = clamp01(0.036 + t + grain * 0.014);
        const gapBase = 0.016 + grain * 0.008;
        const col = tileBase * (1 - gap) + gapBase * gap + bevel * 0.028;
        alb[i * 3] = clamp01(col * 0.98);
        alb[i * 3 + 1] = clamp01(col * 0.99);
        alb[i * 3 + 2] = clamp01(col * 1.03);
        rough[i] = clamp01((0.68 + t * 0.25 + grain * 0.05) * (1 - gap) + 0.86 * gap - bevel * 0.08);
        metal[i] = clamp01(0.07 * (1 - gap) + 0.04 * gap);
      } else {
        const vf = u * 18;
        const vSeam = 1.0 - smooth(0.0008, 0.0022, Math.abs(vf - Math.round(vf)) / 18);
        const brush = (fbm(n2, u * 96, v * 12, 3) - 0.5) * 0.055;
        const blotch = (fbm(n1, u * 8, v * 8, 3) - 0.5) * 0.065;
        const seam = Math.max(ringSeam, vSeam * 0.45);
        const dHi = u >= bandHi - 0.012 ? Math.max(0, u - bandHi) : 1.0;
        const dLo = u <= bandLo + 0.012 ? Math.max(0, bandLo - u) : 1.0;
        const edgeDist = Math.min(dHi, dLo);
        // Subtle copper/rust thermal seal right at TPS boundary
        const sealEdge = 1.0 - smooth(0.0, 0.0045, edgeDist);
        // Dark charcoal heat-affected side band adjacent to TPS (matches real Ship 42 hull)
        const darkSide = 1.0 - smooth(0.040, 0.048, edgeDist);
        const frost = withDecal ? frostEnv * (1.0 - darkSide) * (0.65 + 0.35 * fbm(n2, u * 14, v * 14, 3)) : 0;

        const steelBase = clamp01(0.64 + brush * 1.2 + blotch * 1.3 - seam * 0.085);
        const darkBase = clamp01(0.115 + brush * 0.5 + blotch * 0.4 - seam * 0.03);
        const base = steelBase * (1 - darkSide) + darkBase * darkSide;
        const withFrost = base * (1 - frost * 0.55) + 0.94 * (frost * 0.55);

        alb[i * 3] = clamp01(withFrost * 0.98 + sealEdge * 0.14);
        alb[i * 3 + 1] = clamp01(withFrost * 0.99 + sealEdge * 0.06);
        alb[i * 3 + 2] = clamp01(withFrost * 1.02 + sealEdge * 0.02);
        height[i] = 0.50 - seam * 0.09 + brush * 0.12;
        rough[i] = clamp01((0.34 + Math.abs(blotch) * 0.70) * (1 - darkSide) + 0.58 * darkSide + seam * 0.18 + frost * 0.48);
        metal[i] = clamp01(0.78 * (1 - darkSide) * (1 - frost * 0.7) + 0.30 * darkSide - seam * 0.12);
      }
    }
  }

  const albCanvas = rgbCanvas(alb, w, h);
  if (withDecal) {
    const ctx = albCanvas.getContext('2d');
    // BH-100: On real Ship 42, DON'T PANIC sits upright above S42 when viewed from the
    // onboard camera looking aft (nose = left = -y on canvas, tail = right = +y on canvas).
    // Rotating +PI/2 on the u=0.665 side aligns text left-to-right along +y (nose to tail)
    // and top-to-bottom along -x (leeward steel down toward windward TPS).
    const drawOnboardDecal = (uCenter, rotSign) => {
      const cx = Math.round(w * uCenter);
      const cy = Math.round(h * 0.125);
      // In rotated text coordinates: boxW runs nose-to-tail (along y), boxH runs across circumference (along x)
      const boxW = Math.round(h * 0.102);
      const boxH = Math.round(w * 0.042);
      ctx.save();
      ctx.translate(cx, cy);
      ctx.rotate(rotSign * Math.PI * 0.5);
      // Light brushed silver-grey rectangular plate matching real Ship 42 webcast
      ctx.fillStyle = 'rgba(148, 156, 166, 0.90)';
      ctx.fillRect(-boxW * 0.5, -boxH * 0.5, boxW, boxH);
      ctx.strokeStyle = 'rgba(55, 62, 70, 0.55)';
      ctx.lineWidth = Math.max(2, Math.round(boxH * 0.025));
      ctx.strokeRect(-boxW * 0.5, -boxH * 0.5, boxW, boxH);
      ctx.textAlign = 'center';
      ctx.textBaseline = 'middle';
      ctx.lineJoin = 'round';
      const drawTxt = (txt, ty, fontPx, weight) => {
        ctx.font = weight + ' ' + fontPx + 'px "Arial Black", Impact, Arial, sans-serif';
        ctx.strokeStyle = 'rgba(20, 24, 30, 0.45)';
        ctx.lineWidth = Math.max(1.5, Math.round(fontPx * 0.06));
        ctx.strokeText(txt, 0, ty);
        ctx.fillStyle = '#f8fafc';
        ctx.fillText(txt, 0, ty);
      };
      drawTxt("DON'T PANIC", -boxH * 0.27, Math.round(boxH * 0.22), '800');
      drawTxt((options && options.shipDecal) || 'S42', boxH * 0.16, Math.round(boxH * 0.62), '900');
      ctx.restore();

      // Two small dark oval RCS/vent ports on the dark charcoal band just aft of the decal
      ctx.save();
      const portU = uCenter - rotSign * 0.024;
      for (const dyPort of [0.275, 0.298]) {
        ctx.beginPath();
        ctx.ellipse(Math.round(w * portU), Math.round(h * dyPort), Math.round(w * 0.0045), Math.round(h * 0.0075), 0, 0, Math.PI * 2);
        ctx.fillStyle = '#07090d';
        ctx.fill();
        ctx.strokeStyle = 'rgba(130, 140, 152, 0.55)';
        ctx.lineWidth = 2;
        ctx.stroke();
      }
      ctx.restore();

      // Slightly raise roughness and lower metalness over the painted decal plate so it stays legible in sunlight
      const x0 = Math.max(0, Math.round(cx - boxH * 0.55));
      const x1 = Math.min(w - 1, Math.round(cx + boxH * 0.55));
      const y0 = Math.max(0, Math.round(cy - boxW * 0.55));
      const y1 = Math.min(h - 1, Math.round(cy + boxW * 0.55));
      for (let yy = y0; yy <= y1; yy++) {
        for (let xx = x0; xx <= x1; xx++) {
          const idx = yy * w + xx;
          rough[idx] = 0.48;
          metal[idx] = 0.28;
        }
      }
    };
    drawOnboardDecal(0.658, 1);
    drawOnboardDecal(0.072, -1);
  }

  const result = {
    albedo: albCanvas,
    normal: normalFromHeight(height, w, h, 2.2),
    roughness: grayCanvas(rough, w, h),
    metalness: grayCanvas(metal, w, h),
  };
  return wrap(result, options.THREE, options.repeat);
}

export function createFalcon9Maps(options = {}) {
  const w = options.size || DEFAULT_SIZE, h = options.size || DEFAULT_SIZE;
  const seed = options.seed || 9001;
  const stringers = options.stringerCount || 36;
  const interstageStart = options.interstageStart != null ? options.interstageStart : 0.86;
  const n1 = noiseStack(seed, 4);
  const n2 = noiseStack(seed + 31, 16);
  const height = new Float32Array(w * h);
  const rough = new Float32Array(w * h);
  const alb = new Float32Array(w * h * 3);
  const ao = new Float32Array(w * h);
  const metal = new Float32Array(w * h);

  for (let y = 0; y < h; y++) {
    const v = (y + 0.5) / h;
    const inter = smooth(interstageStart - 0.01, interstageStart + 0.01, v);
    // soot strongest at base, fading upward, streaky
    const sootBase = 1 - smooth(0.02, 0.45, v);
    for (let x = 0; x < w; x++) {
      const u = (x + 0.5) / w;
      const i = y * w + x;
      const streak = fbm(n1, u * 12, v * 1.5, 4);
      const soot = clamp01(sootBase * (0.55 + 0.7 * streak)) * (1 - inter);
      // stringers: vertical lines
      const sf = u * stringers;
      const sDist = Math.abs(sf - Math.round(sf)) / stringers;
      const stringer = (1 - smooth(0.0015, 0.004, sDist)) * (1 - inter);
      // rivets along stringers, spaced vertically
      const rv = v * stringers * 2.2;
      const rDist = Math.abs(rv - Math.round(rv));
      const rivet = stringer * (1 - smooth(0.12, 0.25, rDist));
      // carbon weave: small checker of alternating tow directions
      const weaveU = Math.floor(u * w / 6), weaveV = Math.floor(v * h / 6);
      const weave = ((weaveU + weaveV) % 2 === 0) ? 1 : -1;
      const tow = weave > 0 ? Math.sin(v * h * 1.6) : Math.sin(u * w * 1.6);
      const grain = fbm(n2, u * 30, v * 30, 2) - 0.5;

      const white = 0.86 + grain * 0.03 - stringer * 0.05;
      const sootCol = 0.16 + streak * 0.08;
      let r = white * (1 - soot) + sootCol * soot;
      let g = white * (1 - soot) + sootCol * 0.95 * soot;
      let b = white * (1 - soot) + sootCol * 0.9 * soot;
      // interstage carbon: dark grey with weave sheen
      const carbon = 0.10 + tow * 0.025 + grain * 0.02;
      r = r * (1 - inter) + carbon * inter;
      g = g * (1 - inter) + carbon * inter;
      b = b * (1 - inter) + (carbon * 1.05) * inter;
      alb[i * 3] = r; alb[i * 3 + 1] = g; alb[i * 3 + 2] = b;

      height[i] = 0.5 + stringer * 0.12 + rivet * 0.25 + (inter ? tow * 0.08 : 0) + grain * 0.02 - soot * 0.0;
      const roughBooster = 0.42 + soot * 0.35 + stringer * 0.05 + grain * 0.04;
      const roughCarbon = 0.38 + tow * 0.06 + grain * 0.05;
      rough[i] = clamp01(roughBooster * (1 - inter) + roughCarbon * inter);
      ao[i] = clamp01(1 - stringer * 0.1);
      metal[i] = 0.05 * (1 - inter) + 0.1 * inter;
    }
  }
  const result = {
    albedo: rgbCanvas(alb, w, h),
    normal: normalFromHeight(height, w, h, 2.4),
    roughness: grayCanvas(rough, w, h),
    orm: ormCanvas(ao, rough, metal, w, h),
  };
  return wrap(result, options.THREE, options.repeat);
}

// ---------------------------------------------------------------------------
// Launch mount and tank farm steel: weathered painted steel, weld ribs,
// grime near the base.
// ---------------------------------------------------------------------------
export function createPadSteelMaps(options = {}) {
  const w = options.size || DEFAULT_SIZE, h = options.size || DEFAULT_SIZE;
  const seed = options.seed || 2026;
  const ribs = options.ribCount || 8;
  const paint = options.paintColor || [0.82, 0.83, 0.82];
  const n1 = noiseStack(seed, 4);
  const n2 = noiseStack(seed + 57, 16);
  const height = new Float32Array(w * h);
  const rough = new Float32Array(w * h);
  const alb = new Float32Array(w * h * 3);
  const ao = new Float32Array(w * h);

  for (let y = 0; y < h; y++) {
    const v = (y + 0.5) / h;
    const grimeBase = 1 - smooth(0.0, 0.35, v);
    const rf = v * ribs;
    const ribDist = Math.abs(rf - Math.round(rf)) / ribs;
    const rib = 1 - smooth(0.004, 0.012, ribDist);
    for (let x = 0; x < w; x++) {
      const u = (x + 0.5) / w;
      const i = y * w + x;
      const weather = fbm(n1, u * 4, v * 4, 5);
      const fine = fbm(n2, u * 24, v * 24, 3) - 0.5;
      // rust and chipped paint patches
      const chip = smooth(0.62, 0.72, weather + fine * 0.3);
      const streak = fbm(n1, u * 18, v * 2, 3);
      const grime = clamp01(grimeBase * (0.5 + streak) + smooth(0.55, 0.8, streak) * 0.25 * (1 - v));
      const rust = chip * 0.8;
      let r = paint[0] * (0.92 + fine * 0.08);
      let g = paint[1] * (0.92 + fine * 0.08);
      let b = paint[2] * (0.92 + fine * 0.08);
      r = r * (1 - rust) + 0.40 * rust;
      g = g * (1 - rust) + 0.22 * rust;
      b = b * (1 - rust) + 0.12 * rust;
      const dirt = grime * 0.55;
      r = r * (1 - dirt) + 0.20 * dirt;
      g = g * (1 - dirt) + 0.18 * dirt;
      b = b * (1 - dirt) + 0.15 * dirt;
      r *= 1 - rib * 0.12; g *= 1 - rib * 0.12; b *= 1 - rib * 0.12;
      alb[i * 3] = r; alb[i * 3 + 1] = g; alb[i * 3 + 2] = b;
      height[i] = 0.5 + rib * 0.4 + fine * 0.05 - chip * 0.06;
      rough[i] = clamp01(0.48 + chip * 0.3 + grime * 0.25 + fine * 0.05);
      ao[i] = clamp01(1 - rib * 0.12 - grime * 0.15);
    }
  }
  const result = {
    albedo: rgbCanvas(alb, w, h),
    normal: normalFromHeight(height, w, h, 2.0),
    roughness: grayCanvas(rough, w, h),
    orm: ormCanvas(ao, rough, 0.15, w, h),
  };
  return wrap(result, options.THREE, options.repeat);
}

// Generate all sets at once. Returns { starshipSteel, starshipTiles, falcon9, padSteel }.
export function createAllWearMaps(options = {}) {
  return {
    starshipSteel: createStarshipSteelMaps(options),
    starshipTiles: createStarshipTileMaps(options),
    starshipHull: createStarshipHullMaps(options),
    starshipNoseHull: createStarshipHullMaps({ ...options, withDecal: true }),
    falcon9: createFalcon9Maps(options),
    padSteel: createPadSteelMaps(options),
  };
}

export default createAllWearMaps;
