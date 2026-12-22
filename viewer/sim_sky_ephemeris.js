// sim_sky_ephemeris.js
// Pure offline astronomical sky ephemeris for Flight Replay.
// Zero external APIs, zero network calls, zero dependencies.
//
// Coordinate convention matches globe.js llToVec(lat, lon):
//   x =  cos(lat) * cos(lon)
//   y =  sin(lat)
//   z = -cos(lat) * sin(lon)
// where +X is the Prime Meridian (lat=0, lon=0), +Y is the North Geographic Pole,
// and -Z is 90 deg East longitude.
//
// At Greenwich Mean Sidereal Time (GMST), a celestial body at equatorial (RA, Dec)
// has sub-stellar latitude = Dec and sub-stellar East longitude = RA - GMST.
// Because globe.js builds stars_bsc2000.json at (cos(dec)*cos(ra), sin(dec), -cos(dec)*sin(ra)),
// rotating the starfield Points object around +Y by starfieldRotationY(gmstRad) = -gmstRad
// aligns all 2,000 catalog stars to the exact UTC instant.

const DEG = Math.PI / 180;
const RAD = 180 / Math.PI;
const TWO_PI = Math.PI * 2;
const J2000_JD = 2451545.0;
const AU_KM = 149597870.7;

export const LAUNCH_SITES = {
  starbase: { name: 'Starbase Pad, Texas', lat: 25.996, lon: -97.155 },
  canaveral: { name: 'SLC-40, Cape Canaveral', lat: 28.5619, lon: -80.5772 },
  vandenberg: { name: 'SLC-4E, Vandenberg', lat: 34.632, lon: -120.611 },
};

// Independently verified UTC liftoff timestamps from Jonathan McDowell's GCAT
// launch catalog (https://planet4589.org/space/gcat/tsv/launch/launch.tsv,
// release 2026 Dec 11).
export const VERIFIED_LAUNCH_UTC = {
  ss13: '2026-07-24T22:51:00Z',
  ss14: '2026-09-28T12:48:59Z',
  ss16: '2026-12-21T21:13:00Z',
  ss15: '2026-11-13T22:47:36Z',
  f9a: '2026-11-12T04:36:30Z',
  f9b: '2026-10-31T04:04:34Z',
  nrol: '2026-11-22T12:23:56Z',
  ng25: '2026-11-29T15:47:23Z',
  u432: '2026-11-07T00:48:42Z',
  old23: '2023-09-01T02:21:50Z',
};

const FLIGHT_SITE_MAP = {
  ss13: 'starbase',
  ss14: 'starbase',
  ss16: 'starbase',
  ss15: 'starbase',
  f9a: 'vandenberg',
  f9b: 'vandenberg',
  nrol: 'vandenberg',
  ng25: 'canaveral',
  u432: 'vandenberg',
  old23: 'canaveral',
};

function clamp(v, lo, hi) {
  return v < lo ? lo : v > hi ? hi : v;
}

function norm360(deg) {
  const x = deg % 360;
  return x < 0 ? x + 360 : x;
}

function norm180(deg) {
  const x = norm360(deg);
  return x > 180 ? x - 360 : x;
}

function norm2Pi(rad) {
  const x = rad % TWO_PI;
  return x < 0 ? x + TWO_PI : x;
}

function toUtcDate(input) {
  if (input instanceof Date) {
    if (Number.isNaN(input.getTime())) throw new Error('Invalid Date');
    return input;
  }
  if (typeof input === 'number' && Number.isFinite(input)) {
    return new Date(input);
  }
  if (typeof input === 'string') {
    const s = /Z|[+-]\d{2}:?\d{2}$/.test(input) ? input : input + 'Z';
    const d = new Date(s);
    if (!Number.isNaN(d.getTime())) return d;
  }
  throw new Error('Unsupported utcDate input: ' + String(input));
}

// Julian Date (UTC) for a Date, ISO string, or Unix ms timestamp.
export function julianDate(utcDate) {
  const d = toUtcDate(utcDate);
  return d.getTime() / 86400000 + 2440587.5;
}

