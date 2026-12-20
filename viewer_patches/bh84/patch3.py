
import sys
D=sys.argv[1] if len(sys.argv)>1 else '/workspace/bh84/site/'
def patch(p, pairs):
    s=open(p).read()
    for old,new in pairs:
        assert s.count(old)==1,(p,old[:60],s.count(old))
        s=s.replace(old,new)
    open(p,'w').write(s)
patch(D+'sim_shaders.js',[
("uniform float uSkyGain;\n","uniform float uSkyGain;\nuniform vec3 uSkyTint;\n"),
("  vec3 col = sky * uSkyGain + sun;","  vec3 col = sky * uSkyGain * uSkyTint + sun;"),
("      uSkyGain: { value: 1.0 },\n","      uSkyGain: { value: 1.0 },\n      uSkyTint: { value: new THREE.Vector3(1, 1, 1) },\n"),
("export function createPlumeMaterial({","// BH-84: shared plume grade for AUTO CAM shots (webcast colour match). One uniform object shared by every plume material.\nexport const PLUME_GRADE = { tint: { value: new THREE.Vector3(1, 1, 1) } };\n\nexport function createPlumeMaterial({"),
("      uOpacity: { value: 1.0 }\n    },\n    vertexShader: PLUME_VERT,","      uOpacity: { value: 1.0 },\n      uPlumeTint: PLUME_GRADE.tint\n    },\n    vertexShader: PLUME_VERT,"),
("uniform vec3 uCoreColor;\n","uniform vec3 uCoreColor;\nuniform vec3 uPlumeTint;\n"),
("nozzleCore, vac);\n  gl_FragColor = vec4(outc, alpha);","nozzleCore, vac);\n  gl_FragColor = vec4(outc * uPlumeTint, alpha);"),
])
s=open(D+'globe.js').read()
def rep(old,new):
    global s
    assert s.count(old)==1,(old[:60],s.count(old))
    s=s.replace(old,new)
rep("  createSkyDomeMaterial,\n","  createSkyDomeMaterial,\n  PLUME_GRADE,\n")
rep("      if (this.skyDomeMat && this.skyDomeMat.uniforms) {\n        this.skyDomeMat.uniforms.uSkyGain.value = this._skyGain;\n        this.skyDomeMat.uniforms.uSkyDeep.value = shotNow ? shotNum(shotNow.skyDeep, 0) : 0;\n      }\n",
"""      if (this.skyDomeMat && this.skyDomeMat.uniforms) {
        this.skyDomeMat.uniforms.uSkyGain.value = this._skyGain;
        this.skyDomeMat.uniforms.uSkyDeep.value = shotNow ? shotNum(shotNow.skyDeep, 0) : 0;
        this.skyDomeMat.uniforms.uSkyTint.value.set(shotNow ? shotNum(shotNow.tR, 1) : 1, shotNow ? shotNum(shotNow.tG, 1) : 1, shotNow ? shotNum(shotNow.tB, 1) : 1);
      }
      PLUME_GRADE.tint.value.set(shotNow ? shotNum(shotNow.pR, 1) : 1, shotNow ? shotNum(shotNow.pG, 1) : 1, shotNow ? shotNum(shotNow.pB, 1) : 1);
      this._skyTint = shotNow && (shotNow.tR !== undefined || shotNow.tG !== undefined || shotNow.tB !== undefined) ? [shotNum(shotNow.tR, 1), shotNum(shotNow.tG, 1), shotNum(shotNow.tB, 1)] : null;
""")
rep("    if (this._skyGain !== undefined && this._skyGain !== 1) _skyCol.multiplyScalar(this._skyGain);\n",
"    if (this._skyGain !== undefined && this._skyGain !== 1) _skyCol.multiplyScalar(this._skyGain);\n    if (this._skyTint) { _skyCol.r *= this._skyTint[0]; _skyCol.g *= this._skyTint[1]; _skyCol.b *= this._skyTint[2]; }\n")
open(D+'globe.js','w').write(s)
print('ok')
