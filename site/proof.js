// flightreplay viewer - Source Proof panel (BH-64) and Split-Screen Webcast Mode (BH-67): HUD proof strip and synced webcast video.
// Static assets only: verify/index.json, verify/<flight>.json and verify/<flight>/*.webp. The YouTube player is the
// official IFrame embed and is only requested when the SYNCED WEBCAST tab is opened. A local video file never leaves
// the browser (URL.createObjectURL, no upload).
import { fmtClock, isNum } from './hud.js?v=20270102a';
import { registerPanel, baseRect, isDesktop } from './panels.js?v=20270102a';
import { createFeedback } from './feedback.js?v=20270102a';
import { initCenterRocket } from './proof_center.js?v=20270102a';

const DISCLAIMER = 'Flight Replay reads public webcast telemetry overlays via OCR only. Cropped overlay stills are shown strictly for independent verification, research, and educational reference. ' +
  'This is not official provider data, and Flight Replay is not affiliated with or endorsed by SpaceX, Rocket Lab, Blue Origin, ULA, or NASA.';
const CAMS = ['pad', 'chase', 'onboard', 'globe'];
const STATUS_TEXT = {
  match: 'MATCH', near_match: 'NEAR MATCH', discrepancy: 'DIFFERENCE', partial: 'PARTIAL', json_gap: 'JSON GAP', not_compared: 'NOT COMPARED',
};
const YT_RATES = [0.25, 0.5, 1, 1.25, 1.5, 1.75, 2];

const el = (tag, cls, text) => {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text != null) e.textContent = text;
  return e;
};

function fmtNum(v, unit) {
  if (v == null || !isFinite(v)) return '--';
  const s = Math.abs(v) >= 100 ? Math.round(v).toLocaleString('en-US') : String(Math.round(v * 100) / 100);
  return s + ' ' + unit;
}

let ytApiPromise = null;
function loadYtApi() {
  if (window.YT && window.YT.Player) return Promise.resolve(window.YT);
  if (ytApiPromise) return ytApiPromise;
  ytApiPromise = new Promise((resolve, reject) => {
    const prev = window.onYouTubeIframeAPIReady;
    window.onYouTubeIframeAPIReady = () => { if (typeof prev === 'function') prev(); resolve(window.YT); };
    const s = document.createElement('script');
    s.src = 'https://www.youtube.com/iframe_api';
    s.async = true;
    s.onerror = () => { ytApiPromise = null; reject(new Error('YouTube player script could not be loaded')); };
    document.head.appendChild(s);
    setTimeout(() => { if (!(window.YT && window.YT.Player)) { ytApiPromise = null; reject(new Error('YouTube player script timed out')); } }, 20000);
  });
  return ytApiPromise;
}

