// flightreplay viewer - the event list, the event panel rows and the insights check (pure module:
// no DOM, no fetch). Round 25 (critic 2 M2): app.js used to build these itself, untested; it now
// calls these functions, and tests/test_c2_fixes.py runs them on every viewer/data file.

import { eventValueText } from './readout.js';

export const SHORT = {
  liftoff: 'LIFTOFF', max_q: 'MAX Q', meco: 'MECO', stage_sep: 'STAGING', ses1: 'SES-1',
  boostback_start: 'BB START', boostback_end: 'BB END', apogee: 'APOGEE', seco: 'SECO', peak_speed: 'V MAX',
};
export const INSIGHTS_SCHEMA = 'flightreplay-insights/1';

function isNum(x) { return typeof x === 'number' && isFinite(x); }

// The events the viewer draws: the gated events of telemetry.json inside [tStart, tEnd], sorted by
// time, each with its bound and basis (the flags, captions and the panel read both).
export function buildEvents(raw, family, tStart, tEnd) {
  const events = (raw && Array.isArray(raw.events) ? raw.events : [])
    .filter((e) => e && isNum(e.t) && e.t >= tStart && e.t <= tEnd)
    .map((e) => {
      const ev = { key: String(e.key || ''), label: String(e.label || e.key || 'Event'), t: e.t, value: e.value };
      ev.vid = e.vehicle == null ? null : e.vehicle;      // raw vehicle id, for the insights lookup
      ev.bound = e.bound == null ? null : e.bound;
      ev.basis = typeof e.basis === 'string' ? e.basis : null;   // round 20 (R19-5)
      ev.window = Array.isArray(e.window) ? e.window.slice(0, 2) : null;   // round 25 (R24 L7)
      ev.title = ev.label.toUpperCase();
      ev.short = SHORT[ev.key] || ev.title.slice(0, 10);
      // director edit (red team L3): on Falcon this event is the overlay switch to the stage 2 view
      if (ev.key === 'stage_sep' && family === 'falcon') { ev.short = 'S2 VIEW'; ev.title = 'STAGE 2 VIEW'; }
      ev.valueText = eventValueText(ev);
      ev.quiet = false;
      return ev;
    })
    .sort((a, b) => a.t - b.t);
  for (const ev of events) {
    if (ev.key === 'peak_speed') ev.quiet = events.some((o) => o !== ev && o.key !== 'peak_speed' && Math.abs(o.t - ev.t) <= 10);
  }
  // director edit (red team L3): on Falcon the derived SES-1 is the same overlay switch; one globe label
  const s2v = events.find((e) => e.key === 'stage_sep' && family === 'falcon');
  const ses = events.find((e) => e.key === 'ses1');
  if (s2v && ses && ses.t === s2v.t) { ses.quiet = true; s2v.title = 'STAGE 2 VIEW, SES-1'; }
  return events;
}

// The event panel rows: each drawn event with its insights entry (same key and same vehicle), then
// the events that insights lists as withheld. ev carries bound, basis and window, so eventInfo can
// say "lower bound", "inferred" and "about" (round 25, critic 2 M1).
export function eventItems(events, insights, colors) {
  const list = insights && Array.isArray(insights.events) ? insights.events : [];
  const same = (a, b) => (a == null ? null : a) === (b == null ? null : b);
  const items = (events || []).map((ev) => ({
    ev: { key: ev.key, label: ev.label, t: ev.t, value: ev.value, vehicle: ev.vid, bound: ev.bound,
          basis: ev.basis, window: ev.window },
    ins: list.find((x) => x && x.key === ev.key && same(x.vehicle, ev.vid)),
    color: (colors && colors(ev)) || '#a9bbd6',
  }));
  for (const x of list) {
    if (x && x.tag === 'withheld') {
      items.push({ ev: { key: x.key, label: x.label, t: null, value: null, vehicle: x.vehicle,
                         basis: typeof x.basis === 'string' ? x.basis : null }, ins: x, color: '#8696b0' });
    }
  }
  return items;
}

// An insights document is shown only when it has the expected schema and an events list, and was
// built from exactly the telemetry file the viewer loaded (round 19, R18 N2): telemetryHex is the
// sha256 of those bytes, in hex.
export function acceptInsights(doc, telemetryHex) {
  if (!doc || doc.schema !== INSIGHTS_SCHEMA || !Array.isArray(doc.events)) return null;
  if (typeof doc.telemetry_sha256 !== 'string' || typeof telemetryHex !== 'string') return null;
  return doc.telemetry_sha256 === telemetryHex ? doc : null;
}
