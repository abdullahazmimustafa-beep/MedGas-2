'use strict';
// The language switch must reload through the main process: the window cancels every navigation the page starts
// itself (will-navigate), and location.reload() is one of them.
const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const path = require('path');
const vm = require('vm');

function load(root) {
  const src = fs.readFileSync(path.join(__dirname, '..', 'renderer', 'i18n.js'), 'utf8');
  vm.runInNewContext(src, { window: root, globalThis: root });
  return root;
}
function fakeRoot() {
  const store = {};
  const calls = [];
  return { calls, store,
    localStorage: { getItem: (k) => (k in store ? store[k] : null), setItem: (k, v) => { store[k] = String(v); } },
    location: { reload: () => calls.push('location.reload') },
    medgas: { reloadWindow: () => { calls.push('main.reload'); return Promise.resolve(); } } };
}

test('switching language saves it and reloads through the main process', () => {
  const r = load(fakeRoot());
  r.MGLang.set('en');
  assert.strictEqual(r.store['medgas.lang'], 'en');
  assert.deepStrictEqual(r.calls, ['main.reload']);
});

test('without the bridge (plain browser) it falls back to location.reload', () => {
  const root = fakeRoot(); delete root.medgas;
  const r = load(root);
  r.MGLang.set('ar');
  assert.strictEqual(r.store['medgas.lang'], 'ar');
  assert.deepStrictEqual(r.calls, ['location.reload']);
});

test('the main process reloads the window itself, not via a page navigation', () => {
  const main = fs.readFileSync(path.join(__dirname, '..', 'main.js'), 'utf8');
  assert.match(main, /ipcMain\.handle\('window:reload'[\s\S]{0,120}webContents\.reload\(\)/);
  const preload = fs.readFileSync(path.join(__dirname, '..', 'preload.js'), 'utf8');
  assert.match(preload, /reloadWindow:\s*call\('window:reload'\)/);
});