export function initProof(api) {
  // api: { app, getFlight(), getT(), isPlaying(), getSpeed(), seek(t), toggle(), closeOthers(), syncSheets(), headerBottom(), isMobile(), onOpen(), getFlightList() }
  const app = api.app;
  const topbar = document.getElementById('topbar');
  const S = { manifests: new Map(), index: new Set(), open: false, tab: 'hud', flightId: null, man: null, loading: false, split: false, swap: false, layout: 'stacked', videoFit: 'fill', splitWPct: 50, splitHPct: 50, cues: [], cueIdx: -1 };
  try {
    S.swap = sessionStorage.getItem('fr_split_swap') === '1';
    const sl = localStorage.getItem('fr_split_layout');
    if (sl === 'side' || sl === 'stacked') S.layout = sl;
    const sf = localStorage.getItem('fr_split_fit_v2');   // v2: FILL is the default; older fr_split_fit choices are not carried over
    if (sf === 'fill' || sf === 'fit') S.videoFit = sf;
    const sw = parseFloat(sessionStorage.getItem('fr_split_w') || '');
    if (isFinite(sw) && sw >= 30 && sw <= 70) S.splitWPct = sw;
    const sh = parseFloat(sessionStorage.getItem('fr_split_h') || '');
    if (isFinite(sh) && sh >= 30 && sh <= 70) S.splitHPct = sh;
  } catch (e) { /* ignore */ }
  const isDesktopWidth = () => (window.innerWidth || 1280) > 768;
  const isStacked = () => S.split && !panel.hidden && isDesktopWidth() && S.layout === 'stacked';
  const V = { autoCam: false, mode: null, ready: false, sync: true, fine: 0, t0: 0, muted: true, player: null, vid: null, lastSeekAt: 0, lastSeekTo: -1e9, objUrl: null, err: null, rateNote: '' };

  // ----- toolbar button
  const btn = el('button', 'btn');
  btn.id = 'btn-proof'; btn.type = 'button'; btn.textContent = 'PROOF';
  btn.title = 'Source Proof: webcast HUD stills next to our extracted telemetry, plus a synced webcast video';
  btn.setAttribute('aria-expanded', 'false');
  btn.dataset.tier = '2';
  const chartsBtn = document.getElementById('btn-charts');
  if (topbar) { if (chartsBtn && chartsBtn.nextSibling) topbar.insertBefore(btn, chartsBtn.nextSibling); else topbar.appendChild(btn); }
  const moreGrid = document.getElementById('more-grid');
  if (moreGrid) {
    const mb = el('button', 'btn', 'SOURCE PROOF');
    mb.type = 'button'; mb.dataset.proxy = 'btn-proof';
    const ref = moreGrid.querySelector('[data-proxy="btn-share"]');
    moreGrid.insertBefore(mb, ref || moreGrid.firstChild);
  }

  // ----- panel
  const panel = el('div', 'proof-panel');
  panel.id = 'proof-panel'; panel.hidden = true;
  panel.setAttribute('role', 'dialog'); panel.setAttribute('aria-label', 'Source Proof');
  const head = el('div', 'proof-head');
  const title = el('span', 'proof-title', 'SOURCE PROOF');
  const sub = el('span', 'proof-sub', '');
  const closeBtn = el('button', 'ev-close proof-close', '\u00d7');
  closeBtn.type = 'button'; closeBtn.setAttribute('aria-label', 'Close Source Proof');
  const hbtn = (text, id, tip) => { const b = el('button', 'btn proof-hbtn', text); b.type = 'button'; b.id = id; b.title = tip; return b; };
  const exitBtn = hbtn('EXIT SPLIT', 'proof-exit-split', 'Leave Split-Screen Webcast Mode (Esc)');
  const acts = el('div', 'proof-hactions');
  const autoBtn = hbtn('AUTO CAM', 'proof-autocam', 'Switch the replay camera to follow the webcast shot cuts. Clicking a camera button turns this off.');
  autoBtn.setAttribute('aria-pressed', 'false'); autoBtn.hidden = true;
  const layoutBtn = hbtn('SIDE-BY-SIDE', 'proof-layout', 'Switch between Top / Bottom and Side-by-Side split layout');
  const fitBtn = hbtn('FILL', 'proof-fit', 'Toggle uncropped 16:9 FIT vs edge-to-edge FILL');
  fitBtn.setAttribute('aria-pressed', 'false');
  const swapBtn = hbtn('SWAP SIDES', 'proof-swap', 'Flip the webcast and the 3D replay');
  const floatBtn = hbtn('FLOAT', 'proof-float', 'Show the webcast in a floating window instead of a split screen');
  const audioBtn = hbtn('VIDEO MUTED', 'proof-webcast-audio', 'Turn the webcast video sound on or off (muted by default). The 3D replay AUDIO button below only controls the synthesized engine rumble.');
  audioBtn.setAttribute('aria-pressed', 'false'); audioBtn.hidden = true;
  const reportBtn = hbtn('REPORT ACCURACY', 'proof-report', 'Tell us how close this replay looks to the webcast at this exact moment (no login)');
  reportBtn.setAttribute('aria-expanded', 'false');
  acts.append(autoBtn, layoutBtn, fitBtn, swapBtn, floatBtn, audioBtn, reportBtn);
  // BH-151: optional Center rocket display crop, only for flights with a precomputed track
  const centerRocket = initCenterRocket({ panel, acts, before: reportBtn, getStage: () => vUI.stage, getVideoTime: () => adTime() });
  const autoCap = el('div', 'proof-autocap'); autoCap.hidden = true; autoCap.id = 'proof-autocap';
  autoCap.setAttribute('role', 'status'); autoCap.setAttribute('aria-live', 'polite');
  head.append(title, sub, exitBtn, closeBtn, acts, autoCap);
  const body = el('div', 'proof-body');
  const badges = el('div', 'proof-badges');
  const disc = el('p', 'proof-disclaimer', DISCLAIMER);
  const tabs = el('div', 'proof-tabs');
  const tabHud = el('button', 'btn proof-tab on', 'HUD PROOF STRIP'); tabHud.type = 'button'; tabHud.dataset.tab = 'hud';
  const tabVid = el('button', 'btn proof-tab', 'SYNCED WEBCAST'); tabVid.type = 'button'; tabVid.dataset.tab = 'video';
  tabs.append(tabHud, tabVid);
  const paneHud = el('div', 'proof-pane proof-pane-hud');
  const paneVid = el('div', 'proof-pane proof-pane-video'); paneVid.hidden = true;
  const detailsDrawer = el('details', 'proof-details-drawer');
  detailsDrawer.id = 'proof-details';
  const detailsSum = el('summary', 'btn proof-details-btn', 'DETAILS');
  const detailsMeta = el('div', 'proof-details-meta');
  detailsMeta.append(badges, disc);
  const detailsVidSlot = el('div', 'proof-details-vid');
  detailsDrawer.append(detailsSum, detailsMeta, detailsVidSlot);

  const fbForm = createFeedback({
    getContext: () => { const F = api.getFlight(); return { flight_id: F ? F.name : (S.flightId || ''), mission_t: api.getT(), cam_mode: api.getCamMode(), sync_offset: V.fine }; },
    onToggle: (on) => {
      reportBtn.classList.toggle('on', on); reportBtn.setAttribute('aria-expanded', on ? 'true' : 'false');
      panel.classList.toggle('proof-fb-open', !!on);
      if (on) requestAnimationFrame(() => { syncStageMedia(); try { fbForm.root.scrollIntoView({ block: 'start', behavior: 'smooth' }); } catch (e) { /* ignore */ } });
      else requestAnimationFrame(() => syncStageMedia());
    },
  });
  detailsDrawer.addEventListener('toggle', () => {
    panel.classList.toggle('proof-details-open', detailsDrawer.open);
    requestAnimationFrame(() => syncStageMedia());
  });
  body.append(tabs, fbForm.root, paneHud, paneVid, detailsDrawer);
  panel.append(head, body);
  // FILL overlay controls (BH-75): in split FILL the top bar and bottom strips float over the video and stay hidden until asked for
  const ctlPill = el('button', 'proof-ctl-pill', 'CONTROLS');
  ctlPill.type = 'button'; ctlPill.id = 'proof-controls-pill';
  ctlPill.title = 'Show or hide the split-screen controls over the video';
  ctlPill.setAttribute('aria-expanded', 'false');
  const ctlEdge = el('div', 'proof-ctl-edge');
  ctlEdge.id = 'proof-controls-edge'; ctlEdge.setAttribute('aria-hidden', 'true');
  // BH-87: matching bottom hover strip, so hovering the bottom edge of the video pane also reveals the overlay controls
  const ctlEdgeBottom = el('div', 'proof-ctl-edge proof-ctl-edge-bottom');
  ctlEdgeBottom.id = 'proof-controls-edge-bottom'; ctlEdgeBottom.setAttribute('aria-hidden', 'true');
  // BH-87: transparent hover catcher over the whole video pane. A cross-origin YouTube iframe swallows parent mousemove,
  // so while the overlay bars are hidden the catcher takes pointer moves and reveals them; once open it lets clicks through.
  const ctlCatch = el('div', 'proof-ctl-catch');
  ctlCatch.id = 'proof-controls-catch'; ctlCatch.setAttribute('aria-hidden', 'true');
  // BH-109: while the overlay bars are hidden, a second pill beside CONTROLS keeps the webcast sound one tap away
  const audioPill = el('button', 'proof-ctl-pill proof-audio-pill', 'VIDEO MUTED');
  audioPill.type = 'button'; audioPill.id = 'proof-webcast-audio-pill'; audioPill.hidden = true;
  audioPill.title = 'Turn the webcast video sound on or off (muted by default)';
  audioPill.setAttribute('aria-pressed', 'false');
  panel.append(ctlCatch, ctlEdge, ctlEdgeBottom, ctlPill, audioPill);
  let ctlHideTimer = 0;
  const overlayActive = () => panel.classList.contains('proof-video-fill');
  const setCtlOpen = (open) => {
    clearTimeout(ctlHideTimer);
    panel.classList.toggle('controls-open', !!open && overlayActive());
    ctlPill.setAttribute('aria-expanded', panel.classList.contains('controls-open') ? 'true' : 'false');
  };
  // BH-96: only text entry controls hold the overlay open. A focused checkbox, radio, button or range (Muted, Sync, fine tune)
  // must not pin it, and :hover is only trusted on a real mouse: touch browsers leave :hover stuck on the last tapped element.
  const coarsePointer = () => !(window.matchMedia && window.matchMedia('(hover: hover) and (pointer: fine)').matches);
  const isTextEntry = (n) => {
    if (!n || !n.matches) return false;
    if (n.matches('select, textarea')) return true;
    if (!n.matches('input')) return false;
    const ty = String(n.type || 'text').toLowerCase();
    return !['checkbox', 'radio', 'button', 'range', 'submit', 'reset', 'file', 'color', 'image'].includes(ty);
  };
  const ctlPinned = () => detailsDrawer.open || panel.classList.contains('proof-fb-open')
    || !!(panel.contains(document.activeElement) && document.activeElement !== ctlPill && isTextEntry(document.activeElement))
    || (!coarsePointer() && !!panel.querySelector('.proof-head:hover, .proof-controls-bar:hover, .proof-details-drawer:hover, .proof-tabs:hover, .fb-form:hover'));
  const scheduleCtlHide = () => {
    clearTimeout(ctlHideTimer);
    // BH-87: 2.5 s idle delay (was 450 ms). While the bars are open the catcher lets pointer events reach the YouTube iframe,
    // which does not report mouse movement to this page, so a longer delay keeps the bars up while the pointer is over the video.
    ctlHideTimer = setTimeout(() => { if (panel.hidden) { setCtlOpen(false); return; } if (ctlPinned()) scheduleCtlHide(); else setCtlOpen(false); }, 2500);
  };
  ctlPill.addEventListener('click', (e) => { e.stopPropagation(); setCtlOpen(!panel.classList.contains('controls-open')); });
  ctlEdge.addEventListener('mouseenter', () => { if (overlayActive()) setCtlOpen(true); });
  ctlEdge.addEventListener('click', () => { if (overlayActive()) setCtlOpen(true); });
  ctlEdgeBottom.addEventListener('mouseenter', () => { if (overlayActive()) setCtlOpen(true); });
  ctlEdgeBottom.addEventListener('click', () => { if (overlayActive()) setCtlOpen(true); });
  const revealCtl = () => {
    if (!overlayActive()) return;
    if (!panel.classList.contains('controls-open')) setCtlOpen(true);
    scheduleCtlHide();   // auto-hide when idle
  };
  for (const ev of ['pointermove', 'mousemove', 'pointerdown', 'pointerenter', 'mouseenter']) ctlCatch.addEventListener(ev, revealCtl);
  for (const edge of [ctlEdge, ctlEdgeBottom]) edge.addEventListener('mousemove', revealCtl);
  panel.addEventListener('mousemove', (e) => {
    if (!overlayActive() || !panel.classList.contains('controls-open')) return;
    if (e.target === ctlCatch) return;
    scheduleCtlHide();
  });
  for (const ev of ['mouseleave']) {
    panel.addEventListener(ev, () => { if (overlayActive() && panel.classList.contains('controls-open')) scheduleCtlHide(); });
  }
  panel.addEventListener('mouseover', (e) => {
    if (!overlayActive() || !panel.classList.contains('controls-open')) return;
    const t = e.target;
    if (t && t.closest && t.closest('.proof-head, .proof-controls-bar, .proof-details-drawer, .proof-tabs, .fb-form, .proof-ctl-pill, .proof-ctl-edge')) clearTimeout(ctlHideTimer);
    else if (!ctlHideTimer || true) scheduleCtlHide();
  });
  panel.addEventListener('focusout', () => { if (overlayActive() && panel.classList.contains('controls-open')) scheduleCtlHide(); });
  window.addEventListener('keydown', (e) => {
    if (e.key === 'Escape' && overlayActive() && panel.classList.contains('controls-open') && !detailsDrawer.open) {
      setCtlOpen(false); e.stopPropagation(); e.preventDefault();
    }
  }, true);
  // BH-96: after a tap on a toggle or button inside the overlay on a touch screen, drop focus and start the auto hide timer
  const ctlAfterTap = (node) => {
    if (!overlayActive() || !panel.classList.contains('controls-open')) return;
    if (coarsePointer() && node && node.blur) { try { node.blur(); } catch (e) { /* ignore */ } }
    scheduleCtlHide();
  };
  panel.addEventListener('click', (e) => {
    const t = e.target;
    if (!t || !t.closest || t === ctlPill || t.closest('.proof-ctl-pill')) return;
    const b = t.closest('.proof-controls-bar button, .proof-head button, .proof-controls-bar input[type="checkbox"], .proof-controls-bar label');
    if (b) ctlAfterTap(b.matches('input, button') ? b : b.querySelector('input') || b);
  });
  // BH-96: on touch, a tap anywhere outside the overlay bars (the 3D half, the page, or the video iframe taking focus) dismisses it at once
  const ctlOutside = (target) => {
    if (!coarsePointer() || !overlayActive() || !panel.classList.contains('controls-open') || detailsDrawer.open || panel.classList.contains('proof-fb-open')) return;
    if (target && target.closest && target.closest('.proof-head, .proof-controls-bar, .proof-details-drawer, .proof-tabs, .fb-form, .proof-ctl-pill')) return;
    setCtlOpen(false);
  };
  document.addEventListener('pointerdown', (e) => ctlOutside(e.target), true);
  window.addEventListener('blur', () => {
    const a = document.activeElement;
    if (a && a.tagName === 'IFRAME' && panel.contains(a)) {
      ctlOutside(a);
      // BH-103: a focused cross-origin player swallows Esc, so Esc could not leave Proof Mode after a click on the video.
      // Hand keyboard focus back to the page (the click on the video itself still goes through) so Esc always exits.
      if (S.split && !panel.hidden) setTimeout(() => { try { if (document.activeElement === a) a.blur(); } catch (e) { /* ignore */ } }, 0);
    }
  });
  const measureOverlay = () => {
    if (!overlayActive()) return;
    const dh = detailsDrawer.offsetHeight || 0;
    panel.style.setProperty('--proof-details-h', dh + 'px');
    panel.style.setProperty('--proof-head-h', (head.offsetHeight || 0) + 'px');
  };
  if (typeof ResizeObserver !== 'undefined') {
    const ovRo = new ResizeObserver(() => measureOverlay());
    ovRo.observe(detailsDrawer); ovRo.observe(head);
  }

  document.body.appendChild(panel);   // under body so the split layout (which re-roots #app) never moves or reloads the player

  // Unified Proof Mode loading/sync overlay covering both webcast pane and 3D replay
  const syncOv = el('div', 'proof-sync-overlay');
  syncOv.id = 'proof-sync-overlay';
  syncOv.setAttribute('role', 'status');
  syncOv.setAttribute('aria-live', 'polite');
  const psoSpin = el('div', 'pso-spinner');
  const psoTitle = el('div', 'pso-title', 'Syncing webcast and 3D replay...');
  const psoSub = el('div', 'pso-sub', 'Locking webcast stream and telemetry timeline to the master clock');
  const psoBtn = el('button', 'pso-btn', 'Tap to start');
  psoBtn.type = 'button';
  psoBtn.hidden = true;
  syncOv.append(psoSpin, psoTitle, psoSub, psoBtn);
  document.body.appendChild(syncOv);

  const OVL = { visible: false, shownAt: 0, fallbackTimer: null, tapTimer: null, bufSince: 0, initialDone: false, hadPlayback: false };
  function hideSyncOverlay() {
    if (OVL.fallbackTimer) { clearTimeout(OVL.fallbackTimer); OVL.fallbackTimer = null; }
    if (OVL.tapTimer) { clearTimeout(OVL.tapTimer); OVL.tapTimer = null; }
    OVL.visible = false;
    OVL.bufSince = 0;
    syncOv.classList.remove('show');
    psoBtn.hidden = true;
  }
  function showSyncOverlay(titleText, subText, timeoutMs) {
    if (!S.split || panel.hidden) return;
    psoTitle.textContent = titleText || 'Syncing webcast and 3D replay...';
    psoSub.textContent = subText || 'Locking webcast stream and telemetry timeline to the master clock';
    if (!OVL.visible) {
      OVL.visible = true;
      OVL.shownAt = performance.now();
      psoBtn.hidden = true;
      syncOv.classList.add('show');
    }
    if (OVL.tapTimer) clearTimeout(OVL.tapTimer);
    OVL.tapTimer = setTimeout(() => {
      if (OVL.visible) psoBtn.hidden = false;
    }, 2000);
    if (OVL.fallbackTimer) clearTimeout(OVL.fallbackTimer);
    OVL.fallbackTimer = setTimeout(() => {
      OVL.initialDone = true;
      hideSyncOverlay();
    }, timeoutMs || 4500);
  }
  psoBtn.addEventListener('click', (e) => {
    e.stopPropagation();
    try { adPlay(); } catch (_) {}
    try { if (api.play && !api.isPlaying()) api.play(); } catch (_) {}
    OVL.initialDone = true;
    hideSyncOverlay();
  });
  syncOv.addEventListener('click', () => {
    if (!psoBtn.hidden) {
      try { adPlay(); } catch (_) {}
      try { if (api.play && !api.isPlaying()) api.play(); } catch (_) {}
      OVL.initialDone = true;
      hideSyncOverlay();
    }
  });

  // Draggable vertical center divider for Split-Screen Webcast Mode (clamped 30%-70%, double-click resets to 50%)
  const divider = el('div', 'split-divider');
  divider.id = 'split-divider';
  divider.hidden = true;
  divider.setAttribute('role', 'separator');
  divider.setAttribute('aria-orientation', 'vertical');
  divider.setAttribute('aria-label', 'Resize split screen');
  divider.title = 'Drag to resize split (double-click to reset 50/50)';
  document.body.appendChild(divider);

  function setSplitWPct(pct, save) {
    const p = Math.max(30, Math.min(70, Math.round(pct * 10) / 10));
    S.splitWPct = p;
    document.body.style.setProperty('--split-w', p + '%');
    if (save) { try { sessionStorage.setItem('fr_split_w', String(p)); } catch (e) { /* ignore */ } }
  }
  function setSplitHPct(pct, save) {
    const p = Math.max(30, Math.min(70, Math.round(pct * 10) / 10));
    S.splitHPct = p;
    document.body.style.setProperty('--split-h', p + '%');
    if (save) { try { sessionStorage.setItem('fr_split_h', String(p)); } catch (e) { /* ignore */ } }
  }
  let divDrag = null;
  let divRaf = 0;
  divider.addEventListener('pointerdown', (e) => {
    if (!S.split || panel.hidden) return;
    if (e.button != null && e.button !== 0) return;
    e.preventDefault();
    divDrag = { id: e.pointerId, stacked: isStacked() };
    document.body.classList.add('split-dragging');
    try { divider.setPointerCapture(e.pointerId); } catch (_) {}
  });
  divider.addEventListener('pointermove', (e) => {
    if (!divDrag || divDrag.id !== e.pointerId) return;
    if (divDrag.stacked) {
      const vh = Math.max(320, window.innerHeight || 800);
      const raw = S.swap ? ((vh - e.clientY) / vh) * 100 : (e.clientY / vh) * 100;
      setSplitHPct(raw, false);
    } else {
      const vw = Math.max(320, window.innerWidth || 1280);
      const raw = S.swap ? ((vw - e.clientX) / vw) * 100 : (e.clientX / vw) * 100;
      setSplitWPct(raw, false);
    }
    if (!divRaf) {
      divRaf = requestAnimationFrame(() => { divRaf = 0; updateTightHeight(); syncStageMedia(); fireLayout(); });
    }
  });
  const endDivDrag = (e) => {
    if (!divDrag || divDrag.id !== e.pointerId) return;
    const wasStacked = divDrag.stacked;
    divDrag = null;
    document.body.classList.remove('split-dragging');
    try { divider.releasePointerCapture(e.pointerId); } catch (_) {}
    if (wasStacked) setSplitHPct(S.splitHPct, true);
    else setSplitWPct(S.splitWPct, true);
    updateTightHeight();
    syncStageMedia();
    fireLayout();
  };
  divider.addEventListener('pointerup', endDivDrag);
  divider.addEventListener('pointercancel', endDivDrag);
  divider.addEventListener('dblclick', (e) => {
    e.preventDefault();
    if (isStacked()) setSplitHPct(50, true);
    else setSplitWPct(50, true);
    updateTightHeight();
    syncStageMedia();
    fireLayout();
  });
  const reg = registerPanel({ name: 'SOURCE PROOF', el: panel, head, before: closeBtn });

  // ----- layout (desktop dock: right side under the toolbar, left of the charts panel when it is open)
  function position() {
    if (panel.hidden) return;
    if (S.split) { panel.style.top = ''; panel.style.left = ''; panel.style.right = ''; panel.style.width = ''; panel.style.maxHeight = ''; return; }
    if (api.isMobile()) { panel.style.top = ''; panel.style.left = ''; panel.style.right = ''; panel.style.width = ''; panel.style.maxHeight = ''; return; }
    const top = api.headerBottom();
    const vw = window.innerWidth, vh = window.innerHeight;
    const pad = 12;
    let rightEdge = vw - pad;
    let leftLimit = pad;
    const charts = document.getElementById('charts');
    if (charts && app.classList.contains('charts-open')) {
      const cr = baseRect(charts);
      if (cr.width > 40) rightEdge = Math.min(rightEdge, cr.left - 12);
    }
    const nav = document.getElementById('v10-navball');
    if (nav && nav.offsetParent !== null && getComputedStyle(nav).visibility !== 'hidden') {
      leftLimit = Math.max(leftLimit, Math.ceil(baseRect(nav).right) + 12);
    }
    const evp = document.querySelector('.ev-panel');
    if (evp && !evp.hidden && evp.classList.contains('ev-docked')) leftLimit = Math.max(leftLimit, Math.ceil(baseRect(evp).right) + 12);
    const deck = document.getElementById('deck');
    const dr = deck && deck.offsetParent !== null ? deck.getBoundingClientRect() : null;
    const tl = document.getElementById('timeline');
    let bottomLimit = vh - (tl ? Math.max(84, vh - tl.getBoundingClientRect().top) + 8 : 96);
    if (dr && dr.height > 0) bottomLimit = Math.min(bottomLimit, Math.floor(dr.top) - 8);
    // keep clear of the zoom controls when the charts are closed (they stay at the right edge, above the gauges)
    const zc = document.getElementById('zoom-ctl');
    if (zc && !app.classList.contains('charts-open') && getComputedStyle(zc).display !== 'none') {
      const zr = zc.getBoundingClientRect();
      if (zr.width > 0 && zr.top < bottomLimit - 20 && zr.bottom > top) rightEdge = Math.min(rightEdge, Math.floor(zr.left) - 10);
    }
    let w = Math.min(460, rightEdge - leftLimit);
    if (w < 340) { w = Math.min(420, vw - 2 * pad); rightEdge = vw - pad; }
    panel.style.width = w + 'px';
    panel.style.left = 'auto';
    panel.style.right = (vw - rightEdge) + 'px';
    panel.style.top = top + 'px';
    panel.style.maxHeight = Math.max(220, bottomLimit - top) + 'px';
  }

  // ----- data
  async function fetchJson(u) {
    const r = await fetch(u, { cache: 'no-cache' });
    if (!r.ok) throw new Error(u + ': HTTP ' + r.status);
    return r.json();
  }
  async function loadIndex() {
    try {
      const idx = await fetchJson('verify/index.json');
      S.index = new Set((idx.flights || []).map((f) => f.flight_id));
      S.indexDoc = idx;
    } catch (e) { S.index = new Set(); }
    refreshButton();
  }
  async function getManifest(id) {
    if (!id || !S.index.has(id)) return null;
    if (S.manifests.has(id)) return S.manifests.get(id);
    try { const m = await fetchJson('verify/' + encodeURIComponent(id) + '.json'); S.manifests.set(id, m); return m; } catch (e) { return null; }
  }
  function loadCues() {
    const c = S.man && Array.isArray(S.man.camera_cues) ? S.man.camera_cues : [];
    S.cues = c.filter((x) => x && isFinite(x.t) && CAMS.indexOf(x.cam) >= 0).sort((a, b) => a.t - b.t);
    S.cueIdx = -2;
    autoBtn.hidden = !(S.split && S.cues.length);
    if (S.split && S.cues.length) V.autoCam = true; else if (!S.cues.length) V.autoCam = false;
    paintAuto();
  }
  function paintAuto() {
    autoBtn.classList.toggle('on', !!V.autoCam);
    if (!V.autoCam && api.setShot) api.setShot(null);   // BH-84: per-cue shots belong to AUTO CAM only
    autoBtn.setAttribute('aria-pressed', V.autoCam ? 'true' : 'false');
    if (!V.autoCam) autoCap.hidden = true;
  }
  // live reason caption: which camera AUTO CAM chose and why (the cue note), so an intentional GLOBE during a dual-stage webcast is not read as a mismatch
  function paintCap(cue) {
    if (!cue) { if (!autoCap.hidden) autoCap.hidden = true; return; }
    const t = 'AUTO CAM: ' + String(cue.cam).toUpperCase() + (cue.note ? ' (' + cue.note + ')' : '');
    if (autoCap.textContent !== t) autoCap.textContent = t;
    if (autoCap.hidden) autoCap.hidden = false;
  }
  function setAutoCam(on) { V.autoCam = !!on && S.cues.length > 0; S.cueIdx = -2; paintAuto(); if (V.autoCam) autoCamTick(); }
  // latest cue with cue.t <= replay time; only acts when the camera differs, so a manual click is never fought
  function autoCamTick() {
    if (!S.split || !V.autoCam || !S.cues.length) { paintCap(null); return; }
    const t = api.getT();
    let lo = 0, hi = S.cues.length - 1, k = -1;
    while (lo <= hi) { const mid = (lo + hi) >> 1; if (S.cues[mid].t <= t) { k = mid; lo = mid + 1; } else hi = mid - 1; }
    if (k < 0) { paintCap(null); return; }
    paintCap(S.cues[k]);
    if (k === S.cueIdx && api.getCamMode() === S.cues[k].cam) return;
    S.cueIdx = k;
    if (api.getCamMode() !== S.cues[k].cam) api.setCamMode(S.cues[k].cam);
    if (api.setShot) api.setShot(S.cues[k].shot || null, S.cues[k].t);   // BH-84: optional per-cue framing, see shots.js
  }
  function refreshButton() {
    const F = api.getFlight();
    const has = !!(F && S.index.has(F.name));
    btn.hidden = !has;
    const mb = document.querySelector('#more-grid [data-proxy="btn-proof"]'); if (mb) mb.hidden = !has;
    btn.classList.toggle('has-proof', has);
    btn.textContent = has ? 'PROOF \u2713' : 'PROOF';
    btn.title = has ? 'Split-screen webcast: the source webcast on one side, this 3D replay on the other (one click)' : 'Split-screen webcast: automated webcast proof is pending for this flight; you can still sync a local video';
  }

  // ----- rendering
  function badge(text, cls) { return el('span', 'proof-badge' + (cls ? ' ' + cls : ''), text); }

  function renderBadges() {
    badges.textContent = '';
    const m = S.man;
    if (!m) { badges.append(badge('WEBCAST PROOF PENDING', 'pending')); return; }
    const all = m.matches === m.compared;
    const isTimelineSync = m.proof_mode === 'webcast_timeline_sync';
    const isClockSync = m.proof_mode === 'webcast_clock_sync';
    const nStills = m.milestones.filter((ms) => typeof ms.img === 'string' && ms.img).length;
    const matchText = isTimelineSync
      ? (m.matches + '/' + m.compared + ' MET milestones synced')
      : isClockSync
        ? (m.matches + '/' + m.compared + ' clock checks matched')
        : (m.matches + '/' + m.compared + ' HUD fields matched');
    badges.append(badge(matchText, (all || (isClockSync && m.compared > 0 && m.matches / m.compared >= 0.95)) ? 'ok' : 'warn'));
    badges.append(badge(m.clock_badge || (m.clock_offset_note ? 'clock checked' : ''), 'ok'));
    if (m.phase_s) badges.append(badge('frame phase +' + m.phase_s + ' s'));
    badges.append(badge(nStills > 0 ? (nStills + ' HUD stills') : (m.milestones.length + ' sync checkpoints')));
  }

  function valueLines(m) {
    const lines = [];
    const jv = m.json_values || {};
    const hv = m.hud_values || {};
    for (const k of Object.keys(jv)) {
      const j = jv[k];
      if (!j) continue;
      const h = hv[k] || j;
      const parts = [];
      for (const f of [['speed_kmh', 'km/h'], ['alt_km', 'km']]) {
        const jval = j[f[0]], hval = h[f[0]];
        const st = f[0] === 'speed_kmh' ? j.speed_status : j.alt_status;
        let t = fmtNum(jval, f[1]);
        if (h['hud_override_' + f[0]]) t += ' (HUD ' + fmtNum(hval, f[1]) + ')';
        if (st && st !== 'read') t += ' [' + st + ']';
        parts.push(t);
      }
      lines.push(el('div', 'proof-vals', (j.label || k) + ': ' + parts.join('  |  ')));
    }
    return lines;
  }

  function renderHud() {
    paneHud.textContent = '';
    const m = S.man;
    if (!m) {
      const F = api.getFlight();
      if (F && F.catchLeg) {
        paneHud.append(el('p', 'proof-note', 'Ship 43 reentry and tower catch leg. No YouTube sync offset has been checked against frames for this leg, so there is no synced webcast embed. The source is the SpaceX Starship Flight 16 broadcast replay on X. You can load a local video file in the SYNCED WEBCAST tab and mark where T+0 is.'));
        return;
      }
      paneHud.append(el('p', 'proof-note', 'Automated webcast HUD proof for ' + (F ? F.title : 'this flight') + ' is pending. A background batch is matching public webcasts and building HUD stills for the rest of the catalog. Source-proofed flights are marked with a check on the PROOF button.'));
      paneHud.append(el('p', 'proof-note', 'You can still check this replay against a webcast you have: open the SYNCED WEBCAST tab and load a local video file. It stays in your browser.'));
      return;
    }
    const meta = el('p', 'proof-note');
    meta.append('Source webcast: ');
    const a = el('a', null, m.source_url); a.href = m.source_url; a.target = '_blank'; a.rel = 'noopener noreferrer';
    meta.append(a);
    meta.append(' | video T+0 at ' + m.t0_video_s + ' s | ' + m.clock_offset_note);
    paneHud.append(meta);
    const list = el('div', 'proof-list');
    for (const ms of m.milestones) {
      const row = el('div', 'proof-row proof-st-' + ms.status);
      // BH-90: rows verified from webcast readings without a saved HUD crop have no img; show a text placeholder instead of throwing
      let img;
      if (typeof ms.img === 'string' && ms.img) {
        img = el('img', 'proof-img');
        img.loading = 'lazy'; img.decoding = 'async'; img.alt = 'Webcast HUD crop at ' + fmtClock(ms.t_s, false) + ' (' + ms.label + ')';
        img.src = ms.img.replace(/^\//, '');
        img.width = 1100; img.height = 200;
      } else {
        img = el('div', 'proof-img proof-img-none', 'No HUD crop saved for this row (checked from webcast readings)');
      }
      const info = el('div', 'proof-info');
      const h = el('div', 'proof-row-h');
      h.append(el('b', null, fmtClock(ms.t_s, false)), el('span', 'proof-lbl', ms.label), el('span', 'proof-chip proof-chip-' + ms.status, (function(){
        const fc = typeof ms.fields_compared === 'number' ? ms.fields_compared : 0;
        const fm = typeof ms.fields_matched === 'number' ? ms.fields_matched : 0;
        if (fc === 0) return 'NOT COMPARED';
        const base = STATUS_TEXT[ms.status] || String(ms.status || '').replace(/_/g, ' ').toUpperCase();
        return base + ' (' + fm + ' of ' + fc + ' fields)';
      })()));
      info.append(h);
      for (const l of valueLines(ms)) info.append(l);
      for (const d of ms.differences || []) {
        info.append(el('div', 'proof-diff', 'HUD ' + d.hud + ' vs JSON ' + d.json + ' (' + d.field + (d.json_status ? ', JSON ' + d.json_status : '') + ')'));
      }
      if (ms.note) info.append(el('div', 'proof-diff', ms.note));
      const jb = el('button', 'btn proof-jump', 'Jump to ' + fmtClock(ms.t_s, false));
      jb.type = 'button'; jb.dataset.t = String(ms.t_s);
      jb.addEventListener('click', () => api.seek(ms.t_s));
      info.append(jb);
      row.append(img, info);
      list.append(row);
    }
    paneHud.append(list);
    if (m.discrepancies && m.discrepancies.length) {
      const d = el('details', 'proof-disc');
      d.append(el('summary', null, 'Documented differences (' + m.discrepancies.length + ')'));
      const ul = el('ul');
      for (const x of m.discrepancies) {
        let t = (x.t_s == null || x.t_s === '') ? '' : ((typeof x.t_s === 'number' || /^[0-9]/.test(String(x.t_s)) ? 'T+' + x.t_s : String(x.t_s).charAt(0).toUpperCase() + String(x.t_s).slice(1)) + ': ');
        if (x.kind === 'value') t += (x.vehicle ? x.vehicle + ' ' : '') + x.field + ' HUD ' + x.hud + ' vs JSON ' + x.json + (x.json_status ? ' (' + x.json_status + ')' : '') + '. ';
        t += x.note || '';
        ul.append(el('li', null, t));
      }
      d.append(ul);
      paneHud.append(d);
    }
    if (m.not_comparable && m.not_comparable.length) {
      const d = el('details', 'proof-disc');
      d.append(el('summary', null, 'Not comparable (' + m.not_comparable.length + ')'));
      const ul = el('ul');
      for (const x of m.not_comparable) ul.append(el('li', null, x));
      d.append(ul);
      paneHud.append(d);
    }
    paneHud.append(el('p', 'proof-note proof-method', m.method));
  }

  // ----- video sync
  const vUI = {};
  let stageRo = null;
  function syncStageMedia() {
    const stage = vUI.stage;
    if (!stage) return;
    stage.dataset.fit = S.videoFit;
    const media = stage.querySelector('.proof-yt, .proof-localvid');
    if (!media) return;
    const desktopSplit = S.split && !panel.hidden && (isDesktopWidth() || (window.innerHeight || 0) >= (window.innerWidth || 0));
    if (!desktopSplit) {
      media.style.width = ''; media.style.height = '';
      media.style.left = ''; media.style.top = '';
      media.style.right = ''; media.style.bottom = '';
      media.style.transform = '';
      return;
    }
    const W = stage.clientWidth, H = stage.clientHeight;
    if (W < 10 || H < 10) return;
    const AR = 16 / 9;
    let mw, mh;
    if (S.videoFit === 'fill') {
      if (W / H > AR) { mw = W; mh = Math.ceil(W / AR); }
      else { mh = H; mw = Math.ceil(H * AR); }
    } else {
      if (W / H > AR) { mh = H; mw = Math.round(H * AR); }
      else { mw = W; mh = Math.round(W / AR); }
    }
    media.style.width = mw + 'px';
    media.style.height = mh + 'px';
    media.style.left = '50%';
    media.style.right = 'auto';
    if (S.videoFit === 'fill' && mh > H) {
      // FILL crops top and bottom in a wide, short pane: keep the bottom edge so the webcast telemetry bar stays visible
      media.style.top = 'auto';
      media.style.bottom = '0';
      media.style.transform = 'translate(-50%, 0)';
    } else {
      media.style.top = '50%';
      media.style.bottom = 'auto';
      media.style.transform = 'translate(-50%, -50%)';
    }
  }
  function renderVideoShell() {
    paneVid.textContent = '';
    if (stageRo) { try { stageRo.disconnect(); } catch (e) { /* ignore */ } stageRo = null; }
    const m = S.man;
    const stage = el('div', 'proof-stage proof-yt-stage');
    stage.dataset.fit = S.videoFit;
    vUI.stage = stage;
    paneVid.append(stage);
    if (typeof ResizeObserver !== 'undefined') {
      stageRo = new ResizeObserver(() => syncStageMedia());
      stageRo.observe(stage);
    }
    const ctlBar = el('div', 'proof-controls-bar');
    const ctl = el('div', 'proof-vctl');
    const play = el('button', 'btn', 'PLAY / PAUSE REPLAY'); play.type = 'button'; play.addEventListener('click', () => api.toggle());
    const b5m = el('button', 'btn', '-5 s'); b5m.type = 'button'; b5m.addEventListener('click', () => api.seek(api.getT() - 5));
    const b5p = el('button', 'btn', '+5 s'); b5p.type = 'button'; b5p.addEventListener('click', () => api.seek(api.getT() + 5));
    const syncL = el('label', 'proof-chk');
    const syncC = el('input'); syncC.type = 'checkbox'; syncC.checked = V.sync; syncC.id = 'proof-sync';
    syncC.addEventListener('change', () => { V.sync = syncC.checked; if (!V.sync) adPause(); updateStatus(); ctlAfterTap(syncC); });
    syncL.append(syncC, el('span', null, 'Sync'));
    ctl.append(play, b5m, b5p, syncL);
    const fine = el('div', 'proof-fine');
    const fl = el('label', null, 'Fine-tune offset'); fl.htmlFor = 'proof-fine';
    const fr = el('input'); fr.type = 'range'; fr.min = '-2'; fr.max = '2'; fr.step = '0.05'; fr.value = String(V.fine); fr.id = 'proof-fine';
    const fv = el('output', null, fmtFine(V.fine)); vUI.fineOut = fv; vUI.fineRange = fr;
    fr.addEventListener('input', () => { V.fine = parseFloat(fr.value) || 0; fv.textContent = fmtFine(V.fine); forceResync(); });
    const fz = el('button', 'btn', '0'); fz.type = 'button'; fz.title = 'Reset fine-tune offset'; fz.addEventListener('click', () => { V.fine = 0; fr.value = '0'; fv.textContent = fmtFine(0); forceResync(); });
    fine.append(fl, fr, fv, fz);
    const status = el('div', 'proof-vstatus', ''); vUI.status = status;
    ctlBar.append(ctl, fine, status);
    paneVid.append(ctlBar);
    detailsVidSlot.textContent = '';
    const link = el('p', 'proof-note');
    if (m) {
      link.append('Webcast T+0 is at ' + m.t0_video_s + ' s in the video. ');
      const a = el('a', null, 'Open on YouTube at T+0'); a.href = m.source_url + '&t=' + Math.max(0, Math.floor(m.t0_video_s)) + 's'; a.target = '_blank'; a.rel = 'noopener noreferrer';
      link.append(a);
    } else {
      link.append('Automated webcast proof is pending for this flight. Load a local video of the webcast below and mark where T+0 is.');
    }
    detailsVidSlot.append(link);
    // local file picker (never uploaded)
    const loc = el('div', 'proof-local');
    loc.append(el('div', 'proof-local-h', 'LOAD LOCAL VIDEO (stays in your browser, nothing is uploaded)'));
    const row = el('div', 'proof-local-row');
    const file = el('input'); file.type = 'file'; file.accept = 'video/mp4,video/webm,video/*'; file.id = 'proof-local-file';
    file.addEventListener('change', () => { if (file.files && file.files[0]) startLocal(file.files[0]); });
    row.append(file);
    loc.append(row);
    const row2 = el('div', 'proof-local-row');
    const l0 = el('label', null, 'Video time of T+0 (s)'); l0.htmlFor = 'proof-t0';
    const t0 = el('input'); t0.type = 'number'; t0.step = '0.05'; t0.id = 'proof-t0'; t0.value = String(m ? m.t0_video_s : 0);
    t0.addEventListener('input', () => { const v = parseFloat(t0.value); if (isFinite(v)) { V.t0 = v; forceResync(); } });
    const mark = el('button', 'btn', 'MARK T+0 HERE'); mark.type = 'button'; mark.title = 'Pause the video where the webcast clock reads T+0, then press this';
    mark.addEventListener('click', () => {
      if (V.mode !== 'local' || !V.video) return;
      const vt = V.video.currentTime - api.getT();
      V.t0 = Math.round(vt * 100) / 100; t0.value = String(V.t0); forceResync();
    });
    row2.append(l0, t0, mark);
    loc.append(row2);
    vUI.t0 = t0; vUI.file = file;
    detailsVidSlot.append(loc);
    detailsVidSlot.append(el('p', 'proof-note proof-method', 'The YouTube player is the official embed (youtube-nocookie.com). It loads only after you open this tab. Speeds from 0.25x to 2x are followed by the video; at other replay speeds the video pauses and re-aligns when you pause or scrub.'));
  }
  const fmtFine = (v) => (v >= 0 ? '+' : '') + v.toFixed(2) + ' s';

  function setStatus(msg) { V.err = msg; updateStatus(); }
  function updateStatus() {
    if (!vUI.status) return;
    let s;
    if (V.err) s = V.err;
    else if (!V.mode) s = 'No video loaded.';
    else if (!V.ready) s = 'Loading player...';
    else if (!V.sync) s = 'Sync is off. The video plays on its own.';
    else if (V.mode === 'yt' && V.player && V.player.getPlayerState && (V.player.getPlayerState() === -1 || V.player.getPlayerState() === 5)) s = 'Press play to load the frame.';
    else s = 'Synced: video time = T+0 offset + replay time + fine-tune. ' + (V.rateNote || '');
    vUI.status.textContent = s;
  }

  // adapters
  function adTime() {
    try {
      if (V.mode === 'yt' && V.player && V.player.getCurrentTime) return V.player.getCurrentTime();
      if (V.mode === 'local' && V.video) return V.video.currentTime;
    } catch (e) { /* ignore */ }
    return NaN;
  }
  function adPlaying() {
    try {
      if (V.mode === 'yt' && V.player && V.player.getPlayerState) return V.player.getPlayerState() === 1;
      if (V.mode === 'local' && V.video) return !V.video.paused && !V.video.ended;
    } catch (e) { /* ignore */ }
    return false;
  }
  function adSeek(s) {
    V.lastSeekAt = performance.now(); V.lastSeekTo = s;
    try {
      if (V.mode === 'yt' && V.player) {
        // seekTo is ignored while the player is unstarted or cued, so cue at the new start time in those states
        const ps = V.player.getPlayerState ? V.player.getPlayerState() : -1;
        if ((ps === -1 || ps === 5) && V.player.cueVideoById) V.player.cueVideoById({ videoId: V.vid, startSeconds: Math.max(0, s) });
        else V.player.seekTo(Math.max(0, s), true);
      }
      else if (V.mode === 'local' && V.video) V.video.currentTime = Math.max(0, s);
    } catch (e) { /* ignore */ }
  }
  function adPlay() {
    try {
      if (V.mode === 'yt' && V.player) V.player.playVideo();
      else if (V.mode === 'local' && V.video) { const p = V.video.play(); if (p && p.catch) p.catch(() => {}); }
    } catch (e) { /* ignore */ }
  }
  function adPause() {
    try {
      if (V.mode === 'yt' && V.player && V.player.pauseVideo) V.player.pauseVideo();
      else if (V.mode === 'local' && V.video) V.video.pause();
    } catch (e) { /* ignore */ }
  }
  function adMute(on) {
    try {
      if (V.mode === 'yt' && V.player && V.player.mute) { if (on) V.player.mute(); else V.player.unMute(); }
      else if (V.mode === 'local' && V.video) V.video.muted = !!on;
    } catch (e) { /* ignore */ }
  }
  // BH-109: one-tap webcast audio toggle in the Proof Mode toolbar. V.muted is the single source of truth for the webcast sound.
  function paintAudio() {
    const on = !V.muted;
    audioBtn.textContent = on ? 'VIDEO AUDIO' : 'VIDEO MUTED';
    audioBtn.setAttribute('aria-pressed', on ? 'true' : 'false');
    audioBtn.classList.toggle('on', on);
    audioBtn.hidden = S.tab !== 'video';
    audioPill.textContent = audioBtn.textContent;
    audioPill.setAttribute('aria-pressed', on ? 'true' : 'false');
    audioPill.classList.toggle('on', on);
    audioPill.hidden = S.tab !== 'video';
  }
  function setMuted(on) {
    V.muted = !!on;
    V.muteSetAt = performance.now();
    adMute(V.muted);
    paintAudio();
  }
  // keep the button honest if the viewer uses the player's own volume control, or the browser refuses to unmute
  function pollMuted() {
    if (V.mode !== 'yt' || !V.ready || !V.player || !V.player.isMuted) return;
    if (performance.now() - (V.muteSetAt || 0) < 2500) return;
    try {
      const m = !!V.player.isMuted();
      if (m !== V.muted) { V.muted = m; paintAudio(); }
    } catch (e) { /* ignore */ }
  }
  audioBtn.addEventListener('click', () => setMuted(!V.muted));
  audioPill.addEventListener('click', (e) => { e.stopPropagation(); setMuted(!V.muted); });
  function adRate() {
    try {
      if (V.mode === 'yt' && V.player && V.player.getPlaybackRate) return V.player.getPlaybackRate();
      if (V.mode === 'local' && V.video) return V.video.playbackRate;
    } catch (e) { /* ignore */ }
    return 1;
  }
  function adSetRate(r) {
    try {
      if (V.mode === 'yt' && V.player && V.player.setPlaybackRate) V.player.setPlaybackRate(r);
      else if (V.mode === 'local' && V.video) V.video.playbackRate = r;
    } catch (e) { /* ignore */ }
  }
  function rateSupported(sp) {
    if (V.mode === 'yt') return YT_RATES.some((r) => Math.abs(r - sp) < 1e-6);
    return sp >= 0.0625 && sp <= 16;
  }
  function forceResync() { V.lastSeekTo = -1e9; V.lastSeekAt = 0; V.userSeekUntil = 0; }
  function adState() {
    try {
      if (V.mode === 'yt' && V.player && V.player.getPlayerState) return V.player.getPlayerState();
      if (V.mode === 'local' && V.video) {
        if (V.video.ended) return 0;
        if (V.video.paused) return 2;
        if (V.video.readyState < 3) return 3;
        return 1;
      }
    } catch (e) { /* ignore */ }
    return -1;
  }
  function segOffsetForReplay(tReplay) {
    const segs = S.man && Array.isArray(S.man.timebase_segments) ? S.man.timebase_segments : null;
    if (segs && segs.length) {
      for (let i = segs.length - 1; i >= 0; i--) {
        if (tReplay >= segs[i].mt0) return segs[i].offset;
      }
      return segs[0].offset;
    }
    return V.t0;
  }
  function segOffsetForVideo(vt) {
    const segs = S.man && Array.isArray(S.man.timebase_segments) ? S.man.timebase_segments : null;
    if (segs && segs.length) {
      for (let i = segs.length - 1; i >= 0; i--) {
        if (vt >= segs[i].vt0) return segs[i].offset;
      }
      return segs[0].offset;
    }
    return V.t0;
  }
  function onUserSeek(tReplay) {
    if (!V.mode || !V.ready || !V.sync) return;
    const target = Math.max(0, segOffsetForReplay(tReplay) + V.fine + tReplay);
    V.userSeekUntil = performance.now() + 900;
    V.userSeekTarget = target;
    adSeek(target);
  }
  document.addEventListener('visibilitychange', () => {
    if (!document.hidden && V.mode && V.ready && V.sync) {
      V.userSeekUntil = 0;
      syncMasterClock();
    }
  });

  // BH-100: YouTube / webcast video is the strict master clock while playing in Proof Mode.
  // Called BEFORE globe.update(snap) each frame so 3D renders at the exact webcast timestamp
  // with zero lag even if WebGL drops frames or the tab was backgrounded.
  function syncMasterClock() {
    if (panel.hidden || !V.mode || !V.ready || !V.sync) return;
    const playing = api.isPlaying(), sp = api.getSpeed();
    const ok = rateSupported(sp);
    if (!playing || !ok) return;
    const now = performance.now();
    if (V.userSeekUntil && now < V.userSeekUntil) {
      const curCheck = adTime();
      if (isFinite(curCheck) && Math.abs(curCheck - V.userSeekTarget) < 0.35) {
        V.userSeekUntil = 0;
      } else {
        return;
      }
    }
    const ps = adState();
    const cur = adTime();
    if (!isFinite(cur)) return;
    const mediaReplayT = cur - segOffsetForVideo(cur) - V.fine;
    if (ps === 3) {
      // Video is buffering: hold 3D clock locked to the buffered webcast frame so 3D never runs ahead
      if (api.setT && isFinite(mediaReplayT)) api.setT(mediaReplayT);
      V.lastDrift = 0;
      return;
    }
    if (ps === 1) {
      const t = api.getT();
      const drift = mediaReplayT - t;
      V.lastDrift = drift;
      if (api.setT) {
        if (Math.abs(drift) > 0.20) {
          api.setT(mediaReplayT);
        } else if (Math.abs(drift) > 0.03) {
          api.setT(t + drift * 0.45);
        }
      }
    }
  }

  // called once per animation frame
  function tick() {
    autoCamTick();
    fbForm.refresh();
    if (!panel.hidden) pollMuted();
    if (panel.hidden) { if (OVL.visible) hideSyncOverlay(); return; }   // BH-103: a closed Proof Mode never touches the video or the replay clock
    if (!V.mode || !V.ready || !V.sync) { if (V.mode && V.ready && panel.hidden === false) liveStatus(); return; }
    const t = api.getT(), playing = api.isPlaying(), sp = api.getSpeed();
    const target = Math.max(0, segOffsetForReplay(t) + V.fine + t);
    const cur = adTime();
    if (!isFinite(cur)) return;
    const ok = rateSupported(sp);
    const ps = adState();
    V.rateNote = ok ? '' : 'Replay speed ' + sp + 'x is faster than the video can follow; the video is paused and re-aligns on pause or scrub.';
    const now = performance.now();
    const drift = cur - target;
    V.lastDrift = drift;
    // Unified Proof Mode sync overlay state machine
    if (S.split && !panel.hidden) {
      const appReady = !!(api.app && api.app.classList.contains('ready'));
      if (ps === 1) OVL.hadPlayback = true;
      if (ps === 3) {
        if (!OVL.bufSince) OVL.bufSince = now;
        if (!OVL.visible && OVL.initialDone && OVL.hadPlayback && now - OVL.bufSince > 400) {
          OVL.hadPlayback = false;
          showSyncOverlay('Syncing webcast and 3D replay...', 'Buffering webcast video to match timeline', 4500);
        }
      } else {
        OVL.bufSince = 0;
        const locked = appReady && V.ready && Math.abs(drift) < 0.25 && (!playing || ps === 1 || !ok);
        if (OVL.visible && (locked || (appReady && V.ready && now - OVL.shownAt > 3600))) {
          OVL.initialDone = true;
          hideSyncOverlay();
        }
      }
    } else if (OVL.visible) {
      hideSyncOverlay();
    }
    if (playing && ok) {
      if (Math.abs(adRate() - sp) > 1e-6) adSetRate(sp);
      if (ps === 3) {
        V.rateNote = 'Buffering webcast video...';
      } else if (!adPlaying()) {
        if (now - (V.lastPlayAt || 0) > 1200) {
          V.lastPlayAt = now;
          V.playTries = (V.playTries || 0) + 1;
          if (V.playTries <= 3 || Math.abs(drift) > 1.5) { if (Math.abs(drift) > 0.25) adSeek(target); }
          adPlay();
        }
        if ((V.playTries || 0) > 3) V.rateNote = 'The browser did not start the video on its own. Press play on the video once.';
      } else {
        V.playTries = 0;
        // Master clock already pulled 3D to match video in syncMasterClock(); only seek video if user just scrubbed
        if (V.userSeekUntil && now < V.userSeekUntil && Math.abs(cur - V.userSeekTarget) > 0.35 && now - V.lastSeekAt > 300) {
          adSeek(V.userSeekTarget);
        }
      }
    } else {
      if (adPlaying()) adPause();
      if (Math.abs(drift) > 0.25 && now - V.lastSeekAt > 250 && (Math.abs(target - V.lastSeekTo) > 0.15 || now - V.lastSeekAt > 1200)) adSeek(target);
    }
    liveStatus(target, cur);
  }
  function liveStatus(target, cur) {
    if (!vUI.status || V.err) return;
    if (target == null) return;
    const ytState = (V.mode === 'yt' && V.player && V.player.getPlayerState) ? V.player.getPlayerState() : 1;
      const txt = (ytState === -1 || ytState === 5) ? 'Press play to load the frame.' : ('Synced | replay ' + fmtClock(api.getT(), false) + ' | video ' + cur.toFixed(1) + ' s (target ' + target.toFixed(1) + ' s)' + (V.rateNote ? ' | ' + V.rateNote : ''));
    if (vUI.status.textContent !== txt) vUI.status.textContent = txt;
  }

  function teardownVideo() {
    hideSyncOverlay();
    OVL.initialDone = false;
    try { if (V.player && V.player.destroy) V.player.destroy(); } catch (e) { /* ignore */ }
    V.player = null; V.ready = false; V.mode = null; V.video = null; V.err = null; V.rateNote = '';
    if (V.objUrl) { try { URL.revokeObjectURL(V.objUrl); } catch (e) { /* ignore */ } V.objUrl = null; }
    if (vUI.stage) vUI.stage.textContent = '';
  }

  async function startYoutube() {
    const m = S.man;
    if (!m || !m.youtube_video_id || !vUI.stage) return;
    if (V.mode === 'yt' && V.vid === m.youtube_video_id) return;
    teardownVideo();
    V.mode = 'yt'; V.vid = m.youtube_video_id; V.t0 = m.t0_video_s; V.err = null;
    if (S.split && !panel.hidden) {
      showSyncOverlay('Syncing webcast and 3D replay...', 'Loading webcast player and locking master clock', 4500);
    }
    if (vUI.t0) vUI.t0.value = String(m.t0_video_s);
    updateStatus();
    let YT;
    try { YT = await loadYtApi(); } catch (e) { setStatus('The YouTube player could not be loaded (' + e.message + '). Use the link below to open the webcast on YouTube.'); return; }
    if (V.mode !== 'yt' || V.vid !== m.youtube_video_id || !vUI.stage) return;
    const ifr = document.createElement('iframe');
    ifr.id = 'proof-yt';
    ifr.className = 'proof-yt';
    ifr.title = 'Webcast video (YouTube)';
    ifr.setAttribute('allow', 'autoplay; encrypted-media; picture-in-picture; fullscreen');
    ifr.setAttribute('allowfullscreen', '');
    ifr.setAttribute('referrerpolicy', 'strict-origin-when-cross-origin');
    ifr.src = 'https://www.youtube-nocookie.com/embed/' + encodeURIComponent(m.youtube_video_id) +
      '?enablejsapi=1&playsinline=1&rel=0&modestbranding=1&mute=1&start=' + Math.max(0, Math.floor(m.t0_video_s)) +
      '&origin=' + encodeURIComponent(location.origin);
    vUI.stage.append(ifr);
    syncStageMedia();
    V.player = new YT.Player(ifr, {
      events: {
        onReady: () => { V.ready = true; adMute(V.muted); paintAudio(); forceResync(); updateStatus(); syncStageMedia(); },
        onStateChange: (e) => {
          const st = e && typeof e.data === 'number' ? e.data : -1;
          V.ytState = st;
          if (panel.hidden || !V.sync || !V.ready) return;
          if (st === 1) {
            V.playTries = 0;
            const ok = rateSupported(api.getSpeed());
            if (!api.isPlaying() && ok && api.play) {
              const curT = adTime();
              if (isFinite(curT) && api.setT) api.setT(curT - V.t0 - V.fine);
              api.play();
            }
          } else if (st === 0) {
            if (api.isPlaying() && api.pause) api.pause();
          }
        },
        onError: (e) => { setStatus('YouTube reported error ' + (e && e.data) + ' for this video (it may be private, removed, or not embeddable). Use the link below to open it on YouTube.'); },
      },
    });
  }

  function startLocal(file) {
    teardownVideo();
    const v = document.createElement('video');
    v.className = 'proof-localvid'; v.controls = true; v.playsInline = true; v.muted = V.muted; v.preload = 'auto';
    V.objUrl = URL.createObjectURL(file);
    v.src = V.objUrl;
    V.video = v; V.mode = 'local'; V.vid = null; V.err = null;
    V.t0 = parseFloat(vUI.t0 && vUI.t0.value) || 0;
    v.addEventListener('volumechange', () => { if (V.video === v && v.muted !== V.muted) { V.muted = v.muted; paintAudio(); } });
    v.addEventListener('loadedmetadata', () => { V.ready = true; forceResync(); updateStatus(); });
    v.addEventListener('error', () => setStatus('This file could not be played by your browser. Try an MP4 (H.264) or WebM file.'));
    vUI.stage.append(v);
    syncStageMedia();
    updateStatus();
  }

  // ----- open / close / tabs
  function setTab(name) {
    S.tab = name === 'video' ? 'video' : 'hud';
    body.dataset.tab = S.tab;
    tabHud.classList.toggle('on', S.tab === 'hud');
    tabVid.classList.toggle('on', S.tab === 'video');
    paneHud.hidden = S.tab !== 'hud';
    paneVid.hidden = S.tab !== 'video';
    panel.scrollTop = 0;
    paintAudio();
    syncUrlState();   // BH-87: floating window records its tab as proof=hud or proof=video
    if (S.tab === 'video') {
      if (!vUI.stage) renderVideoShell();
      if (S.man && S.man.youtube_video_id) startYoutube();
      else updateStatus();
    }
    applySplitClasses();
    requestAnimationFrame(() => { syncStageMedia(); measureOverlay(); });
  }
  tabHud.addEventListener('click', () => setTab('hud'));
  tabVid.addEventListener('click', () => setTab('video'));

  async function refresh() {
    const F = api.getFlight();
    const id = F ? F.name : null;
    S.flightId = id;
    centerRocket.setFlight(id);
    S.man = await getManifest(id);
    if (api.getFlight() !== F) return;
    if (F && F.catchLeg) S.man = null;   // catch leg: no checked YouTube sync offset, so no synced embed
    loadCues();
    refreshButton();
    sub.textContent = F ? F.title : '';
    renderBadges();
    renderHud();
    vUI.stage = null;
    teardownVideo();
    paneVid.textContent = '';
    detailsVidSlot.textContent = '';
    if (S.tab === 'video') setTab('video');
  }

  function fireLayout() {
    window.dispatchEvent(new Event('resize'));
    window.dispatchEvent(new CustomEvent('fr:panel-layout'));
    window.dispatchEvent(new CustomEvent('fr:split-change', { detail: { split: S.split } }));
  }
  function updateTightHeight() {
    if (!isStacked()) { app.classList.remove('split-tight-h'); return; }
    const r = app.getBoundingClientRect();
    app.classList.toggle('split-tight-h', r.height > 0 && r.height < 360);
  }
  function paintFitButton() {
    const isFill = S.videoFit === 'fill';
    fitBtn.textContent = isFill ? 'FIT' : 'FILL';
    fitBtn.classList.toggle('on', isFill);
    fitBtn.setAttribute('aria-pressed', isFill ? 'true' : 'false');
    fitBtn.title = isFill ? 'Video is filling the frame (click for uncropped 16:9 FIT)' : 'Video is uncropped 16:9 FIT (click to FILL frame edge-to-edge)';
  }
  function applySplitClasses() {
    const on = S.split && !panel.hidden;
    const desk = isDesktopWidth();
    const stacked = on && desk && S.layout === 'stacked';
    document.body.classList.toggle('split-on', on);
    document.body.classList.toggle('split-stacked', stacked);
    document.body.classList.toggle('split-swap', on && S.swap);
    document.body.classList.toggle('split-fill', on && S.videoFit === 'fill');
    if (on) {
      if (stacked) {
        document.body.style.setProperty('--split-h', S.splitHPct + '%');
        document.body.style.removeProperty('--split-w');
      } else {
        document.body.style.setProperty('--split-w', S.splitWPct + '%');
        document.body.style.removeProperty('--split-h');
      }
    } else {
      document.body.style.removeProperty('--split-w');
      document.body.style.removeProperty('--split-h');
    }
    app.classList.toggle('split-proof', on);
    app.classList.toggle('split-stacked', stacked);
    panel.classList.toggle('proof-split', on);
    panel.classList.toggle('proof-stacked', stacked);
    const portraitPhone = !desk && (window.innerHeight || 0) >= (window.innerWidth || 0);
    const fillOverlay = on && (desk || portraitPhone) && S.videoFit === 'fill' && S.tab === 'video';
    if (panel.classList.contains('proof-video-fill') && !fillOverlay) panel.classList.remove('controls-open');
    panel.classList.toggle('proof-video-fill', fillOverlay);
    if (!fillOverlay) ctlPill.setAttribute('aria-expanded', 'false');
    // Single slim top bar in stacked desktop mode: dock tabs inline inside head
    if (stacked) {
      if (tabs.parentNode !== head) head.insertBefore(tabs, acts);
    } else {
      if (tabs.parentNode !== body) body.insertBefore(tabs, body.firstChild);
    }
    divider.hidden = !on;
    divider.setAttribute('aria-orientation', stacked ? 'horizontal' : 'vertical');
    if (on) {
      detailsDrawer.open = false;
      panel.classList.remove('proof-details-open');
    }
    exitBtn.hidden = !on;
    swapBtn.hidden = !on;
    swapBtn.title = stacked ? 'Flip the webcast and the 3D replay top and bottom' : 'Flip the webcast and the 3D replay left and right';
    layoutBtn.hidden = !(on && desk);
    layoutBtn.textContent = stacked ? 'SIDE-BY-SIDE' : 'TOP / BOTTOM';
    layoutBtn.title = stacked ? 'Switch to Side-by-Side split layout' : 'Switch to Top / Bottom stacked split layout';
    fitBtn.hidden = !(on && (desk || (window.innerHeight || 0) >= (window.innerWidth || 0)));
    paintFitButton();
    autoBtn.hidden = !(on && S.cues.length);
    closeBtn.hidden = on;
    floatBtn.textContent = on ? 'FLOAT' : 'SPLIT';
    floatBtn.hidden = false;
    floatBtn.title = on ? 'Show the webcast in a floating window instead of a split screen' : 'Back to the split-screen webcast mode';
    btn.classList.toggle('on', !panel.hidden);
    btn.setAttribute('aria-expanded', panel.hidden ? 'false' : 'true');
    updateTightHeight();
    requestAnimationFrame(() => { updateTightHeight(); syncStageMedia(); });
  }
  // BH-87: keep Proof Mode in the URL so a refresh reopens it. proof=1 is the split-screen Proof Mode (the PROOF button),
  // proof=hud or proof=video is the floating window; split=1 is kept next to proof=1 for older links. Other params are preserved.
  function syncUrlState() {
    try {
      const u = new URL(window.location.href);
      const before = u.search;
      const isOpen = !panel.hidden;
      if (isOpen && S.split) { u.searchParams.set('proof', '1'); u.searchParams.set('split', '1'); }
      else if (isOpen) { u.searchParams.set('proof', S.tab === 'video' ? 'video' : 'hud'); u.searchParams.delete('split'); }
      else {
        // closed: drop proof/split, except a proof request still waiting for its flight (boot restore)
        if (!pendingRestore) { u.searchParams.delete('proof'); u.searchParams.delete('split'); }
      }
      if (u.search !== before) history.replaceState(null, '', u);
    } catch (e) { /* ignore */ }
  }
  let pendingRestore = (() => {
    try { const q0 = new URLSearchParams(window.location.search); return q0.get('split') === '1' || (q0.has('proof') && q0.get('proof') !== '0'); } catch (e) { return false; }
  })();
  async function show(split, tab) {
    const wasOpen = !panel.hidden;
    const rebuild = wasOpen && split !== S.split;   // switching float <-> split re-creates the player in its new size
    pendingRestore = false;
    S.open = true; S.split = !!split;
    api.closeOthers();
    if (S.split && api.prepareSplit) api.prepareSplit();
    panel.hidden = false;
    applySplitClasses();
    if (S.split) {
      const sp = api.getSpeed();
      if (!YT_RATES.some((r) => Math.abs(r - sp) < 1e-6) && api.setSpeed) api.setSpeed(1);   // the video can only follow 0.25x to 2x
    }
    await refresh();
    applySplitClasses();
    setTab(tab || (S.split ? 'video' : S.tab));
    position();
    api.syncSheets();
    syncUrlState();
    fireLayout();
    requestAnimationFrame(() => { position(); fireLayout(); if (S.split) autoCamTick(); });
    return rebuild;
  }
  const open = (tab) => show(false, tab);
  const openSplit = (tab) => show(true, tab);
  // BH-103: one teardown for every exit path (PROOF toggle, X, EXIT SPLIT, Esc, mobile sheet close, flight switch).
  // Before this, close() only hid the panel: the YouTube iframe, the AUTO CAM shot override and the master clock kept running
  // hidden, so the zombie player kept re-seeking and dragging the replay clock and camera after Proof Mode was closed.
  function teardownProofState() {
    V.autoCam = false; S.cueIdx = -2;
    paintAuto();                       // clears the per-cue shot override (api.setShot(null)), caption and AUTO CAM button state
    paintCap(null);
    hideSyncOverlay();
    OVL.initialDone = false; OVL.hadPlayback = false; OVL.bufSince = 0;
    teardownVideo();                   // destroys the player, revokes any local video URL, empties the stage
    if (stageRo) { try { stageRo.disconnect(); } catch (e) { /* ignore */ } stageRo = null; }
    vUI.stage = null;
    paneVid.textContent = '';
    detailsVidSlot.textContent = '';
    clearTimeout(ctlHideTimer); ctlHideTimer = 0;
    setCtlOpen(false);
    detailsDrawer.open = false;
    panel.classList.remove('proof-details-open', 'proof-fb-open', 'controls-open', 'proof-video-fill', 'proof-split', 'proof-stacked');
    panel.style.removeProperty('--proof-details-h');
    panel.style.removeProperty('--proof-head-h');
    panel.style.top = ''; panel.style.left = ''; panel.style.right = ''; panel.style.width = ''; panel.style.maxHeight = '';
    if (divDrag) { divDrag = null; document.body.classList.remove('split-dragging'); }
    if (divRaf) { cancelAnimationFrame(divRaf); divRaf = 0; }
    document.body.classList.remove('split-dragging');
    reportBtn.classList.remove('on'); reportBtn.setAttribute('aria-expanded', 'false');
    V.ytState = null; V.lastDrift = 0; V.playTries = 0; V.userSeekUntil = 0;
  }
  function close() {
    if (panel.hidden) return;
    panel.hidden = true; S.open = false; S.split = false;
    pendingRestore = false;
    fbForm.close();
    teardownProofState();
    syncUrlState();
    applySplitClasses();               // drops body/app/panel split classes and inline split CSS variables, resets every button state
    api.syncSheets();
    fireLayout();                      // one synchronous resize after the classes are final (moves #zoom-ctl back to the body)
  }
  btn.addEventListener('click', (e) => { e.stopPropagation(); if (panel.hidden) openSplit(); else close(); });
  closeBtn.addEventListener('click', (e) => { e.stopPropagation(); close(); });
  exitBtn.addEventListener('click', (e) => { e.stopPropagation(); close(); });
  floatBtn.addEventListener('click', (e) => { e.stopPropagation(); if (S.split) open(S.tab); else openSplit('video'); });
  layoutBtn.addEventListener('click', (e) => {
    e.stopPropagation();
    S.layout = S.layout === 'stacked' ? 'side' : 'stacked';
    try { localStorage.setItem('fr_split_layout', S.layout); } catch (e2) { /* ignore */ }
    applySplitClasses();
    fireLayout();
    requestAnimationFrame(() => { syncStageMedia(); fireLayout(); });
  });
  fitBtn.addEventListener('click', (e) => {
    e.stopPropagation();
    S.videoFit = S.videoFit === 'fill' ? 'fit' : 'fill';
    try { localStorage.setItem('fr_split_fit_v2', S.videoFit); } catch (e2) { /* ignore */ }
    document.body.classList.toggle('split-fill', S.split && !panel.hidden && S.videoFit === 'fill');
    paintFitButton();
    applySplitClasses();
    syncStageMedia();
    requestAnimationFrame(() => { syncStageMedia(); measureOverlay(); });
  });
  swapBtn.addEventListener('click', (e) => {
    e.stopPropagation();
    S.swap = !S.swap;
    try { sessionStorage.setItem('fr_split_swap', S.swap ? '1' : '0'); } catch (e2) { /* ignore */ }
    applySplitClasses();
    fireLayout(); requestAnimationFrame(() => { syncStageMedia(); fireLayout(); });
  });
  autoBtn.addEventListener('click', (e) => { e.stopPropagation(); setAutoCam(!V.autoCam); });
  reportBtn.addEventListener('click', (e) => { e.stopPropagation(); fbForm.toggle(); });
  let lastDesktop = isDesktopWidth();
  window.addEventListener('resize', () => {
    const desk = isDesktopWidth();
    if (desk !== lastDesktop) { lastDesktop = desk; applySplitClasses(); }
    position();
    updateTightHeight();
    syncStageMedia();
  });

  applySplitClasses();
  const indexReady = loadIndex();

  const out = {
    open, openSplit, close, position, tick, syncMasterClock, onUserSeek, isOpen: () => !panel.hidden, isSplit: () => S.split && !panel.hidden, panel,
    autoCamOff: () => { if (V.autoCam) { V.autoCam = false; paintAuto(); } },
    autoCam: () => ({ on: V.autoCam, cues: S.cues.length, idx: S.cueIdx }),
    tuneCue: () => (S.cues[S.cueIdx] || null),   // BH-92: read by the hidden ?tune=1 HUD only
    swapState: () => S.swap,
    fine: () => V.fine,
    feedback: fbForm,
    autoCap: () => (autoCap.hidden ? '' : autoCap.textContent),
    onFlightChanged: () => { S.man = null; refreshButton(); if (!panel.hidden) refresh(); else { teardownVideo(); vUI.stage = null; } syncUrlState(); },
    // BH-87: boot restore. Resolves once the verify index is loaded; opens Proof Mode only if the current flight has verify data.
    restoreFromUrl: async (kind) => {
      await indexReady;
      const F = api.getFlight();
      if (!F || !S.index.has(F.name)) { pendingRestore = false; syncUrlState(); return false; }
      pendingRestore = false;
      if (kind === 'hud' || kind === 'video') await open(kind); else await openSplit('video');
      return !panel.hidden;
    },
    syncUrl: syncUrlState,
    state: () => ({ open: !panel.hidden, split: S.split && !panel.hidden, layout: S.layout, stacked: isStacked(), videoFit: S.videoFit, splitWPct: S.splitWPct, splitHPct: S.splitHPct, swap: S.swap, autoCam: V.autoCam, tab: S.tab, flight: S.flightId, hasManifest: !!S.man, muted: V.muted, ytMuted: (V.player && V.player.isMuted ? (function () { try { return !!V.player.isMuted(); } catch (e) { return null; } })() : null), mode: V.mode, ready: V.ready, sync: V.sync, fine: V.fine, t0: V.t0, err: V.err,
      centerRocket: centerRocket.state(),
      videoTime: adTime(), playing: adPlaying(), ytState: (V.player && V.player.getPlayerState ? V.player.getPlayerState() : null), indexCount: S.index.size }),
    setFine: (v) => { V.fine = v; forceResync(); if (vUI.fineRange) { vUI.fineRange.value = String(v); vUI.fineOut.textContent = fmtFine(v); } },
    setSync: (on) => { V.sync = !!on; const c = document.getElementById('proof-sync'); if (c) c.checked = V.sync; },
    reg, ytPlayer: () => V.player,
    _testInjectPlayer: (player, t0) => {
      V.mode = 'yt'; V.player = player; V.ready = true; V.sync = true; V.err = null;
      if (isFinite(t0)) V.t0 = t0;
      V.fine = 0; V.userSeekUntil = 0;
    },
  };
  return out;
}

