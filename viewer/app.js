// flightreplay viewer - main module: data loading, playback clock, wiring.
import { Globe } from './globe.js';
import { Charts } from './charts.js';
import { Hud, isNum, clamp, fmtInt, niceCeil } from './hud.js';
import { eventInfo, endSummary } from './readout.js';

const SPEEDS = [1, 5, 10, 20, 50];
const EXAGS = [1, 3, 6, 12];
const INTRO_DUR = 2.5;       // seconds of frame-clock time for the ?intro=1 camera descent
const FIRST = new Set(['stage1', 'booster']);
const UPPER = new Set(['stage2', 'ship']);
const DISPLAY = { stage1: 'Booster', stage2: 'Second stage', booster: 'Super Heavy', ship: 'Starship' };
const COLORS = {
  falcon: { first: '#ff9838', upper: '#38bdff' },
  starship: { first: '#ffb03a', upper: '#d4f2ff' },
};
const SHORT = {
  liftoff: 'LIFTOFF', max_q: 'MAX Q', meco: 'MECO', stage_sep: 'STAGING', ses1: 'SES-1',
  boostback_start: 'BB START', boostback_end: 'BB END', apogee: 'APOGEE', seco: 'SECO', peak_speed: 'V MAX',
};
const INSIGHTS_SCHEMA = 'flightreplay-insights/1';

const $ = (id) => document.getElementById(id);
const Q = new URLSearchParams(location.search);
const qNum = (k, def) => { const v = parseFloat(Q.get(k)); return isFinite(v) ? v : def; };

const S = {
  index: [], flight: null, t: 0, playing: false, ended: false, ready: false,
  speed: clamp(qNum('speed', 10), 0.1, 500),
  exag: clamp(qNum('exag', 6), 0.5, 50),
  follow: null,
  clean: Q.get('ui') === 'clean',
  chartsOpen: Q.has('charts') ? Q.get('charts') !== '0' : window.innerWidth >= 1400,
  loadToken: 0, resumeAfterScrub: false,
  wall: 0,        // seconds accumulated from requestAnimationFrame timestamps only
  intro: -1,      // seconds since the intro started, -1 when no intro is running
  evSel: -1,      // selected row in the event panel, -1 for none
};

let globe = null, hud = null, charts = null, lastNow = null;
let evPanel = null;

// ---------------------------------------------------------------- data model

function makeVehicle(id, d, role, color) {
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
  const sp = d.speed_kmh || [], al = d.alt_km || [], qq = d.q_kpa || [], st = d.alt_status || [];
  let seen = false;
  for (let i = 0; i < n; i++) {
    const hasS = isNum(sp[i]), hasA = isNum(al[i]);
    if (!seen && (hasS || hasA)) { seen = true; v.firstT = t[i]; }
    if (hasS && sp[i] > v.maxSpeed) v.maxSpeed = sp[i];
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
    case 'apogee': return ev.value.toFixed(1) + ' km';
    default: return '';
  }
}

