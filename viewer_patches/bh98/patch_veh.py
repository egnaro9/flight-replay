
import re
p='/workspace/flight-replay-pages-deploy/sim_vehicles.js'; s=open(p).read()

def rep(old,new,count=1):
    global s
    assert s.count(old)>=1, old[:60]
    s=s.replace(old,new,count)

def cut(start,end,new):
    global s
    i=s.index(start); j=s.index(end,i)
    s=s[:i]+new+s[j:]

# ---------- 1. scale table + reference table ----------
rep("""  starship: { totalH: 0.0024, firstH: 0.00142, upperH: 0.00098, radius: 0.000095 },""",
"""  starship: { totalH: 0.0024, firstH: 0.001394, upperH: 0.001006, radius: 0.000095 },""")
rep("""  electron: { totalH: 0.00155, firstH: 0.00102, upperH: 0.00053, radius: 0.000036 },""",
"""  electron: { totalH: 0.00155, firstH: 0.00102, upperH: 0.00053, radius: 0.0000517 },""")
rep("""// Shared cached procedural PBR textures""","""// BH-98: public dimensional references the procedural geometry is checked against (metres). The height split and
// the length to diameter ratio of every family come from this table. See docs/VEHICLE_REFERENCES.md for sources.
// starship: V3 booster 72.3 m + ship 52.1 m = 124.4 m, 9 m diameter. The visual beam stays 9.4 percent wide on purpose:
// the ss15 Proof Mode camera cues were calibrated against that hull width.
// falcon: 70 m, 3.7 m, fairing 5.2 m. electron: 18 m, 1.2 m. newglenn: 98 m, 7 m, first stage 57.5 m, 7 m fairing.
export const VEHICLE_REFERENCE = {
  starship: { heightM: 124.4, diameterM: 9.0, firstM: 72.3, upperM: 52.1 },
  falcon: { heightM: 70.0, diameterM: 3.7, fairingDiameterM: 5.2 },
  electron: { heightM: 18.0, diameterM: 1.2 },
  newglenn: { heightM: 98.0, diameterM: 7.0, firstM: 57.5 },
};

// Shared cached procedural PBR textures""")

# ---------- 2. helpers ----------
helpers = r'''
// BH-98: one draw call ring stacks and strut sets (InstancedMesh) so the added detail costs almost nothing.
function instRings(parent, radius, y0, y1, n, tube, mat, seg = 40) {
  const im = new THREE.InstancedMesh(new THREE.TorusGeometry(radius, tube, 4, seg), mat, n);
  const m = new THREE.Matrix4();
  const q = new THREE.Quaternion().setFromEuler(new THREE.Euler(Math.PI * 0.5, 0, 0));
  const one = new THREE.Vector3(1, 1, 1);
  for (let i = 0; i < n; i++) {
    const y = n === 1 ? (y0 + y1) * 0.5 : y0 + (y1 - y0) * (i / (n - 1));
    m.compose(new THREE.Vector3(0, y, 0), q, one);
    im.setMatrixAt(i, m);
  }
  im.instanceMatrix.needsUpdate = true;
  im.frustumCulled = false;
  parent.add(im);
  return im;
}

// Thin struts between point pairs [[x,y,z],[x,y,z]] using one unit box scaled per instance.
function instStruts(parent, pairs, thick, mat) {
  const im = new THREE.InstancedMesh(new THREE.BoxGeometry(thick, 1, thick), mat, pairs.length);
  const m = new THREE.Matrix4();
  const a = new THREE.Vector3(), b = new THREE.Vector3(), d = new THREE.Vector3(), mid = new THREE.Vector3();
  const q = new THREE.Quaternion();
  const up = new THREE.Vector3(0, 1, 0);
  for (let i = 0; i < pairs.length; i++) {
    a.set(pairs[i][0][0], pairs[i][0][1], pairs[i][0][2]);
    b.set(pairs[i][1][0], pairs[i][1][1], pairs[i][1][2]);
    d.subVectors(b, a);
    const len = d.length();
    mid.addVectors(a, b).multiplyScalar(0.5);
    q.setFromUnitVectors(up, d.normalize());
    m.compose(mid, q, new THREE.Vector3(1, len, 1));
    im.setMatrixAt(i, m);
  }
  im.instanceMatrix.needsUpdate = true;
  im.frustumCulled = false;
  parent.add(im);
  return im;
}

// Radial boxes around the hull at the given angles (box local x is radial).
function instRadialBoxes(parent, geo, mat, radius, y, angles) {
  const im = new THREE.InstancedMesh(geo, mat, angles.length);
  const m = new THREE.Matrix4();
  const q = new THREE.Quaternion();
  const ax = new THREE.Vector3(0, 1, 0);
  const one = new THREE.Vector3(1, 1, 1);
  for (let i = 0; i < angles.length; i++) {
    q.setFromAxisAngle(ax, -angles[i]);
    m.compose(new THREE.Vector3(Math.cos(angles[i]) * radius, y, Math.sin(angles[i]) * radius), q, one);
    im.setMatrixAt(i, m);
  }
  im.instanceMatrix.needsUpdate = true;
  im.frustumCulled = false;
  parent.add(im);
  return im;
}

function lettersTexture(text, w, h, color) {
  const c = document.createElement('canvas');
  c.width = w; c.height = h;
  const ctx = c.getContext('2d');
  ctx.clearRect(0, 0, w, h);
  ctx.translate(w * 0.5, h * 0.5);
  ctx.rotate(-Math.PI * 0.5);
  ctx.fillStyle = color;
  ctx.font = '700 ' + Math.round(w * 0.62) + 'px Arial, Helvetica, sans-serif';
  ctx.textAlign = 'center';
  ctx.textBaseline = 'middle';
  ctx.fillText(text, 0, 0);
  const tex = new THREE.CanvasTexture(c);
  tex.anisotropy = 4;
  return tex;
}

function buildStarshipFirst(dim) {'''
rep("\nfunction buildStarshipFirst(dim) {", helpers, 1)

