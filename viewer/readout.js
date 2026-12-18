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
  // round 22 (R21 M2): the overlay's own G-FORCE reading, apart from the derived acceleration
  { key: 'g_overlay', label: 'Overlay G', unit: 'g', digits: 1 },
];
const EVENT_UNITS = {
  max_q: ['kPa', 1], meco: ['km/h', 0], seco: ['km/h', 0], peak_speed: ['km/h', 0], apogee: ['km', 1],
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
  // round 30 (critic 7 L1): an altitude read as a whole number of km is printed without a decimal
  const text = def.key === 'alt_km' ? kmText(value) : value.toFixed(def.digits);
  return { key: def.key, label: def.label, unit: def.unit, value, status, text: text + ' ' + def.unit };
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
  // round 22 (R21 M2): proper_g is computed from speed and altitude, so it is derived like q; the
  // overlay G is a separate reading with its own status, shown only where the overlay has one.
  const fields = FIELDS.map((def) => {
    if (def.key === 'speed_kmh') return direct(def, d, i, 'speed_status');
    if (def.key === 'alt_km') return direct(def, d, i, 'alt_status');
    if (def.key === 'g_overlay') {
      if (!Array.isArray(d.g_status)) return withheld(def, 'not on this overlay');
      if (at(d, 'g_status', i) === 'absent') return withheld(def, 'not on the overlay here');
      return direct(def, d, i, 'g_status');
    }
    return derived(def, d, i);
  });
  return { t: times(veh)[i], index: i, fields };
}

// round 21 (R20 F1): the same rule for every place that draws a value (gauges, chart lines, maxima).
// A value is evidence only when none of the statuses it rests on is withheld.
export function statusKeys(d, key) {
  d = data(d);
  if (key === 'speed_kmh') return ['speed_status'];
  if (key === 'alt_km') return ['alt_status'];
  // round 22 (R21 M2): proper g, q and the speed rate are all computed from speed and altitude
  if (key === 'proper_g' || key === 'q_kpa' || key === 'accel_g') return ['speed_status', 'alt_status'];
  if (key === 'g_overlay') return ['g_status'];
  return [];
}

export function isEvidence(d, key, i) {
  d = data(d);
  for (const sk of statusKeys(d, key)) {
    const st = at(d, sk, i);
    if (typeof st === 'string' && WITHHELD.has(st)) return false;
  }
  return isNum(at(d, key, i));
}

// Linear interpolation at fractional sample index f; null where the sample is not evidence, and a
// value next to a sample that is not evidence is held, never bridged (round 21, R20 F1).
export function interpAt(d, key, f) {
  d = data(d);
  const a = d[key];
  if (!Array.isArray(a) || !isNum(f) || f < 0) return null;
  const i = Math.min(a.length - 1, Math.floor(f));
  if (!isEvidence(d, key, i)) return null;
  const x = a[i];
  if (!(i + 1 < a.length && isEvidence(d, key, i + 1))) return x;
  return x + (a[i + 1] - x) * (f - i);
}

// Largest evidence value of key and its sample index ({ value: 0, index: -1 } when there is none).
export function evidenceMax(d, key) {
  d = data(d);
  const a = Array.isArray(d[key]) ? d[key] : [];
  let best = { value: 0, index: -1 };
  for (let i = 0; i < a.length; i++) {
    if (isEvidence(d, key, i) && (best.index < 0 || a[i] > best.value)) best = { value: a[i], index: i };
  }
  return best;
}

// round 21 (R20 F3, F4): the end card's words, built here so they can be tested without a page.
// A lower bound on an event time is "at or after" that time. For peak speed and apogee the bound
// is on the value; its true time may lie in missing data on either side, so the card names the
// time of the largest read sample instead.
function fmtThousands(x) {
  const r = Math.round(x);
  return (r < 0 ? '-' : '') + String(Math.abs(r)).replace(/\B(?=(\d{3})+$)/g, ',');
}
function clockShort(t) {
  const neg = t < 0;
  const s = neg ? Math.ceil(-t) : Math.floor(t);
  const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), ss = s % 60;
  const p2 = (x) => (x < 10 ? '0' : '') + x;
  return 'T' + (neg && s > 0 ? '-' : '+') + (h > 0 ? p2(h) + ':' : '') + p2(m) + ':' + p2(ss);
}
const VALUE_BOUND = new Set(['peak_speed', 'apogee']);

