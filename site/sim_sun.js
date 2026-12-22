// sim_sun.js
// Real astronomical solar position for Flight Replay v6 photoreal lighting.
// Zero dependency ES module.
//
// Coordinate convention matches globe.js llToVec(lat, lon):
//   x = cos(lat) * cos(lon)
//   y = sin(lat)
//   z = -cos(lat) * sin(lon)
// with latitude and longitude in degrees, lon positive east.
// sunDir3D is the unit vector pointing from the Earth centre toward the Sun,
// expressed in that same frame, so it can be assigned straight to uSun.value.
//
// Solar position uses the NOAA / Meeus low precision algorithm (about 0.01 deg),
// which is far more accurate than needed for lighting.

const DEG = Math.PI / 180;
const RAD = 180 / Math.PI;

// Catalog launch sites used when a flight record has no coordinates.
export const LAUNCH_SITES = {
  starbase: { name: 'Starbase Pad, Texas', lat: 25.996, lon: -97.155 },
  canaveral: { name: 'SLC-40, Cape Canaveral', lat: 28.5619, lon: -80.5772 },
  vandenberg: { name: 'SLC-4E, Vandenberg', lat: 34.632, lon: -120.611 },
};

// Launch dates parsed from the flight titles in data/*.json (read only inspection).
// None of the 9 flight JSON files carries a launch UTC time field, so unless a
// verified UTC time is supplied by the caller, the sun is computed for a
// mid-afternoon local solar time (14:00 local mean solar time) and flagged
// isFallback = true.
export const FLIGHT_LAUNCH_DATES = {
  ss13: { date: '2026-07-24', site: 'starbase' },
  ss14: { date: '2026-09-28', site: 'starbase' },
  ss16: { date: '2026-12-21', site: 'starbase' },
  ss15: { date: '2026-11-13', site: 'starbase' },
  f9a: { date: '2026-11-11', site: 'vandenberg' },
  f9b: { date: '2026-10-30', site: 'vandenberg' },
  nrol: { date: '2026-11-22', site: 'vandenberg' },
  ng25: { date: '2026-11-29', site: 'canaveral' },
  u432: { date: '2026-11-06', site: 'vandenberg' },
  old23: { date: '2023-09-01', site: 'canaveral' },
};

// Verified launch UTC times. Left empty on purpose: the flight data files only
// contain dates (in titles), and no UTC time was independently verified.
// Add entries as { ss15: '2026-11-13T..:..:..Z' } only after verification.
export const VERIFIED_LAUNCH_UTC = {};

const FALLBACK_LOCAL_SOLAR_HOUR = 14.0;

function julianDay(date) {
  return date.getTime() / 86400000 + 2440587.5;
}

function norm360(x) {
  x = x % 360;
  return x < 0 ? x + 360 : x;
}

// Returns declination (deg), equation of time (minutes), and subsolar quantities.
export function solarParameters(date) {
  const jd = julianDay(date);
  const T = (jd - 2451545.0) / 36525.0;
  const L0 = norm360(280.46646 + T * (36000.76983 + T * 0.0003032));
  const M = 357.52911 + T * (35999.05029 - 0.0001537 * T);
  const e = 0.016708634 - T * (0.000042037 + 0.0000001267 * T);
  const Mr = M * DEG;
  const C = Math.sin(Mr) * (1.914602 - T * (0.004817 + 0.000014 * T))
    + Math.sin(2 * Mr) * (0.019993 - 0.000101 * T)
    + Math.sin(3 * Mr) * 0.000289;
  const trueLong = L0 + C;
  const omega = 125.04 - 1934.136 * T;
  const lambda = trueLong - 0.00569 - 0.00478 * Math.sin(omega * DEG);
  const eps0 = 23 + (26 + (21.448 - T * (46.815 + T * (0.00059 - T * 0.001813))) / 60) / 60;
  const eps = eps0 + 0.00256 * Math.cos(omega * DEG);
  const decl = Math.asin(Math.sin(eps * DEG) * Math.sin(lambda * DEG)) * RAD;
  const y = Math.tan((eps / 2) * DEG) ** 2;
  const L0r = L0 * DEG;
  const eqTime = 4 * RAD * (
    y * Math.sin(2 * L0r)
    - 2 * e * Math.sin(Mr)
    + 4 * e * y * Math.sin(Mr) * Math.cos(2 * L0r)
    - 0.5 * y * y * Math.sin(4 * L0r)
    - 1.25 * e * e * Math.sin(2 * Mr)
  );
  return { declinationDeg: decl, equationOfTimeMin: eqTime, jd };
}