# ---------- 3. Super Heavy ----------
cut("  // Circumferential weld-ring bands along the stainless barrel","  // Subtle cryogenic frost bands",
"""  // BH-98: V3 barrel is 36 stacked rings of about 1.8 m, so 35 shallow seam rings in one draw call
  instRings(g, R * 1.003, H * 0.075 + bodyH * 0.01, bodyH * 0.995, 35, R * 0.0042, weldMat, 48);

""")
cut("  // Twin aerodynamic chines & COPV raceway spines along flanks","  // Aft engine skirt",
"""  // BH-98: V3 layout. Rudder grid fin on +Z (azimuth 0), catch fins on +X and -X, single external raceway on the
  // tower side (-Z), four chines on the LOX tank mirrored about the rudder to tower line.
  instRadialBoxes(g, new THREE.BoxGeometry(R * 0.20, bodyH * 0.47, R * 0.24), steelMat, R * 0.97, bodyH * 0.31,
    [Math.PI * 0.25, Math.PI * 0.75, Math.PI * 1.25, Math.PI * 1.75]);
  const raceway = new THREE.Mesh(new THREE.BoxGeometry(R * 0.09, bodyH * 0.52, R * 0.12), darkMetal);
  raceway.position.set(0, bodyH * 0.73, -R * 0.99);
  raceway.rotation.y = Math.PI * 0.5;
  g.add(raceway);

""")
cut("  // Vented hot-stage interstage ring","  enableShadows(g, true, true);\n\n  // Volumetric methalox Raptor plume",
"""  // BH-98: open vented hot-stage truss (20 brackets, 20 ring points, 40 zig-zag struts), forward dome below it,
  // and a staging ring with vent slots on top. V3 has no separate solid interstage.
  const hsH = H * 0.095;
  const hsBaseY = bodyH;
  const hsDome = new THREE.Mesh(new THREE.SphereGeometry(R * 0.97, 28, 8, 0, Math.PI * 2, 0, Math.PI * 0.5), darkMetal);
  hsDome.scale.y = 0.30;
  hsDome.position.y = hsBaseY;
  g.add(hsDome);
  const hsLower = new THREE.Mesh(new THREE.CylinderGeometry(R * 1.012, R * 1.012, hsH * 0.10, 40), darkMetal);
  hsLower.position.y = hsBaseY + hsH * 0.05;
  const hsUpper = new THREE.Mesh(new THREE.CylinderGeometry(R * 1.015, R * 1.015, hsH * 0.26, 40), titaniumMat);
  hsUpper.position.y = hsBaseY + hsH * 0.87;
  g.add(hsLower, hsUpper);
  const pairs = [];
  const yB = hsBaseY + hsH * 0.10, yT = hsBaseY + hsH * 0.74, rr = R * 0.985;
  for (let k = 0; k < 20; k++) {
    const a0 = (k / 20) * Math.PI * 2, a1 = ((k + 0.5) / 20) * Math.PI * 2, a2 = ((k + 1) / 20) * Math.PI * 2;
    pairs.push([[Math.cos(a0) * rr, yB, Math.sin(a0) * rr], [Math.cos(a1) * rr, yT, Math.sin(a1) * rr]]);
    pairs.push([[Math.cos(a1) * rr, yT, Math.sin(a1) * rr], [Math.cos(a2) * rr, yB, Math.sin(a2) * rr]]);
  }
  instStruts(g, pairs, R * 0.05, titaniumMat);
  const slotAngles = [];
  for (let k = 0; k < 20; k++) slotAngles.push(((k + 0.5) / 20) * Math.PI * 2);
  instRadialBoxes(g, new THREE.BoxGeometry(R * 0.03, hsH * 0.15, R * 0.10), new THREE.MeshStandardMaterial({ color: 0x07090c, metalness: 0.3, roughness: 0.7 }),
    R * 1.016, hsBaseY + hsH * 0.87, slotAngles);

  // Aft skirt: 20 dark engine inlet housings
  const housingAngles = [];
  for (let k = 0; k < 20; k++) housingAngles.push((k / 20) * Math.PI * 2 + Math.PI / 20);
  instRadialBoxes(g, new THREE.BoxGeometry(R * 0.05, skirtH * 0.55, R * 0.12), darkMetal, R * 1.03, skirtH * 0.55, housingAngles);

  // V3: 3 grid fins about 1.5 times the old size, spaced 90, 90 and 180 degrees (T shape), mounted lower on the barrel.
  // The two side fins (+X, -X) are the catch fins with a heavier root pod.
  const finAngles = [Math.PI * 0.5, 0, Math.PI];
  finAngles.forEach((ang, idx) => {
    const fin = makeGridFin(R * 0.93, R * 0.81, R * 0.14, titaniumMat, darkMetal);
    const pivot = new THREE.Group();
    pivot.position.set(Math.cos(ang) * R * 1.0, bodyH * 0.86, Math.sin(ang) * R * 1.0);
    pivot.rotation.y = -ang;
    fin.position.x = R * 0.52;
    fin.rotation.x = Math.PI * 0.5;
    pivot.add(fin);
    if (idx > 0) {
      const pod = new THREE.Mesh(new THREE.BoxGeometry(R * 0.34, R * 0.26, R * 0.30), darkMetal);
      pod.position.set(R * 0.10, 0, 0);
      const pin = new THREE.Mesh(new THREE.CylinderGeometry(R * 0.04, R * 0.04, R * 0.36, 8), titaniumMat);
      pin.rotation.x = Math.PI * 0.5;
      pin.position.set(R * 0.10, R * 0.20, 0);
      pivot.add(pod, pin);
    }
    g.add(pivot);
  });

""")

