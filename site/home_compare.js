// HOME COMPARE (apply_home_compare.py): home pitch, start-here picks and in-viewer compare mode.
// Loaded from index.html as a separate module. It does not modify app.js, globe.js or hud.js.
// Compare mode: ?flight=a&compare=b draws flight b on the same globe as flight a, in two distinct colors,
// with a legend and overlaid altitude and speed charts. Chart and overlay lines break at gaps; nothing is interpolated.
import * as THREE from 'three';

const COL_A = '#3ddc97';
const COL_B = '#ff5ad8';
const R_KM = 6371;
const OK_STATUS = new Set(['read', 'report', 'planned']);
const PICKS = [
  { title: 'Starlink 10-37 vs Transporter 14, compared', href: '/?flight=f9-20251029-starlink-10-37&compare=f9-20250623-transporter-14&autoplay=0',
    text: 'Starlink 10-37 leaves Cape Canaveral heading northeast, while the Transporter 14 rideshare leaves Vandenberg heading south.', tag: 'COMPARE', cls: 'cmp' },
  { title: 'Starship Flight 7', href: '/?flight=ss7&cam=globe',
    text: 'A partial replay. The ship overlay stops updating at T+08:26, and the ending card reports the ship lost at T+8:27 and the booster caught.', tag: 'PARTIAL REPLAY' },
  { title: 'Apollo 11 Saturn V', href: '/?flight=apollo11&cam=globe',
    text: 'Built from the NASA flight report, this replay follows the Saturn V east from Kennedy to parking orbit insertion.', tag: 'NASA FLIGHT REPORT' },
  { title: 'STS-1 Space Shuttle Columbia', href: '/?flight=sts-1&cam=globe',
    text: 'NASA\'s planned ascent, not measured flight data, carried on past external tank separation through the planned OMS burns to orbit insertion.', tag: 'PLANNED' },
  { title: 'Falcon 9 Starlink 12-22 booster', href: '/?flight=f9-20250524-starlink-12-22&cam=globe',
    text: 'Follow the first stage after separation as it comes back down. The ending card marks the booster landed.', tag: '' },
  { title: 'New Glenn NG-2', href: '/?flight=bo_newglenn_ng2&cam=globe',
    text: 'The booster flies back and the replay marks its landing on the ship Jacklyn at T+09:03. The ending card marks the booster landed.', tag: '' },
];

const $ = (id) => document.getElementById(id);
const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const params = () => new URLSearchParams(location.search);
const isHome = () => { const p = params(); return !p.has('flight') && !p.has('compare'); };

const HC = {
  index: [], cache: {}, compare: null, group: null, builtFor: '', home: null, panel: null,
  dismissed: false, started: false, userOpenedPicks: false,
};
try { HC.dismissed = localStorage.getItem('fr_pitch_dismissed') === '1'; } catch (_) {}

function labelFor(entry, tel) {
  const m = (tel && tel.meta) || {};
  if (m.partial_replay || m.verification_status === 'partial_replay' || (entry && entry.partial_replay)) return 'PARTIAL REPLAY';
  if ((tel && tel.family === 'shuttle') || m.family === 'shuttle' || m.planned_trajectory) return 'PLANNED';
  if (m.data_source_type === 'nasa_flight_report') return 'NASA FLIGHT REPORT';
  return '';
}

async function getJSON(url) {
  const r = await fetch(url, { cache: 'no-cache' });
  if (!r.ok) throw new Error('HTTP ' + r.status + ' for ' + url);
  return r.json();
}
async function loadIndex() {
  if (!HC.index.length) HC.index = await getJSON('/data/index.json');
  return HC.index;
}
async function loadFlight(name) {
// R7FIX BEGIN nrol-compare-alias ICBpZiAoIUhDLmNhY2hlW25hbWVdKSBIQy5jYWNoZVtuYW1lXSA9IGF3YWl0IGdldEpTT04oJy9kYXRhLycgKyBlbmNvZGVVUklDb21wb25lbnQobmFtZSkgKyAnLmpzb24nKTsK
  if (name === 'nrol') name = 'f9-20261122-nrol-136';
  if (!HC.cache[name]) HC.cache[name] = await getJSON('/data/' + encodeURIComponent(name) + '.json');
// R7FIX END nrol-compare-alias
  return HC.cache[name];
}