// Greenwich Mean Sidereal Time in radians [0, 2*PI) using the IAU 1982 / Meeus
// formula (Chapter 12, Eq. 12.4), accurate to < 0.1 arcsec.
export function gmstRadians(utcDate) {
  const jd = julianDate(utcDate);
  const d = jd - J2000_JD;
  const T = d / 36525.0;
  const gmstDeg =
    280.46061837 +
    360.98564736629 * d +
    0.000387933 * T * T -
    (T * T * T) / 38710000.0;
  return norm360(gmstDeg) * DEG;
}

// Mean obliquity of the ecliptic in radians (Meeus Eq. 22.2).
function obliquityRadians(T) {
  const epsDeg =
    23.439291111 -
    0.013004167 * T -
    1.639e-7 * T * T +
    5.036e-7 * T * T * T;
  return epsDeg * DEG;
}

// Convert ecliptic longitude and latitude (radians) to equatorial RA and Dec (radians).
function eclipticToEquatorial(lonRad, latRad, epsRad) {
  const sinLon = Math.sin(lonRad);
  const cosLon = Math.cos(lonRad);
  const sinLat = Math.sin(latRad);
  const cosLat = Math.cos(latRad);
  const sinEps = Math.sin(epsRad);
  const cosEps = Math.cos(epsRad);

  const xEq = cosLat * cosLon;
  const yEq = cosLat * sinLon * cosEps - sinLat * sinEps;
  const zEq = cosLat * sinLon * sinEps + sinLat * cosEps;

  const raRad = norm2Pi(Math.atan2(yEq, xEq));
  const decRad = Math.asin(clamp(zEq, -1, 1));
  return { raRad, decRad };
}

// Transform equatorial (RA, Dec) in radians at a given GMST (radians) into
// the exact globe.js unit direction vector:
//   lat = Dec, lon = RA - GMST
//   x = cos(lat)*cos(lon), y = sin(lat), z = -cos(lat)*sin(lon)
export function raDecToGlobeVec(raRad, decRad, gmstRad) {
  const lon = raRad - gmstRad;
  const cd = Math.cos(decRad);
  return {
    x: cd * Math.cos(lon),
    y: Math.sin(decRad),
    z: -cd * Math.sin(lon),
  };
}

// Y-axis rotation angle (radians) to apply to globe.js's starfield Points mesh
// (built from stars_bsc2000.json) so every star aligns with raDecToGlobeVec.
export function starfieldRotationY(gmstRad) {
  return -norm2Pi(gmstRad);
}

// Compute local elevation and azimuth (deg, clockwise from north) of a globe
// unit direction vector from a geographic site (lat, lon in degrees).
export function globeDirToAltAz(dir, latDeg, lonDeg) {
  const la = latDeg * DEG;
  const lo = lonDeg * DEG;
  const upX = Math.cos(la) * Math.cos(lo);
  const upY = Math.sin(la);
  const upZ = -Math.cos(la) * Math.sin(lo);

  const eastX = -Math.sin(lo);
  const eastY = 0;
  const eastZ = -Math.cos(lo);

  const northX = -Math.sin(la) * Math.cos(lo);
  const northY = Math.cos(la);
  const northZ = Math.sin(la) * Math.sin(lo);

  const dotUp = clamp(dir.x * upX + dir.y * upY + dir.z * upZ, -1, 1);
  const dotEast = dir.x * eastX + dir.y * eastY + dir.z * eastZ;
  const dotNorth = dir.x * northX + dir.y * northY + dir.z * northZ;

  const elevationDeg = Math.asin(dotUp) * RAD;
  const azimuthDeg = norm360(Math.atan2(dotEast, dotNorth) * RAD);
  return { elevationDeg, azimuthDeg };
}

function sunPhaseFor(elevationDeg) {
  if (elevationDeg > 0) return 'day';
  if (elevationDeg > -6) return 'civil_twilight';
  if (elevationDeg > -12) return 'nautical_twilight';
  if (elevationDeg > -18) return 'astronomical_twilight';
  return 'night';
}

