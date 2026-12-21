
p='/workspace/bh94/site/'
h=open(p+'sim_pbr_wear.js').read()
old="starshipNoseHull: createStarshipHullMaps({ ...options, withDecal: false }),"
assert old in h
h=h.replace(old,"starshipNoseHull: createStarshipHullMaps({ ...options, withDecal: true }),")
open(p+'sim_pbr_wear.js','w').write(h)
w=open(p+'wake.js').read()
def rw(old,new):
    global w
    assert old in w, old
    w=w.replace(old,new,1)
rw("* (1 + 4.2 * maxQ * smoothstep(0.04, 0.55, ageFrac));","* (1 + 3.6 * maxQ * smoothstep(0.14, 0.85, ageFrac));")
rw("this._cMaxQ = new THREE.Color(0.46, 0.48, 0.52);","this._cMaxQ = new THREE.Color(0.40, 0.42, 0.46);")
rw("if (maxQ > 0.01 && ageFrac < 0.35) {\n        this._col.lerp(this._cMaxQ, maxQ * 0.45);","if (maxQ > 0.01) {\n        this._col.lerp(this._cMaxQ, maxQ * 0.85 * smoothstep(0.04, 0.3, ageFrac));")
open(p+'wake.js','w').write(w)
g=open(p+'globe.js').read()
def rg(old,new):
    global g
    assert old in g, old
    g=g.replace(old,new,1)
rg("fl.children[0].scale.setScalar(d * 0.070 * pulse);\n        fl.children[0].material.opacity = 0.62 * amt;\n        fl.children[1].scale.setScalar(d * 0.026 * pulse);","fl.children[0].scale.setScalar(d * 0.034 * pulse);\n        fl.children[0].material.opacity = 0.55 * amt;\n        fl.children[1].scale.setScalar(d * 0.013 * pulse);")
open(p+'globe.js','w').write(g)

