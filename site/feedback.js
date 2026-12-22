// flightreplay viewer - Report Accuracy form (BH-71): a compact inline form for timestamped viewer feedback.
// One small module shared by the Source Proof panel and the REPLAY COMPLETE card. It posts JSON to /api/feedback
// (a Cloudflare Pages Function that writes to D1). No cookies, no login, nothing stored in the browser.

export const FEEDBACK_CATEGORIES = [
  ['spot_on', 'Looks spot on'],
  ['telemetry', 'Telemetry mismatch'],
  ['staging', 'Staging / separation'],
  ['camera', 'Camera angle'],
  ['sync', 'Sync off'],
];
export const INTENTIONAL_NOTE = 'Intentional differences: dual-stage webcast splits use GLOBE to frame both stages, and ALT x6 scales altitude visually while HUD numbers stay real km.';
const ISSUE_URL = 'https://github.com/egnaro9/flight-replay/issues/new';

const mk = (tag, cls, text) => {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text != null) e.textContent = text;
  return e;
};
const pad2 = (n) => (n < 10 ? '0' : '') + n;
export function fmtMissionT(t) {
  if (!isFinite(t)) return 'T+00:00:00';
  const neg = t < 0;
  const s = neg ? Math.ceil(-t) : Math.floor(t);
  return 'T' + (neg && s > 0 ? '-' : '+') + pad2(Math.floor(s / 3600)) + ':' + pad2(Math.floor((s % 3600) / 60)) + ':' + pad2(s % 60);
}
const fmtSync = (v) => (v >= 0 ? '+' : '-') + Math.abs(isFinite(v) ? v : 0).toFixed(2) + ' s';