// Low-precision Meeus / NOAA solar ephemeris (~0.01 deg) in the globe.js frame.
export function computeSunEphemeris(utcDate, site = null) {
  const jd = julianDate(utcDate);
  const T = (jd - J2000_JD) / 36525.0;
  const gmstRad = gmstRadians(utcDate);

  const L0 = norm360(280.46646 + T * (36000.76983 + 0.0003032 * T));
  const M = norm360(357.52911 + T * (35999.05029 - 0.0001537 * T));
  const Mr = M * DEG;
  const C =
    Math.sin(Mr) * (1.914602 - T * (0.004817 + 0.000014 * T)) +
    Math.sin(2 * Mr) * (0.019993 - 0.000101 * T) +
    Math.sin(3 * Mr) * 0.000289;
  const trueLong = L0 + C;
  const omega = 125.04 - 1934.136 * T;
  const eclLonDeg = norm360(trueLong - 0.00569 - 0.00478 * Math.sin(omega * DEG));
  const epsRad = obliquityRadians(T) + 0.00256 * Math.cos(omega * DEG) * DEG;

  const { raRad, decRad } = eclipticToEquatorial(eclLonDeg * DEG, 0, epsRad);
  const dir = raDecToGlobeVec(raRad, decRad, gmstRad);

  const e = 0.016708634 - T * (0.000042037 + 0.0000001267 * T);
  const nu = (M + C) * DEG;
  const distAu = (1.000001018 * (1 - e * e)) / (1 + e * Math.cos(nu));

  const out = {
    dir,
    raRad,
    decRad,
    raDeg: raRad * RAD,
    decDeg: decRad * RAD,
    eclLonDeg,
    distAu,
    distKm: distAu * AU_KM,
  };

  if (site && Number.isFinite(site.lat) && Number.isFinite(site.lon)) {
    const { elevationDeg, azimuthDeg } = globeDirToAltAz(dir, site.lat, site.lon);
    out.elevationDeg = elevationDeg;
    out.azimuthDeg = azimuthDeg;
    out.phase = sunPhaseFor(elevationDeg);
  }
  return out;
}

function moonPhaseName(elongLonDeg, illumination) {
  if (illumination < 0.025) return 'New Moon';
  if (illumination > 0.975) return 'Full Moon';
  if (elongLonDeg < 180) {
    if (elongLonDeg < 82) return 'Waxing Crescent';
    if (elongLonDeg <= 98) return 'First Quarter';
    return 'Waxing Gibbous';
  }
  if (elongLonDeg < 262) return 'Waning Gibbous';
  if (elongLonDeg <= 278) return 'Last Quarter';
  return 'Waning Crescent';
}

