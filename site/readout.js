// flightreplay viewer - hover readout and event info (pure module: no DOM, no imports).
// Rule: a number is shown only when its status says it is evidence (read, filled, model).

const WITHHELD = new Set(['frozen', 'offset', 'recovering', 'dropped']);
const SHOWN = ['read', 'filled', 'model'];      // also the order from best to worst
const MAX_DT = 1.0;                             // seconds; farther than this from a sample: no readout

const FIELDS = [
  { key: 'speed_kmh', label: 'Speed', unit: 'km/h', digits: 0 },
  { key: 'alt_km', label: 'Altitude', unit: 'km', digits: 1 },
  { key: 'proper_g', label: 'Acceleration', unit: 'g', digits: 2 },
  { key: 'q_kpa', label: 'Dynamic pressure', unit: 'kPa', digits: 1 },
  { key: 'accel_g', label: 'Speed rate', unit: 'g', digits: 2 },
];
const EVENT_UNITS = {
  max_q: ['kPa', 1], meco: ['km/h', 0], seco: ['km/h', 0], peak_speed: ['km/h', 0], apogee: ['km', 1], tower_catch: ['km', 1],
};

function isNum(x) { return typeof x === 'number' && isFinite(x); }
function data(veh) { return veh && veh.d ? veh.d : (veh || {}); }
function times(veh) {
  const t = veh && Array.isArray(veh.t) ? veh.t : data(veh).t;
  return Array.isArray(t) ? t : [];
}
function at(d, key, i) { return Array.isArray(d[key]) ? d[key][i] : undefined; }

export function sampleAt(veh, t) {
  const tt = times(veh), n = tt.length;
  if (!n || !isNum(t)) return -1;
  let lo = 0, hi = n - 1;
  while (hi - lo > 1) { const m = (lo + hi) >> 1; if (tt[m] <= t) lo = m; else hi = m; }
  const dl = Math.abs(t - tt[lo]), dh = Math.abs(t - tt[hi]);
  const i = dh < dl ? hi : lo;                  // ties go to the earlier sample
  const dt = Math.abs(t - tt[i]);
  if (!isNum(dt) || dt > MAX_DT) return -1;
  return i;
}

function withheld(def, why) {
  return { key: def.key, label: def.label, unit: def.unit, value: null, status: why, text: 'withheld (' + why + ')' };
}
function shown(def, value, status) {
  return { key: def.key, label: def.label, unit: def.unit, value, status, text: value.toFixed(def.digits) + ' ' + def.unit };
}

function direct(def, d, i, statusKey) {
  const v = at(d, def.key, i), st = at(d, statusKey, i);
  if (typeof st === 'string' && WITHHELD.has(st)) return withheld(def, st);
  if (!isNum(v)) return withheld(def, typeof st === 'string' ? st + ', no value' : 'no value');
  if (typeof st !== 'string') return withheld(def, 'no status');
  if (SHOWN.indexOf(st) < 0) return withheld(def, 'unknown status ' + st);
  return shown(def, v, st);
}

function derived(def, d, i) {
  const v = at(d, def.key, i);
  const src = [['speed', 'speed_kmh', 'speed_status'], ['altitude', 'alt_km', 'alt_status']];
  let worst = 0;
  for (const [name, vk, sk] of src) {
    const st = at(d, sk, i);
    if (typeof st === 'string' && WITHHELD.has(st)) return withheld(def, name + ' ' + st);
    if (!isNum(at(d, vk, i))) return withheld(def, name + ' missing');
    if (typeof st !== 'string') return withheld(def, name + ' has no status');
    const rank = SHOWN.indexOf(st);
    if (rank < 0) return withheld(def, name + ' unknown status ' + st);
    if (rank > worst) worst = rank;
  }
  if (!isNum(v)) return withheld(def, 'no value');
  return shown(def, v, worst === 0 ? 'derived' : 'derived from ' + SHOWN[worst]);
}

