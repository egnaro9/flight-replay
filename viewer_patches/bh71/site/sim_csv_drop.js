// flightreplay viewer - client-side drag-and-drop telemetry CSV parser and converter.
// Supports Flight Replay CSVs, student rocketry logs, and GNC/flight-dynamics CSVs
// (WGS-84 ECEF, quaternions/Euler, throttle, discrete events, and sanitized custom_channels).
import { ecefToGeodetic } from './sim_private_telemetry.js?v=20261219e';

const G0 = 9.80665;
const R_EARTH_KM = 6371.0;
const DEG = Math.PI / 180;
const MAX_CUSTOM_CHANNELS = 64;

function sanitizeText(val, maxLen = 120) {
  let s = String(val == null ? '' : val);
  s = s.replace(/[\x00-\x1f\x7f]+/g, ' ');
  s = s.replace(/<[^>]*>/g, '');
  s = s.replace(/[<>"'&\x60]+/g, '');
  s = s.replace(/\s+/g, ' ').trim();
  if (s.length > maxLen) s = s.slice(0, maxLen).trim();
  return s;
}

function sanitizeChannelName(name, maxLen = 64) {
  let s = sanitizeText(name, maxLen);
  s = s.replace(/[^A-Za-z0-9_.:/-]+/g, '_').replace(/^_+|_+$/g, '');
  if (s.length > maxLen) s = s.slice(0, maxLen);
  return s || 'channel';
}

function parseCsvRows(text) {
  const rows = [];
  let row = [];
  let field = '';
  let inQuotes = false;
  const src = String(text || '').replace(/^\uFEFF/, '');
  for (let i = 0; i < src.length; i++) {
    const ch = src[i];
    if (inQuotes) {
      if (ch === '"') {
        if (src[i + 1] === '"') { field += '"'; i++; }
        else inQuotes = false;
      } else {
        field += ch;
      }
    } else if (ch === '"') {
      inQuotes = true;
    } else if (ch === ',') {
      row.push(field.trim());
      field = '';
    } else if (ch === '\n' || ch === '\r') {
      if (ch === '\r' && src[i + 1] === '\n') i++;
      row.push(field.trim());
      if (row.some((c) => c !== '')) rows.push(row);
      row = [];
      field = '';
    } else {
      field += ch;
    }
  }
  row.push(field.trim());
  if (row.some((c) => c !== '')) rows.push(row);
  return rows.filter((r) => !(r.length && r[0].startsWith('#')));
}

function normCol(name) {
  return String(name || '').trim().toLowerCase().replace(/[^a-z0-9]+/g, '_').replace(/^_|_$/g, '');
}

function findCol(headers, aliases) {
  for (const alias of aliases) {
    const idx = headers.indexOf(alias);
    if (idx !== -1) return { idx, name: headers[idx] };
  }
  return null;
}

function toNum(v) {
  if (v == null || v === '') return null;
  const n = Number(v);
  return Number.isFinite(n) ? n : null;
}

function stdRho(hKm) {
  const h = Math.max(0, hKm);
  if (h > 120) return 0;
  if (h <= 11) return 1.225 * Math.pow(1 - 0.0065 * h * 1000 / 288.15, 4.2561);
  if (h <= 25) return 0.3639 * Math.exp(-(h - 11) / 6.3416);
  return 0.04008 * Math.exp(-(h - 25) / 7.2);
}

function destPoint(latDeg, lonDeg, azDeg, distKm) {
  const lat1 = latDeg * DEG;
  const lon1 = lonDeg * DEG;
  const brng = azDeg * DEG;
  const d = distKm / R_EARTH_KM;
  const sinLat1 = Math.sin(lat1), cosLat1 = Math.cos(lat1);
  const sinD = Math.sin(d), cosD = Math.cos(d);
  const lat2 = Math.asin(Math.max(-1, Math.min(1, sinLat1 * cosD + cosLat1 * sinD * Math.cos(brng))));
  const lon2 = lon1 + Math.atan2(Math.sin(brng) * sinD * cosLat1, cosD - sinLat1 * Math.sin(lat2));
  return [lat2 / DEG, (((lon2 / DEG) + 540) % 360) - 180];
}

function normalizeQuat(qw, qx, qy, qz) {
  if (qw == null || qx == null || qy == null || qz == null) return null;
  const norm = Math.hypot(qw, qx, qy, qz);
  if (norm < 1e-12) return null;
  return [
    Math.round((qw / norm) * 1e8) / 1e8,
    Math.round((qx / norm) * 1e8) / 1e8,
    Math.round((qy / norm) * 1e8) / 1e8,
    Math.round((qz / norm) * 1e8) / 1e8,
  ];
}

function buildVehicleSeries(rows, units, site, azDeg, extraCols, thrIsPct) {
  rows.sort((a, b) => a.t - b.t);
  const n = rows.length;
  const t = new Array(n);
  const alt_km = new Array(n);
  const speed_kmh = new Array(n);
  const q_kpa = new Array(n);
  const proper_g = new Array(n);
  const lat = new Array(n);
  const lon = new Array(n);
  const alt_status = new Array(n);
  const speed_status = new Array(n);

  const hasLatLon = rows.some((r) => r.lat !== null && r.lon !== null);
  const hasEcefPos = rows.some((r) => r.ecef !== null);
  const hasEcefVel = rows.some((r) => r.ecefV !== null);
  const hasQuat = rows.some((r) => r.quat !== null);
  const hasEuler = rows.some((r) => r.pitch !== null || r.yaw !== null || r.roll !== null);
  const hasThr = rows.some((r) => r.throttle !== null);

  let downrangeKm = 0;
  for (let i = 0; i < n; i++) {
    const r = rows[i];
    t[i] = r.t;
    const hKm = r.alt !== null ? Math.max(0, r.alt * units.altToKm) : (r.altFromEcefKm != null ? Math.max(0, r.altFromEcefKm) : null);
    const vKmh = r.vel !== null ? Math.max(0, Math.abs(r.vel) * units.velToKmh) : (r.velFromEcefKmh != null ? Math.max(0, r.velFromEcefKmh) : null);
    alt_km[i] = hKm;
    speed_kmh[i] = vKmh;
    alt_status[i] = r.altStatus || (hKm !== null ? 'read' : 'missing');
    speed_status[i] = r.speedStatus || (vKmh !== null ? 'read' : 'missing');

    if (r.qKpa !== null) {
      q_kpa[i] = Math.max(0, r.qKpa);
    } else if (hKm !== null && vKmh !== null) {
      const vMs = vKmh / 3.6;
      q_kpa[i] = Math.round((0.5 * stdRho(hKm) * vMs * vMs / 1000) * 100) / 100;
    } else {
      q_kpa[i] = null;
    }

    if (r.gLoad !== null) {
      proper_g[i] = r.gLoad;
    } else {
      proper_g[i] = null;
    }

    if (hasLatLon && r.lat !== null && r.lon !== null) {
      lat[i] = r.lat;
      lon[i] = r.lon;
    } else {
      if (i > 0) {
        const dt = Math.max(0, r.t - rows[i - 1].t);
        const vPrev = speed_kmh[i - 1];
        if (vKmh !== null && vPrev !== null && dt > 0) {
          const vAvgMs = 0.5 * (vKmh + vPrev) / 3.6;
          const dhM = (hKm !== null && alt_km[i - 1] !== null) ? (hKm - alt_km[i - 1]) * 1000 : 0;
          const vVert = dhM / dt;
          const vHoriz = Math.sqrt(Math.max(0, vAvgMs * vAvgMs - vVert * vVert));
          downrangeKm += (vHoriz * dt) / 1000;
        }
      }
      const [dLat, dLon] = destPoint(site.lat, site.lon, azDeg, downrangeKm);
      lat[i] = dLat;
      lon[i] = dLon;
    }
  }

  for (let i = 0; i < n; i++) {
    if (proper_g[i] !== null) continue;
    const i0 = Math.max(0, i - 1);
    const i1 = Math.min(n - 1, i + 1);
    const dt = t[i1] - t[i0];
    if (dt > 1e-6 && speed_kmh[i0] !== null && speed_kmh[i1] !== null) {
      const dvMs = (speed_kmh[i1] - speed_kmh[i0]) / 3.6;
      proper_g[i] = Math.round(Math.max(0, (dvMs / dt + G0) / G0) * 100) / 100;
    } else {
      proper_g[i] = 1.0;
    }
  }

  const out = {
    t, alt_km, speed_kmh, q_kpa, proper_g, lat, lon, alt_status, speed_status,
    has_measured_attitude: hasQuat || hasEuler,
    has_measured_throttle: hasThr,
  };

  if (hasEcefPos) {
    out.ecef_x_m = rows.map((r) => (r.ecef ? r.ecef[0] : null));
    out.ecef_y_m = rows.map((r) => (r.ecef ? r.ecef[1] : null));
    out.ecef_z_m = rows.map((r) => (r.ecef ? r.ecef[2] : null));
  }
  if (hasEcefVel) {
    out.ecef_vx_ms = rows.map((r) => (r.ecefV ? r.ecefV[0] : null));
    out.ecef_vy_ms = rows.map((r) => (r.ecefV ? r.ecefV[1] : null));
    out.ecef_vz_ms = rows.map((r) => (r.ecefV ? r.ecefV[2] : null));
  }
  if (hasQuat) out.attitude_quat = rows.map((r) => r.quat);
  if (hasEuler) {
    out.attitude_euler_deg = {
      pitch: rows.map((r) => r.pitch),
      yaw: rows.map((r) => r.yaw),
      roll: rows.map((r) => r.roll),
    };
  }
  if (hasThr) {
    out.throttle = rows.map((r) => {
      if (r.throttle == null) return null;
      const v = thrIsPct ? r.throttle / 100 : r.throttle;
      return Math.max(0, Math.min(1, v));
    });
  }

  const custom_channels = {};
  let chCount = 0;
  for (const ec of extraCols) {
    if (chCount >= MAX_CUSTOM_CHANNELS) break;
    const vals = rows.map((r) => r.extras[ec.idx]);
    if (vals.some((v) => v !== null)) {
      let safeName = sanitizeChannelName(ec.raw);
      if (Object.prototype.hasOwnProperty.call(custom_channels, safeName)) {
        let sfx = 2;
        while (Object.prototype.hasOwnProperty.call(custom_channels, safeName + '_' + sfx)) sfx++;
        safeName = safeName + '_' + sfx;
      }
      custom_channels[safeName] = vals;
      chCount++;
    }
  }
  if (chCount > 0) out.custom_channels = custom_channels;
  return out;
}

function detectEvents(vehicles, explicitEvents) {
  const events = Array.isArray(explicitEvents) ? explicitEvents.slice() : [];
  const seen = new Set(events.map((e) => e.key + '|' + e.vehicle + '|' + Math.round(e.t * 10)));
  const add = (key, label, t, vehicle, value, basis) => {
    const sig = key + '|' + vehicle + '|' + Math.round(t * 10);
    if (seen.has(sig)) return;
    seen.add(sig);
    events.push({ key, label: sanitizeText(label, 80) || key, t, vehicle, value, basis });
  };
  for (const [vid, v] of Object.entries(vehicles)) {
    if (!v.t.length) continue;
    add('liftoff', 'Liftoff', v.t[0], vid, 0, 'telemetry');
    let bestAlt = -1, bestAltI = -1, bestQ = -1, bestQI = -1;
    for (let i = 0; i < v.t.length; i++) {
      if (v.alt_km[i] !== null && v.alt_km[i] > bestAlt) { bestAlt = v.alt_km[i]; bestAltI = i; }
      if (v.q_kpa[i] !== null && v.q_kpa[i] > bestQ) { bestQ = v.q_kpa[i]; bestQI = i; }
    }
    if (bestQI >= 0 && bestQ > 0.1) add('max_q', 'Max Q', v.t[bestQI], vid, bestQ, 'derived');
    if (bestAltI >= 0 && bestAlt > 0.05) add('apogee', 'Apogee', v.t[bestAltI], vid, bestAlt, 'telemetry');
  }
  events.sort((a, b) => a.t - b.t);
  return events;
}

export function parseTelemetryCsv(csvText, fileName) {
  const rows = parseCsvRows(csvText);
  if (rows.length < 3) {
    throw new Error('CSV must contain a header line and at least 2 telemetry rows.');
  }
  const rawHeaders = rows[0];
  const headers = rawHeaders.map(normCol);

  const timeCol = findCol(headers, ['t', 't_s', 'time', 'time_s', 'mission_time', 'mission_time_s', 'met', 'met_s', 'elapsed_s', 'sec', 'seconds']);
  if (!timeCol) throw new Error('Missing time column (expected t, t_s, time, or time_s).');

  const altCol = findCol(headers, ['alt_km', 'altitude_km', 'alt_m', 'altitude_m', 'height_m', 'alt', 'altitude', 'h_km', 'h_m']);
  const velCol = findCol(headers, ['speed_kmh', 'vel_kmh', 'velocity_kmh', 'v_kmh', 'vel_ms', 'velocity_ms', 'speed_ms', 'v_ms', 'speed', 'vel', 'velocity']);
  const latCol = findCol(headers, ['lat', 'latitude', 'lat_deg']);
  const lonCol = findCol(headers, ['lon', 'lng', 'longitude', 'lon_deg']);
  const vehCol = findCol(headers, ['vehicle', 'stage', 'veh', 'body']);
  const gCol = findCol(headers, ['g_load', 'proper_g', 'accel_g', 'g']);
  const qCol = findCol(headers, ['q_kpa', 'dynamic_pressure_kpa', 'q']);
  const altStCol = findCol(headers, ['alt_status', 'altitude_status']);
  const spStCol = findCol(headers, ['speed_status', 'vel_status', 'velocity_status']);

  const exCol = findCol(headers, ['x', 'x_m', 'ecef_x', 'ecef_x_m']);
  const eyCol = findCol(headers, ['y', 'y_m', 'ecef_y', 'ecef_y_m']);
  const ezCol = findCol(headers, ['z', 'z_m', 'ecef_z', 'ecef_z_m']);
  const evxCol = findCol(headers, ['vx', 'vx_ms', 'ecef_vx', 'ecef_vx_ms']);
  const evyCol = findCol(headers, ['vy', 'vy_ms', 'ecef_vy', 'ecef_vy_ms']);
  const evzCol = findCol(headers, ['vz', 'vz_ms', 'ecef_vz', 'ecef_vz_ms']);
  const hasEcefPos = !!(exCol && eyCol && ezCol);
  const hasEcefVel = !!(evxCol && evyCol && evzCol);

  const qwCol = findCol(headers, ['qw', 'q_w', 'quat_w']);
  const qxCol = findCol(headers, ['qx', 'q_x', 'quat_x']);
  const qyCol = findCol(headers, ['qy', 'q_y', 'quat_y']);
  const qzCol = findCol(headers, ['qz', 'q_z', 'quat_z']);
  const hasQuat = !!(qwCol && qxCol && qyCol && qzCol);

  const pitchCol = findCol(headers, ['pitch_deg', 'pitch']);
  const yawCol = findCol(headers, ['yaw_deg', 'yaw']);
  const rollCol = findCol(headers, ['roll_deg', 'roll']);
  const thrCol = findCol(headers, ['throttle', 'throttle_frac', 'throttle_pct', 'throttle_percent']);
  const evCol = findCol(headers, ['event', 'event_label', 'discrete_event', 'events']);

  if (!altCol && !velCol && !hasEcefPos && !hasEcefVel) {
    throw new Error('Missing altitude, velocity, or ECEF state columns.');
  }

  const knownIdx = new Set(
    [timeCol, altCol, velCol, latCol, lonCol, vehCol, gCol, qCol, altStCol, spStCol,
      exCol, eyCol, ezCol, evxCol, evyCol, evzCol, qwCol, qxCol, qyCol, qzCol,
      pitchCol, yawCol, rollCol, thrCol, evCol]
      .filter(Boolean)
      .map((c) => c.idx),
  );
  const extraCols = [];
  for (let i = 0; i < rawHeaders.length; i++) {
    if (!knownIdx.has(i)) extraCols.push({ idx: i, raw: rawHeaders[i] });
  }

  const parsed = [];
  const explicitEvents = [];
  let maxAbsAlt = 0;
  let maxAbsVel = 0;
  let maxThr = 0;

  for (let i = 1; i < rows.length; i++) {
    const r = rows[i];
    const tVal = toNum(r[timeCol.idx]);
    if (tVal === null) continue;
    const altVal = altCol ? toNum(r[altCol.idx]) : null;
    const velVal = velCol ? toNum(r[velCol.idx]) : null;
    const ex = hasEcefPos ? toNum(r[exCol.idx]) : null;
    const ey = hasEcefPos ? toNum(r[eyCol.idx]) : null;
    const ez = hasEcefPos ? toNum(r[ezCol.idx]) : null;
    const evx = hasEcefVel ? toNum(r[evxCol.idx]) : null;
    const evy = hasEcefVel ? toNum(r[evyCol.idx]) : null;
    const evz = hasEcefVel ? toNum(r[evzCol.idx]) : null;
    if (altVal === null && velVal === null && (ex === null || ey === null || ez === null) && (evx === null || evy === null || evz === null)) continue;

    if (altVal !== null && Math.abs(altVal) > maxAbsAlt) maxAbsAlt = Math.abs(altVal);
    if (velVal !== null && Math.abs(velVal) > maxAbsVel) maxAbsVel = Math.abs(velVal);

    const thrVal = thrCol ? toNum(r[thrCol.idx]) : null;
    if (thrVal !== null && thrVal > maxThr) maxThr = thrVal;

    const rawVeh = vehCol && r[vehCol.idx] ? normCol(r[vehCol.idx]) : 'stage1';
    const veh = rawVeh || 'stage1';
    const extras = {};
    for (const ec of extraCols) extras[ec.idx] = toNum(r[ec.idx]);

    let latVal = latCol ? toNum(r[latCol.idx]) : null;
    let lonVal = lonCol ? toNum(r[lonCol.idx]) : null;
    let altFromEcefKm = null;
    if (ex !== null && ey !== null && ez !== null) {
      const g = ecefToGeodetic(ex, ey, ez);
      if (latVal === null) latVal = g.lat;
      if (lonVal === null) lonVal = g.lon;
      if (altVal === null) altFromEcefKm = g.alt_km;
    }
    let velFromEcefKmh = null;
    if (evx !== null && evy !== null && evz !== null && velVal === null) {
      velFromEcefKmh = Math.hypot(evx, evy, evz) * 3.6;
    }

    if (evCol && r[evCol.idx]) {
      const lbl = sanitizeText(r[evCol.idx], 80);
      if (lbl) {
        explicitEvents.push({ key: normCol(lbl) || 'event', label: lbl, t: tVal, vehicle: veh, value: null, basis: 'telemetry' });
      }
    }

    parsed.push({
      t: tVal,
      alt: altVal,
      vel: velVal,
      altFromEcefKm,
      velFromEcefKmh,
      veh,
      lat: latVal,
      lon: lonVal,
      gLoad: gCol ? toNum(r[gCol.idx]) : null,
      qKpa: qCol ? toNum(r[qCol.idx]) : null,
      altStatus: altStCol && r[altStCol.idx] ? sanitizeText(r[altStCol.idx], 24) : null,
      speedStatus: spStCol && r[spStCol.idx] ? sanitizeText(r[spStCol.idx], 24) : null,
      ecef: (ex !== null && ey !== null && ez !== null) ? [ex, ey, ez] : null,
      ecefV: (evx !== null && evy !== null && evz !== null) ? [evx, evy, evz] : null,
      quat: hasQuat ? normalizeQuat(toNum(r[qwCol.idx]), toNum(r[qxCol.idx]), toNum(r[qyCol.idx]), toNum(r[qzCol.idx])) : null,
      pitch: pitchCol ? toNum(r[pitchCol.idx]) : null,
      yaw: yawCol ? toNum(r[yawCol.idx]) : null,
      roll: rollCol ? toNum(r[rollCol.idx]) : null,
      throttle: thrVal,
      extras,
    });
  }

  if (parsed.length < 2) {
    throw new Error('CSV has fewer than 2 valid numeric telemetry rows.');
  }

  let altUnit = 'km', altToKm = 1;
  if (altCol) {
    if (altCol.name.endsWith('_m') || altCol.name === 'alt_m' || altCol.name === 'altitude_m' || altCol.name === 'height_m') {
      altUnit = 'm'; altToKm = 0.001;
    } else if (altCol.name.endsWith('_km')) {
      altUnit = 'km'; altToKm = 1;
    } else if (maxAbsAlt > 600) {
      altUnit = 'm (auto-detected)'; altToKm = 0.001;
    } else {
      altUnit = 'km (auto-detected)'; altToKm = 1;
    }
  } else if (hasEcefPos) {
    altUnit = 'km (from WGS-84 ECEF)';
  }

  let velUnit = 'km/h', velToKmh = 1;
  if (velCol) {
    if (velCol.name.endsWith('_ms') || velCol.name === 'vel_ms' || velCol.name === 'velocity_ms' || velCol.name === 'speed_ms') {
      velUnit = 'm/s'; velToKmh = 3.6;
    } else if (velCol.name.endsWith('_kmh')) {
      velUnit = 'km/h'; velToKmh = 1;
    } else if (altToKm === 0.001 && maxAbsVel < 4000) {
      velUnit = 'm/s (auto-detected)'; velToKmh = 3.6;
    } else if (maxAbsVel > 4500) {
      velUnit = 'km/h (auto-detected)'; velToKmh = 1;
    } else {
      velUnit = 'm/s (auto-detected)'; velToKmh = 3.6;
    }
  } else if (hasEcefVel) {
    velUnit = 'km/h (from ECEF velocity)';
  }

  const thrIsPct = !!(thrCol && (thrCol.name.endsWith('_pct') || thrCol.name.endsWith('_percent') || maxThr > 1.5));

  let site = { name: 'Local CSV Launch Site (Spaceport America)', lat: 32.990, lon: -106.975 };
  const firstLL = parsed.find((p) => p.lat !== null && p.lon !== null);
  if (firstLL) site = { name: 'CSV Telemetry Site', lat: firstLL.lat, lon: firstLL.lon };
  const azDeg = 90.0;

  const groups = new Map();
  for (const row of parsed) {
    if (!groups.has(row.veh)) groups.set(row.veh, []);
    groups.get(row.veh).push(row);
  }

  const vehicles = {};
  const customNames = new Set();
  for (const [vid, vrows] of groups.entries()) {
    if (vrows.length < 2) continue;
    const vDoc = buildVehicleSeries(vrows, { altToKm, velToKmh }, site, azDeg, extraCols, thrIsPct);
    vehicles[vid] = vDoc;
    if (vDoc.custom_channels) {
      for (const k of Object.keys(vDoc.custom_channels)) customNames.add(k);
    }
  }
  if (!Object.keys(vehicles).length) {
    throw new Error('No vehicle in the CSV had at least 2 valid rows.');
  }

  const safeFile = sanitizeText(fileName || 'local_flight.csv', 100) || 'local_flight.csv';
  const cleanName = safeFile.replace(/\.csv$/i, '') || 'local_flight';
  const idSlug = cleanName.toLowerCase().replace(/[^a-z0-9]+/g, '_').replace(/^_|_$/g, '') || 'local_csv';
  const events = detectEvents(vehicles, explicitEvents);

  return {
    schema: 'flightreplay-csv/1',
    meta: {
      name: idSlug,
      title: sanitizeText(cleanName + ' (Local CSV)', 120),
      family: 'falcon',
      site,
      azimuth_deg: azDeg,
      isLocalCsv: true,
      isLocalData: true,
      sourceFile: safeFile,
      hasEcef: hasEcefPos || hasEcefVel,
      customChannelNames: Array.from(customNames).sort(),
      csvStats: {
        totalRows: rows.length - 1,
        validRows: parsed.length,
        altUnit,
        velUnit,
        hasLatLon: !!firstLL,
        columns: rawHeaders.map((h) => sanitizeChannelName(h)),
      },
      assumptions: [
        'Loaded locally in the browser from ' + safeFile + ' (' + parsed.length + ' valid rows).',
        'Altitude unit: ' + altUnit + '; Velocity unit: ' + velUnit + '.',
        firstLL ? 'Ground track uses lat/lon or ECEF coordinates from the CSV.' : 'Ground track synthesized from horizontal velocity along azimuth 90 deg from Spaceport America.',
      ],
    },
    anomalies: { status: 'local_csv', flags: [], incomplete: [], ok: true },
    fills: [],
    events,
    vehicles,
  };
}
