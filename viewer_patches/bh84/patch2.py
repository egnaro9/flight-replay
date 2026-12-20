
def patch(p, pairs):
    s=open(p).read()
    for old,new in pairs:
        assert s.count(old)==1,(p,old[:60],s.count(old))
        s=s.replace(old,new)
    open(p,'w').write(s)
D='/workspace/bh84/site/'
patch(D+'sim_shaders.js',[
("uniform vec3 uSun;\nvarying vec3 vDir;\nvoid main() {\n  vec3 d = normalize(vDir);\n  vec3 up = normalize(uUp);\n  vec3 L = normalize(uSun);\n\n  float alt = max(uAlt, 0.0);",
 "uniform vec3 uSun;\nuniform float uSkyGain;\nuniform float uSkyDeep;\nvarying vec3 vDir;\nvoid main() {\n  vec3 d = normalize(vDir);\n  vec3 up = normalize(uUp);\n  vec3 L = normalize(uSun);\n\n  float alt = max(uAlt, 0.0);"),
("  float horizonBlend = pow(1.0 - hh, mix(3.0, 5.0, strat));\n","  float horizonBlend = pow(1.0 - hh, mix(3.0, 5.0, strat)) * (1.0 - 0.9 * uSkyDeep);   // BH-84 per-cue grade: deeper, clearer sky\n"),
("  sky += vec3(0.20, 0.32, 0.56) * pow(1.0 - hh, 6.0) * 0.22 * dens * dayF;","  sky += vec3(0.20, 0.32, 0.56) * pow(1.0 - hh, 6.0) * 0.22 * dens * dayF * (1.0 - uSkyDeep);"),
("  vec3 col = sky + sun;\n  // Soft coastal horizon aerial-perspective mist so pad ground blends smoothly into sky\n  float horizonMist = exp(-pow(h / 0.055, 2.0)) * dens * dayF;",
 "  vec3 col = sky * uSkyGain + sun;\n  // Soft coastal horizon aerial-perspective mist so pad ground blends smoothly into sky\n  float horizonMist = exp(-pow(h / 0.055, 2.0)) * dens * dayF * (1.0 - uSkyDeep);"),
("export function createSkyDomeMaterial(uUp, uAlt, uSun) {\n  return new THREE.ShaderMaterial({\n    uniforms: {\n      uUp: asUniform(uUp, new THREE.Vector3(0, 1, 0)),",
 "export function createSkyDomeMaterial(uUp, uAlt, uSun) {\n  return new THREE.ShaderMaterial({\n    uniforms: {\n      uSkyGain: { value: 1.0 },\n      uSkyDeep: { value: 0.0 },\n      uUp: asUniform(uUp, new THREE.Vector3(0, 1, 0)),"),
])
s=open(D+'globe.js').read()
# 1. follow + grade: resolve shot once before vehCenter
old="    const vehCenter = _v.copy(activeGroup.position).addScaledVector(activeAtt.nose, activeH * 0.52);\n"
assert s.count(old)==1
new="""    // BH-84: resolve the per-cue shot once; 'follow: booster' aims the shot camera at the booster after separation
    const shotNow = this._shotSpec && (this.camMode === 'chase' || this.camMode === 'onboard' || this.camMode === 'pad') ? resolveShot(this._shotSpec, t - this._shotT0) : null;
    const folBoost = !!(shotNow && shotNow.follow === 'booster' && separated && rig.first && rig.first.group && rig.first.group.visible);
    const camGroup = folBoost ? rig.first.group : activeGroup;
    const camAtt = folBoost ? rig.firstAtt : activeAtt;
    const camH = folBoost ? rig.first.height : activeH;
    const vehCenter = _v.copy(camGroup.position).addScaledVector(camAtt.nose, camH * 0.52);
"""
s=s.replace(old,new)
a=s.index("    if (this.camMode === 'chase') {\n      const sepFrame")
b=s.index("    // Guard against any NaN")
seg=s[a:b]
seg=seg.replace('activeAtt','camAtt').replace('activeH','camH').replace('activeGroup','camGroup')
seg=seg.replace("const shC = this._shotSpec ? resolveShot(this._shotSpec, t - this._shotT0) : null;","const shC = shotNow;").replace("const shO = this._shotSpec ? resolveShot(this._shotSpec, t - this._shotT0) : null;","const shO = shotNow;").replace("const shP = this._shotSpec ? resolveShot(this._shotSpec, t - this._shotT0) : null;","const shP = shotNow;")
s=s[:a]+seg+s[b:]
# 2. grade application, just before "// Sky-to-space atmosphere transition"
old="    // Sky-to-space atmosphere transition\n"
assert s.count(old)==1
s=s.replace(old,"""    // BH-84: per-cue colour grade (webcast look): CSS filter on the canvas plus sky clarity/gain uniforms
    {
      const gs = shotNow ? 'contrast(' + shotNum(shotNow.gC, 1).toFixed(3) + ') saturate(' + shotNum(shotNow.gS, 1).toFixed(3) + ') brightness(' + shotNum(shotNow.gB, 1).toFixed(3) + ')' : '';
      const gstr = shotNow && (shotNow.gC !== undefined || shotNow.gS !== undefined || shotNow.gB !== undefined) ? gs : '';
      if (gstr !== this._gradeStr) { this._gradeStr = gstr; if (this.renderer && this.renderer.domElement) this.renderer.domElement.style.filter = gstr; }
      this._skyGain = shotNow ? shotNum(shotNow.skyGain, 1) : 1;
      if (this.skyDomeMat && this.skyDomeMat.uniforms) {
        this.skyDomeMat.uniforms.uSkyGain.value = this._skyGain;
        this.skyDomeMat.uniforms.uSkyDeep.value = shotNow ? shotNum(shotNow.skyDeep, 0) : 0;
      }
    }
"""+old)
# clear colour gain
old="    _skyCol.lerp(_spaceCol, 1 - dayClearFactor);\n    this.renderer.setClearColor(_skyCol, 1);"
assert s.count(old)==1
s=s.replace(old,"    _skyCol.lerp(_spaceCol, 1 - dayClearFactor);\n    if (this._skyGain !== undefined && this._skyGain !== 1) _skyCol.multiplyScalar(this._skyGain);\n    this.renderer.setClearColor(_skyCol, 1);")
open(D+'globe.js','w').write(s)
print('ok')
