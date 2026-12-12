'use strict';
// A small stand-in for the browser page, enough to build the renderer's views under `node --test` (no jsdom in this
// repository): elements with attributes, children, classes, text and listeners; canvas, observers and timers as no-ops.
// Not a test file itself (the runner picks *.test.js only).
const fs = require('fs');
const path = require('path');
const vm = require('vm');

class Node0 {
  constructor(tag) { this.tagName = String(tag).toUpperCase(); this.nodeType = 1; this.children = []; this.attrs = {}; this.listeners = {}; this.style = { cssText: '' }; this.dataset = {}; this.className = ''; this.value = ''; this._text = ''; }
  setAttribute(k, v) { this.attrs[k] = String(v); if (k.startsWith('data-')) this.dataset[k.slice(5)] = String(v); if (k === 'class') this.className = String(v); }
  getAttribute(k) { return k in this.attrs ? this.attrs[k] : null; }
  removeAttribute(k) { delete this.attrs[k]; }
  addEventListener(t, f) { (this.listeners[t] = this.listeners[t] || []).push(f); }
  // as the browser does: anything that is not a node becomes a text node of its string form (null -> "null",
  // an array holding an element -> "[object HTMLSpanElement]"), so a view that passes such a thing shows it here too
  append(...kids) { for (const k of kids) this.children.push(k && typeof k === 'object' && k.nodeType ? k : text(Array.isArray(k) ? k.map((x) => (x && x.nodeType === 1 ? '[object HTMLElement]' : String(x))).join(',') : String(k))); }
  replaceChildren(...kids) { this.children = []; this.append(...kids); }
  remove() {}
  get classList() {
    const self = this, list = () => self.className.split(/\s+/).filter(Boolean);
    return { contains: (c) => list().includes(c), add: (c) => { if (!list().includes(c)) self.className = list().concat(c).join(' '); },
      remove: (c) => { self.className = list().filter((x) => x !== c).join(' '); },
      toggle: (c, on) => { const has = list().includes(c); const want = on === undefined ? !has : !!on; if (want && !has) self.classList.add(c); if (!want && has) self.classList.remove(c); return want; } };
  }
  get textContent() { return this._text + this.children.map((c) => c.textContent).join(''); }
  set textContent(v) { this.children = []; this._text = String(v); }
  getContext() { return new Proxy({}, { get: () => () => ({ addColorStop() {} }) }); }
  getBoundingClientRect() { return { width: 600, height: 120 }; }
  // all descendants with a class (enough for the assertions here)
  byClass(c) { const out = []; const walk = (n) => { for (const k of n.children || []) { if (k.classList && k.classList.contains(c)) out.push(k); walk(k); } }; walk(this); return out; }
  byTag(t) { const out = []; const T = t.toUpperCase(); const walk = (n) => { for (const k of n.children || []) { if (k.tagName === T) out.push(k); walk(k); } }; walk(this); return out; }
  dispatch(type) { for (const f of this.listeners[type] || []) f({ type, target: this, currentTarget: this, preventDefault() {}, stopPropagation() {} }); }
  querySelectorAll(sel) { return sel.startsWith('.') ? this.byClass(sel.slice(1)) : []; }
  querySelector(sel) { const cls = sel.split('.').filter(Boolean); return sel.startsWith('.') ? this.byClass(cls[0]).find((n) => cls.every((c) => n.classList.contains(c))) || null : null; }
  scrollIntoView() {}
  focus() {}
}
function text(s) { return { nodeType: 3, textContent: String(s), children: [] }; }

function page(lang) {
  const store = { 'medgas.lang': lang || 'ar' };
  const document = { createElement: (t) => new Node0(t), createElementNS: (ns, t) => new Node0(t), createTextNode: text, getElementById: () => null, querySelectorAll: () => [], querySelector: () => null,
    documentElement: {}, addEventListener() {} };
  const win = {
    document, localStorage: { getItem: (k) => (k in store ? store[k] : null), setItem: (k, v) => { store[k] = String(v); } },
    matchMedia: () => ({ matches: true }), ResizeObserver: class { observe() {} disconnect() {} },
    performance: { now: () => 0 }, requestAnimationFrame: () => 0, cancelAnimationFrame() {}, setInterval: () => 0, clearInterval() {}, setTimeout: () => 0, clearTimeout() {},
    devicePixelRatio: 1, console,
    MGHeart: { BPM: 60, pref: { volume: 0.5, muted: false }, set() {}, isRunning: () => false, beat() {} },
  };
  win.window = win; win.globalThis = win;
  const ctx = vm.createContext(win);
  const load = (f) => vm.runInContext(fs.readFileSync(path.join(__dirname, '..', 'renderer', f), 'utf8'), ctx, { filename: f });
  load('inputs.js');
  // the renderer's DOM helper (app.js), the same rules
  function h(tag, attrs, ...kids) {
    const e = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs || {})) {
      if (v === null || v === undefined || v === false) continue;
      if (k === 'class') e.className = v;
      else if (k.startsWith('on')) e.addEventListener(k.slice(2), v);
      else if (k === 'value') e.value = v;
      else if (k === 'style') e.style.cssText = v;
      else e.setAttribute(k, v === true ? '' : v);
    }
    for (const kid of kids.flat()) if (kid !== null && kid !== undefined && kid !== false) e.append(kid.nodeType ? kid : text(kid));
    return e;
  }
  return { win, load, h, Node: Node0 };
}

module.exports = { page };
