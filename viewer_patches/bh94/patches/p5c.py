
p='/workspace/bh94/site/'
h=open(p+'sim_pbr_wear.js').read()
def rh(old,new):
    global h
    assert old in h, old
    h=h.replace(old,new,1)
rh("const pw = Math.round(w * 0.118);\n      const ph = Math.round(h * 0.215);","const pw = Math.round(w * 0.100);\n      const ph = Math.round(h * 0.180);")
rh("ctx.fillStyle = 'rgba(16, 19, 24, 0.90)';\n      ctx.fillRect(px, py, pw, ph);\n      ctx.strokeStyle = 'rgba(214, 220, 228, 0.95)';\n      ctx.lineWidth = Math.max(2, Math.round(w / 300));\n      ctx.strokeRect(px + 2, py + 2, pw - 4, ph - 4);\n","ctx.fillStyle = 'rgba(14, 17, 22, 0.52)';\n      ctx.fillRect(px, py, pw, ph);\n")
rh("ctx.strokeStyle = 'rgba(0, 0, 0, 0.85)';","ctx.strokeStyle = 'rgba(0, 0, 0, 0.70)';")
rh("// BH-94: crisper S42 marking. Dark panel, bold white lettering with a thin outline,","// BH-94: crisper S42 marking. Faint dark backing, bold white lettering with a thin outline,")
open(p+'sim_pbr_wear.js','w').write(h)
s=open(p+'sim_shaders.js').read()
def rs(old,new):
    global s
    assert old in s, old
    s=s.replace(old,new,1)
rs("col = mix(col, vec3(0.92, 0.44, 0.18), twi * 0.20 * smoothstep(0.20, 0.80, tauR));","col = mix(col, vec3(0.92, 0.44, 0.18), twi * 0.20 * (1.0 - 0.75 * uOrb) * smoothstep(0.20, 0.80, tauR));")
rs("  lit += (twiOrange * twiCore * 0.09 + twiAmber * twiGold * 0.045) * (0.50 + 0.50 * land) * twiMask;","  lit += (twiOrange * twiCore * 0.09 + twiAmber * twiGold * 0.045) * (0.50 + 0.50 * land) * twiMask * (1.0 - 0.6 * uOrb);")
open(p+'sim_shaders.js','w').write(s)
g=open(p+'globe.js').read()
old="fl.children[0].scale.setScalar(d * 0.034 * pulse);\n        fl.children[0].material.opacity = 0.55 * amt;"
assert old in g
g=g.replace(old,"fl.children[0].scale.setScalar(d * 0.028 * pulse);\n        fl.children[0].material.opacity = 0.42 * amt;")
open(p+'globe.js','w').write(g)

