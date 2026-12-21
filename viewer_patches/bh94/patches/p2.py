
p='/workspace/bh94/site/'
# ---------- sim_shaders.js plume landing burn grade
s=open(p+'sim_shaders.js').read()
def rs(old,new):
    global s
    assert old in s, old
    s=s.replace(old,new,1)
rs("uniform float uOpacity;\nvarying vec2 vUv;\nvarying vec3 vNormalV;\nvarying vec3 vViewDir;\nvarying vec3 vAxisV;","uniform float uOpacity;\nuniform float uLand;\nvarying vec2 vUv;\nvarying vec3 vNormalV;\nvarying vec3 vViewDir;\nvarying vec3 vAxisV;")
rs("  col = mix(col, hotWhite, clamp(core * core * 1.35, 0.0, 1.0));\n  col += diamondCol * diamonds * 1.4;\n\n  float nozzleCore = smoothstep(0.76, 0.99, y) * radial;\n  col += hotWhite * nozzleCore * mix(0.85, 0.45, vac);\n",
"""  float landK = clamp(uLand, 0.0, 1.0);
  col = mix(col, hotWhite, clamp(core * core * 1.35, 0.0, 1.0) * (1.0 - 0.80 * landK));
  col += diamondCol * diamonds * 1.4;

  // BH-94: landing burn grade. Translucent blue-violet core inside an orange shear sheath, with mach diamonds repeating along the whole short jet.
  float phL = (y - 0.28) * 15.0;
  float cellL = abs(fract(phL) - 0.5) * 2.0;
  float pinchL = pow(clamp(1.0 - cellL, 0.0, 1.0), 3.4);
  float zoneL = smoothstep(0.28, 0.42, y) * (1.0 - smoothstep(0.97, 0.995, y));
  float diaL = pinchL * zoneL * pow(clamp(ndv, 0.0, 1.0), 2.2) * (0.80 + 0.20 * sin(t * 51.0 + y * 40.0));
  vec3 landCore = vec3(0.50, 0.64, 1.0);
  vec3 landOuter = vec3(1.0, 0.46, 0.15);
  vec3 landCol = mix(landOuter, landCore, clamp(core * 1.35, 0.0, 1.0));
  col = mix(col, landCol, landK * 0.92);
  col += vec3(0.62, 0.78, 1.0) * diaL * landK * 1.5;

  float nozzleCore = smoothstep(0.76, 0.99, y) * radial;
  col += hotWhite * nozzleCore * mix(0.85, 0.45, vac) * (1.0 - 0.72 * landK);
""")
rs("  alpha *= mix(1.0, 0.18, vac);\n  alpha *= uOpacity;","  alpha *= mix(1.0, 0.18, vac);\n  alpha += diaL * landK * 0.22;\n  alpha *= mix(1.0, 0.66, landK);\n  alpha *= uOpacity;")
rs("      uOpacity: { value: 1.0 },\n      uPlumeTint: PLUME_GRADE.tint","      uOpacity: { value: 1.0 },\n      uLand: { value: 0.0 },\n      uPlumeTint: PLUME_GRADE.tint")
open(p+'sim_shaders.js','w').write(s)

# ---------- sim_vehicles.js
v=open(p+'sim_vehicles.js').read()
def rv(old,new):
    global v
    assert old in v, old
    v=v.replace(old,new,1)
rv("        if (item.uniforms.uOpacity) item.uniforms.uOpacity.value = sOp;","        if (item.uniforms.uOpacity) item.uniforms.uOpacity.value = sOp;\n        if (item.uniforms.uLand) item.uniforms.uLand.value = shape && isNum(shape.land) ? shape.land : 0;")
# splash cloud rewrite
i=v.index("// BH-88: booster ocean-splashdown billowing steam/spray cloud")
j=v.index("export class SimVehicleRig")
new = r'''// BH-88/BH-94: booster ocean-splashdown spray. Low wide white spray mound that touches the sea, a tall turbulent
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
  const N_BASE = 40;
  for (let i = 0; i < N_BASE; i++) {
    const { sp, mat } = mk(0xf4f7fa, 3.2, i);
    const a = (i / N_BASE) * Math.PI * 2 + (i % 5) * 0.21;
    const radFrac = 0.10 + ((i * 7) % 13) / 13 * 0.90;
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
      const lit = 0.58 + 0.42 * clamp(dayFactor, 0, 1);
      const mound = H * (0.55 + 1.55 * grow);
      const colH = H * (0.55 + 1.15 * grow);

      for (const p of puffs) {
        const sw = Math.sin(dtSplash * 0.45 + p.phase * 6.28);
        if (p.kind === 'base') {
          const r = mound * p.radFrac * (0.92 + 0.10 * sw);
          const s = H * p.sz * (0.40 + 0.46 * grow);
          p.sp.scale.set(s * 1.55, s * 0.92, 1);
          p.sp.position.set(Math.cos(p.a) * r, Math.max(s * 0.30, H * 0.05 * grow) + H * 0.10 * p.radFrac * grow * (0.7 + 0.3 * sw), Math.sin(p.a) * r);
          const c = 0.96 * lit;
          p.mat.color.setRGB(c, c * 1.0, c * 1.01);
          p.mat.opacity = 0.80 * grow * fade * (1 - 0.30 * p.radFrac);
        } else if (p.kind === 'col') {
          const y = colH * (0.12 + 1.05 * p.u) + H * 0.05 * dtSplash * 0.05;
          const w = H * (0.05 + 0.34 * (1 - p.u * 0.6)) * (0.8 + 0.4 * p.jit);
          const s = H * p.sz * (0.34 + 0.50 * grow) * (1.0 + 0.28 * p.u);
          p.sp.scale.set(s * 1.25, s * 1.0, 1);
          p.sp.position.set(Math.cos(p.a + dtSplash * 0.04) * w, Math.max(y, s * 0.30), Math.sin(p.a + dtSplash * 0.04) * w);
          const c = (0.98 - 0.16 * p.u) * lit;
          p.mat.color.setRGB(c, c * 0.995, c * 0.99);
          p.mat.opacity = 0.84 * grow * fade * (1 - 0.35 * smooth(0.55, 1.0, p.u));
        } else {
          const y = colH * (1.25 + 0.55 * p.u) + H * 0.012 * dtSplash;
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
        const s = H * (0.10 + 0.04 * f.idx) * flick;
        f.sp.position.set((f.idx - 2) * R * 1.4, Math.max(R * (1.2 + f.idx * 0.35), s * 0.4), (f.idx % 2 - 0.5) * R * 0.8);
        f.sp.scale.set(s, s * 1.2, 1);
        f.mat.opacity = 0.85 * fireFade * flick;
      }
    },
  };
}

'''
v=v[:i]+new+v[j:]
open(p+'sim_vehicles.js','w').write(v)

