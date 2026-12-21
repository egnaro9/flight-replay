
p='/workspace/bh94/site/'
v=open(p+'sim_vehicles.js').read()
def rep(old,new):
    global v
    assert old in v, old
    v=v.replace(old,new,1)
rep("const lateral = H * (-0.95 * rise)","const lateral = H * (0.80 * rise)")
rep("const depth = H * (-0.22 * rise)","const depth = H * (0.18 * rise)")
rep("(1 - smooth(0.55, 1.0, age)) * 0.80;","(1 - smooth(0.45, 1.0, age)) * 0.74 * (1 - smooth(11.0, 19.0, t));")
rep("const k = (0.62 + 0.52 * dayMul) * (1 - 0.18 * age);","const k = (0.74 + 0.52 * dayMul) * (1 - 0.12 * age);")
rep("const show = t >= -3.2 && t <= 26.0 && (thrust > 0.02 || t > -3.0);","const show = t >= -6.5 && t <= 26.0;")
rep("const env = smooth(-3.2, -0.5, t) * (1 - smooth(12.0, 25.0, t));","const env = (0.16 * smooth(-6.5, -4.0, t) + 0.84 * smooth(-3.2, -0.5, t)) * (1 - smooth(12.0, 25.0, t));")
rep("const dt = Math.max(0, t + 3.2);","const dt = Math.max(0, t + 3.2) + 1.2 * smooth(-6.5, -3.2, t) * (1 - smooth(-3.2, -3.0, t));")
rep("const sc = R * (6.4 + age * 16.5);","const sc = R * (5.4 + age * 13.5);")
rep("(0.80 - 0.20 * age) * steamThin","(0.62 - 0.18 * age) * steamThin")
rep("const sc = R * (6.2 + age * 14.5);","const sc = R * (5.4 + age * 12.0);")
rep("p.mat.opacity = env * Math.sin(age * Math.PI) * 0.70 * steamThin;","p.mat.opacity = env * Math.sin(age * Math.PI) * 0.62 * steamThin;")
open(p+'sim_vehicles.js','w').write(v)

