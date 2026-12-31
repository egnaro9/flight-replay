// Flight Replay /sim/ - 3D Scene, Ghost Overlay, Navball, and Controls
import * as THREE from "three";
import { OrbitControls } from "three/addons/OrbitControls.js?v=20261230v";
import { AscentSimulator, VEHICLE_PRESETS, R_E, atmosphere1976, P0 } from "./sim-physics.js?v=20261230v";
import { SimVehicleRig } from "../sim_vehicles.js?v=20261230v";

const DEG = Math.PI / 180;
const EARTH_R = R_E / 1000.0; // 6371 scene units (1 unit = 1 km)

// Convert geographic (lat deg, lon deg, alt km) to Three.js SphereGeometry ECEF
function geoToVec3(latDeg, lonDeg, altKm, out = new THREE.Vector3()) {
  const lat = latDeg * DEG;
  const lon = lonDeg * DEG;
  const r = EARTH_R + altKm;
  out.set(
    r * Math.cos(lat) * Math.cos(lon),
    r * Math.sin(lat),
    -r * Math.cos(lat) * Math.sin(lon)
  );
  return out;
}

// Local East-North-Up basis in Three.js ECEF
function geoENU(latDeg, lonDeg) {
  const lat = latDeg * DEG;
  const lon = lonDeg * DEG;
  const up = new THREE.Vector3(
    Math.cos(lat) * Math.cos(lon),
    Math.sin(lat),
    -Math.cos(lat) * Math.sin(lon)
  ).normalize();
  const east = new THREE.Vector3(-Math.sin(lon), 0, -Math.cos(lon)).normalize();
  const north = new THREE.Vector3().crossVectors(up, east).normalize();
  return { up, east, north };
}

function formatMET(t) {
  const s = Math.max(0, t);
  const mm = Math.floor(s / 60);
  const ss = Math.floor(s % 60);
  const tenths = Math.floor((s * 10) % 10);
  return `T+${String(mm).padStart(2, "0")}:${String(ss).padStart(2, "0")}.${tenths}`;
}

// ---------------------------------------------------------------------------
// 1. Three.js Scene Setup
// ---------------------------------------------------------------------------
const stageEl = document.getElementById("stage");
const renderer = new THREE.WebGLRenderer({
  antialias: true,
  logarithmicDepthBuffer: true,
  powerPreference: "high-performance",
});
renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
renderer.setSize(window.innerWidth, window.innerHeight);
renderer.toneMapping = THREE.ACESFilmicToneMapping;
renderer.toneMappingExposure = 1.08;
stageEl.appendChild(renderer.domElement);

const scene = new THREE.Scene();
scene.background = new THREE.Color(0x03050a);

const camera = new THREE.PerspectiveCamera(48, window.innerWidth / window.innerHeight, 0.005, 120000);
const controls = new OrbitControls(camera, renderer.domElement);
controls.enableDamping = true;
controls.dampingFactor = 0.08;
controls.enablePan = false;

// Lighting (Sun + ambient fill)
const sunLight = new THREE.DirectionalLight(0xfff6e8, 2.5);
sunLight.position.set(18000, 12000, 16000);
scene.add(sunLight);
scene.add(new THREE.HemisphereLight(0x9ec4ff, 0x223048, 0.95));
// T-09: Procedural PMREM environment map so metallic vehicle meshes show hull colour and markings
try {
  const pmrem = new THREE.PMREMGenerator(renderer);
  const envSc = new THREE.Scene();
  envSc.background = new THREE.Color(0x6b8ab8);
  const envSun = new THREE.DirectionalLight(0xffffff, 2.4);
  envSun.position.set(10, 12, 8);
  envSc.add(envSun);
  envSc.add(new THREE.HemisphereLight(0xdceaff, 0x3b495e, 1.4));
  scene.environment = pmrem.fromScene(envSc, 0.04).texture;
  if ("environmentIntensity" in scene) scene.environmentIntensity = 1.15;
  pmrem.dispose();
} catch (_) {}

// Earth Sphere
const texLoader = new THREE.TextureLoader();
const earthDayTex = texLoader.load("../assets/earth/earth_day_4096.webp");
earthDayTex.colorSpace = THREE.SRGBColorSpace;
earthDayTex.anisotropy = 8;
const earthBumpTex = texLoader.load("../assets/earth/earth_bump_2048.webp");

const earthGeo = new THREE.SphereGeometry(EARTH_R, 128, 96);
const earthMat = new THREE.MeshStandardMaterial({
  map: earthDayTex,
  bumpMap: earthBumpTex,
  bumpScale: 1.8,
  roughness: 0.85,
  metalness: 0.05,
});
const earthMesh = new THREE.Mesh(earthGeo, earthMat);
scene.add(earthMesh);

// Atmosphere Fresnel Glow Shell
const atmoGeo = new THREE.SphereGeometry(EARTH_R * 1.022, 96, 64);
const atmoMat = new THREE.ShaderMaterial({
  transparent: true,
  depthWrite: false,
  side: THREE.BackSide,
  blending: THREE.AdditiveBlending,
  uniforms: {
    uColor: { value: new THREE.Color(0x4db8ff) },
  },
  vertexShader: `
    varying vec3 vNormal;
    varying vec3 vViewDir;
    void main() {
      vec4 mvPos = modelViewMatrix * vec4(position, 1.0);
      vNormal = normalize(normalMatrix * normal);
      vViewDir = normalize(-mvPos.xyz);
      gl_Position = projectionMatrix * mvPos;
    }
  `,
  fragmentShader: `
    uniform vec3 uColor;
    varying vec3 vNormal;
    varying vec3 vViewDir;
    void main() {
      float rim = clamp(1.0 - max(dot(vNormal, vViewDir), 0.0), 0.0, 1.0);
      float glow = pow(rim, 3.2) * 0.78;
      gl_FragColor = vec4(uColor, glow);
    }
  `,
});
scene.add(new THREE.Mesh(atmoGeo, atmoMat));

// Starfield (procedural + optional BSC2000 local catalog)
function buildStarfield(starsData) {
  const count = starsData ? starsData.length : 1800;
  const positions = new Float32Array(count * 3);
  const colors = new Float32Array(count * 3);
  const R_STAR = 55000;
  for (let i = 0; i < count; i++) {
    let x, y, z, b;
    if (starsData && Array.isArray(starsData[i]) && starsData[i].length >= 3) {
      const ra = starsData[i][0] * DEG;
      const dec = starsData[i][1] * DEG;
      const mag = starsData[i][2];
      x = R_STAR * Math.cos(dec) * Math.cos(ra);
      y = R_STAR * Math.sin(dec);
      z = -R_STAR * Math.cos(dec) * Math.sin(ra);
      b = Math.max(0.25, Math.min(1.0, 1.15 - mag * 0.14));
    } else if (starsData && starsData[i] && typeof starsData[i].ra === "number") {
      const ra = starsData[i].ra * DEG;
      const dec = starsData[i].dec * DEG;
      const mag = starsData[i].mag ?? 4;
      x = R_STAR * Math.cos(dec) * Math.cos(ra);
      y = R_STAR * Math.sin(dec);
      z = -R_STAR * Math.cos(dec) * Math.sin(ra);
      b = Math.max(0.25, Math.min(1.0, 1.15 - mag * 0.14));
    } else {
      const u = (i * 0.61803398875) % 1;
      const v = ((i * 1.32471795724) % 1) * 2 - 1;
      const phi = u * Math.PI * 2;
      const s = Math.sqrt(Math.max(0, 1 - v * v));
      x = R_STAR * s * Math.cos(phi);
      y = R_STAR * v;
      z = R_STAR * s * Math.sin(phi);
      b = 0.4 + 0.6 * ((i * 7919) % 100) / 100;
    }
    positions[i * 3] = x;
    positions[i * 3 + 1] = y;
    positions[i * 3 + 2] = z;
    colors[i * 3] = b * 0.92;
    colors[i * 3 + 1] = b * 0.96;
    colors[i * 3 + 2] = b;
  }
  const geo = new THREE.BufferGeometry();
  geo.setAttribute("position", new THREE.BufferAttribute(positions, 3));
  geo.setAttribute("color", new THREE.BufferAttribute(colors, 3));
  const mat = new THREE.PointsMaterial({ size: 2.0, sizeAttenuation: false, vertexColors: true, transparent: true, opacity: 0.9 });
  scene.add(new THREE.Points(geo, mat));
}

