// flightreplay viewer - main module: data loading, playback clock, wiring.
import { Globe } from './globe.js?v=20261231m';
import { initSkyUi } from './sim_sky_ui.js?v=20261231m';
import { Charts } from './charts.js?v=20261231m';
import { Hud, isNum, clamp, fmtInt, fmtClock, niceCeil } from './hud.js?v=20261231m';
import { eventInfo } from './readout.js?v=20261231m';
import { SimHud } from './sim_hud.js?v=20261231m';
import { V10Hud } from './sim_v10_hud.js?v=20261231m';
import { SimAudio } from './sim_audio.js?v=20261231m';
import { parseTelemetryCsv } from './sim_csv_drop.js?v=20261231m';
import { TlmPanel } from './tlm_panel.js?v=20261231m';
import { SimOverlay } from './sim_overlay.js?v=20261231m';
import { initProof } from './proof.js?v=20261231m';
import { registerPanel, baseRect, layoutRect, isDesktop, reclampAll, resetAll as resetAllPanels, hasModifiedPanels } from './panels.js?v=20261231m';
import { showLocalDataBadge, connectLocalBridge, attachCustomChannelPlotter } from './sim_private_telemetry.js?v=20261231m';

const SPEEDS = [1, 5, 10, 20, 50];
const EXAGS = [1, 3, 6, 12];
const INTRO_DUR = 2.5;       // seconds of frame-clock time for the ?intro=1 camera descent
const FIRST = new Set(['stage1', 'booster', 'rocket']);
const UPPER = new Set(['stage2', 'ship']);
const DISPLAY = {
  stage1: 'Booster', stage2: 'Second stage', booster: 'Super Heavy', ship: 'Starship', rocket: 'Electron',
};
const COLORS = {
  falcon:   { first: '#ff9838', upper: '#38bdff' },
  starship: { first: '#ffb03a', upper: '#d4f2ff' },
  electron: { first: '#ff4d4d', upper: '#ffb366' },
  newglenn: { first: '#4ea3ff', upper: '#a6e3ff' },
  sls:      { first: '#f07828', upper: '#d8eeff' },
  saturnv:  { first: '#ffaa44', upper: '#7ad4ff' },
  shuttle:  { first: '#ffaa44', upper: '#7ad4ff' },
  saturn1:  { first: '#ffaa44', upper: '#7ad4ff' },
  saturnib: { first: '#ffaa44', upper: '#7ad4ff' },
  gemini:   { first: '#ffaa44', upper: '#7ad4ff' },
  atlascentaur: { first: '#ffaa44', upper: '#7ad4ff' },
  h3:       { first: '#ff9838', upper: '#38bdff' },
  pslv:     { first: '#ff9838', upper: '#38bdff' },
  atlasv:   { first: '#ff9838', upper: '#38bdff' },
};
const SHORT = {
  liftoff: 'LIFTOFF', max_q: 'MAX Q', meco: 'MECO', stage_sep: 'STAGING', fairing_sep: 'FAIRING',
  ses1: 'SES-1', boostback_start: 'BB START', boostback_end: 'BB END', apogee: 'APOGEE', tower_catch: 'CATCH',
  seco: 'SECO', landing: 'LANDING', peak_speed: 'V MAX',
  srb_sep: 'SRB SEP', las_sep: 'LAS SEP', s1_ceco: 'S-IC CECO', s2_sep: 'S-II SEP', orbit_ins: 'ORBIT',
};
const INSIGHTS_SCHEMA = 'flightreplay-insights/1';

const $ = (id) => document.getElementById(id);
const Q = new URLSearchParams(location.search);
const qNum = (k, def) => { const v = parseFloat(Q.get(k)); return isFinite(v) ? v : def; };

const DEFAULT_CAM = Q.has('cam') ? Q.get('cam') : 'chase';
const S = {
// ENDINGS BEGIN state ICBpbmRleDogW10sIGZsaWdodDogbnVsbCwgdDogMCwgcGxheWluZzogZmFsc2UsIGVuZGVkOiBmYWxzZSwgcmVhZHk6IGZhbHNlLAo=
  index: [], flight: null, t: 0, playing: false, ended: false, ready: false,
  endings: {}, epilogue: -1, preEpilogueCam: null, endDismissed: false,
// ENDINGS END state
  speed: clamp(qNum('speed', DEFAULT_CAM === 'globe' ? 10 : 1), 0.1, 500),
  exag: clamp(qNum('exag', 6), 0.5, 50),
  follow: null,
  clean: Q.get('ui') === 'clean',
  chartsOpen: Q.has('charts') ? Q.get('charts') !== '0' : false,
  loadToken: 0, resumeAfterScrub: false,
  wall: 0,        // seconds accumulated from requestAnimationFrame timestamps only
  intro: -1,      // seconds since the intro started, -1 when no intro is running
  evSel: -1,      // selected row in the event panel, -1 for none
  camMode: 'chase',
  simHudOpen: Q.get('simhud') === '1',
  trackOn: true,
  isLocalCsv: false,
  customPlotter: null,
  prevCatalogEntry: null,
  imageryMode: (() => {
    const qImg = (Q.get('imagery') || '').toLowerCase();
    if (qImg === 'blue' || qImg === 'offline') return qImg;
    try {
      const saved = localStorage.getItem('fr_imagery_mode');
      if (saved === 'blue' || saved === 'offline') return saved;
    } catch (_) {}
    return 'offline';
  })(),
  customTileUrl: '',
  analysisMode: false,
  analysisSaved: null,
};

let globe = null, hud = null, charts = null, simHud = null, simAudio = null, lastNow = null;
let skyUi = null, v10Hud = null, tlm = null, simOv = null;
let evPanel = null, provPanel = null, exportPanel = null;
let proofApi = null;

// ---------------------------------------------------------------- data model

function makeVehicle(id, d, role, color, customLabel) {
  const t = d.t, n = t.length, t0 = t[0], t1 = t[n - 1];
  const uniform = Math.abs((t1 - t0) - (n - 1)) < 1e-6;
  const v = { id, role, color, label: customLabel || DISPLAY[id] || id, d, t, n, t0, t1, showFrom: t0 };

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
  v.sample = (key, tt) => {
    const a = d[key];
    if (!Array.isArray(a)) return null;
    const f = v.fidx(tt);
    if (f < 0) return null;
    const i = Math.min(n - 1, Math.floor(f));
    const x = a[i];
    if (!isNum(x)) return null;
    const y = a[i + 1];
    if (!isNum(y)) return x;
    return x + (y - x) * (f - i);
  };
  v.status = (key, tt) => {
    const a = d[key];
    if (!Array.isArray(a)) return null;
    const f = v.fidx(tt);
    if (f < 0) return null;
    const s = a[Math.min(n - 1, Math.floor(f))];
    return s == null ? null : s;
  };

  v.firstT = t1; v.maxSpeed = 0; v.maxAlt = 0; v.maxAltT = t0; v.maxAltModel = false; v.maxQ = 0;
  const sp = d.speed_kmh || [], al = d.alt_km || [], qq = d.q_kpa || [], st = d.alt_status || [], sst = d.speed_status || [];
  let seen = false;
  for (let i = 0; i < n; i++) {
    const hasS = isNum(sp[i]), hasA = isNum(al[i]);
    const spRead = !sst.length || sst[i] === 'read';
    if (!seen && (hasS || hasA)) { seen = true; v.firstT = t[i]; }
    if (hasS && spRead && sp[i] > v.maxSpeed) v.maxSpeed = sp[i];
    if (hasA && al[i] > v.maxAlt) { v.maxAlt = al[i]; v.maxAltT = t[i]; v.maxAltModel = st[i] === 'model'; }
    if (isNum(qq[i]) && qq[i] > v.maxQ) v.maxQ = qq[i];
  }
  return v;
}

function eventValueText(ev) {
  if (!isNum(ev.value)) return '';
  switch (ev.key) {
    case 'max_q': return ev.value.toFixed(1) + ' kPa';
    case 'meco': case 'seco': case 'peak_speed': return fmtInt(ev.value) + ' km/h';
    case 'apogee': case 'tower_catch': return ev.value.toFixed(1) + ' km';
    default: return '';
  }
}

function buildFlight(raw, entry) {
  if (!raw || typeof raw !== 'object' || !raw.vehicles || typeof raw.vehicles !== 'object') {
    throw new Error('Unexpected data format (no vehicles).');
  }
  const meta = raw.meta || {};
  const rawFam = String(meta.family || entry.family || 'falcon').toLowerCase();
  const family = (rawFam === 'starship' || rawFam === 'electron' || rawFam === 'newglenn' || rawFam === 'sls' || rawFam === 'shuttle' || rawFam === 'saturnv' || rawFam === 'saturn1' || rawFam === 'saturnib' || rawFam === 'gemini' || rawFam === 'atlascentaur' || rawFam === 'h3' || rawFam === 'pslv' || rawFam === 'atlasv') ? rawFam : 'falcon';
  const pal = COLORS[family];
  const vehicles = [];
  Object.keys(raw.vehicles).forEach((id, k) => {
    const d = raw.vehicles[id];
    if (!d || !Array.isArray(d.t) || d.t.length < 2 || !isNum(d.t[0])) return;
    const role = FIRST.has(id) ? 'first' : UPPER.has(id) ? 'upper' : (k === 0 ? 'first' : 'upper');
    vehicles.push(makeVehicle(id, d, role, pal[role], meta.vehicle_labels && meta.vehicle_labels[id]));
  });
  if (!vehicles.length) throw new Error('Flight has no vehicle telemetry.');
  vehicles.sort((a, b) => (a.role === 'first' ? 0 : 1) - (b.role === 'first' ? 0 : 1));

  const byId = {};
  for (const v of vehicles) byId[v.id] = v;
  const first = vehicles.find((v) => v.role === 'first') || null;
  const upper = vehicles.find((v) => v.role === 'upper') || null;
  const tMin = Math.min(...vehicles.map((v) => v.t0));
// SHUTTLE ETSEP BEGIN timeline ICBjb25zdCB0RW5kID0gTWF0aC5tYXgoLi4udmVoaWNsZXMubWFwKCh2KSA9PiB2LnQxKSk7Cg==
  const shDataEnd = Math.max(...vehicles.map((v) => v.t1));
  const shEt = family === 'shuttle' && meta.et_sep && isNum(meta.et_sep.t) && isNum(meta.et_sep.timeline_end_t) ? meta.et_sep : null;
  const tEnd = shEt ? Math.max(shDataEnd, shEt.timeline_end_t) : shDataEnd;
// SHUTTLE ETSEP END timeline
  const tStart = Math.min(-5, tMin);

  const events = (Array.isArray(raw.events) ? raw.events : [])
    .filter((e) => e && isNum(e.t) && e.t >= tStart && e.t <= tEnd)
    .map((e) => {
      const veh = byId[e.vehicle] || null;
      const ev = { key: String(e.key || ''), label: String(e.label || e.key || 'Event'), t: e.t, value: e.value, veh };
      ev.vid = e.vehicle == null ? null : e.vehicle;      // raw vehicle id, for the insights lookup
      ev.bound = e.bound == null ? null : e.bound;
      ev.time_uncertainty_s = e.time_uncertainty_s === undefined ? undefined : e.time_uncertainty_s;
      ev.time_uncertainty_basis = e.time_uncertainty_basis;
      ev.title = ev.label.toUpperCase();
// SHUTTLE ETSEP BEGIN event-label ICAgICAgZXYuc2hvcnQgPSBTSE9SVFtldi5rZXldIHx8IGV2LnRpdGxlLnNsaWNlKDAsIDEwKTsK
      ev.short = SHORT[ev.key] || ev.title.slice(0, 10);
      if (shEt && ev.key === 'et_sep') { ev.short = 'ET SEP'; ev.title = 'ET SEP'; }
// SHUTTLE ETSEP END event-label
// SHUTTLE ORBIT BEGIN event-label ICAgICAgaWYgKGV2LmtleSA9PT0gJ2Fwb2dlZScgJiYgZXYudmlkKSB7Cg==
      if (ev.key === 'oms1') { ev.short = 'OMS-1'; ev.title = 'OMS-1'; }
      if (ev.key === 'oms2') { ev.short = 'OMS-2'; ev.title = 'OMS-2'; }
      if (ev.key === 'oms1_cutoff') { ev.short = 'OMS-1 CO'; ev.title = 'OMS-1 cutoff'; }
      if (ev.key === 'oms2_cutoff') { ev.short = 'OMS-2 CO'; ev.title = 'OMS-2 cutoff'; }
      if (ev.key === 'orbit') { ev.short = 'ORBIT'; ev.title = 'ORBIT'; }
      if (ev.key === 'apogee' && ev.vid) {
// SHUTTLE ORBIT END event-label
        const isBound = ev.bound === 'lower';
        if (ev.vid === 'booster') ev.short = isBound ? 'B LAST ALT' : 'B APOGEE';
        else if (ev.vid === 'ship') ev.short = isBound ? 'LAST ALT READ' : 'SHIP APOGEE';
        else if (ev.vid === 'stage1') ev.short = isBound ? 'S1 LAST ALT' : 'S1 APOGEE';
        else if (ev.vid === 'stage2') ev.short = isBound ? 'S2 LAST ALT' : 'S2 APOGEE';
        if (isBound) {
          ev.label = ev.label.replace(/^Apogee/i, 'Last altitude read (>=)');
          ev.title = ev.label.toUpperCase();
        }
      }
      if (ev.key === 'peak_speed' && ev.vid) {
        const isBound = ev.bound === 'lower';
        if (ev.vid === 'booster') ev.short = isBound ? 'B >= V MAX' : 'B V MAX';
        else if (ev.vid === 'ship') ev.short = isBound ? 'SHIP >= V MAX' : 'SHIP V MAX';
        else if (ev.vid === 'stage1') ev.short = isBound ? 'S1 >= V MAX' : 'S1 V MAX';
        else if (ev.vid === 'stage2') ev.short = isBound ? 'S2 >= V MAX' : 'S2 V MAX';
        if (isBound) {
          ev.label = ev.label.replace(/^Peak speed/i, 'Max read speed (>=)');
          ev.title = ev.label.toUpperCase();
        }
      }
      if (family === 'saturnv') {
        if (ev.key === 'las_sep') { ev.short = 'LES JETTISON'; ev.title = 'LES TOWER JETTISON'; }
        if (ev.key === 'meco') { ev.short = 'S-IC OECO'; ev.title = 'S-IC OUTBOARD ENGINE CUTOFF'; }
      }
      // director edit (red team L3): on Falcon this event is the overlay switch to the stage 2 view
      if (ev.key === 'stage_sep' && family === 'falcon') { ev.short = 'S2 VIEW'; ev.title = 'STAGE 2 VIEW'; }
      ev.color = veh ? veh.color : '#a9bbd6';
      ev.valueText = eventValueText(ev);
      ev.quiet = false;
      return ev;
    })
    .sort((a, b) => a.t - b.t);
  for (const ev of events) {
    if (ev.key === 'peak_speed') ev.quiet = events.some((o) => o !== ev && o.key !== 'peak_speed' && Math.abs(o.t - ev.t) <= 10);
  }
  // director edit (red team L3): on Falcon the derived SES-1 is the same overlay switch; show one globe label
  const s2v = events.find((e) => e.key === 'stage_sep' && family === 'falcon');
  const ses = events.find((e) => e.key === 'ses1');
  if (s2v && ses && ses.t === s2v.t) { ses.quiet = true; s2v.title = 'STAGE 2 VIEW, SES-1'; }
  const find = (k) => events.find((e) => e.key === k) || null;

// R6FIX BEGIN w01-staging ICBjb25zdCBzZXAgPSBmaW5kKCdzdGFnZV9zZXAnKSB8fCBmaW5kKCdtZWNvJyk7CiAgY29uc3Qgc3RhZ2luZ1QgPSBzZXAgPyBzZXAudCA6IEluZmluaXR5OwogIGlmIChmaXJzdCAmJiB1cHBlciAmJiBpc0Zpbml0ZShzdGFnaW5nVCkgJiYgZmlyc3QudDAgPD0gc3RhZ2luZ1QpIHsKICAgIHVwcGVyLnNob3dGcm9tID0gY2xhbXAoc3RhZ2luZ1QsIHVwcGVyLnQwLCB1cHBlci50MSk7CiAgfQo=
  const sep = find('stage_sep') || find('meco');
  let stagingT = sep ? sep.t : Infinity;
// R7FIX BEGIN x01-ss1-no-sep ICBpZiAoIWlzRmluaXRlKHN0YWdpbmdUKSAmJiBmaXJzdCAmJiB1cHBlcikgewo=
  const flightId = (meta && meta.name) || (entry && entry.name) || '';
  if (!isFinite(stagingT) && first && upper && flightId !== 'ss1') {
// R7FIX END x01-ss1-no-sep
    if (upper.t0 > first.t0 + 10) {
      stagingT = upper.t0;
    } else {
      // Find hot-staging / separation where upper and first stage speeds diverge (>150 km/h)
      const fm = new Map();
      for (let i = 0; i < first.n; i++) { if (isNum(first.d.speed_kmh[i])) fm.set(Math.round(first.t[i]), first.d.speed_kmh[i]); }
      for (let i = 0; i < upper.n; i++) {
        const ti = Math.round(upper.t[i]);
        if (ti >= 60 && isNum(upper.d.speed_kmh[i]) && fm.has(ti) && Math.abs(upper.d.speed_kmh[i] - fm.get(ti)) > 150) {
          stagingT = upper.t[i]; break;
        }
      }
      if (!isFinite(stagingT) && isNum(first.t1) && upper.t1 > first.t1 + 5) stagingT = first.t1;
    }
  }
  if (first && upper && isFinite(stagingT) && first.t0 <= stagingT) {
    upper.showFrom = clamp(stagingT, upper.t0, upper.t1);
  }
// R6FIX END w01-staging

  let peakAltV = vehicles[0], peakSpV = vehicles[0];
  for (const v of vehicles) {
    if (v.maxAlt > peakAltV.maxAlt) peakAltV = v;
    if (v.maxSpeed > peakSpV.maxSpeed) peakSpV = v;
  }
  const site = meta.site && isNum(meta.site.lat) && isNum(meta.site.lon)
    ? { name: String(meta.site.name || 'Launch site'), lat: meta.site.lat, lon: meta.site.lon }
    : { name: 'Launch site', lat: firstNum(vehicles[0].d.lat, 0), lon: firstNum(vehicles[0].d.lon, 0) };

  return {
// SHUTTLE ETSEP BEGIN flight-field ICAgIG5hbWU6IG1ldGEubmFtZSB8fCBlbnRyeS5uYW1lLCB0aXRsZTogbWV0YS50aXRsZSB8fCBlbnRyeS50aXRsZSB8fCBlbnRyeS5uYW1lLCBmYW1pbHksIG1ldGEsIHNpdGUsCg==
    name: meta.name || entry.name, title: meta.title || entry.title || entry.name, family, meta, site,
    shuttleEt: shEt ? { ...shEt, dataEnd: shDataEnd } : null,
// SHUTTLE ETSEP END flight-field
    azimuth: isNum(meta.azimuth_deg) ? meta.azimuth_deg : 90,
    assumptions: Array.isArray(meta.assumptions) ? meta.assumptions.map(String) : [],
    fills: Array.isArray(raw.fills) ? raw.fills : [],
    schema: raw.schema || '',
    anomalies: raw.anomalies || {status: 'unavailable', flags: [], incomplete: [], ok: false},
    raw,
    engineCues: Array.isArray(raw.engine_cues) ? raw.engine_cues : null,
    attitudeCues: Array.isArray(raw.attitude_cues) ? raw.attitude_cues : null,
    insights: null,
// ENDINGS BEGIN normalize-ending ICAgIHZlaGljbGVzLCBieUlkLCBmaXJzdCwgdXBwZXIsIGV2ZW50cywgc3RhZ2luZ1QsIHRTdGFydCwgdEVuZCwK
    ending: (() => {
      const fid = (entry && entry.name) || meta.name || ''; const isCatchLeg = !!(meta.catch_leg || meta.segment === 'ship_reentry_catch' || Q.get('leg') === 'catch'); const end = isCatchLeg ? { type: 'caught', headline: 'SHIP CAUGHT', detail: 'Ship 43 caught by the launch tower arms at Starbase Pad, Texas (T+22:31:21).', source: 'Webcast overlay (SpaceX Starship Flight 16)', source_kind: 'webcast' } : ((family !== 'shuttle' && S.endings) ? (S.endings[fid] || null) : null);
      if (end && end.booster_ending && isNum(end.booster_ending.t)) {
        const be = end.booster_ending;
        const hasBe = events.some((e) => (e.key === 'landing' || e.key === 'splashdown' || e.key === 'catch') && (!e.vid || e.vid === be.vehicle));
        if (!hasBe && be.t >= tStart && be.t <= tEnd) {
          const k = be.type === 'catch' ? 'catch' : (be.type === 'splashdown' ? 'splashdown' : 'landing');
          const sh = be.type === 'catch' ? 'CATCH' : (be.type === 'splashdown' ? 'SPLASHDOWN' : 'LANDED');
          events.push({ key: k, label: be.label, title: be.label, short: sh, t: be.t, value: null, veh: byId[be.vehicle] || null, vid: be.vehicle, bound: null });
          events.sort((a, b) => a.t - b.t);
        }
      }
      return end;
    })(),
    vehicles, byId, first, upper, events, stagingT, tStart, tEnd,
// ENDINGS END normalize-ending
    speedMax: niceCeil(Math.max(1000, peakSpV.maxSpeed) * 1.02),
    altMax: niceCeil(Math.max(50, peakAltV.maxAlt) * 1.02),
// R6FIX BEGIN w09-ascent-q ICAgIHFQZWFrOiBNYXRoLm1heCguLi52ZWhpY2xlcy5tYXAoKHYpID0+IHYubWF4USkpLAo=
    qPeak: (() => {
      const maxAscT = isFinite(stagingT) ? Math.min(stagingT + 5, 220) : 180;
      let best = 0;
      for (const v of vehicles) {
        const qArr = (v.d && v.d.q_kpa) || [];
        for (let i = 0; i < v.n; i++) {
          if (v.t[i] <= maxAscT && isNum(qArr[i]) && qArr[i] > best) best = qArr[i];
        }
      }
      return best;
    })(),
// R6FIX END w09-ascent-q
    stats: {
      maxQ: find('max_q'), meco: find('meco'), seco: find('seco'),
      peakSpeed: { value: peakSpV.maxSpeed, veh: peakSpV },
      peakAlt: { value: peakAltV.maxAlt, veh: peakAltV, t: peakAltV.maxAltT, model: peakAltV.maxAltModel, lowerBound: !!events.find((e) => e.key === 'apogee' && (!e.veh || e.veh === peakAltV) && e.bound === 'lower') },
// SHUTTLE ETSEP BEGIN duration ICAgICAgZHVyYXRpb246IHRFbmQsCg==
      duration: shEt ? shDataEnd : tEnd,
// SHUTTLE ETSEP END duration
    },
  };
}

