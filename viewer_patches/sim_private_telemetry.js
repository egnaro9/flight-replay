// flightreplay viewer - Hardened Private Telemetry Mode drop-in helper module.
// Strictly DOM-safe: zero innerHTML, zero eval, zero Function, zero document.write.
// Uses URL hash fragment #token=... + X-FlightReplay-Token header (never puts token in URL query).

const WGS84_A = 6378137.0;
const WGS84_F = 1.0 / 298.257223563;
const WGS84_B = WGS84_A * (1.0 - WGS84_F);
const WGS84_E2 = 2.0 * WGS84_F - WGS84_F * WGS84_F;
const WGS84_EP2 = (WGS84_A * WGS84_A - WGS84_B * WGS84_B) / (WGS84_B * WGS84_B);
const RAD2DEG = 180.0 / Math.PI;
const TOKEN_HEADER = 'X-FlightReplay-Token';

let _sessionToken = null;

/**
 * Extract the per-session cryptographic token from the URL hash fragment (#token=...)
 * and scrub it from the browser address bar so it stays in memory only.
 */
export function consumeSessionToken() {
  if (_sessionToken) return _sessionToken;
  const hash = String(location.hash || '').replace(/^#/, '');
  if (!hash) return null;
  const params = new URLSearchParams(hash);
  const tok = params.get('token');
  if (tok) {
    _sessionToken = tok;
    params.delete('token');
    try {
      const remaining = params.toString();
      const nextUrl = location.pathname + location.search + (remaining ? '#' + remaining : '');
      history.replaceState(null, '', nextUrl);
    } catch (_e) {
      // Ignore history restrictions in sandboxed environments
    }
  }
  return _sessionToken;
}

/**
 * Convert WGS-84 ECEF coordinates (meters) to geodetic { lat, lon, alt_km }.
 */
export function ecefToGeodetic(xM, yM, zM) {
  const p = Math.hypot(xM, yM);
  if (p < 1e-12) {
    return {
      lat: zM >= 0 ? 90.0 : -90.0,
      lon: 0.0,
      alt_km: (Math.abs(zM) - WGS84_B) / 1000.0,
    };
  }
  const lonRad = Math.atan2(yM, xM);
  const theta = Math.atan2(zM * WGS84_A, p * WGS84_B);
  const sinT = Math.sin(theta);
  const cosT = Math.cos(theta);
  let latRad = Math.atan2(
    zM + WGS84_EP2 * WGS84_B * sinT * sinT * sinT,
    p - WGS84_E2 * WGS84_A * cosT * cosT * cosT,
  );
  for (let i = 0; i < 2; i++) {
    const sinL = Math.sin(latRad);
    const N = WGS84_A / Math.sqrt(1.0 - WGS84_E2 * sinL * sinL);
    latRad = Math.atan2(zM + WGS84_E2 * N * sinL, p);
  }
  const sinL = Math.sin(latRad);
  const cosL = Math.cos(latRad);
  const N = WGS84_A / Math.sqrt(1.0 - WGS84_E2 * sinL * sinL);
  const altM = Math.abs(cosL) > 1e-10
    ? p / cosL - N
    : Math.abs(zM) / Math.abs(sinL) - N * (1.0 - WGS84_E2);
  return {
    lat: latRad * RAD2DEG,
    lon: lonRad * RAD2DEG,
    alt_km: altM / 1000.0,
  };
}

/**
 * Render or toggle the crisp "LOCAL DATA ONLY · ZERO NETWORK UPLOAD" pill in the HUD.
 */
export function showLocalDataBadge(visible, detailText) {
  let pill = document.getElementById('local-data-badge');
  if (!visible) {
    if (pill) pill.hidden = true;
    return;
  }
  if (!pill) {
    pill = document.createElement('span');
    pill.id = 'local-data-badge';
    pill.className = 'local-data-pill';
    pill.setAttribute('role', 'status');
    pill.style.cssText = [
      'display:inline-flex',
      'align-items:center',
      'gap:6px',
      'padding:3px 9px',
      'margin-left:8px',
      'border-radius:999px',
      'font-size:10px',
      'font-weight:600',
      'letter-spacing:0.06em',
      'color:#7ef7c2',
      'background:rgba(12, 46, 36, 0.82)',
      'border:1px solid rgba(126, 247, 194, 0.45)',
      'vertical-align:middle',
      'white-space:nowrap',
    ].join(';');
    const host = document.querySelector('#titleblock .tb-row') || document.getElementById('titleblock') || document.body;
    host.appendChild(pill);
  }
  pill.textContent = 'LOCAL DATA ONLY \u00b7 ZERO NETWORK UPLOAD';
  pill.title = detailText || 'Telemetry parsed locally in-tab or from 127.0.0.1; hardened CSP connect-src self blocks outbound uploads.';
  pill.hidden = false;
}

/**
 * Fetch /api/local-flight.json and optionally stream /api/local-stream via fetch() ReadableStream
 * using the X-FlightReplay-Token header (never puts any secret in a URL query string).
 * Returns a cleanup function that aborts the active stream.
 */
export async function connectLocalBridge({ onFlight, onError, stream = false, token = null }) {
  const activeToken = token || consumeSessionToken();
  const headers = {};
  if (activeToken) headers[TOKEN_HEADER] = activeToken;

  try {
    const res = await fetch('/api/local-flight.json', { cache: 'no-store', headers });
    if (res.ok) {
      const raw = await res.json();
      showLocalDataBadge(true, 'Loaded from authenticated 127.0.0.1 local CLI bridge (/api/local-flight.json).');
      if (typeof onFlight === 'function') onFlight(raw, 'local_bridge');
    } else if (!stream && typeof onError === 'function') {
      onError(new Error('Local bridge returned HTTP ' + res.status + ' for /api/local-flight.json.'));
    }
  } catch (err) {
    if (typeof onError === 'function') onError(err);
  }

  if (!stream) {
    return () => {};
  }

  const controller = new AbortController();
  showLocalDataBadge(true, 'Connected to authenticated 127.0.0.1 SSE stream (/api/local-stream).');

  (async () => {
    try {
      const res = await fetch('/api/local-stream', {
        cache: 'no-store',
        headers,
        signal: controller.signal,
      });
      if (!res.ok || !res.body) {
        if (typeof onError === 'function') onError(new Error('Local SSE stream returned HTTP ' + res.status));
        return;
      }
      const reader = res.body.getReader();
      const decoder = new TextDecoder('utf-8');
      let buf = '';
      let eventName = 'message';
      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        buf += decoder.decode(value, { stream: true });
        const lines = buf.split('\n');
        buf = lines.pop() || '';
        for (const rawLine of lines) {
          const line = rawLine.replace(/\r$/, '');
          if (line.startsWith('event:')) {
            eventName = line.slice(6).trim();
          } else if (line.startsWith('data:')) {
            const payload = line.slice(5).trim();
            if (eventName === 'snapshot' || eventName === 'telemetry') {
              try {
                const parsed = JSON.parse(payload);
                if (parsed && parsed.vehicles && typeof onFlight === 'function') {
                  onFlight(parsed, 'local_stream');
                }
              } catch (_e) {
                // Ignore malformed SSE payload
              }
            }
          } else if (line === '') {
            eventName = 'message';
          }
        }
      }
    } catch (err) {
      if (err && err.name === 'AbortError') return;
      if (typeof onError === 'function') onError(err);
    }
  })();

  return () => controller.abort();
}

