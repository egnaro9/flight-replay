// Flight Replay /sim/ - 3-DOF Orbital Ascent Physics Engine
// Public reference vehicle parameters (estimates for simulation only, not real flight telemetry).

export const R_E = 6371000.0;              // Earth mean radius (m)
export const MU = 3.986004418e14;          // Earth gravitational parameter (m^3/s^2)
export const G0 = 9.80665;                 // Standard gravity (m/s^2)
export const OMEGA_E = 7.2921159e-5;       // Earth sidereal rotation rate (rad/s)
export const P0 = 101325.0;                // Sea-level standard pressure (Pa)
export const R_AIR = 287.05287;            // Specific gas constant for dry air (J/(kg*K))
export const GAMMA_AIR = 1.4;              // Ratio of specific heats

const DEG = Math.PI / 180;
const RAD = 180 / Math.PI;

// 1976 US Standard Atmosphere base layers (geopotential altitude in m)
const ATMO_LAYERS = [
  { h: 0,     T: 288.15, L: -0.0065, P: 101325.0 },
  { h: 11000, T: 216.65, L:  0.0,    P: 22632.06 },
  { h: 20000, T: 216.65, L:  0.001,  P: 5474.889 },
  { h: 32000, T: 228.65, L:  0.0028, P: 868.0187 },
  { h: 47000, T: 270.65, L:  0.0,    P: 110.9063 },
  { h: 51000, T: 270.65, L: -0.0028, P: 66.93887 },
  { h: 71000, T: 214.65, L: -0.002,  P: 3.956420 },
  { h: 84852, T: 186.946, L: 0.0,    P: 0.373380 },
];

export function atmosphere1976(alt_m) {
  if (alt_m >= 200000) {
    return { rho: 0, pressure: 0, temp: 186.95, a: 274.0 };
  }
  const h_clamped = Math.max(0, alt_m);
  const h_g = (R_E * h_clamped) / (R_E + h_clamped);

  if (h_g >= 84852) {
    const top = ATMO_LAYERS[ATMO_LAYERS.length - 1];
    const H = 6400.0;
    const P = top.P * Math.exp(-(h_g - top.h) / H);
    const T = top.T;
    const rho = P / (R_AIR * T);
    const a = Math.sqrt(GAMMA_AIR * R_AIR * T);
    return { rho, pressure: P, temp: T, a };
  }

  let layer = ATMO_LAYERS[0];
  for (let i = ATMO_LAYERS.length - 1; i >= 0; i--) {
    if (h_g >= ATMO_LAYERS[i].h) {
      layer = ATMO_LAYERS[i];
      break;
    }
  }
  const dh = h_g - layer.h;
  const T = layer.T + layer.L * dh;
  let P;
  if (Math.abs(layer.L) < 1e-12) {
    P = layer.P * Math.exp((-G0 * dh) / (R_AIR * layer.T));
  } else {
    P = layer.P * Math.pow(T / layer.T, -G0 / (R_AIR * layer.L));
  }
  const rho = P / (R_AIR * T);
  const a = Math.sqrt(GAMMA_AIR * R_AIR * T);
  return { rho, pressure: P, temp: T, a };
}

export function dragCoeff(mach, cdBase) {
  if (mach < 0.75) return cdBase;
  if (mach < 1.35) {
    const x = (mach - 1.05) / 0.18;
    return cdBase * (1.0 + 1.15 * Math.exp(-x * x));
  }
  return cdBase * (0.95 + 0.55 / Math.sqrt(Math.max(0.25, mach * mach - 1.0)));
}