// ---------------------------------------------------------------- home pitch and picks
function buildHome() {
  const tb = $('titleblock');
  if (!tb || $('hc-home')) return;
  const box = document.createElement('section');
  box.id = 'hc-home';
  box.setAttribute('aria-label', 'About Flight Replay');
  box.innerHTML =
    '<div class="hc-pitch">' +
      '<button type="button" class="hc-x" id="hc-dismiss" aria-label="Hide this introduction" title="Hide this introduction">&times;</button>' +
      '<div class="hc-hero">See where the rocket actually went.</div>' +
// R7FIX BEGIN home-heading-assumed ICAgICAgJzxkaXYgY2xhc3M9ImhjLXN1YiI+UmVwbGF5cyByZWJ1aWxkIGVhY2ggZmxpZ2h0XCdzIHBhdGggb3ZlciB0aGUgRWFydGggZnJvbSBwdWJsaWMgbGF1bmNoIHRlbGVtZXRyeSBvbiBhIDNEIGdsb2JlLiBDb21wYXJlIGZsaWdodHMgYW5kIGRvd25sb2FkIHRoZSBkYXRhLjwvZGl2PicgKwo=
      '<div class="hc-sub">Replays rebuild each flight\'s path over the Earth from public launch telemetry on a 3D globe (ground track uses an assumed launch heading). Compare flights and download the data.</div>' +
// R7FIX END home-heading-assumed
    '</div>' +
    '<div class="hc-actions">' +
      '<button type="button" class="hc-btn" id="hc-picks-toggle" aria-expanded="true" aria-controls="hc-picks">Start here</button>' +
      '<button type="button" class="hc-btn" id="hc-compare-open" title="Overlay a second flight on this globe">Compare flights</button>' +
    '</div>' +
    '<ul class="hc-picks" id="hc-picks">' +
      PICKS.map((p) => '<li><a class="hc-pick" href="' + esc(p.href) + '"><b>' + esc(p.title) +
        (p.tag ? '<span class="hc-tag ' + (p.cls || '') + '">' + esc(p.tag) + '</span>' : '') +
        '</b><span>' + esc(p.text) + '</span></a></li>').join('') +
    '</ul>';
  tb.appendChild(box);
  HC.home = box;
  $('hc-dismiss').addEventListener('click', () => {
    HC.dismissed = true;
    try { localStorage.setItem('fr_pitch_dismissed', '1'); } catch (_) {}
    updateHome();
  });
  $('hc-picks-toggle').addEventListener('click', () => {
    const ul = $('hc-picks');
    const open = ul.hidden;
    ul.hidden = !open;
    HC.userOpenedPicks = open;
    $('hc-picks-toggle').setAttribute('aria-expanded', open ? 'true' : 'false');
    if (open) box.classList.remove('hc-compact');
  });
  $('hc-compare-open').addEventListener('click', () => openComparePicker());
  const phone = window.innerWidth <= 768;
  $('hc-picks').hidden = phone;
  $('hc-picks-toggle').setAttribute('aria-expanded', phone ? 'false' : 'true');
}

function viewerState() {
  try { return window.__fr && window.__fr.state ? window.__fr.state() : null; } catch (_) { return null; }
}

function updateHome() {
  const box = HC.home;
  if (!box) return;
  if (document.body.classList.contains('fr-intro-active')) return;
  const st = viewerState();
  // Compact only once the flight is well underway, so the pitch stays readable for the first seconds.
  const playing = !!(st && st.t != null && st.t > 20);
  if (playing) HC.started = true;
  const ec = $('endcard');
  const endShown = !!(ec && ec.classList.contains('show'));
  const show = isHome() && !HC.dismissed && !params().has('ui') && !endShown;
  // Keep the compare panel clear of the end card.
  if (HC.panel) HC.panel.classList.toggle('hc-endhidden', endShown);
  box.hidden = !show;
  if (!show) return;
  const compact = HC.started && !HC.userOpenedPicks;
  box.classList.toggle('hc-compact', compact);
}

