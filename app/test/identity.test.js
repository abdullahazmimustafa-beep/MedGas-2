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
    // update-mac.command may read the first application's stage ("$WORK/dmg/MedGas.app") to convert it, nothing else
    const stray = s.split('\n').filter((l) => /MedGas\.app/.test(l) && !/"\$WORK\/dmg\/MedGas\.app"/.test(l));
    assert.deepStrictEqual(stray, [], f + ': app bundle name');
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
  for (const installer of Object.values(u.app.installers || {})) {
    assert.match(installer.asset, /^MedGas2[-.]/);
    assert.match(installer.sha256, /^[0-9a-f]{64}$/);
    assert.equal(installer.version, u.app.latest);
  }
});
test('build scripts quote every path that holds the spaced name "MedGas 2"', () => {
  for (const f of ['build/assemble-mac.sh', 'build/build-mac.command', 'build/update-mac.command']) {
    read(f).split('\n').forEach((line, i) => {
      if (line.trim().startsWith('#')) return;
      let at = line.indexOf('MedGas 2');
      while (at >= 0) {
        const before = line.slice(0, at);
        const quoted = (before.split('"').length - 1) % 2 === 1 || (before.split("'").length - 1) % 2 === 1;
        assert.ok(quoted, `${f}:${i + 1} unquoted "MedGas 2": ${line.trim()}`);
        at = line.indexOf('MedGas 2', at + 1);
      }
    });
  }
});
test('the icon is MedGas 2\'s own, not the first application\'s', () => {
  const crypto = require('node:crypto');
  const h = (f) => crypto.createHash('sha256').update(fs.readFileSync(path.join(__dirname, '..', f))).digest('hex');
  assert.notEqual(h('build/icon/medgas.icns'), '57f729c414be32349f8f6e16ab2dab718ea8e94b055ab773773fc556d3445756');
  assert.match(read('build/icon/medgas-icon.svg'), /MedGas 2/);
});
