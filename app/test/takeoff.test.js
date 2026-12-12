'use strict';
// The calculation-only button (kind "takeoff"): request checks, the engine and helper it uses, the spec it writes.
// The takeoff is outside the five steps of a project.
const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const path = require('path');
const T = require('../lib/takeoff.js');

const B = (name, version) => ({ name, version, dir: `/b/${name}/${version}` });

test('a takeoff needs a DXF that exists and a unit; answers are optional but must be a JSON file that exists', () => {
  const exists = (f) => ['/d/a.dxf', '/d/ans.json'].includes(f);
  assert.deepStrictEqual(T.checkRequest({ drawing: '/d/a.dxf', unit: 'cm' }, exists), { ok: true });
  assert.deepStrictEqual(T.checkRequest({ drawing: '/d/a.dxf', unit: 'cm', answers: '/d/ans.json' }, exists), { ok: true });
  assert.strictEqual(T.checkRequest({ drawing: '/d/b.dxf', unit: 'cm' }, exists).error, 'dxf');
  assert.strictEqual(T.checkRequest({ drawing: '/d/a.dwg', unit: 'cm' }, exists).error, 'dxf');
  assert.strictEqual(T.checkRequest({ drawing: '/d/a.dxf', unit: 'ft' }, exists).error, 'unit');
  assert.strictEqual(T.checkRequest({ drawing: '/d/a.dxf', unit: 'cm', answers: '/d/none.json' }, exists).error, 'answers');
});

test('the engine is the newest medgas-architect from 4.1, the helper the newest medgas-takeoff', () => {
  const list = [B('medgas-architect', '3.3'), B('medgas-architect', '4.1'), B('medgas-architect', '4.0'), B('medgas-takeoff', '0.1'), B('medgas-recalc', '0.3')];
  assert.strictEqual(T.pickEngine(list).version, '4.1');
  assert.strictEqual(T.pickEngine(list, 'medgas-architect', '4.0'), null);            // the takeoff needs 4.1
  assert.strictEqual(T.pickEngine([B('medgas-architect', '4.0')]), null);
  assert.strictEqual(T.pickHelper(list).version, '0.1');
  assert.strictEqual(T.pickHelper([B('medgas-takeoff', '0.1'), B('medgas-takeoff', '0.10')]).version, '0.10');
  assert.strictEqual(T.pickHelper([B('medgas-architect', '4.1')]), null);
});

test('the spec of a takeoff job', () => {
  const s = T.spec({ drawing: '/d/a.dxf', unit: 'cm', answers: null, engine: B('medgas-architect', '4.1'), helper: B('medgas-takeoff', '0.1'),
    out: '/data/takeoff/R1/out', runId: 'R1', appVersion: '2.0.0-alpha.5' });
  assert.deepStrictEqual(s, { kind: 'takeoff', bundle_dir: '/b/medgas-architect/4.1', helper_dir: '/b/medgas-takeoff/0.1', drawing: '/d/a.dxf',
    out: '/data/takeoff/R1/out', unit: 'cm', answers: null, app_version: '2.0.0-alpha.5', run_id: 'R1' });
});

test('main.js knows the takeoff helper and keeps the other kinds', () => {
  const src = fs.readFileSync(path.join(__dirname, '..', 'main.js'), 'utf8');
  assert.match(src, /const HELPER = \{ repair: 'medgas-repair', edit: 'medgas-recalc', recalc: 'medgas-recalc', takeoff: 'medgas-takeoff' \};/);
  assert.match(src, /\['check', 'questions', 'draw', 'repair', 'edit', 'recalc'\]\.includes\(kind\)/);
  assert.match(src, /if \(kind === 'takeoff'\) return startTakeoff\(/);
});

test('the five steps stay five; the takeoff is a separate entry outside them', () => {
  const steps = require('../renderer/steps.js');
  assert.strictEqual(steps.length, 5);
  assert.deepStrictEqual(steps.map((s) => s.key), ['check', 'questions', 'draw', 'repair', 'edit3']);
  assert.strictEqual(steps.outside.takeoff, 'Calculation only');
  assert.ok(!steps.some((s) => 'takeoff' in s.kinds));
  const S = require('../renderer/stages.js');
  assert.strictEqual(S.STATIONS.length, 5);
  assert.ok(!S.STATIONS.some((x) => x.key === S.stationOf('takeoff')));      // no station of the project takes the takeoff
  assert.strictEqual(JSON.parse(JSON.stringify(steps)).length, 5);
});

test('the app version is 2.0.0-alpha.12 (engine 5.2 pages; visual reading optional), engine 5.0 still needs alpha.7, the takeoff still needs alpha.6, and the feed says what is new', () => {
  const pkg = require('../package.json');
  const feed = JSON.parse(fs.readFileSync(path.join(__dirname, '..', '..', 'updates.json'), 'utf8'));
  assert.strictEqual(pkg.version, '2.0.0-alpha.12');
  assert.strictEqual(feed.app.latest, '2.0.0-alpha.12');
  for (const x of [/engine 5\.2/, /One round of questions/, /at most 25/, /edit stage/, /assumed/]) assert.match(feed.app.notes, x);
  assert.strictEqual(feed.bundles.find((b) => b.name === 'medgas-architect' && b.version === '5.0').min_app, '2.0.0-alpha.7');
  for (const x of [/engine 5\.0/i, /standard blocks/, /corridors only/, /picture questions/, /"What the app learned"/, /sheet frames/, /MG-LABEL/, /COMPLETE or INCOMPLETE/, /not yet proven/]) assert.match(feed.app.notes, x);
  assert.strictEqual(feed.bundles.concat(feed.more_bundles || []).find((b) => b.name === 'medgas-takeoff').min_app, '2.0.0-alpha.6');
  for (const x of [/"Calculation only" button/, /already drawn/, /confirm the gas and diameter of each pipe layer/, /picture questions/, /flow and pressure drop/]) assert.match(feed.app.notes, x);
});

test('the takeoff unit may be "other": a number of metres per drawing unit (the five steps keep mm, cm, m)', () => {
  const yes = () => true;
  assert.deepStrictEqual(T.checkRequest({ drawing: '/d/a.dxf', unit: 0.1 }, yes), { ok: true });
  assert.deepStrictEqual(T.checkRequest({ drawing: '/d/a.dxf', unit: 0.0254 }, yes), { ok: true });
  for (const bad of [0, -1, NaN, Infinity, '0.1', 'dm', null, 1e7]) assert.deepStrictEqual(T.checkRequest({ drawing: '/d/a.dxf', unit: bad }, yes), { ok: false, error: 'unit' });
  assert.deepStrictEqual(T.UNITS, ['mm', 'cm', 'm']);
  assert.match(fs.readFileSync(path.join(__dirname, '..', 'main.js'), 'utf8'), /const UNITS = \['mm', 'cm', 'm'\];/);
  assert.strictEqual(T.unitLabel(0.1), '0.1 m');
  assert.strictEqual(T.unitLabel('cm'), 'cm');
  assert.deepStrictEqual(T.unitChoices([0.01, 0.1, 1, 0.5]), [{ unit: 'cm', label: 'cm' }, { unit: 0.1, label: '0.1 m' }, { unit: 'm', label: 'm' }, { unit: 0.5, label: '0.5 m' }]);
});