// Truncated Meeus Chapter 47 / ELP-2000 lunar ephemeris (~0.02 to 0.3 deg).
// If sunDir is omitted, solar direction is computed for utcDate automatically.
export function computeMoonEphemeris(utcDate, sunDir = null) {
  const jd = julianDate(utcDate);
  const T = (jd - J2000_JD) / 36525.0;
  const T2 = T * T;
  const T3 = T2 * T;
  const T4 = T3 * T;
  const gmstRad = gmstRadians(utcDate);

  // Fundamental lunar arguments (degrees)
  const Lp = norm360(218.3164477 + 481267.88123421 * T - 0.0015786 * T2 + T3 / 538841 - T4 / 65194000);
  const D = norm360(297.8501921 + 445267.1114034 * T - 0.0018819 * T2 + T3 / 545868 - T4 / 113065000);
  const M = norm360(357.5291092 + 35999.0502909 * T - 0.0001536 * T2 + T3 / 24490000);
  const Mp = norm360(134.9633964 + 477198.8675055 * T + 0.0087414 * T2 + T3 / 69699 - T4 / 14712000);
  const F = norm360(93.2720950 + 483202.0175233 * T - 0.0036539 * T2 - T3 / 3526000 + T4 / 863310000);
  const E = 1 - 0.002516 * T - 0.0000074 * T2;

  const Dr = D * DEG;
  const Mr = M * DEG;
  const Mpr = Mp * DEG;
  const Fr = F * DEG;

  // Periodic terms in ecliptic longitude (degrees, Meeus Table 47.A)
  const dLon =
    6.288774 * Math.sin(Mpr) +
    1.274027 * Math.sin(2 * Dr - Mpr) +
    0.658314 * Math.sin(2 * Dr) +
    0.213618 * Math.sin(2 * Mpr) -
    0.185116 * E * Math.sin(Mr) -
    0.114332 * Math.sin(2 * Fr) +
    0.058793 * Math.sin(2 * Dr - 2 * Mpr) +
    0.057066 * E * Math.sin(2 * Dr - Mr - Mpr) +
    0.053322 * Math.sin(2 * Dr + Mpr) +
    0.045758 * E * Math.sin(2 * Dr - Mr) -
    0.040923 * E * Math.sin(Mr - Mpr) -
    0.034720 * Math.sin(Dr) -
    0.030383 * E * Math.sin(Mr + Mpr) +
    0.015327 * Math.sin(2 * Dr - 2 * Fr) -
    0.012528 * Math.sin(Mpr + 2 * Fr) +
    0.010980 * Math.sin(Mpr - 2 * Fr) +
    0.010675 * Math.sin(4 * Dr - Mpr) +
    0.010034 * Math.sin(3 * Mpr);

  // Periodic terms in ecliptic latitude (degrees, Meeus Table 47.B)
  const eclLatDeg =
    5.128122 * Math.sin(Fr) +
    0.280602 * Math.sin(Mpr + Fr) +
    0.277693 * Math.sin(Mpr - Fr) +
    0.173237 * Math.sin(2 * Dr - Fr) +
    0.055413 * Math.sin(2 * Dr - Mpr + Fr) +
    0.046271 * Math.sin(2 * Dr - Mpr - Fr) +
    0.032573 * Math.sin(2 * Dr + Fr) +
    0.017198 * Math.sin(2 * Mpr + Fr) +
    0.009266 * Math.sin(2 * Dr + Mpr - Fr) +
    0.008822 * Math.sin(2 * Mpr - Fr) +
    0.008216 * E * Math.sin(2 * Dr - Mr - Fr) +
    0.004324 * Math.sin(2 * Dr - 2 * Mpr - Fr);

  // Earth-Moon distance (km)
  const distKm =
    385000.56 -
    20905.355 * Math.cos(Mpr) -
    3699.111 * Math.cos(2 * Dr - Mpr) -
    2955.968 * Math.cos(2 * Dr) -
    569.925 * Math.cos(2 * Mpr);

  const eclLonDeg = norm360(Lp + dLon);
  const epsRad = obliquityRadians(T);
  const { raRad, decRad } = eclipticToEquatorial(eclLonDeg * DEG, eclLatDeg * DEG, epsRad);
  const dir = raDecToGlobeVec(raRad, decRad, gmstRad);

  const sun = computeSunEphemeris(utcDate);
  const sDir = sunDir && Number.isFinite(sunDir.x) ? sunDir : sun.dir;
  const sLen = Math.hypot(sDir.x, sDir.y, sDir.z) || 1;
  const cosPsi = clamp((dir.x * sDir.x + dir.y * sDir.y + dir.z * sDir.z) / sLen, -1, 1);
  const psiRad = Math.acos(cosPsi);

  // Phase angle i (Earth-Moon-Sun angle: 0 at Full Moon, PI at New Moon)
  const phaseAngleRad = Math.atan2(sun.distKm * Math.sin(psiRad), distKm - sun.distKm * cosPsi);
  const illumination = clamp(0.5 * (1 + Math.cos(phaseAngleRad)), 0, 1);
  const elongLonDeg = norm360(eclLonDeg - sun.eclLonDeg);
  const waxing = elongLonDeg < 180;

  return {
    dir,
    raRad,
    decRad,
    raDeg: raRad * RAD,
    decDeg: decRad * RAD,
    eclLonDeg,
    eclLatDeg,
    distKm,
    elongationDeg: psiRad * RAD,
    phaseAngleDeg: phaseAngleRad * RAD,
    illumination,
    waxing,
    phaseName: moonPhaseName(elongLonDeg, illumination),
  };
}

