// flightreplay viewer - HUD: title block, gauges, clock, toasts, timeline, end card, info panel.
import { createFeedback } from './feedback.js?v=20261223c';

export const isNum = (x) => typeof x === 'number' && isFinite(x);
export const clamp = (x, a, b) => (x < a ? a : x > b ? b : x);

// Integer with thousands separators; every speed readout goes through this.
export function fmtInt(x) {
  if (!isNum(x)) return '--';
  const r = Math.round(x);
  const s = String(Math.abs(r)).replace(/\B(?=(\d{3})+$)/g, ',');
  return (r < 0 ? '-' : '') + s;
}

export function niceCeil(x) {
  if (!isNum(x) || x <= 0) return 1;
  const p = Math.pow(10, Math.floor(Math.log10(x)));
  const m = x / p;
  const steps = [1, 1.5, 2, 2.5, 3, 4, 5, 6, 8, 10];
  for (const s of steps) if (m <= s + 1e-9) return s * p;
  return 10 * p;
}

const $ = (id) => document.getElementById(id);
const pad2 = (n) => (n < 10 ? '0' : '') + n;
const sm = (a, b, x) => { const t = clamp((x - a) / (b - a), 0, 1); return t * t * (3 - 2 * t); };

function esc(s) {
  return String(s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
}

export function fmtClock(t, long) {
  const neg = t < 0;
  const s = neg ? Math.ceil(-t) : Math.floor(t);
  const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), ss = s % 60;
  const body = (long || h > 0) ? pad2(h) + ':' + pad2(m) + ':' + pad2(ss) : pad2(m) + ':' + pad2(ss);
  return 'T' + (neg && s > 0 ? '-' : '+') + body;
}

const PROVENANCE = 'Telemetry is read from public webcast overlays by flightreplay (OCR), not official provider data. Speed is Earth-relative; ' +
  'downrange and ground track are approximate (fixed launch azimuth, spherical Earth). No webcast footage is included; the Source Proof panel shows cropped telemetry-overlay stills strictly for independent verification, research, and educational reference. ' +
  'Not affiliated with or endorsed by SpaceX, Rocket Lab, Blue Origin, ULA, or NASA. ' +
  'Data credits: Inspired by shahar603\'s SpaceXtract and Telemetry-Data; all telemetry here is independently extracted from public webcasts and NASA flight reports; launch UTC timestamps by Jonathan McDowell, GCAT (planet4589.org/space/gcat, CC-BY-4.0); ' +
  'imagery from NASA Visible Earth (Blue Marble), USGS The National Map and NAIP, and Sentinel-2 cloudless by EOX IT Services GmbH (CC-BY-4.0, Contains modified Copernicus Sentinel data 2024), ' +
  'with Copernicus Sentinel-2 L2A fill on the pad tiles (Contains modified Copernicus Sentinel data 2026); ' +
  'stars from the Yale Bright Star Catalog (BSC5) with an offline Meeus/JPL ephemeris.';
const PLAIN_DISCLAIMER = 'Independent open-source project. Telemetry is OCR-extracted from public webcasts and is not official provider data. Cropped overlay stills in Source Proof are shown only for independent verification, research, and educational reference. Not affiliated with or endorsed by SpaceX, Rocket Lab, Blue Origin, ULA, or NASA.';

// BH-57: plain-language explanations for badges, labels and signal-processing terms.
const TIP_EXAG = 'Altitude is drawn exaggerated (x6 by default) relative to Earth radius so the trajectory arc is visible above the globe. Press X to change it. The HUD and charts always show the real, unscaled altitude in km.';
export const GLOSSARY = [
  ['T+', 'Mission elapsed time after liftoff (T+00:00:00 is liftoff; T- is countdown before liftoff).'],
  ['READ', 'Value read directly from the public webcast telemetry overlay (or official NASA flight report).'],
  ['DERIVED', 'Value computed from read speed and altitude using standard physics (proper G, dynamic pressure Q, Mach, flight-path angle).'],
  ['MODEL', 'Modelled fill across an overlay gap or ground-track reconstruction; never a direct webcast read.'],
  ['DETECTED', 'Mission milestone detected automatically from the telemetry curve (such as Max Q, MECO, staging, or SECO).'],
  ['>= LOWER BOUND', 'Largest or earliest value observed in readable telemetry; the true peak or cutoff may lie in a telemetry gap or after data ends.'],
  ['WITHHELD', 'Event or reading intentionally omitted because telemetry coverage or quality around that moment did not meet the reporting rule.'],
  ['NAVBALL', 'Flight-director attitude indicator showing derived flight-path angle (FPA), launch azimuth heading, Mach, dynamic pressure Q, and felt G.'],
  ['FPA', 'Flight-path angle: angle of the velocity vector above the local horizontal (90 deg is straight up, 0 deg is level flight). Blank until altitude rate resolves over at least 3 altitude steps.'],
  ['PROOF', 'Split-screen Source Proof mode comparing cropped webcast HUD frames and synced video against extracted telemetry JSON.'],
  ['Apogee', 'Highest altitude reached on a trajectory (shown as Last Altitude Read / >= lower bound when data ends while still climbing).'],
  ['Perigee', 'Lowest point of an orbit around Earth; a perigee above ~100 km clears the dense atmosphere.'],
  ['Max Q', 'Maximum dynamic pressure: the window of peak aerodynamic load during ascent, usually about a minute after liftoff.'],
  ['Q (dynamic pressure)', 'Aerodynamic pressure of air rushing past the vehicle, q = 1/2 x air density x speed squared (kPa, U.S. Standard Atmosphere 1976, no wind).'],
  ['MECO', 'Main engine cutoff: the first stage or booster shuts down its main engines near the end of its burn.'],
  ['SECO', 'Second stage engine cutoff: the upper stage shuts down its engine at the end of its burn.'],
  ['G-LOAD', 'Felt acceleration (proper G) along the flight path, in units of Earth gravity (g). 1 g is the felt acceleration standing on the pad.'],
  ['NOT FULLY ASSESSED', 'Full baseline assessment could not be completed (fewer than 5 comparable baseline flights or overlay gaps). It is not a mission failure and not a full pass.'],
  ['ANOMALY', 'A data-quality or trajectory baseline deviation flag (not a mission failure): one or more checks found a deviation from comparable flights of the same family.'],
  ['ALTITUDE x6', 'Altitude is drawn 6 times larger than true scale relative to Earth radius so the arc is visible above the globe. HUD and chart values are real km.'],
  ['Savitzky-Golay', 'A smoothing filter that fits a small polynomial to neighbouring samples over a 7 s window to estimate acceleration from speed while reducing OCR jitter.'],
  ['Clockless jump', 'A quality flag for a run of overlay readings whose on-screen clock could not be read and whose speed or altitude breaks the trend of clocked readings around it.'],
];
function humanTok(s) {
  const m = {
    bound_only: 'bound only', speed_kmh: 'speed', alt_km: 'altitude', proper_g: 'proper G',
    q_kpa: 'dynamic pressure', stage_sep: 'stage separation', peak_speed: 'peak speed',
    ses1: 'SES-1', stage1: 'stage 1', stage2: 'stage 2', clockless_jump: 'clockless jump',
    not_comparable: 'not comparable', too_few_flights: 'too few baseline flights',
  };
  const k = String(s || '');
  return m[k] || k.replace(/_/g, ' ');
}
const tipOf = (k) => (GLOSSARY.find((g) => g[0] === k) || ['', ''])[1];
const TIP_Q = tipOf('Q (dynamic pressure)');
const TIP_G = tipOf('G-LOAD');
const EVENT_TIPS = {
  'LIFTOFF': 'Liftoff: the vehicle leaves the pad.',
  'MAX Q': tipOf('Max Q'),
  'MECO': tipOf('MECO'),
  'SECO': tipOf('SECO'),
  'BB START': 'Boostback start: the booster flips and fires its engines to reverse course toward the landing zone.',
  'BB END': 'Boostback end: the booster shuts down its boostback burn and coasts toward atmospheric entry.',
  'HOT STAGING': 'Hot staging: the upper stage ignites its engines while separating from the booster.',
  'STAGE SEP': 'Stage separation: the first stage or booster separates and the upper stage continues.',
  'STAGING': 'Staging: the first stage or booster separates and the upper stage continues.',
  'FAIRING': 'Fairing separation: the payload fairing halves are jettisoned.',
  'ENTRY BURN': 'Entry burn: the booster fires its engines to slow down before entering the lower atmosphere.',
  'LANDING BURN': 'Landing burn: the booster fires its engines for final deceleration and touchdown.',
  'APOGEE': 'Apogee: the highest altitude reached on this trajectory.',
  'LANDING': 'Landing: the booster touches down or is caught.',
  'V MAX': 'Peak speed reached in the telemetry.',
};

