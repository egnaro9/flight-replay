import sys
root=sys.argv[1]
g=open(root+'/globe.js').read(); s=open(root+'/sim_shaders.js').read()
def rep(src,a,b,cnt=1):
    assert src.count(a)==cnt,(a[:60],src.count(a))
    return src.replace(a,b)
# --- bounds ---
g=rep(g,"""  vandenberg: { latMin: 34.498360698, latMax: 34.765839302, lonMin: -120.744339302, lonMax: -120.476860698 },
};""","""  vandenberg: { latMin: 34.498360698, latMax: 34.765839302, lonMin: -120.744339302, lonMax: -120.476860698 },
  mahia: { latMin: -39.395904218, latMax: -39.126095782, lonMin: 177.690766185, lonMax: 178.039233815 },
};""")
g=rep(g,"""  vandenberg: { latMin: 32.8321, latMax: 36.4321, lonMin: -122.4106, lonMax: -118.8106 },
};""","""  vandenberg: { latMin: 32.8321, latMax: 36.4321, lonMin: -122.4106, lonMax: -118.8106 },
  mahia: { latMin: -41.059722907, latMax: -37.462277093, lonMin: 175.774194218, lonMax: 179.955805782 },
};

// BH-93: sharp RGBA inner tier (3 to 6 m/px, alpha = aerial coverage x border feather) over the 27 km patch.
const TIGHT_SAT_BOUNDS = {
  starbase: { latMin: 25.96, latMax: 26.03, lonMin: -97.19, lonMax: -97.12 },
  canaveral: { latMin: 28.525, latMax: 28.645, lonMin: -80.645, lonMax: -80.535 },
};
const PAD_ASSET_VER = '?v=20261220s';""")
# --- resolver ---
g=rep(g,"""      if (s.lat > 31) return 'vandenberg';""","""      if (s.lat < -30 && s.lon > 150) return 'mahia';
      if (s.lat > 31) return 'vandenberg';""")
# --- caches ---
g=rep(g,"    this._regSatCache = {};\n","    this._regSatCache = {};\n    this._tightSatCache = {};\n")
# --- versioned urls ---
g=rep(g,"loader.load('./assets/pads/' + siteKey + '_sat_2048.webp', (tex)","loader.load('./assets/pads/' + siteKey + '_sat_2048.webp' + PAD_ASSET_VER, (tex)")
g=rep(g,"loader.load('assets/pads/' + siteKey + '_regional_2048.webp', (tex)","loader.load('./assets/pads/' + siteKey + '_regional_2048.webp' + PAD_ASSET_VER, (tex)")
# --- tight loader ---
g=rep(g,"  setImageryMode(mode, customUrl, lockedOffline) {","""  _loadTightSatPatch(siteKey) {
    if (!this.earthMat || !this.earthMat.uniforms) return;
    const u = this.earthMat.uniforms;
    const b = TIGHT_SAT_BOUNDS[siteKey];
    if (!b) {
      u.uTightSatMix.value = 0.0;
      return;
    }
    const apply = (tex) => {
      u.uTightSatTex.value = tex;
      u.uTightBounds.value.set(b.latMin * DEG, b.latMax * DEG, b.lonMin * DEG, b.lonMax * DEG);
      u.uTightSatMix.value = 1.0;
    };
    if (this._tightSatCache[siteKey]) {
      apply(this._tightSatCache[siteKey]);
      return;
    }
    u.uTightSatMix.value = 0.0;
    const loader = new THREE.TextureLoader();
    const maxAniso = Math.min(8, this.renderer.capabilities.getMaxAnisotropy ? this.renderer.capabilities.getMaxAnisotropy() : 4);
    loader.load('./assets/pads/' + siteKey + '_tight_2048.webp' + PAD_ASSET_VER, (tex) => {
      tex.wrapS = THREE.ClampToEdgeWrapping;
      tex.wrapT = THREE.ClampToEdgeWrapping;
      tex.minFilter = THREE.LinearMipmapLinearFilter;
      tex.magFilter = THREE.LinearFilter;
      tex.anisotropy = maxAniso;
      tex.flipY = true;
      tex.needsUpdate = true;
      this._tightSatCache[siteKey] = tex;
      if (this._activeSiteKey === siteKey) apply(tex);
    }, undefined, () => {
      if (this._activeSiteKey === siteKey) u.uTightSatMix.value = 0.0;
    });
  }

  setImageryMode(mode, customUrl, lockedOffline) {""")
g=rep(g,"    this._loadPadSatPatch(siteKey);\n","    this._loadPadSatPatch(siteKey);\n    this._loadTightSatPatch(siteKey);\n")
# --- shader ---
s=rep(s,"uniform float uPadSatMix;\n","uniform float uPadSatMix;\nuniform sampler2D uTightSatTex;\nuniform vec4 uTightBounds;\nuniform float uTightSatMix;\n")
s=rep(s,"      uPadSatMix: { value: 0.0 },\n","      uPadSatMix: { value: 0.0 },\n      uTightSatTex: { value: null },\n      uTightBounds: { value: new THREE.Vector4(0, 1, 0, 1) },\n      uTightSatMix: { value: 0.0 },\n")
s=rep(s,"""        padSatActive = satW;
      }
    }
""","""        padSatActive = satW;
      }
    }

    // BH-93 sharp inner tier (3 to 6 m/px RGBA, alpha already carries aerial coverage x border feather).
    // Same lat/lon equirect mapping as the 27 km patch; blends over it so there is no seam.
    if (uTightSatMix > 0.001) {
      vec2 tUv = vec2(
        (lon - uTightBounds.z) / max(uTightBounds.w - uTightBounds.z, 1e-6),
        (lat - uTightBounds.x) / max(uTightBounds.y - uTightBounds.x, 1e-6)
      );
      if (tUv.x > 0.0 && tUv.x < 1.0 && tUv.y > 0.0 && tUv.y < 1.0) {
        vec4 tS = texture2D(uTightSatTex, tUv);
        float tW = clamp(tS.a * uTightSatMix, 0.0, 1.0);
        vec3 tLin = pow(max(tS.rgb, vec3(0.0)), vec3(2.2));
        albedo = mix(albedo, tLin, tW);
        padSatActive = max(padSatActive, tW);
      }
    }
""")
open(root+'/globe.js','w').write(g); open(root+'/sim_shaders.js','w').write(s)
print('ok')
