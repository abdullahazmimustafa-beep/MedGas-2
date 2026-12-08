'use strict';
// MedGas 2 is installed beside the first application: its own name, identifiers, data folder and update feed.
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');
const read = (f) => fs.readFileSync(path.join(__dirname, '..', f), 'utf8');

test('package identity', () => {
  const p = require('../package.json');
  assert.equal(p.name, 'medgas-2');
  assert.equal(p.productName, 'MedGas 2');
  assert.match(p.version, /^2\./);
});
test('update feed is this repository', () => {
  assert.match(read('main.js'), /UPDATE_REPO = 'abdullahazmimustafa-beep\/MedGas-2'/);
});
test('window and page carry the new name', () => {
  assert.match(read('main.js'), /title: 'MedGas 2'/);
  assert.match(read('renderer/index.html'), /<title>MedGas 2<\/title>/);
});
test('no build file keeps the first application identifiers', () => {
  for (const f of ['build/assemble-mac.sh', 'build/build-mac.command', 'build/update-mac.command', 'build/windows/medgas.iss', '../.github/workflows/windows.yml']) {
    const s = read(f);
    assert.ok(!s.includes('iq.medgas.desktop'), f + ': bundle identifier');
    assert.ok(!s.includes('6D1C2B7E-4A0F-4E59-9B1A-2F6E8C0D9A41'), f + ': Windows AppId');
    assert.ok(!/Programs\\MedGas\\/.test(s) && !/Programs\\MedGas$/m.test(s), f + ': install folder');
    assert.ok(!/MedGas\.app/.test(s), f + ': app bundle name');
    assert.ok(!/MedGasBuild\b/.test(s), f + ': build cache folder');
  }
});
test('the Windows build does not start by itself', () => {
  const s = read('../.github/workflows/windows.yml');
  assert.ok(!/^\s+push:/m.test(s));
});
test('update feed offers no installer of the first application', () => {
  const u = JSON.parse(read('../updates.json'));
  assert.match(u.app.latest, /^2\./);
  assert.equal(u.app.installers, undefined);
});
