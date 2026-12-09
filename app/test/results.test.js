'use strict';
// Result details read from the engine's output files: coverage of the units and the calculation tables.
const test = require('node:test');
const assert = require('node:assert');
const { coverage, calc, point } = require('../lib/results');

const eq = { terminals: 532, issues: [
  { kind: 'no_zone', id: 'A1', name: 'BHU 3 GASES', floor: 'F1', xy: [1, 2], detail: 'terminal outside every MG-ZONE group: not routed' },
  { kind: 'floor', id: 'A1', name: 'BHU 3 GASES', floor: null, xy: [1, 2], detail: 'terminal outside every floor' },
  { kind: 'no_zone', id: 'A2', name: 'BHU', floor: 'F3', xy: [3, 4], detail: 'terminal outside every MG-ZONE group: not routed' },
  { kind: 'zone_overlap', id: 'A3', name: 'X', floor: 'F2', xy: [5, 6], detail: 'terminal inside several groups' },
  { kind: 'floor', id: 'P1', name: 'O2 TANK', floor: null, xy: [0, 0], detail: 'plant block outside every floor' },
  { kind: 'extra_riser_circles', id: 'F1', detail: '7 riser circles' }] };
const registry = Array.from({ length: 529 }, (_, i) => ({ id: 'D' + i, floor: 'F1', zone: 'Z01', xy: [i, 0], gases: ['O2'], representations: [{ family: 'BHU' }] }));

test('coverage counts read, in the drawing and connected units, and lists the units left out', () => {
  const c = coverage(eq, registry, { outlets: { routed: 527, marked: 529, not_routed: [{ id: 'D7', floor: 'F1', reason: 'no route' }] } });
  assert.strictEqual(c.read, 532);
  assert.strictEqual(c.inDrawing, 529);
  assert.strictEqual(c.connected, 527);
  assert.strictEqual(c.excludedCount, 3);
  assert.deepStrictEqual(c.excluded.map((e) => e.id), ['A1', 'A3', 'A2']);
  assert.deepStrictEqual(c.excluded[0].reasons, ['no_zone', 'outside_floor']);
  assert.strictEqual(c.listComplete, true);
  assert.deepStrictEqual(c.notConnected[0], { id: 'D7', floor: 'F1', zone: 'Z01', block: 'BHU', gases: ['O2'], xy: [7, 0], reason: 'no route' });
});

test('a plant block outside the floors is not a left-out unit', () => {
  const c = coverage(eq, registry, { outlets: {} });
  assert.ok(!c.excluded.some((e) => e.id === 'P1'));
});

test('when the list does not explain the whole difference it says so', () => {
  const c = coverage({ terminals: 535, issues: eq.issues }, registry, { outlets: {} });
  assert.strictEqual(c.excludedCount, 6);
  assert.strictEqual(c.listComplete, false);
});

test('unknown counts stay null, never zero', () => {
  const c = coverage({ issues: [] }, null, { outlets: {} });
  assert.strictEqual(c.read, null);
  assert.strictEqual(c.inDrawing, null);
  assert.strictEqual(c.connected, null);
  assert.strictEqual(c.excludedCount, null);
});

test('a recalculation counts outlets with a pipe as connected', () => {
  const c = coverage(eq, registry, { recalc: { outlets_with_pipe: 520 } });
  assert.strictEqual(c.connected, 520);
  assert.strictEqual(c.connectedBasis, 'with_pipe');
});

const doc = { issues: ['x'], gases: {
  O2: { unit: 'psi', limit: 3, pressure: true, unconnected: ['T9'],
    rows: [
      { id: 'O2-S1', from: 'F1:0,0', to: 'F1:10.5,-2', floor: 'F1', level: 'backbone', zones: ['Z01'], departments: ['ward'], n: 4, flow_lpm: 20, diameter_mm: 15, design_m: 12, drop: 0.12, table_ok: true, flow_basis: 'ward formula, n=4' },
      { id: 'O2-S2', from: 'F1:10.5,-2', to: 'F1:12,-2', floor: 'F1', level: 'zone', zones: ['Z01'], departments: ['ward'], n: 2, flow_lpm: 10, diameter_mm: 12, design_m: 2, drop: 0, table_ok: true },
      { id: 'O2-S3', from: 'F1:0,0', to: 'F1:0,9', floor: 'F1', level: 'backbone', zones: ['Z01', 'Z02'], n: 9, flow_lpm: 40, diameter_mm: 22, design_m: 9, drop: null },
      { id: 'O2-S4', from: 'F1:0,9', to: 'F1:0,10', floor: 'F1', level: 'zone', zones: ['Z02'], n: 5, flow_lpm: 25, diameter_mm: 15, design_m: 1, drop: 3.5, table_ok: false }],
    terminals: [{ demand: 'D1', rows: ['O2-S1', 'O2-S2'], total: 0.12, length_m: 14, within_limit: true }],
    worst_path: { demand: 'D1', rows: ['O2-S1', 'O2-S2'], total: 0.12, length_m: 14, within_limit: true } },
  AGSS: { unit: null, limit: null, pressure: false, rows: [{ id: 'AGSS-S1', from: 'F1:0,0', to: 'F1:1,1', zones: ['Z05'], n: 2, flow_lpm: 260, diameter_mm: 28, drop: null }], terminals: [] } } };

