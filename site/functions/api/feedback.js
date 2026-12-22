// POST /api/feedback: timestamped viewer accuracy reports (BH-71). Cloudflare Pages Function writing to D1 (binding FEEDBACK_DB).
// Privacy: no cookies and no personal data stored. The only identifier is ip_hash, a SHA-256 of the connecting IP plus a daily
// salt, used for a small hourly rate limit. The IP itself is never stored.

const CATEGORIES = ['spot_on', 'telemetry', 'staging', 'camera', 'sync', 'other'];
const MAX_BODY = 4096;
const HOURLY_LIMIT = 15;

const json = (obj, status, extra) => new Response(JSON.stringify(obj), {
  status,
  headers: Object.assign({ 'content-type': 'application/json; charset=utf-8', 'cache-control': 'no-store' }, extra || {}),
});

async function sha256Hex(text) {
  const buf = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(text));
  return Array.from(new Uint8Array(buf), (b) => b.toString(16).padStart(2, '0')).join('');
}

function clean(v, max) {
  if (typeof v !== 'string') return null;
  // drop control characters, keep normal text
  const s = v.replace(/[\u0000-\u0008\u000b\u000c\u000e-\u001f\u007f]/g, '').trim();
  return s.length > max ? null : s;
}

export async function onRequestPost(context) {
  const { request, env } = context;
  if (!env.FEEDBACK_DB) return json({ ok: false, error: 'storage_unavailable' }, 503);
  const ct = request.headers.get('content-type') || '';
  if (ct.indexOf('application/json') < 0) return json({ ok: false, error: 'content_type' }, 415);
  let raw;
  try { raw = await request.text(); } catch (e) { return json({ ok: false, error: 'read' }, 400); }
  if (raw.length > MAX_BODY) return json({ ok: false, error: 'too_large' }, 413);
  let b;
  try { b = JSON.parse(raw); } catch (e) { return json({ ok: false, error: 'bad_json' }, 400); }
  if (!b || typeof b !== 'object' || Array.isArray(b)) return json({ ok: false, error: 'bad_json' }, 400);

  // honeypot: bots fill the hidden field. Pretend success and store nothing.
  if (typeof b.website === 'string' && b.website.length > 0) return json({ ok: true }, 200);

  const flightId = clean(b.flight_id, 80);
  if (!flightId) return json({ ok: false, error: 'flight_id' }, 400);
  const missionT = b.mission_t;
  if (typeof missionT !== 'number' || !isFinite(missionT) || Math.abs(missionT) > 1e7) return json({ ok: false, error: 'mission_t' }, 400);
  const camMode = clean(b.cam_mode, 32);
  if (!camMode) return json({ ok: false, error: 'cam_mode' }, 400);
  if (typeof b.category !== 'string' || CATEGORIES.indexOf(b.category) < 0) return json({ ok: false, error: 'category' }, 400);
  let note = '';
  if (b.note != null && b.note !== '') {
    note = clean(b.note, 500);
    if (note === null) return json({ ok: false, error: 'note' }, 400);
  }
  let syncOffset = 0;
  if (b.sync_offset != null) {
    if (typeof b.sync_offset !== 'number' || !isFinite(b.sync_offset)) return json({ ok: false, error: 'sync_offset' }, 400);
    syncOffset = Math.max(-60, Math.min(60, b.sync_offset));
  }
  let viewport = '';
  if (b.viewport != null && b.viewport !== '') {
    viewport = clean(b.viewport, 24);
    if (viewport === null) return json({ ok: false, error: 'viewport' }, 400);
  }

  const ip = request.headers.get('CF-Connecting-IP') || 'unknown';
  const day = new Date().toISOString().slice(0, 10);
  const ipHash = (await sha256Hex(ip + '|' + day + '|' + (env.FEEDBACK_SALT || 'flightreplay-feedback'))).slice(0, 32);

  const db = env.FEEDBACK_DB;
  try {
    const recent = await db.prepare("SELECT COUNT(*) AS n FROM feedback WHERE ip_hash = ?1 AND created_at >= datetime('now', '-1 hour')").bind(ipHash).first();
    if (recent && recent.n >= HOURLY_LIMIT) return json({ ok: false, error: 'rate_limited' }, 429, { 'retry-after': '3600' });
    const res = await db.prepare('INSERT INTO feedback (flight_id, mission_t, cam_mode, sync_offset, category, note, viewport, ip_hash) VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?7, ?8)')
      .bind(flightId, missionT, camMode, syncOffset, b.category, note, viewport, ipHash).run();
    const id = res && res.meta ? res.meta.last_row_id : null;
    return json({ ok: true, id }, 201);
  } catch (e) {
    return json({ ok: false, error: 'storage_error' }, 500);
  }
}

export async function onRequest() {
  return json({ ok: false, error: 'method_not_allowed' }, 405, { allow: 'POST' });
}
