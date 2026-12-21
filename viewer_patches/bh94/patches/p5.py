
p='/workspace/bh94/site/'
g=open(p+'globe.js').read()
def rg(old,new):
    global g
    assert old in g, old
    g=g.replace(old,new,1)
rg("  PLUME_GRADE,\n  createStarfieldMaterial,","  PLUME_GRADE,\n  ORBITAL_EXPOSURE,\n  createStarfieldMaterial,")
# flare
rg("    // Compute target camera pos, lookAt, up for chase / onboard / pad\n","""    // BH-94: overexposed telephoto nozzle flare at Max Q (webcast shows a white-yellow circular flare on the ship nozzle)
    {
      const fl = this._ensureFlare();
      const flOn = this.camMode === 'chase' && F.family === 'starship' && activeTv && activeTv.valid && t > 52 && t < 104 && activeTp.thrust > 0.2 && this.camera.fov < 22;
      if (!flOn) {
        fl.visible = false;
      } else {
        const amt = smooth(52, 60, t) * (1 - smooth(92, 103, t)) * clamp(activeTp.thrust, 0, 1);
        const nz = activeGroup.position.clone().addScaledVector(activeAtt.nose, -rig.dim.totalH * 0.015);
        const d = this.camera.position.distanceTo(nz);
        fl.visible = amt > 0.02;
        fl.position.copy(nz);
        const pulse = 0.94 + 0.06 * Math.sin(wall * 23.0);
        fl.children[0].scale.setScalar(d * 0.070 * pulse);
        fl.children[0].material.opacity = 0.62 * amt;
        fl.children[1].scale.setScalar(d * 0.026 * pulse);
        fl.children[1].material.opacity = 0.98 * amt;
      }
    }

    // Compute target camera pos, lookAt, up for chase / onboard / pad
""")
rg("  _ensureMarine() {","""  _ensureFlare() {
    if (this._flare) return this._flare;
    const grp = new THREE.Group();
    grp.name = 'nozzleFlare';
    const mk = (col, order) => {
      const m = new THREE.SpriteMaterial({ map: getSoftTexture(), color: col, transparent: true, opacity: 0, depthWrite: false, depthTest: false, blending: THREE.AdditiveBlending });
      const sp = new THREE.Sprite(m);
      sp.renderOrder = order;
      sp.frustumCulled = false;
      return sp;
    };
    grp.add(mk(new THREE.Color(1.0, 0.86, 0.52).multiplyScalar(1.5), 6));
    grp.add(mk(new THREE.Color(1.0, 0.97, 0.86).multiplyScalar(3.2), 6.1));
    grp.visible = false;
    this.scene.add(grp);
    this._flare = grp;
    return grp;
  }

  _ensureMarine() {""")
open(p+'globe.js','w').write(g)

w=open(p+'wake.js').read()
def rw(old,new):
    global w
    assert old in w, old
    w=w.replace(old,new,1)
rw("const puffR = radius * (1.9 + 7.2 * Math.pow(ageFrac, 0.78)) * (0.82 + 0.36 * Math.sin(i * 4.7));","const puffR = radius * (1.9 + 7.2 * Math.pow(ageFrac, 0.78)) * (0.82 + 0.36 * Math.sin(i * 4.7)) * (1 + 4.2 * maxQ * smoothstep(0.04, 0.55, ageFrac));")
rw("const op = (0.34 + 0.14 * maxQ) * headIn","const op = (0.34 + 0.30 * maxQ) * headIn")
rw("      const driftR = radius * (0.4 + 3.4 * ageFrac);","      const driftR = radius * (0.4 + 3.4 * ageFrac) * (1 + 2.6 * maxQ * ageFrac);")
open(p+'wake.js','w').write(w)

h=open(p+'sim_pbr_wear.js').read()
def rh(old,new):
    global h
    assert old in h, old
    h=h.replace(old,new,1)
i=h.index("  if (withDecal) {\n    const ctx = albCanvas.getContext('2d');")
j=h.index("  const result = {",i)
new = r'''  if (withDecal) {
    const ctx = albCanvas.getContext('2d');
    // BH-94: crisper S42 marking. Dark panel, bold white lettering with a thin outline, drawn on both sides of the leeward
    // half so it reads from either onboard side.
    const drawDecal = (fx) => {
      const px = Math.round(w * fx);
      const py = Math.round(h * 0.215);
      const pw = Math.round(w * 0.118);
      const ph = Math.round(h * 0.215);
      ctx.save();
      ctx.fillStyle = 'rgba(16, 19, 24, 0.90)';
      ctx.fillRect(px, py, pw, ph);
      ctx.strokeStyle = 'rgba(214, 220, 228, 0.95)';
      ctx.lineWidth = Math.max(2, Math.round(w / 300));
      ctx.strokeRect(px + 2, py + 2, pw - 4, ph - 4);
      ctx.textAlign = 'center';
      ctx.textBaseline = 'middle';
      ctx.lineJoin = 'round';
      const label = (txt, cy, px2, weight) => {
        ctx.font = weight + ' ' + px2 + 'px "Arial Black", Impact, Arial, sans-serif';
        ctx.strokeStyle = 'rgba(0, 0, 0, 0.85)';
        ctx.lineWidth = Math.max(2, Math.round(px2 * 0.10));
        ctx.strokeText(txt, px + pw * 0.5, cy);
        ctx.fillStyle = '#ffffff';
        ctx.fillText(txt, px + pw * 0.5, cy);
      };
      label("DON'T PANIC", py + ph * 0.24, Math.round(ph * 0.150), '800');
      label('S42', py + ph * 0.66, Math.round(ph * 0.50), '900');
      ctx.restore();
    };
    drawDecal(0.640);
    drawDecal(0.140);
  }

'''
h=h[:i]+new+h[j:]
open(p+'sim_pbr_wear.js','w').write(h)
print('ok')