// JPL Standish (1992) Table 1 Keplerian orbital elements (1800 to 2050 AD, J2000).
// Units: a (AU), e (unitless), I/L/wBar/O (deg), rates per Julian century.
const PLANET_ELEMENTS = {
  earth: {
    a: 1.00000261, aDot: 0.00000562,
    e: 0.01671123, eDot: -0.00004392,
    I: -0.00001531, IDot: -0.01294668,
    L: 100.46457166, LDot: 35999.37244981,
    wBar: 102.93768193, wBarDot: 0.32327364,
    O: 0.0, ODot: 0.0,
  },
  mercury: {
    name: 'Mercury',
    a: 0.38709927, aDot: 0.00000037,
    e: 0.20563593, eDot: 0.00001906,
    I: 7.00497902, IDot: -0.00594749,
    L: 252.25032350, LDot: 149472.67411175,
    wBar: 77.45779628, wBarDot: 0.16047689,
    O: 48.33076593, ODot: -0.12534081,
    colorHex: '#c8c2b8',
    colorRgb: [0.784, 0.761, 0.722],
  },
  venus: {
    name: 'Venus',
    a: 0.72333566, aDot: 0.00000390,
    e: 0.00677672, eDot: -0.00004107,
    I: 3.39467605, IDot: -0.00078890,
    L: 181.97909950, LDot: 58517.81538729,
    wBar: 131.60246718, wBarDot: 0.00268329,
    O: 76.67984255, ODot: -0.27769418,
    colorHex: '#fff4d6',
    colorRgb: [1.0, 0.957, 0.839],
  },
  mars: {
    name: 'Mars',
    a: 1.52371034, aDot: 0.00001847,
    e: 0.09339410, eDot: 0.00007882,
    I: 1.84969142, IDot: -0.00813131,
    L: -4.55343205, LDot: 19140.30268499,
    wBar: -23.94362959, wBarDot: 0.44441088,
    O: 49.55953891, ODot: -0.29257343,
    colorHex: '#e87a4a',
    colorRgb: [0.910, 0.478, 0.290],
  },
  jupiter: {
    name: 'Jupiter',
    a: 5.20288700, aDot: -0.00011607,
    e: 0.04838624, eDot: -0.00013253,
    I: 1.30439695, IDot: -0.00183714,
    L: 34.39644051, LDot: 3034.74612775,
    wBar: 14.72847983, wBarDot: 0.21252668,
    O: 100.47390909, ODot: 0.20469106,
    colorHex: '#f0d9b5',
    colorRgb: [0.941, 0.851, 0.710],
  },
  saturn: {
    name: 'Saturn',
    a: 9.53667594, aDot: -0.00125060,
    e: 0.05386179, eDot: -0.00050991,
    I: 2.48599187, IDot: 0.00193609,
    L: 49.95424423, LDot: 1222.49362201,
    wBar: 92.59887831, wBarDot: -0.41897216,
    O: 113.66242448, ODot: -0.28867794,
    colorHex: '#e6cfa0',
    colorRgb: [0.902, 0.812, 0.627],
  },
  uranus: {
    name: 'Uranus',
    a: 19.18916464, aDot: -0.00196176,
    e: 0.04725744, eDot: -0.00004397,
    I: 0.77263783, IDot: -0.00242939,
    L: 313.23810451, LDot: 428.48202785,
    wBar: 170.95427630, wBarDot: 0.40805281,
    O: 74.01692503, ODot: 0.04240589,
    colorHex: '#bfe6ea',
    colorRgb: [0.749, 0.902, 0.918],
  },
  neptune: {
    name: 'Neptune',
    a: 30.06992276, aDot: 0.00026291,
    e: 0.00859048, eDot: 0.00005105,
    I: 1.77004347, IDot: 0.00035372,
    L: -55.12002969, LDot: 218.45945325,
    wBar: 44.96476227, wBarDot: -0.32241464,
    O: 131.78422574, ODot: -0.00508664,
    colorHex: '#5b7fdb',
    colorRgb: [0.357, 0.498, 0.859],
  },
};

function heliocentricEcliptic(el, T) {
  const a = el.a + el.aDot * T;
  const e = el.e + el.eDot * T;
  const I = (el.I + el.IDot * T) * DEG;
  const L = el.L + el.LDot * T;
  const wBar = el.wBar + el.wBarDot * T;
  const O = (el.O + el.ODot * T) * DEG;
  const w = (wBar - (el.O + el.ODot * T)) * DEG;
  const M = norm180(L - wBar) * DEG;

  // Solve Kepler's equation E - e*sin(E) = M via Newton-Raphson
  let E = M + e * Math.sin(M);
  for (let k = 0; k < 10; k++) {
    const dE = (E - e * Math.sin(E) - M) / (1 - e * Math.cos(E));
    E -= dE;
    if (Math.abs(dE) < 1e-11) break;
  }

  const xP = a * (Math.cos(E) - e);
  const yP = a * Math.sqrt(1 - e * e) * Math.sin(E);

  const cosW = Math.cos(w), sinW = Math.sin(w);
  const cosO = Math.cos(O), sinO = Math.sin(O);
  const cosI = Math.cos(I), sinI = Math.sin(I);

  const x = (cosW * cosO - sinW * sinO * cosI) * xP + (-sinW * cosO - cosW * sinO * cosI) * yP;
  const y = (cosW * sinO + sinW * cosO * cosI) * xP + (-sinW * sinO + cosW * cosO * cosI) * yP;
  const z = sinW * sinI * xP + cosW * sinI * yP;
  return { x, y, z, r: Math.hypot(x, y, z) };
}

