
import re
p='/workspace/bh94/site/'
# ---- sim_textures.js: cumulus textures
s=open(p+'sim_textures.js').read()
add = '''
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
'''
i=s.index('export function createSoftParticleTexture')
s=s[:i]+add.lstrip('\n')+'\n'+s[i:]
open(p+'sim_textures.js','w').write(s)

# ---- sim_vehicles.js
v=open(p+'sim_vehicles.js').read()
v=v.replace("  createSoftParticleTexture,\n","  createSoftParticleTexture,\n  createCumulusTextures,\n",1)
v=v.replace("      soft: createSoftParticleTexture(),\n","      soft: createSoftParticleTexture(),\n      cumulus: createCumulusTextures(4),\n",1)
# steam materials
def rep(old,new,cnt=1):
    global v
    assert v.count(old)>=1, old
    v=v.replace(old,new,cnt)
rep("""  const tex = getTextures().soft;
  const R = dim.radius;
  const H = dim.totalH;

  // 24 directional""","""  const tex = getTextures().soft;
  const cum = getTextures().cumulus;
  const R = dim.radius;
  const H = dim.totalH;

  // 24 directional""")
rep("const N_PERIM = 36;","const N_PERIM = 56;")
for col in ("0xdbe2ea","0xd8dfe8","0xc8b294"):
    rep("      map: tex,\n      color: %s,"%col, "      map: cum[%d %% cum.length],\n      color: %s,\n      rotation: 0,"%({"0xdbe2ea":0,"0xd8dfe8":1,"0xc8b294":2}[col],col) if False else "      map: cum[(i + %d) %% cum.length],\n      color: %s,"%({"0xdbe2ea":0,"0xd8dfe8":1,"0xc8b294":2}[col],col))
# rotation per puff: set after sprite creation for these three loops
rep("    const side = i % 2 === 0 ? 1 : -1;","    mat.rotation = ((i * 2.399) % 6.283);\n    const side = i % 2 === 0 ? 1 : -1;")
rep("    const a = (i / N_PERIM) * Math.PI * 2 + (i % 3) * 0.29;","    mat.rotation = ((i * 1.713) % 6.283);\n    const a = (i / N_PERIM) * Math.PI * 2 + (i % 3) * 0.29;")
rep("    const a = (i / N_DUST) * Math.PI * 2 + (i % 5) * 0.19;","    mat.rotation = ((i * 0.917) % 6.283);\n    const a = (i / N_DUST) * Math.PI * 2 + (i % 5) * 0.19;")
# column puffs
rep("  // Liftoff trench flame: dense overlapping","""  // BH-94: tall rising sunlit liftoff smoke column that climbs and drifts downwind after ignition (T-2 to T+26)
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

  // Liftoff trench flame: dense overlapping""")
# update branches
rep("""        if (p.kind === 'trench') {""","""        if (p.kind === 'column') {
          const age = (t - p.tb) / p.life;
          if (age <= 0 || age >= 1) { p.mat.opacity = 0; p.sp.visible = false; continue; }
          p.sp.visible = true;
          const rise = Math.pow(age, 0.72);
          const swirl = Math.sin(p.tb * 1.7 + age * 4.6);
          const lateral = H * (-0.95 * rise) + R * (p.j1 * 7.0 * (0.4 + age) + swirl * 2.2 * age);
          const depth = H * (-0.22 * rise) + R * (p.j2 * 7.0 * (0.4 + age));
          p.sp.position.set(lateral, H * (0.05 + 2.55 * rise), depth);
          const sc = R * (6.8 + 13.5 * Math.sqrt(age)) * p.sz;
          p.sp.scale.set(sc * 1.1, sc * 0.98, 1);
          const warm = Math.pow(1 - age, 2.2) * 0.85;
          const k = (0.62 + 0.52 * dayMul) * (1 - 0.18 * age);
          p.mat.color.setRGB(k * (1.0 + 0.12 * warm), k * (0.96 - 0.10 * warm), k * (0.90 - 0.30 * warm));
          p.mat.opacity = smooth(-1.6, 0.6, t) * smooth(0.0, 0.10, age) * (1 - smooth(0.55, 1.0, age)) * 0.80;
          continue;
        }
        if (p.kind === 'trench') {""")
rep("(0.54 - 0.14 * age) * steamThin","(0.80 - 0.20 * age) * steamThin")
rep("p.mat.opacity = env * Math.sin(age * Math.PI) * 0.44 * steamThin;","p.mat.opacity = env * Math.sin(age * Math.PI) * 0.52 * steamThin;")
rep("p.mat.opacity = env * Math.sin(age * Math.PI) * 0.42 * steamThin;","p.mat.opacity = env * Math.sin(age * Math.PI) * 0.70 * steamThin;")
# brighter sunlit colors for trench and perim
rep("""            (0.92 * dayMul) + (1.0 - 0.92 * dayMul) * warm,
            (0.89 * dayMul) + (0.64 - 0.89 * dayMul) * warm,
            (0.84 * dayMul) + (0.28 - 0.84 * dayMul) * warm""","""            (1.12 * dayMul) + (1.0 - 1.12 * dayMul) * warm,
            (1.07 * dayMul) + (0.64 - 1.07 * dayMul) * warm,
            (0.97 * dayMul) + (0.28 - 0.97 * dayMul) * warm""")
rep("""            (0.90 * dayMul) + (1.0 - 0.90 * dayMul) * warm,
            (0.88 * dayMul) + (0.62 - 0.88 * dayMul) * warm,
            (0.84 * dayMul) + (0.26 - 0.84 * dayMul) * warm""","""            (1.12 * dayMul) + (1.0 - 1.12 * dayMul) * warm,
            (1.07 * dayMul) + (0.62 - 1.07 * dayMul) * warm,
            (0.97 * dayMul) + (0.26 - 0.97 * dayMul) * warm""")
open(p+'sim_vehicles.js','w').write(v)
print("ok")