/**
 * Sample measured attitude (quaternion [qw, qx, qy, qz] or Euler { pitch, yaw, roll } deg)
 * at mission time t. Returns null when measured attitude is absent so globe.js falls back
 * to physics-derived attitude.
 */
export function sampleMeasuredAttitude(vehicle, t) {
  if (!vehicle || !vehicle.t || !vehicle.t.length) return null;
  const ts = vehicle.t;
  let lo = 0;
  let hi = ts.length - 1;
  if (t <= ts[0]) { lo = hi = 0; }
  else if (t >= ts[hi]) { lo = hi; }
  else {
    while (hi - lo > 1) {
      const mid = (lo + hi) >> 1;
      if (ts[mid] <= t) lo = mid; else hi = mid;
    }
  }
  const span = ts[hi] - ts[lo];
  const f = span > 1e-9 ? (t - ts[lo]) / span : 0;

  if (Array.isArray(vehicle.attitude_quat) && vehicle.attitude_quat[lo]) {
    const q0 = vehicle.attitude_quat[lo];
    const q1 = vehicle.attitude_quat[hi] || q0;
    const dot = q0[0] * q1[0] + q0[1] * q1[1] + q0[2] * q1[2] + q0[3] * q1[3];
    const s = dot < 0 ? -1 : 1;
    const w = q0[0] * (1 - f) + s * q1[0] * f;
    const x = q0[1] * (1 - f) + s * q1[1] * f;
    const y = q0[2] * (1 - f) + s * q1[2] * f;
    const z = q0[3] * (1 - f) + s * q1[3] * f;
    const n = Math.hypot(w, x, y, z) || 1;
    return { mode: 'quat', quat: [w / n, x / n, y / n, z / n] };
  }

  const eu = vehicle.attitude_euler_deg;
  if (eu && (Array.isArray(eu.pitch) || Array.isArray(eu.yaw) || Array.isArray(eu.roll))) {
    const lerpArr = (arr) => {
      if (!Array.isArray(arr) || arr[lo] == null) return 0;
      const a = arr[lo];
      const b = arr[hi] != null ? arr[hi] : a;
      return a + (b - a) * f;
    };
    return {
      mode: 'euler',
      pitch_deg: lerpArr(eu.pitch),
      yaw_deg: lerpArr(eu.yaw),
      roll_deg: lerpArr(eu.roll),
    };
  }
  return null;
}

