
p='/workspace/bh94/site/'
g=open(p+'globe.js').read()
def rg(old,new):
    global g
    assert old in g, old
    g=g.replace(old,new,1)
rg("altFHeld < 3.5);\n      this._marineWant","altFHeld < 12);\n      this._marineWant")
rg("    const mix3 = (a, b, x)","    const L = (c) => [Math.pow(c[0], 2.2), Math.pow(c[1], 2.2), Math.pow(c[2], 2.2)];\n    const mix3 = (a, b, x)")
rg("    u.uSkyHor.value.set(sH[0], sH[1], sH[2]);\n    u.uSkyZen.value.set(sZ[0], sZ[1], sZ[2]);\n    u.uSeaFar.value.set(sF[0], sF[1], sF[2]);\n    u.uSeaNear.value.set(sN[0], sN[1], sN[2]);",
"    const lH = L(sH), lZ = L(sZ), lF = L(sF), lN = L(sN);\n    u.uSkyHor.value.set(lH[0], lH[1], lH[2]);\n    u.uSkyZen.value.set(lZ[0], lZ[1], lZ[2]);\n    u.uSeaFar.value.set(lF[0], lF[1], lF[2]);\n    u.uSeaNear.value.set(lN[0], lN[1], lN[2]);\n    u.uRip.value = k;")
rg("        uGain: { value: 1.0 },","        uGain: { value: 1.0 },\n        uRip: { value: 1.0 },")
rg("'uniform float uGain; uniform float uTime;'","'uniform float uGain; uniform float uTime; uniform float uRip;'")
rg("'    float ripple = (w - 0.5) * 0.16 * (1.0 - far * 0.85);',","'    float ripple = (w - 0.5) * 0.16 * (1.0 - far * 0.85) * uRip;',")
rg("'    col += uSkyHor * glint * 0.10;',","'    col += uSkyHor * glint * 0.10 * uRip;',")
rg("'    col = mix(col, uSkyHor * 0.88, smoothstep(0.0, 0.05, 0.05 - ne) * 0.55);',","'    col = mix(col, uSkyHor * 0.88, smoothstep(0.0, 0.05, 0.05 - ne) * 0.55 * uRip);',")
open(p+'globe.js','w').write(g)
v=open(p+'sim_vehicles.js').read()
def rv(old,new):
    global v
    assert old in v, old
    v=v.replace(old,new,1)
rv("const N_BASE = 40;","const N_BASE = 64;")
rv("const radFrac = 0.10 + ((i * 7) % 13) / 13 * 0.90;","const radFrac = Math.sqrt((((i * 29) % 64) + 0.5) / 64);")
rv("const mound = H * (0.55 + 1.55 * grow);","const mound = H * (0.45 + 1.05 * grow);")
rv("const s = H * p.sz * (0.44 + 0.50 * grow) * (0.80 + 0.45 * dome);\n          p.sp.scale.set(s * 1.35, s * 1.05, 1);\n          p.sp.position.set(Math.cos(p.a) * r, s * 0.34 + H * 0.55 * dome * grow * (0.30 + 0.70 * p.phase) * (0.92 + 0.08 * sw), Math.sin(p.a) * r);",
   "const s = H * p.sz * (0.62 + 0.55 * grow) * (0.70 + 0.40 * dome);\n          p.sp.scale.set(s * 1.5, s * 1.05, 1);\n          p.sp.position.set(Math.cos(p.a) * r, s * 0.32 + H * 0.46 * dome * grow * (0.25 + 0.75 * p.phase) * (0.92 + 0.08 * sw), Math.sin(p.a) * r);")
rv("const w = H * (0.05 + 0.34 * (1 - p.u * 0.6)) * (0.8 + 0.4 * p.jit);","const w = H * (0.04 + 0.30 * (1 - p.u * 0.5)) * (0.8 + 0.5 * p.jit);")
open(p+'sim_vehicles.js','w').write(v)