export function readout(veh, t) {
  const i = sampleAt(veh, t);
  if (i < 0) return { t: null, index: -1, fields: FIELDS.map((def) => withheld(def, 'no sample')) };
  const d = data(veh);
  const gKey = Array.isArray(d.g_status) ? 'g_status' : 'speed_status';
  const fields = FIELDS.map((def) => {
    if (def.key === 'speed_kmh') return direct(def, d, i, 'speed_status');
    if (def.key === 'alt_km') return direct(def, d, i, 'alt_status');
    if (def.key === 'proper_g') return direct(def, d, i, gKey);
    return derived(def, d, i);
  });
  return { t: times(veh)[i], index: i, fields };
}

export function fmtT(t) {
  if (!isNum(t)) return 'T?';
  const sign = t < 0 ? '-' : '+';
  const s = Math.abs(Math.round(t));
  if (s >= 3600) {
    const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), ss = s % 60;
    return 'T' + sign + (h < 10 ? '0' : '') + h + ':' + (m < 10 ? '0' : '') + m + ':' + (ss < 10 ? '0' : '') + ss;
  }
  const m = Math.floor(s / 60), ss = s % 60;
  return 'T' + sign + m + ':' + (ss < 10 ? '0' : '') + ss;
}

function valueText(key, value) {
  const u = EVENT_UNITS[key];
  if (!u || !isNum(value)) return '';
  return value.toFixed(u[1]) + ' ' + u[0];
}

function pastLine(past) {
  if (!past || typeof past.status !== 'string' || past.status === 'no baseline' || !isNum(past.median_t)) {
    return 'no past-flight baseline';
  }
  const n = isNum(past.n) ? past.n : 0;
  const names = Array.isArray(past.names) ? ' (' + past.names.join(', ') + ')' : '';
  const thin = past.status.indexOf('thin') === 0 ? ', thin baseline' : '';
  const tail = 'median of ' + n + ' past flights' + names + thin;
  if (!isNum(past.offset_s)) return 'no offset: ' + tail + ' is ' + fmtT(past.median_t);
  const o = past.offset_s;
  return (o < 0 ? '-' : '+') + Math.abs(o).toFixed(1) + ' s vs ' + tail;
}

export function eventInfo(ev, ins) {
  ev = ev || {};
  const key = String(ev.key || (ins && ins.key) || '');
  const rawTitle = String(ev.label || (ins && ins.label) || key || 'Event');
  const title = rawTitle.replace(/,\s*at\s+least\s*$/i, '').trim() || rawTitle;
  let tag;
  if (ins && typeof ins.tag === 'string') tag = ins.tag;
  else if (!isNum(ev.t)) tag = 'withheld';
  else if (ev.bound == null) tag = (ev.key === 'max_q' || ev.key === 'peak_g') ? 'derived' : 'detected';
  else if (ev.bound === 'lower') tag = 'lower bound';
  else tag = 'withheld';
  const reason = ins && ins.reason ? String(ins.reason) : '';
  const t = ins && tag !== 'withheld' && isNum(ins.t) ? ins.t : ev.t;
  const lines = [];
  if (tag === 'withheld') {
    lines.push('time withheld');
    lines.push('withheld: ' + (reason || 'no reason recorded'));
  } else {
    // T-12, F-45: show this flight's own event time uncertainty (stored per event in the flight JSON)
    const hasU = Object.prototype.hasOwnProperty.call(ev, 'time_uncertainty_s');
    const uTxt = hasU && isNum(ev.time_uncertainty_s) ? ' (+/-' + ev.time_uncertainty_s + ' s)' : '';
    lines.push(fmtT(t) + uTxt);
    const vt = valueText(key, ev.value);
    if (tag === 'lower bound') {
      lines.push(vt ? ('lower bound: at least ' + vt) : ('lower bound at ' + fmtT(t) + ' (value not captured)'));
      if (reason) lines.push('reason: ' + reason);
    } else if (tag === 'derived') {
      lines.push(vt ? 'derived (standard atmosphere, no wind): ' + vt : 'derived');
    } else if (tag && tag.indexOf('detected') === 0) {
      lines.push(vt ? 'detected: ' + vt : 'detected');
    } else {
      lines.push('tag: ' + tag);
    }
  }
  lines.push(pastLine(ins ? ins.past : null));
  return { title, lines };
}