# ---------- 4. Starship ship: forward flaps at about 140 degrees apart on the leeward side ----------
cut("    // Forward aerodynamic flaps (beveled, mounted slightly leeward near nosecone)","  // Aft engine bay: 3 center sea-level Raptors",
"""  }

  // BH-98: forward flaps about 140 degrees apart, shifted to the leeward (unshielded) side. In this hull texture the
  // tile band centre sits at u 0.37 and the leeward centre at u 0.87, so the flaps go at 70 degrees either side of it.
  const leewardTheta = 0.87 * Math.PI * 2;
  for (const off of [-1, 1]) {
    const th = leewardTheta + off * 70 * DEG;
    const dx = Math.sin(th), dz = Math.cos(th);
    const pivot = new THREE.Group();
    pivot.rotation.y = Math.atan2(-dz, dx);
    const fwdGroup = new THREE.Group();
    const fwdSteel = makeStarshipFlap(H * 0.18, H * 0.09, R * 0.64, H * 0.05, R * 0.05, steelMat);
    const fwdTps = makeStarshipFlap(H * 0.175, H * 0.085, R * 0.62, H * 0.05, R * 0.025, tileMat);
    fwdTps.position.z = -R * 0.028;
    fwdGroup.add(fwdSteel, fwdTps);
    fwdGroup.position.set(R * 0.64, cylH + noseH * 0.22, 0);
    fwdGroup.rotation.z = -0.26;
    if (off < 0) fwdGroup.scale.z = -1;
    pivot.add(fwdGroup);
    const fwdHinge = new THREE.Mesh(new THREE.CylinderGeometry(R * 0.08, R * 0.095, H * 0.19, 10), steelMat);
    fwdHinge.position.set(R * 0.68, cylH + noseH * 0.31, 0);
    fwdHinge.rotation.z = 0.22;
    const fwdActuator = new THREE.Mesh(new THREE.BoxGeometry(R * 0.16, H * 0.05, R * 0.14), darkMetalU);
    fwdActuator.position.set(R * 0.93, cylH + noseH * 0.20, 0);
    pivot.add(fwdHinge, fwdActuator);
    g.add(pivot);
  }

""")
open(p,'w').write(s)
print('ok part1')
