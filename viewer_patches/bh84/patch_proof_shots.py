
import re
def patch(p, pairs):
    s=open(p).read()
    for old,new in pairs:
        assert s.count(old)==1,(p,old[:50],s.count(old))
        s=s.replace(old,new)
    open(p,'w').write(s)
D='/workspace/bh84/site/'
patch(D+'app.js',[("    setCamMode: (m) => setCamMode(m, false),\n    prepareSplit","    setCamMode: (m) => setCamMode(m, false),\n    setShot: (spec, cueT) => { if (globe && globe.setShot) globe.setShot(spec, cueT); },\n    prepareSplit")])
patch(D+'proof.js',[
("    autoBtn.classList.toggle('on', !!V.autoCam);\n","    autoBtn.classList.toggle('on', !!V.autoCam);\n    if (!V.autoCam && api.setShot) api.setShot(null);   // BH-84: per-cue shots belong to AUTO CAM only\n"),
("    if (api.getCamMode() !== S.cues[k].cam) api.setCamMode(S.cues[k].cam);\n","    if (api.getCamMode() !== S.cues[k].cam) api.setCamMode(S.cues[k].cam);\n    if (api.setShot) api.setShot(S.cues[k].shot || null, S.cues[k].t);   // BH-84: optional per-cue framing, see shots.js\n"),
])
print('ok')