function firstNum(a, def) {
  if (Array.isArray(a)) for (const x of a) if (isNum(x)) return x;
  return def;
}

// ---------------------------------------------------------------- event panel

function evItems() {
  const F = S.flight;
  if (!F) return [];
  const list = F.insights && Array.isArray(F.insights.events) ? F.insights.events : [];
  const same = (a, b) => (a == null ? null : a) === (b == null ? null : b);
  const items = F.events.map((ev) => ({
    ev: { key: ev.key, label: ev.label, t: ev.t, value: ev.value, vehicle: ev.vid, bound: ev.bound, time_uncertainty_s: ev.time_uncertainty_s, time_uncertainty_basis: ev.time_uncertainty_basis },
    ins: list.find((x) => x && x.key === ev.key && same(x.vehicle, ev.vid)),
    color: ev.color,
  }));
  for (const x of list) {
    if (x && x.tag === 'withheld') {
      items.push({ ev: { key: x.key, label: x.label, t: null, value: null, vehicle: x.vehicle }, ins: x, color: '#8696b0' });
    }
  }
  return items;
}

// Top-left corner of #app in window coordinates: (0, 0) normally, offset while Split-Screen Webcast Mode is open.
function appOrigin() {
  const a = $('app');
  if (!a || !a.classList.contains('split-proof')) return { x: 0, y: 0, w: window.innerWidth, h: window.innerHeight };
  const r = a.getBoundingClientRect();
  return { x: r.left, y: r.top, w: r.width, h: r.height };
}

function headerBottomPx() {
  let b = 48;
  const hdr = $('top-header');
  const bar = $('topbar');
  const tb = $('titleblock');
  if (hdr) b = Math.max(b, Math.ceil(hdr.getBoundingClientRect().bottom));
  if (bar) {
    b = Math.max(b, Math.ceil(bar.getBoundingClientRect().bottom));
    for (const ch of bar.children) {
      const r = ch.getBoundingClientRect();
      if (r.height > 0 && r.width > 0) b = Math.max(b, Math.ceil(r.bottom));
    }
  }
  if (tb) b = Math.max(b, Math.ceil(tb.getBoundingClientRect().bottom));
  return b + 10 - appOrigin().y;
}

function isElementVisuallyShown(el) {
  if (!el) return false;
  const st = getComputedStyle(el);
  if (st.display === 'none' || st.visibility === 'hidden' || parseFloat(st.opacity) < 0.05) return false;
  const r = el.getBoundingClientRect();
  return r.width > 2 && r.height > 2;
}

// BH-105: live data panel state. User choice (button or tlm=1/tlm=0) wins; otherwise it opens by default on wide desktop screens
// for Starship flights that carry webcast engine counts, so the Raptor ring is visible where it exists.
function syncTlmButton() { const b = $('btn-tlm'); if (b) { b.classList.toggle('on', !!(tlm && tlm.isOn())); b.setAttribute('aria-pressed', tlm && tlm.isOn() ? 'true' : 'false'); } }
function syncSimOvButton() { const on = !!(simOv && (simOv.isOpen() || simOv.hasOverlay())); for (const id of ['btn-simover', 'btn-simover-ch']) { const b = $(id); if (b) { b.classList.toggle('on', on); b.setAttribute('aria-pressed', on ? 'true' : 'false'); } } }
function setTlm(on, byUser) {
  if (!tlm) return;
  // BH-120c: on phones the header band fits one readable panel, so opening Live Data closes the phone NAVBALL
  if (on && byUser && window.innerWidth <= 720 && nbPhoneOpen) nbPhoneOpen = false;
  if (byUser) S.tlmChoice = on ? 1 : 0;
  tlm.setVisible(on);
  syncTlmButton();
  requestAnimationFrame(updateHudLayout);
}
function applyTlmDefault(F) {
  if (!tlm) return;
  tlm.setFlight(F);
  let want;
  if (S.tlmChoice != null) want = !!S.tlmChoice;
  else if (Q.get('tlm') === '0') want = false;
  else if (Q.get('tlm') === '1') want = true;
  else want = !isMobileViewport() && window.innerWidth >= 1200 && window.innerHeight >= 720 && tlm.hasRings() && F.family === 'starship';
  setTlm(want, false);
}

// BH-120: fallback placement for the live data panel when it does not fit under the NAVBALL.
function placeTlmFallbackBH120(pe, topPx, AO, limit, nav) {
  const root = document.documentElement;
  const phone = window.innerWidth <= 720;
  if (phone) {
    pe.classList.remove('tlm-nofit', 'tlm-compact');
    pe.classList.add('tlm-phone-ov');
    return;
  }
  // desktop: put it to the right of the NAVBALL (or the SIM HUD card), aligned with the NAVBALL top
  let left = 16;
  let top = topPx + 6;
  if (nav && isElementVisuallyShown(nav)) { const nr = nav.getBoundingClientRect(); left = Math.ceil(nr.right - AO.x) + 12; top = Math.floor(nr.top - AO.y); }
  const shc = $('sh-card'), shw = $('sim-hud');
  if (shc && shw && shw.classList.contains('on') && isElementVisuallyShown(shc)) left = Math.max(left, Math.ceil(shc.getBoundingClientRect().right - AO.x) + 12);
  const charts = $('charts');
  const appEl = $('app');
  if (charts && appEl && appEl.classList.contains('charts-open') && isElementVisuallyShown(charts)) {
    const cr = charts.getBoundingClientRect();
    if (cr.left - AO.x - left < 230) return;
  }
  pe.classList.remove('tlm-compact', 'tlm-short');
  pe.classList.add('tlm-side');
  root.style.setProperty('--tlm-left', left + 'px');
  root.style.setProperty('--tlm-top', top + 'px');
  let b = pe.getBoundingClientRect().bottom - AO.y;
  if (b > limit) { pe.classList.add('tlm-compact'); b = pe.getBoundingClientRect().bottom - AO.y; }
  if (b > limit) { // BH-120c: still too tall beside the NAVBALL: use the short wide layout (3 value columns, rings in one row)
    pe.classList.add('tlm-short');
    b = pe.getBoundingClientRect().bottom - AO.y;
  }
  // BH-120c: keep the side panel off the rocket, which stands at the horizontal centre in the chase view
  const pw = pe.getBoundingClientRect().width;
  const cx = AO.w / 2;
  if (left + pw > cx - 24 && cx + 24 + pw < AO.w - 90) {
    left = Math.ceil(cx + 24);
    root.style.setProperty('--tlm-left', left + 'px');
  }
  if (b <= limit + 4 && left + pw < AO.w - 90 && !(left < cx + 24 && left + pw > cx - 24)) pe.classList.remove('tlm-nofit');
  else { pe.classList.remove('tlm-side', 'tlm-short'); root.style.removeProperty('--tlm-left'); }
}

// BH-120: phone NAVBALL overlay, opened from the LAYERS "Telemetry Navball" row, closed with its x or that row.
let nbPhoneOpen = false;
let nbPhoneTouched = false;
function phoneNavballWanted() {
  const nb = $('v10-navball');
  const appEl = $('app');
  if (!nb || window.innerWidth > 720) return false;
  if (appEl && (appEl.classList.contains('split-proof') || appEl.classList.contains('clean') || appEl.classList.contains('hide-navball') || appEl.classList.contains('hide-cards'))) return false;
  return nbPhoneOpen;
}
function syncPhoneNavball() {
  const nb = $('v10-navball');
  if (!nb) return;
  const want = phoneNavballWanted();
  if (nb.classList.contains('nb-phone-ov') !== want) nb.classList.toggle('nb-phone-ov', want);
  const row = document.querySelector('#layers-pop input[data-layer="navball"]');
  if (row && window.innerWidth <= 720) row.checked = want;
  if (want && tlm && tlm.isOn() && tlm.el.classList.contains('tlm-phone-ov')) {
    const tb = tlm.el.getBoundingClientRect().bottom - appOrigin().y;
    document.documentElement.style.setProperty('--nb-phone-top', Math.ceil(tb + 4) + 'px');
  }
}
function setPhoneNavball(on) {
  nbPhoneOpen = !!on;
  // BH-120c: opening the phone NAVBALL closes Live Data (one readable panel at a time in the header band)
  if (on && window.innerWidth <= 720 && tlm && tlm.isOn()) { S.tlmChoice = 0; tlm.setVisible(false); syncTlmButton(); }
  syncPhoneNavball(); requestAnimationFrame(updateHudLayout); }
function initPhoneNavballBH120() {
  const nb = $('v10-navball');
  if (!nb) return;
  const head = nb.querySelector('.v10-nb-head');
  if (head && !head.querySelector('.nb-x')) {
    const x = document.createElement('button');
    x.type = 'button'; x.className = 'nb-x'; x.textContent = '\u00d7'; x.setAttribute('aria-label', 'Hide NAVBALL');
    x.addEventListener('click', (e) => { e.stopPropagation(); setPhoneNavball(false); });
    head.appendChild(x);
  }
  const row = document.querySelector('#layers-pop input[data-layer="navball"]');
  if (row) { // read the new state on the input event (or click): the LAYERS change handler relays out the HUD, which syncs the row back
    const onRow = () => {
      if (window.innerWidth <= 720) {
        nbPhoneOpen = row.checked; nbPhoneTouched = true;
        if (row.checked && tlm && tlm.isOn()) { S.tlmChoice = 0; tlm.setVisible(false); syncTlmButton(); } // BH-120c: one phone panel at a time
      }
      setTimeout(syncPhoneNavball, 0);
    };
    row.addEventListener('input', onRow);
    row.addEventListener('change', onRow);
  }
  window.addEventListener('resize', () => syncPhoneNavball());
}

// BH-121: phone toolbar buttons for NAVBALL and Live Data, so both panels open from the main phone screen.
function syncPhonePanelButtonsBH121() {
  const nb = $('btn-phone-nav'), tb = $('btn-phone-tlm');
  if (nb) { const on = !!nbPhoneOpen; nb.classList.toggle('on', on); nb.setAttribute('aria-pressed', on ? 'true' : 'false'); }
  if (tb) { const on = !!(tlm && tlm.isOn()); tb.classList.toggle('on', on); tb.setAttribute('aria-pressed', on ? 'true' : 'false'); }
}
function initPhonePanelButtonsBH121() {
  const nb = $('btn-phone-nav'), tb = $('btn-phone-tlm');
  if (nb) nb.addEventListener('click', (e) => { e.stopPropagation(); closeAllSheets(); setPhoneNavball(!nbPhoneOpen); syncPhonePanelButtonsBH121(); });
  if (tb) tb.addEventListener('click', (e) => { e.stopPropagation(); closeAllSheets(); setTlm(!(tlm && tlm.isOn()), true); syncPhonePanelButtonsBH121(); });
  document.addEventListener('click', () => setTimeout(syncPhonePanelButtonsBH121, 60));
  window.addEventListener('resize', () => syncPhonePanelButtonsBH121());
  setInterval(syncPhonePanelButtonsBH121, 700);
  syncPhonePanelButtonsBH121();
}

function layoutBH105(topPx, AO) {
  const root = document.documentElement;
  // left column stack: navball, SIM HUD card, then the live data panel; it never overlaps the deck (gauges) or hides behind it
  let y = topPx + 6;
  const nav = $('v10-navball');
  if (nav && isElementVisuallyShown(nav)) y = Math.max(y, Math.ceil(nav.getBoundingClientRect().bottom - AO.y) + 10);
  const shc = $('sh-card'), shw = $('sim-hud');
  if (shc && shw && shw.classList.contains('on') && isElementVisuallyShown(shc)) y = Math.max(y, Math.ceil(shc.getBoundingClientRect().bottom - AO.y) + 10);
  if (tlm && tlm.isOn()) {
    const pe = tlm.el;
    pe.classList.remove('tlm-compact', 'tlm-nofit', 'tlm-side', 'tlm-short', 'tlm-phone-ov');
    root.style.removeProperty('--tlm-left');
    root.style.setProperty('--tlm-top', y + 'px');
    const deck = $('deck');
    const limit = (deck && isElementVisuallyShown(deck) ? Math.floor(deck.getBoundingClientRect().top - AO.y) : AO.h - 96) - 10;
    const split = document.body.classList.contains('split-on') || !!($('app') && $('app').classList.contains('split-proof'));
    if (pe.getBoundingClientRect().bottom - AO.y > limit) pe.classList.add('tlm-compact');
    if (pe.getBoundingClientRect().bottom - AO.y > limit || split) pe.classList.add('tlm-nofit');
    // BH-120: when the stacked panel does not fit, try the space beside the left column on desktop, and on phones use a
    // compact overlay in the header band above the flight selector (the rocket nose starts at the selector), closable.
    // phones never get the stacked panel: even where it fits above the deck it would sit on the rocket and the clock
    if (!split && window.innerWidth <= 720) { pe.classList.remove('tlm-nofit', 'tlm-compact'); pe.classList.add('tlm-phone-ov'); }
    else if (pe.classList.contains('tlm-nofit') && !split) placeTlmFallbackBH120(pe, topPx, AO, limit, nav);
    if (pe.classList.contains('tlm-nofit')) pe.style.display = split ? 'none' : ''; else pe.style.display = '';
    const tr = pe.getBoundingClientRect();
    if (!pe.classList.contains('tlm-nofit') && tr.height > 0) y = Math.max(y, Math.ceil(tr.bottom - AO.y) + 10);
  }
  // Sim vs Real panel: to the right of the left column on desktop, full width sheet under the header on mobile
  if (simOv && simOv.isOpen()) {
    root.style.setProperty('--sov-top', (topPx + 6) + 'px');
    let lx = 16;
    if (!isMobileViewport()) {
      for (const e of [nav, shc && shw && shw.classList.contains('on') ? shc : null, tlm && tlm.isOn() && !tlm.el.classList.contains('tlm-nofit') ? tlm.el : null]) {
        if (e && isElementVisuallyShown(e)) lx = Math.max(lx, Math.ceil(e.getBoundingClientRect().right - AO.x) + 12);
      }
      simOv.el.style.left = lx + 'px'; simOv.el.style.right = 'auto';
    } else { simOv.el.style.left = ''; simOv.el.style.right = ''; }
  }
}

// BH-119: on taller phone pages, drop intro lines only when the clock would hit the badge.
function fitPhoneHeader() {
  const app = $('app'), clk = $('clock'), b = $('globe-exag-badge');
  if (!app || !clk) return;
  app.classList.remove('ph-fit1', 'ph-fit2');
  if (window.innerWidth > 768 || window.innerHeight <= 700) return;
  if (['split-proof', 'analysis-mode', 'clean', 'hud-clean'].some((c) => app.classList.contains(c))) return;
  const cr = clk.getBoundingClientRect();
  if (cr.width < 2) return;
  const need = (b && !b.hidden ? b.offsetHeight + 6 : 0) + 4;
  for (const c of ['ph-fit1', 'ph-fit2']) {
    if (headerBottomPx() + need <= cr.top) return;
    app.classList.add(c);
  }
}

// BH-119: lift the badge into the gap under the button rows if it would touch the clock.
function positionShortPhoneBadge() {
  const b = $('globe-exag-badge'), clk = $('clock'), app = $('app');
  if (!b) return;
  b.style.top = '';
  if (!clk || window.innerWidth > 768 || b.hidden) return;
  if (app && (app.classList.contains('split-proof') || app.classList.contains('analysis-mode'))) return;
  const br = b.getBoundingClientRect();
  const cr = clk.getBoundingClientRect();
  if (br.width < 2 || br.height < 2 || cr.width < 2) return;
  const horiz = Math.min(br.right, cr.right) - Math.max(br.left, cr.left);
  if (horiz <= 1 || br.bottom <= cr.top - 3) return;
  let rowBottom = 0;
  const bar = $('topbar');
  if (bar) for (const ch of bar.children) {
    const r = ch.getBoundingClientRect();
    if (r.height > 0 && r.width > 0) rowBottom = Math.max(rowBottom, r.bottom);
  }
  b.style.top = Math.max(rowBottom + 1, Math.floor(cr.top - 3 - br.height)) + 'px';
}

