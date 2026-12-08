'use strict';
// MedGas 2 keeps its projects, packages and key in its own data folder. Electron derives that folder from the product
// name, so the folder is separate as long as the name differs and nothing in the main process redirects it.
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');
const main = fs.readFileSync(path.join(__dirname, '..', 'main.js'), 'utf8');

test('the data folder comes from the product name, which is not the first application\'s', () => {
  assert.notEqual(require('../package.json').productName, 'MedGas');
  assert.match(main, /const dataDir = \(\) => \(process\.env\.MEDGAS_DATA_DIR \|\| app\.getPath\('userData'\)\);/);
});
test('nothing redirects the data folder or renames the application at run time', () => {
  assert.ok(!/app\.setName\(|app\.setPath\(\s*'userData'/.test(main));
});
test('the Windows installer prepares the engine in the same data folder the application reads', () => {
  const iss = fs.readFileSync(path.join(__dirname, '..', 'build', 'windows', 'medgas.iss'), 'utf8');
  assert.match(iss, /\{userappdata\}\\MedGas 2\\bundles/);
  assert.ok(!/\{userappdata\}\\MedGas\\/.test(iss));
});