export const VEHICLE_PRESETS = {
  starship: {
    id: "starship",
    name: "Starship + Super Heavy",
    note: "Public reference estimate (33x Raptor S1, 6x Raptor/RVac S2)",
    defaultSite: { name: "Starbase Pad, Texas", lat: 25.996, lon: -97.155, azimuth_deg: 97 },
    defaultGhost: "ss15",
    height_m: 121,
    diameter_m: 9.0,
    stagingDelay_s: 0.5, // Hot-staging
    autopilotDefaults: { kickAlt_m: 500, kickDeg: 16.0, targetApogee_km: 195, maxQCap_kpa: 38 },
    stages: [
      {
        name: "Super Heavy (33x Raptor)",
        dryMass: 835200,   // Booster dry mass + calibrated landing reserve
        propMass: 2644800, // Calibrated usable ascent propellant
        thrustSL: 74400000,
        thrustVac: 80000000,
        ispSL: 327,
        ispVac: 350,
        area: 63.62,
        cdBase: 0.30,
        maxG: 4.5,
      },
      {
        name: "Starship (6x Raptor/RVac)",
        dryMass: 220000,   // 120t ship dry + 100t payload
        propMass: 1200000,
        thrustSL: 12000000,
        thrustVac: 14700000,
        ispSL: 330,
        ispVac: 372,
        area: 63.62,
        cdBase: 0.26,
        maxG: 4.5,
      },
    ],
  },
  falcon9: {
    id: "falcon9",
    name: "Falcon 9 Block 5",
    note: "Public reference estimate (9x Merlin 1D S1, 1x MVac S2)",
    defaultSite: { name: "SLC-4E, Vandenberg", lat: 34.632, lon: -120.611, azimuth_deg: 155.4 },
    defaultGhost: "f9b",
    height_m: 70,
    diameter_m: 3.66,
    stagingDelay_s: 3.0,
    autopilotDefaults: { kickAlt_m: 450, kickDeg: 13.0, targetApogee_km: 205, maxQCap_kpa: 33 },
    stages: [
      {
        name: "Stage 1 (9x Merlin 1D)",
        dryMass: 61040,    // 25.6t dry + calibrated ASDS recovery reserve
        propMass: 374960,  // Calibrated usable ascent propellant
        thrustSL: 7607000,
        thrustVac: 8227000,
        ispSL: 282,
        ispVac: 311,
        area: 10.52,
        cdBase: 0.28,
        maxG: 4.2,
      },
      {
        name: "Stage 2 (1x Merlin Vac)",
        dryMass: 19500,    // 4.5t stage dry + 15t payload
        propMass: 107500,
        thrustSL: 845000,
        thrustVac: 981000,
        ispSL: 300,
        ispVac: 348,
        area: 10.52,
        cdBase: 0.24,
        maxG: 5.0,
      },
    ],
  },
  electron: {
    id: "electron",
    name: "Rocket Lab Electron",
    note: "Public reference estimate (9x Rutherford S1, 1x Rutherford Vac S2)",
    defaultSite: { name: "LC-1, Mahia Peninsula", lat: -39.2615, lon: 177.8649, azimuth_deg: 85 },
    defaultGhost: "rl_electron_n101",
    height_m: 18,
    diameter_m: 1.2,
    stagingDelay_s: 2.5,
    autopilotDefaults: { kickAlt_m: 400, kickDeg: 13.0, targetApogee_km: 240, maxQCap_kpa: 30 },
    stages: [
      {
        name: "Stage 1 (9x Rutherford)",
        dryMass: 2244,
        propMass: 7956,
        thrustSL: 190000,
        thrustVac: 216000,
        ispSL: 311,
        ispVac: 343,
        area: 1.13,
        cdBase: 0.28,
        maxG: 5.5,
      },
      {
        name: "Stage 2 (1x Rutherford Vac)",
        dryMass: 450,      // 260 kg dry + 190 kg payload
        propMass: 2150,
        thrustSL: 22000,
        thrustVac: 25800,
        ispSL: 310,
        ispVac: 343,
        area: 1.13,
        cdBase: 0.24,
        maxG: 6.0,
      },
    ],
  },
  newglenn: {
    id: "newglenn",
    name: "Blue Origin New Glenn",
    note: "Public reference estimate (7x BE-4 S1, 2x BE-3U S2)",
    defaultSite: { name: "LC-36, Cape Canaveral", lat: 28.4696, lon: -80.5393, azimuth_deg: 90 },
    defaultGhost: "bo_newglenn_ng2",
    height_m: 98,
    diameter_m: 7.0,
    stagingDelay_s: 3.0,
    autopilotDefaults: { kickAlt_m: 550, kickDeg: 11.0, targetApogee_km: 215, maxQCap_kpa: 32 },
    stages: [
      {
        name: "Stage 1 (7x BE-4)",
        dryMass: 177300,   // Booster dry + calibrated recovery reserve
        propMass: 807700,
        thrustSL: 17150000,
        thrustVac: 19000000,
        ispSL: 310,
        ispVac: 340,
        area: 38.48,
        cdBase: 0.30,
        maxG: 4.0,
      },
      {
        name: "Stage 2 (2x BE-3U)",
        dryMass: 55000,    // 25t stage dry + 30t payload
        propMass: 220000,
        thrustSL: 1200000,
        thrustVac: 1560000,
        ispSL: 380,
        ispVac: 445,
        area: 38.48,
        cdBase: 0.26,
        maxG: 4.5,
      },
    ],
  },
};

