// A small stand-in for the browser DOM, enough to run viewer/hud.js and the label code of
// viewer/globe.js under node and read back the text a viewer user is shown (round 26, critic 3 M1).
// Elements keep their own text, title, class, hidden flag, style and children; innerHTML is kept as a
// string, and querySelector / querySelectorAll hand out one stub element per class found in it.

class ClassList {
  constructor(el) { this.el = el; }
  _set() { return new Set(String(this.el.className || '').split(/\s+/).filter(Boolean)); }
  _put(s) { this.el.className = [...s].join(' '); }
  add(...c) { const s = this._set(); c.forEach((x) => s.add(x)); this._put(s); }
  remove(...c) { const s = this._set(); c.forEach((x) => s.delete(x)); this._put(s); }
  contains(c) { return this._set().has(c); }
  toggle(c, on) {
    const s = this._set();
    const want = on === undefined ? !s.has(c) : !!on;
    if (want) s.add(c); else s.delete(c);
    this._put(s);
    return want;
  }
}

export class El {
  constructor(tag, doc) {
    this.tagName = String(tag || 'div').toUpperCase();
    this.ownerDocument = doc;
    this.id = '';
    this.className = '';
    this.title = '';
    this.hidden = false;
    this.value = '';
    this.type = '';
    this.textContent = '';
    this.children = [];
    this.parentNode = null;
    this.attrs = {};
    this.listeners = {};
    this.style = { setProperty(k, v) { this[k] = v; } };
    this.classList = new ClassList(this);
    this._html = '';
    this._q = {};
    this.clientWidth = 1000;
    this.clientHeight = 600;
    this.offsetWidth = 60;
    this.offsetHeight = 16;
    this.width = 64;
    this.height = 64;
  }
  set innerHTML(h) { this._html = String(h); this.children = []; this._q = {}; this.textContent = ''; }
  get innerHTML() { return this._html + this.children.map((c) => c.outerHTML).join(''); }
  get outerHTML() {
    const inner = this._html || this.textContent || '';
    return '<' + this.tagName.toLowerCase() + ' class="' + this.className + '">' + inner +
      this.children.map((c) => c.outerHTML).join('') + '</' + this.tagName.toLowerCase() + '>';
  }
  appendChild(c) { if (c.parentNode) c.parentNode.removeChild(c); c.parentNode = this; this.children.push(c); return c; }
  removeChild(c) { const i = this.children.indexOf(c); if (i >= 0) this.children.splice(i, 1); c.parentNode = null; return c; }
  insertAdjacentElement(where, c) { this.afterEnd = c; c.parentNode = this.parentNode; return c; }
  setAttribute(k, v) { this.attrs[k] = String(v); }
  getAttribute(k) { return this.attrs[k] == null ? null : this.attrs[k]; }
  addEventListener(k, f) { (this.listeners[k] = this.listeners[k] || []).push(f); }
  removeEventListener() {}
  setPointerCapture() {}
  releasePointerCapture() {}
  focus() {}
  blur() {}
  closest() { return null; }
  getBoundingClientRect() { return { left: 0, top: 0, right: 1000, bottom: 40, width: 1000, height: 40 }; }
  getContext() { const ctx = { createImageData: (w, h) => ({ data: new Uint8ClampedArray((w||64)*(h||64)*4), width: w||64, height: h||64 }), getImageData: (x,y,w,h) => ({ data: new Uint8ClampedArray((w||64)*(h||64)*4) }), measureText: (s) => ({ width: String(s||'').length * 7 }) }; return new Proxy(ctx, { get: (t, k) => (k in t ? t[k] : () => ({ addColorStop() {} })), set: (t, k, v) => { t[k] = v; return true; } }); }
  _count(sel) {
    const m = /^\.([\w-]+)$/.exec(sel);
    if (m) return (this._html.match(new RegExp('class="(?:[^"]*\\s)?' + m[1] + '(?:\\s[^"]*)?"', 'g')) || []).length;
    return (this._html.match(new RegExp('<' + sel + '[\\s>]', 'g')) || []).length;
  }
  querySelectorAll(sel) {
    const key = 'all:' + sel;
    if (!this._q[key]) {
      this._q[key] = [];
      for (let i = 0; i < this._count(sel); i++) this._q[key].push(new El('div', this.ownerDocument));
    }
    return this._q[key];
  }
  querySelector(sel) { const a = this.querySelectorAll(sel); return a.length ? a[0] : new El('div', this.ownerDocument); }
}

export function installDom() {
  const byId = {};
  const doc = {
    title: '',
    byId,
    getElementById(id) { if (!byId[id]) { byId[id] = new El('div', doc); byId[id].id = id; } return byId[id]; },
    createElement(tag) { return new El(tag, doc); },
    addEventListener() {},
    body: null,
  };
  doc.body = new El('body', doc);
  globalThis.document = doc;
  globalThis.window = { innerWidth: 1600, innerHeight: 900, devicePixelRatio: 1, addEventListener() {} };
  globalThis.location = { search: '' };
  globalThis.requestAnimationFrame = () => 0;
  return doc;
}
