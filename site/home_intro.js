// HOME INTRO (home_intro.js): 7.2s cinematic opening on the Flight Replay home page.
// Uses real Starship Flight 16 telemetry in the existing Three.js engine with a three-quarter front
// chase camera keeping pace as the rocket flies right to left over the curved Earth below.
// Skippable via Skip button, any tap/click, or Esc. Plays once per visit (sessionStorage), never on
// deep links, and skips automatically when prefers-reduced-motion is enabled.

const SEEN_KEY = 'fr_home_intro_seen';
const INTRO_DURATION_S = 7.2;
const T_START = 122;   // T+02:02: full stacked Starship + Super Heavy at ~41 km, 4,940 km/h
const T_END = 200;     // T+03:20: Ship accelerating at ~100 km, 6,850 km/h after hot staging at T+145

const qs = () => new URLSearchParams(location.search);

function shouldPlayIntro() {
  const p = qs();
  if (p.get('force_intro') === '1' || p.get('intro_clip') === '1') return true;
  if (p.get('nointro') === '1' || p.get('intro') === '0') return false;
  // Never play on deep links or non-home paths
  if (location.pathname !== '/' && location.pathname !== '/index.html') return false;
  const deepKeys = ['flight', 'compare', 't', 'cam', 'proof', 'split', 'mode', 'leg', 'ui', 'local', 'tune'];
  for (const k of deepKeys) {
    if (p.has(k)) return false;
  }
  // Respect prefers-reduced-motion
  try {
    if (window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches) return false;
  } catch (_) {}
  // Play once per visit
  try {
    if (sessionStorage.getItem(SEEN_KEY) === '1') return false;
  } catch (_) {}
  return true;
}

function easeInOut(u) {
  return u < 0.5 ? 2 * u * u : 1 - Math.pow(-2 * u + 2, 2) / 2;
}

function smooth(a, b, x) {
  const t = Math.max(0, Math.min(1, (x - a) / (b - a)));
  return t * t * (3 - 2 * t);
}

function fmtClock(t) {
  const s = Math.max(0, Math.round(t));
  const m = Math.floor(s / 60);
  const r = s % 60;
  return 'T+' + String(m).padStart(2, '0') + ':' + String(r).padStart(2, '0');
}

function computeCam(u, aspect) {
  const e = easeInOut(u);
  const portrait = aspect < 0.85;
  // Subtle slow orbit around the 3/4 front-starboard diagonal keeping nose leading right-to-left
  const azDeg = 36 + 16 * e;
  const elDeg = 15 + 5 * e;
  // Breathe distance out gently around hot staging (u ~ 0.30..0.55) so both booster and ship stay framed
  const sepPulse = smooth(0.24, 0.38, u) * (1 - smooth(0.56, 0.78, u));
  const baseDist = (2.35 + 0.22 * e + 0.58 * sepPulse) * (portrait ? 1.28 : 1.0);
  // Pre-staging (T < 145, u < 0.295) shift look point slightly toward Ship nose; post-staging center on Ship
  const preStage = 1 - smooth(0.27, 0.34, u);
  const lookNose = 0.30 * preStage - 0.04 * sepPulse;
  return {
    active: true,
    snap: true,
    azDeg,
    elDeg,
    distH: baseDist,
    lookNose,
    sx: portrait ? 0.0 : (0.05 - 0.01 * e),
    sy: portrait ? (0.07 + 0.03 * e) : (0.13 + 0.04 * e),
    fov: portrait ? 56 : 44,
    roll: 0,
  };
}

function sampleTelemetry(globe, t) {
  try {
    const F = globe && globe.F;
    if (!F) return null;
    const v = (t >= 145 && F.upper) ? F.upper : (F.first || F.upper);
    if (!v || !v.sample) return null;
    const alt = v.sample('alt_km', t);
    const spd = v.sample('speed_kmh', t);
    return {
      alt: (alt != null && isFinite(alt)) ? alt : null,
      spd: (spd != null && isFinite(spd)) ? spd : null,
      phase: t < 144 ? 'Ascent' : (t < 164 ? 'Hot staging' : 'Ship ascent'),
    };
  } catch (_) {
    return null;
  }
}

const API = {
  active: false,
  played: false,
  skipped: false,
  duration: INTRO_DURATION_S,
  skip: () => {},
  setProgress: null,
};
window.__frIntro = API;

function buildOverlay() {
  const el = document.createElement('div');
  el.id = 'fr-home-intro';
  el.setAttribute('role', 'region');
  el.setAttribute('aria-label', 'Flight Replay opening animation');
  el.innerHTML =
    '<div class="fri-top">' +
      '<div class="fri-brand"><span class="fri-dot" aria-hidden="true"></span><span>FLIGHTREPLAY</span></div>' +
    '</div>' +
    '<div class="fri-bottom">' +
      '<div class="fri-caption">' +
        '<div class="fri-title">Starship Flight 16, real telemetry, time compressed</div>' +
        '<div class="fri-meta" id="fri-meta">T+02:02 · 41 km · 4,940 km/h · Ascent</div>' +
        '<div class="fri-note">Read from public launch webcast overlays. Independent project, not affiliated with SpaceX.</div>' +
      '</div>' +
      '<button type="button" class="fri-skip" id="fri-skip" aria-label="Skip opening animation">Skip</button>' +
    '</div>' +
    '<div class="fri-bar" aria-hidden="true"><div class="fri-bar-fill" id="fri-bar-fill"></div></div>';
  document.body.appendChild(el);
  return el;
}