function vDot(a, b) { return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]; }
function vCross(a, b) {
  return [
    a[1] * b[2] - a[2] * b[1],
    a[2] * b[0] - a[0] * b[2],
    a[0] * b[1] - a[1] * b[0],
  ];
}
function vNorm(a) { return Math.sqrt(a[0] * a[0] + a[1] * a[1] + a[2] * a[2]); }
function vScale(a, s) { return [a[0] * s, a[1] * s, a[2] * s]; }
function vAdd(a, b) { return [a[0] + b[0], a[1] + b[1], a[2] + b[2]]; }
function vSub(a, b) { return [a[0] - b[0], a[1] - b[1], a[2] - b[2]]; }
function vUnit(a) {
  const n = vNorm(a);
  return n > 1e-12 ? [a[0] / n, a[1] / n, a[2] / n] : [0, 0, 1];
}
function clamp(x, lo, hi) { return Math.max(lo, Math.min(hi, x)); }

export function enuFrame(r) {
  const uUp = vUnit(r);
  const eRaw = [-r[1], r[0], 0];
  const eLen = vNorm(eRaw);
  const uEast = eLen > 1e-9 ? [eRaw[0] / eLen, eRaw[1] / eLen, 0] : [0, 1, 0];
  const uNorth = vCross(uUp, uEast);
  return { uUp, uEast, uNorth };
}

export function eciToLatLonAlt(r, t) {
  const rMag = vNorm(r);
  const alt_m = rMag - R_E;
  const lat = Math.asin(clamp(r[2] / rMag, -1, 1)) * RAD;
  let lon = (Math.atan2(r[1], r[0]) - OMEGA_E * t) * RAD;
  lon = ((lon + 540) % 360) - 180;
  return { lat, lon, alt_m, rMag };
}

export function greatCircleKm(lat1Deg, lon1Deg, lat2Deg, lon2Deg) {
  const p1 = lat1Deg * DEG;
  const p2 = lat2Deg * DEG;
  const dl = (lon2Deg - lon1Deg) * DEG;
  const c = clamp(Math.sin(p1) * Math.sin(p2) + Math.cos(p1) * Math.cos(p2) * Math.cos(dl), -1, 1);
  return (R_E * Math.acos(c)) / 1000.0;
}

export function computeOrbitalElements(r, v) {
  const rMag = vNorm(r);
  const vMag = vNorm(v);
  const h = vCross(r, v);
  const hMag = vNorm(h);
  const eps = 0.5 * vMag * vMag - MU / rMag;
  const vCrossH = vCross(v, h);
  const rUnit = vUnit(r);
  const eVec = [
    vCrossH[0] / MU - rUnit[0],
    vCrossH[1] / MU - rUnit[1],
    vCrossH[2] / MU - rUnit[2],
  ];
  const ecc = vNorm(eVec);
  const inc_deg = hMag > 1e-6 ? Math.acos(clamp(h[2] / hMag, -1, 1)) * RAD : 0;

  let apogee_km = Infinity;
  let perigee_km = ((hMag * hMag) / (MU * (1 + ecc)) - R_E) / 1000.0;

  if (eps < -1e-6) {
    const sma = -MU / (2 * eps);
    apogee_km = (sma * (1 + ecc) - R_E) / 1000.0;
    perigee_km = (sma * (1 - ecc) - R_E) / 1000.0;
  }
  return { apogee_km, perigee_km, ecc, inc_deg, specificEnergy: eps };
}

export class AscentSimulator {
  constructor(presetId = "starship", siteOverride = null) {
    this.dt = 0.05;
    this.loadPreset(presetId, siteOverride);
  }

  loadPreset(presetId, siteOverride = null) {
    const preset = VEHICLE_PRESETS[presetId] || VEHICLE_PRESETS.starship;
    this.preset = preset;
    this.site = siteOverride ? { ...preset.defaultSite, ...siteOverride } : { ...preset.defaultSite };
    this.apConfig = { ...preset.autopilotDefaults };
    this.reset();
  }