# ---------- globe.js
g=open(p+'globe.js').read()
def rg(old,new):
    global g
    assert old in g, old
    g=g.replace(old,new,1)
rg("""        ? { len: firstThrust.engines <= 5 ? 0.28 : 0.45, rad: firstThrust.engines <= 5 ? 0.32 : 0.56, op: firstThrust.engines <= 5 ? 0.52 : 0.68 }""",
"""        ? { len: firstThrust.engines <= 5 ? 0.26 : 0.40, rad: firstThrust.engines <= 5 ? 0.30 : 0.50, op: firstThrust.engines <= 5 ? 0.62 : 0.74, land: 1 }""")
# marine decision at the splash block
rg("    rig.padSteam.update(t, firstThrust.thrust, dayEnvFactor);\n","""    rig.padSteam.update(t, firstThrust.thrust, dayEnvFactor);
    // BH-94: flat hazy marine backdrop for the Super Heavy landing and splashdown close-ups (Starship family only)
    {
      const wantMarine = !!(this.camMode === 'chase' && F.family === 'starship' && separated && tvFirst && tvFirst.valid && isFinite(F.stagingT) && t > F.stagingT + 180 && altFHeld < 3.5);
      this._marineWant = wantMarine ? { up: rig.first.group.position.clone().normalize(), t } : null;
    }
""")
rg("  renderNow() {\n    const cam = this.camera;\n","  renderNow() {\n    const cam = this.camera;\n    this._updateMarine(cam);\n")
marine = r'''
  // BH-94: camera-ray marine backdrop. A flat sea and hazy sky split exactly at the local horizontal, so Super Heavy landing
  // and splashdown close-ups read as a low, flat ocean horizon instead of the curved globe limb.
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
        uTime: { value: 0 },
      },
      vertexShader: 'varying vec2 vNdc;\nvoid main(){ vNdc = position.xy; gl_Position = vec4(position.xy, 1.0, 1.0); }',
      fragmentShader: [
        'precision highp float;',
        'uniform mat4 uInvProj; uniform mat4 uInvView; uniform vec3 uUp;',
        'uniform vec3 uSkyHor; uniform vec3 uSkyZen; uniform vec3 uSeaFar; uniform vec3 uSeaNear;',
        'uniform float uGain; uniform float uTime;',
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
        '    float ripple = (w - 0.5) * 0.16 * (1.0 - far * 0.85);',
        '    col = mix(uSeaNear, uSeaFar, far);',
        '    col *= 1.0 + ripple;',
        '    float glint = pow(max(w - 0.62, 0.0) * 2.6, 2.0) * (1.0 - far);',
        '    col += uSkyHor * glint * 0.10;',
        '    col = mix(col, uSkyHor * 0.88, smoothstep(0.0, 0.05, 0.05 - ne) * 0.55);',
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

  _updateMarine(cam) {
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
    const hz = [0.292, 0.398, 0.357], hz10 = [0.482, 0.549, 0.580];
    const zen10 = [0.505, 0.580, 0.600];
    const far10 = [0.290, 0.420, 0.480], near10 = [0.235, 0.345, 0.400];
    const mix3 = (a, b, x) => [a[0] + (b[0] - a[0]) * x, a[1] + (b[1] - a[1]) * x, a[2] + (b[2] - a[2]) * x];
    const sH = mix3(hz, hz10, k), sZ = mix3(hz, zen10, k), sF = mix3(hz, far10, k), sN = mix3([0.27, 0.37, 0.33], near10, k);
    u.uSkyHor.value.set(sH[0], sH[1], sH[2]);
    u.uSkyZen.value.set(sZ[0], sZ[1], sZ[2]);
    u.uSeaFar.value.set(sF[0], sF[1], sF[2]);
    u.uSeaNear.value.set(sN[0], sN[1], sN[2]);
    u.uGain.value = MARINE_GAIN;
    m.visible = true;
    this.cloudMat.visible = false;
    this.atmoMat.visible = false;
  }

  _makeSurfaceRing('''
rg("\n  _makeSurfaceRing(", marine)
g=g.replace("const DEG = ","const MARINE_GAIN = 1.0;\nconst DEG = ",1) if "const DEG = " in g else g
assert "MARINE_GAIN = 1.0" in g
open(p+'globe.js','w').write(g)
print('ok')

