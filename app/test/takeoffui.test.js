'use strict';
// The calculation-only button in the interface (Task 6): the home entry in both languages, the request it sends, the
// layer table and the answers file it writes, the earlier answers it proposes, the other questions, and the result
// screen, whose every figure comes from takeoff.json. The five steps stay five.
const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const path = require('path');
const vm = require('vm');
const { page } = require('./fakedom');
const R = require('../lib/takeoffRun.js');
const T = require('../renderer/takeoff.js');

const FX = (f) => JSON.parse(fs.readFileSync(path.join(__dirname, 'fixtures', 'takeoff', f), 'utf8'));
const src = (f) => fs.readFileSync(path.join(__dirname, '..', f), 'utf8');
const LAYERS = FX('questions-layers.json');
const DEAD = FX('questions-dead-end.json');
function english() {
  const root = { localStorage: { getItem: () => 'en', setItem() {} } };
  vm.runInNewContext(src('renderer/i18n.js'), { window: root, globalThis: root });
  return root;
}
const allText = (n) => (n.textContent || '');
const findButton = (root, text) => root.byTag('button').find((b) => allText(b).includes(text));

// ---------- home entry ----------
test('the home page has the calculation-only entry, in Arabic and in English', () => {
  const app = src('renderer/app.js');
  assert.match(app, /go\('takeoff'\) }, tr\('حساب فقط — رسمة مرسومة الأنابيب'\)\)/);
  assert.match(src('renderer/index.html'), /<button data-go="takeoff" data-tr>حساب فقط<\/button>/);
  const en = english();
  assert.strictEqual(en.tr('حساب فقط — رسمة مرسومة الأنابيب'), 'Calculation only — drawing already piped');
  assert.strictEqual(en.tr('حساب فقط'), 'Calculation only');
});

test('every interface text of the calculation-only pages has its English', () => {
  const s = src('renderer/takeoff.js');
  const EN = english().MGLang.EN;
  const found = [...s.matchAll(/\btrn?\('((?:[^'\\]|\\.)*)'/g)].map((m) => m[1]);
  const plural = [...s.matchAll(/trn\([^,]+,\s*\[([^\]]*)\]/g)].flatMap((m) => [...m[1].matchAll(/'((?:[^'\\]|\\.)*)'/g)].map((x) => x[1]));
  const missing = found.concat(plural).filter((x) => /[؀-ۿ]/.test(x) && !Object.prototype.hasOwnProperty.call(EN, x));
  assert.ok(found.length > 30, 'texts found: ' + found.length);
  assert.deepStrictEqual(missing, []);
});

// ---------- the request ----------
function startPage() {
  const P = page('ar');
  P.load('i18n.js');
  P.load('takeoff.js');
  const sent = [], went = [], toasts = [];
  const view = P.h('main', {});
  const api = { pickDxf: async () => '/drawings/piped.dxf', startJob: async (spec) => { sent.push(spec); return { ok: true, runId: 'T1', kind: 'takeoff' }; } };
  const ctx = { h: P.h, api, view, go: (n, a) => went.push([n, a]), toast: (m, bad) => toasts.push([m, !!bad]), errText: (r) => r.error,
    state: { info: { units: ['mm', 'cm', 'm'], busy: false }, settings: {}, bundles: [] }, fmtTime: String, fmtDate: String };
  P.win.MGTakeoff.init(ctx);
  return { P, view, sent, went, toasts, M: P.win.MGTakeoff };
}
const tick = () => new Promise((r) => setImmediate(r));

test('choose the DXF, the unit (always asked) and run: the job is kind "takeoff" with the drawing and the unit', async () => {
  const { view, sent, went, M } = startPage();
  await M.viewStart();
  const run = findButton(view, 'احسب');
  assert.ok(run, 'run button');
  assert.strictEqual(run.getAttribute('disabled'), '');           // no drawing, no unit yet
  findButton(view, 'اختر ملف DXF').dispatch('click'); await tick();
  assert.strictEqual(run.getAttribute('disabled'), '');           // the unit is still not chosen
  view.byClass('np-unit').find((b) => b.dataset.u === 'cm').dispatch('click');
  assert.strictEqual(run.getAttribute('disabled'), null);
  run.dispatch('click'); await tick();
  assert.deepStrictEqual(JSON.parse(JSON.stringify(sent)), [{ kind: 'takeoff', drawingPath: '/drawings/piped.dxf', unit: 'cm' }]);
  assert.deepStrictEqual(JSON.parse(JSON.stringify(went)), [['takeoffRun', { runId: 'T1' }]]);
});

