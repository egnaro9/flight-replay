// sim_sky_ui.js
// v9 SKY popover (labels, Milky Way, ISS orbit, Look At), LAYERS popover (HUD and 3D scene
// toggles, Clean View with H), on-screen zoom controls, and screen-space sky labels.
// Zero network requests.

const $ = (id) => document.getElementById(id);

export function initSkyUi(globe) {
  const app = $('app');
  const skyBtn = $('btn-sky');
  const layersBtn = $('btn-layers');
  const skyPop = $('sky-pop');
  const layersPop = $('layers-pop');
  const labelsEl = $('sky-labels');
  const zoomCtl = $('zoom-ctl');
  const restore = $('hud-restore');
  if (!globe || !skyBtn || !layersBtn || !skyPop || !layersPop) return null;

  const state = {
    labels: false, milkyWay: true, iss: false, look: 'rocket', clean: false,
    layers: { cards: true, timeline: true, zoom: true, navball: true, callouts: true, trajectory: true, events: true, nightLights: true, plume: true, padTelephoto: true },
  };
  const labelNodes = new Map();

  function isMobileSheet() {
    return typeof window !== 'undefined' && window.matchMedia && window.matchMedia('(max-width: 768px)').matches;
  }
  function place(pop, btn) {
    if (isMobileSheet()) {
      pop.style.top = '';
      pop.style.left = '';
      pop.style.maxHeight = '';
      return;
    }
    const br = btn.getBoundingClientRect();
    const w = pop.offsetWidth || 236;
    pop.style.top = Math.round(br.bottom + 8) + 'px';
    pop.style.left = Math.round(Math.max(8, Math.min(br.right - w, window.innerWidth - w - 8))) + 'px';
  }
  function setPop(pop, btn, open) {
    pop.hidden = !open;
    btn.classList.toggle('on', open);
    btn.setAttribute('aria-expanded', open ? 'true' : 'false');
    if (open) place(pop, btn);
    window.dispatchEvent(new CustomEvent('fr:sheet-change'));
  }
  function closeAll() { setPop(skyPop, skyBtn, false); setPop(layersPop, layersBtn, false); }
  window.addEventListener('fr:close-sheets', closeAll);

  skyBtn.addEventListener('click', () => { const open = skyPop.hidden; closeAll(); setPop(skyPop, skyBtn, open); });
  layersBtn.addEventListener('click', () => { const open = layersPop.hidden; closeAll(); setPop(layersPop, layersBtn, open); });
  document.addEventListener('pointerdown', (e) => {
    if (skyPop.hidden && layersPop.hidden) return;
    const t = e.target;
    if (skyPop.contains(t) || layersPop.contains(t) || skyBtn.contains(t) || layersBtn.contains(t)) return;
    closeAll();
  });
  window.addEventListener('resize', () => { if (!skyPop.hidden) place(skyPop, skyBtn); if (!layersPop.hidden) place(layersPop, layersBtn); });

  // SKY toggles
  const labelsToggle = $('sky-labels-toggle');
  const mwToggle = $('sky-milkyway-toggle');
  const issToggle = $('sky-iss-toggle');
  function syncSkyToggles() {
    labelsToggle.checked = state.labels;
    mwToggle.checked = state.milkyWay;
    issToggle.checked = state.iss;
    globe.setSkyOptions({ labels: state.labels, milkyWay: state.milkyWay, iss: state.iss });
    if (!state.labels) clearLabels();
  }
  labelsToggle.addEventListener('change', () => { state.labels = labelsToggle.checked; syncSkyToggles(); });
  mwToggle.addEventListener('change', () => { state.milkyWay = mwToggle.checked; syncSkyToggles(); });
  issToggle.addEventListener('change', () => { state.iss = issToggle.checked; syncSkyToggles(); });

  function setLook(name) {
    const res = globe.lookAtSkyTarget(name);
    if (res && res.ok) {
      state.look = res.target;
      if (res.target === 'iss') { state.iss = true; syncSkyToggles(); }
    }
    for (const b of skyPop.querySelectorAll('[data-look]')) b.classList.toggle('on', b.getAttribute('data-look') === state.look);
  }
  for (const b of skyPop.querySelectorAll('[data-look]')) {
    b.addEventListener('click', () => setLook(b.getAttribute('data-look')));
  }

  // LAYERS toggles
  function applyHudLayers() {
    const L = state.layers;
    app.classList.toggle('hide-cards', !L.cards);
    app.classList.toggle('hide-timeline', !L.timeline);
    app.classList.toggle('hide-zoom', !L.zoom);
    app.classList.toggle('hide-navball', !L.navball);
    app.classList.toggle('hide-callouts', !L.callouts);
    if (window.__fr && window.__fr.v10Hud) {
      window.__fr.v10Hud.setNavballEnabled(L.navball);
      window.__fr.v10Hud.setCalloutsEnabled(L.callouts);
    }
    if (typeof globe.setPadTelephoto === 'function') globe.setPadTelephoto(L.padTelephoto);
    globe.setSceneLayers({ trajectory: L.trajectory, events: L.events, nightLights: L.nightLights, plume: L.plume });
  }
  for (const inp of layersPop.querySelectorAll('[data-layer]')) {
    inp.addEventListener('change', () => {
      state.layers[inp.getAttribute('data-layer')] = inp.checked;
      applyHudLayers();
      if (window.__fr && typeof window.__fr.updateHudLayout === 'function') window.__fr.updateHudLayout();
    });
  }

  function setClean(on) {
    state.clean = !!on;
    app.classList.toggle('hud-clean', state.clean);
    restore.hidden = !state.clean;
    if (state.clean) closeAll();
  }
  $('layers-clean').addEventListener('click', () => setClean(true));
  restore.addEventListener('click', () => setClean(false));
  window.addEventListener('keydown', (e) => {
    const tag = (e.target && e.target.tagName) || '';
    if (tag === 'INPUT' || tag === 'SELECT' || tag === 'TEXTAREA') return;
    if (e.key === 'h' || e.key === 'H') { setClean(!state.clean); }
    else if (e.key === 'Escape') { closeAll(); }
  });

  // Zoom controls
  $('zoom-in').addEventListener('click', () => globe.setViewZoom(1.25));
  $('zoom-out').addEventListener('click', () => globe.setViewZoom(0.8));
  $('zoom-reset').addEventListener('click', () => { globe.resetView(); setLook('rocket'); });

  // Sky labels
  function clearLabels() {
    for (const n of labelNodes.values()) n.remove();
    labelNodes.clear();
  }
  function overlaps(a, b) {
    return !(a.x + a.w < b.x || b.x + b.w < a.x || a.y + a.h < b.y || b.y + b.h < a.y);
  }
  function updateLabels() {
    if (!state.labels || state.clean) { if (labelNodes.size) clearLabels(); return; }
    const anchors = globe.getSkyLabelAnchors();
    const placed = [];
    const seen = new Set();
    for (const a of anchors) {
      const text = a.text;
      const wEst = text.length * 6.2 + 6, hEst = 13;
      // try right of object, then above, then below
      const cands = [
        { x: a.x + 8, y: a.y - 6 },
        { x: a.x - wEst / 2, y: a.y - 20 },
        { x: a.x - wEst / 2, y: a.y + 9 },
      ];
      let chosen = null;
      for (const c of cands) {
        const box = { x: c.x, y: c.y, w: wEst, h: hEst };
        if (box.x < 2 || box.x + box.w > window.innerWidth - 2) continue;
        if (!placed.some((p) => overlaps(p, box))) { chosen = box; break; }
      }
      if (!chosen) continue;
      placed.push(chosen);
      seen.add(a.id);
      let n = labelNodes.get(a.id);
      if (!n) {
        n = document.createElement('div');
        n.className = 'sky-lbl ' + a.kind;
        labelsEl.appendChild(n);
        labelNodes.set(a.id, n);
      }
      if (n.textContent !== text) n.textContent = text;
      n.style.transform = 'translate(' + chosen.x.toFixed(1) + 'px,' + chosen.y.toFixed(1) + 'px)';
    }
    for (const [id, n] of labelNodes) {
      if (!seen.has(id)) { n.remove(); labelNodes.delete(id); }
    }
  }

  function syncLayerCheckboxes() {
    for (const inp of layersPop.querySelectorAll('[data-layer]')) {
      const k = inp.getAttribute('data-layer');
      if (k in state.layers) inp.checked = !!state.layers[k];
    }
  }
  function getState() {
    return {
      labels: state.labels,
      milkyWay: state.milkyWay,
      iss: state.iss,
      layers: Object.assign({}, state.layers),
    };
  }
  function applyState(patch) {
    if (!patch) return;
    if (typeof patch.labels === 'boolean') state.labels = patch.labels;
    if (typeof patch.milkyWay === 'boolean') state.milkyWay = patch.milkyWay;
    if (typeof patch.iss === 'boolean') state.iss = patch.iss;
    if (patch.layers && typeof patch.layers === 'object') {
      Object.assign(state.layers, patch.layers);
    }
    syncSkyToggles();
    syncLayerCheckboxes();
    applyHudLayers();
    if (window.__fr && typeof window.__fr.updateHudLayout === 'function') {
      window.__fr.updateHudLayout();
    }
  }

  syncSkyToggles();
  syncLayerCheckboxes();
  applyHudLayers();
  setLook('rocket');
  return { update: updateLabels, state, setClean, setLook, getState, applyState };
}