// Attach native hover tooltips. Elements inside pointer-events:none panels get pointer events re-enabled
// so the browser can show the title; this does not change layout.
export function applyTermTips(root = document) {
  const set = (el, tip, hoverable) => {
    if (!el || !tip) return;
    el.title = tip;
    if (hoverable) el.classList.add('fr-tip');
  };
  root.querySelectorAll('#sim-hud .sh-lbl').forEach((el) => {
    const t = el.textContent.trim();
    if (t === 'G-LOAD') set(el, TIP_G, true);
    else if (t === 'DYN PRESS') set(el, TIP_Q, true);
  });
  root.querySelectorAll('#v10-navball .v10-nb-grid span').forEach((el) => {
    const t = el.textContent.trim();
    if (t === 'Q') set(el, TIP_Q, true);
    else if (t === 'G-LOAD') set(el, TIP_G, true);
    else if (t === 'PITCH') set(el, 'Pitch angle above the local horizon (90 deg = vertical, 0 deg = horizontal).', true);
    else if (t === 'HDG') set(el, 'Launch azimuth / heading in degrees clockwise from true north.', true);
    else if (t === 'MACH') set(el, 'Speed relative to the local speed of sound (US Standard Atmosphere 1976).', true);
  });
  set(root.querySelector('#qrow .q-label'), TIP_Q, true);
  set(root.querySelector('#q-tag'), tipOf('Max Q'), false);
  set(root.querySelector('#lg-exag'), TIP_EXAG, true);
  root.querySelectorAll('#tl-flags .tl-flag').forEach((el) => {
    const sp = el.querySelector('span');
    const t = sp ? sp.textContent.trim() : '';
    const fallback = el.getAttribute('data-tip') || t || 'Mission event';
    el.title = EVENT_TIPS[t] || fallback;
  });
  root.querySelectorAll('#endcard .ec-l').forEach((el) => {
    const t = el.textContent.trim();
    if (t === 'MAX Q') set(el, tipOf('Max Q'), false);
    else if (t === 'MECO') set(el, tipOf('MECO'), false);
    else if (t === 'SECO') set(el, tipOf('SECO'), false);
  });
  // About modal: explain the raw term names that appear inside the assumptions list.
  root.querySelectorAll('#info-body h3').forEach((h) => {
    if (h.textContent.trim() !== 'ASSUMPTIONS') return;
    const ul = h.nextElementSibling;
    if (!ul) return;
    ul.querySelectorAll('li').forEach((li) => {
      const t = li.textContent;
      if (t.includes('Savitzky-Golay')) li.title = tipOf('Savitzky-Golay');
      else if (t.includes('clockless_jump')) li.title = tipOf('clockless_jump');
    });
  });
}

const GR = 44, GC = 2 * Math.PI * GR, GL = GC * 0.75;
const G_MAX = 6;
const FLAG_LEVELS = [12, 24, 36, 48];
const TOAST_IN = 0.55, TOAST_HOLD = 3.0, TOAST_OUT = 0.45;
const END_FADE = 0.8;

function gaugeHTML(label, unit, tag) {
  const r2 = 36.5, c2 = 2 * Math.PI * r2, l2 = c2 * 0.75, n = 12, step = l2 / n;
  let da = '';
  for (let i = 0; i < n; i++) da += '0.8 ' + (step - 0.8).toFixed(3) + ' ';
  da += '0.8 ' + c2.toFixed(1);
  const full = GL.toFixed(2) + ' ' + GC.toFixed(2);
  return '<div class="gauge"><svg viewBox="0 0 100 100" aria-hidden="true"><g transform="rotate(135 50 50)">' +
    '<circle class="g-ticks" cx="50" cy="50" r="' + r2 + '" stroke-dasharray="' + da + '" stroke-dashoffset="0.4"/>' +
    '<circle class="g-track" cx="50" cy="50" r="' + GR + '" stroke-dasharray="' + full + '"/>' +
    '<circle class="g-glow" cx="50" cy="50" r="' + GR + '" stroke-dasharray="0 ' + GC.toFixed(2) + '"/>' +
    '<circle class="g-val" cx="50" cy="50" r="' + GR + '" stroke-dasharray="0 ' + GC.toFixed(2) + '"/>' +
    '</g></svg><div class="g-read"><span class="g-label">' + label + '</span><span class="g-num">--</span>' +
    '<span class="g-unit">' + unit + '</span>' + (tag ? '<span class="g-tag">MODEL</span>' : '') + '</div></div>';
}

function gmeterHTML() {
  return '<div class="gmeter"><span class="gm-title">G</span><div class="gm-body">' +
    '<div class="gm-scale"><span>6</span><span>4</span><span>2</span><span>0</span></div>' +
    '<div class="gm-bar"><div class="gm-fill"></div><div class="gm-ovl"></div></div></div>' +
    '<span class="gm-num">--</span></div>';
}

function gaugeRefs(el) {
  return {
    el, num: el.querySelector('.g-num'), val: el.querySelector('.g-val'), glow: el.querySelector('.g-glow'),
    unit: el.querySelector('.g-unit'), unit0: (el.querySelector('.g-unit') || {}).textContent || '', gap: false,
    txt: null, da: null, vis: null, model: false,
  };
}

// BH-83: a gauge with no reading inside its vehicle's data span says so in plain words (NOT READ under NO DATA, plus a
// hover note) instead of leaving a bare NO DATA. The value is never estimated or filled in for this state.
const GAP_NOTE = 'No reading for this vehicle in the webcast overlay at this moment, so nothing is shown. ' +
  'The viewer does not estimate it. (Starship altitude in the same span is a labelled MODEL fill, not a reading.)';
function setGaugeGap(g, gap) {
  if (g.gap === gap || !g.unit) return;
  g.gap = gap;
  g.unit.textContent = gap ? 'NOT READ' : g.unit0;
  if (gap) g.el.setAttribute('title', GAP_NOTE); else g.el.removeAttribute('title');
}