fetch("../assets/stars_bsc2000.json")
  .then((r) => (r.ok ? r.json() : null))
  .then((d) => buildStarfield(Array.isArray(d) ? d : (d && Array.isArray(d.stars) ? d.stars : null)))
  .catch(() => buildStarfield(null));

// Launch Pad Group
const padGroup = new THREE.Group();
const padBase = new THREE.Mesh(
  new THREE.CylinderGeometry(0.18, 0.24, 0.03, 24),
  new THREE.MeshStandardMaterial({ color: 0x334155, roughness: 0.9 })
);
padBase.position.y = 0.015;
padGroup.add(padBase);

const padTower = new THREE.Mesh(
  new THREE.BoxGeometry(0.045, 0.22, 0.045),
  new THREE.MeshStandardMaterial({ color: 0x64748b, roughness: 0.6, metalness: 0.5 })
);
padTower.position.set(0.11, 0.11, 0);
padGroup.add(padTower);
scene.add(padGroup);

function positionPad(lat, lon) {
  const pos = geoToVec3(lat, lon, 0.0);
  const { up, east, north } = geoENU(lat, lon);
  padGroup.position.copy(pos);
  const m = new THREE.Matrix4().makeBasis(east, up, north);
  padGroup.quaternion.setFromRotationMatrix(m);
  // Put sun nicely illuminating the launch site
  sunLight.position.copy(up).multiplyScalar(22000).addScaledVector(east, 12000).addScaledVector(north, 6000);
}

// ---------------------------------------------------------------------------
// 2. 3D Multi-Stage Rocket + Detached Booster + Exhaust Plume
// ---------------------------------------------------------------------------
const rocketGroup = new THREE.Group();
const stage1Mesh = new THREE.Group();
const stage2Mesh = new THREE.Group();
const plumeMesh = new THREE.Group();
rocketGroup.add(stage1Mesh, stage2Mesh, plumeMesh);
scene.add(rocketGroup);

// Detached Stage 1 group (visible after separation)
const detachedBooster = new THREE.Group();
detachedBooster.visible = false;
scene.add(detachedBooster);
let detachedState = null;

// Plume shader material (altitude-adaptive expansion & color)
const plumeMat = new THREE.ShaderMaterial({
  transparent: true,
  depthWrite: false,
  side: THREE.DoubleSide,
  blending: THREE.AdditiveBlending,
  uniforms: {
    uThrottle: { value: 0.0 },
    uVac: { value: 0.0 },
    uTime: { value: 0.0 },
  },
  vertexShader: `
    varying vec2 vUv;
    void main() {
      vUv = uv;
      gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
    }
  `,
  fragmentShader: `
    uniform float uThrottle;
    uniform float uVac;
    uniform float uTime;
    varying vec2 vUv;
    void main() {
      // vUv.y = 1 at nozzle, 0 at tail tip
      float axial = pow(clamp(vUv.y, 0.0, 1.0), 1.35);
      float flicker = 0.92 + 0.08 * sin(uTime * 42.0 + vUv.y * 18.0);
      vec3 slCore = vec3(1.0, 0.92, 0.72);
      vec3 slEdge = vec3(1.0, 0.48, 0.12);
      vec3 vacCore = vec3(0.75, 0.85, 1.0);
      vec3 vacEdge = vec3(0.38, 0.48, 0.98);
      vec3 cSL = mix(slEdge, slCore, axial);
      vec3 cVac = mix(vacEdge, vacCore, axial);
      vec3 col = mix(cSL, cVac, uVac);
      float alpha = axial * uThrottle * flicker * mix(0.92, 0.55, uVac);
      gl_FragColor = vec4(col, alpha);
    }
  `,
});

// T-09: the Sim draws the same detailed vehicle models as the Replay viewer (SimVehicleRig in
// sim_vehicles.js) instead of a plain cone on a cylinder. The models are built in Earth-radius
// units (1 unit = 6371 km), so they are scaled by EARTH_R to the Sim scene (1 unit = 1 km).
let vehicleRig = null;
const RIG_FAMILY = { starship: "starship", falcon9: "falcon", electron: "electron", newglenn: "newglenn" };

function buildRocketVisual(preset) {
  stage1Mesh.clear();
  stage2Mesh.clear();
  plumeMesh.clear();
  detachedBooster.clear();
  detachedBooster.visible = false;
  detachedState = null;

  const hKm = preset.height_m / 1000.0;
  const rKm = (preset.diameter_m / 2.0) / 1000.0;

  const family = RIG_FAMILY[preset.id] || "falcon";
  if (vehicleRig) vehicleRig.dispose();
  vehicleRig = new SimVehicleRig(family, null);
  const first = vehicleRig.first;
  const upper = vehicleRig.upper;
  // the viewer models are drawn larger than life (about 9 km tall for Starship); scale them so the
  // stacked vehicle matches this preset's real height in km
  const modelH = (first.height + upper.height) || 1;
  const rigScale = hKm / modelH;
  first.group.scale.setScalar(rigScale);
  upper.group.scale.setScalar(rigScale);
  first.group.position.set(0, 0, 0);
  upper.group.position.set(0, first.height * 0.99 * rigScale, 0);
  // the Sim drives its own altitude-adaptive plume below the active stage
  if (first.plume && first.plume.group) first.plume.group.visible = false;
  if (upper.plume && upper.plume.group) upper.plume.group.visible = false;
  stage1Mesh.add(first.group);
  stage2Mesh.add(upper.group);

  const s1H = first.height * 0.99 * rigScale;

  // Detached booster after separation: a copy of the detailed first stage
  const detachedFirst = first.group.clone(true);
  detachedBooster.add(detachedFirst);

  // Exhaust Plume: bright inner core + outer expanding cone (nozzle at y=0, tail at -y)
  const plumeLen = hKm * 1.65;
  const outerGeo = new THREE.CylinderGeometry(rKm * 0.9, rKm * 2.1, plumeLen, 24, 1, true);
  outerGeo.translate(0, -plumeLen * 0.5, 0);
  const outerCone = new THREE.Mesh(outerGeo, plumeMat);
  const coreGeo = new THREE.CylinderGeometry(rKm * 0.55, rKm * 0.08, plumeLen * 0.72, 16, 1, true);
  coreGeo.translate(0, -plumeLen * 0.36, 0);
  const coreMat = new THREE.MeshBasicMaterial({
    color: 0xfff3c4,
    transparent: true,
    opacity: 0.92,
    depthWrite: false,
    side: THREE.DoubleSide,
    blending: THREE.AdditiveBlending,
  });
  const coreCone = new THREE.Mesh(coreGeo, coreMat);
  plumeMesh.add(outerCone, coreCone);
  plumeMesh.userData = { s1H, hKm, rKm, plumeLen, coreMat };
  plumeMesh.position.y = 0;
}

