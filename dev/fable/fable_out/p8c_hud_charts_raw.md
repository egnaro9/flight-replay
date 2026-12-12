=== FILE: viewer/hud.js ===
```js
// flightreplay viewer - HUD: title block, gauges, clock, toasts, timeline, end card, info panel.

export const isNum = (x) => typeof x === 'number' && isFinite(x);
export const clamp = (x, a, b) => (x < a ? a : x > b ? b : x);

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

function esc(s) {
  return String(s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
}

function fmtClock(t, long) {
  const neg = t < 0;
  const s = neg ? Math.ceil(-t) : Math.floor(t);
  const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), ss = s % 60;
  const body = (long || h > 0) ? pad2(h) + ':' + pad2(m) + ':' + pad2(ss) : pad2(m) + ':' + pad2(ss);
  return 'T' + (neg && s > 0 ? '-' : '+') + body;
}

const PROVENANCE = 'Telemetry read from the SpaceX webcast overlay by flightreplay. Speed is Earth-relative; ' +
  'downrange and ground track are approximate (fixed launch azimuth, spherical Earth). No webcast footage is included.';

const GR = 44, GC = 2 * Math.PI * GR, GL = GC * 0.75;
const G_MAX = 6;
const FLAG_LEVELS = [12, 24, 36, 48];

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
    txt: null, da: null, vis: null, model: false,
  };
}

function setGauge(g, value, max, text) {
  const txt = value == null ? '--' : text;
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
    this.toastTimers = [];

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

  setIndex(index) {
    const sel = $('flight-select');
    sel.innerHTML = '';
    for (const e of index) {
      const o = document.createElement('option');
      o.value = e.name;
      o.textContent = e.title || e.name;
      sel.appendChild(o);
    }
  }
  setFlightSelection(name) { $('flight-select').value = name; }
  setPlaying(on) { $('btn-play').classList.toggle('playing', !!on); }
  setSpeed(x) { for (const o of this.speedBtns) o.b.classList.toggle('on', Math.abs(o.s - x) < 1e-6); }
  setMode(m) { $('btn-cine').classList.toggle('on', m === 'cine'); }
  setChartsOpen(on) { $('btn-charts').classList.toggle('on', !!on); }
  setExag(x) {
    this.exag = x;
    const el = $('lg-exag');
    if (el) el.textContent = 'ALTITUDE x' + (Math.round(x * 10) / 10) + ' (exaggerated for visibility)';
  }
  showInfo(v) {
    const el = $('info');
    const on = v === undefined ? !el.classList.contains('show') : !!v;
    el.classList.toggle('show', on);
  }

  // ------------------------------------------------------------ flight setup

  setFlight(F) {
    this.F = F;
    this.cache = {};
    this._clearToasts();

    // title block
    let title = F.title, date = '';
    const m = /^(.*\S)\s*\(([^)]+)\)\s*$/.exec(title);
    if (m) { title = m[1]; date = m[2]; }
    $('title').textContent = title;
    $('subtitle').textContent = F.site.name + (date ? '  -  ' + date : '');
    const badge = $('badge');
    badge.textContent = F.family === 'starship' ? 'STARSHIP' : 'FALCON 9';
    badge.classList.toggle('starship', F.family === 'starship');

    // legend
    let lg = '';
    for (const v of F.vehicles) {
      lg += '<div class="lg-row"><span class="lg-line" style="--c:' + v.color + '"></span>' + esc(v.label) + '</div>';
    }
    lg += '<div class="lg-row"><span class="lg-line dashed"></span>modelled altitude (not measured)</div>';
    lg += '<div class="lg-row note" id="lg-exag"></div>';
    $('legend').innerHTML = lg;
    this.setExag(this.exag);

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
      el.style.setProperty('--c', ev.color);
      el.style.left = (clamp((ev.t - F.tStart) / span, 0, 1) * 100).toFixed(3) + '%';
      const s = document.createElement('span');
      s.textContent = ev.short;
      el.appendChild(s);
      flags.appendChild(el);
      this.flags.push({ ev, el, span: s, past: false, frac: clamp((ev.t - F.tStart) / span, 0, 1) });
    }
    this.layout();

    // info panel
    let h = '<h2>' + esc(F.title) + '</h2>';
    h += '<h3>DATA PROVENANCE</h3><p>' + esc(PROVENANCE) + '</p>';
    if (F.assumptions.length) {
      h += '<h3>ASSUMPTIONS</h3><ul>';
      for (const a of F.assumptions) h += '<li>' + esc(a) + '</li>';
      h += '</ul>';
    }
    if (F.fills.length) {
      h += '<h3>MODELLED ALTITUDE SPANS</h3><ul>';
      for (const f of F.fills) {
        if (!f) continue;
        const v = F.byId[f.vehicle];
        h += '<li>' + esc(v ? v.label : String(f.vehicle || '?')) + ': ' +
          (isNum(f.t_a) ? fmtClock(f.t_a, false) : '?') + ' to ' + (isNum(f.t_b) ? fmtClock(f.t_b, false) : '?') +
          (f.kind ? ' (' + esc(f.kind) + ')' : '') + '</li>';
      }
      h += '</ul>';
    }
    h += '<h3>KEYBOARD</h3><p><kbd>Space</kbd> play / pause &nbsp; <kbd>1</kbd>-<kbd>5</kbd> speed &nbsp; ' +
      '<kbd>R</kbd> restart &nbsp; <kbd>C</kbd> cinematic camera &nbsp; <kbd>X</kbd> altitude exaggeration &nbsp; ' +
      '<kbd>Left</kbd> <kbd>Right</kbd> seek 10 s</p>';
    const tool = F.meta && F.meta.tool ? String(F.meta.tool) : 'flightreplay';
    h += '<div class="meta">' + esc(tool) + (F.schema ? ' | schema ' + esc(F.schema) : '') +
      ' | site ' + F.site.lat.toFixed(3) + ', ' + F.site.lon.toFixed(3) + ' | azimuth ' + F.azimuth.toFixed(1) + ' deg</div>';
    $('info-body').innerHTML = h;
  }

  _buildPanel(slot, v, role) {
    slot.innerHTML = '';
    if (!v) return;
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
      lastEnd[lvl] = b;
      f.el.style.height = FLAG_LEVELS[lvl] + 'px';
      if (flip) f.el.classList.add('flip');
    }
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

    this._text('clock', $('clock'), fmtClock(t, true));

    // caption
    let now = null, next = null;
    for (const ev of F.events) {
      if (ev.t <= t) { if (!ev.quiet || !now) now = ev; }
      else if (!ev.quiet && !next) next = ev;
    }
    let capNow = now ? now.title : (t < 0 ? 'COUNTDOWN' : '');
    if (now && now.key === 'liftoff' && t < 0) capNow = 'COUNTDOWN';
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
      if (p.follow !== fol) { p.chipEm.textContent = fol ? 'FOLLOWING' : ''; p.follow = fol; }

      const sp = shown ? v.sample('speed_kmh', t) : null;
      const al = shown ? v.sample('alt_km', t) : null;
      setGauge(p.sp, sp, F.speedMax, sp == null ? '' : fmtInt(sp));
      setGauge(p.al, al, F.altMax, al == null ? '' : (al >= 1000 ? fmtInt(al) : al.toFixed(1)));
      const model = al != null && v.status('alt_status', t) === 'model';
      if (p.al.model !== model) { p.al.el.classList.toggle('model', model); p.al.model = model; }

      const g = shown ? v.sample('proper_g', t) : null;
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
  }

  // ------------------------------------------------------------ toasts

  _clearToasts() {
    for (const id of this.toastTimers) clearTimeout(id);
    this.toastTimers = [];
    $('toasts').innerHTML = '';
  }

  toast(ev) {
    const box = $('toasts');
    while (box.children.length >= 3) box.removeChild(box.firstChild);
    const el = document.createElement('div');
    el.className = 'toast glass';
    el.style.setProperty('--c', ev.color || '#54c7ff');
    el.innerHTML = '<b>' + esc(ev.title) + '</b>' + (ev.valueText ? '<span>' + esc(ev.valueText) + '</span>' : '') +
      '<em>' + fmtClock(ev.t, false) + '</em>';
    box.appendChild(el);
    this.toastTimers.push(setTimeout(() => {
      el.classList.add('out');
      this.toastTimers.push(setTimeout(() => { if (el.parentNode) el.parentNode.removeChild(el); }, 480));
    }, 3000));
    if (this.toastTimers.length > 40) this.toastTimers.splice(0, 20);
  }

  // ------------------------------------------------------------ end card

  showEnd(F) {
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
    el.innerHTML = '<div class="ec-kicker">REPLAY COMPLETE</div><h2>' + esc(F.title) + '</h2>' +
      '<div class="ec-grid">' + g + '</div>' +
      '<div class="ec-foot"><span>Read from the webcast overlay by flightreplay. No webcast footage is included.</span>' +
      '<button class="btn ctl" type="button" data-act="replay">REPLAY</button></div>';
    el.classList.add('show');
    this.endShown = true;
  }

  hideEnd() {
    if (!this.endShown) return;
    this.endShown = false;
    $('endcard').classList.remove('show');
  }
}
```

