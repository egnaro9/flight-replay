import sys, re
from pathlib import Path
tree=Path(sys.argv[1])

def edit(name, fn):
 p=tree/name
 s=p.read_text()
 p.write_text(fn(s))

def repl(s,a,b):
 if s.count(a)!=1:
  raise SystemExit('match count %d: %s'%(s.count(a),a[:140]))
 return s.replace(a,b)

if 'BH-175 SATURN LIFTOFF' in (tree/'globe.js').read_text():
 print('saturn already applied')
 sys.exit(0)

def lift(s):
 return s + """
// BH-175: the generic 149 m clamp held Saturn vehicles on the pad while their real altitude
// already exceeded a full stack height, hiding the exhaust inside the pad.
export function saturnEarlyLift(baseLift, vehR, visualH, stackKm, altKm) {
  if (!(stackKm > 0)) return baseLift;
  const a = altKm > 0 ? altKm : 0;
  // Sit on top of the open steel deck before liftoff, and keep the pad in frame during the first climb.
  const pedestal = Math.max(0, 0.1145 * visualH - (LIFTOFF_CLAMP_R - PAD_R));
  const k = Math.min(1, Math.max(0, (a - 0.6) / 1.4));
  const fade = 1 - k * k * (3 - 2 * k);
  const eased = 0.40 * (1 - Math.exp(-0.95 * a / stackKm));
  const wanted = (LIFTOFF_CLAMP_R - PAD_R) + pedestal * fade + eased * visualH;
  return Math.max(baseLift, wanted - (vehR - PAD_R));
}
"""
edit('pad_lift.js',lift)

def globe(s):
 s,n=re.subn(r"import \{ padLiftFor \} from ", "import { padLiftFor, saturnEarlyLift } from ", s)
 if n!=1: raise SystemExit('pad lift import not found')
 s=repl(s,"""      recess = padLiftFor(vehR, visualH, stackKm, this.exag);
""","""      recess = padLiftFor(vehR, visualH, stackKm, this.exag);
      // BH-175 SATURN LIFTOFF: raise Saturn I, IB and V from the first metres of the actual climb.
      if (['saturn1', 'saturnib', 'saturnv'].includes(F.family) && this._saturnNow && this._saturnNow.F === F && this._saturnNow.active) {
        const a = this._saturnNow.alt;
        if (isNum(a) || !this._saturnNow.launched) {
          recess = saturnEarlyLift(recess, vehR, visualH, stackKm, this._saturnNow.launched && isNum(a) ? a : 0);
        }
      }
""")
 s=repl(s,"""    this._applyPadRecession(rig, activeGroup);
""","""    this._saturnNow = {
      F,
      active: !separated && !F.catchLeg && !this._inBoosterCatchScene,
      launched: t > 0,
      alt: tvFirst && tvFirst.v ? tvFirst.v.sample('alt_km', t) : null,
    };
    this._applyPadRecession(rig, activeGroup);
""")
 s=repl(s,"""            out.addScaledVector(this.siteDir, padLiftFor(vr, visualH, stackKm, this.exag));""",
 """            let wakeLift = padLiftFor(vr, visualH, stackKm, this.exag);
            if (['saturn1', 'saturnib', 'saturnv'].includes(F.family) && tau > 0 && tau < F.stagingT) {
              wakeLift = saturnEarlyLift(wakeLift, vr, visualH, stackKm, wtv.v.sample('alt_km', clamp(tau, wtv.v.t0, wtv.v.t1)));
            }
            out.addScaledVector(this.siteDir, wakeLift);""")
 return s
edit('globe.js',globe)


def vehicles(s):
 old="""    const mount = new THREE.Mesh(new THREE.CylinderGeometry(R * 2.3, R * 2.9, H * 0.085, 12), concreteDark);
    mount.position.y = padBaseY + H * 0.042;
    mount.castShadow = true;
    mount.receiveShadow = true;
    g.add(mount);"""
 new="""    if (family === 'saturn1' || family === 'saturnib' || family === 'saturnv') {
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
"""+old+"""
    }"""
 s=repl(s,old,new)

 helper="""function addSaturnSeaFlame(plume, R, length) {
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
    ].join('\\n'),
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
    ].join('\\n')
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

"""
 s=repl(s,"function mbBuildSaturnClusterFirst(dim, isIB) {",helper+"function mbBuildSaturnClusterFirst(dim, isIB) {")
 target="""  const plume = makePlume(R * 1.05, H * 1.6, 0xfff1c4, 0xff7a1a, false, throat, 8);
  plume.group.position.y = -bellLen * 0.9;"""
 s=repl(s,target,target+"\n  addSaturnSeaFlame(plume, R, H * 0.85);")
 return s
edit('sim_vehicles.js',vehicles)
print('saturn applied')