  setSite(site) {
    this.site = { ...this.site, ...site };
    this.reset();
  }

  reset() {
    const lat = this.site.lat * DEG;
    const lon = this.site.lon * DEG;
    const uUp = [Math.cos(lat) * Math.cos(lon), Math.cos(lat) * Math.sin(lon), Math.sin(lat)];
    const r0 = vScale(uUp, R_E + 5.0);
    const v0 = [-OMEGA_E * r0[1], OMEGA_E * r0[0], 0];

    this.t = 0;
    this.r = r0;
    this.v = v0;
    this.stageIndex = 0;
    this.stageProp = this.preset.stages.map((s) => s.propMass);
    this.status = "pad"; // pad | ascent | staging | orbit | seco | impact
    this.stagingTimer = 0;

    this.autopilot = true;
    this.pitch_deg = 90.0;
    this.heading_deg = this.site.azimuth_deg;
    this.throttle = 0.0;

    this.dvExpended = 0;
    this.maxQ_kpa = 0;
    this.maxQ_t = 0;
    this.meco_t = null;
    this.meco_alt_km = null;
    this.meco_vel_ms = null;
    this.seco_t = null;
    this.maxAlt_km = 0;
    this.maxVel_ms = 0;
    this.maxG = 0;
    this.events = [];
    this.history = [];
    this._lastHistT = -1;

    this.telemetry = this._buildTelemetry(0, 0, 0, 0, 0);
    this._recordHistory();
  }

  launch() {
    if (this.status !== "pad") return;
    this.status = "ascent";
    this.throttle = 1.0;
    this.events.push({ t: this.t, label: "Liftoff" });
  }

  stageSep() {
    if (this.status === "pad") {
      this.launch();
      return;
    }
    if (this.stageIndex >= this.preset.stages.length - 1) return;
    if (this.status === "staging") return;

    this.meco_t = this.t;
    this.meco_alt_km = this.telemetry.alt_km;
    this.meco_vel_ms = this.telemetry.vel_rel_ms;
    this.events.push({ t: this.t, label: "MECO / Stage Sep" });

    this.stageProp[this.stageIndex] = 0;
    this.stageIndex += 1;
    this.status = "staging";
    this.stagingTimer = this.preset.stagingDelay_s;
    this.throttle = 0.0;
  }

  totalMass(stageIdx, propCurrent) {
    let m = 0;
    for (let i = stageIdx; i < this.preset.stages.length; i++) {
      m += this.preset.stages[i].dryMass;
      m += i === stageIdx ? Math.max(0, propCurrent) : this.stageProp[i];
    }
    return m;
  }

  _thrustVector(r, pitchDeg, headingDeg) {
    const { uUp, uEast, uNorth } = enuFrame(r);
    const p = pitchDeg * DEG;
    const az = headingDeg * DEG;
    const uHoriz = vAdd(vScale(uNorth, Math.cos(az)), vScale(uEast, Math.sin(az)));
    return vUnit(vAdd(vScale(uUp, Math.sin(p)), vScale(uHoriz, Math.cos(p))));
  }

  _progradeAngles(r, vRel) {
    const { uUp, uEast, uNorth } = enuFrame(r);
    const vMag = vNorm(vRel);
    if (vMag < 2.0) return { pitch_deg: 90, heading_deg: this.site.azimuth_deg };
    const vUp = vDot(vRel, uUp);
    const vN = vDot(vRel, uNorth);
    const vE = vDot(vRel, uEast);
    const vH = Math.sqrt(vN * vN + vE * vE);
    const pitch_deg = Math.atan2(vUp, vH) * RAD;
    let heading_deg = vH > 1.0 ? Math.atan2(vE, vN) * RAD : this.site.azimuth_deg;
    heading_deg = (heading_deg + 360) % 360;
    return { pitch_deg, heading_deg };
  }

