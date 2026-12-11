'use strict';
// Integration test of 136f68a: with no default saved, a clean install opened New project on engine 5.0 and every project
// page said "next run uses engine 5.0", even a 4.1 project. The default is the newest engine the feed does not mark
// experimental; a project keeps the engine it was created with; engine 5.0 chosen explicitly still runs legend mode.
const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const path = require('path');
const vm = require('vm');
const E = require('../renderer/engines.js');

const feed = JSON.parse(fs.readFileSync(path.join(__dirname, '..', '..', 'updates.json'), 'utf8'));
const installed = [{ name: 'medgas-architect', version: '4.1', asks: true, legend: false }, { name: 'medgas-architect', version: '5.0', asks: true, legend: true }];

test('the feed marks engine 5.0 experimental, with a note, and no other engine', () => {
  const e5 = feed.bundles.find((b) => b.name === 'medgas-architect' && b.version === '5.0');
  assert.strictEqual(e5.experimental, true);
  assert.ok(String(e5.experimental_note || '').length > 20);
  for (const b of feed.bundles.filter((x) => x !== e5)) assert.notStrictEqual(b.experimental, true, `${b.name} ${b.version}`);
});

test('clean data folder, both engines installed: the default engine is 4.1', () => {
  const list = E.withFlags(installed, E.flagsFromFeed(feed));
  assert.strictEqual(E.pickDefault(list, null).version, '4.1');
  assert.strictEqual(E.pickDefault(list, undefined).version, '4.1');
  // the old rule (last installed) gave 5.0
  assert.strictEqual(list[list.length - 1].version, '5.0');
  // a default the engineer saved is kept, even an experimental one
  assert.strictEqual(E.pickDefault(list, { name: 'medgas-architect', version: '5.0' }).version, '5.0');
  // with only experimental engines installed there is still an engine to run
  assert.strictEqual(E.pickDefault(list.filter((b) => b.version === '5.0'), null).version, '5.0');
  // without any feed flags read yet, nothing is experimental: the newest installed
  assert.strictEqual(E.pickDefault(E.withFlags(installed, {}), null).version, '5.0');
});

test('a project keeps the engine it was created with', () => {
  const list = E.withFlags(installed, E.flagsFromFeed(feed));
  const saved5 = { name: 'medgas-architect', version: '5.0' };
  assert.strictEqual(E.engineFor({ bundle: { name: 'medgas-architect', version: '4.1' } }, list, saved5).version, '4.1');
  assert.strictEqual(E.engineFor({ bundle: { name: 'medgas-architect', version: '5.0' }, mode: 'legend' }, list, null).version, '5.0');
  // a project made before the app recorded its engine: the engine of its first run
  const old = { runs: [{ id: 'R2', meta: { bundle: { name: 'medgas-architect', version: '5.0' } } }, { id: 'R1', meta: { bundle: { name: 'medgas-architect', version: '4.1' } } }] };
  assert.strictEqual(E.engineFor(old, list, saved5).version, '4.1');
  // its engine no longer installed: the default, and the project's own engine is reported missing
  assert.strictEqual(E.projectEngine({ bundle: { name: 'medgas-architect', version: '3.9' } }, list).missing, true);
  assert.strictEqual(E.engineFor({ bundle: { name: 'medgas-architect', version: '3.9' } }, list, null).version, '4.1');
  assert.strictEqual(E.engineFor({}, list, null).version, '4.1');
});

const src = (f) => fs.readFileSync(path.join(__dirname, '..', f), 'utf8');
test('the pages use these rules: the app default, the project header and its runs', () => {
  const app = src('renderer/app.js');
  assert.match(app, /MGEngines\.pickDefault\(list, d\)/);
  assert.ok(!/\|\| list\[list\.length - 1\] \|\| null/.test(app), 'the default still falls back to the last installed engine');
  const proj = src('renderer/project.js');
  assert.ok(!/C\.defaultBundle\(\)\.version/.test(proj), 'the project header still names the app default');
  assert.match(proj, /engineFor\(p\)/);
  assert.match(src('renderer/index.html'), /<script src="engines\.js"><\/script>[\s\S]*<script src="app\.js">/);
  const main = src('main.js');
  assert.match(main, /flagsFromFeed\(feed\)/);
  assert.match(main, /withFlags\(/);
  const np = src('renderer/newproject.js');
  assert.match(np, /bundle: \{ name: 'medgas-architect', version: bundle\.value \}/);   // the project records its engine
});

test('engine 5.0 chosen explicitly on New project still creates a legend project; 4.1 does not', async () => {
  const calls = [];
  const opts = await newProjectStart('5.0', calls);
  assert.strictEqual(opts.def, '4.1');
  assert.strictEqual(calls[0].mode, 'legend');
  assert.deepStrictEqual(JSON.parse(JSON.stringify(calls[0].bundle)), { name: 'medgas-architect', version: '5.0' });
  assert.strictEqual(calls[1].bundleVersion, '5.0');
  const calls41 = [];
  await newProjectStart('4.1', calls41);
  assert.strictEqual(calls41[0].mode, undefined);
  assert.deepStrictEqual(JSON.parse(JSON.stringify(calls41[0].bundle)), { name: 'medgas-architect', version: '4.1' });
});

test('the engine list says 5.0 is experimental, in both languages', () => {
  const root = { localStorage: { getItem: () => 'en', setItem() {} } };
  vm.runInNewContext(src('renderer/i18n.js'), { window: root, globalThis: root });
  assert.strictEqual(root.tr('تجريبي — يعمل على رسمات القوالب الثابتة'), 'experimental — for drawings with the standard blocks');
  assert.match(src('renderer/newproject.js'), /b\.experimental \? ' · ' \+ tr\('تجريبي — يعمل على رسمات القوالب الثابتة'\)/);
  assert.match(src('renderer/project.js'), /b\.experimental \? ' · ' \+ tr\('تجريبي — يعمل على رسمات القوالب الثابتة'\)/);
});

// Drives the New project page in the fake page: picks the engine, clicks start, records the api calls.
async function newProjectStart(version, calls) {
  const { page } = require('./fakedom.js');
  const p = page('ar');
  for (const f of ['i18n.js', 'rules-ar.js', 'rules-en.js', 'steps.js', 'stages.js', 'engines.js', 'newproject.js']) p.load(f);
  const list = E.withFlags(installed, E.flagsFromFeed(feed));
  const state = { draft: { drawing: '/x/a.dxf', unit: 'm', name: 'a' }, bundles: list, settings: { hasKey: false }, info: { units: ['mm', 'cm', 'm'], memoryGb: 16 } };
  const api = { createProject: async (o) => { calls.push(o); return { ok: true, project: { id: 'P1' } }; }, startJob: async (o) => { calls.push(o); return { ok: true, runId: 'R1' }; } };
  const view = p.h('div', {});
  p.win.viewNewProject({ h: p.h, api, state, go() {}, toast() {}, errText: String, ERR: {}, view, architect: () => list, defaultBundle: () => E.pickDefault(list, null) });
  const sel = view.byTag('select')[0];
  const opts = sel.children.filter((o) => o.attrs && 'selected' in o.attrs).map((o) => o.value);
  sel.value = version; sel.dispatch('change');
  view.byClass('np-go')[0].dispatch('click');
  await new Promise((r) => setImmediate(r)); await new Promise((r) => setImmediate(r));
  return { def: opts[0] };
}