// ---------------------------------------------------------------------------
// 3. Trajectory Ribbons (Simulated Amber + Verified Ghost Cyan/Emerald)
// ---------------------------------------------------------------------------
const MAX_SIM_PTS = 1200;
const simLinePos = new Float32Array(MAX_SIM_PTS * 3);
const simLineGeo = new THREE.BufferGeometry();
simLineGeo.setAttribute("position", new THREE.BufferAttribute(simLinePos, 3));
simLineGeo.setDrawRange(0, 0);
const simLine = new THREE.Line(
  simLineGeo,
  new THREE.LineBasicMaterial({ color: 0xf59e0b, transparent: true, opacity: 0.95 })
);
scene.add(simLine);

// Globe-scale sim marker so rocket is always visible from orbit
const simMarker = new THREE.Mesh(
  new THREE.SphereGeometry(1, 16, 12),
  new THREE.MeshBasicMaterial({ color: 0xf59e0b })
);
scene.add(simMarker);

// Ghost ribbon & moving marker
const ghostLineGeo = new THREE.BufferGeometry();
const ghostLine = new THREE.Line(
  ghostLineGeo,
  new THREE.LineBasicMaterial({ color: 0x2ee6a6, transparent: true, opacity: 0.72 })
);
scene.add(ghostLine);

const ghostMarker = new THREE.Mesh(
  new THREE.SphereGeometry(1, 16, 12),
  new THREE.MeshBasicMaterial({ color: 0x2ee6a6, transparent: true, opacity: 0.85 })
);
ghostMarker.visible = false;
scene.add(ghostMarker);

// ---------------------------------------------------------------------------
// 4. Verified Ghost Loader & Interpolator
// ---------------------------------------------------------------------------
let ghostData = null;

function interpArray(tArr, valArr, tQuery) {
  if (!tArr || !valArr || tArr.length === 0) return null;
  if (tQuery < tArr[0] || tQuery > tArr[tArr.length - 1]) return null;
  // Binary search
  let lo = 0, hi = tArr.length - 1;
  while (lo + 1 < hi) {
    const mid = (lo + hi) >> 1;
    if (tArr[mid] <= tQuery) lo = mid; else hi = mid;
  }
  // Find nearest non-null around lo/hi
  let i0 = lo;
  while (i0 >= 0 && valArr[i0] == null) i0--;
  let i1 = hi;
  while (i1 < valArr.length && valArr[i1] == null) i1++;
  if (i0 < 0 && i1 >= valArr.length) return null;
  if (i0 < 0) return valArr[i1];
  if (i1 >= valArr.length) return valArr[i0];
  if (i0 === i1) return valArr[i0];
  const f = (tQuery - tArr[i0]) / Math.max(1e-6, tArr[i1] - tArr[i0]);
  return valArr[i0] + f * (valArr[i1] - valArr[i0]);
}

async function loadGhost(ghostId) {
  ghostData = null;
  ghostLineGeo.setDrawRange(0, 0);
  ghostMarker.visible = false;

  const titleEl = document.getElementById("ghost-title");
  if (!ghostId || ghostId === "none") {
    titleEl.textContent = "No ghost selected (solo simulation).";
    updateGhostDeltaUI();
    return;
  }

  titleEl.textContent = "Loading webcast-read telemetry...";
  try {
    const resp = await fetch(`../data/${ghostId}.json`);
    if (!resp.ok) throw new Error("HTTP " + resp.status);
    const json = await resp.json();
    const vehicles = json.vehicles || {};
    const vTrack = vehicles.ship || vehicles.stage2 || vehicles.booster || vehicles.stage1;
    if (!vTrack || !Array.isArray(vTrack.t)) throw new Error("Missing vehicle track");

    // Extract summary metrics from verified data
    let maxQ = 0;
    let peakAlt = 0;
    for (let i = 0; i < vTrack.t.length; i++) {
      if (vTrack.q_kpa && vTrack.q_kpa[i] != null && vTrack.q_kpa[i] > maxQ) maxQ = vTrack.q_kpa[i];
      if (vTrack.alt_km && vTrack.alt_km[i] != null && vTrack.alt_km[i] > peakAlt) peakAlt = vTrack.alt_km[i];
    }
    const mecoEv = (json.events || []).find((e) => e.key === "meco");
    const apEv = (json.events || []).find((e) => e.key === "apogee");

    // Build 3D ghost ribbon points
    const pts = [];
    const tmp = new THREE.Vector3();
    for (let i = 0; i < vTrack.t.length; i++) {
      const lat = vTrack.lat ? vTrack.lat[i] : null;
      const lon = vTrack.lon ? vTrack.lon[i] : null;
      const alt = vTrack.alt_km ? vTrack.alt_km[i] : null;
      if (lat != null && lon != null && alt != null) {
        geoToVec3(lat, lon, Math.max(0.05, alt), tmp);
        pts.push(tmp.x, tmp.y, tmp.z);
      }
    }
    ghostLineGeo.setAttribute("position", new THREE.BufferAttribute(new Float32Array(pts), 3));
    ghostLineGeo.setDrawRange(0, pts.length / 3);
    ghostLineGeo.computeBoundingSphere();

    ghostData = {
      id: ghostId,
      title: json.meta?.title || ghostId,
      site: json.meta?.site || null,
      azimuth_deg: json.meta?.azimuth_deg ?? null,
      track: vTrack,
      maxQ_kpa: maxQ,
      peakAlt_km: peakAlt,
      meco_t: mecoEv ? mecoEv.t : null,
      meco_spd_kmh: mecoEv && mecoEv.value != null ? mecoEv.value : null,
      meco_bound: !!(mecoEv && (mecoEv.bound === 'lower' || String(mecoEv.tag || '').toLowerCase().includes('bound'))),
      apogee_bound: !!(apEv && (apEv.bound === 'lower' || String(apEv.tag || '').toLowerCase().includes('bound'))),
    };

    // Align simulator launch site & azimuth to match the ghost for an apples-to-apples race!
    if (ghostData.site && typeof ghostData.site.lat === "number") {
      sim.setSite({
        name: ghostData.site.name || sim.site.name,
        lat: ghostData.site.lat,
        lon: ghostData.site.lon,
        azimuth_deg: ghostData.azimuth_deg ?? sim.site.azimuth_deg,
      });
      positionPad(sim.site.lat, sim.site.lon);
      resetVisuals();
    }

    titleEl.textContent = `${ghostData.title} (webcast-read overlay)`;
    updateSiteReadout();
    updateGhostDeltaUI();
  } catch (err) {
    titleEl.textContent = "Ghost unavailable: " + err.message;
  }
}

// ---------------------------------------------------------------------------
// 5. Simulator State, Controls, and Camera Rigs
// ---------------------------------------------------------------------------
const sim = new AscentSimulator("starship");
let paused = false;
let timeWarp = 1;
let camMode = "chase"; // chase | pad | globe
let physicsAccum = 0;
let lastFrameMs = performance.now();
let prevStageIndex = 0;
let camOffset = new THREE.Vector3();
let camInitialized = false;

buildRocketVisual(sim.preset);
positionPad(sim.site.lat, sim.site.lon);

