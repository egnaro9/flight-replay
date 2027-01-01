// BH-76: monotone pad lift for the sim rig (ONBOARD, CHASE, PAD).
// The sim draws the vehicle ~126x oversize while altitude is exaggerated only ~6x, so near liftoff the stack is
// lifted along the site vertical to keep the OLM and tower clear of the exhaust. The old curve tied the lift to
// the real climb in stack heights (dozens of visual stack heights by 3 km) and then faded it to zero between
// 3.2 and 4.6 km, which made the rendered radius PLUMMET while telemetry still climbed.
//
// New curve, a function of u = vehR - LIFTOFF_CLAMP_R (rendered radial climb, radius units):
//   raw(u)  = max(0, D(u) - A(u))        D = real climb in stack heights times visual stack height, A = actual gap
//   cap(u)  = Lpeak * exp(-u / tau)      Lpeak = PAD_LIFT_PEAK_STACKS visual stack heights, tau = Lpeak / PAD_LIFT_MAX_DECAY
//   lift(u) = smin(raw, cap, k)          polynomial smooth min, derivative is a convex mix of raw' and cap'
// Rendered radius R(u) = PAD_R + A(u) + lift(u), and A'(u) = 1. raw' >= -1 and cap' >= -PAD_LIFT_MAX_DECAY, so
// lift' >= -1 and R'(u) >= 0 always (strictly > 0 in the cap branch since PAD_LIFT_MAX_DECAY < 1), for any
// vehicle, any exaggeration, any altitude. The vehicle radius is monotone in telemetry altitude, so the rendered
// radius is monotone in altitude too.
export const PAD_LIFT_PEAK_STACKS = 1.6;
export const PAD_LIFT_MAX_DECAY = 0.55;
export const PAD_R = 1.00009;
export const LIFTOFF_CLAMP_R = 1.00014;
const R_KM = 6371;

export function padLiftFor(vehR, visualH, stackKm, exag) {
  const u = Math.max(0, vehR - LIFTOFF_CLAMP_R);
  const ex = Math.max(0.1, exag || 6);
  const climbKm = u * R_KM / ex;
  const desiredGap = (climbKm / stackKm) * visualH;
  const actualGap = vehR - PAD_R;
  const raw = Math.max(0, desiredGap - actualGap);
  const peak = PAD_LIFT_PEAK_STACKS * visualH;
  const tau = peak / PAD_LIFT_MAX_DECAY;
  const cap = peak * Math.exp(-u / tau);
  const k = 0.3 * peak;
  const h = Math.min(1, Math.max(0, 0.5 + 0.5 * (cap - raw) / k));
  const lift = cap * (1 - h) + raw * h - k * h * (1 - h);
  return Math.max(0, lift);
}

// BH-175: the generic 149 m clamp held Saturn vehicles on the pad while their real altitude
// already exceeded a full stack height, hiding the exhaust inside the pad.
export function saturnEarlyLift(baseLift, vehR, visualH, stackKm, altKm) {
  if (!(stackKm > 0)) return baseLift;
  const a = altKm > 0 ? altKm : 0;
  // Sit on top of the open steel deck before liftoff, and keep the pad in frame during the first climb.
  const pedestal = Math.max(0, 0.1145 * visualH - (LIFTOFF_CLAMP_R - PAD_R));
  const k = Math.min(1, Math.max(0, (a - 0.6) / 1.4));
  const fade = 1 - k * k * (3 - 2 * k);
  const eased = 0.40 * (1 - Math.exp(-0.95 * a / stackKm));
  const wanted = (LIFTOFF_CLAMP_R - PAD_R) + pedestal * fade + eased * visualH;
  return Math.max(baseLift, wanted - (vehR - PAD_R));
}
