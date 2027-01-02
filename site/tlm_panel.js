// flightreplay viewer - compact live telemetry panel and Raptor engine ring (BH-105, clean-room, fail-closed).
// Every number comes from readout(), which only returns a value when its status says it is evidence (read, filled, model).
// Mach is derived from the shown speed and altitude with a standard atmosphere and is always tagged MODEL.
// Propellant is deliberately not shown: no flight carries an observed propellant channel, so any bar would be invented.
// The engine ring shows the webcast engine COUNT (engine_cues in the flight JSON), held at the last observed value.
import { readout } from './readout.js?v=20270102a';

const NS = 'http://www.w3.org/2000/svg';
const isNum = (x) => typeof x === 'number' && isFinite(x);

function soundKmh(altKm) {
  if (!isNum(altKm) || altKm >= 86.0) return null;
  const h = Math.max(0, altKm);
  let T;
  if (h < 11) T = 288.15 - 6.5 * h;
  else if (h < 20) T = 216.65;
  else if (h < 32) T = 216.65 + 1.0 * (h - 20);
  else if (h < 47) T = 228.65 + 2.8 * (h - 32);
  else if (h < 51) T = 270.65;
  else if (h < 71) T = 270.65 - 2.8 * (h - 51);
  else T = 214.65 - 2.0 * (h - 71);
  return Math.sqrt(1.4 * 287.05287 * Math.max(150, T)) * 3.6;
}

// Engine positions on a 64 x 64 viewBox. Order is centre first, then the middle ring, then the outer ring, so a count of 13 reads
// as 3 centre + 10 middle, matching how the webcast ring fills. Which individual engines are lit is NOT read, only the count.
function layoutFor(total) {
  const pts = [];
  const ring = (n, r, rot) => { for (let i = 0; i < n; i++) { const a = rot + (i / n) * Math.PI * 2; pts.push([32 + r * Math.cos(a), 32 + r * Math.sin(a)]); } };
  if (total >= 33) { ring(3, 5.6, -Math.PI / 2); ring(10, 15, -Math.PI / 2); ring(20, 25.2, -Math.PI / 2); return { pts, rad: [2.6, 2.7, 2.5] , split: [3, 13] }; }
  ring(3, 6.5, Math.PI / 2); ring(3, 19, Math.PI / 2 + Math.PI / 3);
  return { pts, rad: [4.2, 4.6], split: [3] };
}

function engineCount(cues, role, t) {
  if (!Array.isArray(cues)) return null;
  const want = role === 'first' ? ['booster', 'first'] : ['ship', 'upper'];
  const c = cues.find((x) => x && want.indexOf(String(x.vehicle || '').toLowerCase()) >= 0);
  if (!c || !Array.isArray(c.t) || !Array.isArray(c.engines) || !c.t.length || c.t.length !== c.engines.length) return null;
  if (!(t >= c.t[0])) return null;                 // before the first webcast reading: nothing observed yet
  let k = 0;
  for (let i = 0; i < c.t.length; i++) { if (c.t[i] <= t) k = i; else break; }
  return { n: c.engines[k], at: c.t[k] };
}

function el(tag, cls, text) { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; }
function fmtAt(t) { const s = Math.abs(Math.round(t)); return 'T' + (t < 0 ? '-' : '+') + Math.floor(s / 60) + ':' + String(s % 60).padStart(2, '0'); }

export class TlmPanel {
  constructor() {
    const p = el('aside', 'tlm-panel glass');
    p.id = 'tlm-panel';
    p.hidden = true;
    p.setAttribute('aria-label', 'Live telemetry');
    const head = el('div', 'tlm-head');
    this.title = el('span', 'tlm-title', 'LIVE DATA');
    this.veh = el('span', 'tlm-veh', '');
    const x = el('button', 'tlm-x', '\u00d7'); x.type = 'button'; x.setAttribute('aria-label', 'Hide telemetry panel');
    x.addEventListener('click', (e) => { e.stopPropagation(); this.setVisible(false); if (this.onClose) this.onClose(); });
    head.append(this.title, this.veh, x);
    this.grid = el('div', 'tlm-grid');
    this.cells = {};
    for (const [k, label, unit] of [['speed_kmh', 'SPEED', 'km/h'], ['alt_km', 'ALTITUDE', 'km'], ['mach', 'MACH', ''], ['q_kpa', 'DYN PRESSURE', 'kPa'], ['proper_g', 'ACCEL', 'g'], ['t', 'MISSION T', '']]) {
      const c = el('div', 'tlm-cell');
      const l = el('span', 'tlm-l', label), v = el('b', 'tlm-v', '--'), u = el('i', 'tlm-u', unit), s = el('em', 'tlm-s', '');
      c.append(l, v, u, s);
      this.grid.appendChild(c);
      this.cells[k] = { c, v, s, txt: '--', tag: '' };
    }
    this.rings = el('div', 'tlm-rings');
    this.rings.hidden = true;
    this.ringBoxes = [];
    this.foot = el('div', 'tlm-foot', 'READ is from the webcast overlay, MODEL is computed. Propellant is not shown: no observed data.');
    p.append(head, this.grid, this.rings, this.foot);
    this.el = p;
    this.on = false;
    this.F = null;
    this.lastWall = -1;
    document.body.appendChild(p);
  }

