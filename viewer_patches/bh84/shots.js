// flightreplay viewer - per-cue camera shots for Proof Mode AUTO CAM (BH-84).
// A verify/<flight>.json camera cue may carry an optional "shot" object. Without it the cue camera is exactly the old default,
// so every existing manifest keeps working. A shot is either flat numbers or { "k": [ {"dt": 0, ...}, {"dt": 30, ...} ] }
// (keyframes, dt = seconds since the cue start, linear interpolation) for second by second framing.
//
// chase shot : frame 'world'|'vehicle', az, el, dist (vehicle heights), fov, look (along nose, vehicle heights from centre),
//              sx, sy (where the vehicle sits on screen, -1..1), roll (deg)
//              world   : az 0 = camera uprange of the vehicle, +90 = camera on its right, el = camera elevation above the local horizon
//              vehicle : az about the nose axis from right (0) to back (90), el = toward the tail
// onboard    : side (hull radii, negative mirrors), along (0..1 of height), out (hull radii), lookAlong, lookSide, fov, roll, sx, sy
// pad        : dist (heights uprange), side (heights, + right), height (heights above ground), lookAlong, fov, roll, sx, sy

export function resolveShot(spec, dt) {
  if (!spec || typeof spec !== 'object') return null;
  const ks = Array.isArray(spec.k) ? spec.k.filter((x) => x && isFinite(x.dt)).sort((a, b) => a.dt - b.dt) : null;
  if (!ks || !ks.length) { const o = {}; for (const key in spec) if (key !== 'k') o[key] = spec[key]; return o; }
  const base = {};
  for (const key in spec) if (key !== 'k') base[key] = spec[key];
  if (dt <= ks[0].dt) return Object.assign(base, ks[0]);
  const last = ks[ks.length - 1];
  if (dt >= last.dt) return Object.assign(base, last);
  let i = 0;
  while (i < ks.length - 2 && ks[i + 1].dt <= dt) i++;
  const a = ks[i], b = ks[i + 1];
  const u = (dt - a.dt) / Math.max(1e-6, b.dt - a.dt);
  const s = u * u * (3 - 2 * u);
  const out = Object.assign(base, a);
  for (const key in b) {
    if (key === 'dt') continue;
    const x = a[key], y = b[key];
    out[key] = (typeof x === 'number' && typeof y === 'number') ? x + (y - x) * s : (u < 0.5 ? (x === undefined ? y : x) : y);
  }
  return out;
}

export const num = (v, d) => (typeof v === 'number' && isFinite(v) ? v : d);

// Shift the aim point so the target lands at screen offset (sx, sy) in -1..1 (+x right, +y up). Mutates look.
export function applyScreenShift(pos, look, up, fovDeg, aspect, sx, sy, tmp) {
  if (!sx && !sy) return;
  const d = pos.distanceTo(look);
  const halfH = d * Math.tan((fovDeg * Math.PI) / 360);
  const halfW = halfH * aspect;
  tmp.f.copy(look).sub(pos).normalize();
  tmp.r.crossVectors(tmp.f, up);
  if (tmp.r.lengthSq() < 1e-12) return;
  tmp.r.normalize();
  tmp.u.crossVectors(tmp.r, tmp.f).normalize();
  look.addScaledVector(tmp.r, -sx * halfW).addScaledVector(tmp.u, -sy * halfH);
}

export function rollUp(pos, look, up, rollDeg, tmp) {
  if (!rollDeg) return;
  tmp.f.copy(look).sub(pos).normalize();
  up.applyAxisAngle(tmp.f, (rollDeg * Math.PI) / 180);
}
