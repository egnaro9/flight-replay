
p='/workspace/flight-replay-pages-deploy/sim_vehicles.js'; s=open(p).read()
def rep(old,new):
    global s
    assert s.count(old)==1, (s.count(old), old[:70])
    s=s.replace(old,new)

# ---- Falcon 9 first stage ----
rep("""  raceway.position.set(R * 0.98, bodyH * 0.5, 0);
  g.add(raceway);
""","""  raceway.position.set(R * 0.98, bodyH * 0.5, 0);
  g.add(raceway);
  // BH-98: panel seam rings on the white barrel, a grey reuse soot band above the octaweb, a second thin conduit
  // beside the LOX raceway and a lower flange ring on the octaweb skirt.
  instRings(g, R * 1.003, H * 0.09, bodyH * 0.985, 13, R * 0.0055, new THREE.MeshStandardMaterial({ color: 0x9aa3ad, metalness: 0.5, roughness: 0.55 }), 40);
  const sootBand = new THREE.Mesh(new THREE.CylinderGeometry(R * 1.004, R * 1.004, bodyH * 0.14, 32, 1, true),
    new THREE.MeshStandardMaterial({ color: 0x77726c, metalness: 0.1, roughness: 0.9 }));
  sootBand.position.y = H * 0.068 + bodyH * 0.07;
  g.add(sootBand);
  const conduit = new THREE.Mesh(new THREE.BoxGeometry(R * 0.06, bodyH * 0.9, R * 0.06), blackMat);
  conduit.position.set(R * 0.97, bodyH * 0.5, R * 0.17);
  g.add(conduit);
""")
rep("""    legGroup.add(hinge);
    g.add(legGroup);""","""    legGroup.add(hinge);
    // BH-98: A-frame brace and a feet pad so the folded leg reads as a tapered black carbon leg
    const brace = new THREE.Mesh(new THREE.CylinderGeometry(R * 0.03, R * 0.03, legH * 0.62, 6), strutMat);
    brace.position.set(R * 1.0, legH * 0.42, R * 0.10);
    brace.rotation.z = 0.10;
    legGroup.add(brace);
    const foot = new THREE.Mesh(new THREE.BoxGeometry(R * 0.20, R * 0.10, R * 0.20), titaniumMat);
    foot.position.set(R * 1.08, legH * 0.02 + R * 0.12, 0);
    legGroup.add(foot);
    g.add(legGroup);""")
# ---- Falcon 9 upper ----
rep("""  // Subtle vertical fairing-half separation seam lines on +-X""","""  // BH-98: stage 2 panel rings, fairing separation ring and a dark nose cap
  instRings(g, R * 1.003, H * 0.04, s2H * 0.96, 3, R * 0.006, seamMat, 32);
  const fairRing = new THREE.Mesh(new THREE.TorusGeometry(fR * 1.002, fR * 0.006, 4, 40), seamMat);
  fairRing.rotation.x = Math.PI * 0.5;
  fairRing.position.y = s2H + fairBaseH + fairCylH;
  g.add(fairRing);
  const fairCap = new THREE.Mesh(new THREE.SphereGeometry(fR * 0.11, 12, 8), new THREE.MeshStandardMaterial({ color: 0x2b2f36, metalness: 0.3, roughness: 0.5 }));
  fairCap.position.y = s2H + fairBaseH + fairCylH + fairNoseH * 0.985;
  g.add(fairCap);

  // Subtle vertical fairing-half separation seam lines on +-X""")