function setGauge(g, value, max, text) {
  const txt = value == null ? (text || '--') : text;
  if (g.txt !== txt) { g.num.textContent = txt; g.txt = txt; }
  const frac = value == null ? 0 : clamp(value / max, 0, 1);
  const da = (GL * frac).toFixed(1);
  if (g.da !== da) {
    const s = da + ' ' + GC.toFixed(2);
    g.val.setAttribute('stroke-dasharray', s);
    g.glow.setAttribute('stroke-dasharray', s);
    g.da = da;
  }
  const vis = value != null && frac > 0.002;
  if (g.vis !== vis) {
    g.val.style.visibility = g.glow.style.visibility = vis ? 'visible' : 'hidden';
    g.vis = vis;
  }
}

export class Hud {
  constructor(cb, opts) {
    this.cb = cb || {};
    this.opts = opts || {};
    this.F = null;
    this.panels = [];
    this.flags = [];
    this.exag = 6;
    this.cache = {};
    this.toasts = [];      // { el, born } - animated from the frame clock, no timers
    this.wall = 0;
    this.endShown = false;
    this.endAt = 0;

    const speeds = this.opts.speeds || [1, 5, 10, 20, 50];
    const seg = $('speeds');
    seg.innerHTML = '';
    this.speedBtns = speeds.map((s) => {
      const b = document.createElement('button');
      b.type = 'button'; b.className = 'btn'; b.textContent = s + 'x';
      b.title = 'Playback speed ' + s + 'x';
      b.addEventListener('click', () => this.cb.onSpeed && this.cb.onSpeed(s));
      seg.appendChild(b);
      return { s, b };
    });

    // intro title card (only ever visible with ?intro=1)
    let ic = $('introcard');
    if (!ic) {
      ic = document.createElement('div');
      ic.id = 'introcard';
      ic.className = 'glass';
      ic.innerHTML = '<div class="ic-kicker">FLIGHT REPLAY</div><div class="ic-title" id="intro-title"></div>';
      $('app').appendChild(ic);
    }
    this.introEl = ic;

    $('btn-play').addEventListener('click', () => this.cb.onPlayPause && this.cb.onPlayPause());
    $('btn-restart').addEventListener('click', () => this.cb.onRestart && this.cb.onRestart());
    $('btn-cine').addEventListener('click', () => this.cb.onCinematic && this.cb.onCinematic());
    $('btn-charts').addEventListener('click', () => this.cb.onCharts && this.cb.onCharts());
    $('btn-info').addEventListener('click', () => this.showInfo());
    $('info-close').addEventListener('click', () => this.showInfo(false));
    $('info').addEventListener('click', (e) => { if (e.target === $('info')) this.showInfo(false); });
    $('flight-select').addEventListener('change', (e) => {
      const v = e.target.value;
      e.target.blur();
      if (this.cb.onFlight) this.cb.onFlight(v);
    });
    $('endcard').addEventListener('click', (e) => {
      const x = e.target && e.target.closest ? e.target.closest('[data-act="close-end"]') : null;
      if (x) { this.hideEnd(); return; }
      const rp = e.target && e.target.closest ? e.target.closest('[data-act="report-accuracy"]') : null;
      if (rp) { if (this.endFb) this.endFb.toggle(); return; }
      const b = e.target && e.target.closest ? e.target.closest('[data-act="replay"]') : null;
      if (b && this.cb.onRestart) this.cb.onRestart();
    });

    this._bindTimeline();
  }

  _bindTimeline() {
    const tl = $('tl'), track = $('tl-track');
    let active = false;
    const tAt = (e) => {
      const F = this.F;
      const r = track.getBoundingClientRect();
      const f = r.width > 0 ? clamp((e.clientX - r.left) / r.width, 0, 1) : 0;
      return F.tStart + f * (F.tEnd - F.tStart);
    };
    tl.addEventListener('pointerdown', (e) => {
      if (!this.F || (e.button != null && e.button > 0)) return;
      active = true;
      tl.classList.add('scrub');
      try { tl.setPointerCapture(e.pointerId); } catch (err) { /* ignore */ }
      if (this.cb.onScrub) this.cb.onScrub(true);
      if (this.cb.onSeek) this.cb.onSeek(tAt(e));
      e.preventDefault();
    });
    tl.addEventListener('pointermove', (e) => {
      if (!active || !this.F) return;
      if (this.cb.onSeek) this.cb.onSeek(tAt(e));
    });
    const end = (e) => {
      if (!active) return;
      active = false;
      tl.classList.remove('scrub');
      try { tl.releasePointerCapture(e.pointerId); } catch (err) { /* ignore */ }
      if (this.cb.onScrub) this.cb.onScrub(false);
    };
    tl.addEventListener('pointerup', end);
    tl.addEventListener('pointercancel', end);
  }

  // ------------------------------------------------------------ simple setters

  setIndex(index, verifiedIds) {
    const sel = $('flight-select');
    sel.innerHTML = '';
    const vSet = verifiedIds instanceof Set ? verifiedIds : new Set(Array.isArray(verifiedIds) ? verifiedIds : []);

    const MONTHS = { jan: 0, feb: 1, mar: 2, apr: 3, may: 4, jun: 5, jul: 6, aug: 7, sep: 8, oct: 9, nov: 10, dec: 11 };
    const parseMeta = (e) => {
      const rawTitle = String(e.title || e.name || '');
      let mission = rawTitle;
      let dateStr = '';
      let ts = 0;
      let year = 0;
      const m = /^(.*\S)\s*\(([^)]+)\)\s*$/.exec(rawTitle);
      if (m) {
        mission = m[1].trim();
        const inner = m[2].split(',')[0].trim();
        const dm = /^([A-Za-z]{3})\s+(\d{1,2})\s+(\d{4})$/.exec(inner);
        if (dm) {
          const mon = MONTHS[dm[1].toLowerCase()];
          const day = parseInt(dm[2], 10);
          year = parseInt(dm[3], 10);
          if (mon != null) ts = Date.UTC(year, mon, day);
          dateStr = dm[1] + ' ' + day + ', ' + year;
        } else {
          const ym = /(\d{4})/.exec(inner);
          if (ym) { year = parseInt(ym[1], 10); ts = Date.UTC(year, 0, 1); }
          dateStr = inner;
        }
      }
      if (!year && /^f9-(\d{4})(\d{2})(\d{2})/.test(e.name)) {
        const nm = /^f9-(\d{4})(\d{2})(\d{2})/.exec(e.name);
        year = parseInt(nm[1], 10);
        ts = Date.UTC(year, parseInt(nm[2], 10) - 1, parseInt(nm[3], 10));
      }
      const label = dateStr ? (mission + ' \u00b7 ' + dateStr) : mission;
      return { e, mission, dateStr, ts, year, label, family: e.family || 'falcon' };
    };

    const items = index.map(parseMeta);
    const byNewest = (a, b) => (b.ts - a.ts) || a.mission.localeCompare(b.mission);
    const addGroup = (groupLabel, list) => {
      if (!list.length) return;
      const og = document.createElement('optgroup');
      og.label = groupLabel;
      for (const it of list) {
        const o = document.createElement('option');
        o.value = it.e.name;
        o.textContent = it.label;
        og.appendChild(o);
      }
      sel.appendChild(og);
    };

    // 1. Flights with Source Proof comparison pinned at top (newest first)
    const verified = items.filter((it) => vSet.has(it.e.name)).sort(byNewest);
    addGroup('Source Proof Available', verified);

