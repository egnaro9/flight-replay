// flightreplay viewer - hidden shot-tuning HUD for Proof Mode (BH-92).
// Loaded only when the URL has tune=1 (see app.js). Normal visits never fetch or run this file.
// Shows the live shot numbers and copies a ready-to-paste verify/<flight>.json keyframe.

const FIELDS = {
  chase: [['frame', 'world'], ['az', 30], ['el', 10], ['dist', 2.9], ['fov', 48], ['look', 0], ['sx', 0], ['sy', 0], ['roll', 0]],
  onboard: [['along', 0.96], ['out', 1.05], ['side', 3.1], ['lookAlong', -0.45], ['lookSide', 0.35], ['fov', 58], ['sx', 0], ['sy', 0], ['roll', 0]],
  pad: [['dist', 2.9], ['side', 1.45], ['height', 0.3], ['lookAlong', 0.18], ['fov', null], ['sx', 0], ['sy', 0], ['roll', 0]],
};
const r3 = (v) => Math.round(v * 1000) / 1000;

export function initTune({ globe, proofApi, getT }) {
  const box = document.createElement('div');
  box.className = 'tune-hud';
  box.id = 'tune-hud';
  box.innerHTML = '<div class="tune-head"><b>TUNE</b><span class="tune-t"></span></div>'
    + '<div class="tune-cue"></div><div class="tune-mode"></div><pre class="tune-vals"></pre>'
    + '<button type="button" class="tune-copy">Copy Shot JSON</button>';
  document.body.appendChild(box);
  const $ = (c) => box.querySelector(c);
  const tEl = $('.tune-t'), cueEl = $('.tune-cue'), modeEl = $('.tune-mode'), valsEl = $('.tune-vals'), btn = $('.tune-copy');
  let last = null;

  function snapshot() {
    const st = globe._tuneState;
    const t = st ? st.t : getT();
    const mode = st ? st.mode : globe.camMode;
    const cue = proofApi && proofApi.tuneCue ? proofApi.tuneCue() : null;
    let kf = null;
    if (st && st.shot && FIELDS[mode]) {
      kf = { dt: r3(t - st.cueT) };
      for (const [k, d] of FIELDS[mode]) {
        let v = st.shot[k];
        if (v === undefined) v = k === 'fov' && d === null ? st.fov : d;
        if (v === undefined) continue;
        kf[k] = typeof v === 'number' ? r3(v) : v;
      }
    }
    return { t, mode, cue, kf };
  }

  function paint() {
    const s = snapshot();
    last = s;
    tEl.textContent = ' t=' + (isFinite(s.t) ? s.t.toFixed(1) : '?') + 's';
    cueEl.textContent = s.cue ? 'cue ' + s.cue.t + ' ' + String(s.cue.cam).toUpperCase() + (s.cue.note ? ': ' + s.cue.note : '') : 'cue: none (AUTO CAM off)';
    const label = s.mode === 'globe' || s.mode === 'free' ? 'FREE' : String(s.mode).toUpperCase();
    modeEl.textContent = 'camera ' + label + (s.kf ? '' : ' (no shot active)');
    valsEl.textContent = s.kf ? Object.keys(s.kf).filter((k) => k !== 'dt').map((k) => (k === 'roll' ? 'roll_deg' : k) + ' ' + s.kf[k]).join('\n') : '';
    btn.disabled = !s.kf;
  }

  async function copy(text) {
    try { await navigator.clipboard.writeText(text); return true; } catch (_) { /* fall back below */ }
    try {
      const ta = document.createElement('textarea');
      ta.value = text; ta.style.position = 'fixed'; ta.style.opacity = '0';
      document.body.appendChild(ta); ta.select();
      const ok = document.execCommand('copy'); ta.remove(); return ok;
    } catch (_) { return false; }
  }

  btn.addEventListener('click', async (e) => {
    e.stopPropagation();
    paint();
    if (!last || !last.kf) return;
    const text = JSON.stringify(last.kf);
    if (window.__fr) window.__fr.tuneJson = text;
    const ok = await copy(text);
    btn.textContent = ok ? 'Copied!' : 'Copy failed';
    btn.classList.toggle('ok', ok);
    setTimeout(() => { btn.textContent = 'Copy Shot JSON'; btn.classList.remove('ok'); }, 1200);
  });
  // drag the header to move the panel out of the way
  const head = $('.tune-head'); head.style.cursor = 'move';
  head.addEventListener('pointerdown', (e) => {
    const r = box.getBoundingClientRect(), ox = e.clientX - r.left, oy = e.clientY - r.top;
    const mv = (m) => { box.style.left = Math.max(0, m.clientX - ox) + 'px'; box.style.top = Math.max(0, m.clientY - oy) + 'px'; };
    const up = () => { window.removeEventListener('pointermove', mv); window.removeEventListener('pointerup', up); };
    window.addEventListener('pointermove', mv); window.addEventListener('pointerup', up);
  });
  for (const ev of ['pointerdown', 'wheel', 'dblclick']) box.addEventListener(ev, (e) => e.stopPropagation());

  paint();
  setInterval(paint, 120);
}