  setVisible(on) {
    this.on = !!on;
    this.el.hidden = !this.on;
    document.body.classList.toggle('tlm-on', this.on);
    if (this.on) this.lastWall = -1;
  }
  isOn() { return this.on; }
  hasRings() { return !!(this.F && Array.isArray(this.F.engineCues) && this.F.engineCues.length); }

  setFlight(F) {
    this.F = F;
    this.rings.textContent = '';
    this.ringBoxes = [];
    const has = this.hasRings() && F.family === 'starship';
    this.rings.hidden = !has;
    this.el.classList.toggle('tlm-has-rings', has);
    if (has) {
      for (const [role, total, label] of [['first', 33, 'BOOSTER'], ['upper', 6, 'SHIP']]) {
        if (!engineCount(F.engineCues, role, 1e9)) continue;
        const box = el('div', 'tlm-ring');
        const svg = document.createElementNS(NS, 'svg');
        svg.setAttribute('viewBox', '0 0 64 64'); svg.setAttribute('class', 'tlm-ring-svg'); svg.setAttribute('role', 'img');
        const lay = layoutFor(total);
        const dots = lay.pts.map((pt, i) => {
          const c = document.createElementNS(NS, 'circle');
          const band = i < lay.split[0] ? 0 : (lay.split[1] != null && i < lay.split[1] ? 1 : lay.rad.length - 1);
          c.setAttribute('cx', pt[0].toFixed(2)); c.setAttribute('cy', pt[1].toFixed(2)); c.setAttribute('r', String(lay.rad[Math.min(band, lay.rad.length - 1)]));
          c.setAttribute('class', 'tlm-eng');
          svg.appendChild(c);
          return c;
        });
        const lab = el('div', 'tlm-ring-l', label);
        const cnt = el('b', 'tlm-ring-n', '--');
        const sub = el('div', 'tlm-ring-s', '');
        box.append(svg, lab, cnt, sub);
        this.rings.appendChild(box);
        this.ringBoxes.push({ role, total, svg, dots, cnt, sub, lit: -2, subTxt: '' });
      }
      const note = el('div', 'tlm-ring-note', 'Count read from the webcast HUD, held at the last reading. Which engines are lit is not read.');
      this.rings.appendChild(note);
    }
  }

  _setCell(k, text, tag) {
    const c = this.cells[k];
    if (!c) return;
    if (c.txt !== text) { c.v.textContent = text; c.txt = text; }
    if (c.tag !== tag) { c.s.textContent = tag; c.s.dataset.tag = tag.toLowerCase().split(' ')[0]; c.tag = tag; }
  }

  update(F, veh, t, wall) {
    if (!this.on || !F || !veh) return;
    if (F !== this.F) this.setFlight(F);
    if (wall - this.lastWall < 0.09 && wall >= this.lastWall) return;
    this.lastWall = wall;
    if (this.veh.textContent !== veh.label) this.veh.textContent = veh.label || '';
    const ro = readout(veh, t);
    const byKey = {};
    for (const f of ro.fields) byKey[f.key] = f;
    const digits = { speed_kmh: 0, alt_km: 1, q_kpa: 1, proper_g: 2 };
    for (const k of ['speed_kmh', 'alt_km', 'q_kpa', 'proper_g']) {
      const f = byKey[k];
      if (f && f.value != null) this._setCell(k, f.value.toFixed(digits[k]), String(f.status).replace('derived from ', 'derived ').toUpperCase());
      else this._setCell(k, '--', f ? 'WITHHELD' : 'NO DATA');
    }
    const sp = byKey.speed_kmh, al = byKey.alt_km;
    if (t <= 0 && (!sp || sp.value == null || sp.value <= 1)) {
      if (!sp || sp.value == null) this._setCell('speed_kmh', '0', 'PAD');
      if (!byKey.proper_g || byKey.proper_g.value == null) this._setCell('proper_g', '1.00', 'PAD');
    }
    const sos = (sp && al && sp.value != null && al.value != null) ? soundKmh(al.value) : null;
    const machTag = (al && String(al.status || '').toLowerCase() === 'model') ? 'MODELLED' : 'DERIVED';
    if (sos && sos > 0) this._setCell('mach', (sp.value / sos).toFixed(2), machTag);
    else this._setCell('mach', '--', sp && al && sp.value != null && al.value != null ? 'N/A ABOVE 86 KM' : 'WITHHELD');
    this._setCell('t', fmtAt(t), 'CLOCK');
    for (const r of this.ringBoxes) {
      const eng = engineCount(F.engineCues, r.role, t);
      const lit = eng ? Math.max(0, Math.min(r.total, Math.round(eng.n))) : -1;
      if (lit !== r.lit) {
        r.lit = lit;
        r.dots.forEach((d, i) => d.setAttribute('class', 'tlm-eng' + (lit >= 0 && i < lit ? ' lit' : '')));
        r.cnt.textContent = lit < 0 ? '--' : lit + '/' + r.total;
        r.svg.setAttribute('aria-label', r.role === 'first' ? 'Booster engines lit' : 'Ship engines lit');
      }
      const sub = eng ? 'read ' + fmtAt(eng.at) : 'no reading yet';
      if (sub !== r.subTxt) { r.sub.textContent = sub; r.subTxt = sub; }
    }
  }
}

