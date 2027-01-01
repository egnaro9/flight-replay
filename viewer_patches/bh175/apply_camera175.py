import sys
from pathlib import Path
p=Path(sys.argv[1])/'globe.js'
s=p.read_text()
if 'BH-175: stable chase heading' in s:
 print('already applied');sys.exit(0)

def rep(a,b):
 global s
 if s.count(a)!=1: raise SystemExit('match count %s: %s'%(s.count(a),a))
 s=s.replace(a,b)

method=r"""  // BH-175: stable chase heading during liftoff, when horizontal telemetry noise dominates direction.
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

"""
rep("  // Apply the user drag offsets on top of the default sim camera framing.\n  _applyUserDrag(cam, activeAtt) {",
    method+"  // Apply the user drag offsets on top of the default sim camera framing.\n  _applyUserDrag(cam, activeAtt) {")
rep("""    const camH = folBoost ? rig.first.height : activeH;
    const vehCenter""",
"""    if (this.camMode === 'chase' && !folBoost && !isShipCatchLeg) {
      camAtt = this._liftoffChaseAttitude(camAtt, activeTv, s, separated);
    } else {
      this._liftoffChase = null;
    }
    const camH = folBoost ? rig.first.height : activeH;
    const vehCenter""")
p.write_text(s)
print('camera applied',p)
