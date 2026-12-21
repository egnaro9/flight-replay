
p='/workspace/bh94/site/'
g=open(p+'globe.js').read()
def rg(old,new):
    global g
    assert old in g, old
    g=g.replace(old,new,1)
rg("this.coastLines.visible = isGlobe || simAltRef > 0.01;","this.coastLines.visible = (isGlobe || simAltRef > 0.01) && !this._marineWant;")
# colors: three-stage (cue 7 slate, cue 8 haze, cue 10 sea)
rg("""    const k = smooth(402.0, 407.0, want.t);
    const hz = [0.292, 0.398, 0.357], hz10 = [0.482, 0.549, 0.580];
    const zen10 = [0.505, 0.580, 0.600];
    const far10 = [0.290, 0.420, 0.480], near10 = [0.235, 0.345, 0.400];
    const mix3 = (a, b, x) => [a[0] + (b[0] - a[0]) * x, a[1] + (b[1] - a[1]) * x, a[2] + (b[2] - a[2]) * x];
    const sH = mix3(hz, hz10, k), sZ = mix3(hz, zen10, k), sF = mix3(hz, far10, k), sN = mix3([0.27, 0.37, 0.33], near10, k);""",
"""    const k = smooth(402.0, 407.0, want.t);
    const k7 = 1 - smooth(374.5, 378.5, want.t);
    const hz = [0.292, 0.398, 0.357], hz10 = [0.482, 0.549, 0.580];
    const slate = [0.13, 0.205, 0.275];
    const zen10 = [0.505, 0.580, 0.600];
    const far10 = [0.290, 0.420, 0.480], near10 = [0.235, 0.345, 0.400];
    const mix3 = (a, b, x) => [a[0] + (b[0] - a[0]) * x, a[1] + (b[1] - a[1]) * x, a[2] + (b[2] - a[2]) * x];
    const sH = mix3(mix3(hz, slate, k7), hz10, k), sZ = mix3(mix3(hz, slate, k7), zen10, k), sF = mix3(mix3(hz, slate, k7), far10, k), sN = mix3(mix3(hz, slate, k7), near10, k);""")
open(p+'globe.js','w').write(g)
v=open(p+'sim_vehicles.js').read()
def rv(old,new):
    global v
    assert old in v, old
    v=v.replace(old,new,1)
rv("""          const r = mound * p.radFrac * (0.92 + 0.10 * sw);
          const s = H * p.sz * (0.40 + 0.46 * grow);
          p.sp.scale.set(s * 1.55, s * 0.92, 1);
          p.sp.position.set(Math.cos(p.a) * r, Math.max(s * 0.30, H * 0.05 * grow) + H * 0.10 * p.radFrac * grow * (0.7 + 0.3 * sw), Math.sin(p.a) * r);""",
"""          const r = mound * p.radFrac * (0.92 + 0.10 * sw);
          const dome = Math.sqrt(Math.max(0, 1 - p.radFrac * p.radFrac * 0.9));
          const s = H * p.sz * (0.44 + 0.50 * grow) * (0.80 + 0.45 * dome);
          p.sp.scale.set(s * 1.35, s * 1.05, 1);
          p.sp.position.set(Math.cos(p.a) * r, s * 0.34 + H * 0.55 * dome * grow * (0.30 + 0.70 * p.phase) * (0.92 + 0.08 * sw), Math.sin(p.a) * r);""")
rv("const s = H * (0.10 + 0.04 * f.idx) * flick;","const s = H * (0.20 + 0.06 * f.idx) * flick;")
rv("f.mat.opacity = 0.85 * fireFade * flick;","f.mat.opacity = 1.0 * fireFade * flick;")
open(p+'sim_vehicles.js','w').write(v)

