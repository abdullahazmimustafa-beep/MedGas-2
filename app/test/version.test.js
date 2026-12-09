'use strict';
// Fix round 1 (integration tester): the update check must rank a release above its pre-releases.
const test = require('node:test');
const assert = require('node:assert');
const { newer, compare } = require('../lib/version.js');

test('a release is newer than its pre-releases, and pre-releases order by their numbers', () => {
  assert.ok(newer('2.0.0', '2.0.0-alpha.4'));
  assert.ok(!newer('2.0.0-alpha.4', '2.0.0'));
  assert.ok(newer('2.0.0-alpha.4', '2.0.0-alpha.3'));
  assert.ok(newer('2.0.0-alpha.10', '2.0.0-alpha.9'));
  assert.ok(newer('2.0.0-beta.1', '2.0.0-alpha.9'));
  assert.ok(newer('2.0.1-alpha.1', '2.0.0'));
  assert.ok(!newer('2.0.0', '2.0.0'));
  assert.strictEqual(compare('2.0.0-alpha', '2.0.0-alpha.1'), -1);
});

test('plain dotted versions keep their order (bundles, min_app)', () => {
  assert.ok(newer('4.1', '4.0'));
  assert.ok(newer('0.3.10', '0.3.9'));
  assert.ok(!newer('0.3.0', '0.3'));
  assert.ok(newer('2.0.0-alpha.4', '0.3.0'));
});

test('a leading v and build metadata are ignored', () => {
  assert.strictEqual(compare('v2.0.0', '2.0.0'), 0);
  assert.strictEqual(compare('2.0.0-alpha.4+build.7', '2.0.0-alpha.4'), 0);
  assert.ok(newer('v2.0.0+exp.sha.5114f85', 'v2.0.0-alpha.4'));
});

test('main.js uses this comparison', () => {
  const main = require('fs').readFileSync(require('path').join(__dirname, '..', 'main.js'), 'utf8');
  assert.match(main, /require\('\.\/lib\/version'\)/);
  assert.ok(!/^function newer\(/m.test(main));
});
