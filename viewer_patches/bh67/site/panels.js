// flightreplay viewer - desktop panel chrome: minimize toggle, header drag, double-click reset (BH-64).
// Desktop only (viewport wider than 768 px). On phones nothing is attached and the CSS rules are media-gated,
// so the bottom sheets and the charts sheet behave exactly as before.
const DESK = '(min-width: 769px)';
const regs = [];
let mq = null;

function inSplit() {
  const a = typeof document !== 'undefined' ? document.getElementById('app') : null;
  return !!(a && a.classList.contains('split-proof'));
}

// Split-Screen Webcast Mode uses the compact phone layout for the replay half, so panels are not draggable there.
export function isDesktop() {
  if (!mq && typeof window !== 'undefined' && window.matchMedia) mq = window.matchMedia(DESK);
  return !!(mq && mq.matches) && !inSplit();
}

// Rectangle the panel occupies in its docked position (layout box, ignores transforms and the drag offset).
export function baseRect(el) { return layoutRect(el, false); }

// Layout box (ignores CSS transforms such as the charts slide-in) plus the drag offset.
export function layoutRect(el, withDrag) {
  const reg = regs.find((g) => g.el === el);
  const dx = withDrag && reg && isDesktop() ? reg.dx : 0, dy = withDrag && reg && isDesktop() ? reg.dy : 0;
  const l = el.offsetLeft + dx, t = el.offsetTop + dy, w = el.offsetWidth, h = el.offsetHeight;
  return { left: l, top: t, right: l + w, bottom: t + h, width: w, height: h };
}

function clampReg(reg) {
  if (!isDesktop()) return;
  const el = reg.el;
  if (el.hidden) return;
  const r = layoutRect(el, false);
  if (r.width < 1 && r.height < 1) return;
  const vw = window.innerWidth, vh = window.innerHeight, m = 4;
  const bl = r.left, br = r.right, bt = r.top, bb = r.bottom;
  let dx = reg.dx, dy = reg.dy;
  dx = Math.min(Math.max(dx, m - bl), vw - m - br);
  dy = Math.min(Math.max(dy, m - bt), vh - m - bb);
  if (br - bl > vw - 2 * m) dx = m - bl;
  if (bb - bt > vh - 2 * m) dy = m - bt;
  setOffset(reg, dx, dy);
}

function setOffset(reg, dx, dy) {
  reg.dx = Math.round(dx * 10) / 10;
  reg.dy = Math.round(dy * 10) / 10;
  reg.el.style.setProperty('--pm-dx', reg.dx + 'px');
  reg.el.style.setProperty('--pm-dy', reg.dy + 'px');
  reg.el.classList.toggle('pm-moved', reg.dx !== 0 || reg.dy !== 0);
}

function setCollapsed(reg, on) {
  reg.collapsed = !!on;
  reg.el.classList.toggle('pm-collapsed', reg.collapsed);
  reg.btn.textContent = reg.collapsed ? '+' : '\u2212';
  reg.btn.setAttribute('aria-expanded', reg.collapsed ? 'false' : 'true');
  reg.btn.title = reg.collapsed ? 'Expand ' + reg.name : 'Minimize ' + reg.name;
  reg.btn.setAttribute('aria-label', reg.btn.title);
  requestAnimationFrame(() => { clampReg(reg); changed(); });
}

let onChange = null;
function changed() { if (onChange) onChange(); window.dispatchEvent(new CustomEvent('fr:panel-layout')); }

// opts: { name, el, head, before } - head is the header element; before is an optional node the toggle goes in front of.
export function registerPanel(opts) {
  const { name, el, head } = opts;
  if (!el || !head) return null;
  const btn = document.createElement('button');
  btn.type = 'button';
  btn.className = 'pm-min';
  btn.textContent = '\u2212';
  btn.title = 'Minimize ' + name;
  btn.setAttribute('aria-label', 'Minimize ' + name);
  btn.setAttribute('aria-expanded', 'true');
  if (opts.before && opts.before.parentNode === head) head.insertBefore(btn, opts.before); else head.appendChild(btn);
  const reg = { name, el, head, btn, dx: 0, dy: 0, collapsed: false };
  regs.push(reg);
  el.classList.add('pm-panel');
  head.classList.add('pm-head');
  head.title = head.title || 'Drag to move, double-click to reset';
  btn.addEventListener('click', (e) => { e.stopPropagation(); setCollapsed(reg, !reg.collapsed); });
  btn.addEventListener('pointerdown', (e) => e.stopPropagation());
  btn.addEventListener('dblclick', (e) => e.stopPropagation());

  let drag = null;
  head.addEventListener('pointerdown', (e) => {
    if (!isDesktop() || e.button !== 0) return;
    if (e.target.closest && e.target.closest('button, a, input, select')) return;
    drag = { id: e.pointerId, sx: e.clientX, sy: e.clientY, dx: reg.dx, dy: reg.dy };
    try { head.setPointerCapture(e.pointerId); } catch (_) { /* ignore */ }
    el.classList.add('pm-dragging');
    e.preventDefault();
  });
  head.addEventListener('pointermove', (e) => {
    if (!drag || e.pointerId !== drag.id) return;
    setOffset(reg, drag.dx + (e.clientX - drag.sx), drag.dy + (e.clientY - drag.sy));
    clampReg(reg);
    changed();
  });
  const end = (e) => {
    if (!drag || e.pointerId !== drag.id) return;
    drag = null;
    el.classList.remove('pm-dragging');
    try { head.releasePointerCapture(e.pointerId); } catch (_) { /* ignore */ }
    changed();
  };
  head.addEventListener('pointerup', end);
  head.addEventListener('pointercancel', end);
  head.addEventListener('dblclick', (e) => {
    if (!isDesktop()) return;
    if (e.target.closest && e.target.closest('button, a, input, select')) return;
    setOffset(reg, 0, 0);
    changed();
  });
  return reg;
}

export function reclampAll() { for (const g of regs) clampReg(g); }
// Drag offsets only (used when the window shrinks to the phone layout).
function resetOffsets() { for (const g of regs) setOffset(g, 0, 0); }
// RESET PANELS: every panel back to its docked spot AND expanded.
export function resetAll() {
  for (const g of regs) { setOffset(g, 0, 0); if (g.collapsed) setCollapsed(g, false); }
  changed();
}
export const resetAllPanels = resetAll;
// True when any panel was dragged away from its docked spot or minimized.
export function hasModifiedPanels() { return regs.some((g) => g.dx !== 0 || g.dy !== 0 || g.collapsed); }
export function panelState(name) {
  const g = regs.find((x) => x.name === name);
  return g ? { dx: g.dx, dy: g.dy, collapsed: g.collapsed } : null;
}
export function setPanelCollapsed(name, on) {
  const g = regs.find((x) => x.name === name);
  if (g) setCollapsed(g, on);
}
export function setPanelsChangeHandler(fn) { onChange = fn; }

if (typeof window !== 'undefined') {
  window.addEventListener('resize', () => { if (isDesktop()) reclampAll(); else if (!inSplit()) resetOffsets(); });
}