// Apparent visual magnitude using Meeus Chapter 41 phase-angle polynomials.
function planetMagnitude(id, r, delta, alphaDeg) {
  const base = 5 * Math.log10(r * delta);
  const a = alphaDeg;
  const a2 = a * a;
  const a3 = a2 * a;
  switch (id) {
    case 'mercury':
      return -0.42 + base + 0.0380 * a - 0.000273 * a2 + 0.000002 * a3;
    case 'venus':
      return -4.40 + base + 0.0009 * a + 0.000239 * a2 - 0.00000065 * a3;
    case 'mars':
      return -1.52 + base + 0.016 * a;
    case 'jupiter':
      return -9.40 + base + 0.005 * a;
    case 'saturn':
      // Approximate globe + average ring contribution (~0.4 mag brighter than globe alone)
      return -8.88 + base + 0.044 * a;
    case 'uranus':
      return -7.19 + base;
    case 'neptune':
      return -6.87 + base;
    default:
      return base;
  }
}

// Compute geocentric positions, magnitudes, and globe.js unit direction vectors
// for Mercury, Venus, Mars, Jupiter, Saturn, Uranus, and Neptune.
export function computePlanetsEphemeris(utcDate) {
  const jd = julianDate(utcDate);
  const T = (jd - J2000_JD) / 36525.0;
  const gmstRad = gmstRadians(utcDate);
  // J2000 obliquity matches the J2000 Keplerian frame and stars_bsc2000.json
  const epsRad = 23.439291111 * DEG;

  const earth = heliocentricEcliptic(PLANET_ELEMENTS.earth, T);
  const sunEclX = -earth.x;
  const sunEclY = -earth.y;
  const sunEclZ = -earth.z;
  const sunDist = earth.r;

  const ids = ['mercury', 'venus', 'mars', 'jupiter', 'saturn', 'uranus', 'neptune'];
  return ids.map((id) => {
    const el = PLANET_ELEMENTS[id];
    const p = heliocentricEcliptic(el, T);
    const dx = p.x - earth.x;
    const dy = p.y - earth.y;
    const dz = p.z - earth.z;
    const delta = Math.hypot(dx, dy, dz);

    const eclLonRad = norm2Pi(Math.atan2(dy, dx));
    const eclLatRad = Math.asin(clamp(dz / delta, -1, 1));
    const { raRad, decRad } = eclipticToEquatorial(eclLonRad, eclLatRad, epsRad);
    const dir = raDecToGlobeVec(raRad, decRad, gmstRad);

    // Sun-Earth-Planet elongation angle (deg)
    const cosElong = clamp((dx * sunEclX + dy * sunEclY + dz * sunEclZ) / (delta * sunDist), -1, 1);
    const elongationDeg = Math.acos(cosElong) * RAD;

    // Sun-Planet-Earth phase angle (deg)
    const cosPhase = clamp((p.r * p.r + delta * delta - sunDist * sunDist) / (2 * p.r * delta), -1, 1);
    const phaseAngleDeg = Math.acos(cosPhase) * RAD;

    const mag = planetMagnitude(id, p.r, delta, phaseAngleDeg);

    return {
      id,
      name: el.name,
      dir,
      nakedEye: id !== 'uranus' && id !== 'neptune',
      raRad,
      decRad,
      raDeg: raRad * RAD,
      decDeg: decRad * RAD,
      eclLonDeg: eclLonRad * RAD,
      eclLatDeg: eclLatRad * RAD,
      distAu: delta,
      helioDistAu: p.r,
      elongationDeg,
      phaseAngleDeg,
      mag,
      colorHex: el.colorHex,
      colorRgb: el.colorRgb.slice(),
    };
  });
}

