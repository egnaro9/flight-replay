
import sys
D=sys.argv[1] if len(sys.argv)>1 else '/workspace/bh84/site/'
s=open(D+'globe.js').read()
old="    const camAtt = folBoost ? rig.firstAtt : activeAtt;\n"
assert s.count(old)==1
s=s.replace(old,"""    // the booster pose can differ from its telemetry attitude (CG flip, attitude cues), so a follow shot reads the nose from the group itself
    let camAtt = activeAtt;
    if (folBoost) {
      _folAtt.nose.set(0, 1, 0).applyQuaternion(rig.first.group.quaternion).normalize();
      _folAtt.right.copy(rig.firstAtt.right); _folAtt.up.copy(rig.firstAtt.up); _folAtt.fwdH.copy(rig.firstAtt.fwdH);
      _folAtt.back.crossVectors(_folAtt.right, _folAtt.nose).normalize();
      camAtt = _folAtt;
    }
""")
old="const _shotC = new THREE.Vector3()"
assert s.count(old)==1
s=s.replace(old,"const _folAtt = { nose: new THREE.Vector3(), right: new THREE.Vector3(), up: new THREE.Vector3(), fwdH: new THREE.Vector3(), back: new THREE.Vector3() };\nconst _shotC = new THREE.Vector3()")
open(D+'globe.js','w').write(s)
h=open('/workspace/bh84/proof_match.py').read()
h=h.replace("""  const P = (grp, att, h) => {
    if (!grp || !att || !grp.visible) return null;
    const t = grp.position.clone(); const n = grp.position.clone().addScaledVector(att.nose, h);""","""  const NOSE = (grp) => new grp.position.constructor(0, 1, 0).applyQuaternion(grp.quaternion).normalize();   // true rendered nose (after flips and attitude cues)
  const P = (grp, att, h) => {
    if (!grp || !att || !grp.visible) return null;
    const t = grp.position.clone(); const n = grp.position.clone().addScaledVector(NOSE(grp), h);""")
h=h.replace("const n = rig.upper.group.position.clone().addScaledVector(rig.upperAtt.nose, rig.upper.height).project(cam);","const n = rig.upper.group.position.clone().addScaledVector(NOSE(rig.upper.group), rig.upper.height).project(cam);")
open('/workspace/bh84/proof_match.py','w').write(h)
print('ok')
