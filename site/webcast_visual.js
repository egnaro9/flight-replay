// BH-125: show the chopstick open or closed state and attitude graphic presence
// read from the Flight 16 webcast HUD, only inside the verified windows.
// Visual state from the webcast, not a measured angle. No degree values.
(function () {
  const cues = { ascent: null, catch: null };
  let loaded = false;
  function load() {
    Promise.all([
      fetch('data/ss16.json').then((r) => r.json()).catch(() => null),
      fetch('data/ss16_catch.json').then((r) => r.json()).catch(() => null),
    ]).then(([a, c]) => {
      cues.ascent = a && a.webcast_visual_cues ? a.webcast_visual_cues : null;
      cues.catch = c && c.webcast_visual_cues ? c.webcast_visual_cues : null;
      loaded = true;
    });
  }
  function parseClock(txt) {
    const m = /T([+-])(\d+):(\d+):(\d+)/.exec(txt || '');
    if (!m) return null;
    const s = (+m[2]) * 3600 + (+m[3]) * 60 + (+m[4]);
    return m[1] === '-' ? -s : s;
  }
  function visible(el) {
    if (!el || el.hidden) return false;
    const cs = getComputedStyle(el);
    if (cs.display === 'none' || cs.visibility === 'hidden' || parseFloat(cs.opacity) < 0.05) return false;
    const r = el.getBoundingClientRect();
    return r.width > 2 && r.height > 2;
  }
  function ensure() {
    let n = document.getElementById('webcast-visual');
    if (!n) {
      n = document.createElement('div');
      n.id = 'webcast-visual';
      n.setAttribute('role', 'note');
      n.hidden = true;
      document.body.appendChild(n);
    }
    return n;
  }
  function linesFor(doc, t, compact) {
    const out = [];
    if (!doc) return out;
    const phone = window.innerWidth <= 700;
    for (const c of doc.chopsticks || []) {
      if (t >= c.t0 && t <= c.t1) {
        if (c.state === 'open') out.push(phone ? 'Chopsticks open' : 'Chopsticks drawn open');
        else if (c.state === 'closed') out.push(phone ? 'Chopsticks closed' : 'Chopsticks drawn closed');
        else out.push(phone ? 'Chopsticks: state not clear' : 'Chopstick graphic on screen, open or closed not clear');
        if (!compact) out.push(phone ? 'webcast visual, not an angle' : 'Visual state from the webcast, not a measured angle');
      }
    }
    for (const c of doc.attitude_graphic || []) {
      if (t >= c.t0 && t <= c.t1) out.push(phone ? 'Attitude graphic on screen' : 'Attitude graphic on screen in the webcast');
    }
    return out;
  }
  function overlaps(a, b, pad) {
    return !(a.right + pad <= b.left || b.right + pad <= a.left || a.bottom + pad <= b.top || b.bottom + pad <= a.top);
  }
  function blockers() {
    const sel = '#clock, #caption, #qrow, #deck .gauge, #deck .gmeter, #deck .chip, #zoom-ctl, #catch-leg-note, #top-header, #timeline, #tlm-panel, #v10-navball, #globe-exag-badge, button, a.sn-btn, #charts, #endcard';
    const out = [];
    for (const e of document.querySelectorAll(sel)) {
      if (e.id === 'webcast-visual') continue;
      if (!visible(e)) continue;
      out.push(e.getBoundingClientRect());
    }
    return out;
  }
  function tryAt(n, left, top, blocks, anchor, pad) {
    const w = n.getBoundingClientRect().width;
    const h = n.getBoundingClientRect().height;
    if (left < 4 || left + w > window.innerWidth - 4 || top < 4 || top + h > window.innerHeight - 4) return false;
    const box = { left, top, right: left + w, bottom: top + h };
    if (blocks.some((b) => overlaps(box, b, pad))) return false;
    n.style.left = Math.round(left) + 'px';
    n.style.top = Math.round(top) + 'px';
    n.dataset.anchor = anchor;
    return true;
  }
  function place(n) {
    const clk = document.getElementById('clock');
    const cr = clk.getBoundingClientRect();
    const phone = window.innerWidth <= 700;
    n.style.width = 'auto';
    n.style.maxWidth = phone ? '150px' : '360px';
    const blocks = blockers();
    if (phone) {
      n.style.width = '98px';
      n.style.maxWidth = '98px';
      const w0 = n.getBoundingClientRect().width;
      const h0 = n.getBoundingClientRect().height;
      // Left of the clock. Start level with the clock top, then shift up if the
      // label is tall, as long as it stays clear of every control.
      if (4 + w0 <= cr.left - 2) {
        for (let top = cr.top; top >= cr.top - 48; top -= 2) {
          if (tryAt(n, 4, top, blocks, top === cr.top ? 'left-of-clock' : 'left-of-clock-raised', 2)) return true;
        }
      }
      // Right of the clock, same idea.
      if (cr.right + 6 + w0 <= window.innerWidth - 4) {
        for (let top = cr.top; top >= cr.top - 48; top -= 2) {
          if (tryAt(n, cr.right + 6, top, blocks, 'right-of-clock', 2)) return true;
        }
      }
    }
    const candidates = [];
    if (!phone) {
      candidates.push({ left: null, top: cr.top - 8, anchor: 'above' });
      candidates.push({ left: cr.right + 10, top: cr.top, anchor: 'right' });
      candidates.push({ left: cr.left - 10, top: cr.top, anchor: 'left' });
    } else {
      candidates.push({ left: cr.right + 6, top: cr.top, anchor: 'right' });
      candidates.push({ left: cr.left - 6, top: cr.top, anchor: 'left' });
      candidates.push({ left: null, top: cr.top - 4, anchor: 'above' });
    }
    const w = n.getBoundingClientRect().width;
    const h = n.getBoundingClientRect().height;
    for (const c of candidates) {
      let left;
      let top = c.top;
      if (c.anchor === 'above') {
        left = Math.round((window.innerWidth - w) / 2);
        top = c.top - h;
      } else if (c.anchor === 'right') {
        left = c.left;
      } else {
        left = c.left - w;
      }
      if (tryAt(n, left, top, blocks, c.anchor, 3)) return true;
    }
    return false;
  }
  function tick() {
    const n = ensure();
    const app = document.getElementById('app');
    const ready = app && app.classList.contains('ready');
    const loading = document.getElementById('loading');
    const end = document.getElementById('endcard');
    const clk = document.getElementById('clock');
    let hide = !loaded || !ready || !visible(clk);
    if (loading && visible(loading)) hide = true;
    if (end && end.classList.contains('show')) hide = true;
    if (app && (app.classList.contains('charts-open') || app.classList.contains('analysis-mode'))) hide = true;
    const params = new URLSearchParams(location.search);
    const flight = params.get('flight') || '';
    if (flight && flight !== 'ss16') hide = true;
    const catchNote = document.getElementById('catch-leg-note');
    const isCatch = !!(catchNote && !catchNote.hidden && visible(catchNote)) || params.get('leg') === 'catch';
    const t = clk ? parseClock(clk.textContent) : null;
    const lines = hide || t === null ? [] : linesFor(isCatch ? cues.catch : cues.ascent, t);
    if (!lines.length) {
      n.hidden = true;
    } else {
      const render = (arr) => {
        const html = arr.map((s) => '<span>' + s + '</span>').join('');
        if (n.innerHTML !== html) n.innerHTML = html;
        n.hidden = false;
        n.style.visibility = '';
      };
      render(lines);
      let placed = place(n);
      if (!placed && window.innerWidth <= 700) {
        // Phone only: if the full label cannot fit clear of the controls, drop the
        // "not an angle" line and try again. Never cover a control.
        const compact = linesFor(isCatch ? cues.catch : cues.ascent, t, true);
        if (compact.length && compact.join('|') !== lines.join('|')) {
          render(compact);
          placed = place(n);
        }
      }
      if (!placed) n.hidden = true;
    }
    requestAnimationFrame(tick);
  }
  load();
  requestAnimationFrame(tick);
})();