function updateHudLayout() {
  try { fitPhoneHeader(); } catch (e) { /* must never break the HUD */ }
  const root = document.documentElement;
  const appEl = $('app');
  const isClean = appEl && (appEl.classList.contains('clean') || appEl.classList.contains('hud-clean'));
  const topPx = isClean ? 16 : headerBottomPx();
  const AO = appOrigin();
  root.style.setProperty('--topbar-bottom', topPx + 'px');
  try { positionShortPhoneBadge(); } catch (e) { /* must never break the HUD */ }
  positionCatchLegNote();

  const exBadge = $('globe-exag-badge');
  const exShown = !isClean && exBadge && !exBadge.hidden && getComputedStyle(exBadge).display !== 'none';
  const exBottom = exShown ? Math.ceil(exBadge.getBoundingClientRect().bottom - AO.y) : 0;
  const navTopPx = exBottom > 0 ? Math.max(topPx + 6, exBottom + 8) : (topPx + 6);
  root.style.setProperty('--navball-top', navTopPx + 'px');
  try { layoutBH105(topPx, AO); } catch (e) { /* layout helper must never break the HUD */ }
  try { syncPhoneNavball(); } catch (e) { /* phone navball overlay must never break the HUD */ }

  const nav = $('v10-navball');
  const navShown = isElementVisuallyShown(nav);
  const navRect = navShown ? nav.getBoundingClientRect() : null;

  // Stack SIM HUD card cleanly below NAVBALL when both are visible
  if (navRect) {
    root.style.setProperty('--simhud-top', Math.round(navRect.bottom - AO.y + 10) + 'px');
  } else {
    root.style.setProperty('--simhud-top', topPx + 'px');
  }

  // Position event callout pill in the clear horizontal band between left HUD and right CHARTS panel
  const chartsEl = $('charts');
  const chartsShown = appEl && appEl.classList.contains('charts-open') && chartsEl && getComputedStyle(chartsEl).display !== 'none';
  const chartsRect = chartsShown ? chartsEl.getBoundingClientRect() : null;
  const shCard = $('sh-card');
  const simHudEl = $('sim-hud');
  const shShown = simHudEl && simHudEl.classList.contains('on') && isElementVisuallyShown(shCard);
  const shRect = shShown ? shCard.getBoundingClientRect() : null;

  let leftBound = 16;
  if (navRect) leftBound = Math.max(leftBound, Math.ceil(navRect.right - AO.x) + 12);
  if (shRect && shRect.top - AO.y < topPx + 70) leftBound = Math.max(leftBound, Math.ceil(shRect.right - AO.x) + 12);

  let rightBound = AO.w - 16;
  if (chartsRect && chartsRect.width > 40 && chartsRect.left > 160) {
    rightBound = Math.min(rightBound, Math.floor(chartsRect.left) - 12);
  }

  if (proofApi && proofApi.isOpen() && !isMobileViewport() && !proofApi.isSplit()) {
    const pr = proofApi.panel.getBoundingClientRect();
    if (pr.width > 40 && pr.left > window.innerWidth / 2) rightBound = Math.min(rightBound, Math.floor(pr.left) - 12);
  }

  const bandW = rightBound - leftBound;
  if (bandW >= 180) {
    const cx = Math.round((leftBound + rightBound) / 2);
    root.style.setProperty('--callout-top', topPx + 'px');
    root.style.setProperty('--callout-left', cx + 'px');
    root.style.setProperty('--callout-maxw', Math.round(bandW) + 'px');
  } else {
    // Narrow viewport with side panels: place callout cleanly below the left stack
    let belowY = topPx;
    if (navRect) belowY = Math.max(belowY, Math.ceil(navRect.bottom - AO.y) + 10);
    if (shRect) belowY = Math.max(belowY, Math.ceil(shRect.bottom - AO.y) + 10);
    root.style.setProperty('--callout-top', belowY + 'px');
    root.style.setProperty('--callout-left', '50%');
    root.style.setProperty('--callout-maxw', Math.max(180, AO.w - 32) + 'px');
  }

  layoutDesktopPanels();
  positionToasts();
}

// BH-64: desktop-only placement of the zoom controls, the docked EVENTS panel, the Source Proof panel and the
// REPLAY COMPLETE card, all measured from the real panel rectangles so nothing overlaps at any window width.
function layoutDesktopPanels() {
  const appEl = $('app');
  const z = $('zoom-ctl');
  const ec = $('endcard');
  const clean = appEl && (appEl.classList.contains('clean') || appEl.classList.contains('hud-clean'));
  if (isMobileViewport()) {
    if (z) { z.classList.remove('zc-beside'); z.style.removeProperty('--zc-right'); z.style.removeProperty('--zc-top'); }
    if (ec) { ec.style.removeProperty('--ec-left'); ec.style.removeProperty('--ec-w'); ec.style.removeProperty('--ec-top'); }
    positionEvPanel();
    if (proofApi) proofApi.position();
    return;
  }
  positionEvPanel();
  if (proofApi) proofApi.position();
  const vw = window.innerWidth, vh = window.innerHeight;
  const charts = $('charts');
  const chartsOpen = !!(appEl && appEl.classList.contains('charts-open') && charts);
  const cr = chartsOpen ? layoutRect(charts, true) : null;
  const proof = proofApi && proofApi.isOpen() ? proofApi.panel : null;
  const pr = proof ? proof.getBoundingClientRect() : null;
  // zoom controls: stand left of whichever right-hand panel is open, bottom aligned with the charts panel
  if (z) {
    const lefts = [];
    if (cr && cr.width > 40) lefts.push(cr.left);
    if (pr && pr.width > 40 && cr && cr.width > 40) lefts.push(pr.left);   // with no charts the panel stops above the zoom controls instead
    if (lefts.length) {
      const zh = z.offsetHeight || 94;
      const right = Math.round(vw - Math.min.apply(null, lefts) + 10);
      let top = cr && cr.width > 40 ? cr.bottom - zh : vh - 118 - zh;
      top = Math.max(headerBottomPx() + 8, Math.min(top, vh - 118 - zh));
      z.classList.add('zc-beside');
      z.style.setProperty('--zc-right', right + 'px');
      z.style.setProperty('--zc-top', Math.round(top) + 'px');
    } else {
      z.classList.remove('zc-beside'); z.style.removeProperty('--zc-right'); z.style.removeProperty('--zc-top');
    }
  }
  // REPLAY COMPLETE card: centre it in the clear band between the left stack and the right-hand panels
  if (ec && !clean) {
    let L = 16, R = vw - 16;
    const nav = $('v10-navball');
    if (nav && isElementVisuallyShown(nav)) { const r = nav.getBoundingClientRect(); if (r.left < vw / 2) L = Math.max(L, Math.ceil(r.right) + 12); }
    if (evPanel && !evPanel.hidden) { const r = evPanel.getBoundingClientRect(); if (r.left < vw / 2) L = Math.max(L, Math.ceil(r.right) + 12); }
    if (cr && cr.width > 40 && cr.left > 160) R = Math.min(R, cr.left - 12);
    if (pr && pr.width > 40 && pr.left > vw / 2) R = Math.min(R, pr.left - 12);
    const band = R - L;
    const w = band >= 340 ? Math.min(700, band - 8) : Math.max(260, Math.min(band, 340));
    const cx = band >= 340 ? (L + R) / 2 : Math.max(L + w / 2, Math.min(vw - 16 - w / 2, (L + R) / 2));
    ec.style.setProperty('--ec-left', Math.round(cx) + 'px');
    ec.style.setProperty('--ec-w', Math.round(w) + 'px');
    ec.style.setProperty('--ec-top', Math.max(headerBottomPx() + 12, Math.round(vh * 0.17)) + 'px');
  }
  reclampAll();
}

function positionToasts() {
  const box = $('toasts');
  if (!box) return;
  let minTop = headerBottomPx() + 6;
  // BH-66: the permanent ALT x6 badge sits just under the header in GLOBE view; keep notices clear of it
  const exB = $('globe-exag-badge');
  if (exB && !exB.hidden) {
    const br = exB.getBoundingClientRect();
    if (br.height > 0) minTop = Math.max(minTop, Math.ceil(br.bottom - appOrigin().y) + 8);
  }
  const pctTop = Math.round(appOrigin().h * 0.14);
  const callout = $('v10-callout');
  let top = Math.max(minTop, pctTop);
  if (callout && callout.classList.contains('show')) {
    const cr = callout.getBoundingClientRect();
    if (cr.height > 0) top = Math.max(top, Math.ceil(cr.bottom - appOrigin().y) + 8);
  }
  box.style.top = top + 'px';
}

window.__frPositionToasts = positionToasts;

function isMobileViewport() {
  if (typeof document !== 'undefined') {
    const a = document.getElementById('app');
    if (a && a.classList.contains('split-proof')) return true;   // the replay half of Split-Screen Webcast Mode uses the phone layout
  }
  return typeof window !== 'undefined' && window.matchMedia && window.matchMedia('(max-width: 768px)').matches;
}

function syncSheetState() {
  const app = $('app');
  const scrim = $('sheet-scrim');
  const skyPop = $('sky-pop');
  const layersPop = $('layers-pop');
  const morePop = $('more-pop');
  const anyOpen = !!(
    (evPanel && !evPanel.hidden) ||
    (provPanel && !provPanel.hidden) ||
    (proofApi && proofApi.isOpen() && !proofApi.isSplit()) ||
    (exportPanel && !exportPanel.hidden) ||
    (imageryPanel && !imageryPanel.hidden) ||
    (skyPop && !skyPop.hidden) ||
    (layersPop && !layersPop.hidden) ||
    (morePop && !morePop.hidden)
  );
  const mobileSheet = anyOpen && isMobileViewport();
  if (app) app.classList.toggle('sheet-open', mobileSheet);
  if (scrim) scrim.hidden = !mobileSheet;
}

function closeMorePanel() {
  const mp = $('more-pop');
  const mb = $('btn-more');
  if (mp) mp.hidden = true;
  if (mb) { mb.classList.remove('on'); mb.setAttribute('aria-expanded', 'false'); }
  syncSheetState();
}

function closeAllSheets() {
  if (proofApi) proofApi.close();
  closeEvPanel();
  closeProvPanel();
  closeExportPanel();
  closeImageryPanel();
  closeMorePanel();
  window.dispatchEvent(new CustomEvent('fr:close-sheets'));
  syncSheetState();
}

function positionEvPanel() {
  if (!evPanel || evPanel.hidden) return;
  if (isMobileViewport()) {
    evPanel.classList.remove('ev-docked');
    evPanel.style.top = '';
    evPanel.style.maxHeight = '';
    evPanel.style.removeProperty('--ev-left');
    return;
  }
  // BH-64: on desktop the EVENTS panel docks on the left, directly under NAVBALL (and the SIM HUD card when it is open),
  // so it never covers the telemetry charts on the right or the MAX Q banner in the centre.
  evPanel.classList.add('ev-docked');
  const topPx = headerBottomPx();
  let left = 16, top = topPx;
  const nav = $('v10-navball');
  if (nav && isElementVisuallyShown(nav)) {
    const b = baseRect(nav);
    left = Math.round(b.left);
    top = Math.max(top, Math.ceil(b.bottom) + 10);
  }
  const shc = $('sh-card'), shw = $('sim-hud');
  if (shc && shw && shw.classList.contains('on') && isElementVisuallyShown(shc)) {
    top = Math.max(top, Math.ceil(shc.getBoundingClientRect().bottom) + 10);
  }
  const deck = $('deck');
  const deckTop = deck && isElementVisuallyShown(deck) ? Math.floor(deck.getBoundingClientRect().top) : window.innerHeight - 96;
  evPanel.style.setProperty('--ev-left', left + 'px');
  evPanel.style.top = top + 'px';
  evPanel.style.maxHeight = Math.max(150, Math.min(Math.round(window.innerHeight * 0.68), deckTop - 12 - top)) + 'px';
}

function closeEvPanel() {
  if (!evPanel) return;
  evPanel.hidden = true;
  window.dispatchEvent(new CustomEvent('fr:panel-layout'));
  const b = $('btn-events');
  if (b) b.classList.remove('on');
  syncSheetState();
}

function ensureEvPanel() {
  if (evPanel) return;
  const btn = document.createElement('button');
  btn.id = 'btn-events';
  btn.className = 'btn';
  btn.type = 'button';
  btn.title = 'Event details';
  btn.textContent = 'EVENTS';
  const bar = $('topbar');
  if (bar) bar.insertBefore(btn, $('btn-more') || $('btn-info'));
  evPanel = document.createElement('div');
  evPanel.className = 'ev-panel';
  evPanel.hidden = true;
  const head = document.createElement('div');
  head.className = 'ev-head';
  const headTitle = document.createElement('span');
  headTitle.className = 'ev-head-title';
  const closeBtn = document.createElement('button');
  closeBtn.type = 'button';
  closeBtn.className = 'ev-close';
  closeBtn.setAttribute('aria-label', 'Close events');
  closeBtn.innerHTML = '&times;';
  closeBtn.addEventListener('click', (e) => { e.stopPropagation(); closeEvPanel(); });
  head.appendChild(headTitle);
  head.appendChild(closeBtn);
  headTitle.style.flex = '1';
  const list = document.createElement('div');
  list.className = 'ev-list';
  const info = document.createElement('div');
  info.className = 'ev-info';
  evPanel.appendChild(head);
  evPanel.appendChild(list);
  evPanel.appendChild(info);
  $('app').appendChild(evPanel);
  registerPanel({ name: 'EVENTS', el: evPanel, head, before: closeBtn });
  btn.addEventListener('click', (e) => {
    e.stopPropagation();
    const opening = evPanel.hidden;
    if (opening && isMobileViewport() && proofApi) proofApi.close();
    if (opening) { closeProvPanel(); closeExportPanel(); closeImageryPanel(); closeMorePanel(); window.dispatchEvent(new CustomEvent('fr:close-sheets')); }
    evPanel.hidden = !opening;
    btn.classList.toggle('on', opening);
    if (opening) positionEvPanel();
    syncSheetState();
    window.dispatchEvent(new CustomEvent('fr:panel-layout'));
  });
  document.addEventListener('click', (e) => {
    if (!evPanel || evPanel.hidden) return;
    if (!isMobileViewport()) return;   // BH-64: the docked desktop panel stays open until closed with x, EVENTS or Esc
    if (evPanel.contains(e.target) || e.target === btn || (e.target.closest && e.target.closest('#btn-events'))) return;
    closeEvPanel();
  });
}

function renderEvPanel() {
  if (!evPanel) return;
  const F = S.flight;
  const [head, list, info] = evPanel.children;
  const headTitle = head.querySelector('.ev-head-title') || head;
  headTitle.textContent = 'EVENTS' + (F && !F.insights ? ' (no insights file)' : '');
  list.textContent = '';
  info.textContent = '';
  const items = evItems();
  items.forEach((it, i) => {
    const d = eventInfo(it.ev, it.ins);
    const b = document.createElement('button');
    b.type = 'button';
    b.className = 'ev-item' + (i === S.evSel ? ' sel' : '');
    const a = document.createElement('span');
    a.style.color = it.color;
    a.textContent = d.title + (it.ev.vehicle ? ' (' + (DISPLAY[it.ev.vehicle] || it.ev.vehicle) + ')' : '');
    const c = document.createElement('span');
    c.textContent = d.lines[0];
    b.appendChild(a);
    b.appendChild(c);
    b.addEventListener('click', () => { S.evSel = S.evSel === i ? -1 : i; renderEvPanel(); });
    list.appendChild(b);
    if (i === S.evSel) {
      const t = document.createElement('div');
      t.className = 'ev-title';
      t.textContent = a.textContent;
      info.appendChild(t);
      for (const line of d.lines) {
        const l = document.createElement('div');
        l.textContent = line;
        info.appendChild(l);
      }
    }
  });
}

async function loadInsights(entry, F, token) {
  if (F && F.meta && F.meta.data_source_type === 'nasa_flight_report') {
    F.insights = null;
    renderEvPanel();
    return;
  }
  let ins = null;
  try {
    const stem = String(entry.file).replace(/\.json$/, '');
    const doc = await fetchJSON('data/' + stem + '.insights.json');
    if (doc && doc.schema === INSIGHTS_SCHEMA && Array.isArray(doc.events)) ins = doc;
  } catch (e) { ins = null; }      // optional sidecar: keep going without it
  if (token !== S.loadToken || S.flight !== F) return;
  F.insights = ins;
  renderEvPanel();
}

// ---------------------------------------------------------------- v4 viewer tools

async function copyText(text) {
  try {
    if (navigator.clipboard && navigator.clipboard.writeText) {
      await navigator.clipboard.writeText(text);
      return true;
    }
  } catch (e) { /* fall through to execCommand */ }
  try {
    const ta = document.createElement('textarea');
    ta.value = text;
    ta.setAttribute('readonly', '');
    ta.style.position = 'fixed';
    ta.style.left = '-9999px';
    document.body.appendChild(ta);
    ta.select();
    const ok = document.execCommand('copy');
    document.body.removeChild(ta);
    return !!ok;
  } catch (e) {
    return false;
  }
}

function triggerDownload(filename, content, mime) {
  const blob = content instanceof Blob ? content : new Blob([content], { type: mime });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
  setTimeout(() => URL.revokeObjectURL(url), 1500);
}

