// flightreplay viewer - Sim vs Real overlay panel (BH-105, clean-room).
// Load a simulated trajectory CSV and draw it dashed on the observed telemetry charts (and the 3D ground track when the CSV has
// lat/lon), then compare it sample by sample against the observed 1 Hz telemetry. Everything stays in the tab: no upload.
// Statistics use only samples whose status is "read" (never filled or modelled values), and say how many samples that was.
import { parseSimOverlayCsv } from './sim_csv_drop.js?v=20261221l';
import { sampleAt } from './readout.js?v=20261221l';

const isNum = (x) => typeof x === 'number' && isFinite(x);
function el(tag, cls, text) { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; }

const TEMPLATE = '# Flight Replay Sim vs Real template. Time is seconds from liftoff. Units are in the header. Delete these comment lines.\n' +
  '# Optional columns: proper_g, q_kpa, lat_deg, lon_deg (lat and lon draw a track on the 3D globe).\n' +
  't_s,alt_km,vel_kmh\n0,0.0,0\n30,1.2,420\n60,8.5,1350\n90,24.0,3100\n';

const STAT_DEFS = [
  { key: 'alt_km', label: 'ALT', unit: 'km', digits: 2, status: 'alt_status' },
  { key: 'speed_kmh', label: 'SPEED', unit: 'km/h', digits: 0, status: 'speed_status' },
  { key: 'proper_g', label: 'ACCEL', unit: 'g', digits: 2, status: 'g_status' },
];

export class SimOverlay {
  constructor(opts) {
    this.charts = opts.charts;
    this.globe = opts.globe;
    this.notice = opts.notice || (() => {});
    this.openCharts = opts.openCharts || (() => {});
    this.onChange = opts.onChange || (() => {});
    this.F = null;
    this.ov = null;
    this.vehId = null;
    this.shift = 0;
    this._build();
  }

