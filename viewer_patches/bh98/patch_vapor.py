
p='/workspace/flight-replay-pages-deploy/sim_vehicles.js'; s=open(p).read()
a="    update(qKpa, wall, mach, altKm) {\n      // Transonic condensation peak"
assert a in s
s=s.replace(a,"    update(qKpa, wall, mach, altKm, camScale) {\n      // Transonic condensation peak")
b="      mat.uniforms.uIntensity.value = inten;\n      mat.uniforms.uTime.value = wall;\n      const s = 0.90 + 0.22 * inten;"
assert b in s
s=s.replace(b,"      // BH-98: the ONBOARD camera sits inside the cone, so it is thinned there to a faint haze (no white-out)\n      mat.uniforms.uIntensity.value = inten * (isNum(camScale) ? camScale : 1);\n      mat.uniforms.uTime.value = wall;\n      const s = 0.90 + 0.22 * inten;")
open(p,'w').write(s)
p='/workspace/flight-replay-pages-deploy/globe.js'; s=open(p).read()
c="rig.vaporCone.update(qKpa, wall, machNum, altKm);"
assert c in s
s=s.replace(c,"rig.vaporCone.update(qKpa, wall, machNum, altKm, this.camMode === 'onboard' ? 0.2 : 1);")
open(p,'w').write(s)
p='/workspace/flight-replay-pages-deploy/verify/ss15.json'; s=open(p).read()
assert '"along": 0.88' in s
s=s.replace('"along": 0.88','"along": 0.8').replace('(along 0.88)','(along 0.80)')
open(p,'w').write(s)
import json
d=json.load(open(p)); cc=d['camera_cues']
jobs=[dict(flight='ss15',t=46,cam='onboard',shot=cc[3]['shot'],cueT=cc[3]['t'],name='cue2_T46'),dict(flight='ss15',t=60,cam='onboard',shot=cc[3]['shot'],cueT=cc[3]['t'],name='cue2_T60')]
json.dump(jobs,open('/workspace/flight-replay-w/jobs_c2.json','w'))