// opts.getContext() -> { flight_id, mission_t, cam_mode, sync_offset }
export function createFeedback(opts) {
  const getContext = opts.getContext;
  const root = mk('div', 'fb-form');
  root.hidden = true;
  root.setAttribute('role', 'group');
  root.setAttribute('aria-label', 'Report accuracy');
  const S = { cat: null, ctx: null, frozen: false, sent: false, busy: false };

  const ctxLine = mk('div', 'fb-ctx');
  const intent = mk('p', 'fb-intent', INTENTIONAL_NOTE);
  const pills = mk('div', 'fb-pills');
  pills.setAttribute('role', 'radiogroup');
  pills.setAttribute('aria-label', 'What did you notice?');
  const pillBtns = FEEDBACK_CATEGORIES.map(([key, label]) => {
    const b = mk('button', 'btn fb-pill', label);
    b.type = 'button'; b.dataset.cat = key;
    b.setAttribute('role', 'radio'); b.setAttribute('aria-checked', 'false');
    b.addEventListener('click', () => pick(key));
    pills.append(b);
    return b;
  });
  const note = mk('textarea', 'fb-note');
  note.maxLength = 500; note.rows = 2;
  note.placeholder = 'Optional detail (what looked off or great?)';
  note.setAttribute('aria-label', 'Optional detail');
  const hp = mk('input', 'fb-hp');
  hp.type = 'text'; hp.name = 'website'; hp.tabIndex = -1; hp.autocomplete = 'off'; hp.setAttribute('aria-hidden', 'true');
  const row = mk('div', 'fb-row');
  const send = mk('button', 'btn fb-send', 'SEND FEEDBACK');
  send.type = 'button'; send.disabled = true;
  const issue = mk('a', 'fb-issue', 'Open GitHub issue');
  issue.target = '_blank'; issue.rel = 'noopener noreferrer';
  const closeB = mk('button', 'btn fb-cancel', 'CLOSE');
  closeB.type = 'button';
  row.append(send, issue, closeB);
  const status = mk('div', 'fb-status');
  status.setAttribute('role', 'status'); status.setAttribute('aria-live', 'polite');
  root.append(ctxLine, intent, pills, note, hp, row, status);

  function snap() {
    let c = {};
    try { c = getContext() || {}; } catch (e) { c = {}; }
    return {
      flight_id: String(c.flight_id || 'unknown').slice(0, 80),
      mission_t: isFinite(c.mission_t) ? Math.round(c.mission_t * 100) / 100 : 0,
      cam_mode: String(c.cam_mode || 'unknown').slice(0, 32),
      sync_offset: isFinite(c.sync_offset) ? Math.round(c.sync_offset * 100) / 100 : 0,
    };
  }
  function ctxText(c) { return c.flight_id + ' | ' + fmtMissionT(c.mission_t) + ' | ' + String(c.cam_mode).toUpperCase() + ' | sync ' + fmtSync(c.sync_offset); }
  function paintCtx() {
    const t = ctxText(S.ctx);
    if (ctxLine.textContent !== t) ctxLine.textContent = t;
    paintIssue();
  }
  function catLabel() { const f = FEEDBACK_CATEGORIES.find((x) => x[0] === S.cat); return f ? f[1] : 'Other'; }
  function paintIssue() {
    const c = S.ctx;
    const title = 'Accuracy report: ' + c.flight_id + ' at ' + fmtMissionT(c.mission_t) + (S.cat ? ' (' + catLabel() + ')' : '');
    const body = 'Flight: ' + c.flight_id + '\nMission time: ' + fmtMissionT(c.mission_t) + '\nCamera: ' + String(c.cam_mode).toUpperCase() +
      '\nSync offset: ' + fmtSync(c.sync_offset) + '\nCategory: ' + (S.cat ? catLabel() : '(pick one)') + '\n\nDetail:\n' + note.value.trim().slice(0, 500) + '\n';
    issue.href = ISSUE_URL + '?title=' + encodeURIComponent(title) + '&body=' + encodeURIComponent(body);
  }
  function pick(key) {
    if (S.sent) return;
    S.cat = key; S.frozen = true;   // the replay time is fixed the moment you say what you saw
    for (const b of pillBtns) { const on = b.dataset.cat === key; b.classList.toggle('on', on); b.setAttribute('aria-checked', on ? 'true' : 'false'); }
    send.disabled = S.busy;
    paintCtx();
  }
  function reset() {
    S.cat = null; S.frozen = false; S.sent = false; S.busy = false;
    for (const b of pillBtns) { b.classList.remove('on'); b.setAttribute('aria-checked', 'false'); }
    note.value = ''; hp.value = '';
    send.disabled = true; send.textContent = 'SEND FEEDBACK';
    status.textContent = ''; status.className = 'fb-status';
    root.classList.remove('fb-sent');
    S.ctx = snap(); paintCtx();
  }
  function open() { if (!root.hidden) return; reset(); root.hidden = false; if (opts.onToggle) opts.onToggle(true); }
  function close() { if (root.hidden) return; root.hidden = true; if (opts.onToggle) opts.onToggle(false); }
  function toggle() { if (root.hidden) open(); else close(); }
  // keep the context line live until a category is chosen
  function refresh() { if (root.hidden || S.frozen || S.sent) return; S.ctx = snap(); paintCtx(); }

  async function submit() {
    if (!S.cat || S.busy || S.sent) return;
    S.busy = true; send.disabled = true; send.textContent = 'SENDING...';
    status.className = 'fb-status'; status.textContent = '';
    const c = S.ctx;
    const payload = Object.assign({}, c, {
      category: S.cat, note: note.value.trim().slice(0, 500), viewport: window.innerWidth + 'x' + window.innerHeight, website: hp.value,
    });
    try {
      const r = await fetch('/api/feedback', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify(payload) });
      if (r.status === 201 || r.status === 200) {
        S.sent = true; root.classList.add('fb-sent');
        status.className = 'fb-status ok';
        status.textContent = 'Thanks, logged at ' + fmtMissionT(c.mission_t) + '.';
        send.textContent = 'SENT';
      } else if (r.status === 429) {
        status.className = 'fb-status err';
        status.textContent = 'Too many reports from this connection this hour. Please try again later, or open a GitHub issue.';
        send.textContent = 'SEND FEEDBACK'; send.disabled = false;
      } else {
        status.className = 'fb-status err';
        status.textContent = 'Could not send (HTTP ' + r.status + '). You can open a GitHub issue instead.';
        send.textContent = 'SEND FEEDBACK'; send.disabled = false;
      }
    } catch (e) {
      status.className = 'fb-status err';
      status.textContent = 'Could not reach the server. You can open a GitHub issue instead.';
      send.textContent = 'SEND FEEDBACK'; send.disabled = false;
    }
    S.busy = false;
    if (S.sent) send.disabled = true;
  }

  send.addEventListener('click', submit);
  closeB.addEventListener('click', close);
  note.addEventListener('input', paintIssue);
  // typing or pressing keys in the form must never reach the viewer's shortcuts (space, G, V, R ...)
  root.addEventListener('keydown', (e) => { e.stopPropagation(); if (e.key === 'Escape') { close(); if (opts.onEscape) opts.onEscape(); } });
  root.addEventListener('keyup', (e) => e.stopPropagation());
  root.addEventListener('click', (e) => e.stopPropagation());
  root.addEventListener('pointerdown', (e) => e.stopPropagation());

  return { root, open, close, toggle, refresh, isOpen: () => !root.hidden,
    state: () => ({ open: !root.hidden, cat: S.cat, sent: S.sent, ctx: ctxLine.textContent, frozen: S.frozen }) };
}
