
p='/workspace/bh94/site/'
# ---------- shaders: orbital exposure
s=open(p+'sim_shaders.js').read()
def rs(old,new):
    global s
    assert old in s, old
    s=s.replace(old,new,1)
rs("const PLUME_FRAG = ","// BH-94: shared orbital exposure (0 on the ground, 1 for the ONBOARD camera in orbit). Brightens the sunlit limb and widens the lit side past the terminator.\nexport const ORBITAL_EXPOSURE = { value: 0 };\n\nconst PLUME_FRAG = ")
rs("uniform float uShowNight;\nuniform float uCloudFade;","uniform float uShowNight;\nuniform float uCloudFade;\nuniform float uOrb;")
rs("  float diff = clamp(dot(Nsurf, L), 0.0, 1.0);","  float diff = clamp(dot(Nsurf, L) + 0.15 * uOrb, 0.0, 1.0);")
rs("  vec3 lit = albedo * (diff * 1.82 * cShadow * sunCol + vec3(0.012, 0.022, 0.048));","  vec3 lit = albedo * (diff * (1.82 + 0.55 * uOrb) * cShadow * sunCol + vec3(0.012, 0.022, 0.048));")
rs("  float night = 1.0 - smoothstep(-0.04, 0.08, ndl);","  float night = 1.0 - smoothstep(-0.04, 0.08, ndl + 0.20 * uOrb);")
rs("  float rim = pow(1.0 - NdV, 3.0);\n  vec3 limbCol = vec3(0.16, 0.42, 0.95);\n  lit += limbCol * rim * 0.30 * smoothstep(-0.1, 0.4, ndl);",
   "  float rim = pow(1.0 - NdV, mix(3.0, 2.1, uOrb));\n  vec3 limbCol = mix(vec3(0.16, 0.42, 0.95), vec3(0.22, 0.52, 1.0), uOrb);\n  lit += limbCol * rim * (0.30 + 1.45 * uOrb) * smoothstep(-0.1 - 0.20 * uOrb, 0.4, ndl);")
rs("      uCloudFade: { value: 1.0 }\n    },\n    vertexShader: EARTH_VERT,","      uCloudFade: { value: 1.0 },\n      uOrb: ORBITAL_EXPOSURE\n    },\n    vertexShader: EARTH_VERT,")
# atmosphere
i=s.index("const ATMO_FRAG")
head,tail=s[:i],s[i:]
def rt(old,new):
    global tail
    assert old in tail, old
    tail=tail.replace(old,new,1)
rt("uniform float uAtmo;","uniform float uAtmo;\nuniform float uOrb;")
rt("  float dayAmt = smoothstep(-0.24, 0.32, sunDot);","  float dayAmt = smoothstep(-0.24 - 0.16 * uOrb, 0.32 - 0.16 * uOrb, sunDot);")
rt("  float alpha = intensity * mix(0.04, 0.88, dayAmt) * clamp(uAtmo, 0.0, 1.4);","  float alpha = intensity * mix(0.04 + 0.22 * uOrb, 0.88 + 0.08 * uOrb, dayAmt) * clamp(uAtmo, 0.0, 1.4);")
rt("  gl_FragColor = vec4(col * (0.62 + 0.55 * dayAmt) * alpha, alpha);","  gl_FragColor = vec4(col * (0.62 + 0.55 * dayAmt) * (1.0 + 0.85 * uOrb) * alpha, alpha);")
rt("      uAtmo: asUniform(uAtmo, 1.0)\n    },","      uAtmo: asUniform(uAtmo, 1.0),\n      uOrb: ORBITAL_EXPOSURE\n    },")
s=head+tail
open(p+'sim_shaders.js','w').write(s)

g=open(p+'globe.js').read()
def rg(old,new):
    global g
    assert old in g, old
    g=g.replace(old,new,1)
rg("    this.renderer.setClearColor(_skyCol, 1);\n","    this.renderer.setClearColor(_skyCol, 1);\n    // BH-94: brighter sunlit blue Earth limb for the orbital ONBOARD camera (T+405 to T+555 and the T+149 staging view)\n    ORBITAL_EXPOSURE.value = this.camMode === 'onboard' ? smooth(80, 130, camAltKm) : 0;\n")
open(p+'globe.js','w').write(g)
print('ok')