// ---------------------------------------------------------------- compare mode
function buildPanel() {
  if ($('hc-cmp')) return;
  const p = document.createElement('aside');
  p.id = 'hc-cmp';
  p.hidden = true;
  p.setAttribute('aria-label', 'Compare flights on this globe');
  p.innerHTML =
    '<div class="hc-cmp-head"><span class="hc-cmp-title">Compare on this globe</span>' +
      '<span><button type="button" class="hc-x" id="hc-cmp-min" aria-label="Collapse compare panel" title="Collapse or expand">&#8722;</button>' +
      '<button type="button" class="hc-x" id="hc-cmp-close" aria-label="Close compare" title="Close compare">&times;</button></span></div>' +
    '<div class="hc-row"><label for="hc-cmp-select">Compare with</label><select id="hc-cmp-select"></select></div>' +
    '<div class="hc-legend" id="hc-legend"></div>' +
    '<div class="hc-note" id="hc-note">Lines break where telemetry is missing. Gaps are not interpolated. Globe altitude is exaggerated, as in the normal view.</div>' +
    '<div class="hc-charts">' +
      '<div class="hc-chart"><h4>Altitude (km)</h4><svg id="hc-chart-alt" viewBox="0 0 200 130" role="img" aria-label="Altitude versus mission time for both flights"></svg></div>' +
      '<div class="hc-chart"><h4>Speed (km/h)</h4><svg id="hc-chart-spd" viewBox="0 0 200 130" role="img" aria-label="Speed versus mission time for both flights"></svg></div>' +
    '</div>' +
    '<div class="hc-cmp-foot"><button type="button" class="hc-btn" id="hc-cmp-share" title="Copy a link to this comparison">Copy link</button>' +
      '<a class="hc-btn" id="hc-cmp-page" href="/compare/" title="Open the full side by side compare page">More charts</a></div>';
  document.body.appendChild(p);
  HC.panel = p;
  $('hc-cmp-close').addEventListener('click', () => setCompare(null));
  $('hc-cmp-min').addEventListener('click', () => p.classList.toggle('hc-min'));
  $('hc-cmp-select').addEventListener('change', (e) => { if (e.target.value) setCompare(e.target.value); });
  $('hc-cmp-share').addEventListener('click', async () => {
    try { await navigator.clipboard.writeText(location.href); $('hc-cmp-share').textContent = 'Link copied'; }
    catch (_) { $('hc-cmp-share').textContent = 'Copy from the address bar'; }
    setTimeout(() => { $('hc-cmp-share').textContent = 'Copy link'; }, 2000);
  });
}

function fillSelect(current) {
  const sel = $('hc-cmp-select');
  const a = currentFlight();
  sel.innerHTML = '<option value="">Choose a flight</option>' + HC.index.map((e) =>
    '<option value="' + esc(e.name) + '"' + (e.name === current ? ' selected' : '') + '>' + esc(e.title) + '</option>').join('');
  if (a) { const o = sel.querySelector('option[value="' + CSS.escape(a) + '"]'); if (o) o.disabled = true; }
}

function currentFlight() {
  const st = viewerState();
  return (st && st.flight) || params().get('flight') || (HC.index[0] && HC.index[0].name);
}

async function openComparePicker() {
  await loadIndex();
  buildPanel();
  fillSelect(HC.compare);
  HC.panel.hidden = false;
  HC.panel.classList.remove('hc-min');
  $('hc-cmp-select').focus();
}

function setCompare(name) {
  const u = new URL(location.href);
  if (name) u.searchParams.set('compare', name); else u.searchParams.delete('compare');
  if (name && !u.searchParams.has('flight')) u.searchParams.set('flight', currentFlight());
  try { history.replaceState(null, '', u); } catch (_) {}
  syncCompare();
}

function clearGroup() {
  if (HC.group) {
    HC.group.parent && HC.group.parent.remove(HC.group);
    HC.group.traverse((o) => { if (o.geometry) o.geometry.dispose(); if (o.material) o.material.dispose(); });
    HC.group = null;
  }
}