  _build() {
    const p = el('section', 'sov-panel glass');
    p.id = 'sov-panel'; p.hidden = true;
    p.setAttribute('role', 'dialog'); p.setAttribute('aria-label', 'Sim vs Real overlay');
    const head = el('div', 'sov-head');
    head.append(el('span', 'sov-title', 'SIM VS REAL'));
    const x = el('button', 'sov-x', '\u00d7'); x.type = 'button'; x.setAttribute('aria-label', 'Close Sim vs Real');
    x.addEventListener('click', (e) => { e.stopPropagation(); this.close(); });
    head.append(x);
    const help = el('p', 'sov-help', 'Drop a simulated trajectory CSV here to overlay it on the real telemetry charts. Needs a time column (t_s) and at least one of alt_km or alt_m, vel_kmh or vel_ms, proper_g, q_kpa. Add lat_deg and lon_deg to draw a ground track. Stays in this tab.');
    this.drop = el('div', 'sov-drop', 'DROP CSV HERE OR TAP TO CHOOSE');
    this.drop.tabIndex = 0; this.drop.setAttribute('role', 'button');
    this.file = document.createElement('input');
    this.file.type = 'file'; this.file.accept = '.csv,text/csv,text/plain'; this.file.hidden = true; this.file.id = 'sov-file';
    this.drop.addEventListener('click', () => this.file.click());
    this.drop.addEventListener('keydown', (e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); this.file.click(); } });
    this.file.addEventListener('change', () => { if (this.file.files && this.file.files[0]) this._readFile(this.file.files[0]); this.file.value = ''; });
    for (const ev of ['dragenter', 'dragover']) this.drop.addEventListener(ev, (e) => { e.preventDefault(); this.drop.classList.add('over'); });
    for (const ev of ['dragleave', 'drop']) this.drop.addEventListener(ev, () => this.drop.classList.remove('over'));
    this.msg = el('div', 'sov-msg');
    this.legend = el('div', 'sov-legend');
    this.legend.append(el('i', 'sov-swatch'), el('span', 'sov-name', ''));
    this.meta = el('div', 'sov-meta');
    const row = el('div', 'sov-row');
    const lv = el('label', null, 'Compare to ');
    this.sel = document.createElement('select'); this.sel.setAttribute('aria-label', 'Observed vehicle to compare against');
    this.sel.addEventListener('change', () => { this.vehId = this.sel.value; this._stats(); });
    lv.append(this.sel);
    const ls = el('label', null, 'Time shift s ');
    this.shiftIn = document.createElement('input'); this.shiftIn.type = 'number'; this.shiftIn.step = '0.5'; this.shiftIn.value = '0'; this.shiftIn.setAttribute('aria-label', 'Shift the sim time axis in seconds');
    this.shiftIn.addEventListener('input', () => this.setShift(parseFloat(this.shiftIn.value)));
    ls.append(this.shiftIn);
    row.append(lv, ls);
    this.row = row;
    this.table = document.createElement('table'); this.table.className = 'sov-stats';
    this.table.innerHTML = '<thead><tr><th>FIELD</th><th>RMSE</th><th>BIAS</th><th>MAX</th><th>N</th></tr></thead><tbody></tbody>';
    this.statNote = el('div', 'sov-meta');
    const act = el('div', 'sov-actions');
    this.clearBtn = el('button', 'btn', 'CLEAR OVERLAY'); this.clearBtn.type = 'button'; this.clearBtn.id = 'sov-clear'; this.clearBtn.disabled = true;
    this.clearBtn.addEventListener('click', () => this.clear());
    const tpl = el('button', 'btn', 'TEMPLATE CSV'); tpl.type = 'button';
    tpl.addEventListener('click', () => this._downloadTemplate());
    act.append(this.clearBtn, tpl);
    p.append(head, help, this.drop, this.file, this.msg, this.legend, this.meta, this.row, this.table, this.statNote, act);
    document.body.appendChild(p);
    this.el = p;
    this.row.hidden = true;

    // legend + clear shortcut inside the charts panel
    const ch = document.getElementById('charts');
    const body = document.getElementById('charts-body');
    this.chartLegend = el('div', 'ch-simlegend');
    this.chartLegend.hidden = true;
    this.chartLegend.append(el('i', 'sov-swatch'), el('span', 'ch-simname', ''));
    const cb = el('button', 'ch-simclear', 'CLEAR'); cb.type = 'button'; cb.setAttribute('aria-label', 'Clear Sim overlay');
    cb.addEventListener('click', () => this.clear());
    this.chartLegend.append(cb);
    if (ch && body) ch.insertBefore(this.chartLegend, body);

    // a CSV dropped while this panel is open is an overlay, never a replacement flight
    window.addEventListener('drop', (e) => {
      if (this.el.hidden || !e.dataTransfer || !e.dataTransfer.files || !e.dataTransfer.files.length) return;
      e.preventDefault(); e.stopImmediatePropagation();
      this._readFile(e.dataTransfer.files[0]);
    }, true);
    window.addEventListener('fr:close-sheets', () => this.close());
    window.addEventListener('keydown', (e) => { if (e.key === 'Escape' && !this.el.hidden && this.el.contains(document.activeElement)) { e.stopPropagation(); this.close(); } }, true);
  }

  isOpen() { return !this.el.hidden; }
  open() { this.el.hidden = false; this.onChange(); }
  close() { this.el.hidden = true; this.onChange(); }
  toggle() { if (this.isOpen()) this.close(); else this.open(); }
  hasOverlay() { return !!this.ov; }

  setFlight(F) {
    this.F = F;
    if (this.ov) this.clear(true);
    this.sel.textContent = '';
    for (const v of F.vehicles) { const o = document.createElement('option'); o.value = v.id; o.textContent = v.label; this.sel.appendChild(o); }
    this.vehId = (F.upper || F.first || F.vehicles[0]).id;
    this.sel.value = this.vehId;
  }

  _readFile(file) {
    if (!file) return;
    if (file.size > 40 * 1024 * 1024) { this._err('File is larger than 40 MB.'); return; }
    const r = new FileReader();
    r.onload = () => this.load(String(r.result || ''), file.name);
    r.onerror = () => this._err('Could not read the file.');
    r.readAsText(file);
  }

  _err(m) { this.msg.textContent = m; this.msg.classList.remove('ok'); this.notice('SIM OVERLAY ERROR', m, '#ff6b6b'); }

  load(text, name) {
    if (!this.F) return false;
    let ov;
    try { ov = parseSimOverlayCsv(text, name); } catch (e) { this._err(e && e.message ? e.message : String(e)); return false; }
    ov.shift = this.shift;
    this.ov = ov;
    this.charts.setOverlay(ov);
    const drawn = this.globe && this.globe.setOverlayTrack ? this.globe.setOverlayTrack(ov.lat, ov.lon) : 0;
    ov.trackPoints = drawn;
    this.legend.classList.add('on');
    this.legend.querySelector('.sov-name').textContent = 'SIM OVERLAY: ' + ov.name;
    this.chartLegend.hidden = false;
    this.chartLegend.querySelector('.ch-simname').textContent = 'SIM OVERLAY: ' + ov.name;
    this.meta.textContent = ov.n + ' samples, T' + (ov.tMin < 0 ? '' : '+') + ov.tMin.toFixed(0) + ' to T+' + ov.tMax.toFixed(0) + ' s. ' + ov.columns.join('; ') +
      (drawn ? '. Ground track drawn on the globe.' : '.') + (ov.rejected ? ' ' + ov.rejected + ' unusable value(s) skipped.' : '');
    this.row.hidden = false;
    this.clearBtn.disabled = false;
    this.msg.textContent = 'Loaded ' + ov.name; this.msg.classList.add('ok');
    this._stats();
    const opened = this.openCharts();
    if (opened === false) this.msg.textContent = 'Loaded ' + ov.name + '. Close this and tap CHARTS to see the overlay.';
    this.notice('SIM OVERLAY LOADED', ov.name + ' (' + ov.n + ' samples)', '#ff5ad8');
    this.onChange();
    return true;
  }

  setShift(sec) {
    this.shift = isNum(sec) ? Math.max(-3600, Math.min(3600, sec)) : 0;
    if (this.ov) { this.charts.setOverlayShift(this.shift); this._stats(); }
  }

  clear(silent) {
    this.ov = null;
    this.charts.setOverlay(null);
    if (this.globe && this.globe.setOverlayTrack) this.globe.setOverlayTrack(null, null);
    this.legend.classList.remove('on');
    this.chartLegend.hidden = true;
    this.meta.textContent = '';
    this.table.classList.remove('on');
    this.statNote.textContent = '';
    this.row.hidden = true;
    this.clearBtn.disabled = true;
    this.shift = 0; this.shiftIn.value = '0';
    if (!silent) { this.msg.textContent = 'Overlay cleared.'; this.msg.classList.add('ok'); }
    else { this.msg.textContent = ''; }
    this.onChange();
  }

  // sample by sample comparison against READ observations of the chosen vehicle
  stats() {
    const F = this.F, ov = this.ov;
    if (!F || !ov) return null;
    const veh = F.vehicles.find((v) => v.id === this.vehId) || F.upper || F.first || F.vehicles[0];
    const out = [];
    for (const d of STAT_DEFS) {
      const sim = ov.series[d.key];
      const real = veh.d && veh.d[d.key], st = veh.d && (Array.isArray(veh.d[d.status]) ? veh.d[d.status] : (d.key === 'proper_g' ? veh.d.speed_status : null));
      if (!sim || !Array.isArray(real) || !Array.isArray(st)) continue;
      let n = 0, se = 0, sum = 0, mx = 0;
      for (let i = 0; i < veh.n; i++) {
        const t = veh.t[i];
        if (st[i] !== 'read' || !isNum(real[i])) continue;
        if (veh.role === 'upper' && F.first && t < veh.showFrom - 1e-6) continue;
        const sv = this.charts.overlaySample(d.key, t);
        if (sv == null) continue;
        const e = sv - real[i];
        n++; se += e * e; sum += e; if (Math.abs(e) > mx) mx = Math.abs(e);
      }
      if (n) out.push({ def: d, n, rmse: Math.sqrt(se / n), bias: sum / n, max: mx });
    }
    return { veh, rows: out };
  }

  _stats() {
    const s = this.stats();
    const tb = this.table.querySelector('tbody');
    tb.textContent = '';
    if (!s || !s.rows.length) {
      this.table.classList.remove('on');
      this.statNote.textContent = s ? 'No comparable channel: the CSV and the observed vehicle share no read channel.' : '';
      return;
    }
    for (const r of s.rows) {
      const tr = document.createElement('tr');
      const f = (x) => (x == null ? '--' : x.toFixed(r.def.digits));
      for (const c of [r.def.label + ' ' + r.def.unit, f(r.rmse), r.bias == null ? '--' : (r.bias >= 0 ? '+' : '') + r.bias.toFixed(r.def.digits), f(r.max), String(r.n)]) tr.appendChild(el('td', null, c));
      tb.appendChild(tr);
    }
    this.table.classList.add('on');
    const tot = s.rows.reduce((a, r) => a + r.n, 0);
    this.statNote.textContent = tot ? 'Bias is sim minus real. Compared only against READ samples of ' + s.veh.label + ' (filled and modelled values are excluded). N is the sample count.'
      : 'No overlap with READ samples. Try the time shift or another vehicle.';
  }

  _downloadTemplate() {
    try {
      const url = URL.createObjectURL(new Blob([TEMPLATE], { type: 'text/csv' }));
      const a = document.createElement('a');
      a.href = url; a.download = 'flightreplay_sim_template.csv';
      document.body.appendChild(a); a.click(); a.remove();
      setTimeout(() => URL.revokeObjectURL(url), 2000);
    } catch (e) { /* ignore */ }
  }
}