function resetVisuals() {
  simLineGeo.setDrawRange(0, 0);
  detachedBooster.visible = false;
  detachedState = null;
  prevStageIndex = 0;
  stage1Mesh.visible = true;
  camInitialized = false;
  syncControlsFromSim();
}

function updateSiteReadout() {
  document.getElementById("site-readout").textContent =
    `Site: ${sim.site.name} (${sim.site.lat.toFixed(2)}, ${sim.site.lon.toFixed(2)}) | Az ${sim.site.azimuth_deg.toFixed(1)} deg`;
  const _s1 = sim.preset.stages[0], _s2 = sim.preset.stages[1];
  const _fmtM = (kg) => kg >= 10000 ? (kg / 1000).toFixed(1) + " t" : Math.round(kg) + " kg";
  const _resStr = _s1.reservePropMass > 0 ? (_fmtM(_s1.reservePropMass) + " recovery reserve (" + (_s1.reserveNote || "booster landing") + ")") : "0 kg reserve (expendable)";
  document.getElementById("vehicle-note").textContent = sim.preset.note + " | S1: " + _fmtM(_s1.dryMass) + " dry, " + _fmtM(_s1.propMass) + " ascent prop, " + _resStr + " | S2: " + _fmtM(_s2.dryMass) + " dry+payload, " + _fmtM(_s2.propMass) + " prop";
}

function syncControlsFromSim() {
  document.getElementById("rng-kick-alt").value = sim.apConfig.kickAlt_m;
  document.getElementById("val-kick-alt").textContent = `${sim.apConfig.kickAlt_m} m`;
  document.getElementById("rng-kick-deg").value = sim.apConfig.kickDeg;
  document.getElementById("val-kick-deg").textContent = `${sim.apConfig.kickDeg.toFixed(1)} deg`;
  document.getElementById("rng-target-ap").value = sim.apConfig.targetApogee_km;
  document.getElementById("val-target-ap").textContent = `${sim.apConfig.targetApogee_km} km`;

  const apBtn = document.getElementById("btn-autopilot");
  apBtn.textContent = sim.autopilot ? "AUTOPILOT: ON" : "MANUAL STEERING";
  apBtn.className = sim.autopilot ? "mode-toggle on" : "mode-toggle manual";
  document.getElementById("ap-params").style.opacity = sim.autopilot ? "1" : "0.45";
  updateSiteReadout();
}

// Keyboard + On-screen hold state
const heldKeys = new Set();
const heldSteer = new Set();

window.addEventListener("keydown", (e) => {
  if (e.target && (e.target.tagName === "SELECT" || e.target.tagName === "INPUT")) return;
  const k = e.key.toLowerCase();
  if (["w", "a", "s", "d", "arrowup", "arrowdown", "arrowleft", "arrowright", "shift", "control"].includes(k)) {
    heldKeys.add(k);
    if (["w", "a", "s", "d", "arrowup", "arrowdown", "arrowleft", "arrowright"].includes(k) && sim.autopilot) {
      // Switching to manual seamlessly when user steers
      sim.autopilot = false;
      syncControlsFromSim();
    }
    e.preventDefault();
  } else if (e.code === "Space") {
    e.preventDefault();
    if (sim.status === "pad") sim.launch();
    else sim.stageSep();
  } else if (k === "p") {
    paused = !paused;
    document.getElementById("btn-pause").textContent = paused ? "RESUME [P]" : "PAUSE [P]";
  } else if (k === "r") {
    sim.reset();
    paused = false;
    document.getElementById("btn-pause").textContent = "PAUSE [P]";
    resetVisuals();
  } else if (k === "1") setWarp(1);
  else if (k === "2") setWarp(2);
  else if (k === "3") setWarp(5);
  else if (k === "4") setWarp(10);
});

window.addEventListener("keyup", (e) => {
  heldKeys.delete(e.key.toLowerCase());
});

// UI bindings
document.getElementById("sel-vehicle").addEventListener("change", (e) => {
  const id = e.target.value;
  sim.loadPreset(id);
  buildRocketVisual(sim.preset);
  positionPad(sim.site.lat, sim.site.lon);
  resetVisuals();
  const defaultGhost = sim.preset.defaultGhost || "none";
  document.getElementById("sel-ghost").value = defaultGhost;
  loadGhost(defaultGhost);
});

document.getElementById("sel-ghost").addEventListener("change", (e) => {
  loadGhost(e.target.value);
});

document.getElementById("btn-autopilot").addEventListener("click", () => {
  sim.autopilot = !sim.autopilot;
  syncControlsFromSim();
});

document.getElementById("rng-kick-alt").addEventListener("input", (e) => {
  sim.apConfig.kickAlt_m = Number(e.target.value);
  document.getElementById("val-kick-alt").textContent = `${sim.apConfig.kickAlt_m} m`;
});
document.getElementById("rng-kick-deg").addEventListener("input", (e) => {
  sim.apConfig.kickDeg = Number(e.target.value);
  document.getElementById("val-kick-deg").textContent = `${sim.apConfig.kickDeg.toFixed(1)} deg`;
});
document.getElementById("rng-target-ap").addEventListener("input", (e) => {
  sim.apConfig.targetApogee_km = Number(e.target.value);
  document.getElementById("val-target-ap").textContent = `${sim.apConfig.targetApogee_km} km`;
});

let speedUnitKmh = false;
const speedUnitBtn = document.getElementById("btn-speed-unit");
if (speedUnitBtn) {
  speedUnitBtn.addEventListener("click", () => {
    speedUnitKmh = !speedUnitKmh;
    speedUnitBtn.textContent = speedUnitKmh ? "km/h" : "m/s";
    updateHUD();
  });
}

function triggerLaunchOrStage() {
  if (sim.status === "pad") sim.launch();
  else sim.stageSep();
}
document.getElementById("btn-launch").addEventListener("click", triggerLaunchOrStage);
const mobLaunchBtn = document.getElementById("btn-mob-launch");
if (mobLaunchBtn) mobLaunchBtn.addEventListener("click", triggerLaunchOrStage);

document.getElementById("btn-pause").addEventListener("click", () => {
  paused = !paused;
  document.getElementById("btn-pause").textContent = paused ? "RESUME [P]" : "PAUSE [P]";
});

document.getElementById("btn-reset").addEventListener("click", () => {
  sim.reset();
  paused = false;
  document.getElementById("btn-pause").textContent = "PAUSE [P]";
  resetVisuals();
});

document.getElementById("rng-throttle").addEventListener("input", (e) => {
  sim.autopilot = false;
  sim.throttle = Number(e.target.value) / 100.0;
  syncControlsFromSim();
});

for (const btn of document.querySelectorAll(".steer-btn")) {
  const act = btn.dataset.steer;
  const start = (ev) => {
    ev.preventDefault();
    heldSteer.add(act);
    btn.classList.add("pressed");
    if (sim.autopilot) {
      sim.autopilot = false;
      syncControlsFromSim();
    }
  };
  const stop = () => {
    heldSteer.delete(act);
    btn.classList.remove("pressed");
  };
  btn.addEventListener("pointerdown", start);
  btn.addEventListener("pointerup", stop);
  btn.addEventListener("pointerleave", stop);
  btn.addEventListener("pointercancel", stop);
}

function setCamMode(mode) {
  camMode = mode;
  camInitialized = false;
  for (const b of document.querySelectorAll("#cam-group .pill")) {
    b.classList.toggle("active", b.dataset.cam === mode);
  }
}