function startIntro() {
  if (!shouldPlayIntro()) return;
  const p = qs();
  const clipMode = p.get('intro_clip') === '1';
  const captureMode = p.get('capture') === '1';

  // Wait until viewer is ready AND after first paint so LCP is never delayed
  let tries = 0;
  function waitReady() {
    tries++;
    const fr = window.__fr;
    const st = fr && fr.state ? fr.state() : null;
    if (!fr || !fr.globe || !st || !st.ready) {
      // Slow devices and busy machines can take well over 10 s to finish loading the viewer.
      if (tries < 2400) setTimeout(waitReady, 50);
      return;
    }
    // Only run on Starship Flight 16 default home load
    if (st.flight !== 'ss16' && !clipMode && p.get('force_intro') !== '1') return;

    // Start only after the page's largest contentful paint has happened, so the intro never delays LCP.
    const begin = () => requestAnimationFrame(() => requestAnimationFrame(() => runIntro(fr, clipMode, captureMode)));
    if (clipMode || captureMode) { begin(); return; }
    let lcpSeen = false;
    try {
      const po = new PerformanceObserver((list) => { if (list.getEntries().length) lcpSeen = true; });
      po.observe({ type: 'largest-contentful-paint', buffered: true });
    } catch (_) { lcpSeen = true; }
    const t0 = performance.now();
    const waitLcp = () => {
      if (lcpSeen || performance.now() - t0 > 4000) { setTimeout(begin, 150); return; }
      setTimeout(waitLcp, 50);
    };
    waitLcp();
  }
  waitReady();
}

function runIntro(fr, clipMode, captureMode) {
  const globe = fr.globe;
  if (!globe) return;

  API.active = true;
  API.played = true;
  API.skipped = false;

  if (clipMode) document.body.classList.add('fr-intro-clip');
  document.body.classList.add('fr-intro-active');
  const overlay = buildOverlay();
  const metaEl = overlay.querySelector('#fri-meta');
  const barEl = overlay.querySelector('#fri-bar-fill');
  const skipBtn = overlay.querySelector('#fri-skip');

  // Ensure chase camera and pause normal 1x clock while intro drives time compression
  try {
    fr.setCam('chase');
    fr.pause();
  } catch (_) {}

  let finished = false;
  let rafId = 0;
  let t0 = null;

  function applyU(uRaw) {
    const u = Math.max(0, Math.min(1, uRaw));
    const simT = T_START + (T_END - T_START) * u;
    const aspect = (window.innerWidth || 1280) / Math.max(1, window.innerHeight || 720);
    globe._homeIntro = computeCam(u, aspect);
    fr.seek(simT);
    const tel = sampleTelemetry(globe, simT);
    if (metaEl && tel) {
      const parts = [fmtClock(simT)];
      if (tel.alt != null) parts.push(tel.alt.toFixed(1) + ' km');
      if (tel.spd != null) parts.push(Math.round(tel.spd).toLocaleString('en-US') + ' km/h');
      parts.push(tel.phase);
      metaEl.textContent = parts.join(' · ');
    }
    if (barEl) barEl.style.width = (u * 100).toFixed(2) + '%';
  }

  function finish(wasSkipped) {
    if (finished) return;
    finished = true;
    API.active = false;
    API.skipped = !!wasSkipped;
    if (rafId) cancelAnimationFrame(rafId);
    window.removeEventListener('keydown', onKey, true);
    try { sessionStorage.setItem(SEEN_KEY, '1'); } catch (_) {}

    // Release intro camera and settle smoothly into normal home view + Start Here panel
    globe._homeIntro = null;
    overlay.classList.add('leaving');
    document.body.classList.add('fr-intro-settling');
    document.body.classList.remove('fr-intro-active');
    document.body.classList.remove('fr-intro-clip');

    // Reset flight to T+0 so Start Here panel stays un-compacted and replay starts fresh
    if (!clipMode) {
      try {
        fr.seek(0);
        fr.play();
      } catch (_) {}
    }

    setTimeout(() => {
      if (overlay.parentNode) overlay.parentNode.removeChild(overlay);
      document.body.classList.remove('fr-intro-settling');
    }, 600);
  }

  API.skip = () => finish(true);
  API.setProgress = (u) => {
    applyU(u);
    return fr.step ? fr.step(0.016) : Promise.resolve();
  };

  function onKey(e) {
    if (e.key === 'Escape' || e.key === 'Esc') {
      e.preventDefault();
      e.stopPropagation();
      finish(true);
    }
  }

  skipBtn.addEventListener('click', (e) => {
    e.preventDefault();
    e.stopPropagation();
    finish(true);
  });
  overlay.addEventListener('click', (e) => {
    if (clipMode) return;
    e.preventDefault();
    finish(true);
  });
  window.addEventListener('keydown', onKey, true);

  applyU(0);
  requestAnimationFrame(() => overlay.classList.add('visible'));

  if (captureMode) {
    // Deterministic external stepping via window.__frIntro.setProgress(u)
    return;
  }

  function tick(now) {
    if (finished) return;
    if (t0 === null) t0 = now;
    const elapsed = (now - t0) / 1000;
    const u = Math.min(1, elapsed / INTRO_DURATION_S);
    applyU(u);
    if (elapsed >= INTRO_DURATION_S) {
      finish(false);
      return;
    }
    rafId = requestAnimationFrame(tick);
  }
  rafId = requestAnimationFrame(tick);
}

if (document.readyState === 'loading') {
  document.addEventListener('DOMContentLoaded', startIntro, { once: true });
} else {
  startIntro();
}