function csvCell(v) {
  if (v === null || v === undefined || (typeof v === 'number' && !isFinite(v))) return '';
  const s = String(v);
  if (s.includes(',') || s.includes('"') || s.includes('\n') || s.includes('\r')) {
    return '"' + s.replace(/"/g, '""') + '"';
  }
  return s;
}

// BH-110: video_t_s = source webcast video timestamp (seconds) that Proof Mode seeks to at mission time t
// (fine-tune offset at its default 0). Same segment rule as segOffsetForReplay in proof.js.
const proofManifestCache = new Map();
function loadProofManifest(id) {
  if (!id || S.isLocalCsv) return Promise.resolve(null);
  if (proofManifestCache.has(id)) return proofManifestCache.get(id);
  // Only flights listed in verify/index.json have a manifest; skip the request otherwise (no 404 noise).
  if (!proofManifestCache.has('__index')) {
    proofManifestCache.set('__index', fetch('verify/index.json', { cache: 'no-cache' })
      .then((r) => (r.ok ? r.json() : null))
      .then((idx) => new Set(((idx && idx.flights) || []).map((f) => f.flight_id)))
      .catch(() => new Set()));
  }
  const p = proofManifestCache.get('__index').then((ids) => (ids.has(id)
    ? fetch('verify/' + encodeURIComponent(id) + '.json', { cache: 'no-cache' }).then((r) => (r.ok ? r.json() : null)).catch(() => null)
    : null));
  proofManifestCache.set(id, p);
  return p;
}
function segOffsetForMissionT(segs, t) {
  const good = segs.filter((s) => s && isNum(s.offset));
  if (!good.length) return null;
  for (let i = good.length - 1; i >= 0; i--) {
    if (isNum(good[i].mt0) && t >= good[i].mt0) return good[i].offset;
  }
  return good[0].offset;
}
function videoOffsetForT(F, man, t) {
  const meta = (F && F.meta) || {};
  if (meta.isLocalCsv || S.isLocalCsv) return null;
  const src = String(meta.source_url || '');
  const webcast = !!((man && man.youtube_video_id) || src.includes('youtube.com') || src.includes('youtu.be'));
  if (meta.data_source_type === 'nasa_flight_report' && !webcast) return null;
  if (man) {
    if (Array.isArray(man.timebase_segments) && man.timebase_segments.length) {
      const off = segOffsetForMissionT(man.timebase_segments, t);
      if (isNum(off)) return off;
    }
    if (isNum(man.t0_video_s)) return man.t0_video_s;
  }
  const tb = meta.timebase;
  if (tb && Array.isArray(tb.segments) && tb.segments.length) {
    const off = segOffsetForMissionT(tb.segments, t);
    if (isNum(off)) return off;
  }
  return isNum(meta.clock_offset_s) ? meta.clock_offset_s : null;
}
function fmtVideoT(v) {
  const r = Math.round(v * 1000) / 1000;
  return String(r);
}
function videoTsCell(F, man, t) {
  if (!isNum(t)) return '';
  const off = videoOffsetForT(F, man, t);
  return isNum(off) ? fmtVideoT(t + off) : '';
}

function buildFlightCsv(F, man) {
  if (!F) return '';
  const lines = [];
  lines.push('t_s,stage,speed_kmh,alt_km,proper_g,q_kpa,tainted,provenance,video_t_s');
  for (const v of F.vehicles) {
    const d = v.d || {};
    const t = d.t || [];
    const sp = d.speed_kmh || [];
    const al = d.alt_km || [];
    const pg = d.proper_g || d.g_load || [];
    const qq = d.q_kpa || [];
    const as = d.alt_status || [];
    const ss = d.speed_status || [];
    for (let i = 0; i < t.length; i++) {
      const sSt = ss[i] || 'missing';
      const aSt = as[i] || 'missing';
      const tainted = (sSt !== 'read' || aSt !== 'read' || pg[i] == null || qq[i] == null) ? 1 : 0;
      const prov = 'speed:' + sSt + ';alt:' + aSt;
      lines.push([
        t[i], v.id, sp[i], al[i], pg[i], qq[i], tainted, prov, videoTsCell(F, man || null, t[i]),
      ].map(csvCell).join(','));
    }
  }
  return lines.join('\r\n') + '\r\n';
}

function buildCitation(F) {
  const id = F ? F.name : 'unknown';
  const title = F ? F.title : 'Flight Replay';
  const url = 'https://flightreplay.org/?flight=' + encodeURIComponent(id);
  const year = 2026;
  const accessed = new Date().toISOString().slice(0, 10);
  const plain = 'Hill, E. (' + year + '). Flight Replay v1.2: ' + title + ' [Public Launch Telemetry, CC-BY-4.0]. ' + url + ' (Accessed ' + accessed + ').';
  const bib = '@misc{flightreplay_' + id.replace(/[^a-zA-Z0-9_]/g, '_') + ',\n' +
    '  author = {Hill, Erik},\n' +
    '  title = {Flight Replay v1.2: ' + title.replace(/[{}]/g, '') + '},\n' +
    '  year = {' + year + '},\n' +
    '  howpublished = {\\url{' + url + '}},\n' +
    '  note = {Accessed ' + accessed + '; telemetry data CC-BY-4.0, code MIT. Inspired by shahar603 SpaceXtract and Telemetry-Data; independently extracted from public launch webcasts and NASA flight reports; launch UTC timestamps by Jonathan McDowell, GCAT (CC-BY-4.0). Not affiliated with any launch provider.}\n' +
    '}';
  return plain + '\n\n' + bib;
}

// 1. Share this moment
async function shareMoment() {
  const F = S.flight;
  if (!F) return;
  if (S.isLocalCsv) {
    hud.notice('LOCAL CSV REPLAY', 'Switch to a catalog flight to copy a deep link', '#ffb03a', S.wall);
    return;
  }
  const tSec = Math.round(S.t);
  let url = 'https://flightreplay.org/?flight=' + encodeURIComponent(F.name) +
    '&t=' + encodeURIComponent(String(tSec)) +
    '&cam=' + encodeURIComponent(S.camMode);
  if (F.catchLeg) url += '&leg=catch';
  if (S.analysisMode) url += '&mode=analysis';
  else if (S.imageryMode === 'blue') url += '&imagery=blue';
  window.__fr.lastShareUrl = url;
  await copyText(url);
  hud.notice('COPIED LINK', fmtClock(tSec, false) + ' (' + S.camMode + ')', '#54c7ff', S.wall);
}

// 2. Clickable verification badge provenance popover
function positionProvPanel() {
  if (!provPanel || provPanel.hidden) return;
  if (isMobileViewport()) {
    provPanel.style.top = '';
    provPanel.style.maxHeight = '';
    return;
  }
  const topPx = headerBottomPx();
  provPanel.style.top = topPx + 'px';
  const avail = Math.max(180, window.innerHeight - topPx - 96);
  provPanel.style.maxHeight = Math.min(Math.round(window.innerHeight * 0.68), avail) + 'px';
}

function closeProvPanel() {
  if (!provPanel) return;
  provPanel.hidden = true;
  const ab = $('anomaly-badge');
  if (ab) ab.setAttribute('aria-expanded', 'false');
  syncSheetState();
}

const EXPLAIN_KEY = {
  meco: 'MECO', seco: 'SECO', max_q: 'Max Q', peak_speed: 'peak speed', apogee: 'apogee',
  stage_sep: 'stage separation', liftoff: 'liftoff',
};
function explainName(k) {
  return EXPLAIN_KEY[k] || String(k || 'event').replace(/_/g, ' ');
}
function explainList(arr) {
  const u = Array.from(new Set(arr));
  if (u.length <= 1) return u.join('');
  return u.slice(0, -1).join(', ') + ' and ' + u[u.length - 1];
}

// Plain-language explanation of the anomaly-check status, built only from the loaded anomaly record.
function explainAnomalyStatus(an, flags, inc, F) {
  const out = [];
  if (an.status === 'local_csv') {
    out.push('This replay was loaded from a CSV file in your browser. It was not compared against the published flights, so it carries no verification status.');
    return out;
  }
// R6FIX BEGIN w03-explain ICBpZiAoYW4uc3RhdHVzID09PSAndW5hdmFpbGFibGUnKSB7CiAgICBvdXQucHVzaCgnVGhpcyBmbGlnaHQgd2FzIG5vdCBjb21wYXJlZCBhZ2FpbnN0IG90aGVyIGZsaWdodHMgb2YgdGhlIHNhbWUgcm9ja2V0IGZhbWlseSwgc28gaXQgaXMgbmVpdGhlciB2ZXJpZmllZCBub3IgZmxhZ2dlZC4gVGhlIHJlcGxheSBudW1iZXJzIGFyZSBzdGlsbCByZWFkIGZyb20gdGhlIHB1YmxpYyB3ZWJjYXN0IG92ZXJsYXkuJyk7CiAgICByZXR1cm4gb3V0OwogIH0K
  if (F && F.meta && F.meta.planned_trajectory) {
    out.push('This replay is built from NASA pre-launch press kit planned trajectory tables, not measured flight telemetry or a public webcast overlay. It is not compared against webcast baselines.');
    if (F.meta.planned_consistency_note) out.push(String(F.meta.planned_consistency_note));
    return out;
  }
  if (F && F.meta && F.meta.data_source_type === 'nasa_flight_report') {
    out.push('This replay is built from published NASA post-flight report tables, not a public webcast overlay. It is not compared against webcast baselines, so it carries no webcast baseline status.');
    return out;
  }
  if (F && F.meta && F.meta.partial_replay) {
    out.push('This is a Partial Replay: webcast telemetry ends early or contains an unfilled blackout gap. Gaps are marked on the timeline and are never interpolated.');
    return out;
  }
  if (an.status === 'unavailable') {
    out.push('This flight was not compared against other flights of the same rocket family, so it is neither verified nor flagged. The replay numbers are read from the public webcast overlay.');
    return out;
  }
// R6FIX END w03-explain
  const nCmp = isNum(an.n_event_compared) ? an.n_event_compared : null;
  if (flags.length) {
    const details = flags.map((fl) => {
      const label = explainName(fl.key || fl.metric || fl.kind || 'measurement') + (fl.vehicle ? ' (' + fl.vehicle + ')' : '');
      const val = isNum(fl.delta) ? fl.delta : (isNum(fl.diff) ? fl.diff : (isNum(fl.z) ? fl.z : null));
      const unit = fl.unit ? ' ' + fl.unit : (isNum(fl.z) && !isNum(fl.delta) && !isNum(fl.diff) ? ' sigma' : '');
      if (val !== null) {
        const rounded = Number(val.toFixed(2));
        return label + ': ' + (rounded > 0 ? '+' : '') + rounded + unit;
      }
      return label;
    });
    out.push(flags.length + ' measurement(s) differ from comparable flights of the same rocket family (' + details.join('; ') + '). This is a data and trajectory flag, not a statement that the mission failed.');
// R8FIX BEGIN y05-status-panel ICB9IGVsc2UgaWYgKGluYy5sZW5ndGgpIHsKICAgIG91dC5wdXNoKCdOb3RoaW5nIGxvb2tlZCB3cm9uZzogbm8gbWVhc3VyZW1lbnQgd2FzIGZsYWdnZWQgYXMgZGlmZmVyZW50IGZyb20gY29tcGFyYWJsZSBmbGlnaHRzLicgKwogICAgICAobkNtcCAhPSBudWxsID8gJyAnICsgbkNtcCArICcgZXZlbnQgY29tcGFyaXNvbihzKSB3ZXJlIGNvbXBsZXRlZC4nIDogJycpKTsKICB9IGVsc2UgewogICAgb3V0LnB1c2goJ0V2ZXJ5IGJhc2VsaW5lIGNoZWNrIHJhbiBhbmQgbm9uZSBmb3VuZCBhIGRpZmZlcmVuY2UgZnJvbSBjb21wYXJhYmxlIGZsaWdodHMgb2YgdGhlIHNhbWUgcm9ja2V0IGZhbWlseS4nKTsKICB9Cg==
  } else {
    const pg = F && F.meta && F.meta.physics_gate;
    const rejTot = pg && isNum(pg.rejected_total) ? pg.rejected_total : 0;
    if (rejTot > 0) {
      const parts = [];
      if (pg.rejected_alt > 0) parts.push(pg.rejected_alt + ' altitude');
      if (pg.rejected_speed > 0) parts.push(pg.rejected_speed + ' speed');
      out.push(rejTot + ' impossible telemetry reading' + (rejTot === 1 ? '' : 's') + ' rejected by the physics gate' +
        (parts.length ? ' (' + parts.join(', ') + ')' : '') + ' and blanked as missing.' +
        (nCmp != null ? ' No remaining measurement was flagged across ' + nCmp + ' event comparison(s).' : ''));
    } else if (inc.length) {
      out.push('Nothing looked wrong: no measurement was flagged as different from comparable flights.' +
        (nCmp != null ? ' ' + nCmp + ' event comparison(s) were completed.' : ''));
    } else {
      out.push('Every baseline check ran and none found a difference from comparable flights of the same rocket family.');
    }
  }
// R8FIX END y05-status-panel
  if (inc.length) {
    const ev = inc.filter((x) => x && x.kind === 'event');
    const pr = inc.filter((x) => x && x.kind === 'profile');
    const other = inc.length - ev.length - pr.length;
    const lines = [];
    if (ev.length) {
      const names = ev.map((x) => explainName(x.key) + (x.vehicle ? ' (' + x.vehicle + ')' : ''));
      lines.push(explainList(names) + ': the overlay data only gives a lower bound or has too few comparable flights, so no fair comparison is possible.');
    }
    for (const x of pr) {
      const q = x.quantity === 'alt_km' ? 'altitude' : String(x.quantity || 'profile').replace(/_/g, ' ');
      const span = isNum(x.t0) && isNum(x.t1) ? ' from ' + fmtClock(x.t0, false) + ' to ' + fmtClock(x.t1, false) : '';
      lines.push((x.vehicle ? x.vehicle + ' ' : '') + q + span + ': partly modelled (filled in) rather than read from the webcast, so it is not checked against other flights.');
    }
    if (other > 0) lines.push(other + ' other check(s) could not be completed.');
    out.push('Not assessed (' + inc.length + ' check' + (inc.length > 1 ? 's' : '') + '): ' + lines.join(' '));
    if (!flags.length) out.push('So this is not a failure and it is not a full pass. It means the data was good enough to show, but not complete enough to call fully verified.');
  }
  return out;
}

function renderProvPanel() {
  if (!provPanel || !S.flight) return;
  const F = S.flight;
  const body = provPanel.querySelector('.prov-body');
  if (!body) return;

  const an = F.anomalies || { status: 'unavailable', flags: [], incomplete: [] };
  const allFlags = Array.isArray(an.flags) ? an.flags : [];
  const flags = allFlags.filter(f => f && (f.n || 0) >= 5);
  const lowFlags = allFlags.filter(f => f && (f.n || 0) < 5);
  let inc = Array.isArray(an.incomplete) ? an.incomplete : [];
  // U-07: a listed span that lies entirely outside the vehicle's own data is not part of this flight
  const incInFlight = inc.filter((x) => {
    if (x && x.vehicle && F.byId && F.byId[x.vehicle] && isNum(x.t0) && isNum(x.t1)) {
      const vv = F.byId[x.vehicle];
      if (isNum(vv.t1) && x.t0 > vv.t1) return false;
      if (isNum(vv.t0) && x.t1 < vv.t0) return false;
    }
    return true;
  });
  inc = incInFlight;
  const isSingleFlight = (F.family === 'electron' || F.family === 'newglenn');
// R6FIX BEGIN w03-status-label ICBsZXQgc3RhdHVzTGFiZWwgPSAnVkVSSUZJRUQnOwogIGlmIChhbi5zdGF0dXMgPT09ICdsb2NhbF9jc3YnKSBzdGF0dXNMYWJlbCA9ICdMT0NBTCBDU1YgUkVQTEFZJzsKICBlbHNlIGlmIChhbi5zdGF0dXMgPT09ICd1bmF2YWlsYWJsZScpIHN0YXR1c0xhYmVsID0gJ05PVCBGVUxMWSBBU1NFU1NFRCc7CiAgZWxzZSBpZiAoZmxhZ3MubGVuZ3RoKSBzdGF0dXNMYWJlbCA9ICdGTEFHR0VEICgnICsgZmxhZ3MubGVuZ3RoICsgJyknOwogIGVsc2UgaWYgKGluYy5sZW5ndGggfHwgbG93RmxhZ3MubGVuZ3RoIHx8IGlzU2luZ2xlRmxpZ2h0KSBzdGF0dXNMYWJlbCA9ICdOT1QgRlVMTFkgQVNTRVNTRUQnOwo=
  let statusLabel = 'VERIFIED';
  if (F && F.meta && F.meta.planned_trajectory) statusLabel = 'NASA PLANNED TRAJECTORY';
  else if (F && F.meta && F.meta.data_source_type === 'nasa_flight_report') statusLabel = 'NASA FLIGHT REPORT';
  else if (F && F.meta && F.meta.partial_replay) statusLabel = 'PARTIAL REPLAY';
  else if (an.status === 'local_csv') statusLabel = 'LOCAL CSV REPLAY';
  else if (an.status === 'unavailable' || an.ok === false || (!flags.length && !inc.length && (!isNum(an.n_event_compared) || an.n_event_compared <= 0))) statusLabel = 'NOT FULLY ASSESSED';
  else if (flags.length) statusLabel = 'FLAGGED (' + flags.length + ')';
  else if (inc.length || lowFlags.length || isSingleFlight) statusLabel = 'NOT FULLY ASSESSED';
// R6FIX END w03-status-label

  // Compute exact sample counts from loaded vehicle data (no fabricated metrics)
  let totalSamples = 0, readAlt = 0, modelAlt = 0, readSp = 0;
  for (const v of F.vehicles) {
    totalSamples += v.n;
    const as = v.d.alt_status || [];
    const ss = v.d.speed_status || [];
    const al = v.d.alt_km || [];
    const sp = v.d.speed_kmh || [];
    for (let i = 0; i < v.n; i++) {
      if (as[i] === 'model') modelAlt++;
      else if (isNum(al[i]) && (!as.length || as[i] === 'read')) readAlt++;
      if (isNum(sp[i]) && (!ss.length || ss[i] === 'read')) readSp++;
    }
  }
  const coveragePct = totalSamples > 0 ? Math.round((readAlt / totalSamples) * 100) : 0;
  const meta = F.meta || {};
  const tb = meta.timebase || null;
  const tbClocked = tb && Array.isArray(tb.segments)
    ? tb.segments.reduce((acc, seg) => acc + (isNum(seg.n_clock) ? seg.n_clock : 0), 0)
    : null;

  body.textContent = '';

  // BH-66: plain-language "what this means" block first, so tapping the status badge answers the question directly
  const explainParas = explainAnomalyStatus(an, flags, inc, F);
  if (explainParas.length) {
    const ex = document.createElement('div');
    ex.className = 'prov-explain';
    ex.setAttribute('data-status', statusLabel);
    const eh = document.createElement('div');
    eh.className = 'prov-explain-h';
    eh.textContent = 'WHAT "' + statusLabel + '" MEANS';
    ex.appendChild(eh);
    for (const para of explainParas) {
      const pp = document.createElement('p');
      pp.textContent = para;
      ex.appendChild(pp);
    }
    body.appendChild(ex);
  }

  const grid = document.createElement('div');
  grid.className = 'prov-grid';
  const addStat = (label, val) => {
    const cell = document.createElement('div');
    cell.className = 'prov-stat';
    const l = document.createElement('span');
    l.className = 'prov-stat-l';
    l.textContent = label;
    const v = document.createElement('span');
    v.className = 'prov-stat-v';
    v.textContent = val;
    cell.appendChild(l);
    cell.appendChild(v);
    grid.appendChild(cell);
  };
  addStat('STATUS', statusLabel);
  addStat('DURATION', fmtClock(F.tEnd, false));
  addStat('SAMPLES', fmtInt(totalSamples) + ' (' + coveragePct + '% read alt)');
  if (meta.isLocalCsv && meta.csvStats) {
    addStat('CSV UNITS', meta.csvStats.altUnit + ', ' + meta.csvStats.velUnit);
  } else if (isNum(meta.n_strips)) {
    addStat('OCR STRIPS', fmtInt(meta.n_strips) + (tbClocked != null ? ' (' + fmtInt(tbClocked) + ' clocked)' : ''));
  } else {
    addStat('SPEED SAMPLES', fmtInt(readSp) + ' read');
  }
  body.appendChild(grid);

  // Verified milestones
  if (F.events && F.events.length) {
    const sec = document.createElement('div');
    sec.className = 'prov-sec';
    const sh = document.createElement('div');
    sh.className = 'prov-sec-h';
    sh.textContent = 'KEY MILESTONES';
    sec.appendChild(sh);
    const ul = document.createElement('ul');
    ul.className = 'prov-list';
    for (const ev of F.events.slice(0, 8)) {
      const li = document.createElement('li');
      li.textContent = ev.label + ' at ' + fmtClock(ev.t, false) + (ev.valueText ? ' (' + ev.valueText + ')' : '');
      ul.appendChild(li);
    }
    sec.appendChild(ul);
    body.appendChild(sec);
  }

  // Physics & consistency checks
  const notes = [];
  if (an.status === 'local_csv') {
    notes.push('Local file: ' + String(meta.sourceFile || 'CSV') + '. Parsed in browser with standard atmosphere Q and kinematic G.');
  } else {
    if (flags.length) {
    const _fDesc = flags.map(f => {
      const lbl = (f.key || f.quantity || 'metric').replace(/_/g, ' ');
      const sz = f.deviation != null ? (Number(f.deviation).toFixed(1) + ' s') : (f.max_abs_deviation != null ? Number(f.max_abs_deviation).toFixed(1) : '');
      return lbl + (sz ? ' (' + sz + ')' : '');
    }).join(', ');
    notes.push(flags.length + ' baseline deviation flag(s): ' + _fDesc + '.');
  }
    else if (an.status !== 'unavailable') notes.push('0 baseline deviation flags.');
    if (inc.length) notes.push(inc.length + ' baseline check(s) not assessed due to coverage or baseline size.');
    if (F.fills && F.fills.length) notes.push(F.fills.length + ' modelled altitude span(s) (' + fmtInt(modelAlt) + ' samples).');
    if (tb && Array.isArray(tb.warnings) && tb.warnings.length) {
      notes.push('Timebase warning: ' + String(tb.warnings[0]));
    }
  }
  if (notes.length) {
    const sec = document.createElement('div');
    sec.className = 'prov-sec';
    const sh = document.createElement('div');
    sh.className = 'prov-sec-h';
    sh.textContent = 'PHYSICS & CONSISTENCY';
    sec.appendChild(sh);
    const ul = document.createElement('ul');
    ul.className = 'prov-list';
    for (const n of notes) {
      const li = document.createElement('li');
      li.textContent = n;
      ul.appendChild(li);
    }
    sec.appendChild(ul);
    body.appendChild(sec);
  }

  const foot = document.createElement('div');
  foot.className = 'prov-note';
  foot.textContent = 'Independent open-telemetry project, not affiliated with or endorsed by SpaceX, Rocket Lab, Blue Origin, ULA, or NASA. Inspired by shahar603\'s SpaceXtract and Telemetry-Data; launch timestamps cross-checked with GCAT.';
  body.appendChild(foot);
}

function ensureProvPanel() {
  if (provPanel) return;
  provPanel = document.createElement('div');
  provPanel.id = 'prov-panel';
  provPanel.id = 'prov-panel'; provPanel.className = 'prov-panel';
  provPanel.setAttribute('role', 'dialog');
  provPanel.setAttribute('aria-label', 'Verification provenance');
  provPanel.hidden = true;
  const head = document.createElement('div');
  head.className = 'prov-head';
  const title = document.createElement('span');
  title.className = 'prov-head-title';
  title.textContent = 'VERIFICATION PROVENANCE';
  const closeBtn = document.createElement('button');
  closeBtn.type = 'button';
  closeBtn.className = 'prov-close';
  closeBtn.setAttribute('aria-label', 'Close provenance');
  closeBtn.innerHTML = '&times;';
  closeBtn.addEventListener('click', (e) => { e.stopPropagation(); closeProvPanel(); });
  head.appendChild(title);
  head.appendChild(closeBtn);
  const body = document.createElement('div');
  body.className = 'prov-body';
  provPanel.appendChild(head);
  provPanel.appendChild(body);
  $('app').appendChild(provPanel);

  document.addEventListener('click', (e) => {
    const ab = $('anomaly-badge');
    if (ab && (e.target === ab || (e.target.closest && e.target.closest('#anomaly-badge')))) {
      e.stopPropagation();
      const opening = provPanel.hidden;
      if (opening) {
        closeEvPanel();
        closeExportPanel();
        closeImageryPanel();
        renderProvPanel();
      }
      provPanel.hidden = !opening;
      ab.setAttribute('aria-expanded', opening ? 'true' : 'false');
      if (opening) positionProvPanel(); syncSheetState();
      return;
    }
    if (!provPanel.hidden && !provPanel.contains(e.target)) {
      closeProvPanel();
    }
  });
}

// 3. Export dropdown (CSV, JSON, Citation, Load Local CSV)
function positionExportPanel() {
  if (!exportPanel || exportPanel.hidden) return;
  if (isMobileViewport()) {
    exportPanel.style.top = '';
    exportPanel.style.left = '';
    exportPanel.style.right = '';
    return;
  }
  const topPx = headerBottomPx();
  exportPanel.style.top = topPx + 'px';
  const btn = $('btn-export');
  if (btn) {
    const br = btn.getBoundingClientRect();
    const w = exportPanel.offsetWidth || 230;
    const left = clamp(br.right - w, 8, Math.max(8, window.innerWidth - w - 8));
    exportPanel.style.left = Math.round(left) + 'px';
    exportPanel.style.right = 'auto';
  }
}

function closeExportPanel() {
  if (!exportPanel) return;
  exportPanel.hidden = true;
  const btn = $('btn-export');
  if (btn) {
    btn.classList.remove('on');
    btn.setAttribute('aria-expanded', 'false');
  }
  syncSheetState();
}

function ensureExportPanel() {
  if (exportPanel) return;
  const btn = $('btn-export');
  if (!btn) return;
  exportPanel = document.createElement('div');
  exportPanel.id = 'export-panel';
  exportPanel.id = 'export-panel'; exportPanel.className = 'export-panel';
  exportPanel.setAttribute('role', 'menu');
  exportPanel.hidden = true;

  const head = document.createElement('div');
  head.className = 'export-head';
  const title = document.createElement('span');
  title.textContent = 'EXPORT / DATA';
  const closeBtn = document.createElement('button');
  closeBtn.type = 'button';
  closeBtn.className = 'prov-close';
  closeBtn.setAttribute('aria-label', 'Close export menu');
  closeBtn.innerHTML = '&times;';
  closeBtn.addEventListener('click', (e) => { e.stopPropagation(); closeExportPanel(); });
  head.appendChild(title);
  head.appendChild(closeBtn);
  exportPanel.appendChild(head);

  const addItem = (id, label, sub, handler) => {
    const b = document.createElement('button');
    b.id = id;
    b.type = 'button';
    b.className = 'export-item';
    b.setAttribute('role', 'menuitem');
    b.innerHTML = '<span>' + label + '</span><small>' + sub + '</small>';
    b.addEventListener('click', (e) => {
      e.stopPropagation();
      closeExportPanel();
      handler();
    });
    exportPanel.appendChild(b);
  };

  addItem('exp-csv', 'Download CSV', 'RFC-4180 telemetry table', () => {
    const F = S.flight;
    if (!F) return;
    loadProofManifest(S.isLocalCsv ? null : F.name).then((man) => {
      const csv = buildFlightCsv(F, man);
      triggerDownload('flight-replay_' + F.name + '.csv', csv, 'text/csv;charset=utf-8');
      hud.notice('CSV DOWNLOADED', 'flight-replay_' + F.name + '.csv', '#6df2b4', S.wall);
    });
    return;
  });

  addItem('exp-json', 'Download JSON', 'Flight telemetry JSON payload', () => {
    const F = S.flight;
    if (!F) return;
    const payload = JSON.stringify(F.raw || {}, null, 2);
    triggerDownload('flight-replay_' + F.name + '.json', payload, 'application/json;charset=utf-8');
    hud.notice('JSON DOWNLOADED', 'flight-replay_' + F.name + '.json', '#6df2b4', S.wall);
  });

  addItem('exp-cite', 'Copy Citation', 'Plain text + BibTeX (v1.2)', async () => {
    const F = S.flight;
    if (!F) return;
    const cite = buildCitation(F);
    window.__fr.lastCitation = cite;
    await copyText(cite);
    hud.notice('CITATION COPIED', 'Flight Replay v1.2 (' + F.name + ')', '#54c7ff', S.wall);
  });

  addItem('exp-load-csv', 'Load Local CSV...', 'Replay your own telemetry file', () => {
    const inp = $('csv-file-input');
    if (inp) { inp.value = ''; inp.click(); }
  });

  $('app').appendChild(exportPanel);

  btn.addEventListener('click', (e) => {
    e.stopPropagation();
    const opening = exportPanel.hidden;
    if (opening) { closeEvPanel(); closeProvPanel(); closeImageryPanel(); }
    exportPanel.hidden = !opening;
    btn.classList.toggle('on', opening);
    btn.setAttribute('aria-expanded', opening ? 'true' : 'false');
    if (opening) positionExportPanel(); syncSheetState();
  });

  document.addEventListener('click', (e) => {
    if (!exportPanel || exportPanel.hidden) return;
    if (exportPanel.contains(e.target) || e.target === btn || (e.target.closest && e.target.closest('#btn-export'))) return;
    closeExportPanel();
  });
}

// 3b. Earth Imagery source popover (Offline Multi-Scale default; opt-in online tiles locked OFF for local/private telemetry)
let imageryPanel = null;

function isPrivateLocalTelemetry() {
  const m = S.flight && S.flight.meta;
  if (S.isLocalCsv) return true;
  if (m && (m.isLocalCsv || m.isLocalData || m.isLocalFlight || m.localOnly || m.source === 'local')) return true;
  if (Q.get('local') === '1' || window.__FR_LOCAL_MODE__ === true) return true;
  return false;
}

function positionImageryPanel() {
  if (!imageryPanel || imageryPanel.hidden) return;
  if (isMobileViewport()) {
    imageryPanel.style.top = '';
    imageryPanel.style.left = '';
    imageryPanel.style.right = '';
    return;
  }
  const topPx = headerBottomPx();
  imageryPanel.style.top = topPx + 'px';
  const btn = $('btn-imagery');
  if (btn) {
    const br = btn.getBoundingClientRect();
    const w = imageryPanel.offsetWidth || 310;
    const left = clamp(br.right - w, 8, Math.max(8, window.innerWidth - w - 8));
    imageryPanel.style.left = Math.round(left) + 'px';
    imageryPanel.style.right = 'auto';
  }
}

function closeImageryPanel() {
  if (!imageryPanel) return;
  imageryPanel.hidden = true;
  const btn = $('btn-imagery');
  if (btn) {
    btn.classList.remove('on');
    btn.setAttribute('aria-expanded', 'false');
  }
  syncSheetState();
}

function syncImageryState(opts) {
  const persist = !opts || opts.persist !== false;
  const locked = isPrivateLocalTelemetry();
  if (locked && S.imageryMode !== 'offline' && S.imageryMode !== 'blue') {
    S.imageryMode = 'offline';
  }
  globe.setImageryMode(S.imageryMode, S.customTileUrl, locked);
  if (persist && !S.analysisMode && (S.imageryMode === 'offline' || S.imageryMode === 'blue')) {
    try { localStorage.setItem('fr_imagery_mode', S.imageryMode); } catch (_) {}
  }
  if (!imageryPanel) return;
  const lockBanner = imageryPanel.querySelector('#img-lock-banner');
  if (lockBanner) lockBanner.hidden = !locked;
  const optOff = imageryPanel.querySelector('#img-opt-offline');
  const optBlue = imageryPanel.querySelector('#img-opt-blue');
  const optEox = imageryPanel.querySelector('#img-opt-eox');
  const optCus = imageryPanel.querySelector('#img-opt-custom');
  const customBox = imageryPanel.querySelector('#img-custom-box');
  const customInput = imageryPanel.querySelector('#img-custom-url');
  const applyBtn = imageryPanel.querySelector('#img-custom-apply');
  if (optOff) optOff.classList.toggle('active', S.imageryMode === 'offline');
  if (optBlue) optBlue.classList.toggle('active', S.imageryMode === 'blue');
  if (optEox) {
    optEox.classList.toggle('active', !locked && S.imageryMode === 'eox');
    optEox.disabled = locked;
  }
  if (optCus) {
    optCus.classList.toggle('active', !locked && S.imageryMode === 'custom');
    optCus.disabled = locked;
  }
  if (customInput) customInput.disabled = locked;
  if (applyBtn) applyBtn.disabled = locked;
  if (customBox) customBox.hidden = locked || S.imageryMode !== 'custom';
}

function setImageryMode(mode, opts) {
  const m = String(mode || '').toLowerCase();
  if (m !== 'offline' && m !== 'blue' && m !== 'eox' && m !== 'custom') return false;
  if (isPrivateLocalTelemetry() && m !== 'offline' && m !== 'blue') return false;
  S.imageryMode = m;
  syncImageryState(opts);
  return true;
}

// BH-122: keep the phone Analysis Mode LIVE DATA button in sync, and close the panel view if the panel was closed elsewhere (its x).
let analysisTlmSavedBH122 = null;
function syncAnalysisTlmBH122() {
  const app = $('app'), b = $('analysis-tlm');
  if (!app) return;
  if (app.classList.contains('analysis-tlm-open') && !(app.classList.contains('analysis-mode') && tlm && tlm.isOn())) app.classList.remove('analysis-tlm-open');
  if (b) { const on = app.classList.contains('analysis-tlm-open'); b.classList.toggle('on', on); b.setAttribute('aria-pressed', on ? 'true' : 'false'); }
}
function setAnalysisMode(on, opts) {
  const want = !!on;
  const silent = opts && opts.silent;
  const btn = $('layers-analysis');
  if (want === S.analysisMode) return S.analysisMode;

  if (want) {
    S.analysisSaved = {
      imageryMode: S.imageryMode,
      chartsOpen: S.chartsOpen,
      sky: skyUi && typeof skyUi.getState === 'function' ? skyUi.getState() : null,
    };
    S.analysisMode = true;
    S.imageryMode = 'blue';
    syncImageryState({ persist: false });
    setCharts(true);
    if (skyUi && typeof skyUi.applyState === 'function') {
      skyUi.applyState({
        milkyWay: false,
        layers: {
          nightLights: false,
          plume: false,
          callouts: false,
          trajectory: true,
          events: true,
          cards: true,
          navball: true,
          timeline: true,
        },
      });
    }
    $('app').classList.add('analysis-mode');
    $('app').classList.remove('analysis-tlm-open');
    analysisTlmSavedBH122 = null;
    if (window.innerWidth <= 768 && tlm) { // BH-122: phone Analysis Mode starts with Live Data closed
      analysisTlmSavedBH122 = tlm.isOn();
      if (tlm.isOn()) setTlm(false, false);
    }
    if (btn) {
      btn.classList.add('on');
      btn.setAttribute('aria-pressed', 'true');
    }
    updateHudLayout();
    if (!silent && hud) {
      hud.notice('ANALYSIS MODE ON', 'Telemetry Blue globe, Charts open, visual extras off', '#54c7ff', S.wall);
    }
  } else {
    const saved = S.analysisSaved;
    S.analysisMode = false;
    S.analysisSaved = null;
    if (saved) {
      S.imageryMode = saved.imageryMode || 'offline';
      syncImageryState({ persist: false });
      setCharts(!!saved.chartsOpen);
      if (saved.sky && skyUi && typeof skyUi.applyState === 'function') {
        skyUi.applyState(saved.sky);
      }
    } else {
      S.imageryMode = 'offline';
      syncImageryState({ persist: false });
    }
    $('app').classList.remove('analysis-mode');
    $('app').classList.remove('analysis-tlm-open');
    if (analysisTlmSavedBH122 != null && tlm) { setTlm(analysisTlmSavedBH122, false); analysisTlmSavedBH122 = null; } // BH-122: restore the Live Data state from before phone Analysis Mode
    if (btn) {
      btn.classList.remove('on');
      btn.setAttribute('aria-pressed', 'false');
    }
    updateHudLayout();
    if (!silent && hud) {
      hud.notice('ANALYSIS MODE OFF', 'Previous imagery, layers, and charts restored', '#6df2b4', S.wall);
    }
  }
  return S.analysisMode;
}

function ensureImageryPanel() {
  if (imageryPanel) return;
  const btn = $('btn-imagery');
  if (!btn) return;

  // Load saved custom tile URL only if user previously opted to save it
  try {
    const saved = localStorage.getItem('fr_custom_tile_url');
    if (saved) S.customTileUrl = saved;
  } catch (_) {}

  imageryPanel = document.createElement('div');
  imageryPanel.id = 'imagery-panel';
  imageryPanel.id = 'imagery-panel'; imageryPanel.className = 'imagery-panel';
  imageryPanel.setAttribute('role', 'menu');
  imageryPanel.hidden = true;

  imageryPanel.innerHTML =
    '<div class="export-head"><span>EARTH IMAGERY</span>' +
    '<button type="button" class="prov-close" id="img-close" aria-label="Close imagery menu">&times;</button></div>' +
    '<p class="imagery-note">Offline Multi-Scale is active by default (zero external requests). Online tile modes are opt-in and automatically disabled during private local telemetry sessions.</p>' +
    '<div class="imagery-lock" id="img-lock-banner" hidden>LOCKED OFF: Private local telemetry is loaded. All online tile modes are disabled to guarantee zero external network requests.</div>' +
    '<button type="button" class="imagery-opt active" id="img-opt-offline" role="menuitemradio">' +
      '<span>Offline Multi-Scale (Default)</span>' +
      '<small>8K NASA Blue Marble + 400 km Sentinel-2 + 28 km pad (0 external requests)</small>' +
    '</button>' +
    '<button type="button" class="imagery-opt" id="img-opt-blue" role="menuitemradio">' +
      '<span>Telemetry Blue (Reference Globe)</span>' +
      '<small>Procedural dark-blue engineering globe with no satellite topography (0 external requests)</small>' +
    '</button>' +
    '<button type="button" class="imagery-opt" id="img-opt-eox" role="menuitemradio">' +
      '<span>EOX Sentinel-2 Cloudless (Online, Opt-in)</span>' +
      '<small>Free open CC-BY-4.0 regional tile stream (tiles.maps.eox.at)</small>' +
    '</button>' +
    '<button type="button" class="imagery-opt" id="img-opt-custom" role="menuitemradio">' +
      '<span>Custom Tile URL / API Key (BYO)</span>' +
      '<small>Your own {z}/{x}/{y} raster tile server, Mapbox, or Cesium URL</small>' +
    '</button>' +
    '<div class="imagery-custom-box" id="img-custom-box" hidden>' +
      '<input type="url" class="imagery-custom-input" id="img-custom-url" placeholder="https://tiles.example.com/{z}/{x}/{y}.png?key=..." autocomplete="off" spellcheck="false">' +
      '<div class="imagery-custom-row">' +
        '<label class="imagery-save-lbl"><input type="checkbox" id="img-custom-save"> Remember in browser</label>' +
        '<button type="button" class="imagery-apply-btn" id="img-custom-apply">Apply</button>' +
      '</div>' +
      '<div class="imagery-err" id="img-custom-err" hidden></div>' +
    '</div>';

  $('app').appendChild(imageryPanel);

  const closeBtn = imageryPanel.querySelector('#img-close');
  const optOff = imageryPanel.querySelector('#img-opt-offline');
  const optBlue = imageryPanel.querySelector('#img-opt-blue');
  const optEox = imageryPanel.querySelector('#img-opt-eox');
  const optCus = imageryPanel.querySelector('#img-opt-custom');
  const customBox = imageryPanel.querySelector('#img-custom-box');
  const customInput = imageryPanel.querySelector('#img-custom-url');
  const customSave = imageryPanel.querySelector('#img-custom-save');
  const applyBtn = imageryPanel.querySelector('#img-custom-apply');
  const errEl = imageryPanel.querySelector('#img-custom-err');

  if (S.customTileUrl && customInput) {
    customInput.value = S.customTileUrl;
    if (customSave) customSave.checked = true;
  }

  closeBtn.addEventListener('click', (e) => { e.stopPropagation(); closeImageryPanel(); });

  optOff.addEventListener('click', (e) => {
    e.stopPropagation();
    S.imageryMode = 'offline';
    if (errEl) errEl.hidden = true;
    syncImageryState();
    hud.notice('IMAGERY: OFFLINE MULTI-SCALE', '100% local assets, zero external requests', '#6df2b4', S.wall);
  });

  if (optBlue) {
    optBlue.addEventListener('click', (e) => {
      e.stopPropagation();
      S.imageryMode = 'blue';
      if (errEl) errEl.hidden = true;
      syncImageryState();
      hud.notice('IMAGERY: TELEMETRY BLUE', 'Clean dark-blue reference globe, zero external requests', '#54c7ff', S.wall);
    });
  }

  optEox.addEventListener('click', (e) => {
    e.stopPropagation();
    if (isPrivateLocalTelemetry()) return;
    S.imageryMode = 'eox';
    if (errEl) errEl.hidden = true;
    syncImageryState();
    hud.notice('IMAGERY: EOX SENTINEL-2 (ONLINE)', 'Opt-in CC-BY-4.0 tile stream enabled', '#54c7ff', S.wall);
  });

  optCus.addEventListener('click', (e) => {
    e.stopPropagation();
    if (isPrivateLocalTelemetry()) return;
    if (customBox) customBox.hidden = false;
    if (customInput) customInput.focus();
  });

  applyBtn.addEventListener('click', (e) => {
    e.stopPropagation();
    if (isPrivateLocalTelemetry()) return;
    const url = customInput ? customInput.value.trim() : '';
    const res = globe.setImageryMode('custom', url, false);
    if (!res.ok) {
      if (errEl) { errEl.textContent = res.error; errEl.hidden = false; }
      return;
    }
    if (errEl) errEl.hidden = true;
    S.customTileUrl = url;
    S.imageryMode = 'custom';
    try {
      if (customSave && customSave.checked) localStorage.setItem('fr_custom_tile_url', url);
      else localStorage.removeItem('fr_custom_tile_url');
    } catch (_) {}
    syncImageryState();
    hud.notice('IMAGERY: CUSTOM TILE LAYER', 'Online BYO tile template active', '#54c7ff', S.wall);
  });

  btn.addEventListener('click', (e) => {
    e.stopPropagation();
    const opening = imageryPanel.hidden;
    if (opening) { closeEvPanel(); closeProvPanel(); closeExportPanel(); syncImageryState(); }
    imageryPanel.hidden = !opening;
    btn.classList.toggle('on', opening);
    btn.setAttribute('aria-expanded', opening ? 'true' : 'false');
    if (opening) positionImageryPanel(); syncSheetState();
  });

  document.addEventListener('click', (e) => {
    if (!imageryPanel || imageryPanel.hidden) return;
    if (imageryPanel.contains(e.target) || e.target === btn || (e.target.closest && e.target.closest('#btn-imagery'))) return;
    closeImageryPanel();
  });
}

// 4. Event-jump helper
function jumpEvent(dir) {
  const F = S.flight;
  if (!F || !F.events || !F.events.length) return;
  const evs = F.events;
  let target = null;
  if (dir > 0) {
    target = evs.find((ev) => ev.t > S.t + 0.5) || evs[evs.length - 1];
  } else {
    for (let i = evs.length - 1; i >= 0; i--) {
      if (evs[i].t < S.t - 1.5) { target = evs[i]; break; }
    }
    if (!target) target = evs[0];
  }
  if (!target) return;
  seek(target.t);
  hud.notice(target.title, fmtClock(target.t, false) + (target.valueText ? ' | ' + target.valueText : ''), target.color, S.wall);
}

// 5. Clean PNG Snapshot
function captureSnapshot() {
  const F = S.flight;
  if (!F || !globe) return null;
  const glCanvas = globe.renderNow();
  if (!glCanvas || !glCanvas.width || !glCanvas.height) return null;

  const out = document.createElement('canvas');
  out.width = glCanvas.width;
  out.height = glCanvas.height;
  const ctx = out.getContext('2d');
  ctx.drawImage(glCanvas, 0, 0);

  // Subtle bottom-left telemetry stamp
  const veh = activeVehicle();
  const sp = veh ? veh.sample('speed_kmh', S.t) : null;
  const al = veh ? veh.sample('alt_km', S.t) : null;
  const titleClean = String(F.title || F.name).replace(/\s*\([^)]*\)\s*$/, '');
  const parts = [
    'Flight Replay',
    titleClean,
    fmtClock(S.t, false),
    (isNum(sp) ? fmtInt(Math.round(sp)) + ' km/h' : '-- km/h'),
    (isNum(al) ? al.toFixed(1) + ' km' : '-- km'),
  ];
  const stamp = parts.join(' | ');
  const fontSize = Math.max(12, Math.round(out.width * 0.0125));
  ctx.font = '600 ' + fontSize + 'px ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace';
  const tw = ctx.measureText(stamp).width;
  const padX = Math.round(fontSize * 0.85);
  const padY = Math.round(fontSize * 0.52);
  const boxW = tw + padX * 2;
  const boxH = fontSize + padY * 2;
  const margin = Math.max(14, Math.round(out.width * 0.016));
  const x = margin;
  const y = out.height - margin - boxH;

  ctx.fillStyle = 'rgba(6, 11, 20, 0.72)';
  ctx.fillRect(x, y, boxW, boxH);
  ctx.strokeStyle = 'rgba(130, 190, 255, 0.36)';
  ctx.lineWidth = Math.max(1, Math.round(out.width / 1280));
  ctx.strokeRect(x, y, boxW, boxH);
  ctx.fillStyle = '#eaf3ff';
  ctx.textBaseline = 'middle';
  ctx.fillText(stamp, x + padX, y + boxH / 2);

  const dataUrl = out.toDataURL('image/png');
  window.__fr.lastSnapshotDataUrl = dataUrl;
  const fname = 'flight-replay_' + F.name + '_T' + Math.round(S.t) + '.png';
  const a = document.createElement('a');
  a.href = dataUrl;
  a.download = fname;
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
  hud.notice('SNAPSHOT SAVED', fname, '#6df2b4', S.wall);
  return dataUrl;
}