# ---- Electron + New Glenn builders ----
new_builders = r'''
// BH-98: dedicated Electron geometry. 1.2 m carbon composite body (matte black), Rutherford octaweb skirt with 9 small
// nozzles, silver stage separation ring, white Rocket Lab band markings and vertical lettering.
function buildElectronFirst(dim) {
  const g = new THREE.Group();
  const R = dim.radius, H = dim.firstH;
  const carbon = new THREE.MeshStandardMaterial({ color: 0x15181d, metalness: 0.34, roughness: 0.46, envMapIntensity: 1.2 });
  const whiteMat = new THREE.MeshStandardMaterial({ color: 0xe9edf0, metalness: 0.1, roughness: 0.5 });
  const silver = new THREE.MeshStandardMaterial({ color: 0xa4acb6, metalness: 0.85, roughness: 0.3 });
  const darkMetal = new THREE.MeshStandardMaterial({ color: 0x20252c, metalness: 0.7, roughness: 0.4 });
  const bellMat = new THREE.MeshStandardMaterial({ color: 0x353a42, metalness: 0.86, roughness: 0.3, side: THREE.DoubleSide });
  const throatMat = new THREE.MeshStandardMaterial({ color: 0x22160c, emissive: new THREE.Color(0xffb454), emissiveIntensity: 0.0, roughness: 0.4, metalness: 0.2 });

  const bodyH = H * 0.955;
  const body = new THREE.Mesh(new THREE.CylinderGeometry(R, R, bodyH, 36), carbon);
  body.position.y = bodyH * 0.5;
  g.add(body);
  instRings(g, R * 1.004, H * 0.10, bodyH * 0.97, 5, R * 0.01, darkMetal, 36);

  const skirtH = H * 0.05;
  const skirt = new THREE.Mesh(new THREE.CylinderGeometry(R * 1.01, R * 1.07, skirtH, 24), darkMetal);
  skirt.position.y = skirtH * 0.5;
  g.add(skirt);
  const bellLen = R * 0.52;
  const centerBell = makeEngineBell(R * 0.10, R * 0.21, bellLen, bellMat, throatMat);
  centerBell.position.set(0, H * 0.008, 0);
  g.add(centerBell);
  for (let i = 0; i < 8; i++) {
    const a = (i / 8) * Math.PI * 2;
    const bell = makeEngineBell(R * 0.09, R * 0.19, bellLen, bellMat, throatMat);
    bell.position.set(Math.cos(a) * R * 0.64, H * 0.010, Math.sin(a) * R * 0.64);
    g.add(bell);
  }

  // White Rocket Lab markings: two bands and vertical lettering on opposite sides
  for (const f of [0.90, 0.18]) {
    const band = new THREE.Mesh(new THREE.CylinderGeometry(R * 1.006, R * 1.006, H * 0.028, 36, 1, true), whiteMat);
    band.position.y = bodyH * f;
    g.add(band);
  }
  const letterTex = lettersTexture('ROCKET LAB', 128, 640, '#f4f6f8');
  const letterMat = new THREE.MeshBasicMaterial({ map: letterTex, transparent: true, depthWrite: false, toneMapped: false });
  for (const th0 of [Math.PI * 0.5 - 0.2, Math.PI * 1.5 - 0.2]) {
    const letters = new THREE.Mesh(new THREE.CylinderGeometry(R * 1.007, R * 1.007, bodyH * 0.5, 16, 1, true, th0, 0.4), letterMat);
    letters.position.y = bodyH * 0.55;
    letters.userData.noShadow = true;
    letters.renderOrder = 3;
    g.add(letters);
  }

  // Silver stage separation ring on top
  const sepRing = new THREE.Mesh(new THREE.CylinderGeometry(R * 1.012, R * 1.012, H * 0.045, 36), silver);
  sepRing.position.y = bodyH + H * 0.0225;
  g.add(sepRing);

  enableShadows(g, true, true);
  const plume = makePlume(R * 1.08, H * 1.85, 0xfff0cc, 0xff8224, false, throatMat);
  plume.group.position.y = -bellLen * 0.55;
  g.add(plume.group);
  const rcs = makeRcsSystem(R, H, false);
  g.add(rcs.group);
  const reentry = makeReentryPlasma(R, H, false);
  g.add(reentry.group);
  return { group: g, plume, nozzleMat: throatMat, rcs, reentry, height: H, isMethalox: false };
}

function buildElectronUpper(dim) {
  const g = new THREE.Group();
  const R = dim.radius, H = dim.upperH;
  const carbon = new THREE.MeshStandardMaterial({ color: 0x15181d, metalness: 0.34, roughness: 0.46, envMapIntensity: 1.2 });
  const whiteMat = new THREE.MeshStandardMaterial({ color: 0xe9edf0, metalness: 0.1, roughness: 0.5 });
  const silver = new THREE.MeshStandardMaterial({ color: 0xa4acb6, metalness: 0.85, roughness: 0.3 });
  const nozzleMat = new THREE.MeshStandardMaterial({ color: 0x3b3532, metalness: 0.8, roughness: 0.38, side: THREE.DoubleSide });
  const throatMat = new THREE.MeshStandardMaterial({ color: 0x2a140c, emissive: new THREE.Color(0xff9244), emissiveIntensity: 0.0, roughness: 0.4, metalness: 0.2 });

  const s2H = H * 0.46;
  const s2 = new THREE.Mesh(new THREE.CylinderGeometry(R, R, s2H, 32), carbon);
  s2.position.y = s2H * 0.5;
  g.add(s2);
  // Rutherford vacuum bell
  const mvacLen = R * 0.95;
  const mvac = makeEngineBell(R * 0.20, R * 0.52, mvacLen, nozzleMat, throatMat);
  g.add(mvac);
  // Kick stage ring and carbon fairing (same 1.2 m diameter) with ogive nose
  const kick = new THREE.Mesh(new THREE.CylinderGeometry(R * 0.98, R * 1.0, H * 0.05, 32), silver);
  kick.position.y = s2H + H * 0.025;
  g.add(kick);
  const fairCylH = H * 0.30, fairNoseH = H * 0.19;
  const fairBase = s2H + H * 0.05;
  const fairCyl = new THREE.Mesh(new THREE.CylinderGeometry(R, R, fairCylH, 32), carbon);
  fairCyl.position.y = fairBase + fairCylH * 0.5;
  g.add(fairCyl);
  const pts = [];
  for (let i = 0; i <= 14; i++) {
    const f = i / 14;
    pts.push(new THREE.Vector2(Math.max(0.000001, R * Math.pow(Math.cos(f * Math.PI * 0.5), 0.62)), f * fairNoseH));
  }
  const fairNose = new THREE.Mesh(new THREE.LatheGeometry(pts, 32), carbon);
  fairNose.position.y = fairBase + fairCylH;
  g.add(fairNose);
  const band = new THREE.Mesh(new THREE.CylinderGeometry(R * 1.006, R * 1.006, H * 0.03, 32, 1, true), whiteMat);
  band.position.y = s2H * 0.55;
  g.add(band);
  const fairRing = new THREE.Mesh(new THREE.TorusGeometry(R * 1.004, R * 0.01, 4, 32), silver);
  fairRing.rotation.x = Math.PI * 0.5;
  fairRing.position.y = fairBase + fairCylH * 0.04;
  g.add(fairRing);

  enableShadows(g, true, true);
  const plume = makePlume(R * 0.92, H * 2.3, 0xffeed0, 0xff6e28, false, throatMat);
  plume.group.position.y = -mvacLen * 0.65;
  g.add(plume.group);
  const rcs = makeRcsSystem(R, H, true);
  g.add(rcs.group);
  const reentry = makeReentryPlasma(R, H, false);
  g.add(reentry.group);
  return { group: g, plume, nozzleMat: throatMat, rcs, reentry, height: H, isMethalox: false };
}

// BH-98: dedicated New Glenn geometry. 7 m blue first stage with a white interstage band, four actuated aft fins,
// two wing-like strakes, six folded landing legs on the aft module and 7 BE-4 bells; white 7 m fairing upper stack.
function buildNewGlennFirst(dim) {
  const g = new THREE.Group();
  const R = dim.radius, H = dim.firstH;
  const blue = new THREE.MeshStandardMaterial({ color: 0x1b3f86, metalness: 0.22, roughness: 0.42, envMapIntensity: 1.2 });
  const deepBlue = new THREE.MeshStandardMaterial({ color: 0x0f2350, metalness: 0.3, roughness: 0.45 });
  const whiteMat = new THREE.MeshStandardMaterial({ color: 0xe6eaee, metalness: 0.1, roughness: 0.48 });
  const darkMetal = new THREE.MeshStandardMaterial({ color: 0x1b2028, metalness: 0.7, roughness: 0.42 });
  const silver = new THREE.MeshStandardMaterial({ color: 0xa8b0ba, metalness: 0.85, roughness: 0.3 });
  const bellMat = new THREE.MeshStandardMaterial({ color: 0x353b44, metalness: 0.85, roughness: 0.32, side: THREE.DoubleSide });
  const throatMat = new THREE.MeshStandardMaterial({ color: 0x22160c, emissive: new THREE.Color(0xffb454), emissiveIntensity: 0.0, roughness: 0.4, metalness: 0.2 });

  const bodyH = H * 0.92;
  const body = new THREE.Mesh(new THREE.CylinderGeometry(R, R, bodyH, 40), blue);
  body.position.y = bodyH * 0.5;
  g.add(body);
  instRings(g, R * 1.003, H * 0.16, bodyH * 0.985, 14, R * 0.0045, deepBlue, 48);
  // White interstage and a white band low on the barrel
  const inter = new THREE.Mesh(new THREE.CylinderGeometry(R * 1.01, R * 1.01, H * 0.08, 40), whiteMat);
  inter.position.y = bodyH + H * 0.04;
  g.add(inter);
  const sepRing = new THREE.Mesh(new THREE.TorusGeometry(R * 1.012, R * 0.012, 5, 48), silver);
  sepRing.rotation.x = Math.PI * 0.5;
  sepRing.position.y = bodyH;
  g.add(sepRing);
  const lowBand = new THREE.Mesh(new THREE.CylinderGeometry(R * 1.006, R * 1.006, H * 0.03, 40, 1, true), whiteMat);
  lowBand.position.y = H * 0.44;
  g.add(lowBand);

  // Aft module with 6 folded landing legs and 7 BE-4 bells
  const aftH = H * 0.14;
  const aft = new THREE.Mesh(new THREE.CylinderGeometry(R * 1.02, R * 1.08, aftH, 40), darkMetal);
  aft.position.y = aftH * 0.5;
  g.add(aft);
  const legGeo = new THREE.BoxGeometry(R * 0.10, aftH * 1.55, R * 0.20);
  const legAngles = [];
  for (let i = 0; i < 6; i++) legAngles.push((i / 6) * Math.PI * 2 + Math.PI / 6);
  instRadialBoxes(g, legGeo, darkMetal, R * 1.10, aftH * 0.85, legAngles);
  const bellLen = R * 0.34;
  const centerBell = makeEngineBell(R * 0.12, R * 0.24, bellLen, bellMat, throatMat);
  centerBell.position.set(0, H * 0.008, 0);
  g.add(centerBell);
  for (let i = 0; i < 6; i++) {
    const a = (i / 6) * Math.PI * 2;
    const bell = makeEngineBell(R * 0.12, R * 0.24, bellLen, bellMat, throatMat);
    bell.position.set(Math.cos(a) * R * 0.60, H * 0.010, Math.sin(a) * R * 0.60);
    g.add(bell);
  }

  // Four aft aerodynamic fins at 45 degrees and two wing-like strakes on +X and -X near the top of the barrel
  const finGeo = new THREE.BoxGeometry(R * 0.78, H * 0.085, R * 0.07);
  instRadialBoxes(g, finGeo, whiteMat, R * 1.30, H * 0.20, [Math.PI * 0.25, Math.PI * 0.75, Math.PI * 1.25, Math.PI * 1.75]);
  const strakeGeo = new THREE.BoxGeometry(R * 0.42, H * 0.20, R * 0.06);
  instRadialBoxes(g, strakeGeo, whiteMat, R * 1.14, H * 0.70, [0, Math.PI]);

  enableShadows(g, true, true);
  const plume = makePlume(R * 1.08, H * 1.85, 0xfff0cc, 0xff8224, false, throatMat);
  plume.group.position.y = -bellLen * 0.55;
  g.add(plume.group);
  const rcs = makeRcsSystem(R, H, false);
  g.add(rcs.group);
  const reentry = makeReentryPlasma(R, H, false);
  g.add(reentry.group);
  return { group: g, plume, nozzleMat: throatMat, rcs, reentry, height: H, isMethalox: true };
}

function buildNewGlennUpper(dim) {
  const g = new THREE.Group();
  const R = dim.radius, H = dim.upperH;
  const whiteMat = new THREE.MeshStandardMaterial({ color: 0xe6eaee, metalness: 0.1, roughness: 0.45 });
  const blue = new THREE.MeshStandardMaterial({ color: 0x1b3f86, metalness: 0.22, roughness: 0.42 });
  const seamMat = new THREE.MeshStandardMaterial({ color: 0x6c7582, metalness: 0.35, roughness: 0.6 });
  const nozzleMat = new THREE.MeshStandardMaterial({ color: 0x3b3532, metalness: 0.8, roughness: 0.38, side: THREE.DoubleSide });
  const throatMat = new THREE.MeshStandardMaterial({ color: 0x2a140c, emissive: new THREE.Color(0xff9244), emissiveIntensity: 0.0, roughness: 0.4, metalness: 0.2 });

  const s2H = H * 0.36;
  const s2 = new THREE.Mesh(new THREE.CylinderGeometry(R * 0.98, R * 0.98, s2H, 40), whiteMat);
  s2.position.y = s2H * 0.5;
  g.add(s2);
  const mvacLen = R * 0.50;
  const mvac = makeEngineBell(R * 0.14, R * 0.40, mvacLen, nozzleMat, throatMat);
  g.add(mvac);
  // 7 m fairing: same diameter as the booster, white cylinder with a blue band and an ogive nose
  const fairCylH = H * 0.40, fairNoseH = H * 0.24;
  const fairCyl = new THREE.Mesh(new THREE.CylinderGeometry(R, R, fairCylH, 40), whiteMat);
  fairCyl.position.y = s2H + fairCylH * 0.5;
  g.add(fairCyl);
  const pts = [];
  for (let i = 0; i <= 16; i++) {
    const f = i / 16;
    pts.push(new THREE.Vector2(Math.max(0.000001, R * Math.pow(Math.cos(f * Math.PI * 0.5), 0.70)), f * fairNoseH));
  }
  const fairNose = new THREE.Mesh(new THREE.LatheGeometry(pts, 40), whiteMat);
  fairNose.position.y = s2H + fairCylH;
  g.add(fairNose);
  const blueBand = new THREE.Mesh(new THREE.CylinderGeometry(R * 1.006, R * 1.006, H * 0.05, 40, 1, true), blue);
  blueBand.position.y = s2H + fairCylH * 0.30;
  g.add(blueBand);
  const fairRing = new THREE.Mesh(new THREE.TorusGeometry(R * 1.004, R * 0.008, 4, 48), seamMat);
  fairRing.rotation.x = Math.PI * 0.5;
  fairRing.position.y = s2H + fairCylH * 0.02;
  g.add(fairRing);
  for (const sx of [-1, 1]) {
    const seam = new THREE.Mesh(new THREE.BoxGeometry(R * 0.02, fairCylH * 1.0, R * 0.02), seamMat);
    seam.position.set(sx * R * 1.004, s2H + fairCylH * 0.5, 0);
    g.add(seam);
  }

  enableShadows(g, true, true);
  const plume = makePlume(R * 0.92, H * 2.3, 0xffeed0, 0xff6e28, false, throatMat);
  plume.group.position.y = -mvacLen * 0.65;
  g.add(plume.group);
  const rcs = makeRcsSystem(R, H, true);
  g.add(rcs.group);
  const reentry = makeReentryPlasma(R, H, false);
  g.add(reentry.group);
  return { group: g, plume, nozzleMat: throatMat, rcs, reentry, height: H, isMethalox: true };
}

/**
 * Helper to create a diagonal truss strut between two 3D points.
 */'''
rep("""
/**
 * Helper to create a diagonal truss strut between two 3D points.
 */""", new_builders)

# ---- rig routing ----
rep("""    } else {
      this.first = buildFalconFirst(this.dim);
      this.upper = buildFalconUpper(this.dim);
      if (this.family === 'electron' || this.family === 'newglenn') {
        applyFamilyStyling(this.first, this.family, this.dim);
        applyFamilyStyling(this.upper, this.family, this.dim);
      }
    }""","""    } else if (this.family === 'electron') {
      this.first = buildElectronFirst(this.dim);
      this.upper = buildElectronUpper(this.dim);
    } else if (this.family === 'newglenn') {
      this.first = buildNewGlennFirst(this.dim);
      this.upper = buildNewGlennUpper(this.dim);
    } else {
      this.first = buildFalconFirst(this.dim);
      this.upper = buildFalconUpper(this.dim);
    }""")
open(p,'w').write(s)
print('ok')
