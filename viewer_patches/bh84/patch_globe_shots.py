
import re
p='/workspace/bh84/site/globe.js'
s=open(p).read()
def rep(old,new,cnt=1):
    global s
    assert s.count(old)==cnt,(old[:60],s.count(old))
    s=s.replace(old,new)
rep("import { SimVRController }","import { resolveShot, num as shotNum, applyScreenShift, rollUp } from './shots.js?v=20261220j';\nimport { SimVRController }")
# setShot method next to snapCamera
rep("  snapCamera() { this._snap = true; }","""  snapCamera() { this._snap = true; }
  // BH-84: optional per-cue shot from verify/<flight>.json camera_cues[].shot (AUTO CAM). null restores the default framing.
  setShot(spec, cueT) {
    const same = (spec || null) === (this._shotSpec || null) && (cueT || 0) === (this._shotT0 || 0);
    if (same) return;
    this._shotSpec = spec && typeof spec === 'object' ? spec : null;
    this._shotT0 = isFinite(cueT) ? cueT : 0;
    this._snap = true;
  }""")
# chase block
rep("""      _simCamTgt.copy(focusCenter)
        .addScaledVector(activeAtt.nose, -d * (0.62 - 0.26 * liftoffBlend - 0.12 * sideStart))
        .addScaledVector(activeAtt.up, d * (0.26 + 0.08 * liftoffBlend))
        .addScaledVector(activeAtt.right, d * (0.66 + 0.24 * liftoffBlend + 0.18 * sideStart));
      if (_simCamTgt.length() < 1.00028) _simCamTgt.setLength(1.00028);
      _simLookTgt.copy(focusCenter).addScaledVector(activeAtt.nose, activeH * (0.08 * liftoffBlend - 0.20 * (1 - liftoffBlend)));
      _simUpTgt.copy(activeAtt.up);
      if (this.camera.fov !== 48) { this.camera.fov = 48; this.camera.updateProjectionMatrix(); }""","""      _simCamTgt.copy(focusCenter)
        .addScaledVector(activeAtt.nose, -d * (0.62 - 0.26 * liftoffBlend - 0.12 * sideStart))
        .addScaledVector(activeAtt.up, d * (0.26 + 0.08 * liftoffBlend))
        .addScaledVector(activeAtt.right, d * (0.66 + 0.24 * liftoffBlend + 0.18 * sideStart));
      if (_simCamTgt.length() < 1.00028) _simCamTgt.setLength(1.00028);
      _simLookTgt.copy(focusCenter).addScaledVector(activeAtt.nose, activeH * (0.08 * liftoffBlend - 0.20 * (1 - liftoffBlend)));
      _simUpTgt.copy(activeAtt.up);
      let chaseFov = 48;
      const shC = this._shotSpec ? resolveShot(this._shotSpec, t - this._shotT0) : null;
      if (shC) {
        const Dm = activeH * shotNum(shC.dist, 2.9), azr = shotNum(shC.az, 30) * Math.PI / 180, elr = shotNum(shC.el, 10) * Math.PI / 180;
        _shotC.copy(vehCenter).addScaledVector(activeAtt.nose, activeH * shotNum(shC.look, 0));
        if (shC.frame === 'vehicle') {
          _shotD.copy(activeAtt.right).multiplyScalar(Math.cos(azr)).addScaledVector(activeAtt.back, Math.sin(azr)).multiplyScalar(Math.cos(elr)).addScaledVector(activeAtt.nose, -Math.sin(elr));
        } else {
          _shotD.copy(activeAtt.fwdH).multiplyScalar(-Math.cos(azr)).addScaledVector(activeAtt.right, Math.sin(azr)).multiplyScalar(Math.cos(elr)).addScaledVector(activeAtt.up, Math.sin(elr));
        }
        _simCamTgt.copy(_shotC).addScaledVector(_shotD, Dm);
        if (_simCamTgt.length() < 1.00028) _simCamTgt.setLength(1.00028);
        _simLookTgt.copy(_shotC);
        _simUpTgt.copy(activeAtt.up);
        chaseFov = shotNum(shC.fov, 48);
        _shotTmp.asp = this.camera.aspect || 1.78;
        applyScreenShift(_simCamTgt, _simLookTgt, _simUpTgt, chaseFov, _shotTmp.asp, shotNum(shC.sx, 0), shotNum(shC.sy, 0), _shotTmp);
        rollUp(_simCamTgt, _simLookTgt, _simUpTgt, shotNum(shC.roll, 0), _shotTmp);
      }
      this._shotFov = shC ? chaseFov : null;
      if (this.camera.fov !== chaseFov) { this.camera.fov = chaseFov; this.camera.updateProjectionMatrix(); }""")