function resolveFlightIdentity(flight) {
  if (typeof flight === 'string') {
    const siteKey = FLIGHT_SITE_MAP[flight] || 'starbase';
    return {
      flightId: flight,
      launchUtc: VERIFIED_LAUNCH_UTC[flight] || null,
      site: LAUNCH_SITES[siteKey],
      verified: Boolean(VERIFIED_LAUNCH_UTC[flight]),
    };
  }
  const f = flight || {};
  const meta = f.meta || f;
  const flightId = f.flightId || meta.flightId || meta.name || f.name || null;

  let site = null;
  const rawSite = meta.site || f.site;
  if (rawSite && Number.isFinite(rawSite.lat) && Number.isFinite(rawSite.lon)) {
    site = { name: rawSite.name || 'Site', lat: +rawSite.lat, lon: +rawSite.lon };
  } else if (typeof rawSite === 'string' && LAUNCH_SITES[rawSite]) {
    site = LAUNCH_SITES[rawSite];
  } else if (flightId && FLIGHT_SITE_MAP[flightId]) {
    site = LAUNCH_SITES[FLIGHT_SITE_MAP[flightId]];
  } else {
    site = LAUNCH_SITES.starbase;
  }

  const explicitUtc =
    f.launch_utc ||
    f.launchUtc ||
    meta.launch_utc ||
    meta.launchUtc ||
    meta.launch_utc_iso ||
    null;

  if (typeof explicitUtc === 'string' && /\d{4}-\d{2}-\d{2}T\d{2}:\d{2}/.test(explicitUtc)) {
    return { flightId, launchUtc: explicitUtc, site, verified: true };
  }
  if (flightId && VERIFIED_LAUNCH_UTC[flightId]) {
    return { flightId, launchUtc: VERIFIED_LAUNCH_UTC[flightId], site, verified: true };
  }
  return { flightId, launchUtc: null, site, verified: false };
}

// Daylight fallback for flights that carry no valid UTC launch timestamp (BH-98). The sun is
// computed for 14:00 local mean solar time at the launch site, on the flight calendar date when a
// title or date field gives one, else on the 2026 March equinox. The result is flagged
// verified:false, so the audit can tell it from a real UTC sun.
const MONTHS3 = { jan: 0, feb: 1, mar: 2, apr: 3, may: 4, jun: 5, jul: 6, aug: 7, sep: 8, oct: 9, nov: 10, dec: 11 };
function fallbackDateParts(flight) {
  const f = flight || {};
  const meta = f.meta || f;
  for (const v of [f.date, meta.date, f.isoDate, meta.isoDate]) {
    const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(v || ''));
    if (m) return [+m[1], +m[2] - 1, +m[3]];
  }
  const t = /\(([A-Za-z]{3})[a-z]*\.?\s+(\d{1,2})\s+(\d{4})/.exec(String(meta.title || f.title || ''));
  if (t && MONTHS3[t[1].toLowerCase()] !== undefined) return [+t[3], MONTHS3[t[1].toLowerCase()], +t[2]];
  return [2026, 2, 20];
}
function fallbackLaunchDate(flight, site) {
  const [y, mo, d] = fallbackDateParts(flight);
  const lon = site && Number.isFinite(site.lon) ? site.lon : -97.155;
  const utcHour = 14 - lon / 15;
  return new Date(Date.UTC(y, mo, d, 0, 0, 0) + utcHour * 3600000);
}

// Compute full astronomical sky state (Sun, GMST starfield rotation, Moon,
// and 5 naked-eye planets) for any flight at launch_utc + metSec.
export function computeSkyForFlight(flight, metSec = 0) {
  const { flightId, launchUtc, site, verified } = resolveFlightIdentity(flight);
  const baseDate = launchUtc ? toUtcDate(launchUtc) : fallbackLaunchDate(flight, site);
  const met = Number.isFinite(metSec) ? metSec : 0;
  const utcDate = new Date(baseDate.getTime() + met * 1000);

  const jd = julianDate(utcDate);
  const gmstRad = gmstRadians(utcDate);
  const sun = computeSunEphemeris(utcDate, site);
  const moon = computeMoonEphemeris(utcDate, sun.dir);
  const planets = computePlanetsEphemeris(utcDate);

  return {
    flightId,
    launchUtc: baseDate.toISOString(),
    metSec: met,
    utcIso: utcDate.toISOString(),
    verified,
    site,
    jd,
    gmstRad,
    gmstDeg: gmstRad * RAD,
    starfieldRotationY: starfieldRotationY(gmstRad),
    sun,
    moon,
    planets,
  };
}