  _updateAutopilot() {
    if (!this.autopilot || this.status !== "ascent") return;

    const tel = this.telemetry;
    const alt_m = tel.alt_km * 1000.0;
    const cfg = this.apConfig;
    const stage = this.preset.stages[this.stageIndex];
    const pro = this._progradeAngles(this.r, tel.vRel);

    this.heading_deg = this.site.azimuth_deg;

    // Auto-stage on S1 depletion
    if (this.stageProp[this.stageIndex] <= 0.5 && this.stageIndex < this.preset.stages.length - 1) {
      this.stageSep();
      return;
    }

    // SECO when stable LEO achieved or S2 propellant depleted
    if (this.stageIndex === this.preset.stages.length - 1) {
      // F-14: Cut off Stage 2 when predicted apogee reaches targetApogee_km (strict upper limit)
      if (tel.alt_km >= 95 && tel.apogee_km >= cfg.targetApogee_km) {
        this.throttle = 0;
        this.seco_t = this.t;
        this.apogee_miss_km = tel.apogee_km - cfg.targetApogee_km;
        this.status = tel.perigee_km >= 140 ? "orbit" : "seco";
        return;
      }
      if (this.stageProp[this.stageIndex] <= 0.5) {
        this.throttle = 0;
        this.status = tel.perigee_km >= 140 ? "orbit" : "seco";
        this.seco_t = this.t;
        this.events.push({ t: this.t, label: "SECO (Depletion)" });
        return;
      }
    }

    const atmo = atmosphere1976(alt_m);
    const fracVac = clamp(1 - atmo.pressure / P0, 0, 1);
    const maxThrust = stage.thrustSL + (stage.thrustVac - stage.thrustSL) * fracVac;
    const curMass = this.totalMass(this.stageIndex, this.stageProp[this.stageIndex]);

    // Throttle control: Max-Q bucket + G-limiter
    let thr = 1.0;
    if (this.stageIndex === 0 && tel.q_kpa > cfg.maxQCap_kpa * 0.72 && tel.alt_km < 22) {
      const excess = (tel.q_kpa - cfg.maxQCap_kpa * 0.72) / (cfg.maxQCap_kpa * 0.35);
      thr = clamp(1.0 - 0.34 * excess, 0.62, 1.0);
    }
    const fullG = maxThrust / (curMass * G0);
    if (fullG > stage.maxG) {
      thr = Math.min(thr, stage.maxG / fullG);
    }
    this.throttle = clamp(thr, 0.2, 1.0);

    // Pitch program
    if (this.stageIndex === 0) {
      if (alt_m < cfg.kickAlt_m) {
        this.pitch_deg = 90.0;
      } else if (alt_m < cfg.kickAlt_m + 2200) {
        const frac = clamp((alt_m - cfg.kickAlt_m) / 2200, 0, 1);
        const targetPitch = 90.0 - cfg.kickDeg * frac;
        this.pitch_deg = Math.min(this.pitch_deg, targetPitch);
      } else {
        // Atmospheric gravity turn: track Earth-relative prograde
        const target = clamp(pro.pitch_deg, 16.0, 88.0);
        const maxRate = 2.5 * this.dt;
        this.pitch_deg += clamp(target - this.pitch_deg, -maxRate, maxRate);
      }
    } else {
      // Closed-loop vertical-channel orbital insertion guidance (PEG-style)
      const rMag = vNorm(this.r);
      const { uUp } = enuFrame(this.r);
      const vUp = vDot(this.v, uUp);
      const vMagSq = vDot(this.v, this.v);
      const vHorizSq = Math.max(0, vMagSq - vUp * vUp);
      const gEff = MU / (rMag * rMag) - vHorizSq / rMag;
      const aThrust = Math.max(0.5, (this.throttle * maxThrust) / curMass);

      const targetAlt_m = cfg.targetApogee_km * 1000.0;
      const apRem = cfg.targetApogee_km - tel.apogee_km;
      if (tel.alt_km >= 95 && apRem < 18 && apRem > 0) { this.throttle = Math.min(this.throttle, Math.max(0.08, apRem / 18)); }
      const altErr = targetAlt_m - alt_m;
      // Smoothly drive vertical speed to zero at target insertion altitude
      const vUpDesired = clamp(altErr / 95.0, -35.0, 380.0);
      const aUpCmd = gEff + (vUpDesired - vUp) / 28.0;
      const sinP = clamp(aUpCmd / aThrust, -0.18, 0.72);
      const targetPitch = Math.asin(sinP) * RAD;

      const maxRate = 3.0 * this.dt;
      this.pitch_deg += clamp(targetPitch - this.pitch_deg, -maxRate, maxRate);
    }
  }