// Round 25 (R24 L7): two event times are less exact than a whole second suggests. Max Q is the
// middle of the contiguous run around the peak where q is within 1 percent of it, and it is biased late (README, "Max
// Q is late"); an apogee that is not a bound is the middle of a flat plateau of whole-km readings.
// Every place that prints such a time says "about" and names why (timingNote).
const APPROX_TIME = new Set(['max_q', 'apogee']);
function approxTime(key, bound) { return !bound && APPROX_TIME.has(key); }
export function timingNote(key, bound, win) {
  if (!approxTime(key, bound)) return '';
  if (key === 'apogee') return 'middle of a flat plateau';
  const w = Array.isArray(win) && win.length === 2 && isNum(win[0]) && isNum(win[1])
    ? 'q window ' + clockShort(win[0]) + ' to ' + clockShort(win[1]) + ', ' : '';
  return w + 'biased late';
}

// Round 26 (critic 3 L2): an altitude read as a whole number of km is printed without a decimal
// ("114 km", not "114.0 km", which claims a tenth the overlay never showed).
function kmText(x) { return x >= 100 && Number.isInteger(x) ? fmtThousands(x) : x.toFixed(1); }

export function endCardText(c, vehicleLabel) {
  if (!c || c.withheld) return { value: 'withheld', unit: '', sub: 'not reported, see warnings' };
  const num = c.digits === 0 ? fmtThousands(c.value) : c.key === 'apogee' ? kmText(c.value) : c.value.toFixed(c.digits);
  const value = (c.bound ? 'at least ' : '') + num;
  let when = clockShort(c.t);
  if (c.bound) when = (VALUE_BOUND.has(c.key) ? 'largest read sample at ' : 'at or after ') + when;
  else if (approxTime(c.key, c.bound)) when = 'about ' + when;
  const note = timingNote(c.key, c.bound, c.window);
  const sub = [VALUE_BOUND.has(c.key) ? (vehicleLabel || '') : '', when, c.inferred ? 'inferred' : '',
               note ? '(' + note + ')' : '']
    .filter(Boolean).join(' ');
  return { value, unit: c.unit, sub };
}

// Round 22 (R21 L7): the globe labels and the toasts print this text. Engine events (basis
// "inferred ...") end with "inferred", as in the event panel and the end card, also when the
// event has no value to print (Starship hot staging).
export function eventValueText(ev) {
  if (!ev) return '';
  let v = '';
  if (typeof ev.value === 'number' && isFinite(ev.value)) {
    switch (ev.key) {
      case 'max_q': v = ev.value.toFixed(1) + ' kPa'; break;
      case 'meco': case 'seco': case 'peak_speed': v = fmtThousands(ev.value) + ' km/h'; break;
      case 'apogee': v = kmText(ev.value) + ' km'; break;
      default: v = '';
    }
  }
  const inf = typeof ev.basis === 'string' && ev.basis.indexOf('inferred') === 0;
  return [v, inf ? 'inferred' : ''].filter(Boolean).join(' ');
}

// Round 24 (R23 M1): the timeline flags and the "NEXT:" caption carry the same qualifiers as the
// event panel and the end card. A lower bound on an event time is "at or after" that time; for
// peak speed and apogee the bound is on the value and the time is that of the largest read sample
// (the true maximum may lie on either side of it). Engine events (basis "inferred ...") say
// "inferred". The flag text is short (the full words are in its tooltip, flagTitle), the caption
// says it in words.
function isBound(ev) { return !!ev && ev.bound != null; }
function isInferred(ev) { return !!ev && typeof ev.basis === 'string' && ev.basis.indexOf('inferred') === 0; }
function isDerived(ev) { return !!ev && typeof ev.basis === 'string' && ev.basis.indexOf('derived') === 0; }

export function flagText(ev) {
  if (!ev) return '';
  return [String(ev.short || ''), isBound(ev) ? '\u2265' : '', isInferred(ev) ? 'INFERRED' : '']
    .filter(Boolean).join(' ');
}

function whenText(ev) {
  const c = clockShort(ev.t);
  if (!isBound(ev)) return approxTime(ev.key, false) ? 'about ' + c : c;
  return (VALUE_BOUND.has(ev.key) ? 'lower bound, largest read sample at ' : 'at or after ') + c;
}

export function flagTitle(ev) {
  if (!ev) return '';
  return [String(ev.label || ev.short || ''), whenText(ev), isInferred(ev) ? 'inferred' : '',
          timingNote(ev.key, isBound(ev), ev.window)]
    .filter(Boolean).join(', ');
}

export function nextCaption(ev) {
  if (!ev) return '';
  return 'NEXT: ' + [String(ev.short || ''), whenText(ev), isInferred(ev) ? 'inferred' : '']
    .filter(Boolean).join(' ');
}

// Round 30 (critic 7 L2): the "now" caption and the pop-up notices carry the same qualifiers as the
// flags and the NEXT caption: a bound, "inferred" for engine events, and "about" with its reason for
// the two event times that are less exact than a whole second suggests.
function titleSaysBound(ev) { return /\bAT (LEAST|OR AFTER)\b/i.test(String(ev.title || '')); }
function qualifiers(ev) {
  const q = [];
  if (isBound(ev) && !titleSaysBound(ev)) q.push(VALUE_BOUND.has(ev.key) ? 'lower bound' : 'time is a lower bound');
  if (isInferred(ev)) q.push('inferred');
  if (approxTime(ev.key, isBound(ev))) q.push('time approximate');
  return q;
}