# onboard
rep("""      const rad = rig.dim.radius;
      _simCamTgt.copy(activeGroup.position)
        .addScaledVector(activeAtt.nose, activeH * 0.96)
        .addScaledVector(activeAtt.right, rad * 3.1)
        .addScaledVector(activeAtt.back, -rad * 1.05);
      if (_simCamTgt.length() < 1.00018) _simCamTgt.setLength(1.00018);
      _simLookTgt.copy(activeGroup.position)
        .addScaledVector(activeAtt.nose, -activeH * 0.45)
        .addScaledVector(activeAtt.right, rad * 0.35);
      // Orthogonal to nose -> zero gimbal lock even at 90 deg vertical liftoff
      _simUpTgt.copy(activeAtt.back);
      if (this.camera.fov !== 58) { this.camera.fov = 58; this.camera.updateProjectionMatrix(); }""","""      const rad = rig.dim.radius;
      const shO = this._shotSpec ? resolveShot(this._shotSpec, t - this._shotT0) : null;
      _simCamTgt.copy(activeGroup.position)
        .addScaledVector(activeAtt.nose, activeH * shotNum(shO && shO.along, 0.96))
        .addScaledVector(activeAtt.right, rad * shotNum(shO && shO.side, 3.1))
        .addScaledVector(activeAtt.back, -rad * shotNum(shO && shO.out, 1.05));
      if (_simCamTgt.length() < 1.00018) _simCamTgt.setLength(1.00018);
      _simLookTgt.copy(activeGroup.position)
        .addScaledVector(activeAtt.nose, activeH * shotNum(shO && shO.lookAlong, -0.45))
        .addScaledVector(activeAtt.right, rad * shotNum(shO && shO.lookSide, 0.35));
      // Orthogonal to nose -> zero gimbal lock even at 90 deg vertical liftoff
      _simUpTgt.copy(activeAtt.back);
      const obFov = shotNum(shO && shO.fov, 58);
      if (shO) {
        _shotTmp.asp = this.camera.aspect || 1.78;
        applyScreenShift(_simCamTgt, _simLookTgt, _simUpTgt, obFov, _shotTmp.asp, shotNum(shO.sx, 0), shotNum(shO.sy, 0), _shotTmp);
        rollUp(_simCamTgt, _simLookTgt, _simUpTgt, shotNum(shO.roll, 0), _shotTmp);
      }
      this._shotFov = shO ? obFov : null;
      if (this.camera.fov !== obFov) { this.camera.fov = obFov; this.camera.updateProjectionMatrix(); }""")
# pad
rep("""      _simCamTgt.copy(this.siteDir).multiplyScalar(1.00009)
        .addScaledVector(this.siteDir, padH * 0.30)
        .addScaledVector(_fw, -padH * 2.9)
        .addScaledVector(_r, padH * 1.45);
      if (_simCamTgt.length() < 1.00012) _simCamTgt.setLength(1.00012);
      _simLookTgt.copy(vehCenter).addScaledVector(activeAtt.nose, -activeH * 0.18);
      _simUpTgt.copy(this.siteDir);
""","""      const shP = this._shotSpec ? resolveShot(this._shotSpec, t - this._shotT0) : null;
      _simCamTgt.copy(this.siteDir).multiplyScalar(1.00009)
        .addScaledVector(this.siteDir, padH * shotNum(shP && shP.height, 0.30))
        .addScaledVector(_fw, -padH * shotNum(shP && shP.dist, 2.9))
        .addScaledVector(_r, padH * shotNum(shP && shP.side, 1.45));
      if (_simCamTgt.length() < 1.00012) _simCamTgt.setLength(1.00012);
      _simLookTgt.copy(vehCenter).addScaledVector(activeAtt.nose, -activeH * shotNum(shP && shP.lookAlong, 0.18) * (shP && shP.lookAlong !== undefined ? -1 : 1));
      _simUpTgt.copy(this.siteDir);
""")
rep("""      const wantFov = this.padTelephoto
        ? clamp(48 - smooth(0.0022, 0.032, dist) * (48 - minFov), minFov, 48)
        : clamp(50 - smooth(0.004, 0.045, dist) * (50 - minFov), minFov, 50);""","""      let wantFov = this.padTelephoto
        ? clamp(48 - smooth(0.0022, 0.032, dist) * (48 - minFov), minFov, 48)
        : clamp(50 - smooth(0.004, 0.045, dist) * (50 - minFov), minFov, 50);
      if (shP && shP.fov !== undefined) wantFov = shotNum(shP.fov, wantFov);
      if (shP) {
        _shotTmp.asp = this.camera.aspect || 1.78;
        applyScreenShift(_simCamTgt, _simLookTgt, _simUpTgt, wantFov, _shotTmp.asp, shotNum(shP.sx, 0), shotNum(shP.sy, 0), _shotTmp);
        rollUp(_simCamTgt, _simLookTgt, _simUpTgt, shotNum(shP.roll, 0), _shotTmp);
      }
      this._shotFov = shP && shP.fov !== undefined ? wantFov : null;""")
# zoom base fov
rep("const baseFov = this.camMode === 'globe' || this.camMode === 'free' ? 40 : this.camMode === 'onboard' ? 58 : this.camMode === 'pad' ? cam.fov : 48;",
    "const baseFov = this._shotFov && (this.camMode === 'chase' || this.camMode === 'onboard' || this.camMode === 'pad') ? this._shotFov : this.camMode === 'globe' || this.camMode === 'free' ? 40 : this.camMode === 'onboard' ? 58 : this.camMode === 'pad' ? cam.fov : 48;")
# temps
rep("const _skyCol = new THREE.Color()","const _shotC = new THREE.Vector3(), _shotD = new THREE.Vector3(), _shotTmp = { f: new THREE.Vector3(), r: new THREE.Vector3(), u: new THREE.Vector3(), asp: 1.78 };\nconst _skyCol = new THREE.Color()")
open(p,'w').write(s)
print('ok')
