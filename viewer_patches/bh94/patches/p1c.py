
p='/workspace/bh94/site/'
v=open(p+'sim_vehicles.js').read()
def rep(old,new):
    global v
    assert old in v, old
    v=v.replace(old,new,1)
rep("const lateral = H * (0.80 * rise)","const lateral = H * (0.30 * rise)")
rep("const depth = H * (0.18 * rise)","const depth = H * (-0.95 * rise)")
rep("      const steamThin =","      const wide = 0.50 + 0.36 * smooth(-5.5, -0.5, t);\n      const steamThin =")
# trench
rep("const dist = R * (2.2 + age * 21.0 * p.speed);","const dist = wide * R * (2.2 + age * 21.0 * p.speed);")
rep("          p.sp.scale.set(sc * 1.28, sc * 0.96, 1);\n\n          const warm = Math.pow(1 - age, 1.35) * engineNear;","          p.sp.scale.set(sc * 1.28, sc * 0.96, 1);\n          p.sp.position.y = Math.max(p.sp.position.y, sc * 0.30);\n\n          const warm = Math.pow(1 - age, 1.35) * engineNear;")
rep("const rad = R * (3.2 + age * 18.0 * p.speed);","const rad = wide * R * (3.2 + age * 18.0 * p.speed);")
rep("          p.sp.scale.set(sc * 1.38, sc * 0.72, 1);","          p.sp.scale.set(sc * 1.38, sc * 0.72, 1);\n          p.sp.position.y = Math.max(p.sp.position.y, sc * 0.16);")
rep("const rad = R * (3.0 + age * 15.5 * p.speed);","const rad = wide * R * (3.0 + age * 15.5 * p.speed);")
rep("          p.sp.scale.set(sc * 1.22, sc * 0.94, 1);","          p.sp.scale.set(sc * 1.22, sc * 0.94, 1);\n          p.sp.position.y = Math.max(p.sp.position.y, sc * 0.30);")
rep("          p.sp.scale.set(sc * 1.1, sc * 0.98, 1);","          p.sp.scale.set(sc * 1.1, sc * 0.98, 1);\n          p.sp.position.y = Math.max(p.sp.position.y, sc * 0.28);")
open(p+'sim_vehicles.js','w').write(v)