for (const b of document.querySelectorAll("#cam-group .pill")) {
  b.addEventListener("click", () => setCamMode(b.dataset.cam));
}

function setWarp(w) {
  timeWarp = w;
  for (const b of document.querySelectorAll("#warp-group .pill")) {
    b.classList.toggle("active", Number(b.dataset.warp) === w);
  }
}

for (const b of document.querySelectorAll("#warp-group .pill")) {
  b.addEventListener("click", () => setWarp(Number(b.dataset.warp)));
}

function applyManualSteering(dtReal) {
  const pitchRate = 24.0; // deg/s
  const yawRate = 30.0;   // deg/s
  const thrRate = 0.6;    // /s

  if (heldKeys.has("w") || heldKeys.has("arrowup") || heldSteer.has("pitchUp")) {
    sim.pitch_deg = Math.min(90, sim.pitch_deg + pitchRate * dtReal);
  }
  if (heldKeys.has("s") || heldKeys.has("arrowdown") || heldSteer.has("pitchDown")) {
    sim.pitch_deg = Math.max(-20, sim.pitch_deg - pitchRate * dtReal);
  }
  if (heldKeys.has("a") || heldKeys.has("arrowleft") || heldSteer.has("yawLeft")) {
    sim.heading_deg = (sim.heading_deg - yawRate * dtReal + 360) % 360;
  }
  if (heldKeys.has("d") || heldKeys.has("arrowright") || heldSteer.has("yawRight")) {
    sim.heading_deg = (sim.heading_deg + yawRate * dtReal) % 360;
  }
  if (heldKeys.has("shift")) {
    sim.throttle = Math.min(1, sim.throttle + thrRate * dtReal);
  }
  if (heldKeys.has("control")) {
    sim.throttle = Math.max(0, sim.throttle - thrRate * dtReal);
  }
}

// ---------------------------------------------------------------------------
// 6. Navball 2D Canvas Instrument
// ---------------------------------------------------------------------------
const navCanvas = document.getElementById("navball");
const navCtx = navCanvas.getContext("2d");

function drawNavball(tel) {
  const w = navCanvas.width;
  const h = navCanvas.height;
  const cx = w / 2;
  const cy = h / 2;
  const r = w * 0.45;

  navCtx.clearRect(0, 0, w, h);
  navCtx.save();
  navCtx.beginPath();
  navCtx.arc(cx, cy, r, 0, Math.PI * 2);
  navCtx.clip();

  // Pitch offset: 0 deg = horizon at center; +90 deg = zenith (all sky)
  const pxPerDeg = r / 55.0;
  const horizonY = cy + tel.pitch_deg * pxPerDeg;

  // Sky
  const skyGrad = navCtx.createLinearGradient(0, cy - r, 0, cy + r);
  skyGrad.addColorStop(0, "#0b2a4a");
  skyGrad.addColorStop(1, "#1e649c");
  navCtx.fillStyle = skyGrad;
  navCtx.fillRect(0, 0, w, h);

  // Ground below horizon
  const gndGrad = navCtx.createLinearGradient(0, horizonY, 0, cy + r + 20);
  gndGrad.addColorStop(0, "#5c3b20");
  gndGrad.addColorStop(1, "#2a1a0d");
  navCtx.fillStyle = gndGrad;
  navCtx.fillRect(0, horizonY, w, h - horizonY + 40);

  // Horizon line
  navCtx.strokeStyle = "#e2e8f0";
  navCtx.lineWidth = 1.6;
  navCtx.beginPath();
  navCtx.moveTo(cx - r, horizonY);
  navCtx.lineTo(cx + r, horizonY);
  navCtx.stroke();

  // Pitch ladder ticks
  navCtx.strokeStyle = "rgba(226, 232, 240, 0.55)";
  navCtx.fillStyle = "rgba(226, 232, 240, 0.78)";
  navCtx.font = "9px monospace";
  navCtx.textAlign = "center";
  for (let deg = -30; deg <= 90; deg += 15) {
    if (deg === 0) continue;
    const y = horizonY - deg * pxPerDeg;
    if (y < cy - r - 6 || y > cy + r + 6) continue;
    const half = deg % 30 === 0 ? 18 : 9;
    navCtx.lineWidth = 1;
    navCtx.beginPath();
    navCtx.moveTo(cx - half, y);
    navCtx.lineTo(cx + half, y);
    navCtx.stroke();
    if (deg % 30 === 0) {
      navCtx.fillText(String(deg), cx + half + 11, y + 3);
    }
  }

  // Prograde vector marker (cyan/emerald circle with fins)
  let dHdg = ((tel.prograde_heading_deg - tel.heading_deg + 540) % 360) - 180;
  const proX = cx + Math.max(-r * 0.8, Math.min(r * 0.8, dHdg * (r / 60)));
  const proY = cy - (tel.prograde_pitch_deg - tel.pitch_deg) * pxPerDeg;
  if (Math.hypot(proX - cx, proY - cy) < r - 4) {
    navCtx.strokeStyle = "#2ee6a6";
    navCtx.lineWidth = 1.8;
    navCtx.beginPath();
    navCtx.arc(proX, proY, 5.5, 0, Math.PI * 2);
    navCtx.stroke();
    navCtx.beginPath();
    navCtx.moveTo(proX - 10, proY); navCtx.lineTo(proX - 5.5, proY);
    navCtx.moveTo(proX + 5.5, proY); navCtx.lineTo(proX + 10, proY);
    navCtx.moveTo(proX, proY - 5.5); navCtx.lineTo(proX, proY - 10);
    navCtx.stroke();
  }

  navCtx.restore();

  // Outer bezel ring
  navCtx.strokeStyle = "rgba(150, 185, 255, 0.45)";
  navCtx.lineWidth = 2;
  navCtx.beginPath();
  navCtx.arc(cx, cy, r, 0, Math.PI * 2);
  navCtx.stroke();

  // Fixed center rocket reticle (amber)
  navCtx.strokeStyle = "#f59e0b";
  navCtx.lineWidth = 2;
  navCtx.beginPath();
  navCtx.moveTo(cx - 16, cy); navCtx.lineTo(cx - 5, cy);
  navCtx.moveTo(cx + 5, cy); navCtx.lineTo(cx + 16, cy);
  navCtx.moveTo(cx, cy + 2); navCtx.lineTo(cx, cy + 7);
  navCtx.stroke();
  navCtx.fillStyle = "#f59e0b";
  navCtx.beginPath();
  navCtx.arc(cx, cy, 2, 0, Math.PI * 2);
  navCtx.fill();

  document.getElementById("nb-pit").textContent = `${tel.pitch_deg.toFixed(1)}°`;
  document.getElementById("nb-hdg").textContent = `${tel.heading_deg.toFixed(1)}°`;
}

