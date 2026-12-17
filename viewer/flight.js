// flightreplay viewer - the flight model: vehicles with gated sampling, the event list, the end card
// summary and the scales (pure module: no DOM, no fetch). Round 26 (critic 3 M1): this was in app.js,
// untested; tests/test_c3_fixes.py now builds it from every viewer/data file and runs the HUD on it.

import { isNum, clamp, niceCeil } from './hud.js';
import { endSummary, isEvidence, interpAt, evidenceMax } from './readout.js';
import { buildEvents } from './events.js';

const FIRST = new Set(['stage1', 'booster']);
const UPPER = new Set(['stage2', 'ship']);
export const DISPLAY = { stage1: 'Booster', stage2: 'Second stage', booster: 'Super Heavy', ship: 'Starship' };
const COLORS = {
  falcon: { first: '#ff9838', upper: '#38bdff' },
  starship: { first: '#ffb03a', upper: '#d4f2ff' },
};


export function makeVehicle(id, d, role, color) {
  const t = d.t, n = t.length, t0 = t[0], t1 = t[n - 1];
  const uniform = Math.abs((t1 - t0) - (n - 1)) < 1e-6;
  const v = { id, role, color, label: DISPLAY[id] || id, d, t, n, t0, t1, showFrom: t0 };

  // Fractional sample index for mission time tt, or -1 when outside the data.
  v.fidx = (tt) => {
    if (tt < t0) return (t0 <= 1 && tt >= t0 - 120) ? 0 : -1;
    if (tt > t1) return -1;
    if (uniform) return tt - t0;
    let lo = 0, hi = n - 1;
    while (hi - lo > 1) { const m = (lo + hi) >> 1; if (t[m] <= tt) lo = m; else hi = m; }
    const span = t[hi] - t[lo];
    return lo + (span > 0 ? (tt - t[lo]) / span : 0);
  };
  // Linear interpolation between 1 s samples; null is held, never bridged.
  // round 21 (R20 F1): a sample that is not evidence (frozen, offset, recovering, dropped) is null
  v.ok = (key, i) => i >= 0 && i < n && isEvidence(d, key, i);
  v.sample = (key, tt) => interpAt(d, key, v.fidx(tt));
  v.status = (key, tt) => {
    const a = d[key];
    if (!Array.isArray(a)) return null;
    const f = v.fidx(tt);
    if (f < 0) return null;
    const s = a[Math.min(n - 1, Math.floor(f))];
    return s == null ? null : s;
  };

  v.firstT = t1; v.maxSpeed = 0; v.maxAlt = 0; v.maxAltT = t0; v.maxAltModel = false; v.maxQ = 0;
  const sp = d.speed_kmh || [], al = d.alt_km || [], st = d.alt_status || [];
  for (let i = 0; i < n; i++) {
    if (isNum(sp[i]) || isNum(al[i])) { v.firstT = t[i]; break; }
  }
  // round 21 (R20 F1): maxima from evidence samples only (a frozen speed is not a peak)
  const ms = evidenceMax(d, 'speed_kmh'), ma = evidenceMax(d, 'alt_km'), mq = evidenceMax(d, 'q_kpa');
  v.maxSpeed = ms.value;
  if (ma.index >= 0) { v.maxAlt = ma.value; v.maxAltT = t[ma.index]; v.maxAltModel = st[ma.index] === 'model'; }
  v.maxQ = mq.value;
  return v;
}

export function buildFlight(raw, entry) {
  if (!raw || typeof raw !== 'object' || !raw.vehicles || typeof raw.vehicles !== 'object') {
    throw new Error('Unexpected data format (no vehicles).');
  }
  const meta = raw.meta || {};
  const family = (meta.family || entry.family) === 'starship' ? 'starship' : 'falcon';
  const pal = COLORS[family];
  const vehicles = [];
  Object.keys(raw.vehicles).forEach((id, k) => {
    const d = raw.vehicles[id];
    if (!d || !Array.isArray(d.t) || d.t.length < 2 || !isNum(d.t[0])) return;
    const role = FIRST.has(id) ? 'first' : UPPER.has(id) ? 'upper' : (k === 0 ? 'first' : 'upper');
    vehicles.push(makeVehicle(id, d, role, pal[role]));
  });
  if (!vehicles.length) throw new Error('Flight has no vehicle telemetry.');
  vehicles.sort((a, b) => (a.role === 'first' ? 0 : 1) - (b.role === 'first' ? 0 : 1));

  const byId = {};
  for (const v of vehicles) byId[v.id] = v;
  const first = vehicles.find((v) => v.role === 'first') || null;
  const upper = vehicles.find((v) => v.role === 'upper') || null;
  const tMin = Math.min(...vehicles.map((v) => v.t0));
  const tEnd = Math.max(...vehicles.map((v) => v.t1));
  const tStart = Math.min(-5, tMin);

  // round 25 (critic 2 M2): the event list comes from events.js (tested); here it only gets its vehicle
  const events = buildEvents(raw, family, tStart, tEnd);
  for (const ev of events) {
    ev.veh = byId[ev.vid] || null;
    ev.color = ev.veh ? ev.veh.color : '#a9bbd6';
  }
  const find = (k) => events.find((e) => e.key === k) || null;

  const sep = find('stage_sep') || find('meco');
  const stagingT = sep ? sep.t : Infinity;
  if (first && upper && isFinite(stagingT) && first.t0 <= stagingT) {
    upper.showFrom = clamp(stagingT, upper.t0, upper.t1);
  }

  let peakAltV = vehicles[0], peakSpV = vehicles[0];
  for (const v of vehicles) {
    if (v.maxAlt > peakAltV.maxAlt) peakAltV = v;
    if (v.maxSpeed > peakSpV.maxSpeed) peakSpV = v;
  }
  const site = meta.site && isNum(meta.site.lat) && isNum(meta.site.lon)
    ? { name: String(meta.site.name || 'Launch site'), lat: meta.site.lat, lon: meta.site.lon }
    : { name: 'Launch site', lat: firstNum(vehicles[0].d.lat, 0), lon: firstNum(vehicles[0].d.lon, 0) };

  return {
    name: meta.name || entry.name, title: meta.title || entry.title || entry.name, family, meta, site,
    azimuth: isNum(meta.azimuth_deg) ? meta.azimuth_deg : 90,
    assumptions: Array.isArray(meta.assumptions) ? meta.assumptions.map(String) : [],
    fills: Array.isArray(raw.fills) ? raw.fills : [],
    schema: raw.schema || '',
    anomalies: raw.anomalies || {status: 'unavailable', flags: [], incomplete: [], ok: false},
    raw,
    insights: null,
    vehicles, byId, first, upper, events, stagingT, tStart, tEnd,
    speedMax: niceCeil(Math.max(1000, peakSpV.maxSpeed) * 1.02),
    altMax: niceCeil(Math.max(50, peakAltV.maxAlt) * 1.02),
    qPeak: Math.max(...vehicles.map((v) => v.maxQ)),
    stats: {
      maxQ: find('max_q'), meco: find('meco'), seco: find('seco'),
      end: endSummary(raw),                     // round 20 (R19-3): the end card, gated events only
      duration: tEnd,
    },
  };
}

function firstNum(a, def) {
  if (Array.isArray(a)) for (const x of a) if (isNum(x)) return x;
  return def;
}
