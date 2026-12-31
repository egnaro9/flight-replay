// BH-151: optional "Center rocket" display crop for the synced webcast in Proof Mode.
// The webcast is a cross-origin YouTube iframe, so pixels cannot be read in the browser. Instead a
// per-second rocket position track, computed offline from the public webcast (center/<flight>.json),
// drives a CSS scale and translate on a wrapper around the video. Display only: no telemetry changes.
// Off by default. The toggle is only shown for flights that have a track.

const LABEL = 'Display crop, tracked in post from the public webcast';
const ZOOM = 1.6;
const TAU_S = 0.35;          // damping time constant, keeps the crop from jittering
const MAX_INTERP_GAP_S = 2;  // bridge single missed seconds only; longer blanks return to the original framing
const DEAD_ZONE = 0.012;    // normalized; small rocket motion inside this radius does not move the crop
const UNAVAILABLE = 'Tracking unavailable for this shot';

export function initCenterRocket(opts) {
  const { panel, acts, before } = opts;
  let indexPromise = null;
  const tracks = new Map();
  let flightId = null;
  let track = null;
  let on = false;
  let raf = 0;
  let lastTs = 0;
  let cur = { s: 1, tx: 0, ty: 0 };
  let wrap = null;

  const btn = document.createElement('button');
  btn.type = 'button';
  btn.className = 'btn proof-hbtn';
  btn.id = 'proof-center-rocket';
  btn.textContent = 'CENTER ROCKET';
  btn.hidden = true;
  btn.setAttribute('aria-pressed', 'false');
  btn.title = 'Optional display crop that keeps the rocket near the middle of the webcast view. ' + LABEL + '. Click again for the original framing.';
  if (before && before.parentNode === acts) acts.insertBefore(btn, before); else acts.append(btn);

  const label = document.createElement('div');
  label.id = 'proof-center-label';
  label.className = 'proof-center-label';
  label.textContent = LABEL;
  label.hidden = true;
  label.setAttribute('role', 'note');

  function loadIndex() {
    if (!indexPromise) {
      indexPromise = fetch('center/index.json', { cache: 'no-cache' })
        .then((r) => (r.ok ? r.json() : null))
        .then((d) => new Set(((d && d.flights) || []).map((f) => f && f.flight_id).filter(Boolean)))
        .catch(() => new Set());
    }
    return indexPromise;
  }
  function loadTrack(id) {
    if (tracks.has(id)) return tracks.get(id);
    const p = fetch('center/' + encodeURIComponent(id) + '.json', { cache: 'no-cache' })
      .then((r) => (r.ok ? r.json() : null))
      .then((d) => {
        if (!d || !Array.isArray(d.samples)) return null;
        const samples = d.samples.filter((s) => Array.isArray(s));
        return { samples, shots: Array.isArray(d.shots) ? d.shots : [], follow: Array.isArray(d.follow) ? d.follow : [] };
      })
      .catch(() => null);
    tracks.set(id, p);
    return p;
  }

  async function setFlight(id) {
    flightId = id || null;
    track = null;
    setOn(false);
    btn.hidden = true;
    if (!flightId) return;
    const ids = await loadIndex();
    if (id !== flightId || !ids.has(id)) return;
    const t = await loadTrack(id);
    if (id !== flightId) return;
    track = t && t.samples && t.samples.length ? t : null;
    btn.hidden = !track;
  }

  function setOn(v) {
    on = !!v && !!track;
    btn.classList.toggle('on', on);
    btn.setAttribute('aria-pressed', on ? 'true' : 'false');
    btn.textContent = on ? 'ORIGINAL FRAMING' : 'CENTER ROCKET';
    label.hidden = !on;
    if (on) refreshLabel(null);
    if (on) start();
  }
  btn.addEventListener('click', (e) => { e.stopPropagation(); setOn(!on); });

  function shotOf(t) {
    if (!track || !track.shots) return 0;
    for (const sh of track.shots) {
      if (t >= sh[0] && t <= sh[1]) return sh[2];
    }
    return null;
  }
  function followOf(t) {
    if (!track || !track.follow) return null;
    for (const f of track.follow) {
      if (t >= f[0] && t <= f[1]) return f;
    }
    return null;
  }

  // Deterministic display path: dead zone applied forward in video time, reset at each shot.
  let pathCache = null;
  function displayPath() {
    if (pathCache && pathCache.src === track) return pathCache.rows;
    const a = track.samples;
    const rows = [];
    let hx = null, hy = null, hs = null;
    for (const s of a) {
      const shot = shotOf(s[0]);
      if (s[1] == null || s[2] == null) {
        hx = hy = null; hs = shot;
        rows.push([s[0], null, null, shot]);
        continue;
      }
      if (hx == null || shot !== hs) {
        hx = s[1]; hy = s[2]; hs = shot;
      } else {
        const dx = s[1] - hx, dy = s[2] - hy;
        if (Math.hypot(dx, dy) > DEAD_ZONE) { hx = s[1]; hy = s[2]; }
      }
      rows.push([s[0], hx, hy, shot]);
    }
    pathCache = { src: track, rows };
    return rows;
  }

  // Track lookup at video time vt. Returns null where the track is blank.
  // Does not interpolate across a camera cut (different shot ids).
  function sampleAt(vt) {
    if (!track || !isFinite(vt)) return null;
    const a = displayPath();
    if (vt < a[0][0] - 0.5 || vt > a[a.length - 1][0] + 0.5) return null;
    let i = Math.floor(vt - a[0][0]);
    i = Math.max(0, Math.min(a.length - 1, i));
    while (i > 0 && a[i][0] > vt) i--;
    while (i < a.length - 1 && a[i + 1][0] <= vt) i++;
    const p = a[i];
    const q = i < a.length - 1 ? a[i + 1] : null;
    const ok = (s) => s && s[1] != null && s[2] != null;
    const sameShot = (u, v) => u && v && u[3] === v[3];
    if (ok(p) && q && ok(q) && sameShot(p, q) && q[0] - p[0] <= MAX_INTERP_GAP_S) {
      const f = Math.max(0, Math.min(1, (vt - p[0]) / (q[0] - p[0])));
      return { x: p[1] + (q[1] - p[1]) * f, y: p[2] + (q[2] - p[2]) * f, t: vt };
    }
    if (ok(p) && q && ok(q) && !sameShot(p, q)) {
      // camera cut between p and q: hold the nearer side, never blend across the cut
      const mid = (p[0] + q[0]) / 2;
      const s = vt < mid ? p : q;
      return { x: s[1], y: s[2], t: s[0] };
    }
    if (ok(p) && vt - p[0] <= 0.5) return { x: p[1], y: p[2], t: vt };
    if (q && ok(q) && q[0] - vt <= 0.5 && (!p || (sameShot(p, q) && q[0] - p[0] <= MAX_INTERP_GAP_S) || !ok(p))) {
      if (!p || !ok(p) || sameShot(p, q)) return { x: q[1], y: q[2], t: vt };
    }
    if (!ok(p)) {
      let j = i - 1;
      while (j >= 0 && !ok(a[j]) && p[0] - a[j][0] <= MAX_INTERP_GAP_S) j--;
      if (j >= 0 && ok(a[j]) && q && ok(q) && sameShot(a[j], q) && q[0] - a[j][0] <= MAX_INTERP_GAP_S + 1) {
        const f = (vt - a[j][0]) / (q[0] - a[j][0]);
        return { x: a[j][1] + (q[1] - a[j][1]) * f, y: a[j][2] + (q[2] - a[j][2]) * f, t: vt };
      }
    }
    return null;
  }

  function ensureWrap(stage) {
    const media = stage.querySelector('.proof-yt, .proof-localvid');
    if (!media) return null;
    if (media.parentNode && media.parentNode.classList && media.parentNode.classList.contains('proof-center-wrap')) {
      wrap = media.parentNode;
    } else {
      wrap = document.createElement('div');
      wrap.className = 'proof-center-wrap';
      stage.insertBefore(wrap, media);
      wrap.append(media);
    }
    if (label.parentNode !== stage) stage.append(label);
    return media;
  }

  function target(stage, media) {
    const identity = { s: 1, tx: 0, ty: 0 };
    if (!on || !track) return identity;
    const pos = sampleAt(opts.getVideoTime());
    if (!pos) return identity;
    const W = stage.clientWidth, H = stage.clientHeight;
    const mw = media.offsetWidth, mh = media.offsetHeight;
    if (W < 10 || H < 10 || mw < 10 || mh < 10) return identity;
    // YouTube draws the 16:9 picture inside the iframe, letterboxed if the iframe is taller
    const cw = Math.min(mw, mh * 16 / 9), ch = cw * 9 / 16;
    const cx0 = (mw - cw) / 2, cy0 = (mh - ch) / 2;
    // the media can carry its own translate(-50%, -50%) or translate(-50%, 0) from the FIT/FILL layout
    let mtx = 0, mty = 0;
    const mtf = getComputedStyle(media).transform;
    if (mtf && mtf !== 'none') { try { const mm = new DOMMatrixReadOnly(mtf); mtx = mm.m41; mty = mm.m42; } catch (e) { /* ignore */ } }
    const ml = wrap.offsetLeft + media.offsetLeft + mtx, mt = wrap.offsetTop + media.offsetTop + mty;
    const rx = ml + cx0 + pos.x * cw, ry = mt + cy0 + pos.y * ch;
    const fol = followOf(opts.getVideoTime());
    const s = fol && fol[3] ? Math.min(ZOOM, 1.35) : ZOOM;
    let tx = W / 2 - s * rx, ty = H / 2 - s * ry;
    // keep the picture covering the stage: no empty edges
    const L = ml + cx0, T = mt + cy0, R = L + cw, B = T + ch;
    const txMin = W - s * R, txMax = -s * L;
    const tyMin = H - s * B, tyMax = -s * T;
    tx = txMin <= txMax ? Math.min(txMax, Math.max(txMin, tx)) : (txMin + txMax) / 2;
    ty = tyMin <= tyMax ? Math.min(tyMax, Math.max(tyMin, ty)) : (tyMin + tyMax) / 2;
    return { s, tx, ty };
  }

  function apply() {
    if (!wrap) return;
    if (Math.abs(cur.s - 1) < 0.002 && Math.abs(cur.tx) < 0.5 && Math.abs(cur.ty) < 0.5) {
      wrap.style.transform = '';
      wrap.classList.remove('proof-center-active');
    } else {
      wrap.style.transform = 'translate(' + cur.tx.toFixed(2) + 'px, ' + cur.ty.toFixed(2) + 'px) scale(' + cur.s.toFixed(4) + ')';
      wrap.classList.add('proof-center-active');
    }
  }

  function tick(ts) {
    raf = 0;
    const dt = lastTs ? Math.min(2, (ts - lastTs) / 1000) : 1 / 60;
    lastTs = ts;
    const stage = opts.getStage();
    const media = stage ? ensureWrap(stage) : null;
    let tgt = { s: 1, tx: 0, ty: 0 };
    if (stage && media) tgt = target(stage, media);
    if (on) refreshLabel(sampleAt(opts.getVideoTime()));
    const k = 1 - Math.exp(-dt / TAU_S);
    cur.s += (tgt.s - cur.s) * k;
    cur.tx += (tgt.tx - cur.tx) * k;
    cur.ty += (tgt.ty - cur.ty) * k;
    apply();
    const settled = Math.abs(tgt.s - cur.s) < 0.001 && Math.abs(tgt.tx - cur.tx) < 0.3 && Math.abs(tgt.ty - cur.ty) < 0.3;
    if (!on && settled && tgt.s === 1) {
      cur = { s: 1, tx: 0, ty: 0 };
      apply();
      lastTs = 0;
      return;
    }
    raf = requestAnimationFrame(tick);
  }
  function start() {
    if (!raf) { lastTs = 0; raf = requestAnimationFrame(tick); }
  }

  function refreshLabel(pos) {
    if (!on) { label.hidden = true; return; }
    label.hidden = false;
    if (!pos) {
      label.textContent = UNAVAILABLE;
      return;
    }
    const fol = followOf(opts.getVideoTime());
    label.textContent = fol && fol[2] ? (LABEL + '. Following: ' + fol[2]) : LABEL;
  }

  return {
    setFlight,
    sampleAt,
    state: () => ({ flight: flightId, hasTrack: !!track, on, scale: cur.s, tx: cur.tx, ty: cur.ty, buttonHidden: btn.hidden }),
  };
}