test('"other" unit: a number of metres per drawing unit is sent as a number', async () => {
  const { view, sent, M } = startPage();
  await M.viewStart();
  const run = findButton(view, 'احسب');
  findButton(view, 'اختر ملف DXF').dispatch('click'); await tick();
  view.byClass('np-unit').find((b) => b.dataset.u === 'other').dispatch('click');
  assert.strictEqual(run.getAttribute('disabled'), '');           // "other" needs its number
  const box = view.byTag('input').find((i) => i.getAttribute('type') === 'number');
  box.value = '0.1'; box.dispatch('input');
  assert.strictEqual(run.getAttribute('disabled'), null);
  box.value = '0'; box.dispatch('input');
  assert.strictEqual(run.getAttribute('disabled'), '');
  box.value = '0.1'; box.dispatch('input');
  run.dispatch('click'); await tick();
  assert.deepStrictEqual(JSON.parse(JSON.stringify(sent)), [{ kind: 'takeoff', drawingPath: '/drawings/piped.dxf', unit: 0.1 }]);
});

test('a unit stop offers the units that would pass as one-click choices', async () => {
  const P = page('ar'); P.load('i18n.js'); P.load('takeoff.js');
  const again = [], went = [];
  const api = { takeoffGet: async () => ({ ok: true, meta: { id: 'T1', drawing: '/d/piped.dxf', unit: 'mm' }, questions: { questions: [] }, answers: R.emptyAnswers(), memory: R.emptyMemory(),
    view: R.resultView({ status: 'stopped', reason: 'UnitSanityError: ...', units_that_pass: [0.01, 0.1] }, null), result: { status: 'stopped', message: 'Not calculated: unit' } }),
    takeoffRerun: async (runId, opt) => { again.push([runId, opt]); return { ok: true, runId: 'T2' }; } };
  const view = P.h('main', {});
  P.win.MGTakeoff.init({ h: P.h, api, view, go: (n, a) => went.push([n, a]), toast() {}, errText: (r) => r.error, state: { info: { busy: false } }, fmtDate: String, fmtTime: String });
  await P.win.MGTakeoff.viewResult({ runId: 'T1' });
  const b = view.byTag('button').filter((x) => x.dataset.unit !== undefined);
  assert.deepStrictEqual(b.map((x) => x.textContent), ['cm', '0.1 m']);
  b[1].dispatch('click'); await tick();
  assert.deepStrictEqual(JSON.parse(JSON.stringify(again)), [['T1', { unit: 0.1 }]]);
  assert.deepStrictEqual(JSON.parse(JSON.stringify(went)), [['takeoffRun', { runId: 'T2' }]]);
});

// ---------- the layer table ----------
test('the layer table: the proposal, the evidence and the length of each layer, from the question fields', () => {
  const rows = T.layerRows(LAYERS.questions, R.emptyAnswers(), R.emptyMemory());
  assert.deepStrictEqual(rows.map((r) => [r.layer, r.length_m, r.value, r.source]), [
    ['MA4_15', 18, { gas: 'MA4', diameter_mm: 15 }, 'proposal'],
    ['O2-22', 23.2, { gas: 'O2', diameter_mm: 22 }, 'proposal'],
    ['VAC 35mm', 26.7, { gas: 'VAC', diameter_mm: 35 }, 'proposal']]);
  assert.strictEqual(rows[0].evidence[0], 'name gives gas MA4 and diameter 15 mm');
  assert.deepStrictEqual(rows[0].tubes, [12, 15, 22, 28, 35, 42, 54, 76, 108]);
});

test('editing the layer table writes the expected answers file (gas changed, diameter changed, one layer not a gas)', () => {
  const rows = T.layerRows(LAYERS.questions, R.emptyAnswers(), R.emptyMemory());
  const edits = { 'layer_gas|MA4_15': { gas: 'O2', diameter_mm: 15 }, 'layer_gas|O2-22': { gas: 'O2', diameter_mm: 28 }, 'layer_gas|VAC 35mm': 'not_gas' };
  const r = R.applyAnswers(R.emptyAnswers(), LAYERS.questions, T.layerItems(rows, edits));
  assert.ok(r.ok, JSON.stringify(r));
  assert.deepStrictEqual(r.doc, { format: 'medgas-takeoff-answers/1', answers: {
    'layer_gas|MA4_15': { value: { gas: 'O2', diameter_mm: 15 }, targets: ['MA4_15'] },
    'layer_gas|O2-22': { value: { gas: 'O2', diameter_mm: 28 }, targets: ['O2-22'] },
    'layer_gas|VAC 35mm': { value: 'not_gas', targets: ['VAC 35mm'] } } });
  // "confirm row" answers that row only, as proposed
  const one = R.applyAnswers(R.emptyAnswers(), LAYERS.questions, T.layerItems(rows.slice(1, 2), {}));
  assert.deepStrictEqual(one.doc.answers, { 'layer_gas|O2-22': { value: { gas: 'O2', diameter_mm: 22 }, targets: ['O2-22'] } });
  // a diameter that is no tube size is refused, and nothing is written
  const bad = R.applyAnswers(R.emptyAnswers(), LAYERS.questions, [{ qid: 'layer_gas|MA4_15', value: { gas: 'MA4', diameter_mm: 13 } }]);
  assert.deepStrictEqual([bad.ok, bad.error, bad.qid], [false, 'value', 'layer_gas|MA4_15']);
});