// Build drawable runs for one vehicle. A sample is used only when lat, lon and altitude are present and the
// altitude status is not a gap. Runs break at missing samples and at time jumps.
function runsFor(v, key) {
  const runs = [];
  let cur = [];
  const n = (v.t || []).length;
  const dts = [];
  for (let i = 1; i < n; i++) dts.push(v.t[i] - v.t[i - 1]);
  dts.sort((a, b) => a - b);
  const med = dts.length ? dts[Math.floor(dts.length / 2)] || 1 : 1;
  const maxDt = Math.max(3, med * 3);
  let prevT = null;
  for (let i = 0; i < n; i++) {
    const st = v.alt_status ? v.alt_status[i] : 'read';
    let ok = v.alt_km && v.alt_km[i] != null && isFinite(v.alt_km[i]) && st !== 'gap' && st !== 'missing' && st !== 'dropped';
    if (key === 'pos') {
      ok = ok && v.lat && v.lon && v.lat[i] != null && v.lon[i] != null && isFinite(v.lat[i]) && isFinite(v.lon[i]);
    }
    if (!ok) { if (cur.length) runs.push(cur); cur = []; prevT = null; continue; }
    if (prevT != null && v.t[i] - prevT > maxDt) { if (cur.length) runs.push(cur); cur = []; }
    cur.push(i);
    prevT = v.t[i];
  }
  if (cur.length) runs.push(cur);
  return runs;
}

function chartRuns(v, key) {
  const runs = [];
  let cur = [];
  const n = (v.t || []).length;
  const status = key === 'alt_km' ? v.alt_status : v.speed_status;
  for (let i = 0; i < n; i++) {
    const val = v[key] ? v[key][i] : null;
    const st = status ? status[i] : 'read';
    const ok = val != null && isFinite(val) && OK_STATUS.has(st);
    if (!ok) { if (cur.length) runs.push(cur); cur = []; continue; }
    cur.push([v.t[i], val]);
  }
  if (cur.length) runs.push(cur);
  return runs;
}

function drawGlobe(fa, fb, exag) {
  const globe = window.__fr && window.__fr.globe;
  if (!globe || !globe.scene) return 0;
  clearGroup();
  const grp = new THREE.Group();
  grp.name = 'hcCompare';
  let count = 0;
  const add = (tel, color) => {
    for (const v of Object.values(tel.vehicles || {})) {
      for (const run of runsFor(v, 'pos')) {
        if (run.length < 2) continue;
        const pts = run.map((i) => {
          const la = v.lat[i] * Math.PI / 180, lo = v.lon[i] * Math.PI / 180;
          const r = 1 + Math.max(0, v.alt_km[i]) * exag / R_KM + 0.0008;
          const c = Math.cos(la);
          return new THREE.Vector3(r * c * Math.cos(lo), r * Math.sin(la), -r * c * Math.sin(lo));
        });
        const mat = new THREE.MeshBasicMaterial({ color: new THREE.Color(color), transparent: true, opacity: 0.98, depthTest: true, depthWrite: false });
        let line;
        try {
          const curve = new THREE.CatmullRomCurve3(pts, false, 'centripetal');
          const geo = new THREE.TubeGeometry(curve, Math.min(600, Math.max(8, pts.length)), 0.0032, 6, false);
          line = new THREE.Mesh(geo, mat);
        } catch (_) {
          line = new THREE.Line(new THREE.BufferGeometry().setFromPoints(pts), new THREE.LineBasicMaterial({ color: new THREE.Color(color) }));
        }
        line.renderOrder = 6;
        line.frustumCulled = false;
        grp.add(line);
        count += pts.length;
      }
    }
  };
  add(fa, COL_A);
  add(fb, COL_B);
  globe.scene.add(grp);
  HC.group = grp;
  return count;
}

function niceMax(x) {
  if (!(x > 0)) return 1;
  const mag = Math.pow(10, Math.floor(Math.log10(x)));
  const n = x / mag;
  const m = n <= 1 ? 1 : n <= 2 ? 2 : n <= 2.5 ? 2.5 : n <= 5 ? 5 : 10;
  return m * mag;
}