export default computeSkyForFlight;

// J2000 galactic frame (IAU 1958 system expressed in J2000 equatorial coordinates):
// North Galactic Pole RA 192.85948 deg, Dec +27.12825 deg; Galactic Center RA 266.405 deg, Dec -28.936 deg.
const NGP_RA = 192.85948 * DEG;
const NGP_DEC = 27.12825 * DEG;

function equatorialUnit(raRad, decRad) {
  const cd = Math.cos(decRad);
  return [cd * Math.cos(raRad), cd * Math.sin(raRad), Math.sin(decRad)];
}

const GAL_Z = equatorialUnit(NGP_RA, NGP_DEC);
const GAL_X = equatorialUnit(266.405 * DEG, -28.936 * DEG);
const GAL_Y = [
  GAL_Z[1] * GAL_X[2] - GAL_Z[2] * GAL_X[1],
  GAL_Z[2] * GAL_X[0] - GAL_Z[0] * GAL_X[2],
  GAL_Z[0] * GAL_X[1] - GAL_Z[1] * GAL_X[0],
];

// Convert J2000 RA/Dec (radians) to galactic longitude l and latitude b (degrees).
export function raDecToGalactic(raRad, decRad) {
  const v = equatorialUnit(raRad, decRad);
  const x = v[0] * GAL_X[0] + v[1] * GAL_X[1] + v[2] * GAL_X[2];
  const y = v[0] * GAL_Y[0] + v[1] * GAL_Y[1] + v[2] * GAL_Y[2];
  const z = v[0] * GAL_Z[0] + v[1] * GAL_Z[1] + v[2] * GAL_Z[2];
  return { lDeg: norm360(Math.atan2(y, x) * RAD), bDeg: Math.asin(clamp(z, -1, 1)) * RAD };
}

// Convert galactic l/b (degrees) to J2000 RA/Dec (radians).
export function galacticToRaDec(lDeg, bDeg) {
  const l = lDeg * DEG, b = bDeg * DEG;
  const cl = Math.cos(b), c = Math.cos(l) * cl, sn = Math.sin(l) * cl, z = Math.sin(b);
  const x = GAL_X[0] * c + GAL_Y[0] * sn + GAL_Z[0] * z;
  const y = GAL_X[1] * c + GAL_Y[1] * sn + GAL_Z[1] * z;
  const zz = GAL_X[2] * c + GAL_Y[2] * sn + GAL_Z[2] * z;
  return { raRad: norm2Pi(Math.atan2(y, x)), decRad: Math.asin(clamp(zz, -1, 1)) };
}

// Bright navigation stars (J2000 RA/Dec in degrees, V magnitude) for optional sky labels.
export const NAV_STARS = [
  { name: 'Sirius', raDeg: 101.287, decDeg: -16.716, mag: -1.46 },
  { name: 'Canopus', raDeg: 95.988, decDeg: -52.696, mag: -0.74 },
  { name: 'Arcturus', raDeg: 213.915, decDeg: 19.182, mag: -0.05 },
  { name: 'Vega', raDeg: 279.235, decDeg: 38.784, mag: 0.03 },
  { name: 'Capella', raDeg: 79.172, decDeg: 45.998, mag: 0.08 },
  { name: 'Rigel', raDeg: 78.634, decDeg: -8.202, mag: 0.13 },
  { name: 'Procyon', raDeg: 114.825, decDeg: 5.225, mag: 0.34 },
  { name: 'Betelgeuse', raDeg: 88.793, decDeg: 7.407, mag: 0.42 },
  { name: 'Altair', raDeg: 297.696, decDeg: 8.868, mag: 0.76 },
  { name: 'Polaris', raDeg: 37.955, decDeg: 89.264, mag: 1.98 },
];
