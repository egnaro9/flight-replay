import sys
root=sys.argv[1]
v=open(root+'/sim_vehicles.js').read(); g=open(root+'/globe.js').read()
def rep(src,a,b,cnt=1):
    assert src.count(a)==cnt,(a[:70],src.count(a))
    return src.replace(a,b)
# ---- sim_vehicles.js: real imagery draped on the pad terrain disc ----
v=rep(v,"""  const texSet = getTextures();
  const groundFadeUniform = { value: 1.0 };
""","""  const texSet = getTextures();
  const groundFadeUniform = { value: 1.0 };
  // BH-93: static baked aerial imagery (+-1 km around the pad) draped 1:1 on this terrain disc. Off until
  // globe.js hands over a texture through userData.setGroundImagery, so pads without imagery are unchanged.
  const gImg = {
    tex: { value: null }, mix: { value: 0.0 }, k: { value: 1.0 }, azCS: { value: new THREE.Vector2(0, 1) }, half: { value: 1.0 },
  };
""")
v=rep(v,"""    shader.uniforms.uGroundFade = groundFadeUniform;
""","""    shader.uniforms.uGroundFade = groundFadeUniform;
    shader.uniforms.uGndTex = gImg.tex;
    shader.uniforms.uGndMix = gImg.mix;
    shader.uniforms.uGndK = gImg.k;
    shader.uniforms.uGndAS = gImg.azCS;
    shader.uniforms.uGndHalf = gImg.half;
""")
v=rep(v,"""      .replace('#include <common>', '#include <common>\\nuniform float uRmax;\\nuniform float uGroundFade;\\nvarying vec2 vPadLocalXZ;')
""","""      .replace('#include <common>', '#include <common>\\nuniform float uRmax;\\nuniform float uGroundFade;\\nvarying vec2 vPadLocalXZ;\\nuniform sampler2D uGndTex;\\nuniform float uGndMix;\\nuniform float uGndK;\\nuniform vec2 uGndAS;\\nuniform float uGndHalf;')
      .replace('#include <color_fragment>', `#include <color_fragment>
        if (uGndMix > 0.001) {
          // local frame: +Z is opposite the launch azimuth, +X is right of it. uGndAS = (cos az, sin az); uGndK = km per local unit.
          float gFwd = -vPadLocalXZ.y, gRt = vPadLocalXZ.x;
          float gEast = (gFwd * uGndAS.y + gRt * uGndAS.x) * uGndK;
          float gNorth = (gFwd * uGndAS.x - gRt * uGndAS.y) * uGndK;
          vec2 gUv = clamp(vec2(0.5 + gEast / (2.0 * uGndHalf), 0.5 + gNorth / (2.0 * uGndHalf)), 0.002, 0.998);
          vec3 gLin = pow(max(texture2D(uGndTex, gUv).rgb, vec3(0.0)), vec3(2.2)) * 0.9;
          diffuseColor.rgb = mix(diffuseColor.rgb, gLin, clamp(uGndMix, 0.0, 1.0));
        }`)
""")
v=rep(v,"""    seaMat.opacity = 0.80 * f;
    foamMat.opacity = 0.38 * f;""","""    const seaK = gImg.mix.value > 0.5 ? 0.0 : 1.0;   // real imagery already shows the real sea and surf
    seaMat.opacity = 0.80 * f * seaK;
    foamMat.opacity = 0.38 * f * seaK;""")
v=rep(v,"""  g.userData.ground = ground;
""","""  g.userData.ground = ground;
  g.userData.setGroundImagery = (tex, azRad, kmPerLocal, halfKm) => {
    gImg.tex.value = tex;
    gImg.azCS.value.set(Math.cos(azRad), Math.sin(azRad));
    gImg.k.value = kmPerLocal;
    gImg.half.value = halfKm;
    gImg.mix.value = tex ? 1.0 : 0.0;
  };
""")
open(root+'/sim_vehicles.js','w').write(v)
# ---- globe.js ----
g=rep(g,"const PAD_ASSET_VER = '?v=20261220s';","""const PAD_ASSET_VER = '?v=20261220s';

// BH-93: pad-scale aerial tiles (+-1 km, about 1 m/px) centred on each launch pad, draped on the 3D pad terrain disc.
const PAD_GROUND = {
  starbase: { lat: 25.996, lon: -97.155 },
  slc40: { lat: 28.5619, lon: -80.5772 },
  lc39a: { lat: 28.6083, lon: -80.6041 },
  lc39b: { lat: 28.6272, lon: -80.6208 },
  lc36: { lat: 28.4696, lon: -80.5393 },
};
const PAD_GROUND_HALF_KM = 1.0;
function resolvePadGroundKey(site) {
  if (!site || !isNum(site.lat) || !isNum(site.lon)) return null;
  let best = null, bd = 1.5;
  for (const k of Object.keys(PAD_GROUND)) {
    const p = PAD_GROUND[k];
    const dy = (site.lat - p.lat) * 111.19, dx = (site.lon - p.lon) * 111.19 * Math.cos(p.lat * Math.PI / 180);
    const d = Math.hypot(dx, dy);
    if (d < bd) { bd = d; best = k; }
  }
  return best;
}""")
g=rep(g,"    this._tightSatCache = {};\n","    this._tightSatCache = {};\n    this._padGroundCache = {};\n")
g=rep(g,"  setImageryMode(mode, customUrl, lockedOffline) {","""  _loadPadGround(F, rig) {
    const key = resolvePadGroundKey(F && F.site);
    const setter = rig && rig.padMesh && rig.padMesh.userData ? rig.padMesh.userData.setGroundImagery : null;
    if (!key || !setter) return;
    const stackKm = REAL_STACK_H_KM[F.family] || REAL_STACK_H_KM.falcon;
    const kmPerLocal = stackKm / rig.dim.totalH;
    const az = isNum(F.azimuth) ? F.azimuth * DEG : this.az;
    const apply = (tex) => { if (this.simRig === rig) setter(tex, az, kmPerLocal, PAD_GROUND_HALF_KM); };
    if (this._padGroundCache[key]) { apply(this._padGroundCache[key]); return; }
    const loader = new THREE.TextureLoader();
    const maxAniso = Math.min(8, this.renderer.capabilities.getMaxAnisotropy ? this.renderer.capabilities.getMaxAnisotropy() : 4);
    loader.load('./assets/pads/' + key + '_ground_2048.webp' + PAD_ASSET_VER, (tex) => {
      tex.wrapS = THREE.ClampToEdgeWrapping;
      tex.wrapT = THREE.ClampToEdgeWrapping;
      tex.minFilter = THREE.LinearMipmapLinearFilter;
      tex.magFilter = THREE.LinearFilter;
      tex.anisotropy = maxAniso;
      tex.flipY = true;
      tex.needsUpdate = true;
      this._padGroundCache[key] = tex;
      apply(tex);
    }, undefined, () => {});
  }

  setImageryMode(mode, customUrl, lockedOffline) {""")
g=rep(g,"""    this.flightGroup.add(this.simRig.root);
    this._rebuild();""","""    this.flightGroup.add(this.simRig.root);
    this._loadPadGround(F, this.simRig);
    this._rebuild();""")
open(root+'/globe.js','w').write(g)
print('ok')