test('the layer answers are kept per layer name and proposed on the next drawing as "your earlier answer"', () => {
  const items = [{ qid: 'layer_gas|MA4_15', value: { gas: 'O2', diameter_mm: 15 } }, { qid: 'layer_gas|VAC 35mm', value: 'not_gas' }];
  const mem = R.remember(R.emptyMemory(), LAYERS.questions, items, '2026-12-10T00:00:00Z');
  assert.deepStrictEqual(mem, { format: 'medgas-takeoff-layer-memory/1', layers: {
    MA4_15: { value: { gas: 'O2', diameter_mm: 15 }, saved: '2026-12-10T00:00:00Z' }, 'VAC 35mm': { value: 'not_gas', saved: '2026-12-10T00:00:00Z' } } });
  const rows = T.layerRows(LAYERS.questions, R.emptyAnswers(), mem);
  assert.deepStrictEqual(rows.map((r) => [r.layer, r.value, r.source]), [
    ['MA4_15', { gas: 'O2', diameter_mm: 15 }, 'earlier'], ['O2-22', { gas: 'O2', diameter_mm: 22 }, 'proposal'], ['VAC 35mm', 'not_gas', 'earlier']]);
  // an answer saved in this run wins over the earlier one
  const doc = R.applyAnswers(R.emptyAnswers(), LAYERS.questions, [{ qid: 'layer_gas|MA4_15', value: { gas: 'MA4', diameter_mm: 22 } }]).doc;
  assert.deepStrictEqual(T.layerRows(LAYERS.questions, doc, mem)[0].value, { gas: 'MA4', diameter_mm: 22 });
  assert.strictEqual(T.layerRows(LAYERS.questions, doc, mem)[0].source, 'saved');
});

test('the layer table page: the earlier answer is labelled, and "confirm all" saves every row as shown', async () => {
  const P = page('ar'); P.load('i18n.js'); P.load('takeoff.js');
  const saved = [];
  const mem = R.remember(R.emptyMemory(), LAYERS.questions, [{ qid: 'layer_gas|MA4_15', value: { gas: 'O2', diameter_mm: 15 } }], 'x');
  const api = {
    takeoffGet: async () => ({ ok: true, meta: { id: 'T1', drawing: '/d/piped.dxf', unit: 'mm' }, questions: LAYERS, answers: R.emptyAnswers(), memory: mem, view: R.resultView(null, LAYERS) }),
    takeoffAnswer: async (runId, items) => { saved.push([runId, items]); const r = R.applyAnswers(R.emptyAnswers(), LAYERS.questions, items); return { ok: r.ok, doc: r.doc }; },
    takeoffImage: async () => ({ ok: false }),
  };
  const view = P.h('main', {});
  P.win.MGTakeoff.init({ h: P.h, api, view, go() {}, toast() {}, errText: (r) => r.error, state: { info: { busy: false } }, fmtDate: String, fmtTime: String });
  await P.win.MGTakeoff.viewQuestions({ runId: 'T1' });
  assert.ok(allText(view).includes('جوابك السابق'));
  findButton(view, 'اعتمد الكل').dispatch('click'); await tick();
  assert.deepStrictEqual(JSON.parse(JSON.stringify(saved)), [['T1', [
    { qid: 'layer_gas|MA4_15', value: { gas: 'O2', diameter_mm: 15 } }, { qid: 'layer_gas|O2-22', value: { gas: 'O2', diameter_mm: 22 } },
    { qid: 'layer_gas|VAC 35mm', value: { gas: 'VAC', diameter_mm: 35 } }]]]);
});