test('sections keep the engine values with their unit, and tell zero from not calculated and not applicable', () => {
  const c = calc(doc, registry);
  const s = Object.fromEntries(c.sections.map((x) => [x.id, x]));
  assert.deepStrictEqual(s['O2-S1'].to, [10.5, -2]);
  assert.strictEqual(s['O2-S1'].unit, 'psi');
  assert.strictEqual(s['O2-S2'].drop, 0);
  assert.strictEqual(s['O2-S2'].state, 'ok');
  assert.strictEqual(s['O2-S3'].drop, null);
  assert.strictEqual(s['O2-S3'].state, 'not_calculated');
  assert.strictEqual(s['O2-S4'].state, 'out_of_table');
  assert.strictEqual(s['AGSS-S1'].state, 'na');
});

test('zone feed flow is the largest flow among sections that serve that zone only', () => {
  const z = calc(doc, registry).zones;
  const o2z1 = z.find((x) => x.zone === 'Z01' && x.gas === 'O2');
  assert.strictEqual(o2z1.flow, 20);
  assert.strictEqual(o2z1.n, 4);
  assert.strictEqual(o2z1.section, 'O2-S1');
  assert.strictEqual(z.find((x) => x.zone === 'Z02').flow, 25);
});

test('gas verdicts carry their scope: paths computed, units not in the calculation, worst path', () => {
  const g = calc(doc, registry).gases.find((x) => x.gas === 'O2');
  assert.strictEqual(g.paths, 1);
  assert.strictEqual(g.unconnected, 1);
  assert.deepStrictEqual(g.worst, { terminal: 'D1', total: 0.12, length_m: 14, within: true, sections: 2 });
  const p = calc(doc, registry).paths[0];
  assert.strictEqual(p.zone, 'Z01');
  assert.strictEqual(p.floor, 'F1');
});

test('point parses floor and coordinates and rejects anything else', () => {
  assert.deepStrictEqual(point('F16:53446.38,-83202.28'), { floor: 'F16', xy: [53446.38, -83202.28] });
  assert.strictEqual(point('nonsense'), null);
});

test('the page reaches run details and named copies through the bridge only', () => {
  const fs = require('fs'), path = require('path');
  const main = fs.readFileSync(path.join(__dirname, '..', 'main.js'), 'utf8');
  const preload = fs.readFileSync(path.join(__dirname, '..', 'preload.js'), 'utf8');
  assert.match(main, /ipcMain\.handle\('run:details'[\s\S]{0,200}runDetails\(runOut\(/);
  assert.match(preload, /runDetails:\s*call\('run:details'\)/);
});

test('a suggested copy name keeps only safe characters', () => {
  const { copyName } = require('../lib/results');
  assert.strictEqual(copyName('مستشفى 7: "Royal" & co', 'recalc', '2026-12-07T10:35:12Z', 'R20261207103512', '.xlsx'),
    'مستشفى 7 Royal co - recalc - 2026-12-07 - R20261207103512.xlsx');
  assert.strictEqual(copyName('', 'draw', null, 'R1', '.dxf'), 'MedGas 2 - draw - R1.dxf');
});

test('previews go through the bridge and the run folder only', () => {
  const fs = require('fs'), path = require('path');
  const main = fs.readFileSync(path.join(__dirname, '..', 'main.js'), 'utf8');
  const preload = fs.readFileSync(path.join(__dirname, '..', 'preload.js'), 'utf8');
  assert.match(main, /ipcMain\.handle\('preview:show'[\s\S]{0,400}runOut\(projectId, runId\)/);
  assert.match(main, /geom_dir:\s*dir\('projects', projectId, 'geom'\)/);
  assert.match(preload, /showPreview:\s*call\('preview:show'\)/);
});