function buildFlight(raw, entry) {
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

  const events = (Array.isArray(raw.events) ? raw.events : [])
    .filter((e) => e && isNum(e.t) && e.t >= tStart && e.t <= tEnd)
    .map((e) => {
      const veh = byId[e.vehicle] || null;
      const ev = { key: String(e.key || ''), label: String(e.label || e.key || 'Event'), t: e.t, value: e.value, veh };
      ev.vid = e.vehicle == null ? null : e.vehicle;      // raw vehicle id, for the insights lookup
      ev.bound = e.bound == null ? null : e.bound;
      ev.basis = typeof e.basis === 'string' ? e.basis : null;   // round 20 (R19-5)
      ev.title = ev.label.toUpperCase();
      ev.short = SHORT[ev.key] || ev.title.slice(0, 10);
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

// ---------------------------------------------------------------- event panel

function evItems() {
  const F = S.flight;
  if (!F) return [];
  const list = F.insights && Array.isArray(F.insights.events) ? F.insights.events : [];
  const same = (a, b) => (a == null ? null : a) === (b == null ? null : b);
  const items = F.events.map((ev) => ({
    ev: { key: ev.key, label: ev.label, t: ev.t, value: ev.value, vehicle: ev.vid, bound: ev.bound },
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

function ensureEvPanel() {
  if (evPanel) return;
  const btn = document.createElement('button');
  btn.id = 'btn-events';
  btn.className = 'btn';
  btn.type = 'button';
  btn.title = 'Event details';
  btn.textContent = 'EVENTS';
  const bar = $('topbar');
  if (bar) bar.insertBefore(btn, $('btn-info'));
  evPanel = document.createElement('div');
  evPanel.className = 'ev-panel';
  evPanel.hidden = true;
  const head = document.createElement('div');
  head.className = 'ev-head';
  const list = document.createElement('div');
  list.className = 'ev-list';
  const info = document.createElement('div');
  info.className = 'ev-info';
  evPanel.appendChild(head);
  evPanel.appendChild(list);
  evPanel.appendChild(info);
  $('app').appendChild(evPanel);
  btn.addEventListener('click', () => { evPanel.hidden = !evPanel.hidden; });
}

function renderEvPanel() {
  if (!evPanel) return;
  const F = S.flight;
  const [head, list, info] = evPanel.children;
  head.textContent = 'EVENTS' + (F && !F.insights ? ' (no insights file)' : '');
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

async function insightsMatch(ins, telemetryUrl) {
  if (typeof ins.telemetry_sha256 !== 'string' || !(globalThis.crypto && crypto.subtle)) return false;
  const buf = await (await fetch(telemetryUrl)).arrayBuffer();
  const hex = Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256', buf)))
    .map((b) => b.toString(16).padStart(2, '0')).join('');
  return hex === ins.telemetry_sha256;
}

async function loadInsights(entry, F, token) {
  let ins = null;
  try {
    const stem = String(entry.file).replace(/\.json$/, '');
    const doc = await fetchJSON('data/' + stem + '.insights.json');
    if (doc && doc.schema === INSIGHTS_SCHEMA && Array.isArray(doc.events)) ins = doc;
    // round 19 (R18 N2): show insights only when they were built from this telemetry file
    if (ins && !(await insightsMatch(ins, 'data/' + entry.file))) ins = null;
  } catch (e) { ins = null; }      // optional sidecar: keep going without it
  if (token !== S.loadToken || S.flight !== F) return;
  F.insights = ins;
  renderEvPanel();
}

// ---------------------------------------------------------------- playback

function activeVehicle() {
  const F = S.flight;
  const hasPos = (v) => v && v.sample('lat', S.t) != null;
  if (S.follow && hasPos(F.byId[S.follow])) return F.byId[S.follow];
  if (F.upper && S.t >= F.stagingT && hasPos(F.upper)) return F.upper;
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
  S.t = clamp(t, F.tStart, F.tEnd);
  S.ended = false;
  hud.hideEnd();
  globe.snapCamera();
}
function restart() { if (S.flight) { seek(S.flight.tStart); play(); } }
function setSpeed(x) {
  x = parseFloat(x);
  if (!isFinite(x) || x <= 0) return;
  S.speed = clamp(x, 0.1, 500);
  hud.setSpeed(S.speed);
}
function setExag(x) { S.exag = x; globe.setExag(x); hud.setExag(x); }
function cycleExag() {
  const i = EXAGS.indexOf(S.exag);
  setExag(EXAGS[(i + 1) % EXAGS.length]);
}
function setFollow(id) {
  S.follow = S.follow === id ? null : id;
  globe.setMode('cine');
}
function setCharts(open) {
  S.chartsOpen = !!open;
  $('app').classList.toggle('charts-open', S.chartsOpen);
  hud.setChartsOpen(S.chartsOpen);
  applyShift();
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
        if (!ev.quiet) { hud.toast(ev, S.wall); globe.kick(); }
      }
    }
    if (done) {
      S.playing = false; S.ended = true;
      hud.setPlaying(false); hud.showEnd(F, S.wall);
    }
  }
  const snap = {
    t: S.t, dt, wall: S.wall, playing: S.playing, speed: S.speed,
    active: activeVehicle(), follow: S.follow, intro: S.intro,
  };
  globe.update(snap);
  hud.update(snap);
  charts.update(S.t);
  if (!S.ready) { S.ready = true; $('app').classList.add('ready'); }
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

async function loadFlight(entry, initial) {
  const token = ++S.loadToken;
  S.ready = false;
  $('app').classList.remove('ready');
  let F;
  try {
    const raw = await fetchJSON('data/' + entry.file);
    F = buildFlight(raw, entry);
  } catch (e) {
    if (token === S.loadToken) fail('Flight "' + (entry.name || '?') + '" could not be loaded (' + (e && e.message ? e.message : e) + ').');
    return;
  }
  if (token !== S.loadToken) return;
  S.flight = F;
  S.follow = null; S.ended = false;
  S.evSel = -1;
  renderEvPanel();
  loadInsights(entry, F, token);
  S.t = initial ? clamp(qNum('t', F.tStart), F.tStart, F.tEnd) : F.tStart;
  globe.setFlight(F);
  hud.setFlight(F);
  hud.setFlightSelection(entry.name);
  hud.setExag(S.exag);
  hud.hideEnd();
  charts.setFlight(F);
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
    const tag = e.target && e.target.tagName;
    if (tag === 'SELECT' || tag === 'INPUT' || tag === 'TEXTAREA') return;
    const k = e.key;
    if (k === ' ' || e.code === 'Space') { e.preventDefault(); toggle(); }
    else if (k >= '1' && k <= '5') setSpeed(SPEEDS[+k - 1]);
    else if (k === 'r' || k === 'R') restart();
    else if (k === 'c' || k === 'C') globe.setMode('cine');
    else if (k === 'x' || k === 'X') cycleExag();
    else if (k === 'ArrowLeft') seek(S.t - 10);
    else if (k === 'ArrowRight') seek(S.t + 10);
    else if (k === 'Escape') { hud.showInfo(false); if (evPanel) evPanel.hidden = true; }
    else if (k === '?' && !S.clean) hud.showInfo();
  });
  document.addEventListener('click', (e) => {
    const b = e.target && e.target.closest ? e.target.closest('button') : null;
    if (b) b.blur();
  });
  window.addEventListener('resize', () => { globe.resize(); hud.layout(); applyShift(); });
}

window.__fr = {
  seek: (t) => seek(+t),
  play: () => play(),
  pause: () => pause(),
  setSpeed: (x) => setSpeed(x),
  step: (dt) => new Promise((r) => { pendingDt += +dt; stepWaiters.push(r); }),
  state: () => {
    const F = S.flight;
    return {
      ready: S.ready, flight: F ? F.name : null, t: S.t, playing: S.playing, speed: S.speed, ended: S.ended,
      tStart: F ? F.tStart : null, tEnd: F ? F.tEnd : null,
      camera: globe ? globe.mode : null, follow: S.follow, active: F ? activeVehicle().id : null,
      exag: S.exag, charts: S.chartsOpen, wall: S.wall, intro: S.intro >= 0,
    };
  },
};

async function boot() {
  if (location.protocol === 'file:') return;
  $('app').classList.toggle('clean', S.clean);
  try {
    globe = new Globe($('stage'), $('labels'));
  } catch (e) {
    fail('WebGL could not be initialised in this browser.');
    return;
  }
  globe.setExag(S.exag);
  hud = new Hud({
    onPlayPause: toggle, onRestart: restart, onSpeed: setSpeed, onSeek: seek,
    onScrub: (on) => {
      if (on) { S.resumeAfterScrub = S.playing; pause(); }
      else if (S.resumeAfterScrub) play();
    },
    onFollow: setFollow,
    onCinematic: () => globe.setMode('cine'),
    onCharts: () => setCharts(!S.chartsOpen),
    onFlight: onFlightChosen,
  }, { speeds: SPEEDS, clean: S.clean });
  globe.onMode = (m) => hud.setMode(m);
  hud.setMode(globe.mode);
  charts = new Charts($('charts-body'));
  setCharts(S.chartsOpen);
  ensureEvPanel();
  bindKeys();

  let index;
  try {
    index = await fetchJSON('data/index.json');
  } catch (e) {
    fail('data/index.json could not be fetched (' + (e && e.message ? e.message : e) + ').');
    return;
  }
  if (!Array.isArray(index) || !index.length) { fail('data/index.json lists no flights.'); return; }
  S.index = index.filter((e) => e && e.name && e.file);
  if (!S.index.length) { fail('data/index.json has no usable entries.'); return; }
  hud.setIndex(S.index);
  fetchJSON('vendor/coastline50.json').then((c) => globe.setCoastlines(c)).catch(() => {});
  const want = Q.get('flight');
  const entry = S.index.find((e) => e.name === want) || S.index[0];
  await loadFlight(entry, true);
  lastNow = null;
  requestAnimationFrame(frame);
}

boot();