/**
 * Sample measured throttle in [0, 1] at mission time t, or null if absent.
 */
export function sampleMeasuredThrottle(vehicle, t) {
  if (!vehicle || !Array.isArray(vehicle.throttle) || !vehicle.t || !vehicle.t.length) return null;
  const ts = vehicle.t;
  let lo = 0;
  let hi = ts.length - 1;
  if (t <= ts[0]) return vehicle.throttle[0] ?? null;
  if (t >= ts[hi]) return vehicle.throttle[hi] ?? null;
  while (hi - lo > 1) {
    const mid = (lo + hi) >> 1;
    if (ts[mid] <= t) lo = mid; else hi = mid;
  }
  const a = vehicle.throttle[lo];
  const b = vehicle.throttle[hi];
  if (a == null && b == null) return null;
  if (a == null) return b;
  if (b == null) return a;
  const span = ts[hi] - ts[lo];
  const f = span > 1e-9 ? (t - ts[lo]) / span : 0;
  return Math.max(0, Math.min(1, a + (b - a) * f));
}

/**
 * Attach a selectable custom numeric channel sparkline plot inside #charts-body
 * using strictly createElement + textContent (zero innerHTML).
 */
export function attachCustomChannelPlotter(chartsRoot, rawFlight) {
  if (!chartsRoot) return null;
  const prev = chartsRoot.querySelector('.custom-channel-chart');
  if (prev) prev.remove();

  const vehicles = rawFlight && rawFlight.vehicles ? Object.entries(rawFlight.vehicles) : [];
  const channelSet = new Set();
  for (const [, v] of vehicles) {
    if (v && v.custom_channels && typeof v.custom_channels === 'object') {
      for (const k of Object.keys(v.custom_channels)) channelSet.add(k);
    }
  }
  const names = Array.from(channelSet).sort();
  if (!names.length) return null;

  const wrap = document.createElement('div');
  wrap.className = 'chart custom-channel-chart';

  const head = document.createElement('div');
  head.className = 'ch-head';

  const titleSpan = document.createElement('span');
  titleSpan.className = 'ch-title';
  titleSpan.appendChild(document.createTextNode('CUSTOM '));

  const select = document.createElement('select');
  select.className = 'custom-ch-select';
  select.setAttribute('aria-label', 'Custom telemetry channel');
  for (const name of names) {
    const opt = document.createElement('option');
    opt.value = name;
    opt.textContent = name;
    select.appendChild(opt);
  }
  titleSpan.appendChild(select);

  const valEl = document.createElement('span');
  valEl.className = 'ch-vals custom-ch-val';
  valEl.textContent = '--';

  head.appendChild(titleSpan);
  head.appendChild(valEl);

  const plotDiv = document.createElement('div');
  plotDiv.className = 'ch-plot';
  const canvas = document.createElement('canvas');
  canvas.width = 260;
  canvas.height = 58;
  canvas.style.width = '100%';
  canvas.style.height = '58px';
  canvas.style.display = 'block';
  plotDiv.appendChild(canvas);

  wrap.appendChild(head);
  wrap.appendChild(plotDiv);

  const ctx = canvas.getContext('2d');
  let activeName = names[0];

  function draw(currentT) {
    const w = canvas.width;
    const h = canvas.height;
    ctx.clearRect(0, 0, w, h);

    let ts = null;
    let ys = null;
    for (const [, v] of vehicles) {
      if (v && v.custom_channels && Array.isArray(v.custom_channels[activeName])) {
        ts = v.t;
        ys = v.custom_channels[activeName];
        break;
      }
    }
    if (!ts || !ys || !ts.length) return;

    const finite = ys.filter((y) => typeof y === 'number' && Number.isFinite(y));
    if (!finite.length) return;
    let yMin = Math.min(...finite);
    let yMax = Math.max(...finite);
    if (Math.abs(yMax - yMin) < 1e-9) { yMin -= 1; yMax += 1; }
    const t0 = ts[0];
    const tSpan = Math.max(1e-6, ts[ts.length - 1] - t0);

    ctx.strokeStyle = '#7ef7c2';
    ctx.lineWidth = 1.5;
    ctx.beginPath();
    let started = false;
    for (let i = 0; i < ts.length; i++) {
      const y = ys[i];
      if (typeof y !== 'number' || !Number.isFinite(y)) { started = false; continue; }
      const px = ((ts[i] - t0) / tSpan) * (w - 8) + 4;
      const py = h - 4 - ((y - yMin) / (yMax - yMin)) * (h - 8);
      if (!started) { ctx.moveTo(px, py); started = true; }
      else ctx.lineTo(px, py);
    }
    ctx.stroke();

    if (typeof currentT === 'number' && Number.isFinite(currentT)) {
      const cx = Math.max(4, Math.min(w - 4, ((currentT - t0) / tSpan) * (w - 8) + 4));
      ctx.strokeStyle = 'rgba(255,255,255,0.55)';
      ctx.lineWidth = 1;
      ctx.beginPath();
      ctx.moveTo(cx, 2);
      ctx.lineTo(cx, h - 2);
      ctx.stroke();

      let bestI = 0;
      let bestD = Infinity;
      for (let i = 0; i < ts.length; i++) {
        const d = Math.abs(ts[i] - currentT);
        if (d < bestD) { bestD = d; bestI = i; }
      }
      const curY = ys[bestI];
      valEl.textContent = typeof curY === 'number' && Number.isFinite(curY) ? curY.toFixed(3) : '--';
    }
  }

  select.addEventListener('change', () => {
    activeName = select.value;
    draw(null);
  });

  chartsRoot.appendChild(wrap);
  draw(null);
  return { update: draw };
}