function drawChart(svgId, fa, fb, key) {
  const svg = $(svgId);
  if (!svg) return;
  const W = 200, H = 130, L = 30, R = 6, T = 6, B = 18;
  const series = [];
  for (const [tel, col] of [[fa, COL_A], [fb, COL_B]]) {
    for (const v of Object.values(tel.vehicles || {})) series.push({ col, runs: chartRuns(v, key) });
  }
  let tMax = 0, vMax = 0, vMin = 0;
  for (const s of series) for (const run of s.runs) for (const [t, val] of run) { tMax = Math.max(tMax, t); vMax = Math.max(vMax, val); vMin = Math.min(vMin, val); }
  tMax = niceMax(tMax || 1);
  vMax = niceMax(vMax || 1);
  const x = (t) => L + (t / tMax) * (W - L - R);
  const y = (val) => T + (1 - (val - vMin) / (vMax - vMin || 1)) * (H - T - B);
  let out = '';
  const fmt = (n) => Math.abs(n) >= 1000 ? (n / 1000).toLocaleString('en-US', { maximumFractionDigits: 1 }) + 'k' : String(Math.round(n * 10) / 10);
  for (let k = 0; k <= 2; k++) {
    const val = vMin + (vMax - vMin) * k / 2, yy = y(val);
    out += '<line x1="' + L + '" x2="' + (W - R) + '" y1="' + yy.toFixed(1) + '" y2="' + yy.toFixed(1) + '" stroke="rgba(150,185,255,0.16)"/>';
    out += '<text x="' + (L - 3) + '" y="' + (yy + 3).toFixed(1) + '" text-anchor="end" font-size="8" fill="#9fb0cc">' + fmt(val) + '</text>';
  }
  for (let k = 0; k <= 2; k++) {
    const t = tMax * k / 2, xx = x(t);
    const m = Math.floor(t / 60), s = Math.round(t % 60);
    out += '<text x="' + xx.toFixed(1) + '" y="' + (H - 5) + '" text-anchor="' + (k === 0 ? 'start' : k === 2 ? 'end' : 'middle') + '" font-size="8" fill="#9fb0cc">T+' + m + ':' + String(s).padStart(2, '0') + '</text>';
  }
  for (const s of series) for (const run of s.runs) {
    if (run.length === 1) { out += '<circle cx="' + x(run[0][0]).toFixed(1) + '" cy="' + y(run[0][1]).toFixed(1) + '" r="1.4" fill="' + s.col + '"/>'; continue; }
    out += '<polyline fill="none" stroke="' + s.col + '" stroke-width="1.6" stroke-linejoin="round" points="' +
      run.map(([t, val]) => x(t).toFixed(1) + ',' + y(val).toFixed(1)).join(' ') + '"/>';
  }
  svg.innerHTML = out;
}