export function nowCaption(ev) {
  if (!ev) return '';
  return [String(ev.title || '')].concat(qualifiers(ev)).filter(Boolean).join(', ');
}

export function toastWhen(ev) {
  if (!ev || !isNum(ev.t)) return '';
  return [whenText(ev), timingNote(ev.key, isBound(ev), ev.window)].filter(Boolean).join(', ');
}

export function fmtT(t) {
  if (!isNum(t)) return 'T?';
  const s = Math.abs(Math.round(t));
  const m = Math.floor(s / 60), ss = s % 60;
  return 'T' + (t < 0 ? '-' : '+') + m + ':' + (ss < 10 ? '0' : '') + ss;
}

function valueText(key, value) {
  const u = EVENT_UNITS[key];
  if (!u || !isNum(value)) return '';
  if (key === 'apogee') return kmText(value) + ' ' + u[0];      // round 26 (critic 3 L2)
  return value.toFixed(u[1]) + ' ' + u[0];
}

// round 25 (critic 2 M3): baseline flights whose event is now withheld or a lower bound are left out
// of the median (insights past.dropped); the line says how many and why
function droppedText(past) {
  const d = past && Array.isArray(past.dropped) ? past.dropped.filter((x) => x && x.name) : [];
  if (!d.length) return '';
  return d.length + ' baseline flight' + (d.length === 1 ? '' : 's') + ' left out (' +
    d.map((x) => String(x.name) + ' ' + String(x.why || 'not exact now')).join(', ') + ')';
}

// round 28 (critic 5 L5): a Max Q or (non-bound) apogee time is the middle of a window or a flat
// plateau, so its offset is given to the whole second, as "about", with that said
function pastLine(past, approx) {
  const dropped = droppedText(past);
  if (!past || typeof past.status !== 'string' || past.status === 'no baseline' || !isNum(past.median_t)) {
    // round 27 (critic 4 L1): one baseline flight is not "no baseline flights"
    const k = past && isNum(past.n) ? past.n : 0;
    const nm = past && Array.isArray(past.names) && past.names.length ? ' (' + past.names.join(', ') + ')' : '';
    const head = k === 1 ? '1 baseline flight' + nm + ', too few to compare'
      : k > 1 ? k + ' baseline flights' + nm + ', no comparison made' : 'no baseline flights';
    return head + (dropped ? (k > 0 ? '; ' : ': ') + dropped : '');
  }
  const n = isNum(past.n) ? past.n : 0;
  const names = Array.isArray(past.names) ? ' (' + past.names.join(', ') + ')' : '';
  const thin = past.status.indexOf('thin') === 0 ? ', thin baseline' : '';
  const tail = 'median of ' + n + ' baseline flights' + names + thin;
  const tail2 = tail + (dropped ? '; ' + dropped : '');
  if (!isNum(past.offset_s)) return 'no offset: ' + tail + ' is ' + fmtT(past.median_t) + (dropped ? '; ' + dropped : '');
  const o = past.offset_s;
  if (approx) {
    const r = Math.round(Math.abs(o));
    const what = approx === 'apogee' ? 'apogee times are the middles of flat plateaus'
      : 'Max Q times are the middles of q windows';
    return 'about ' + (r === 0 ? '' : o < 0 ? '-' : '+') + r + ' s vs ' + tail2 + '; ' + what;
  }
  return (o < 0 ? '-' : '+') + Math.abs(o).toFixed(1) + ' s vs ' + tail2;
}


