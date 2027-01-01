import sys
from pathlib import Path

tree=Path(sys.argv[1])
p=tree/'sim_vehicles.js'
s=p.read_text()
if 'BH-175 MODEL FIXES' in s:
    print('already applied')
    sys.exit(0)

def rep(a,b):
 global s
 if s.count(a)!=1:
  raise SystemExit('match count %d: %s'%(s.count(a),a[:120]))
 s=s.replace(a,b)

# Split each wing into adjoining slabs. The visible outer extents stay unchanged.
rep("""    const wing = new THREE.Mesh(wg, whiteWingMat);
    wing.name = 'shuttleWing';
    wing.position.set(0, tailY + 0.2 * U, wingZ);""",
"""    // BH-175: the white and black slabs meet at one plane. Previously their side edges overlapped
    // over 0.17 m on exactly the same planes, causing z-fighting as the camera moved.
    const wing = new THREE.Mesh(wg, whiteWingMat);
    wing.name = 'shuttleWing';
    wing.scale.z = 0.66;
    wing.position.set(0, tailY + 0.2 * U, wingZ - 0.085 * U);""")

helper=r"""// BH-175 MODEL FIXES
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

"""
rep("function buildSaturnVUpper(dim) {",helper+"function buildSaturnVUpper(dim) {")

rep("""  const lesTower = new THREE.Mesh(new THREE.CylinderGeometry(smR * 0.12, smR * 0.22, H * 0.11, 14), whiteMat);
  lesTower.position.y = lesY + H * 0.055;
  lesGroup.add(lesTower);""",
"""  lesGroup.name = 'apolloLes';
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
  lesGroup.add(lesSkirt);""")

a=s.index("  // Lattice tower: four legs from the command module shoulders")
b=s.index("    const motorH = 4.6 * U;")
s=s[:a]+"""  // Lattice tower: four legs from the command module shoulders up to the escape motor, with cross braces
  const towerH = 3.1 * U;
  parent.add(buildApolloLesTruss(top, cmH, smR, smR * 0.2, top + towerH, 0.43 * U,
    mbMat(0xc8cdd2, 0.25, 0.55)));
"""+s[b:]
rep("""    const motor = mbCyl(0.38 * U, 0.38 * U, motorH, white, 14);""",
"""    const motor = mbCyl(0.38 * U, 0.38 * U, motorH, white, 14);
    motor.name = 'apolloLesMotor';""")

# Gemini: preserve the existing total geometry height of 32.9 m.
# Redistribute the launcher length so the spacecraft itself keeps NASA dimensions.
rep("""  const totalH = totalM * MB_U;
  const firstH = firstM * MB_U;""",
"""  if (family === 'gemini') {
    const existingGeometryM = 19.0 + 13.9;
    const launcherM = existingGeometryM - (2.286 + 3.450);
    firstM = 19.0 * launcherM / (19.0 + 5.8);
  }
  const totalH = totalM * MB_U;
  const firstH = firstM * MB_U;""")

a=s.index("  let y = 0;\n  const s2H = 5.8 * U;")
b=s.index("  mbFinish(g);\n  const plume = makePlume(R * 0.9, H * 1.1",a)
gemini=r"""  let y = 0;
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

"""
s=s[:a]+gemini+s[b:]
p.write_text(s)
print('applied',p)