// ---------------------------------------------------------------------------
// 7. HUD & Ghost Delta Updates
// ---------------------------------------------------------------------------
function updateGhostDeltaUI() {
  const dAltEl = document.getElementById("g-dalt");
  const dVelEl = document.getElementById("g-dvel");
  const maxQEl = document.getElementById("g-maxq");
  const mecoEl = document.getElementById("g-meco");
  const apEl = document.getElementById("g-ap");
  const missEl = document.getElementById("g-ap-miss");
  const peakGEl = document.getElementById("g-peakg");
  const swatchEl = document.getElementById("ghost-swatch");
  const tel = sim.telemetry;
  // T-10: Update always-visible mobile flight bar
  const mfT = document.getElementById("mf-t");
  const mfAlt = document.getElementById("mf-alt");
  const mfSpd = document.getElementById("mf-spd");
  if (mfT) {
    const mm = Math.floor(Math.max(0, tel.t) / 60), ss = Math.floor(Math.max(0, tel.t) % 60);
    mfT.textContent = "T+" + String(mm).padStart(2, "0") + ":" + String(ss).padStart(2, "0");
  }
  if (mfAlt) mfAlt.textContent = (tel.alt_km || 0).toFixed(1) + " km";
  if (mfSpd) mfSpd.textContent = speedUnitKmh ? (Math.round((tel.vel_rel_ms || 0) * 3.6) + " km/h") : (Math.round(tel.vel_rel_ms || 0) + " m/s");
  const r1 = (v) => (Math.round((Number(v) + 1e-9) * 10) / 10).toFixed(1);

  if (!ghostData) {
    dAltEl.textContent = "--";
    dVelEl.textContent = "--";
    dAltEl.className = "";
    dVelEl.className = "";
  } else {
    const tr = ghostData.track;
    const gAlt = interpArray(tr.t, tr.alt_km, tel.t);
    const gSpdKmh = interpArray(tr.t, tr.speed_kmh, tel.t);
    let ghostAltModel = false;
    if (Array.isArray(tr.alt_status) && tr.t && tr.t.length) {
      let bi = 0;
      while (bi + 1 < tr.t.length && tr.t[bi + 1] <= tel.t) bi++;
      ghostAltModel = (tr.alt_status[bi] === "model");
    }
    if (swatchEl) swatchEl.textContent = ghostAltModel ? "MODELLED ALT" : "WEBCAST READ";
    if (gAlt != null) {
      const dAlt = tel.alt_km - gAlt;
      dAltEl.textContent = (dAlt >= 0 ? "+" : "") + dAlt.toFixed(1) + " km" + (ghostAltModel ? " (mod)" : "");
      dAltEl.className = dAlt >= 0 ? "delta-pos" : "delta-neg";
    } else {
      dAltEl.textContent = "T+ out of range";
      dAltEl.className = "";
    }
    if (gSpdKmh != null) {
      const gVelMs = gSpdKmh / 3.6;
      const dVel = tel.vel_rel_ms - gVelMs;
      dVelEl.textContent = speedUnitKmh
        ? ((dVel >= 0 ? "+" : "") + Math.round(dVel * 3.6) + " km/h")
        : ((dVel >= 0 ? "+" : "") + Math.round(dVel) + " m/s");
      dVelEl.className = dVel >= 0 ? "delta-pos" : "delta-neg";
    } else {
      dVelEl.textContent = "T+ out of range";
      dVelEl.className = "";
    }
  }

  maxQEl.textContent = r1(sim.maxQ_kpa) + " / " + (ghostData && ghostData.maxQ_kpa != null && ghostData.maxQ_kpa > 0 ? r1(ghostData.maxQ_kpa) : "--") + " kPa";
  if (peakGEl) {
    let gRealPeak = null;
    if (ghostData && ghostData.track && Array.isArray(ghostData.track.proper_g)) {
      for (const gv of ghostData.track.proper_g) if (typeof gv === "number" && isFinite(gv)) gRealPeak = gRealPeak == null ? gv : Math.max(gRealPeak, gv);
    }
    peakGEl.textContent = (sim.maxG || 1.0).toFixed(2) + " / " + (gRealPeak != null ? gRealPeak.toFixed(2) : "--") + " g";
  }
  const simMeco = sim.meco_t != null ? ("T+" + sim.meco_t.toFixed(0) + "s") : "--";
  const realMeco = ghostData && ghostData.meco_t != null ? ((ghostData.meco_bound ? ">= " : "") + "T+" + ghostData.meco_t + "s") : "--";
  let mecoDelta = "";
  if (sim.meco_vel_ms != null && ghostData && ghostData.meco_spd_kmh != null) {
    const dSpd = Math.round(sim.meco_vel_ms * 3.6) - Math.round(ghostData.meco_spd_kmh);
    mecoDelta = " (" + (dSpd >= 0 ? "+" : "") + dSpd + " km/h, " + sim.meco_alt_km.toFixed(1) + " km)";
  }
  mecoEl.textContent = simMeco + " / " + realMeco + mecoDelta;

  if (missEl) {
    if (sim.apogee_miss_km != null && Number.isFinite(sim.apogee_miss_km)) {
      const m = sim.apogee_miss_km;
      missEl.textContent = (m >= 0 ? "+" : "") + m.toFixed(1) + " km vs " + sim.apConfig.targetApogee_km + " km target";
    } else {
      missEl.textContent = "Target " + sim.apConfig.targetApogee_km + " km";
    }
  }

  const simAp = Number.isFinite(tel.apogee_km) ? tel.apogee_km.toFixed(0) : "ESC";
  const realAp = ghostData && ghostData.peakAlt_km != null ? ((ghostData.apogee_bound ? ">= " : "") + ghostData.peakAlt_km.toFixed(0)) : "--";
  apEl.textContent = simAp + " / " + realAp + " km";
}

function updateHUD() {
  const tel = sim.telemetry;
  document.getElementById("met-clock").textContent = formatMET(tel.t);
  document.getElementById("stage-label").textContent = `STAGE ${tel.stage}`;
  document.getElementById("prop-fill").style.width = `${tel.prop_pct.toFixed(1)}%`;
  document.getElementById("prop-pct").textContent = `${Math.round(tel.prop_pct)}%`;

  document.getElementById("t-alt").textContent = `${tel.alt_km.toFixed(2)} km`;
  document.getElementById("t-dr").textContent = `${tel.downrange_km.toFixed(1)} km`;
  const fmtSpd = (ms) => speedUnitKmh ? `${Math.round(ms * 3.6).toLocaleString("en-US")} km/h` : `${Math.round(ms)} m/s`;
  document.getElementById("t-vrel").textContent = fmtSpd(tel.vel_rel_ms);
  document.getElementById("t-veci").textContent = fmtSpd(tel.vel_eci_ms);
  document.getElementById("t-mach").textContent = (tel.mach == null || !Number.isFinite(tel.mach)) ? "--" : tel.mach.toFixed(2);
  document.getElementById("t-q").textContent = `${tel.q_kpa.toFixed(1)} kPa`;
  const feltG = sim.status === "pad" ? 1.0 : tel.g_load;
  document.getElementById("t-g").textContent = `${feltG.toFixed(2)} g`;
  document.getElementById("t-dv").textContent = `${Math.round(tel.dv_ms)} m/s`;
  document.getElementById("t-ap").textContent = Number.isFinite(tel.apogee_km) ? `${tel.apogee_km.toFixed(1)} km` : "ESCAPE";
  document.getElementById("t-pe").textContent = (sim.t < 1 ? "--" : (tel.perigee_km <= 0 ? "Suborbital" : (tel.perigee_km.toFixed(1) + " km")));

  const thrPct = Math.round(tel.throttle * 100);
  document.getElementById("val-throttle").textContent = `${thrPct}%`;
  document.getElementById("rng-throttle").value = thrPct;

  const launchBtn = document.getElementById("btn-launch");
  const mobLaunch = document.getElementById("btn-mob-launch");
  const isNarrow = window.innerWidth <= 640;
  if (sim.status === "pad") {
    launchBtn.textContent = isNarrow ? "LAUNCH" : "LAUNCH [Space]";
    if (mobLaunch) mobLaunch.textContent = "LAUNCH";
  } else if (sim.stageIndex < sim.preset.stages.length - 1) {
    launchBtn.textContent = isNarrow ? "STAGE SEP" : "STAGE SEP [Space]";
    if (mobLaunch) mobLaunch.textContent = "STAGE SEP";
  } else {
    launchBtn.textContent = "STAGE 2 ACTIVE";
    if (mobLaunch) mobLaunch.textContent = "STAGE 2";
  }

  const statusMap = {
    pad: "ON PAD - READY FOR LIFTOFF",
    ascent: "ASCENT - " + tel.stageName,
    staging: "STAGE SEPARATION - COASTING TO S2 IGNITION",
    coast: "COAST TO APOGEE - " + tel.apogee_km.toFixed(0) + " km (AWAITING CIRCULARIZATION)",
    circularize: "CIRCULARIZATION BURN - STAGE 2",
    orbit: "ORBIT ACHIEVED - " + tel.apogee_km.toFixed(1) + " x " + tel.perigee_km.toFixed(1) + " KM (" + (sim.cutoffReason || "Target orbit reached") + ")",
    seco: "SECO - " + (sim.cutoffReason || "Engine cutoff") + " (" + tel.apogee_km.toFixed(1) + " x " + (tel.perigee_km <= 0 ? "Suborbital" : tel.perigee_km.toFixed(1) + " km") + ")",
    impact: "SURFACE IMPACT - PRESS RESET [R]",
  };
  document.getElementById("status-pill").textContent = statusMap[sim.status] || sim.status.toUpperCase();

  drawNavball(tel);
  updateGhostDeltaUI();
}