// 6. Ground track toggle
function setTrackVisible(on) {
  S.trackOn = !!on;
  if (globe) globe.setTrackVisible(S.trackOn);
  const b = $('btn-track');
  if (b) b.classList.toggle('on', S.trackOn);
  const mb = $('more-track');
  if (mb) { mb.classList.toggle('on', S.trackOn); mb.setAttribute('aria-pressed', S.trackOn ? 'true' : 'false'); }
}

// 7. Drag-and-drop CSV replay
function updateExitCsvButton() {
  let btn = $('btn-exit-csv');
  if (S.isLocalCsv) {
    if (!btn) {
      btn = document.createElement('button');
      btn.id = 'btn-exit-csv';
      btn.type = 'button';
      btn.textContent = 'EXIT CSV';
      btn.title = 'Return to catalog flight';
      btn.addEventListener('click', (e) => {
        e.stopPropagation();
        exitLocalCsv();
      });
      const ab = $('anomaly-badge');
      if (ab) ab.insertAdjacentElement('afterend', btn);
    }
    btn.hidden = false;
  } else if (btn) {
    btn.hidden = true;
  }
}

function clearCustomPlotter() {
  S.customPlotter = null;
  const old = document.querySelector('#charts-body .custom-channel-chart');
  if (old) old.remove();
}

