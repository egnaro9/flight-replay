// flightreplay viewer - 2D canvas sparkline charts (static layer cached, playhead layer per frame).
import { isNum, clamp, fmtInt, niceCeil } from './hud.js?v=20261221l';
import { readout, fmtT } from './readout.js?v=20261221l';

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
    this.ov = null;            // BH-105: optional Sim vs Real overlay {name, t, series, shift}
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
        w: 0, h: 0, dpr: 1, max: 1, baseMax: 1, spans: [], ovSpan: null,
      };
    });
    const mark = () => { this.dirty = true; };
    if (typeof ResizeObserver !== 'undefined') {
      this.ro = new ResizeObserver(mark);
      for (const c of this.charts) this.ro.observe(c.plot);
    }
    window.addEventListener('resize', mark);

    // hover readout tooltip (shared by all charts)
    this.tip = document.createElement('div');
    this.tip.className = 'ro-tip';
    this.tip.hidden = true;
    document.body.appendChild(this.tip);
    for (const c of this.charts) {
      c.plot.addEventListener('pointermove', (e) => this._hover(c, e));
      c.plot.addEventListener('pointerleave', () => this._hideTip());
      c.plot.addEventListener('pointercancel', () => this._hideTip());
    }
  }

  _hideTip() { this.tip.hidden = true; }

  _hover(c, e) {
    const F = this.F;
    if (!F || c.w <= 0) { this._hideTip(); return; }
    const r = c.plot.getBoundingClientRect();
    const x = e.clientX - r.left;
    const frac = clamp((x - ML) / Math.max(1, c.w - ML - MR), 0, 1);
    const t = F.tStart + frac * (F.tEnd - F.tStart);
    const tip = this.tip;
    tip.textContent = '';
    const add = (cls, txt, color) => {
      const d = document.createElement('div');
      if (cls) d.className = cls;
      if (color) d.style.color = color;
      d.textContent = txt;
      tip.appendChild(d);
    };
    add('ro-t', fmtT(t));
    for (const v of F.vehicles) {
      if (v.role === 'upper' && F.first && t < v.showFrom - 1e-6) continue;
      add('ro-veh', v.label, v.color);
      for (const f of readout(v, t).fields) {
        if (f.value == null) add('ro-wh', f.label + ': ' + f.text);
        else add('', f.label + ': ' + f.text + ' [' + f.status + ']');
      }
    }
    tip.hidden = false;
    const tw = tip.offsetWidth, th = tip.offsetHeight;
    let left = e.clientX + 14, top = e.clientY + 14;
    if (left + tw > window.innerWidth - 8) left = e.clientX - 14 - tw;
    if (top + th > window.innerHeight - 8) top = window.innerHeight - 8 - th;
    tip.style.left = Math.max(4, left) + 'px';
    tip.style.top = Math.max(4, top) + 'px';
  }

  setFlight(F) {
    this.F = F;
    this._hideTip();
    for (const c of this.charts) {
      const k = c.def.key;
      if (k === 'speed_kmh') c.max = F.speedMax;
      else if (k === 'alt_km') c.max = F.altMax;
      else if (k === 'proper_g') c.max = 6;
      else c.max = niceCeil(Math.max(10, F.qPeak || 0) * 1.05);
      c.baseMax = c.max;
      c.vals.innerHTML = '';
      c.ovSpan = null;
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
    if (this.ov) this._applyOverlayScale();
  }

  // BH-105: Sim vs Real. ov = { name, t: Float64Array, series: { speed_kmh, alt_km, proper_g, q_kpa }, shift } or null to clear.
  setOverlay(ov) {
    this.ov = ov || null;
    this._applyOverlayScale();
    for (const c of this.charts) {
      if (c.ovSpan) { c.ovSpan.remove(); c.ovSpan = null; }
      if (this.ov && this.ov.series[c.def.key]) {
        const s = document.createElement('span');
        s.className = 'ch-sim';
        s.textContent = 'SIM --';
        c.vals.appendChild(s);
        c.ovSpan = s; c.ovTxt = 'SIM --';
      }
    }
    this.dirty = true;
    this.lastT = NaN;
  }
  setOverlayShift(sec) { if (this.ov) { this.ov.shift = Number.isFinite(sec) ? sec : 0; this.dirty = true; this.lastT = NaN; } }
  _applyOverlayScale() {
    for (const c of this.charts) {
      c.max = c.baseMax;
      const a = this.ov && this.ov.series[c.def.key];
      if (a) {
        let m = 0;
        for (let i = 0; i < a.length; i++) if (a[i] > m) m = a[i];
        if (m > c.baseMax) c.max = niceCeil(m * 1.05);
      }
    }
  }
  // linear interpolation inside the overlay's own time span; no extrapolation
  overlaySample(key, t) {
    const ov = this.ov;
    if (!ov || !ov.series[key]) return null;
    const a = ov.series[key], tt = ov.t, tq = t - (ov.shift || 0), n = tt.length;
    if (!(tq >= tt[0] && tq <= tt[n - 1])) return null;
    let lo = 0, hi = n - 1;
    while (hi - lo > 1) { const m = (lo + hi) >> 1; if (tt[m] <= tq) lo = m; else hi = m; }
    const y0 = a[lo], y1 = a[hi];
    if (!Number.isFinite(y0) || !Number.isFinite(y1)) return Number.isFinite(y0) && tq === tt[lo] ? y0 : null;
    const f = tt[hi] > tt[lo] ? (tq - tt[lo]) / (tt[hi] - tt[lo]) : 0;
    return y0 + (y1 - y0) * f;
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
    const dpr = Math.min(window.devicePixelRatio || 1, window.innerWidth <= 640 ? 3 : 2);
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

    // BH-105: Sim vs Real overlay line (dashed magenta, never mixed with the observed vehicle colours)
    const ov = this.ov, oa = ov && ov.series[def.key];
    if (oa) {
      ctx.strokeStyle = '#ff5ad8';
      ctx.lineWidth = 1.4;
      ctx.globalAlpha = 0.95;
      ctx.setLineDash([5, 3]);
      ctx.beginPath();
      let pen = false;
      const sh = ov.shift || 0;
      for (let i = 0; i < oa.length; i++) {
        const tt = ov.t[i] + sh;
        if (!Number.isFinite(oa[i]) || tt < F.tStart - 1 || tt > F.tEnd + 1) { pen = false; continue; }
        const x = this._x(c, tt), y = this._y(c, oa[i]);
        if (pen) ctx.lineTo(x, y); else ctx.moveTo(x, y);
        pen = true;
      }
      ctx.stroke();
      ctx.setLineDash([]);
      ctx.globalAlpha = 1;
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
    if (c.ovSpan) {
      const sv = this.overlaySample(def.key, t);
      let st = 'SIM --';
      if (sv != null) {
        st = 'SIM ' + def.fmt(sv);
        const y = this._y(c, sv);
        ctx.fillStyle = '#ff5ad8';
        ctx.globalAlpha = 0.25;
        ctx.beginPath(); ctx.arc(x, y, 6, 0, Math.PI * 2); ctx.fill();
        ctx.globalAlpha = 1;
        ctx.beginPath(); ctx.arc(x, y, 2.6, 0, Math.PI * 2); ctx.fill();
        ctx.strokeStyle = 'rgba(4, 6, 11, 0.9)';
        ctx.stroke();
      }
      if (c.ovTxt !== st) { c.ovSpan.textContent = st; c.ovTxt = st; }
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