// ---------------------------------------------------------------------------
// 8. Main Animation Loop
// ---------------------------------------------------------------------------
const tmpVec = new THREE.Vector3();
const rocketPos = new THREE.Vector3();
const padPos = new THREE.Vector3();

function updateScene(nowMs) {
  const dtReal = Math.min(0.05, (nowMs - lastFrameMs) / 1000.0);
  lastFrameMs = nowMs;

  if (!paused) {
    applyManualSteering(dtReal);
    physicsAccum += dtReal * timeWarp;
    const maxSteps = 80;
    let steps = 0;
    while (physicsAccum >= sim.dt && steps < maxSteps) {
      sim.step(sim.dt);
      physicsAccum -= sim.dt;
      steps++;
    }
  }

  const tel = sim.telemetry;

  // Trigger detached booster visual on stage separation
  if (sim.stageIndex > prevStageIndex) {
    prevStageIndex = sim.stageIndex;
    stage1Mesh.visible = false;
    detachedBooster.visible = true;
    detachedBooster.position.copy(rocketGroup.position);
    detachedBooster.quaternion.copy(rocketGroup.quaternion);
    detachedBooster.scale.copy(rocketGroup.scale);
    const backDir = new THREE.Vector3(0, -1, 0).applyQuaternion(rocketGroup.quaternion);
    detachedState = { vel: backDir.multiplyScalar(0.35), age: 0 };
  }
  if (detachedState && !paused) {
    detachedState.age += dtReal * timeWarp;
    detachedBooster.position.addScaledVector(detachedState.vel, dtReal * timeWarp);
    detachedBooster.rotateZ(0.25 * dtReal * timeWarp);
    if (detachedState.age > 35) {
      detachedBooster.visible = false;
      detachedState = null;
    }
  }

  // Position & orient rocket in ECEF
  geoToVec3(tel.lat, tel.lon, tel.alt_km, rocketPos);
  rocketGroup.position.copy(rocketPos);

  const { up, east, north } = geoENU(tel.lat, tel.lon);
  const p = tel.pitch_deg * DEG;
  const az = tel.heading_deg * DEG;
  const horiz = new THREE.Vector3().addScaledVector(north, Math.cos(az)).addScaledVector(east, Math.sin(az)).normalize();
  const noseDir = new THREE.Vector3().addScaledVector(up, Math.sin(p)).addScaledVector(horiz, Math.cos(p)).normalize();
  const sideDir = new THREE.Vector3().crossVectors(noseDir, up);
  if (sideDir.lengthSq() < 1e-6) sideDir.copy(east);
  else sideDir.normalize();
  const fwdDir = new THREE.Vector3().crossVectors(sideDir, noseDir).normalize();
  const rotMat = new THREE.Matrix4().makeBasis(sideDir, noseDir, fwdDir);
  rocketGroup.quaternion.setFromRotationMatrix(rotMat);

  // Subtle visual scale boost at high altitude so rocket stays crisp in CHASE/PAD
  const visScale = camMode === "globe" ? 18.0 : (1.0 + Math.min(2.5, tel.alt_km / 80.0));
  rocketGroup.scale.setScalar(visScale);

  // Update exhaust plume (altitude-adaptive vacuum expansion)
  const atmo = atmosphere1976(tel.alt_km * 1000.0);
  const vacFrac = Math.max(0, Math.min(1, 1 - atmo.pressure / P0));
  const activeThr = ((sim.status === "ascent" || sim.status === "circularize") && tel.prop_pct > 0) ? tel.throttle : 0;
  plumeMat.uniforms.uThrottle.value = activeThr;
  plumeMat.uniforms.uVac.value = vacFrac;
  plumeMat.uniforms.uTime.value = nowMs * 0.001;
  plumeMesh.visible = activeThr > 0.01;
  const s1H = plumeMesh.userData.s1H || 0.05;
  plumeMesh.position.y = sim.stageIndex === 0 ? 0 : s1H;
  plumeMesh.scale.set(1 + vacFrac * 2.0, 0.5 + activeThr * (0.9 + vacFrac * 0.8), 1 + vacFrac * 2.0);
  if (plumeMesh.userData.coreMat) {
    plumeMesh.userData.coreMat.opacity = activeThr * (0.92 - vacFrac * 0.45);
    plumeMesh.userData.coreMat.color.setHex(vacFrac > 0.7 ? 0xb8d4ff : 0xfff1bf);
  }

  // Update simulated trajectory ribbon
  const hLen = Math.min(sim.history.length, MAX_SIM_PTS - 1);
  for (let i = 0; i < hLen; i++) {
    const pt = sim.history[i];
    geoToVec3(pt.lat, pt.lon, Math.max(0.05, pt.alt_km), tmpVec);
    simLinePos[i * 3] = tmpVec.x;
    simLinePos[i * 3 + 1] = tmpVec.y;
    simLinePos[i * 3 + 2] = tmpVec.z;
  }
  simLinePos[hLen * 3] = rocketPos.x;
  simLinePos[hLen * 3 + 1] = rocketPos.y;
  simLinePos[hLen * 3 + 2] = rocketPos.z;
  simLineGeo.attributes.position.needsUpdate = true;
  simLineGeo.setDrawRange(0, hLen + 1);

  // Globe marker sizing
  simMarker.position.copy(rocketPos);
  simMarker.visible = camMode === "globe";
  simMarker.scale.setScalar(18);

  // Update moving Ghost marker at matching T+
  if (ghostData) {
    const tr = ghostData.track;
    const gLat = interpArray(tr.t, tr.lat, tel.t);
    const gLon = interpArray(tr.t, tr.lon, tel.t);
    const gAlt = interpArray(tr.t, tr.alt_km, tel.t);
    if (gLat != null && gLon != null && gAlt != null) {
      geoToVec3(gLat, gLon, Math.max(0.05, gAlt), ghostMarker.position);
      ghostMarker.visible = true;
      const dist = camera.position.distanceTo(ghostMarker.position);
      ghostMarker.scale.setScalar(camMode === "globe" ? 22 : Math.max(0.008, Math.min(18, dist * 0.014)));
    } else {
      ghostMarker.visible = false;
    }
  }

  // Camera rigs
  const hKmVis = (plumeMesh.userData.hKm || 0.1) * visScale;
  const rocketMid = rocketPos.clone().addScaledVector(noseDir, hKmVis * 0.48);
  if (camMode === "chase") {
    camera.fov = 48;
    camera.updateProjectionMatrix();
    const curVisH = sim.stageIndex === 0 ? hKmVis : (hKmVis * 0.48);
    const centerPt = sim.stageIndex === 0 ? rocketMid : rocketPos.clone().addScaledVector(noseDir, hKmVis * 0.72);
    const idealDist = Math.max(0.14 * visScale, curVisH * 2.55);
    const back = new THREE.Vector3().addScaledVector(horiz, -0.58).addScaledVector(up, 0.14).addScaledVector(east, 0.42).normalize().multiplyScalar(idealDist);
    if (!camInitialized) {
      camera.position.copy(centerPt).add(back);
      controls.target.copy(centerPt);
      camOffset.copy(camera.position).sub(centerPt);
      camInitialized = true;
    } else {
      camOffset.copy(camera.position).sub(controls.target);
      const curDist = camOffset.length();
      const clampedDist = Math.max(curVisH * 1.7, Math.min(curVisH * 3.4, curDist || idealDist));
      if (curDist > 1e-5) camOffset.setLength(clampedDist);
      else camOffset.copy(back);
      controls.target.copy(centerPt);
      camera.position.copy(centerPt).add(camOffset);
    }
    camera.up.copy(up);
    controls.update();
  } else if (camMode === "pad") {
    geoToVec3(sim.site.lat, sim.site.lon, 0.04, padPos);
    const pEnu = geoENU(sim.site.lat, sim.site.lon);
    const trackerPos = padPos.clone().addScaledVector(pEnu.north, -0.55).addScaledVector(pEnu.east, -0.35).addScaledVector(pEnu.up, 0.06);
    camera.position.copy(trackerPos);
    camera.up.copy(pEnu.up);
    const distKm = trackerPos.distanceTo(rocketPos);
    camera.fov = Math.max(12, Math.min(46, 46 - distKm * 0.45));
    camera.updateProjectionMatrix();
    controls.target.copy(rocketPos);
    camera.lookAt(rocketPos);
  } else {
    // GLOBE orbital overview
    camera.fov = 45;
    camera.updateProjectionMatrix();
    if (!camInitialized) {
      camera.position.copy(rocketPos).normalize().multiplyScalar(EARTH_R + 2600).addScaledVector(east, 650);
      controls.target.copy(rocketPos);
      camera.up.set(0, 1, 0);
      camInitialized = true;
    }
    controls.update();
  }

  updateHUD();
  renderer.render(scene, camera);
  requestAnimationFrame(updateScene);
}