function exitLocalCsv() {
  S.isLocalCsv = false;
  showLocalDataBadge(false);
  clearCustomPlotter();
  updateExitCsvButton();
  closeProvPanel();
  const entry = S.prevCatalogEntry || S.index[0];
  if (entry) loadFlight(entry, false);
}

function loadNormalizedLocalFlight(raw, detailText) {
  if (!S.isLocalCsv && S.flight) {
    const cur = S.index.find((e) => e.name === S.flight.name);
    if (cur) S.prevCatalogEntry = cur;
  }
  const meta = raw.meta || {};
  const entry = { name: meta.name || 'local_flight', title: meta.title || 'Local Flight', family: meta.family || 'falcon', file: '' };
  let F;
  try {
    F = buildFlight(raw, entry);
  } catch (e) {
    hud.notice('LOCAL DATA ERROR', e && e.message ? e.message : String(e), '#ff6b6b', S.wall);
    return false;
  }
  S.loadToken++;
  S.isLocalCsv = true;
  S.flight = F;
  S.follow = null;
  S.ended = false;
  S.evSel = -1;
  S.t = F.tStart;
  renderEvPanel();
  globe.setFlight(F);
  globe.setTrackVisible(S.trackOn);
  hud.setFlight(F);
  hud.setExag(S.exag);
  hud.hideEnd();
  charts.setFlight(F);
  S.customPlotter = attachCustomChannelPlotter($('charts-body'), raw);
  S.playing = true;
  hud.setPlaying(true);
  hud.setSpeed(1);
  S.speed = 1;
  applyShift();
  updateExitCsvButton();
  showLocalDataBadge(true, detailText || 'Loaded locally in-tab with zero network upload.');
  syncImageryState();
  closeProvPanel();
  closeExportPanel();
  closeImageryPanel();
  closeEvPanel();
  document.title = F.title + ' - flightreplay';
  return true;
}

function loadLocalCsvText(csvText, fileName) {
  let raw;
  try {
    raw = parseTelemetryCsv(csvText, fileName);
  } catch (e) {
    hud.notice('CSV ERROR', e && e.message ? e.message : String(e), '#ff6b6b', S.wall);
    return false;
  }
  const ok = loadNormalizedLocalFlight(raw, 'Parsed locally in-tab from ' + (raw.meta.sourceFile || 'telemetry.csv'));
  if (ok) {
    hud.notice('LOCAL CSV LOADED', (raw.meta.sourceFile || 'telemetry.csv') + ' (' + raw.meta.csvStats.validRows + ' rows)', '#7ee4ff', S.wall);
  }
  return ok;
}

function bindCsvDrop() {
  const overlay = $('csv-drop-overlay');
  const fileInput = $('csv-file-input');
  let dragDepth = 0;

  const readFileObj = (file) => {
    if (!file) return;
    if (!/\.csv$/i.test(file.name) && file.type && !file.type.includes('csv') && !file.type.includes('text')) {
      hud.notice('CSV ERROR', 'Please drop a .csv telemetry file.', '#ff6b6b', S.wall);
      return;
    }
    const reader = new FileReader();
    reader.onload = () => loadLocalCsvText(String(reader.result || ''), file.name);
    reader.onerror = () => hud.notice('CSV ERROR', 'Could not read file.', '#ff6b6b', S.wall);
    reader.readAsText(file);
  };

  if (fileInput) {
    fileInput.addEventListener('change', () => {
      if (fileInput.files && fileInput.files[0]) readFileObj(fileInput.files[0]);
    });
  }

  window.addEventListener('dragenter', (e) => {
    if (!e.dataTransfer || !Array.from(e.dataTransfer.types || []).includes('Files')) return;
    e.preventDefault();
    dragDepth++;
    if (overlay) overlay.hidden = false;
  });
  window.addEventListener('dragover', (e) => {
    if (!e.dataTransfer || !Array.from(e.dataTransfer.types || []).includes('Files')) return;
    e.preventDefault();
    e.dataTransfer.dropEffect = 'copy';
  });
  window.addEventListener('dragleave', (e) => {
    if (!e.dataTransfer || !Array.from(e.dataTransfer.types || []).includes('Files')) return;
    dragDepth = Math.max(0, dragDepth - 1);
    if (dragDepth === 0 && overlay) overlay.hidden = true;
  });
  window.addEventListener('drop', (e) => {
    dragDepth = 0;
    if (overlay) overlay.hidden = true;
    if (!e.dataTransfer || !e.dataTransfer.files || !e.dataTransfer.files.length) return;
    e.preventDefault();
    readFileObj(e.dataTransfer.files[0]);
  });
}

// ---------------------------------------------------------------- playback

function activeVehicle() {
  const F = S.flight;
  const hasPos = (v) => v && v.sample('lat', S.t) != null;
  // T-03: When the user explicitly selects a vehicle, keep it active even after its telemetry ends so NAVBALL/caption blank instead of showing the other vehicle's data.
// R7FIX BEGIN w16-booster-catch-follow ICBpZiAoUy5mb2xsb3cgJiYgRi5ieUlkW1MuZm9sbG93XSkgcmV0dXJuIEYuYnlJZFtTLmZvbGxvd107Cg==
  if (S.follow && F.byId[S.follow]) return F.byId[S.follow];
  if (F && F.family === 'starship' && F.first && F.ending && F.ending.booster_ending && F.ending.booster_ending.type === 'catch') {
    const ct = F.ending.booster_ending.t;
    if (isNum(ct) && S.t >= ct - 25 && S.t <= ct + 10) return F.first;
  }
// R7FIX END w16-booster-catch-follow
// SHUTTLE ETSEP BEGIN active ICBpZiAoRi51cHBlciAmJiBTLnQgPj0gRi5zdGFnaW5nVCAmJiBoYXNQb3MoRi51cHBlcikpIHJldHVybiBGLnVwcGVyOwo=
  if (F.shuttleEt && F.upper && S.t > F.upper.t1 && S.t <= F.tEnd) return F.upper;
  if (F.upper && S.t >= F.stagingT && hasPos(F.upper)) return F.upper;
// SHUTTLE ETSEP END active
  if (hasPos(F.first)) return F.first;
  if (hasPos(F.upper)) return F.upper;
  return F.first || F.upper || F.vehicles[0];
}

function play() {
  const F = S.flight;
  if (!F) return;
  if (S.ended || S.t >= F.tEnd - 1e-6) seek(F.tStart);
  S.playing = true; S.ended = false;
  hud.hideEnd(); hud.setPlaying(true);
}
function pause() { S.playing = false; if (hud) hud.setPlaying(false); }
function toggle() { if (S.playing) pause(); else play(); }
function seek(t) {
  const F = S.flight;
  if (!F || !isFinite(t)) return;
// ENDINGS BEGIN seek-reset ICBTLnQgPSBjbGFtcCh0LCBGLnRTdGFydCwgRi50RW5kKTsKICBTLmVuZGVkID0gZmFsc2U7CiAgaHVkLmhpZGVFbmQoKTsK
  S.t = clamp(t, F.tStart, F.tEnd);
  S.ended = false;
  if (S.t < F.tEnd - 0.5) {
    S.epilogue = -1; S.endDismissed = false;
    if (S.preEpilogueCam) { const pc = S.preEpilogueCam; S.preEpilogueCam = null; setCamMode(pc, false); }
  }
  hud.hideEnd();
// ENDINGS END seek-reset
  globe.snapCamera();
  if (proofApi && proofApi.onUserSeek) proofApi.onUserSeek(S.t);
}
function restart() { if (S.flight) { seek(S.flight.tStart); play(); } }
function setSpeed(x) {
  x = parseFloat(x);
  if (!isFinite(x) || x <= 0) return;
  S.speed = clamp(x, 0.1, 500);
  hud.setSpeed(S.speed);
}
function setExag(x) {
  S.exag = x; globe.setExag(x); hud.setExag(x);
  const exBadge = $('globe-exag-badge');
  if (exBadge) { if (S.camMode === 'globe') { exBadge.hidden = (Math.abs(S.exag - 1) < 0.05); exBadge.textContent = 'ALT x' + S.exag + ' exaggerated'; } else { exBadge.hidden = false; exBadge.textContent = 'NOT TO SCALE (visual)'; } }
  updateHudLayout();
  positionToasts();
}
function cycleExag() {
  const i = EXAGS.indexOf(S.exag);
  setExag(EXAGS[(i + 1) % EXAGS.length]);
}

const CAM_MODES = ['globe', 'chase', 'onboard', 'pad', 'free'];

function normalizeCam(m) {
  const s = String(m || '').toLowerCase();
  return CAM_MODES.includes(s) ? s : 'globe';
}

function setSimHud(open) {
  S.simHudOpen = !!open;
  if (simHud) simHud.setVisible(S.simHudOpen);
  const b = $('btn-simhud');
  if (b) b.classList.toggle('on', S.simHudOpen);
  requestAnimationFrame(updateHudLayout);
}

function setCamMode(mode, updateUrl) {
  const m = normalizeCam(mode);
  if (updateUrl && proofApi && proofApi.autoCamOff) proofApi.autoCamOff();   // a manual camera choice always wins over AUTO CAM
  S.camMode = m;
  if (globe) globe.setCamMode(m);
  $('app').classList.toggle('sim-mode', m !== 'globe' && m !== 'free');
  $('app').classList.toggle('free-mode', m === 'free');
  if (hud && hud.setFreeHint) hud.setFreeHint(m === 'free');
  if (m === 'free' && hud && hud.setFreeFollow) hud.setFreeFollow(true);
  const exBadge = $('globe-exag-badge');
  if (exBadge) { if (m === 'globe') { exBadge.hidden = (Math.abs(S.exag - 1) < 0.05); exBadge.textContent = 'ALT x' + S.exag + ' exaggerated'; } else { exBadge.hidden = false; exBadge.textContent = 'NOT TO SCALE (visual)'; } }
  updateHudLayout();
  positionToasts();
  const seg = $('cam-seg');
  if (seg) {
    seg.querySelectorAll('button[data-cam]').forEach((b) => {
      b.classList.toggle('on', b.dataset.cam === m);
    });
  }
  if (m === 'globe' || m === 'free') setSimHud(false); else setSimHud(S.simHudOpen);
  if (updateUrl) {
    try {
      const u = new URL(location.href);
      if (m === DEFAULT_CAM) u.searchParams.delete('cam');
      else u.searchParams.set('cam', m);
      history.replaceState(null, '', u);
    } catch (e) { /* ignore */ }
  }
}

function toggleAudio() {
  if (!simAudio) return;
  const on = simAudio.toggle();
  const b = $('btn-audio');
  if (b) {
    b.classList.toggle('on', on);
    b.textContent = on ? 'AUDIO ON' : 'AUDIO OFF';
  }
}

function setFollow(id) {
  S.follow = S.follow === id ? null : id;
  globe.setMode('cine');
  globe.snapCamera();
}
function setCharts(open) {
  S.chartsOpen = !!open;
  $('app').classList.toggle('charts-open', S.chartsOpen);
  hud.setChartsOpen(S.chartsOpen);
  applyShift();
  requestAnimationFrame(updateHudLayout);
}
function applyShift() {
  const w = window.innerWidth, h = window.innerHeight;
  const cw = S.chartsOpen && w >= 1000 ? ($('charts').offsetWidth + 16) / 2 : 0;
  globe.setViewShift(cw, h * 0.06);
}

// All animation time derives from the rAF timestamp passed in here.
// Director glue (Grok Bot): ?capture=1 freezes the clock so a recorder can advance it with
// window.__fr.step(dt) and screenshot each frame, which makes recordings deterministic.
const CAPTURE = Q.get('capture') === '1';
let pendingDt = 0, stepWaiters = [];

function frame(now) {
  requestAnimationFrame(frame);
  const waiters = stepWaiters;
  stepWaiters = [];
  frameBody(now);
  waiters.forEach((r) => r());
}

function frameBody(now) {
  let dt = lastNow === null ? 0 : clamp((now - lastNow) / 1000, 0, 0.1);
  lastNow = now;
  if (CAPTURE) { dt = pendingDt; pendingDt = 0; }
  const F = S.flight;
  if (!F) return;
  S.wall += dt;

  let hold = false;
  if (S.intro >= 0) {
    S.intro += dt;
    hold = S.intro < INTRO_DUR;            // mission clock waits for the camera descent
    if (S.intro > INTRO_DUR + 0.6) S.intro = -1;
  }

  if (S.playing && !hold) {
    const prev = S.t;
    let t = prev + dt * S.speed;
    let done = false;
    if (t >= F.tEnd) { t = F.tEnd; done = true; }
    S.t = t;
    for (const ev of F.events) {
      if (ev.t > prev && ev.t <= t) {
        if (!ev.quiet) { positionToasts(); hud.toast(ev, S.wall); globe.kick(); }
      }
    }
// ENDINGS BEGIN frame-epilogue ICAgIGlmIChkb25lKSB7CiAgICAgIFMucGxheWluZyA9IGZhbHNlOyBTLmVuZGVkID0gdHJ1ZTsKICAgICAgaHVkLnNldFBsYXlpbmcoZmFsc2UpOyBodWQuc2hvd0VuZChGLCBTLndhbGwpOwogICAgfQogIH0KICBpZiAocHJvb2ZBcGkgJiYgcHJvb2ZBcGkuc3luY01hc3RlckNsb2NrKSBwcm9vZkFwaS5zeW5jTWFzdGVyQ2xvY2soKTsKICBjb25zdCBzbmFwID0gewogICAgdDogUy50LCBkdCwgd2FsbDogUy53YWxsLCBwbGF5aW5nOiBTLnBsYXlpbmcsIHNwZWVkOiBTLnNwZWVkLAogICAgYWN0aXZlOiBhY3RpdmVWZWhpY2xlKCksIGZvbGxvdzogUy5mb2xsb3csIGludHJvOiBTLmludHJvLAogIH07Cg==
    if (done) {
      S.playing = false; S.ended = true; S.endDismissed = false;
      if (F.ending) {
        S.epilogue = 0;
        if (F.ending.type === 'orbit' && S.camMode !== 'globe') { S.preEpilogueCam = S.camMode; setCamMode('globe', false); }
      }
      hud.setPlaying(false); hud.showEnd(F, S.wall);
    }
  }
  if (!S.playing && F.ending && S.t >= F.tEnd - 1e-3 && !S.endDismissed) {
    if (S.epilogue < 0) {
      S.ended = true; S.epilogue = 0;
      if (F.ending.type === 'orbit' && S.camMode !== 'globe') { S.preEpilogueCam = S.camMode; setCamMode('globe', false); }
      hud.showEnd(F, S.wall);
    }
  }
  if (S.epilogue >= 0 && S.epilogue < 1) S.epilogue = Math.min(1, S.epilogue + dt / 2.6);
  if (proofApi && proofApi.syncMasterClock) proofApi.syncMasterClock();
  const snap = {
    t: S.t, dt, wall: S.wall, playing: S.playing, speed: S.speed,
    active: activeVehicle(), follow: S.follow, intro: S.intro, epilogue: S.epilogue,
  };
// ENDINGS END frame-epilogue
  globe.update(snap);
  snap.phase = globe.simInfo ? globe.simInfo.phase : null;
  if (skyUi) skyUi.update();
  hud.update(snap);
  if (proofApi) proofApi.tick();
  {
    const zl = !!(globe.zoomLocked && globe.zoomLocked());
    if (zl !== S._zoomLockOn) {
      S._zoomLockOn = zl;
      document.body.classList.toggle('zoom-locked', zl);
      if (zl && globe.clearZoom) globe.clearZoom();   // entering AUTO CAM drops any earlier zoom
    }
  }
  charts.update(S.t);
  if (tlm && tlm.isOn()) tlm.update(S.flight, activeVehicle(), S.t, S.wall);
  if (S.customPlotter) S.customPlotter.update(S.t);
  if (simHud && globe.simInfo) simHud.update(globe.simInfo);
    if (v10Hud && S.flight) v10Hud.update(S.flight, activeVehicle(), S.t, globe.simInfo, S.wall);
  if (simAudio && globe.simInfo) simAudio.update(globe.simInfo);
  if (!S.ready) { S.ready = true; $('app').classList.add('ready'); scheduleCamWarm(); }
}

