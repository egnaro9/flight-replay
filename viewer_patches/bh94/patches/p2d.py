
p='/workspace/bh94/site/'
g=open(p+'globe.js').read()
def rg(old,new):
    global g
    assert old in g, old
    g=g.replace(old,new,1)
rg("    this.cloudMat.visible = false;\n    this.atmoMat.visible = false;\n  }","    this.cloudMat.visible = false;\n    this.atmoMat.visible = false;\n    if (this.skyDome) this.skyDome.visible = false;\n  }")
rg("hz10 = [0.482, 0.549, 0.580];","hz10 = [0.405, 0.468, 0.470];")
rg("const zen10 = [0.505, 0.580, 0.600];","const zen10 = [0.43, 0.495, 0.49];")
open(p+'globe.js','w').write(g)
v=open(p+'sim_vehicles.js').read()
def rv(old,new):
    global v
    assert old in v, old
    v=v.replace(old,new,1)
rv("""      color: i < 2 ? 0xffdfa8 : 0xff7b28,
      transparent: true,
      opacity: 0,
      depthWrite: false,
      blending: THREE.AdditiveBlending,
    });
    const sp = new THREE.Sprite(mat);
    sp.renderOrder = 3.5;
    group.add(sp);
    fires.push({ sp, mat, idx: i });""","""      color: i < 2 ? 0xffc27a : 0xff7a22,
      transparent: true,
      opacity: 0,
      depthWrite: false,
      blending: THREE.NormalBlending,
    });
    const sp = new THREE.Sprite(mat);
    sp.renderOrder = 3.5;
    group.add(sp);
    fires.push({ sp, mat, idx: i });""")
rv("const mound = H * (0.45 + 1.05 * grow);","const mound = H * (0.6 + 1.55 * grow);")
rv("const s = H * p.sz * (0.62 + 0.55 * grow) * (0.70 + 0.40 * dome);\n          p.sp.scale.set(s * 1.5, s * 1.05, 1);\n          p.sp.position.set(Math.cos(p.a) * r, s * 0.32 + H * 0.46 * dome * grow * (0.25 + 0.75 * p.phase) * (0.92 + 0.08 * sw), Math.sin(p.a) * r);",
   "const s = H * p.sz * (0.52 + 0.50 * grow) * (0.70 + 0.40 * dome);\n          p.sp.scale.set(s * 1.7, s * 0.95, 1);\n          p.sp.position.set(Math.cos(p.a) * r, s * 0.30 + H * 0.20 * dome * grow * (0.25 + 0.75 * p.phase) * (0.92 + 0.08 * sw), Math.sin(p.a) * r);")
rv("const y = colH * (0.12 + 1.05 * p.u) + H * 0.05 * dtSplash * 0.05;","const y = colH * (0.10 + 0.95 * p.u) + H * 0.05 * dtSplash * 0.05;")
rv("f.sp.position.set((f.idx - 2) * R * 1.4, Math.max(R * (1.2 + f.idx * 0.35), s * 0.4), (f.idx % 2 - 0.5) * R * 0.8);","f.sp.position.set((f.idx - 1.2) * R * 3.2, Math.max(R * (1.2 + f.idx * 0.35), s * 0.45), (f.idx % 2 - 0.5) * R * 2.0 + H * 0.45);")
rv("f.mat.opacity = 1.0 * fireFade * flick;","f.mat.opacity = 0.80 * fireFade * flick;")
open(p+'sim_vehicles.js','w').write(v)