let syncToken = 0;
async function syncCompare() {
  const token = ++syncToken;
  await loadIndex();
  buildPanel();
  const want = params().get('compare');
  const a = currentFlight();
  if (!want) {
    HC.compare = null;
    clearGroup();
    if (HC.panel && !HC.pickerOpen) HC.panel.hidden = true;
    HC.builtFor = '';
    updateHome();
    return;
  }
  const entryB = HC.index.find((e) => e.name === want);
  HC.panel.hidden = false;
  if (window.innerWidth <= 768 && !HC.phoneInit) { HC.phoneInit = true; HC.panel.classList.add('hc-min'); }
  fillSelect(entryB ? want : '');
  if (!entryB || want === a) {
    $('hc-legend').innerHTML = '<div class="hc-note">' + (entryB ? 'Choose a different flight to compare.' : 'Flight "' + esc(want) + '" was not found. Choose a flight to compare.') + '</div>';
    clearGroup();
    HC.compare = null;
    return;
  }
  HC.compare = want;
  const entryA = HC.index.find((e) => e.name === a) || {};
  let fa, fb;
  try { [fa, fb] = await Promise.all([loadFlight(a), loadFlight(entryB.file ? entryB.file.replace(/\.json$/, '') : want)]); }
  catch (e) { $('hc-legend').innerHTML = '<div class="hc-note">Could not load flight data.</div>'; return; }
  if (token !== syncToken) return;
  const tag = (entry, tel, color, letter) => {
    const lab = labelFor(entry, tel);
    return '<div class="hc-leg" style="color:' + color + '"><i></i><b>' + letter + ': ' + esc((tel.meta && tel.meta.title) || entry.title || entry.name) + '</b>' +
      (lab ? '<span class="hc-tag">' + lab + '</span>' : '') + '</div>';
  };
  $('hc-legend').innerHTML = tag(entryA, fa, COL_A, 'A') + tag(entryB, fb, COL_B, 'B');
  const link = $('hc-cmp-page');
  if (link) link.href = '/compare/?a=' + encodeURIComponent(a) + '&b=' + encodeURIComponent(want);
  drawChart('hc-chart-alt', fa, fb, 'alt_km');
  drawChart('hc-chart-spd', fa, fb, 'speed_kmh');
  const globe = window.__fr && window.__fr.globe;
  const exag = globe && globe.exag ? globe.exag : 6;
  const n = drawGlobe(fa, fb, exag);
  HC.builtFor = [a, want, exag].join('|');
  HC.lastDrawn = n;
  HC.pair = [fa, fb];
  updateHome();
}

// On a phone the whole-Earth compare view puts both paths up under the header buttons.
// Shift the view down so both paths sit in the open part of the globe. Desktop is unchanged.
function frameComparePhone() {
  const g = window.__fr && window.__fr.globe;
  if (!g || !g.setViewShift) return;
  const phone = window.innerWidth <= 768;
  if (phone && HC.compare && !params().has('cam')) {
    const want = -Math.round(window.innerHeight * 0.17);
    if (!HC.shifted || Math.round(g.shiftTarget.y) !== want) g.setViewShift(0, want);
    HC.shifted = true;
  } else if (HC.shifted) {
    g.setViewShift(0, window.innerHeight * 0.06);
    HC.shifted = false;
  }
}

function maintain() {
  frameComparePhone();
  // Re-add the overlay if the globe dropped it, and follow exaggeration changes.
  if (HC.compare && HC.pair) {
    const globe = window.__fr && window.__fr.globe;
    const a = currentFlight();
    const exag = globe && globe.exag ? globe.exag : 6;
    const key = [a, HC.compare, exag].join('|');
    if (key !== HC.builtFor) { syncCompare(); }
    else if (HC.group && globe && globe.scene && HC.group.parent !== globe.scene) globe.scene.add(HC.group);
    else if (!HC.group) { drawGlobe(HC.pair[0], HC.pair[1], exag); }
  }
  updateHome();
}

async function boot() {
  buildHome();
  buildPanel();
  const t0 = Date.now();
  while (!(window.__fr && window.__fr.state && window.__fr.state().ready) && Date.now() - t0 < 120000) {
    await new Promise((r) => setTimeout(r, 200));
  }
  await loadIndex().catch(() => {});
  // Compare links open in the globe view unless the link names a camera.
  if (params().get('compare') && !params().has('cam') && window.__fr && window.__fr.setCam) {
    // FREE view framed on the whole Earth shows both launch sites and both paths.
    try {
      window.__fr.setCam('free');
      const g = window.__fr.globe;
      if (g && g.frameWholeEarth) setTimeout(() => { try { g.frameWholeEarth(); frameComparePhone(); } catch (_) {} }, 400);
    } catch (_) {}
  }
  await syncCompare();
  const sel = $('flight-select');
  if (sel) sel.addEventListener('change', () => setTimeout(syncCompare, 300));
  window.addEventListener('popstate', syncCompare);
  setInterval(maintain, 700);
}

window.__hc = {
  state: () => ({ compare: HC.compare, drawn: HC.lastDrawn || 0, home: HC.home ? { hidden: HC.home.hidden, compact: HC.home.classList.contains('hc-compact') } : null,
    picks: PICKS.map((p) => ({ title: p.title, text: p.text, href: p.href })) }),
  chartRuns,
};

if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', boot); else boot();