// BH-105: compile the shader programs of every camera mode shortly after a flight is ready, a few variants per idle slice, so an
// AUTO CAM cut (or a manual camera click) never pays the first-draw shader link hitch. Pure performance work: nothing drawn or stored.
let warmTimer = 0;
function scheduleCamWarm() {
  clearTimeout(warmTimer);
  const token = S.loadToken, F = S.flight;
  if (!F || !globe || !globe.prewarmVariant || Q.get('warm') === '0') return;
  const span = Math.max(1, F.tEnd - F.tStart);
  const at = (f) => F.tStart + span * f;
  const plan = [['pad', F.tStart], ['chase', at(0.02)], ['onboard', at(0.06)], ['globe', at(0.5)],
    ['chase', at(0.15)], ['onboard', at(0.3)], ['chase', at(0.5)], ['onboard', at(0.7)], ['chase', at(0.85)], ['onboard', at(0.95)], ['pad', at(0.03)]];
  let linkRounds = 0;
  const step = () => {
    if (token !== S.loadToken || S.flight !== F) return;
    if (!plan.length) {
      if (globe.linkWarmPrograms && linkRounds++ < 600 && globe.linkWarmPrograms(6) > 0) { warmTimer = setTimeout(step, 60); return; }
      S.warmDone = true; return;
    }
    if (document.hidden || S.intro >= 0) { warmTimer = setTimeout(step, 400); return; }
    const [mode, t] = plan.shift();
    const keepT = S.t;
    try {
      S.t = t;
      const snap = { t, dt: 1 / 60, wall: S.wall, playing: false, speed: S.speed, active: activeVehicle(), follow: S.follow, intro: -1 };
      globe.prewarmVariant(mode, snap);
    } catch (e) { /* ignore */ }
    S.t = keepT;
    warmTimer = setTimeout(step, 90);
  };
  warmTimer = setTimeout(step, 1500);
}

// ---------------------------------------------------------------- loading

async function fetchJSON(url) {
  const r = await fetch(url);
  if (!r.ok) throw new Error(url + ': HTTP ' + r.status);
  return r.json();
}

function fail(msg) {
  $('loading').style.display = 'none';
  $('error-msg').textContent = msg;
  $('error').hidden = false;
}

// Ship 43 reentry and catch leg of Starship Flight 16 (ss16). A separate segment: the viewer
// shows either the ascent (unchanged) or this leg, never a line drawn across the coast gap.
const CATCH_LEG_FILE = 'data/ss16_catch.json';
let catchLegDoc = null;
function catchLegWanted(entry) {
  return !!entry && entry.name === 'ss16' && Q.get('leg') === 'catch';
}
async function applyCatchLeg(F) {
  if (!catchLegDoc) catchLegDoc = await fetchJSON(CATCH_LEG_FILE);
  const L = buildFlight(catchLegDoc, { name: 'ss16', family: 'starship' });
  const t0 = Math.min(...L.vehicles.map((v) => v.t0));
  L.tStart = t0;
  L.catchLeg = true;
  L.name = F.name;
  L.title = catchLegDoc.meta.title;
  L.insights = null;
  if (F && F.raw && F.raw.anomalies) {
    L.anomalies = F.anomalies;
    if (L.raw) L.raw.anomalies = F.raw.anomalies;
  }
  return L;
}
function ensureCatchLegButton(entry) {
  let b = document.getElementById('btn-catch-leg');
  const show = !!entry && entry.name === 'ss16';
  if (!show) { if (b) b.hidden = true; return; }
  if (!b) {
    b = document.createElement('button');
    b.id = 'btn-catch-leg';
    b.type = 'button';
    b.className = 'btn';
    const sel = $('flight-select');
    sel.parentNode.insertBefore(b, sel.nextSibling);
    b.addEventListener('click', () => {
      const on = Q.get('leg') === 'catch';
      try {
        const u = new URL(location.href);
        if (on) u.searchParams.delete('leg'); else u.searchParams.set('leg', 'catch');
        u.searchParams.delete('t');
        history.replaceState(null, '', u);
      } catch (e) { /* ignore */ }
      if (on) Q.delete('leg'); else Q.set('leg', 'catch');
      const ent = S.index.find((e) => e.name === 'ss16');
      if (ent) loadFlight(ent, false);
    });
  }
  b.hidden = false;
  const on = Q.get('leg') === 'catch';
  b.textContent = on ? 'ASCENT' : 'SHIP CATCH LEG';
  b.title = on ? 'Back to the Flight 16 ascent telemetry' : 'Ship 43 reentry, landing burn and tower catch (T+22:00:20 to T+22:31:29). The roughly 21 hour coast between the ascent and this leg is a gap with no telemetry.';
  b.setAttribute('aria-pressed', on ? 'true' : 'false');
}
function positionCatchLegNote() {
  const n = document.getElementById('catch-leg-note');
  if (!n || n.hidden) return;
  const mobile = window.innerWidth <= 640;
  if (mobile) {
    const exBadge = $('globe-exag-badge');
    let topPx = 136;
    if (exBadge && !exBadge.hidden) {
      const r = exBadge.getBoundingClientRect();
      if (r.bottom > 0) topPx = Math.ceil(r.bottom + 8);
    } else {
      const tb = $('topbar');
      if (tb) {
        const r = tb.getBoundingClientRect();
        if (r.bottom > 0) topPx = Math.ceil(r.bottom + 8);
      }
    }
    let rightCss = '74px';
    const clk = $('clock'), cap = $('caption');
    const cr = clk ? clk.getBoundingClientRect() : null;
    const clkShown = !!cr && cr.width > 2;
    // BH-119: go below the clock and caption when there is no room above the clock.
    const modeApp = $('app');
    const specialMode = !!modeApp && (modeApp.classList.contains('split-proof') || modeApp.classList.contains('analysis-mode'));
    // BH-119: split Proof Mode and Analysis Mode keep the HEAD note placement.
    const under = !specialMode && (window.innerHeight <= 700 ||
      (clkShown && cr.bottom > topPx && cr.top - topPx < 84));
    if (under) {
      if (clkShown) {
        const capBottom = cap ? cap.getBoundingClientRect().bottom : 0;
        topPx = Math.max(topPx, Math.ceil(Math.max(cr.bottom, capBottom) + 4));
      }
      let leftEdge = window.innerWidth;
      for (const e of document.querySelectorAll('#zoom-ctl, #deck .gauge, #deck .gmeter, #deck .chip')) {
        const r = e.getBoundingClientRect();
        if (r.width < 2 || r.left <= window.innerWidth / 2) continue;
        if (r.bottom <= topPx) continue;   // entirely above the note
        const cs = getComputedStyle(e);
        if (cs.display === 'none' || cs.visibility === 'hidden') continue;
        const veh = e.closest('.veh');
        if (veh && (veh.classList.contains('off') || getComputedStyle(veh).visibility === 'hidden')) continue;
        leftEdge = Math.min(leftEdge, r.left);
      }
      if (leftEdge < window.innerWidth) rightCss = Math.ceil(window.innerWidth - leftEdge + 6) + 'px';
    }
    const txt = under ? n.dataset.short : n.dataset.full;
    if (txt && n.textContent !== txt) n.textContent = txt;
    // Phone catch framing: the band under the control rows is where Ship 43 and the tower are drawn,
    // so the note goes below the ship, just above the clock, instead of across the ship.
    const clkTop = clkShown ? cr.top : window.innerHeight;
    if (!specialMode && clkShown && clkTop - 70 > 440) {
      n.style.position = 'fixed';
      n.style.left = '8px';
      n.style.right = rightCss;
      n.style.bottom = Math.ceil(window.innerHeight - clkTop + 6) + 'px';
      n.style.top = 'auto';
      n.style.maxWidth = 'none';
      n.style.margin = '0';
      n.style.padding = '4px 7px';
      n.style.fontSize = '9.5px';
      n.style.lineHeight = '1.22';
      if (n.dataset.short && n.textContent !== n.dataset.short) n.textContent = n.dataset.short;
      return;
    }
    n.style.position = 'fixed';
    n.style.left = '8px';
    n.style.right = rightCss;
    n.style.top = topPx + 'px';
    n.style.bottom = 'auto';
    n.style.maxWidth = 'none';
    n.style.margin = '0';
    n.style.padding = '4px 7px';
    n.style.fontSize = '9.5px';
    n.style.lineHeight = '1.22';
  } else {
    n.style.position = 'absolute';
    n.style.left = '8px';
    n.style.right = '8px';
    n.style.top = 'auto';
    n.style.bottom = '225px';
    n.style.maxWidth = '720px';
    n.style.margin = '0 auto';
    n.style.padding = '6px 10px';
    n.style.fontSize = '12px';
    n.style.lineHeight = '1.35';
  }
}
function ensureCatchLegNote(on, errMsg) {
  let n = document.getElementById('catch-leg-note');
  const show = !!(on || errMsg);
  if (!show) { if (n) n.hidden = true; return; }
  if (!n) {
    n = document.createElement('div');
    n.id = 'catch-leg-note';
    n.style.fontFamily = 'system-ui,sans-serif';
    n.style.borderRadius = '6px';
    n.style.pointerEvents = 'none';
    n.style.zIndex = '20';
    ($('app') || document.body).appendChild(n);
  }
  n.hidden = false;
  if (errMsg) {
    n.setAttribute('role', 'alert');
    n.style.color = '#ffd6d6';
    n.style.background = 'rgba(42,10,16,0.92)';
    n.style.border = '1px solid rgba(255,110,110,0.6)';
    n.textContent = 'Could not load Ship 43 catch leg (' + errMsg + '). Showing Flight 16 ascent telemetry instead.';
  } else {
    n.setAttribute('role', 'note');
    n.style.color = '#e8f1ff';
    n.style.background = 'rgba(6,12,24,0.82)';
    n.style.border = '1px solid rgba(120,170,255,0.35)';
    const fullCatchTxt = 'ILLUSTRATION, NOT TELEMETRY (NO GROUND TRACK): Ship 43 held above Starbase pad at webcast altitude. T+22:00:20 to T+22:31:29 (21 h 50 min coast gap from T+00:10:06, not interpolated). Speed withheld from T+22:30:37.';
    const shortCatchTxt = 'ILLUSTRATION (NO GROUND TRACK): Ship 43 at webcast altitude, T+22:00:20 to T+22:31:29.';
    n.dataset.full = fullCatchTxt;
    n.dataset.short = shortCatchTxt;
    n.style.borderLeft = '3px solid #ffb03a';
    const isMob = Math.min(window.innerWidth || 999, document.documentElement.clientWidth || 999) <= 640;
    n.textContent = isMob ? shortCatchTxt : fullCatchTxt;
    if (isMob) { n.style.fontSize = '10px'; n.style.padding = '4px 8px'; n.style.maxWidth = 'calc(100vw - 24px)'; }
  }
  positionCatchLegNote();
  requestAnimationFrame(positionCatchLegNote);
}

async function loadFlight(entry, initial) {
  const token = ++S.loadToken;
  S.ready = false;
  $('app').classList.remove('ready');
  let F;
  try {
    const raw = await fetchJSON('data/' + entry.file);
    F = buildFlight(raw, entry);
    if (catchLegWanted(entry)) {
      try { F = await applyCatchLeg(F); } catch (e) { F.catchLegError = String(e && e.message ? e.message : e); }
    }
  } catch (e) {
    if (token === S.loadToken) fail('Flight "' + (entry.name || '?') + '" could not be loaded (' + (e && e.message ? e.message : e) + ').');
    return;
  }
  if (token !== S.loadToken) return;
  S.isLocalCsv = false;
  showLocalDataBadge(false);
  clearCustomPlotter();
  S.prevCatalogEntry = entry;
  S.flight = F;
  ensureCatchLegButton(entry);
  ensureCatchLegNote(!!F.catchLeg, F.catchLegError || '');
// ENDINGS BEGIN load-reset ICBTLmZvbGxvdyA9IG51bGw7IFMuZW5kZWQgPSBmYWxzZTsK
  S.follow = null; S.ended = false; S.epilogue = -1; S.endDismissed = false; S.preEpilogueCam = null;
// ENDINGS END load-reset
  S.evSel = -1;
  renderEvPanel();
  if (proofApi) proofApi.onFlightChanged();
  syncImageryState();
  closeProvPanel();
  closeExportPanel();
  closeImageryPanel();
  if (!F.catchLeg) loadInsights(entry, F, token);
  const defT = F.tStart;
  S.t = initial ? clamp(qNum('t', defT), F.tStart, F.tEnd) : F.tStart;
  globe.setFlight(F);
  globe.setTrackVisible(S.trackOn);
  hud.setFlight(F);
  updateExitCsvButton();
  hud.setFlightSelection(entry.name);
  hud.setExag(S.exag);
  hud.hideEnd();
  charts.setFlight(F);
  if (simOv) simOv.setFlight(F);
  applyTlmDefault(F);
  S.playing = Q.get('autoplay') !== '0';
  hud.setPlaying(S.playing);
  hud.setSpeed(S.speed);
  applyShift();
  if (initial && Q.get('intro') === '1') {
    S.intro = 0;
    globe.startIntro(INTRO_DUR);
  } else {
    S.intro = -1;
  }
  document.title = F.title + ' - flightreplay';
}

function onFlightChosen(name) {
  const entry = S.index.find((e) => e.name === name);
  if (!entry) return;
  try {
    const u = new URL(location.href);
    u.searchParams.set('flight', name);
    u.searchParams.delete('t');
    history.replaceState(null, '', u);
  } catch (e) { /* ignore */ }
  loadFlight(entry, false);
}

function bindKeys() {
  window.addEventListener('keydown', (e) => {
    if (e.ctrlKey || e.metaKey || e.altKey) return;
    const el = e.target;
    const tag = el && el.tagName;
    if (tag === 'SELECT' || tag === 'INPUT' || tag === 'TEXTAREA' || (el && el.isContentEditable)) return;
    const k = e.key;
    if (k === ' ' || e.code === 'Space') { e.preventDefault(); toggle(); }
    else if (k >= '1' && k <= '5') {
      const m = CAM_MODES[+k - 1];
      if (m) {
        setCamMode(m, true);
        hud.notice('CAMERA', m.toUpperCase(), '#54c7ff', S.wall);
      }
    }
    else if (k === '[' || (e.shiftKey && k === 'ArrowLeft' && S.camMode !== 'free')) { e.preventDefault(); jumpEvent(-1); }
    else if (k === ']' || (e.shiftKey && k === 'ArrowRight' && S.camMode !== 'free')) { e.preventDefault(); jumpEvent(1); }
    else if (k === 'ArrowLeft' && S.camMode !== 'free') { e.preventDefault(); seek(S.t - 5); }
    else if (k === 'ArrowRight' && S.camMode !== 'free') { e.preventDefault(); seek(S.t + 5); }
    else if (k === 'm' || k === 'M') {
      toggleAudio();
      const b = $('btn-audio');
      hud.notice('AUDIO', b && b.classList.contains('on') ? 'ON' : 'OFF', '#54c7ff', S.wall);
    }
    else if ((k === 'f' || k === 'F') && S.camMode === 'free') {
      globe.focusRocket();
      hud.notice('FREE VIEW', 'FOLLOWING ROCKET', '#54c7ff', S.wall);
    }
    else if (k === 'r' || k === 'R') {
      if (S.camMode === 'free' && !e.shiftKey) {
        globe.focusRocket();
        hud.notice('FREE VIEW', 'VIEW RESET', '#54c7ff', S.wall);
      } else {
        restart();
      }
    }
    else if (k === 'c' || k === 'C') {
      if (S.camMode === 'free') setCamMode('globe', true);
      else globe.setMode('cine');
    }
    else if (k === 'g' || k === 'G') setCamMode('globe', true);
    else if (k === 'v' || k === 'V') setCamMode(CAM_MODES[(CAM_MODES.indexOf(S.camMode) + 1) % CAM_MODES.length], true);
    else if (k === 'x' || k === 'X') cycleExag();
    else if (k === 'Escape') { hud.showInfo(false); hud.hideEnd(); if (proofApi) proofApi.close(); closeEvPanel(); closeProvPanel(); closeExportPanel(); closeImageryPanel(); }
    else if (k === '?' && !S.clean) hud.showInfo();
  });
  document.addEventListener('click', (e) => {
    const b = e.target && e.target.closest ? e.target.closest('button') : null;
    if (b) b.blur();
  });
  positionToasts();
  requestAnimationFrame(positionToasts);
  window.addEventListener('resize', () => {
    globe.resize(); hud.layout(); applyShift();
    positionToasts(); positionEvPanel(); positionProvPanel(); positionExportPanel(); positionImageryPanel();
    if (proofApi) proofApi.position();
  });
}

// RESET PANELS: appears in the top bar only while a movable panel is dragged away or minimized (desktop).
function initResetPanelsButton() {
  const bar = $('topbar');
  if (!bar || $('btn-reset-panels')) return;
  const b = document.createElement('button');
  b.id = 'btn-reset-panels'; b.type = 'button'; b.className = 'btn'; b.textContent = 'RESET PANELS'; b.hidden = true;
  b.title = 'Put every movable panel back where it was and expand any minimized ones';
  const after = $('btn-proof') || $('btn-charts');
  if (after && after.nextSibling) bar.insertBefore(b, after.nextSibling); else bar.appendChild(b);
  const refresh = () => { b.hidden = !(isDesktop() && hasModifiedPanels()); };
  b.addEventListener('click', (e) => { e.stopPropagation(); resetAllPanels(); refresh(); requestAnimationFrame(() => { refresh(); updateHudLayout(); }); });
  window.addEventListener('fr:panel-layout', refresh);
  window.addEventListener('resize', refresh);
  refresh();
  window.__fr.refreshResetButton = refresh;
}