// Sun elevation and azimuth (azimuth clockwise from north) at a lat/lon and UTC date.
export function solarPosition(date, lat, lon) {
  const { declinationDeg, equationOfTimeMin } = solarParameters(date);
  const utcMinutes = date.getUTCHours() * 60 + date.getUTCMinutes() + date.getUTCSeconds() / 60 + date.getUTCMilliseconds() / 60000;
  // true solar time in minutes
  let tst = utcMinutes + equationOfTimeMin + 4 * lon;
  tst = ((tst % 1440) + 1440) % 1440;
  let ha = tst / 4 - 180; // hour angle, deg
  if (ha < -180) ha += 360;
  const latR = lat * DEG, decR = declinationDeg * DEG, haR = ha * DEG;
  const cosZen = Math.sin(latR) * Math.sin(decR) + Math.cos(latR) * Math.cos(decR) * Math.cos(haR);
  const zen = Math.acos(Math.min(1, Math.max(-1, cosZen)));
  const elevationDeg = 90 - zen * RAD;
  let az;
  const denom = Math.cos(latR) * Math.sin(zen);
  if (Math.abs(denom) < 1e-9) {
    az = ha > 0 ? 180 : 0;
  } else {
    let c = (Math.sin(latR) * Math.cos(zen) - Math.sin(decR)) / denom;
    c = Math.min(1, Math.max(-1, c));
    const a = Math.acos(c) * RAD;
    az = ha > 0 ? norm360(a + 180) : norm360(540 - a);
  }
  return { elevationDeg, azimuthDeg: az, declinationDeg, hourAngleDeg: ha };
}

// Local ENU sun direction converted to globe frame.
export function sunDirectionGlobe(lat, lon, elevationDeg, azimuthDeg) {
  const la = lat * DEG, lo = lon * DEG, el = elevationDeg * DEG, az = azimuthDeg * DEG;
  const up = [Math.cos(la) * Math.cos(lo), Math.sin(la), -Math.cos(la) * Math.sin(lo)];
  const east = [-Math.sin(lo), 0, -Math.cos(lo)];
  const north = [-Math.sin(la) * Math.cos(lo), Math.cos(la), Math.sin(la) * Math.sin(lo)];
  const ce = Math.cos(el), se = Math.sin(el);
  const h = Math.sin(az) * ce, n = Math.cos(az) * ce;
  const v = [0, 1, 2].map((i) => up[i] * se + east[i] * h + north[i] * n);
  const len = Math.hypot(v[0], v[1], v[2]) || 1;
  return { x: v[0] / len, y: v[1] / len, z: v[2] / len };
}

function phaseFor(elevationDeg) {
  if (elevationDeg > 0) return 'day';
  if (elevationDeg > -6) return 'twilight';
  return 'night';
}

function parseDateOnly(s) {
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(s || ''));
  if (!m) return null;
  return { y: +m[1], mo: +m[2], d: +m[3] };
}