export function eventInfo(ev, ins) {
  ev = ev || {};
  const key = String(ev.key || (ins && ins.key) || '');
  const title = String(ev.label || (ins && ins.label) || key || 'Event');
  let tag;
  if (ins && typeof ins.tag === 'string') tag = ins.tag;
  else if (!isNum(ev.t)) tag = 'withheld';
  else if (ev.bound == null) tag = 'exact';
  else if (ev.bound === 'lower') tag = 'lower bound';
  else tag = 'withheld';
  const reason = ins && ins.reason ? String(ins.reason) : '';
  const t = ins && tag !== 'withheld' && isNum(ins.t) ? ins.t : ev.t;
  const lines = [];
  if (tag === 'withheld') {
    lines.push('time withheld');
    lines.push('withheld: ' + (reason || 'no reason recorded'));
  } else {
    lines.push(fmtT(t));
    const vt = valueText(key, ev.value);
    // round 20 (R19-5): an engine event is an inference from the overlay speed, not a measurement
    const inferred = isInferred(ev) || isInferred(ins);
    if (tag === 'lower bound') {
      lines.push('lower bound: at least ' + (vt || fmtT(t)));
      if (reason) lines.push('reason: ' + reason);
    } else if (tag === 'exact') {
      // round 26 (critic 3 L2): a derived value (Max Q) is not a reading; say what it is computed from
      const derivedV = !inferred && (isDerived(ev) || isDerived(ins));
      const head = inferred ? 'gated, inferred from overlay speed'
        : derivedV ? 'gated, derived from overlay speed and altitude (USSA76)' : 'exact';
      lines.push(vt ? head + ': ' + vt : head);
      // round 25 (R24 L7): "exact" is about the gate, not the time; say how loose the time is
      const note = timingNote(key, false, ev.window);
      if (note) lines.push('time: about ' + fmtT(t) + ' (' + note + ')');
    } else {
      lines.push('tag: ' + tag);
    }
  }
  if ((isInferred(ev) || isInferred(ins)) && tag !== 'exact') lines.push('inferred from overlay speed, not engine telemetry');
  lines.push(pastLine(ins ? ins.past : null, tag === 'exact' && approxTime(key, false) ? key : ''));
  return { title, lines };
}

// Round 28 (critic 5 L1): what the event panel shows, as a pure function (app.js only draws it).
// A list row is the title, the vehicle and the first line, with a qualifier when the event is
// inferred, derived or a bound; the selected row's detail is every line of eventInfo, in order.
export function evPanelRows(items, sel, display) {
  display = display || {};
  return (Array.isArray(items) ? items : []).map((it, i) => {
    const ev = (it && it.ev) || {};
    const ins = it ? it.ins : null;
    const d = eventInfo(ev, ins);
    const title = d.title + (ev.vehicle ? ' (' + (display[ev.vehicle] || ev.vehicle) + ')' : '');
    const tag = ins && typeof ins.tag === 'string' ? ins.tag : '';
    const q = isInferred(ev) || isInferred(ins) ? 'inferred'
      : tag === 'lower bound' || (!tag && ev.bound === 'lower') ? 'lower bound'
        : isDerived(ev) || isDerived(ins) ? 'derived' : '';
    const row = d.lines[0] + (q && d.lines[0] !== 'time withheld' ? ' (' + q + ')' : '');
    return { title, row, color: it ? it.color : undefined, sel: i === sel, detail: i === sel ? d.lines.slice() : null };
  });
}

// Round 20 (R19-3): the end card shows only gated events, with the same rule as the event panel.
// A lower bound says "at least" (and, on its time, what endCardText says), a withheld event says so, and nothing is taken
// from the raw samples (a frozen or offset sample is never a summary value).
// Round 20 (R19-5): engine events carry "inferred" (they come from the overlay speed).
const END_CELLS = [
  { key: 'max_q', label: 'MAX Q', unit: 'kPa', digits: 1, pick: 'first' },
  { key: 'meco', label: 'MECO', unit: 'km/h', digits: 0, pick: 'first' },
  { key: 'seco', label: 'SECO', unit: 'km/h', digits: 0, pick: 'first' },
  { key: 'peak_speed', label: 'PEAK SPEED', unit: 'km/h', digits: 0, pick: 'max' },
  { key: 'apogee', label: 'PEAK ALTITUDE', unit: 'km', digits: 1, pick: 'max' },
];

export function endSummary(raw) {
  raw = raw || {};
  const evs = (Array.isArray(raw.events) ? raw.events : []).filter((e) => e && isNum(e.t));
  const wh = Array.isArray(raw.events_withheld) ? raw.events_withheld : [];
  const out = [];
  for (const c of END_CELLS) {
    const mine = evs.filter((e) => e.key === c.key && isNum(e.value));
    let e = null;
    if (mine.length) {
      // round 22: 'first' is the earliest in time, whatever the order of the events list
      e = c.pick === 'max' ? mine.reduce((a, b) => (b.value > a.value ? b : a)) : mine.reduce((a, b) => (b.t < a.t ? b : a));
    }
    if (e) {
      const bound = e.bound === 'lower';
      const inferred = typeof e.basis === 'string' && e.basis.indexOf('inferred') === 0;
      out.push({ key: c.key, label: c.label, unit: c.unit, value: e.value, digits: c.digits, t: e.t,
                 vehicle: e.vehicle == null ? null : String(e.vehicle), bound, inferred, withheld: false,
                 window: Array.isArray(e.window) ? e.window.slice(0, 2) : null });
    } else if (wh.some((w) => w && w.key === c.key)) {
      out.push({ key: c.key, label: c.label, unit: '', value: null, digits: 0, t: null, vehicle: null,
                 bound: false, inferred: false, withheld: true });
    }
  }
  return out;
}