=== FILE: viewer/charts.js ===
```js
// flightreplay viewer - 2D canvas sparkline charts (static layer cached, playhead layer per frame).
import { isNum, clamp, fmtInt, niceCeil } from './hud.js';

const DEFS = [
  { key: 'speed_kmh', title: 'SPEED', unit: 'km/h', fmt: (v) => fmtInt(v) },
  { key: 'alt_km', title: 'ALTITUDE', unit: 'km', fmt: (v) => v.toFixed(1), model: true },
  { key: 'proper_g', title: 'ACCELERATION', unit: 'g', fmt: (v) => v.toFixed(2), dots: 'g_overlay' },
  { key: 'q_kpa', title: 'DYNAMIC PRESSURE', unit: 'kPa', fmt: (v) => v.toFixed(1) },
];
const ML = 36, MR = 5, MT = 5, MB = 3;

function axisLabel(v) {
  if (v >= 1000) return (Math.round(v / 100) / 10) + 'k';
  return String(Math.round(v * 10) / 10);
}

export class Charts {
  constructor(root) {
    this.root = root;
    this.F = null;
    this.dirty = true;
    this.lastT = NaN;
    this.app = document.getElementById('app');
    this.charts = DEFS.map((def) => {
      const el = document.createElement('div');
      el.className = 'chart';
      el.innerHTML = '<div class="ch-head"><span class="ch-title">' + def.title + '<i>' + def.unit + '</i></span>' +
        '<span class="ch-vals"></span></div><div class="ch-plot"><canvas></canvas><canvas></canvas></div>';
      root.appendChild(el);
      const cv = el.querySelectorAll('canvas');
      return {
        def, el, vals: el.querySelector('.ch-vals'), plot: el.querySelector('.ch-plot'),
        base: cv[0], over: cv[1], bctx: cv[0].getContext('2d'), octx: cv[1].getContext('2d'),
        w: 0, h: 0, dpr: 1, max: 1, spans: [],
      };
    });
    const mark = () => { this.dirty = true; };
    if (typeof ResizeObserver !== 'undefined') {
      this.ro = new ResizeObserver(mark);
      for (const c of this.charts) this.ro.observe(c.plot);
    }
    window.addEventListener('resize', mark);
  }

  setFlight(F) {
    this.F = F;
    for (const c of this.charts) {
      const k = c.def.key;
      if (k === 'speed_kmh') c.max = F.speedMax;
      else if (k === 'alt_km') c.max = F.altMax;
      else if (k === 'proper_g') c.max = 6;
      else c.max = niceCeil(Math.max(10, F.qPeak || 0) * 1.05);
      c.vals.innerHTML = '';
      c.spans = F.vehicles.map((v) => {
        const s = document.createElement('span');
        s.style.color = v.color;
        s.textContent = '--';
        c.vals.appendChild(s);
        return { v, el: s, txt: '--' };
      });
    }
    const t0 = document.getElementById('ch-t0'), t1 = document.getElementById('ch-t1');
    const lab = (t) => {
      const s = Math.abs(Math.round(t));
      const m = Math.floor(s / 60), ss = s % 60;
      return 'T' + (t < 0 ? '-' : '+') + (m < 10 ? '0' : '') + m + ':' + (ss < 10 ? '0' : '') + ss;
    };
    if (t0) t0.textContent = lab(F.tStart);
    if (t1) t1.textContent = lab(F.tEnd);
    this.dirty = true;
    this.lastT = NaN;
  }

  _x(c, t) {
    const F = this.F;
    const span = Math.max(1e-6, F.tEnd - F.tStart);
    return ML + clamp((t - F.tStart) / span, 0, 1) * (c.w - ML - MR);
  }
  _y(c, v) {
    return c.h - MB - clamp(v / c.max, 0, 1) * (c.h - MT - MB);
  }

  _resize(c) {
    const w = c.plot.clientWidth, h = c.plot.clientHeight;
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    if (w < 8 || h < 8) { c.w = 0; c.h = 0; return false; }
    if (w !== c.w || h !== c.h || dpr !== c.dpr) {
      c.w = w; c.h = h; c.dpr = dpr;
      for (const cv of [c.base, c.over]) {
        cv.width = Math.round(w * dpr);
        cv.height = Math.round(h * dpr);
      }
    }
    return true;
  }

  _drawStatic(c) {
    const F = this.F, ctx = c.bctx, def = c.def;
    ctx.setTransform(c.dpr, 0, 0, c.dpr, 0, 0);
    ctx.clearRect(0, 0, c.w, c.h);
    ctx.lineWidth = 1;
    ctx.setLineDash([]);
    ctx.globalAlpha = 1;

    // grid and axis labels
    ctx.font = '9px "JetBrains Mono", "SF Mono", Consolas, Menlo, monospace';
    ctx.textAlign = 'right';
    ctx.fillStyle = 'rgba(134, 150, 176, 0.75)';
    const fr = [0, 0.5, 1];
    for (const f of fr) {
      const y = Math.round(this._y(c, f * c.max)) + 0.5;
      ctx.strokeStyle = f === 0 ? 'rgba(150, 185, 255, 0.22)' : 'rgba(150, 185, 255, 0.08)';
      ctx.beginPath(); ctx.moveTo(ML, y); ctx.lineTo(c.w - MR, y); ctx.stroke();
      ctx.textBaseline = f === 1 ? 'top' : f === 0 ? 'bottom' : 'middle';
      ctx.fillText(axisLabel(f * c.max), ML - 6, f === 1 ? y - 2 : f === 0 ? y + 2 : y);
    }

    // event lines
    for (const ev of F.events) {
      if (ev.quiet) continue;
      const x = Math.round(this._x(c, ev.t)) + 0.5;
      ctx.globalAlpha = 0.26;
      ctx.strokeStyle = ev.color;
      ctx.beginPath(); ctx.moveTo(x, MT); ctx.lineTo(x, c.h - MB); ctx.stroke();
    }
    ctx.globalAlpha = 1;

    // series
    ctx.lineJoin = 'round';
    ctx.lineCap = 'round';
    for (const v of F.vehicles) {
      const a = v.d[def.key];
      if (!Array.isArray(a)) continue;
      const st = def.model && Array.isArray(v.d.alt_status) ? v.d.alt_status : null;
      const from = v.role === 'upper' && F.first ? v.showFrom : -Infinity;
      ctx.strokeStyle = v.color;
      ctx.lineWidth = 1.5;
      for (let pass = 0; pass < (st ? 2 : 1); pass++) {
        const dashed = pass === 1;
        ctx.setLineDash(dashed ? [3, 3] : []);
        ctx.globalAlpha = dashed ? 0.7 : 0.95;
        ctx.beginPath();
        let pen = false, prevModel = false;
        for (let i = 0; i < v.n; i++) {
          if (!isNum(a[i]) || v.t[i] < from) { pen = false; continue; }
          const x = this._x(c, v.t[i]), y = this._y(c, a[i]);
          const isModel = !!st && st[i] === 'model';
          if (pen && (isModel || prevModel) === dashed) ctx.lineTo(x, y);
          else ctx.moveTo(x, y);
          pen = true; prevModel = isModel;
        }
        ctx.stroke();
      }
      ctx.setLineDash([]);
      ctx.globalAlpha = 1;

      if (def.dots && Array.isArray(v.d[def.dots])) {
        const o = v.d[def.dots];
        ctx.fillStyle = '#ffffff';
        ctx.globalAlpha = 0.55;
        let k = 0;
        for (let i = 0; i < v.n; i++) {
          if (!isNum(o[i]) || v.t[i] < from) continue;
          if ((k++ % 4) !== 0) continue;
          ctx.beginPath();
          ctx.arc(this._x(c, v.t[i]), this._y(c, o[i]), 1.1, 0, Math.PI * 2);
          ctx.fill();
        }
        ctx.globalAlpha = 1;
      }
    }
  }

  _drawOver(c, t) {
    const F = this.F, ctx = c.octx, def = c.def;
    ctx.setTransform(c.dpr, 0, 0, c.dpr, 0, 0);
    ctx.clearRect(0, 0, c.w, c.h);
    const x = this._x(c, t);
    const xl = Math.round(x) + 0.5;
    ctx.lineWidth = 1;
    ctx.strokeStyle = 'rgba(255, 255, 255, 0.7)';
    ctx.beginPath(); ctx.moveTo(xl, MT - 2); ctx.lineTo(xl, c.h - MB); ctx.stroke();
    for (const s of c.spans) {
      const v = s.v;
      const hidden = v.role === 'upper' && F.first && t < v.showFrom - 1e-6;
      const val = hidden ? null : v.sample(def.key, t);
      let txt = '--';
      if (val != null) {
        txt = def.fmt(val);
        const y = this._y(c, val);
        ctx.fillStyle = v.color;
        ctx.globalAlpha = 0.25;
        ctx.beginPath(); ctx.arc(x, y, 6, 0, Math.PI * 2); ctx.fill();
        ctx.globalAlpha = 1;
        ctx.beginPath(); ctx.arc(x, y, 2.6, 0, Math.PI * 2); ctx.fill();
        ctx.strokeStyle = 'rgba(4, 6, 11, 0.9)';
        ctx.stroke();
      }
      if (s.txt !== txt) { s.el.textContent = txt; s.txt = txt; }
    }
  }

  update(t) {
    if (!this.F) return;
    if (!this.app.classList.contains('charts-open')) { this.lastT = NaN; return; }
    const redraw = this.dirty;
    if (redraw) {
      this.dirty = false;
      for (const c of this.charts) {
        if (this._resize(c)) this._drawStatic(c);
      }
    }
    if (!redraw && t === this.lastT) return;
    this.lastT = t;
    for (const c of this.charts) {
      if (c.w > 0) this._drawOver(c, t);
    }
  }
}
```

Notes:
- Neither file has been run in a browser; both were written against the ids, classes and method calls in app.js, index.html and style.css.
- `hud.js` adds one id of its own, `lg-exag` (the "ALTITUDE x6" legend row), created inside `#legend`.
- `niceCeil` uses the steps 1, 1.5, 2, 2.5, 3, 4, 5, 6, 8, 10, so a 27,500 km/h peak gives a 30,000 gauge scale.
- Charts skip all drawing while the panel is closed and redraw the static layer on resize via ResizeObserver; the acceleration chart is fixed at 0 to 6 g to match the G meter.
- The upper stage is plotted and read out only from `showFrom` (staging) onward.