    // 2. Vehicle families (newest first inside each group)
    addGroup('Starship', items.filter((it) => it.family === 'starship').sort(byNewest));
    addGroup('NASA SLS', items.filter((it) => it.family === 'sls').sort(byNewest));
    addGroup('NASA Saturn V', items.filter((it) => it.family === 'saturnv').sort(byNewest));
    addGroup('Blue Origin New Glenn', items.filter((it) => it.family === 'newglenn').sort(byNewest));
    addGroup('Rocket Lab Electron', items.filter((it) => it.family === 'electron').sort(byNewest));

    // 3. Falcon 9 grouped by year, newest year first
    const falcons = items.filter((it) => it.family !== 'starship' && it.family !== 'sls' && it.family !== 'saturnv' && it.family !== 'newglenn' && it.family !== 'electron');
    const byYear = new Map();
    for (const it of falcons) {
      const y = it.year || 0;
      if (!byYear.has(y)) byYear.set(y, []);
      byYear.get(y).push(it);
    }
    const years = [...byYear.keys()].sort((a, b) => b - a);
    for (const y of years) {
      addGroup(y ? ('Falcon 9 (' + y + ')') : 'Falcon 9', byYear.get(y).sort(byNewest));
    }
  }

  setFreeHint(on) {
    const chip = $('free-hint');
    const fol = $('zoom-follow');
    const foc = $('zoom-focus');
    if (fol) fol.hidden = !on;
    if (foc) foc.hidden = !on;
    if (!chip) return;
    if (this._freeHintTimer) { clearTimeout(this._freeHintTimer); this._freeHintTimer = null; }
    if (!on) {
      chip.hidden = true;
      chip.classList.remove('faded');
      return;
    }
    this._freeFollowOn = true;
    chip.textContent = 'Drag: orbit \u00b7 Right-drag: pan \u00b7 Scroll: zoom \u00b7 F: focus \u00b7 R: reset';
    chip.hidden = false;
    chip.classList.remove('faded');
    this._freeHintTimer = setTimeout(() => {
      if (this._freeFollowOn) chip.classList.add('faded');
    }, 8000);
  }

  setFreeFollow(on) {
    this._freeFollowOn = !!on;
    const fol = $('zoom-follow');
    if (fol) {
      fol.classList.toggle('on', !!on);
      fol.setAttribute('aria-pressed', on ? 'true' : 'false');
    }
    const chip = $('free-hint');
    if (chip && !chip.hidden) {
      if (!on) {
        chip.textContent = 'FOLLOW OFF \u00b7 Press F or FOCUS to re-center on rocket';
        chip.classList.remove('faded');
      } else {
        chip.textContent = 'Drag: orbit \u00b7 Right-drag: pan \u00b7 Scroll: zoom \u00b7 F: focus \u00b7 R: reset';
        chip.classList.remove('faded');
        if (this._freeHintTimer) clearTimeout(this._freeHintTimer);
        this._freeHintTimer = setTimeout(() => {
          if (this._freeFollowOn) chip.classList.add('faded');
        }, 6000);
      }
    }
  }
  setFlightSelection(name) { $('flight-select').value = name; }
  setPlaying(on) { $('btn-play').classList.toggle('playing', !!on); }
  setSpeed(x) { for (const o of this.speedBtns) o.b.classList.toggle('on', Math.abs(o.s - x) < 1e-6); }
  setMode(m) { $('btn-cine').classList.toggle('on', m === 'cine'); }
  setChartsOpen(on) { $('btn-charts').classList.toggle('on', !!on); }
  setExag(x) {
    this.exag = x;
    const rx = Math.round(x * 10) / 10;
    const el = $('lg-exag');
    if (el) el.title = TIP_EXAG;
    if (el) el.textContent = 'ALTITUDE x' + rx + ' (exaggerated for visibility)';
    const gb = $('globe-exag-badge');
    if (gb) {
      gb.textContent = 'ALT x' + rx + ' exaggerated';
      gb.title = TIP_EXAG;
    }
  }
  showInfo(v) {
    const el = $('info');
    const on = v === undefined ? !el.classList.contains('show') : !!v;
    el.classList.toggle('show', on);
  }

  // ------------------------------------------------------------ flight setup

  setFlight(F) {
    const chSub = document.querySelector('.ch-sub');
    if (chSub) chSub.textContent = (F && (F.isHistoric || F.family === 'historic')) ? 'NASA flight report' : 'webcast overlay';
    this.F = F;
    this.cache = {};
    this._clearToasts();

    // title block
    let title = F.title, date = '';
    const m = /^(.*\S)\s*\(([^)]+)\)\s*$/.exec(title);
    if (m) { title = m[1]; date = m[2]; }
    $('title').textContent = title;
    const launchUtc = (F.meta && F.meta.launch_utc) || '';
    const utcTime = /^\d{4}-\d{2}-\d{2}T(\d{2}:\d{2}:\d{2})Z$/.exec(launchUtc);
    const _isMinPrec = (F.meta && F.meta.launch_utc_precision === 'minute') || (utcTime && utcTime[1].endsWith(':00') && F.meta && F.meta.launch_utc_precision !== 'second');
  const _utcStr = utcTime ? (_isMinPrec ? (utcTime[1].slice(0, 5) + ' UTC (minute precision)') : (utcTime[1] + ' UTC')) : '';
  $('subtitle').textContent = F.site.name + (date ? '  -  ' + date : '') + (_utcStr ? '  -  ' + _utcStr : '');
    const badge = $('badge');
    const badgeMap = { starship: 'STARSHIP', electron: 'ELECTRON', newglenn: 'NEW GLENN', sls: 'NASA SLS', saturnv: 'NASA SATURN V', falcon: 'FALCON 9' };
    badge.textContent = badgeMap[F.family] || 'FALCON 9';
    badge.classList.toggle('starship', F.family === 'starship');
    let ab = $('anomaly-badge');
    const anB = (F.raw && F.raw.anomalies) || null;
    const bFlagsAll = (anB && Array.isArray(anB.flags)) ? anB.flags : [];
    // F-30: Only raise anomaly flags from baselines with >= 5 flights; smaller baselines are profile differences
    const bFlags = bFlagsAll.filter(f => f && (f.n || 0) >= 5);
    const bLowFlags = bFlagsAll.filter(f => f && (f.n || 0) < 5);
    const bInc = (anB && Array.isArray(anB.incomplete)) ? anB.incomplete : [];
    const nFlag = bFlags.length;
    const nLow = bLowFlags.length;
    const isSingleFlightFamily = (F.family === 'electron' || F.family === 'newglenn');
    // F-31: Update always-visible affiliation disclaimer line under title
    const discEl = $('disclaimer-line');
    if (discEl) {
      if (F.meta && F.meta.data_source_type === 'nasa_flight_report') {
        discEl.textContent = 'From public NASA flight report; not affiliated with NASA.';
      } else if (F.family === 'electron') {
        discEl.textContent = 'Read from public webcast, not Rocket Lab data. Independent project.';
      } else if (F.family === 'newglenn') {
        discEl.textContent = 'Read from public webcast, not Blue Origin data. Independent project.';
      } else {
        discEl.textContent = 'Read from public launch webcasts and published reports. Independent project, not affiliated with any launch provider.';
      }
    }
    if (!ab) {
      ab = document.createElement('button');
      ab.type = 'button';
      ab.id = 'anomaly-badge';
      ab.className = 'badge anomaly';
      ab.setAttribute('aria-expanded', 'false');
      ab.setAttribute('aria-haspopup', 'dialog');
      badge.insertAdjacentElement('afterend', ab);
    }
    if (anB && anB.status === 'local_csv') {
      ab.hidden = false;
      ab.className = 'badge anomaly local-csv';
      ab.textContent = 'LOCAL CSV REPLAY';
      ab.title = 'LOCAL CSV REPLAY: this flight was loaded from a CSV file in your browser, not from the published webcast extraction. Click for details.';
    } else if (F.meta && F.meta.data_source_type === 'nasa_flight_report') {
      ab.hidden = false;
      ab.className = 'badge anomaly verified';
      ab.textContent = 'NASA FLIGHT REPORT';
      ab.title = 'Official public-domain NASA flight-report telemetry (distinct from webcast overlay OCR). Click for exact NASA source documents.';
    } else if (!anB || anB.status === 'unavailable') {
      ab.hidden = false;
      ab.className = 'badge anomaly unavailable';
      ab.textContent = 'ANOMALY CHECK UNAVAILABLE';
      ab.title = 'ANOMALY CHECK UNAVAILABLE: this flight was not compared against the baseline flights, so it is neither verified nor flagged. Reason: ' +
        String((anB && anB.reason) || 'no anomaly result in this file') +
        '. Click for verification provenance.';
    } else if (nFlag) {
      ab.hidden = false;
      ab.className = 'badge anomaly';
      ab.textContent = 'FLAGGED (' + nFlag + ')';
      ab.title = 'FLAGGED (data/trajectory difference against >=5-flight baseline, not a mission failure): ' + nFlag + ' deviation(s). Click for verification provenance.';
    } else if (nLow > 0 && nFlag === 0) {
      // F-06: deviations that rest on fewer than 5 baseline flights are not flags; show the catalog status
      ab.hidden = false;
      ab.className = 'badge anomaly partial';
      ab.textContent = 'NOT FULLY ASSESSED';
      ab.title = 'NOT FULLY ASSESSED: profile differences rest on fewer than 5 baseline flights, so no flag is raised. Click for verification provenance.';
    } else if (bInc.length || isSingleFlightFamily) {
      ab.hidden = false;
      ab.className = 'badge anomaly partial';
      ab.textContent = 'NOT FULLY ASSESSED';
      ab.title = 'NOT FULLY ASSESSED: fewer than 5 baseline flights or overlay gaps prevented full baseline assessment. Click for verification provenance.';
    } else {
      ab.hidden = false;
      ab.className = 'badge anomaly verified';
      ab.textContent = 'VERIFIED';
      ab.title = 'VERIFIED: every baseline check ran with >=5 baseline flights and none found a deviation. Click for details.';
    }
    const it = $('intro-title');
    if (it) it.textContent = title;

    // legend
    let lg = '';
    for (const v of F.vehicles) {
      lg += '<div class="lg-row"><span class="lg-line" style="--c:' + v.color + '"></span>' + esc(v.label) + '</div>';
    }
    lg += '<div class="lg-row"><span class="lg-line dashed"></span>modelled altitude (not measured)</div>';
    lg += '<div class="lg-row note" id="lg-exag" data-tip="' + TIP_EXAG + '"></div>';
    $('legend').innerHTML = lg;
    this.setExag(this.exag);
    applyTermTips();

    // vehicle panels
    this.panels = [];
    this._buildPanel($('veh-first'), F.first, 'first');
    this._buildPanel($('veh-upper'), F.upper, 'upper');

    // timeline
    $('tl-start').textContent = fmtClock(F.tStart, false);
    $('tl-end').textContent = fmtClock(F.tEnd, false);
    const flags = $('tl-flags');
    flags.innerHTML = '';
    this.flags = [];
    const span = Math.max(1e-6, F.tEnd - F.tStart);
    for (const ev of F.events) {
      const el = document.createElement('div');
      el.className = 'tl-flag';
      el.setAttribute('data-tip', (ev.title || ev.short || 'Mission event') + ' (' + fmtClock(ev.t, false) + ')');
      el.style.setProperty('--c', ev.color);
      el.style.left = (clamp((ev.t - F.tStart) / span, 0, 1) * 100).toFixed(3) + '%';
      const s = document.createElement('span');
      s.textContent = ev.short;
      el.appendChild(s);
      el.addEventListener('pointerdown', (e) => {
        e.stopPropagation();
        if (window.__fr && typeof window.__fr.seek === 'function') window.__fr.seek(ev.t);
      });
      el.addEventListener('click', (e) => {
        e.stopPropagation();
        if (window.__fr && typeof window.__fr.seek === 'function') window.__fr.seek(ev.t);
      });
      flags.appendChild(el);
      this.flags.push({ ev, el, span: s, past: false, frac: clamp((ev.t - F.tStart) / span, 0, 1) });
    }
    applyTermTips();
    this.layout();

    // info panel
    let h = '<h2>' + esc(F.title) + '</h2>';
    const isNasaReport = F.meta && F.meta.data_source_type === 'nasa_flight_report';
    if (isNasaReport) {
      h += '<p class="fr-intro">Interactive 3D replay reconstructed from official public-domain NASA flight documentation (distinct from webcast overlay OCR).</p>';
      h += '<p class="fr-disclaimer">' + esc(F.meta.provenance || '') + '</p>';
      if (Array.isArray(F.meta.sources) && F.meta.sources.length) {
        h += '<h3>OFFICIAL NASA SOURCES</h3><ul>';
        for (const s of F.meta.sources) {
          h += '<li><a href="' + esc(s.url) + '" target="_blank" rel="noopener noreferrer">' + esc(s.label) + '</a></li>';
        }
        h += '</ul>';
      }
      h += '<details class="fr-prov-details"><summary>GENERAL VIEWER CREDITS</summary><p>' + esc(PROVENANCE) + '</p></details>';
    } else {
      h += '<p class="fr-intro">Interactive 3D replay of real orbital launches using speed and altitude read directly from public webcast overlays.</p>';
      h += '<p class="fr-disclaimer">' + esc(PLAIN_DISCLAIMER) + '</p>';
      h += '<details class="fr-prov-details" open><summary>DATA PROVENANCE AND CREDITS</summary><p>' + esc(PROVENANCE) + '</p></details>';
    }
    // T-06: Open Help on the Glossary first; move pipeline assumptions and baseline checks into Method details
    h += '<h3>GLOSSARY</h3><dl class="fr-gloss">';
    for (const g of GLOSSARY) h += '<dt>' + esc(g[0]) + '</dt><dd>' + esc(g[1]) + '</dd>';
    h += '</dl>';
    h += '<details class="fr-prov-details"><summary>METHOD, ASSUMPTIONS &amp; BASELINE CHECKS</summary>';
    if (F.assumptions.length) {
      h += '<h3>ASSUMPTIONS</h3><ul>';
      for (const a of F.assumptions) h += '<li>' + esc(a) + '</li>';
      h += '</ul>';
    }
    const anom = F.anomalies || {status: 'unavailable'};
    const aflags = Array.isArray(anom.flags) ? anom.flags : [];
    const ainc = Array.isArray(anom.incomplete) ? anom.incomplete : [];
    const auninf = Array.isArray(anom.uninformative) ? anom.uninformative : [];
    h += '<h3>BASELINE PROFILE CHECKS</h3>';
    if (anom.status === 'unavailable') {
      h += '<p>Anomaly check unavailable: ' +
        esc(String(anom.reason || 'no anomaly result in this file')) + '</p>';
    } else {
      if (aflags.length) {
        h += '<p>Compared with the other catalog flights of the same vehicle family (this flight left out), the baseline the Sandbox and the catalog use.</p><ul>';
        for (const f of aflags) {
          let tail = '';
          if (f.confidence === 'low') {
            tail += ' [low confidence: n=' + esc(String(f.n)) + ' baseline flights]';
          }
          if (f.kind === 'event') {
            if (f.floor_bound) tail += ' [threshold at the 3 s floor]';
            h += '<li>' + esc(humanTok(f.key)) + ' (' + esc(humanTok(f.vehicle)) + ') at T+' +
              esc(String(f.t)) + ' s is ' + (f.deviation > 0 ? '+' : '') + esc(isNum(f.deviation) ? Number(f.deviation).toFixed(1) : String(f.deviation)) +
              ' s from the baseline median ' + esc(String(f.baseline_median)) + ' s (threshold ' +
              esc(String(f.threshold)) + ' s; ' + esc((f.baseline_names || []).join(', ')) + ')' +
              tail + '</li>';
          } else {
            const qUnit = f.quantity === 'alt_km' ? ' km' : f.quantity === 'speed_kmh' ? ' km/h' : f.quantity === 'proper_g' ? ' g' : f.quantity === 'q_kpa' ? ' kPa' : '';
            const devFmt = isNum(f.max_abs_deviation) ? Number(f.max_abs_deviation).toFixed(1) + qUnit : esc(String(f.max_abs_deviation));
            h += '<li>' + esc(humanTok(f.vehicle)) + ' ' + esc(humanTok(f.quantity)) +
              ' T+' + esc(String(f.t0)) + ' to T+' + esc(String(f.t1)) + ' s, max profile difference ' +
              esc(devFmt) + ' at T+' + esc(String(f.at_t)) + ' s' +
              tail + '</li>';
          }
        }
        h += '</ul>';
      } else {
        h += '<p>No flags against the family baseline.</p>';
      }
      if (ainc.length) {
        h += '<p>Not assessed (' + ainc.length + '):</p><ul>';
        for (const it of ainc.slice(0, 20)) {
          let when = '';
          if (it.t != null) {
            when = ' at T+' + esc(String(it.t)) + ' s';
          } else if (it.t0 != null && it.t1 != null) {
            when = ' T+' + esc(String(it.t0)) + ' to T+' + esc(String(it.t1)) + ' s';
          }
          h += '<li>' + esc(humanTok(it.status)) + ' ' + esc(humanTok(it.kind)) + ' ' +
            esc(humanTok(it.key || it.quantity)) + ' ' + esc(humanTok(it.vehicle)) +
            when + '</li>';
        }
        if (ainc.length > 20) {
          h += '<li>and ' + (ainc.length - 20) + ' more</li>';
        }
        h += '</ul>';
      }
      if (auninf.length) {
        h += '<p>Uninformative checks: ' + auninf.map(u =>
          esc(humanTok(u.key)) + ' (' + esc(humanTok(u.vehicle)) + ', n=' +
          esc(String(u.n)) + '): check cannot flag a realistic deviation (threshold ' +
          esc(String(u.threshold)) + ' s)').join('; ') + '</p>';
      }
    }
    if (F.fills.length) {
      const visibleFills = F.fills.filter((f) => {
        if (!f) return false;
        const v = F.byId[f.vehicle];
        if (!v) return true;
        return !isNum(f.t_a) || f.t_a <= v.t1;
      });
      if (visibleFills.length) {
        h += '<h3>MODELLED ALTITUDE SPANS</h3><ul>';
        for (const f of visibleFills) {
          const v = F.byId[f.vehicle];
          const ta = isNum(f.t_a) ? (v ? Math.max(f.t_a, v.t0) : f.t_a) : null;
          const tb = isNum(f.t_b) ? (v ? Math.min(f.t_b, v.t1) : f.t_b) : null;
          h += '<li>' + esc(v ? v.label : String(f.vehicle || '?')) + ': ' +
            (ta !== null ? fmtClock(ta, false) : '?') + ' to ' + (tb !== null ? fmtClock(tb, false) : '?') +
            (f.kind ? ' (' + esc(f.kind) + ')' : '') + '</li>';
        }
        h += '</ul>';
      }
    }
    h += '</details>';
    h += '<h3>KEYBOARD</h3><p>' +
      '<kbd>Space</kbd> play / pause &nbsp; ' +
      '<kbd>1</kbd>-<kbd>4</kbd> cameras (Globe, Chase, Onboard, Pad) &nbsp; ' +
      '<kbd>[</kbd> <kbd>]</kbd> or <kbd>Shift</kbd>+<kbd>Left</kbd>/<kbd>Right</kbd> prev / next event &nbsp; ' +
      '<kbd>Left</kbd> <kbd>Right</kbd> scrub 5 s &nbsp; ' +
      '<kbd>M</kbd> audio mute / unmute &nbsp; ' +
      '<kbd>R</kbd> restart &nbsp; <kbd>C</kbd> cinematic camera &nbsp; <kbd>X</kbd> altitude exaggeration &nbsp; ' +
      '<kbd>Esc</kbd> close panels</p>';
    const tool = F.meta && F.meta.tool ? String(F.meta.tool) : 'flightreplay';
    h += '<div class="meta">' + esc(tool) + (F.schema ? ' | schema ' + esc(F.schema) : '') +
      ' | site ' + F.site.lat.toFixed(3) + ', ' + F.site.lon.toFixed(3) + ' | azimuth ' + F.azimuth.toFixed(1) + ' deg</div>';
    $('info-body').innerHTML = h;
    applyTermTips();
  }

  _buildPanel(slot, v, role) {
    slot.innerHTML = '';
    if (!v) {
      if (role === 'upper') {
        slot.innerHTML = '<div class="veh-unavail" title="No separate upper stage telemetry overlay was published for this flight.">STAGE 2 TELEMETRY UNAVAILABLE</div>';
      }
      return;
    }
    const el = document.createElement('div');
    el.className = 'veh veh-' + role + ' off';
    el.style.setProperty('--vc', v.color);
    const gauges = gaugeHTML('SPEED', 'km/h', false) + gaugeHTML('ALTITUDE', 'km', true);
    const row = role === 'first' ? gauges + gmeterHTML() : gmeterHTML() + gauges;
    el.innerHTML = '<div class="veh-row">' + row + '</div>' +
      '<button class="chip" type="button" title="Follow this vehicle"><i></i><span>' + esc(v.label) + '</span><em></em></button>';
    slot.appendChild(el);
    const gs = el.querySelectorAll('.gauge');
    const chip = el.querySelector('.chip');
    chip.addEventListener('click', () => this.cb.onFollow && this.cb.onFollow(v.id));
    this.panels.push({
      v, el, role,
      sp: gaugeRefs(gs[0]), al: gaugeRefs(gs[1]),
      gmFill: el.querySelector('.gm-fill'), gmOvl: el.querySelector('.gm-ovl'), gmNum: el.querySelector('.gm-num'),
      chipEm: chip.querySelector('em'),
      off: true, active: false, gTxt: null, gFrac: null, ovl: null, follow: null,
    });
  }

  layout() {
    const box = $('tl-flags');
    const W = box.clientWidth;
    if (!W || !this.flags.length) return;
    const lastEnd = FLAG_LEVELS.map(() => -1e9);
    for (const f of this.flags) {
      f.el.classList.remove('flip', 'nolabel');
      if (f.ev.quiet) {
        f.el.classList.add('nolabel');
        f.el.style.height = '7px';
        continue;
      }
      const x = f.frac * W;
      const w = f.span.offsetWidth + 12;
      const flip = x + w > W;
      const a = flip ? x - w : x - 2, b = flip ? x + 2 : x + w;
      let lvl = -1;
      for (let i = 0; i < FLAG_LEVELS.length; i++) {
        if (lastEnd[i] <= a) { lvl = i; break; }
      }
      if (lvl < 0) {
        f.el.classList.add('nolabel');
        f.el.style.height = '7px';
        continue;
      }
      lastEnd[lvl] = b + 8;
      f.el.style.height = FLAG_LEVELS[lvl] + 'px';
      if (flip) f.el.classList.add('flip');
    }
    if (this.endShown) this._placeEnd();
  }

  // ------------------------------------------------------------ per frame

  _text(key, el, txt) {
    if (this.cache[key] !== txt) { el.textContent = txt; this.cache[key] = txt; }
  }

  update(snap) {
    const F = this.F;
    if (!F) return;
    const t = snap.t;
    const c = this.cache;
    if (isNum(snap.wall)) this.wall = snap.wall;
    const wall = this.wall;

    this._text('clock', $('clock'), fmtClock(t, true));

    // caption
    let now = null, next = null;
    for (const ev of F.events) {
      if (ev.t <= t) {
        // director edit (Grok Bot): after 15 s, the caption stops naming events of a vehicle the camera is not following
        const stale = ev.veh && snap.active && ev.veh !== snap.active && t - ev.t > 15;
        if (!stale && (!ev.quiet || !now)) now = ev;
      }
      else if (!ev.quiet && !next) next = ev;
    }
    const firstDataT = F.first ? F.first.t0 : (F.vehicles[0] ? F.vehicles[0].t0 : 0);
    let capNow = now ? now.title : (t < 0 ? 'COUNTDOWN' : '');
    if (now && now.key === 'liftoff' && t < 0) capNow = 'COUNTDOWN';
    if (firstDataT > 5 && t < firstDataT) {
      capNow = 'TELEMETRY STARTS ' + fmtClock(firstDataT, false);
    } else if (t >= F.tEnd - 0.5) {
      capNow = 'END OF TELEMETRY';
    } else if (now && now.veh && now.veh.role === 'first' && F.upper && t > now.veh.t1 + 60 && t - now.t > 120) {
      capNow = 'UPPER STAGE CRUISE';
    }
    // BH-66: an event caption older than 30 s is replaced by the active vehicle's live phase, so a long burn or coast
    // does not keep announcing a stage event from minutes ago (for example HOT STAGING at T+5:20).
    if (now && !now.quiet && t - now.t > 30 && snap.phase && t < F.tEnd - 0.5 &&
        capNow === now.title && !/^(STANDBY|PRE-LAUNCH|IGNITION|LIFTOFF)$/.test(snap.phase)) {
      capNow = snap.phase;
    }
    // T-03: Blank the caption when the selected vehicle has no telemetry at time t.
    if (snap.active && t > 0 && (t < snap.active.t0 || t > snap.active.t1)) {
      capNow = '';
    }
    this._text('capNow', $('cap-now'), capNow);
    this._text('capNext', $('cap-next'), next ? 'NEXT: ' + next.short + ' ' + fmtClock(next.t, false) : '');

    // vehicle panels
    for (const p of this.panels) {
      const v = p.v;
      const shown = p.role === 'first' || !F.first || t >= v.showFrom - 1e-6;
      if (p.off !== !shown) { p.el.classList.toggle('off', !shown); p.off = !shown; }
      const isActive = snap.active === v;
      if (p.active !== isActive) { p.el.classList.toggle('active', isActive); p.active = isActive; }
      const fol = snap.follow === v.id;
      const vEnded = shown && t > v.t1 + 1.5;
      const chipSub = fol ? 'FOLLOWING' : (vEnded ? 'ENDED ' + fmtClock(v.t1, false) : (v.t0 > 5 && t < v.t0 ? 'STARTS ' + fmtClock(v.t0, false) : ''));
      if (p.follow !== chipSub) { p.chipEm.textContent = chipSub; p.follow = chipSub; }

      const inData = shown && t >= v.t0 && t <= v.t1;
      const tRead = (shown && t > v.t1 && v.t1 >= F.tEnd - 15) ? v.t1 : t;
      const sp = shown ? v.sample('speed_kmh', tRead) : null;
      const al = shown ? v.sample('alt_km', tRead) : null;
      const spEmpty = (inData && sp == null) ? 'NO DATA' : '--';
      const alEmpty = (inData && al == null) ? 'NO DATA' : '--';
      setGauge(p.sp, sp, F.speedMax, sp == null ? spEmpty : fmtInt(sp));
      setGauge(p.al, al, F.altMax, al == null ? alEmpty : (al >= 1000 ? fmtInt(al) : al.toFixed(1)));
      setGaugeGap(p.sp, sp == null && spEmpty === 'NO DATA');
      setGaugeGap(p.al, al == null && alEmpty === 'NO DATA');
      const model = al != null && v.status('alt_status', tRead) === 'model';
      if (p.al.model !== model) { p.al.el.classList.toggle('model', model); p.al.model = model; }

      const atRest = shown && tRead <= 0 && (sp == null || sp <= 1);
      const rawG = atRest ? 1.0 : (shown ? v.sample('proper_g', tRead) : null);
      const g = rawG == null ? null : Math.max(0, rawG);
      const gTxt = g == null ? '--' : g.toFixed(1);
      if (p.gTxt !== gTxt) { p.gmNum.textContent = gTxt; p.gTxt = gTxt; }
      const gFrac = g == null ? '0.000' : clamp(g / G_MAX, 0, 1).toFixed(3);
      if (p.gFrac !== gFrac) { p.gmFill.style.transform = 'scaleY(' + gFrac + ')'; p.gFrac = gFrac; }
      const go = shown ? v.sample('g_overlay', t) : null;
      const ovl = go == null ? '' : (clamp(go / G_MAX, 0, 1) * 100).toFixed(1);
      if (p.ovl !== ovl) {
        if (ovl === '') p.gmOvl.style.opacity = '0';
        else { p.gmOvl.style.opacity = '0.9'; p.gmOvl.style.bottom = ovl + '%'; }
        p.ovl = ovl;
      }
    }

    // dynamic pressure
    const av = snap.active;
    const q = av ? av.sample('q_kpa', t) : null;
    this._text('q', $('q-num'), q == null ? '--' : q.toFixed(1));
    const qMax = F.qPeak > 0 ? F.qPeak : 1;
    const qf = q == null ? '0.000' : clamp(q / qMax, 0, 1).toFixed(3);
    if (c.qf !== qf) { $('q-fill').style.transform = 'scaleX(' + qf + ')'; c.qf = qf; }
    const mq = F.stats.maxQ;
    const hot = (q != null && F.qPeak > 1 && q >= 0.93 * F.qPeak) || (!!mq && q != null && q > 1 && Math.abs(t - mq.t) <= 4);
    if (c.hot !== hot) { $('qrow').classList.toggle('hot', hot); c.hot = hot; }

    // timeline
    const span = Math.max(1e-6, F.tEnd - F.tStart);
    const f = clamp((t - F.tStart) / span, 0, 1);
    const fs = f.toFixed(4);
    if (c.tl !== fs) {
      $('tl-fill').style.transform = 'scaleX(' + fs + ')';
      $('tl-head').style.left = (f * 100).toFixed(2) + '%';
      c.tl = fs;
    }
    for (const fl of this.flags) {
      const past = t >= fl.ev.t;
      if (fl.past !== past) { fl.el.classList.toggle('past', past); fl.past = past; }
    }

    // frame-clock driven overlays
    this._stepToasts(wall);

    if (this.endShown) {
      const e = sm(0, END_FADE, wall - this.endAt);
      const k = e.toFixed(3);
      if (c.end !== k) {
        const el = $('endcard');
        el.style.opacity = k;
        el.style.setProperty('--ec-y', ((1 - e) * 14).toFixed(1) + 'px');
        c.end = k;
      }
    }

    const ie = isNum(snap.intro) && snap.intro >= 0 ? snap.intro : -1;
    const io = ie < 0 ? '0.000' : (sm(0, 0.5, ie) * (1 - sm(1.9, 2.6, ie))).toFixed(3);
    if (c.intro !== io) { this.introEl.style.opacity = io; c.intro = io; }
  }

  // ------------------------------------------------------------ toasts

  _clearToasts() {
    this.toasts = [];
    $('toasts').innerHTML = '';
  }

  _stepToasts(wall) {
    if (!this.toasts.length) return;
    const life = TOAST_HOLD + TOAST_OUT;
    for (let i = this.toasts.length - 1; i >= 0; i--) {
      const o = this.toasts[i];
      const age = wall - o.born;
      if (age >= life || age < -0.001) {
        if (o.el.parentNode) o.el.parentNode.removeChild(o.el);
        this.toasts.splice(i, 1);
        continue;
      }
      const a = sm(0, TOAST_IN, age), b = sm(TOAST_HOLD, life, age);
      const key = a.toFixed(3) + '|' + b.toFixed(3);
      if (o.key === key) continue;
      o.key = key;
      o.el.style.opacity = (a * (1 - b)).toFixed(3);
      o.el.style.transform = 'translateY(' + (-14 * (1 - a) - 8 * b).toFixed(1) + 'px) scale(' + (0.97 + 0.03 * a).toFixed(4) + ')';
    }
  }

  toast(ev, wall) {
    const box = $('toasts');
    while (this.toasts.length >= 3) {
      const old = this.toasts.shift();
      if (old.el.parentNode) old.el.parentNode.removeChild(old.el);
    }
    const el = document.createElement('div');
    el.className = 'toast glass';
    el.style.setProperty('--c', ev.color || '#54c7ff');
    el.innerHTML = '<b>' + esc(ev.title) + '</b>' + (ev.valueText ? '<span>' + esc(ev.valueText) + '</span>' : '') +
      '<em>' + fmtClock(ev.t, false) + '</em>';
    box.appendChild(el);
    this.toasts.push({ el, born: isNum(wall) ? wall : this.wall, key: '' });
  }

  notice(title, detail, color, wall) {
    const box = $('toasts');
    while (this.toasts.length >= 3) {
      const old = this.toasts.shift();
      if (old.el.parentNode) old.el.parentNode.removeChild(old.el);
    }
    const el = document.createElement('div');
    el.className = 'toast glass';
    el.style.setProperty('--c', color || '#54c7ff');
    el.innerHTML = '<b>' + esc(title) + '</b>' + (detail ? '<span>' + esc(detail) + '</span>' : '');
    box.appendChild(el);
    if (typeof window.__frPositionToasts === 'function') window.__frPositionToasts();
    this.toasts.push({ el, born: isNum(wall) ? wall : this.wall, key: '' });
  }

  // ------------------------------------------------------------ end card

  _placeEnd() {
    const el = $('endcard');
    if (this.opts.clean) {
      const r = $('titleblock').getBoundingClientRect();
      el.style.top = Math.round(r.bottom + 12) + 'px';
    } else {
      el.style.top = '';
    }
  }

  showEnd(F, wall) {
    const st = F.stats;
    const cell = (l, v, unit, sub) => '<div class="ec-cell"><div class="ec-l">' + l + '</div><div class="ec-v">' + v +
      (unit ? '<i>' + unit + '</i>' : '') + '</div><div class="ec-s">' + (sub || '&nbsp;') + '</div></div>';
    let g = '';
    if (st.maxQ && isNum(st.maxQ.value)) g += cell('MAX Q', st.maxQ.value.toFixed(1), 'kPa', fmtClock(st.maxQ.t, false));
    else if (F.qPeak > 0) g += cell('MAX Q', F.qPeak.toFixed(1), 'kPa', 'peak in data');
    if (st.meco && isNum(st.meco.value)) g += cell('MECO', fmtInt(st.meco.value), 'km/h', fmtClock(st.meco.t, false));
    else if (st.meco) g += cell('MECO', fmtClock(st.meco.t, false), '', '');
    if (st.seco && isNum(st.seco.value)) g += cell('SECO', fmtInt(st.seco.value), 'km/h', fmtClock(st.seco.t, false));
    else if (st.peakSpeed && st.peakSpeed.value > 0) g += cell('PEAK SPEED', fmtInt(st.peakSpeed.value), 'km/h', esc(st.peakSpeed.veh.label));
    if (st.peakAlt && st.peakAlt.value > 0) {
      g += cell('PEAK ALTITUDE', st.peakAlt.value.toFixed(1), 'km',
        esc(st.peakAlt.veh.label) + (st.peakAlt.model ? ' (modelled)' : '') + ' ' + fmtClock(st.peakAlt.t, false));
    }
    g += cell('DURATION', fmtClock(st.duration, false), '', 'end of telemetry');
    const el = $('endcard');
    el.innerHTML = '<button class="ec-close" type="button" data-act="close-end" aria-label="Close summary" title="Close">&times;</button><div class="ec-kicker">REPLAY COMPLETE</div><h2>' + esc(F.title) + '</h2>' +
      '<div class="ec-grid">' + g + '</div>' +
      '<div class="ec-foot"><span>Read from the webcast overlay by flightreplay. No webcast footage is included.</span>' +
      '<span class="ec-actions"><button class="btn ctl ec-report" type="button" data-act="report-accuracy" aria-expanded="false" title="Tell us how close this replay looks to the webcast">Report accuracy</button>' +
      '<button class="btn ctl" type="button" data-act="replay">REPLAY</button></span></div>';
    if (this.endFb) this.endFb.close();
    const repBtn = el.querySelector('.ec-report');
    this.endFb = createFeedback({
      getContext: () => (this.cb.getFeedbackCtx ? this.cb.getFeedbackCtx() : {}),
      onToggle: (on) => { document.body.classList.toggle('ec-fb-open', on); if (repBtn) { repBtn.classList.toggle('on', on); repBtn.setAttribute('aria-expanded', on ? 'true' : 'false'); } this._placeEnd(); if (on) requestAnimationFrame(() => { try { this.endFb.root.scrollIntoView({ block: 'nearest' }); } catch (e) { /* ignore */ } }); },
    });
    this.endFb.root.classList.add('ec-fb');
    el.appendChild(this.endFb.root);
    this._placeEnd();
    el.style.opacity = '0';
    el.style.setProperty('--ec-y', '14px');
    el.classList.add('show');
    this.endShown = true;
    applyTermTips();
    this.endAt = isNum(wall) ? wall : this.wall;
    this.cache.end = null;
  }

  hideEnd() {
    if (!this.endShown) return;
    this.endShown = false;
    const el = $('endcard');
    el.classList.remove('show');
    el.style.opacity = '0';
    if (this.endFb) this.endFb.close();
    this.cache.end = null;
  }
}
