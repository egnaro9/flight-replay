
p='/workspace/bh94/site/'
v=open(p+'sim_vehicles.js').read()
def rv(old,new):
    global v
    assert old in v, old
    v=v.replace(old,new,1)
rv("const mound = H * (0.6 + 1.55 * grow);","const mound = H * (0.7 + 2.0 * grow);")
rv("const colH = H * (0.55 + 1.15 * grow);","const colH = H * (0.45 + 0.80 * grow);")
rv("const s = H * p.sz * (0.52 + 0.50 * grow) * (0.70 + 0.40 * dome);\n          p.sp.scale.set(s * 1.7, s * 0.95, 1);","const s = H * p.sz * (0.50 + 0.46 * grow) * (0.70 + 0.40 * dome);\n          p.sp.scale.set(s * 1.8, s * 0.85, 1);")
rv("const s = H * p.sz * (0.34 + 0.50 * grow) * (1.0 + 0.28 * p.u);","const s = H * p.sz * (0.30 + 0.38 * grow) * (1.0 + 0.28 * p.u);")
rv("const s = H * (0.20 + 0.06 * f.idx) * flick;","const s = H * (0.28 + 0.08 * f.idx) * flick;")
open(p+'sim_vehicles.js','w').write(v)