  _derivs(r, v, prop, stageIdx, throttle, pitchDeg, headingDeg) {
    const rMag = vNorm(r);
    const alt_m = rMag - R_E;
    const stage = this.preset.stages[stageIdx];
    const mass = this.totalMass(stageIdx, prop);

    const invR3 = -MU / (rMag * rMag * rMag);
    const aGrav = [r[0] * invR3, r[1] * invR3, r[2] * invR3];

    const vAtmo = [-OMEGA_E * r[1], OMEGA_E * r[0], 0];
    const vRel = vSub(v, vAtmo);
    const vRelMag = vNorm(vRel);
    const atmo = atmosphere1976(alt_m);
    const mach = atmo.a > 1e-3 ? vRelMag / atmo.a : 0;
    const q = 0.5 * atmo.rho * vRelMag * vRelMag;
    const cd = dragCoeff(mach, stage.cdBase);
    const dragMag = q * cd * stage.area;
    const fDrag = vRelMag > 1e-6 ? vScale(vRel, -dragMag / vRelMag) : [0, 0, 0];

    const activeThrottle = prop > 0 ? clamp(throttle, 0, 1) : 0;
    const fracVac = clamp(1 - atmo.pressure / P0, 0, 1);
    const thrustMax = stage.thrustSL + (stage.thrustVac - stage.thrustSL) * fracVac;
    const isp = stage.ispSL + (stage.ispVac - stage.ispSL) * fracVac;
    const thrustMag = activeThrottle * thrustMax;
    const uThrust = this._thrustVector(r, pitchDeg, headingDeg);
    const fThrust = vScale(uThrust, thrustMag);
    const dProp = thrustMag > 0 ? -thrustMag / (isp * G0) : 0;

    const aNonGrav = [
      (fThrust[0] + fDrag[0]) / mass,
      (fThrust[1] + fDrag[1]) / mass,
      (fThrust[2] + fDrag[2]) / mass,
    ];
    const aTotal = vAdd(aGrav, aNonGrav);

    return {
      dr: v,
      dv: aTotal,
      dProp,
      thrustMag,
      mass,
      q_kpa: q / 1000.0,
      mach,
      gLoad: vNorm(aNonGrav) / G0,
    };
  }