window.__fr = { setFollow,
  lastShareUrl: null,
  lastCitation: null,
  lastSnapshotDataUrl: null,
  seek: (t) => seek(+t),
  play: () => play(),
  pause: () => pause(),
  setSpeed: (x) => setSpeed(x),
  setCam: (m) => setCamMode(m, false),
  setSimHud: (on) => setSimHud(on),
  setTrack: (on) => setTrackVisible(on),
  buildCsv: (man) => buildFlightCsv(S.flight, man || null),
  buildCsvAsync: () => loadProofManifest(S.isLocalCsv ? null : (S.flight && S.flight.name)).then((man) => buildFlightCsv(S.flight, man)),
  videoTs: (t, man) => videoTsCell(S.flight, man || null, +t),
  captureSnapshot: () => captureSnapshot(),
  loadCsvText: (text, name) => loadLocalCsvText(text, name),
  exitLocalCsv: () => exitLocalCsv(),
// ENDINGS BEGIN fr-api ICBzdGVwOiAoZHQpID0+IG5ldyBQcm9taXNlKChyKSA9PiB7IHBlbmRpbmdEdCArPSArZHQ7IHN0ZXBXYWl0ZXJzLnB1c2gocik7IH0pLAogIHN0YXRlOiAoKSA9PiB7CiAgICBjb25zdCBGID0gUy5mbGlnaHQ7CiAgICByZXR1cm4gewogICAgICByZWFkeTogUy5yZWFkeSwgZmxpZ2h0OiBGID8gRi5uYW1lIDogbnVsbCwgdDogUy50LCBwbGF5aW5nOiBTLnBsYXlpbmcsIHNwZWVkOiBTLnNwZWVkLCBlbmRlZDogUy5lbmRlZCwK
  showEnding: () => {
    const F = S.flight; if (!F) return;
    S.playing = false; S.t = F.tEnd; S.ended = true; S.endDismissed = false;
    if (F.ending) {
      S.epilogue = 1;
      if (F.ending.type === 'orbit' && S.camMode !== 'globe') { S.preEpilogueCam = S.camMode; setCamMode('globe', false); }
    }
    hud.setPlaying(false); hud.showEnd(F, S.wall);
  },
  _dismissEnd: () => { S.endDismissed = true; },
  step: (dt) => new Promise((r) => { pendingDt += +dt; stepWaiters.push(r); }),
  state: () => {
    const F = S.flight;
    return {
      ready: S.ready, flight: F ? F.name : null, t: S.t, playing: S.playing, speed: S.speed, ended: S.ended,
      epilogue: S.epilogue, ending: F ? (F.ending || null) : null,
// ENDINGS END fr-api
      tStart: F ? F.tStart : null, tEnd: F ? F.tEnd : null,
      camera: globe ? globe.mode : null, camMode: S.camMode, simHud: S.simHudOpen, follow: S.follow, active: F ? activeVehicle().id : null,
      exag: S.exag, charts: S.chartsOpen, wall: S.wall, intro: S.intro >= 0, warm: !!S.warmDone,
    };
  },
};

async function boot() {
  if (location.protocol === 'file:') return;
  $('app').classList.toggle('clean', S.clean);
  try {
    globe = new Globe($('stage'), $('labels'));
    skyUi = initSkyUi(globe); window.__fr.globe = globe;
  } catch (e) {
    fail('WebGL could not be initialised in this browser.');
    return;
  }
  globe.setExag(S.exag);
  hud = new Hud({
    onPlayPause: toggle, onRestart: restart,
    getFeedbackCtx: () => ({ flight_id: S.flight ? S.flight.name : '', mission_t: S.t, cam_mode: S.camMode, sync_offset: proofApi && proofApi.fine ? proofApi.fine() : 0 }), onSpeed: setSpeed, onSeek: seek,
    onScrub: (on) => {
      if (on) { S.resumeAfterScrub = S.playing; pause(); }
      else if (S.resumeAfterScrub) play();
    },
    onFollow: setFollow,
    onCinematic: () => (S.camMode === 'free' ? setCamMode('globe', true) : globe.setMode('cine')),
    onCharts: () => setCharts(!S.chartsOpen),
    onFlight: onFlightChosen,
  }, { speeds: SPEEDS, clean: S.clean });
  globe.onMode = (m) => hud.setMode(m);
  globe.onFreeFollow = (on) => hud.setFreeFollow(on);
  if ($('zoom-follow')) {
    $('zoom-follow').addEventListener('click', () => {
      const st = globe.getFreeState();
      globe.setFreeFollow(!(st && st.follow));
    });
  }
  if ($('zoom-focus')) {
    $('zoom-focus').addEventListener('click', () => globe.focusRocket());
  }
  hud.setMode(globe.mode);
  charts = new Charts($('charts-body'));
  simHud = new SimHud();
  v10Hud = new V10Hud();
  window.__fr.v10Hud = v10Hud;
  simAudio = new SimAudio();
  // BH-105: compact live data panel (with Raptor engine ring) and the Sim vs Real overlay
  tlm = new TlmPanel();
  tlm.onClose = () => { syncTlmButton(); syncAnalysisTlmBH122(); requestAnimationFrame(updateHudLayout); };
  simOv = new SimOverlay({
    charts, globe,
    notice: (a, b, c) => hud.notice(a, b, c, S.wall),
    openCharts: () => { if (isMobileViewport()) return false; if (!S.chartsOpen) setCharts(true); return true; },
    onChange: () => { syncSimOvButton(); requestAnimationFrame(updateHudLayout); },
  });
  window.__fr.tlm = tlm; window.__fr.simOverlay = simOv;
  if ($('btn-tlm')) $('btn-tlm').addEventListener('click', () => {
    const lp = $('layers-pop');
    if (lp && !lp.hidden && $('btn-layers')) $('btn-layers').click();
    setTlm(!tlm.isOn(), true);
  });
  for (const id of ['btn-simover', 'btn-simover-ch']) {
    const b = $(id);
    if (b) b.addEventListener('click', (e) => {
      e.stopPropagation();
      const lp = $('layers-pop');
      if (lp && !lp.hidden && $('btn-layers')) $('btn-layers').click();
      const opening = !simOv.isOpen();
      if (opening && isMobileViewport()) { if (S.chartsOpen) setCharts(false); closeAllSheets(); }
      simOv.toggle();
    });
  }
  const camSeg = $('cam-seg');
  if (camSeg) {
    camSeg.querySelectorAll('button[data-cam]').forEach((b) => {
      b.addEventListener('click', () => setCamMode(b.dataset.cam, true));
    });
  }
  if ($('btn-simhud')) $('btn-simhud').addEventListener('click', () => setSimHud(!S.simHudOpen));
  if ($('btn-audio')) $('btn-audio').addEventListener('click', toggleAudio);
  if ($('btn-track')) $('btn-track').addEventListener('click', () => setTrackVisible(!S.trackOn));
  if ($('btn-share')) $('btn-share').addEventListener('click', () => shareMoment());
  if ($('btn-snap')) $('btn-snap').addEventListener('click', () => captureSnapshot());
  setCharts(S.chartsOpen);
  if (Q.get('tlm') === '1') setTlm(true, false);
  ensureEvPanel();
  registerPanel({ name: 'NAVBALL', el: $('v10-navball'), head: document.querySelector('#v10-navball .v10-nb-head') });
  initPhoneNavballBH120();
  try { initPhonePanelButtonsBH121(); } catch (e) { /* phone panel buttons must never break the viewer */ }
  registerPanel({ name: 'TELEMETRY', el: $('charts'), head: document.querySelector('#charts .ch-top') });
  proofApi = initProof({
    app: $('app'),
    getFlight: () => S.flight,
    getT: () => S.t,
    isPlaying: () => S.playing,
    getSpeed: () => S.speed,
    seek: (t) => seek(t),
    setT: (t) => { const F = S.flight; if (F && isFinite(t)) { S.t = clamp(t, F.tStart, F.tEnd); S.ended = false; } },
    play: () => play(),
    pause: () => pause(),
    toggle: () => toggle(),
    closeOthers: () => { closeProvPanel(); closeExportPanel(); closeImageryPanel(); closeMorePanel(); if (isMobileViewport()) closeEvPanel(); window.dispatchEvent(new CustomEvent('fr:close-sheets')); },
    syncSheets: () => syncSheetState(),
    headerBottom: () => headerBottomPx(),
    isMobile: () => isMobileViewport(),
    setSpeed: (x) => setSpeed(x),
    getCamMode: () => S.camMode,
    setCamMode: (m) => setCamMode(m, false),
    setShot: (spec, cueT) => { if (globe && globe.setShot) globe.setShot(spec, cueT); },
    prepareSplit: () => { if (S.chartsOpen) setCharts(false); closeEvPanel(); },
  });
  initResetPanelsButton();
  window.__fr.proof = proofApi;
  // BH-91: Proof Mode AUTO CAM locks user zoom (wheel, pinch, + and -) so the webcast matched framing cannot be broken.
  if (globe) globe.zoomLocked = () => !!(!globe.tuneOn && proofApi && proofApi.isSplit() && proofApi.autoCam().on);
  // BH-92: hidden shot-tuning HUD. Nothing is loaded or run unless the URL has tune=1.
  if (globe && Q.get('tune') === '1') {
    globe.enableTune();
    import('./tune.js?v=20261231m').then((m) => m.initTune({ globe, proofApi, getT: () => S.t })).catch((e) => console.warn('tune hud failed', e));
  }
  window.addEventListener('fr:close-sheets', () => { if (isMobileViewport() && proofApi) proofApi.close(); });
  window.addEventListener('fr:panel-layout', () => requestAnimationFrame(updateHudLayout));
  // Split-Screen Webcast Mode re-roots #app to its half of the window; the zoom buttons live on <body>, so move them inside #app while it is open.
  window.addEventListener('fr:split-change', () => {
    const z = $('zoom-ctl'), appEl = $('app');
    if (z && appEl) {
      const on = !!(proofApi && proofApi.isSplit());
      if (on && z.parentNode !== appEl) appEl.appendChild(z);
      else if (!on && z.parentNode === appEl) document.body.appendChild(z);
      // BH-103: drop any stale inline anchor and re-place once, synchronously, so the zoom stack never hops after entering or leaving Proof Mode
      z.style.removeProperty('bottom');
      try { if (window.__fr && window.__fr.v10Hud && window.__fr.v10Hud._placeHud) window.__fr.v10Hud._placeHud(); } catch (_) { /* ignore */ }
    }
    requestAnimationFrame(updateHudLayout);
  });
  // Wire MORE sheet, scrim, and ResizeObserver on #top-header for mobile sheets
  const moreBtn = $('btn-more');
  const morePop = $('more-pop');
  const moreClose = $('more-close');
  const scrim = $('sheet-scrim');
  if (moreBtn && morePop) {
    moreBtn.addEventListener('click', (e) => {
      e.stopPropagation();
      const opening = morePop.hidden;
      closeAllSheets();
      morePop.hidden = !opening;
      moreBtn.classList.toggle('on', opening);
      moreBtn.setAttribute('aria-expanded', opening ? 'true' : 'false');
      syncSheetState();
    });
    if (moreClose) moreClose.addEventListener('click', (e) => { e.stopPropagation(); closeMorePanel(); });
    const mt = $('more-track');
    if (mt) mt.addEventListener('click', (e) => { e.stopPropagation(); setTrackVisible(!S.trackOn); });
    morePop.querySelectorAll('[data-proxy]').forEach((pb) => {
      pb.addEventListener('click', (e) => {
        e.stopPropagation();
        const tid = pb.getAttribute('data-proxy');
        closeMorePanel();
        const target = tid ? $(tid) : null;
        if (target) target.click();
      });
    });
  }
  if (scrim) scrim.addEventListener('click', () => closeAllSheets());
  window.addEventListener('fr:sheet-change', syncSheetState);
  if (typeof ResizeObserver !== 'undefined') {
    const hdr = $('top-header');
    if (hdr) {
      const ro = new ResizeObserver(() => {
        updateHudLayout();
        positionEvPanel();
        positionProvPanel();
        positionExportPanel();
        positionImageryPanel();
      });
      ro.observe(hdr);
    }
  }
  ensureProvPanel();
  ensureExportPanel();
  ensureImageryPanel();
  syncImageryState({ persist: false });
  if ($('layers-analysis')) {
    $('layers-analysis').addEventListener('click', () => {
      setAnalysisMode(!S.analysisMode);
      // BH-111: on phones the LAYERS bottom sheet (z-index 60) covers the charts sheet that Analysis Mode opens,
      // so close the sheet after the toggle and let the user see the charts and the Telemetry Blue globe.
      const lp = $('layers-pop');
      if (isMobileViewport() && lp && !lp.hidden && $('btn-layers')) $('btn-layers').click();
    });
  }
  if ($('analysis-exit')) {
    $('analysis-exit').addEventListener('click', (e) => { e.stopPropagation(); setAnalysisMode(false); });
  }
  // BH-122: phone Analysis Mode is mostly the charts, and the phone LIVE DATA toolbar button is hidden there.
  // A LIVE DATA button in the charts header opens and closes the Live Data panel. It starts closed, and while it is
  // open the panel takes the place of the chart plots inside the charts sheet, so it never sits on top of them.
  if ($('analysis-tlm')) {
    $('analysis-tlm').addEventListener('click', (e) => {
      e.stopPropagation();
      const open = !$('app').classList.contains('analysis-tlm-open');
      $('app').classList.toggle('analysis-tlm-open', open);
      setTlm(open, true);
      syncAnalysisTlmBH122();
    });
  }
  window.__fr.updateHudLayout = updateHudLayout;
  window.__fr.setAnalysisMode = setAnalysisMode;
  window.__fr.setImageryMode = setImageryMode;
  window.__fr.getViewerState = () => ({
    imageryMode: S.imageryMode,
    analysisMode: S.analysisMode,
    chartsOpen: S.chartsOpen,
    simHudOpen: S.simHudOpen,
    camMode: S.camMode,
    sky: skyUi && typeof skyUi.getState === 'function' ? skyUi.getState() : null,
  });
  if (typeof ResizeObserver !== 'undefined') {
    const hudRo = new ResizeObserver(() => requestAnimationFrame(updateHudLayout));
    for (const id of ['top-header', 'topbar', 'titleblock', 'v10-navball', 'charts']) {
      const el = $(id);
      if (el) hudRo.observe(el);
    }
  }
  window.addEventListener('resize', () => requestAnimationFrame(updateHudLayout));
  if ((Q.get('mode') || '').toLowerCase() === 'analysis') {
    setAnalysisMode(true, { silent: true });
  }
  requestAnimationFrame(updateHudLayout);
  bindCsvDrop();
  bindKeys();

// ENDINGS BEGIN boot-load ICBsZXQgaW5kZXgsIHZlcmlmeURvYyA9IG51bGw7CiAgdHJ5IHsKICAgIFtpbmRleCwgdmVyaWZ5RG9jXSA9IGF3YWl0IFByb21pc2UuYWxsKFsKICAgICAgZmV0Y2hKU09OKCdkYXRhL2luZGV4Lmpzb24nKSwKICAgICAgZmV0Y2hKU09OKCd2ZXJpZnkvaW5kZXguanNvbicpLmNhdGNoKCgpID0+IG51bGwpLAogICAgXSk7Cg==
  let index, verifyDoc = null, endingsDoc = null;
  try {
    [index, verifyDoc, endingsDoc] = await Promise.all([
      fetchJSON('data/index.json'),
      fetchJSON('verify/index.json').catch(() => null),
      fetchJSON('data/endings.json').catch(() => ({})),
    ]);
    S.endings = endingsDoc || {};
// ENDINGS END boot-load
  } catch (e) {
    fail('data/index.json could not be fetched (' + (e && e.message ? e.message : e) + ').');
    return;
  }
  if (!Array.isArray(index) || !index.length) { fail('data/index.json lists no flights.'); return; }
  S.index = index.filter((e) => e && e.name && e.file);
  if (!S.index.length) { fail('data/index.json has no usable entries.'); return; }
  const verifiedSet = new Set((verifyDoc && Array.isArray(verifyDoc.flights) ? verifyDoc.flights : []).map((f) => f && f.flight_id).filter(Boolean));
  hud.setIndex(S.index, verifiedSet);
  fetchJSON('vendor/coastline50.json').then((c) => globe.setCoastlines(c)).catch(() => {});
// R7FIX BEGIN nrol-alias ICBjb25zdCB3YW50ID0gUS5nZXQoJ2ZsaWdodCcpOwo=
  const FLIGHT_ALIASES = { nrol: 'f9-20261122-nrol-136' };
  const rawWant = Q.get('flight');
  const want = rawWant && FLIGHT_ALIASES[rawWant] ? FLIGHT_ALIASES[rawWant] : rawWant;
// R7FIX END nrol-alias
  const matched = want ? S.index.find((e) => e.name === want) : null;
  const entry = matched || S.index[0];
  await loadFlight(entry, true);
  if (want && !matched) {
    const msg = 'Flight "' + want + '" not found in catalog. Showing ' + entry.name + ' instead.';
    hud.notice('FLIGHT NOT FOUND', msg, '#ffb03a', S.wall);
    let ub = document.getElementById('unknown-flight-banner');
    if (!ub) {
      ub = document.createElement('div');
      ub.id = 'unknown-flight-banner';
      ub.setAttribute('role', 'status');
      ub.style.cssText = 'position:fixed;top:54px;left:50%;transform:translateX(-50%);z-index:900;background:rgba(30,18,6,0.94);color:#ffd27a;border:1px solid rgba(255,176,58,0.65);border-radius:6px;padding:7px 12px;font:500 12px/1.35 var(--mono,monospace);max-width:min(92vw,520px);text-align:center;box-shadow:0 4px 16px rgba(0,0,0,0.45);';
      document.body.appendChild(ub);
    }
    ub.textContent = msg;
  }
  // BH-87: restore Proof Mode from the URL after a refresh. proof=1 (or split=1) reopens the split-screen Proof Mode,
  // proof=hud or proof=video reopens the floating window. Only flights with verify data reopen; otherwise the params are dropped.
  if (proofApi && proofApi.restoreFromUrl) {
    const pq = Q.get('proof');
    if (Q.get('split') === '1') await proofApi.restoreFromUrl('split');
    else if (Q.has('proof') && pq !== '0') await proofApi.restoreFromUrl(pq === 'video' || pq === 'hud' ? pq : 'split');
  }
  if (Q.get('local') === '1') {
    await connectLocalBridge({
      stream: Q.get('stream') === '1',
      onFlight: (raw) => loadNormalizedLocalFlight(raw, 'Loaded from authenticated 127.0.0.1 local CLI bridge.'),
      onError: (err) => hud.notice('LOCAL BRIDGE', err && err.message ? err.message : String(err), '#ff6b6b', S.wall),
    });
  }
  setCamMode(DEFAULT_CAM, false);
  lastNow = null;
  requestAnimationFrame(frame);
}

boot();

// F-39: 30-second highlights cut through Max Q, staging, and SECO
(function initHighlightsCut() {
  const btn = document.getElementById('btn-highlights');
  if (!btn) return;
  let timer = null;
  let active = false;
  const stop = () => {
    active = false;
    if (timer) { clearInterval(timer); timer = null; }
    btn.classList.remove('on');
    btn.textContent = '30S CUT';
  };
  btn.addEventListener('click', () => {
    if (active) { stop(); return; }
    if (!S || !S.flight) return;
    active = true;
    btn.classList.add('on');
    btn.textContent = 'STOP CUT';
    const evs = S.flight.events || [];
    const findT = (k, def) => { const e = evs.find(x => x.key === k); return e && isNum(e.t) ? e.t : def; };
    const segments = [
      { t0: Math.max(S.flight.tStart, -5), dur: 6, speed: 5, label: 'Liftoff' },
      { t0: Math.max(0, findT('max_q', 65) - 6), dur: 8, speed: 2, label: 'Max Q' },
      { t0: Math.max(0, findT('meco', 138) - 6), dur: 8, speed: 2, label: 'MECO & Staging' },
      { t0: Math.max(0, findT('seco', 485) - 8), dur: 8, speed: 2, label: 'SECO' },
    ];
    let idx = 0;
    let segElapsed = 0;
    const enter = (i) => {
      const seg = segments[i];
      S.t = seg.t0;
      S.speed = seg.speed;
      S.playing = true;
      segElapsed = 0;
    };
    enter(0);
    timer = setInterval(() => {
      if (!active) return;
      segElapsed += 0.25;
      if (segElapsed >= segments[idx].dur) {
        idx++;
        if (idx >= segments.length) { stop(); return; }
        enter(idx);
      }
    }, 250);
  });
})();
