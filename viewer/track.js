// flightreplay viewer - which samples of a vehicle's track are a model, and the altitude the globe
// draws across gaps (pure module: no DOM, no three.js).
// Round 27 (critic 4 M2): the globe held the last altitude across a missing span and dimmed only
// alt_status 'model', so the ss15 booster boostback (altitude not read T+140 to 189, track_status
// 'model' T+143 to 190) was drawn flat at full brightness and then jumped. Now a sample is drawn as a
// model when its altitude is modelled, its ground track is modelled, or its altitude was not read,
// and the drawn altitude runs straight across an internal gap.

const isNum = (x) => typeof x === 'number' && isFinite(x);

// 1 where the globe draws the sample as a model: alt_status or track_status 'model', or no read altitude.
export function modelMask(d, n) {
  const al = Array.isArray(d.alt_km) ? d.alt_km : [];
  const st = Array.isArray(d.alt_status) ? d.alt_status : [];
  const ts = Array.isArray(d.track_status) ? d.track_status : [];
  const m = new Uint8Array(n);
  for (let i = 0; i < n; i++) m[i] = (st[i] === 'model' || ts[i] === 'model' || !isNum(al[i])) ? 1 : 0;
  return m;
}

// Fill NaN samples: a straight line between the samples on both sides of an internal gap, 0 before
// the first value, the last value after the last one. Values are clamped at 0.
export function bridgeGaps(src) {
  const n = src.length, out = new Float32Array(n);
  let prev = -1;
  for (let i = 0; i < n; i++) {
    if (src[i] === src[i]) {
      const v = Math.max(0, src[i]);
      if (prev >= 0 && i - prev > 1) {
        const a = out[prev];
        for (let k = prev + 1; k < i; k++) out[k] = a + (v - a) * (k - prev) / (i - prev);
      } else if (prev < 0) {
        for (let k = 0; k < i; k++) out[k] = 0;
      }
      out[i] = v;
      prev = i;
    }
  }
  if (prev < 0) return out;
  for (let k = prev + 1; k < n; k++) out[k] = out[prev];
  return out;
}

// The runs of modelMask that the globe draws (samples with a ground position, from showFrom on), as
// [{t_a, t_b, why}] in mission time; why lists 'altitude not read', 'altitude modelled' and
// 'track modelled' as they apply anywhere in the run.
export function modelSpans(v) {
  const d = v.d, n = v.n, t = v.t;
  const m = modelMask(d, n);
  const lat = Array.isArray(d.lat) ? d.lat : [], lon = Array.isArray(d.lon) ? d.lon : [];
  const al = Array.isArray(d.alt_km) ? d.alt_km : [];
  const st = Array.isArray(d.alt_status) ? d.alt_status : [];
  const ts = Array.isArray(d.track_status) ? d.track_status : [];
  const from = isNum(v.showFrom) ? v.showFrom : t[0];
  const out = [];
  let cur = null;
  for (let i = 0; i < n; i++) {
    const drawn = m[i] && isNum(lat[i]) && isNum(lon[i]) && t[i] >= from - 1e-9;
    if (drawn) {
      if (!cur) { cur = { t_a: t[i], t_b: t[i], why: new Set() }; out.push(cur); }
      cur.t_b = t[i];
      if (!isNum(al[i])) cur.why.add('altitude not read');
      if (st[i] === 'model') cur.why.add('altitude modelled');
      if (ts[i] === 'model') cur.why.add('track modelled');
    } else {
      cur = null;
    }
  }
  const order = ['altitude not read', 'altitude modelled', 'track modelled'];
  return out.map((s) => ({ t_a: s.t_a, t_b: s.t_b, why: order.filter((w) => s.why.has(w)) }));
}