  step(dt = this.dt) {
    if (this.status === "pad" || this.status === "impact") {
      return this.telemetry;
    }

    if (this.status === "staging") {
      this.stagingTimer -= dt;
      if (this.stagingTimer <= 0) {
        this.status = "ascent";
        this.throttle = 1.0;
        this.events.push({ t: this.t, label: "Stage 2 Ignition" });
      }
    }

    if (this.autopilot && this.status === "ascent") {
      this._updateAutopilot();
    }

    const activeThrottle = (this.status === "ascent" && this.stageProp[this.stageIndex] > 0) ? this.throttle : 0;
    const pDeg = this.pitch_deg;
    const hDeg = this.heading_deg;
    const sIdx = this.stageIndex;
    const prop0 = this.stageProp[sIdx];

    // RK4 integration
    const k1 = this._derivs(this.r, this.v, prop0, sIdx, activeThrottle, pDeg, hDeg);

    const r2 = vAdd(this.r, vScale(k1.dr, 0.5 * dt));
    const v2 = vAdd(this.v, vScale(k1.dv, 0.5 * dt));
    const p2 = Math.max(0, prop0 + 0.5 * dt * k1.dProp);
    const k2 = this._derivs(r2, v2, p2, sIdx, activeThrottle, pDeg, hDeg);

    const r3 = vAdd(this.r, vScale(k2.dr, 0.5 * dt));
    const v3 = vAdd(this.v, vScale(k2.dv, 0.5 * dt));
    const p3 = Math.max(0, prop0 + 0.5 * dt * k2.dProp);
    const k3 = this._derivs(r3, v3, p3, sIdx, activeThrottle, pDeg, hDeg);

    const r4 = vAdd(this.r, vScale(k3.dr, dt));
    const v4 = vAdd(this.v, vScale(k3.dv, dt));
    const p4 = Math.max(0, prop0 + dt * k3.dProp);
    const k4 = this._derivs(r4, v4, p4, sIdx, activeThrottle, pDeg, hDeg);

    for (let i = 0; i < 3; i++) {
      this.r[i] += (dt / 6) * (k1.dr[i] + 2 * k2.dr[i] + 2 * k3.dr[i] + k4.dr[i]);
      this.v[i] += (dt / 6) * (k1.dv[i] + 2 * k2.dv[i] + 2 * k3.dv[i] + k4.dv[i]);
    }
    this.stageProp[sIdx] = Math.max(0, prop0 + (dt / 6) * (k1.dProp + 2 * k2.dProp + 2 * k3.dProp + k4.dProp));
    this.t += dt;

    if (k1.thrustMag > 0 && k1.mass > 0) {
      this.dvExpended += (k1.thrustMag / k1.mass) * dt;
    }

    const rMag = vNorm(this.r);
    if (rMag < R_E && this.t > 3.0) {
      this.r = vScale(vUnit(this.r), R_E);
      this.v = [-OMEGA_E * this.r[1], OMEGA_E * this.r[0], 0];
      this.status = "impact";
      this.throttle = 0;
      this.events.push({ t: this.t, label: "Surface Impact" });
    } else if (rMag < R_E) {
      this.r = vScale(vUnit(this.r), R_E + 5.0);
      this.v = [-OMEGA_E * this.r[1], OMEGA_E * this.r[0], 0];
    }

    this.telemetry = this._buildTelemetry(k1.q_kpa, k1.mach, k1.gLoad, k1.thrustMag, k1.mass);

    if (this.telemetry.q_kpa > this.maxQ_kpa) {
      this.maxQ_kpa = this.telemetry.q_kpa;
      this.maxQ_t = this.t;
    }
    if (this.telemetry.alt_km > this.maxAlt_km) this.maxAlt_km = this.telemetry.alt_km;
    if (this.telemetry.vel_rel_ms > this.maxVel_ms) this.maxVel_ms = this.telemetry.vel_rel_ms;
    if (this.telemetry.g_load > this.maxG) this.maxG = this.telemetry.g_load;

    if (this.t - this._lastHistT >= 1.0) {
      this._recordHistory();
    }

    return this.telemetry;
  }

  _buildTelemetry(q_kpa, mach, g_load, thrust_n, mass_kg) {
    const geo = eciToLatLonAlt(this.r, this.t);
    const vAtmo = [-OMEGA_E * this.r[1], OMEGA_E * this.r[0], 0];
    const vRel = vSub(this.v, vAtmo);
    const vel_rel_ms = vNorm(vRel);
    const vel_eci_ms = vNorm(this.v);
    const downrange_km = greatCircleKm(this.site.lat, this.site.lon, geo.lat, geo.lon);
    const orb = computeOrbitalElements(this.r, this.v);
    const pro = this._progradeAngles(this.r, vRel);
    const stage = this.preset.stages[this.stageIndex];
    const propPct = stage.propMass > 0 ? (this.stageProp[this.stageIndex] / stage.propMass) * 100.0 : 0;

    return {
      t: this.t,
      status: this.status,
      stage: this.stageIndex + 1,
      stageName: stage.name,
      alt_km: Math.max(0, geo.alt_m / 1000.0),
      downrange_km,
      lat: geo.lat,
      lon: geo.lon,
      vel_rel_ms,
      vel_eci_ms,
      mach,
      q_kpa,
      g_load,
      prop_pct: clamp(propPct, 0, 100),
      mass_kg: mass_kg || this.totalMass(this.stageIndex, this.stageProp[this.stageIndex]),
      thrust_kn: thrust_n / 1000.0,
      throttle: this.throttle,
      pitch_deg: this.pitch_deg,
      heading_deg: this.heading_deg,
      prograde_pitch_deg: pro.pitch_deg,
      prograde_heading_deg: pro.heading_deg,
      apogee_km: orb.apogee_km,
      perigee_km: orb.perigee_km,
      ecc: orb.ecc,
      inc_deg: orb.inc_deg,
      dv_ms: this.dvExpended,
      vRel,
    };
  }

  _recordHistory() {
    this._lastHistT = this.t;
    const t = this.telemetry;
    this.history.push({
      t: t.t,
      lat: t.lat,
      lon: t.lon,
      alt_km: t.alt_km,
      vel_rel_ms: t.vel_rel_ms,
      q_kpa: t.q_kpa,
      stage: t.stage,
    });
  }
}