function dateFromTitle(title) {
  const months = { jan: 1, feb: 2, mar: 3, apr: 4, may: 5, jun: 6, jul: 7, aug: 8, sep: 9, oct: 10, nov: 11, dec: 12 };
  const m = /\(([A-Za-z]{3})[a-z]*\.?\s+(\d{1,2})\s+(\d{4})/.exec(String(title || ''));
  if (!m) return null;
  const mo = months[m[1].toLowerCase()];
  if (!mo) return null;
  const p = (n) => String(n).padStart(2, '0');
  return m[3] + '-' + p(mo) + '-' + p(+m[2]);
}

export function resolveSite(flight, opts = {}) {
  const f = flight || {};
  const meta = f.meta || f;
  const site = meta.site || f.site || opts.site;
  if (site && isFinite(site.lat) && isFinite(site.lon)) return { lat: +site.lat, lon: +site.lon };
  if (isFinite(opts.lat) && isFinite(opts.lon)) return { lat: +opts.lat, lon: +opts.lon };
  const name = meta.name || f.name || opts.name;
  if (name && FLIGHT_LAUNCH_DATES[name]) return LAUNCH_SITES[FLIGHT_LAUNCH_DATES[name].site];
  return LAUNCH_SITES.starbase;
}

// Resolve a UTC Date from a flight record. Returns { date, isFallback, source }.
export function resolveLaunchTime(flight, opts = {}) {
  const f = flight || {};
  const meta = f.meta || f;
  const name = meta.name || f.name || opts.name;
  const candidates = [
    ['isoDate', f.isoDate], ['launch_utc', f.launch_utc], ['launchUtc', f.launchUtc],
    ['meta.launch_utc', meta.launch_utc], ['meta.launch_utc_iso', meta.launch_utc_iso],
    ['meta.isoDate', meta.isoDate],
    ['lookup', name && VERIFIED_LAUNCH_UTC[name]],
    ['opts.launchUtc', opts.launchUtc],
  ];
  for (const [src, val] of candidates) {
    if (typeof val === 'string' && /\d{4}-\d{2}-\d{2}T\d{2}:\d{2}/.test(val)) {
      const d = new Date(/Z|[+-]\d{2}:?\d{2}$/.test(val) ? val : val + 'Z');
      if (!isNaN(d.getTime())) return { date: d, isFallback: false, source: src };
    }
  }
  let dateStr = null;
  for (const val of [f.date, meta.date, f.isoDate, meta.isoDate, opts.date]) {
    const p = parseDateOnly(val);
    if (p) { dateStr = String(val).slice(0, 10); break; }
  }
  if (!dateStr && name && FLIGHT_LAUNCH_DATES[name]) dateStr = FLIGHT_LAUNCH_DATES[name].date;
  if (!dateStr) dateStr = dateFromTitle(meta.title || f.title);
  if (!dateStr && typeof f.isoDate === 'string') dateStr = null;
  if (!dateStr) return null;
  const p = parseDateOnly(dateStr);
  const lon = resolveSite(flight, opts).lon;
  // 14:00 local mean solar time: UTC hour = 14 - lon / 15
  const utcHour = FALLBACK_LOCAL_SOLAR_HOUR - lon / 15;
  const base = Date.UTC(p.y, p.mo - 1, p.d, 0, 0, 0);
  return { date: new Date(base + utcHour * 3600000), isFallback: true, source: 'fallback mid-afternoon local solar time' };
}

// Main entry. Accepts a flight JSON object (with meta), or a plain object.
// opts may carry name, date, launchUtc, lat, lon.
export function computeSunForFlight(flight, opts = {}) {
  const site = resolveSite(flight, opts);
  const t = resolveLaunchTime(flight, opts);
  if (!t) {
    // No date at all: use an equinox mid-afternoon fallback at the site.
    const d = new Date(Date.UTC(2026, 2, 20) + (FALLBACK_LOCAL_SOLAR_HOUR - site.lon / 15) * 3600000);
    const sp = solarPosition(d, site.lat, site.lon);
    return {
      sunDir3D: sunDirectionGlobe(site.lat, site.lon, sp.elevationDeg, sp.azimuthDeg),
      elevationDeg: sp.elevationDeg, azimuthDeg: sp.azimuthDeg, phase: phaseFor(sp.elevationDeg),
      isFallback: true, launchUtcUsed: d.toISOString(), site, source: 'fallback no date, equinox mid-afternoon',
    };
  }
  const sp = solarPosition(t.date, site.lat, site.lon);
  return {
    sunDir3D: sunDirectionGlobe(site.lat, site.lon, sp.elevationDeg, sp.azimuthDeg),
    elevationDeg: sp.elevationDeg,
    azimuthDeg: sp.azimuthDeg,
    phase: phaseFor(sp.elevationDeg),
    isFallback: t.isFallback,
    launchUtcUsed: t.date.toISOString(),
    site,
    source: t.source,
  };
}

// Convenience for a known UTC instant.
export function computeSunAt(isoUtc, lat, lon) {
  const d = new Date(isoUtc);
  const sp = solarPosition(d, lat, lon);
  return {
    sunDir3D: sunDirectionGlobe(lat, lon, sp.elevationDeg, sp.azimuthDeg),
    elevationDeg: sp.elevationDeg, azimuthDeg: sp.azimuthDeg, phase: phaseFor(sp.elevationDeg), isFallback: false,
  };
}

export default computeSunForFlight;