window.addEventListener("resize", () => {
  camera.aspect = window.innerWidth / window.innerHeight;
  camera.updateProjectionMatrix();
  renderer.setSize(window.innerWidth, window.innerHeight);
});

// Expose debug handle for deterministic headless Playwright verification
window.__FLIGHT_SIM__ = {
  sim,
  setCamMode,
  setWarp,
  loadGhost,
  stepSeconds(sec) {
    const n = Math.round(sec / sim.dt);
    for (let i = 0; i < n; i++) sim.step(sim.dt);
  },
};

syncControlsFromSim();
loadGhost("ss15");
requestAnimationFrame(updateScene);

// F-40 & R-19: Export simulated run as 1 Hz CSV with full reproducible run settings and physics SHA-256
const PHYSICS_SHA256 = "cdaebdc86a957ade2f1faf2d947f408bbb3e4ca7ba79de1ca2b116a8c1b62308";
let _simLog = [];
let _lastLogSec = -1;
const _origReset = sim.reset.bind(sim);
sim.reset = function () {
  _simLog = [];
  _lastLogSec = -1;
  return _origReset();
};
const _origStep = sim.step.bind(sim);
sim.step = function (dt) {
  const res = _origStep(dt);
  const sec = Math.floor(sim.t);
  if (sim.t >= 0 && sec > _lastLogSec && sim.telemetry) {
    _lastLogSec = sec;
    const t = sim.telemetry;
    const logG = (sec === 0 && (t.vel_rel_ms || 0) <= 0.5) ? 1.0 : (t.g_load || 0);
    _simLog.push([sec, t.stage === 1 ? "booster" : "ship", ((t.vel_rel_ms || 0) * 3.6).toFixed(1), (t.alt_km || 0).toFixed(2), logG.toFixed(3), (t.q_kpa || 0).toFixed(3), 0, "speed:sim;alt:sim", ""].join(","));
  }
  return res;
};
const _expBtn = document.getElementById("btn-export-sim-csv");
if (_expBtn) {
  _expBtn.addEventListener("click", () => {
    const s1 = sim.preset.stages[0], s2 = sim.preset.stages[1];
    const meta = [
      "# flight_replay_sim_export=2",
      "# physics_file=sim-physics.js",
      "# physics_sha256=" + PHYSICS_SHA256,
      "# preset=" + sim.preset.id,
      "# dt_s=" + sim.dt,
      "# site=" + JSON.stringify(sim.site),
      "# guidance=" + JSON.stringify(sim.apConfig),
      "# stage1_mass_kg=" + JSON.stringify({ dryMass: s1.dryMass, propMass: s1.propMass, reservePropMass: s1.reservePropMass || 0 }),
      "# stage2_mass_kg=" + JSON.stringify({ dryMass: s2.dryMass, propMass: s2.propMass, reservePropMass: s2.reservePropMass || 0 }),
      "# result=" + JSON.stringify({ status: sim.status, cutoffReason: sim.cutoffReason, apogee_km: Number((sim.telemetry.apogee_km || 0).toFixed(2)), perigee_km: Number((sim.telemetry.perigee_km || 0).toFixed(2)) }),
    ];
    const hdr = "t_s,stage,speed_kmh,alt_km,proper_g,q_kpa,tainted,provenance,video_t_s";
    const rows = _simLog.length ? _simLog : ["0,booster,0.0,0.00,1.000,0.000,0,speed:sim;alt:sim,"];
    const blob = new Blob([meta.join("\n") + "\n" + hdr + "\n" + rows.join("\n") + "\n"], { type: "text/csv;charset=utf-8" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = "sim-" + sim.preset.id + "-telemetry.csv";
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 2000);
  });
}
// F-22: Mobile bottom-sheet toggle buttons
const _btnML = document.getElementById("btn-mob-left");
const _btnMR = document.getElementById("btn-mob-right");
const _pL = document.getElementById("left-panel");
const _pR = document.getElementById("right-panel");
if (_btnML && _btnMR && _pL && _pR) {
  _btnML.addEventListener("click", () => { const open = !_pL.classList.contains("mob-open"); _pL.classList.toggle("mob-open", open); _pR.classList.remove("mob-open"); _btnML.classList.toggle("active", open); _btnMR.classList.remove("active"); });
  _btnMR.addEventListener("click", () => { const open = !_pR.classList.contains("mob-open"); _pR.classList.toggle("mob-open", open); _pL.classList.remove("mob-open"); _btnMR.classList.toggle("active", open); _btnML.classList.remove("active"); });
}