// ---------- the other questions ----------
test('a question with numbered places offers its options as buttons, each with its numbers on the picture', () => {
  const q = DEAD.questions.find((x) => x.kind === 'dead_end');
  assert.deepStrictEqual(T.optionButtons(q).map((o) => [o.value, o.label]), [['ignore', 'ignore'], ['remove', 'remove']]);
  const src0 = { id: 'source_choice|O2', kind: 'source_choice', options: ['n7', 'n9'], recommended: 'n7', targets: [],
    places: [{ marks: { candidates: [{ tag: 1, option: 'n7', label: 'plant A' }, { tag: 2, option: 'n9', label: 'plant B' }] } }] };
  assert.deepStrictEqual(T.optionButtons(src0).map((o) => [o.value, o.label, o.recommended]), [['n7', '1 · plant A', true], ['n9', '2 · plant B', false]]);
  assert.strictEqual(T.openBlocking(DEAD.questions, R.emptyAnswers()), 1);
  const ans = R.applyAnswers(R.emptyAnswers(), DEAD.questions, [{ qid: q.id, value: 'ignore' }]).doc;
  assert.deepStrictEqual(ans.answers[q.id], { value: 'ignore', targets: q.targets });
  assert.strictEqual(T.openBlocking(DEAD.questions, ans), 0);
});

// ---------- the result ----------
test('the result view takes every figure from takeoff.json', () => {
  const v = R.resultView(FX('takeoff-incomplete.json'), DEAD);
  assert.strictEqual(v.result, 'INCOMPLETE');
  assert.deepStrictEqual(v.gases.map((g) => [g.gas, g.sourceFlow, g.drop, g.limit, g.unit, g.verdict]), [
    ['MA4', 185, 0.0347, 3, 'psi', 'within limit'], ['O2', 32, 0.0005, 3, 'psi', 'not judged'], ['VAC', 120, 1.6522, 50, 'mmHg', 'within limit']]);
  assert.deepStrictEqual(v.gases[1].notJudgedBecause, ['pipe of this gas is in no section (dead end or loop)']);
  assert.strictEqual(v.blocking, 1);
  // unknown stays unknown, never zero
  const tk = FX('takeoff-complete.json'); tk.calc.gases.O2.source_flow_lpm = null; delete tk.calc.gases.O2.index_path;
  const u = R.resultView(tk, { questions: [] }).gases.find((g) => g.gas === 'O2');
  assert.deepStrictEqual([u.sourceFlow, u.drop, u.verdict], ['unknown', 'unknown', 'not judged']);
});

test('the result screen shows the status line and the per-gas figures of the fixture, and opens the workbook and the folder', async () => {
  const P = page('ar'); P.load('i18n.js'); P.load('takeoff.js');
  const opened = [];
  const tk = FX('takeoff-incomplete.json');
  const api = { takeoffGet: async () => ({ ok: true, meta: { id: 'T1', drawing: '/d/piped.dxf', unit: 'mm' }, questions: DEAD, answers: R.emptyAnswers(), memory: R.emptyMemory(), view: R.resultView(tk, DEAD) }),
    takeoffOpen: async (runId, what) => { opened.push([runId, what]); return { ok: true }; } };
  const view = P.h('main', {});
  P.win.MGTakeoff.init({ h: P.h, api, view, go() {}, toast() {}, errText: (r) => r.error, state: { info: { busy: false } }, fmtDate: String, fmtTime: String });
  await P.win.MGTakeoff.viewResult({ runId: 'T1' });
  const t = allText(view);
  assert.ok(t.includes('INCOMPLETE'));
  for (const x of ['185', '0.0347', '1.6522', 'mmHg', 'not judged', 'pipe of this gas is in no section (dead end or loop)']) assert.ok(t.includes(x), x);
  assert.ok(!t.includes('0.4782'), 'a figure with the computed sizes shown in place of the drawn ones');
  findButton(view, 'افتح ملف Excel').dispatch('click'); await tick();
  findButton(view, 'أظهر المجلد').dispatch('click'); await tick();
  assert.deepStrictEqual(opened, [['T1', 'xlsx'], ['T1', 'folder']]);
});

// ---------- the bridge, main and the steps ----------
test('the bridge offers the calculation-only pages only named actions, and main checks picture names', () => {
  const pre = src('preload.js');
  for (const [n, ch] of [['takeoffGet', 'takeoff:get'], ['takeoffImage', 'takeoff:image'], ['takeoffAnswer', 'takeoff:answer'], ['takeoffRerun', 'takeoff:rerun'], ['takeoffOpen', 'takeoff:open']]) {
    assert.match(pre, new RegExp(`${n}:\\s*call\\('${ch}'\\)`));
  }
  const main = src('main.js');
  assert.match(main, /takeoff:image[\s\S]{0,300}\^pictures\\\/\[A-Za-z0-9\._-\]\+\\\.png\$/);
  assert.match(main, /path\.join\(runDir, 'answers\.json'\)/);
});

test('the five steps stay five', () => {
  const steps = require('../renderer/steps.js');
  assert.strictEqual(steps.length, 5);
  assert.deepStrictEqual(steps.map((s) => s.key), ['check', 'questions', 'draw', 'repair', 'edit3']);
  assert.ok(!steps.some((s) => 'takeoff' in s.kinds));
});
