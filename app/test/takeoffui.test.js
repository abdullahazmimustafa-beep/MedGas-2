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
  const sig = (gas, mm) => JSON.stringify([gas, mm, 'strong']);
  assert.deepStrictEqual(mem, { format: 'medgas-takeoff-layer-memory/1', layers: {
    MA4_15: { value: { gas: 'O2', diameter_mm: 15 }, saved: '2026-12-10T00:00:00Z', name_gas: true, proposal: sig('MA4', 15) },
    'VAC 35mm': { value: 'not_gas', saved: '2026-12-10T00:00:00Z', name_gas: true, proposal: sig('VAC', 35) } } });
  const rows = T.layerRows(LAYERS.questions, R.emptyAnswers(), mem);
  assert.deepStrictEqual(rows.map((r) => [r.layer, r.value, r.source]), [
    ['MA4_15', { gas: 'O2', diameter_mm: 15 }, 'earlier'], ['O2-22', { gas: 'O2', diameter_mm: 22 }, 'proposal'],
    ['VAC 35mm', { gas: 'VAC', diameter_mm: 35 }, 'earlier_not_gas']]);            // round 8: shown, not selected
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

// ---------- round 6 item 3: weak proposals, confirm all, what is remembered ----------
const WEAK = FX('questions-weak-layer.json');

test('a weak proposal (colour alone) is shown but not selected; "confirm all" confirms only the strong rows and counts the rest', () => {
  const rows = T.layerRows(WEAK.questions, R.emptyAnswers(), R.emptyMemory());
  assert.deepStrictEqual(rows.map((r) => [r.layer, r.confidence, r.value, r.source, r.proposed]), [
    ['MA4_22', 'strong', { gas: 'MA4', diameter_mm: 22 }, 'proposal', { gas: 'MA4', diameter_mm: 22 }],
    ['PIPE-T', 'weak', null, 'undecided', { gas: 'MA4', diameter_mm: null }]]);
  const all = T.confirmAll(rows, {});
  assert.deepStrictEqual(all, { items: [{ qid: 'layer_gas|MA4_22', value: { gas: 'MA4', diameter_mm: 22 } }], remaining: 1 });
  // an explicit choice on the weak row is confirmed with the rest
  const chosen = T.confirmAll(rows, { 'layer_gas|PIPE-T': 'not_gas' });
  assert.deepStrictEqual(chosen, { items: [{ qid: 'layer_gas|MA4_22', value: { gas: 'MA4', diameter_mm: 22 } }, { qid: 'layer_gas|PIPE-T', value: 'not_gas' }], remaining: 0 });
  // a medium row is selected as proposed but "confirm all" leaves it for its own button
  const med = JSON.parse(JSON.stringify(WEAK.questions)); med[1].layer.confidence = 'medium'; med[1].recommended = { gas: 'MA4', diameter_mm: null };
  const mrows = T.layerRows(med, R.emptyAnswers(), R.emptyMemory());
  assert.deepStrictEqual([mrows[1].value, mrows[1].source], [{ gas: 'MA4', diameter_mm: null }, 'proposal']);
  assert.strictEqual(T.confirmAll(mrows, {}).remaining, 1);
  // an undecided row cannot be written as an answer
  assert.strictEqual(R.applyAnswers(R.emptyAnswers(), WEAK.questions, [{ qid: 'layer_gas|PIPE-T', value: null }]).ok, false);
});

test('a layer whose name has no gas word is never remembered as a gas; "not a gas layer" is remembered for the same proposal only', () => {
  const when = '2026-12-11T00:00:00Z';
  const gasOnGeneric = R.remember(R.emptyMemory(), WEAK.questions, [{ qid: 'layer_gas|PIPE-T', value: { gas: 'MA4', diameter_mm: 15 } }, { qid: 'layer_gas|MA4_22', value: { gas: 'MA4', diameter_mm: 22 } }], when);
  assert.deepStrictEqual(Object.keys(gasOnGeneric.layers), ['MA4_22']);
  assert.strictEqual(T.layerRows(WEAK.questions, R.emptyAnswers(), gasOnGeneric)[1].source, 'undecided');
  const notGas = R.remember(R.emptyMemory(), WEAK.questions, [{ qid: 'layer_gas|PIPE-T', value: 'not_gas' }], when);
  assert.deepStrictEqual(notGas.layers['PIPE-T'], { value: 'not_gas', saved: when, name_gas: false, proposal: JSON.stringify(['MA4', null, 'weak']) });
  assert.deepStrictEqual(T.layerRows(WEAK.questions, R.emptyAnswers(), notGas).map((r) => [r.value, r.source])[1], ['not_gas', 'earlier']);
  // another drawing: the same generic name with another proposal (another colour gas): the earlier answer is not applied
  const other = JSON.parse(JSON.stringify(WEAK.questions)); other[1].layer.proposed = { gas: 'VAC', diameter_mm: null };
  assert.deepStrictEqual(T.layerRows(other, R.emptyAnswers(), notGas).map((r) => [r.value, r.source])[1], [null, 'undecided']);
  // an old memory entry of a generic name kept as a gas (before this rule) is not proposed either
  const old = { format: R.MEMORY_FORMAT, layers: { 'PIPE-T': { value: { gas: 'O2', diameter_mm: 15 }, saved: 'x' } } };
  assert.deepStrictEqual(T.layerRows(WEAK.questions, R.emptyAnswers(), old).map((r) => [r.value, r.source])[1], [null, 'undecided']);
  // an earlier answer is a proposal: it is never in the answers file until the engineer confirms
  assert.deepStrictEqual(R.emptyAnswers().answers, {});
});

test('the layer page: "confirm all" saves the strong rows only and says how many remain', async () => {
  const P = page('ar'); P.load('i18n.js'); P.load('takeoff.js');
  const saved = [], toasts = [];
  const api = { takeoffGet: async () => ({ ok: true, meta: { id: 'T1', drawing: '/d/piped.dxf', unit: 'mm' }, questions: WEAK, answers: R.emptyAnswers(), memory: R.emptyMemory(), view: R.resultView(null, WEAK) }),
    takeoffAnswer: async (runId, items) => { saved.push(items); const r = R.applyAnswers(R.emptyAnswers(), WEAK.questions, items); return { ok: r.ok, doc: r.doc }; }, takeoffImage: async () => ({ ok: false }) };
  const view = P.h('main', {});
  P.win.MGTakeoff.init({ h: P.h, api, view, go() {}, toast: (m) => toasts.push(m), errText: (r) => r.error, state: { info: { busy: false } }, fmtDate: String, fmtTime: String });
  await P.win.MGTakeoff.viewQuestions({ runId: 'T1' });
  const t = allText(view);
  assert.ok(t.includes('ضعيف') && t.includes('قوي'), 'confidence shown per row');
  assert.ok(t.includes('— لم يُحدَّد —'), 'the weak row shows "not decided"');
  findButton(view, 'اعتمد الكل').dispatch('click'); await tick();
  assert.deepStrictEqual(JSON.parse(JSON.stringify(saved)), [[{ qid: 'layer_gas|MA4_22', value: { gas: 'MA4', diameter_mm: 22 } }]]);
  assert.deepStrictEqual(toasts.slice(-1), ['بقيت طبقة واحدة تحتاج اختيارك.']);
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

test('at most 25 questions are on screen; the rest are announced as "n more after you answer these"', async () => {
  const base = DEAD.questions.find((x) => x.kind === 'dead_end');
  const mk = (i) => Object.assign(JSON.parse(JSON.stringify(base)), { id: 'dead_end|O2|F' + i });
  const doc = { questions: Array.from({ length: 25 }, (_, i) => mk(i)), items_to_check_questions: Array.from({ length: 7 }, (_, i) => mk(100 + i)) };
  assert.deepStrictEqual([T.onScreen(doc).shown.length, T.onScreen(doc).more], [25, 7]);
  assert.strictEqual(T.onScreen({ questions: Array.from({ length: 40 }, (_, i) => mk(i)), items_to_check_questions: [] }).shown.length, 25);
  const P = page('ar'); P.load('i18n.js'); P.load('takeoff.js');
  const api = { takeoffGet: async () => ({ ok: true, meta: { id: 'T1', drawing: '/d/p.dxf', unit: 'mm' }, questions: doc, answers: R.emptyAnswers(), memory: R.emptyMemory(), view: R.resultView(null, doc) }), takeoffImage: async () => ({ ok: false }) };
  const view = P.h('main', {});
  P.win.MGTakeoff.init({ h: P.h, api, view, go() {}, toast() {}, errText: (r) => r.error, state: { info: { busy: false } }, fmtDate: String, fmtTime: String });
  await P.win.MGTakeoff.viewQuestions({ runId: 'T1' });
  assert.strictEqual(view.byClass('qs-li').length, 25);
  assert.ok(allText(view).includes('7 أسئلة أخرى بعد أن تجيب عن هذه'), allText(view).slice(0, 300));
});

// ---------- the result ----------
test('the result view takes every figure from takeoff.json', () => {
  const v = R.resultView(FX('takeoff-incomplete.json'), DEAD);
  assert.strictEqual(v.result, 'INCOMPLETE');
  // round 6 item 5: a path that is not judged shows no drop as if judged; the estimate with computed sizes stands apart
  assert.deepStrictEqual(v.gases.map((g) => [g.gas, g.sourceFlow, g.drop, g.estimate, g.limit, g.unit, g.verdict]), [
    ['MA4', 185, 0.0347, null, 3, 'psi', 'within limit'], ['O2', 32, 'not judged', 0.0092, 3, 'psi', 'not judged'], ['VAC', 120, 1.6522, null, 50, 'mmHg', 'within limit']]);
  // the counts are the workbook's own (takeoff.json summary): rows of "Items to check", questions that still block
  const tkI = FX('takeoff-incomplete.json');
  assert.strictEqual(v.itemsToCheck, tkI.calc.summary.items_to_check_rows);
  assert.strictEqual(tkI.calc.summary.items_to_check_rows, 2);
  assert.strictEqual(v.blocking, tkI.calc.summary.questions_open);
  const old = FX('takeoff-incomplete.json'); delete old.calc.summary.items_to_check_rows;
  assert.strictEqual(R.resultView(old, DEAD).itemsToCheck, 'unknown');            // a run of an earlier bundle: not guessed
  assert.deepStrictEqual(v.gases[1].notJudgedBecause, ['pipe of this gas is in no section (dead end or loop)']);
  assert.strictEqual(v.blocking, 1);
  // unknown stays unknown, never zero
  const tk = FX('takeoff-complete.json'); tk.calc.gases.O2.source_flow_lpm = null; delete tk.calc.gases.O2.index_path;
  const u = R.resultView(tk, { questions: [] }).gases.find((g) => g.gas === 'O2');
  assert.deepStrictEqual([u.sourceFlow, u.drop, u.estimate, u.verdict], ['unknown', 'not judged', null, 'not judged']);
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
  for (const x of ['185', '0.0347', '1.6522', 'mmHg', 'pipe of this gas is in no section (dead end or loop)']) assert.ok(t.includes(x), x);
  assert.ok(!t.includes('0.4782'), 'a figure with the computed sizes shown in place of the drawn ones');
  assert.ok(!t.includes('0.0005'), 'the drop of a path that is not judged is shown as if it were judged');
  assert.ok(t.includes('تقدير 0.0092 بالأقطار المحسوبة'), 'the estimate stands apart, named as an estimate');
  findButton(view, 'افتح ملف Excel').dispatch('click'); await tick();
  findButton(view, 'أظهر المجلد').dispatch('click'); await tick();
  assert.deepStrictEqual(opened, [['T1', 'xlsx'], ['T1', 'folder']]);
});

test('a gas whose source is not in the drawing shows the building total as its source flow, named so (round 9)', async () => {
  const tk = FX('takeoff-complete.json');
  Object.assign(tk.calc.gases.O2, { status: 'source_not_in_drawing', source_flow_lpm: 872, source_flow_basis: 'building total (no source in the drawing)',
    not_judged_because: ['the source is not in this drawing (engineer\'s answer): flows are given, no pressure drop is calculated'] });
  delete tk.calc.gases.O2.index_path;
  const o2 = R.resultView(tk, { questions: [] }).gases.find((g) => g.gas === 'O2');
  assert.deepStrictEqual([o2.sourceFlow, o2.sourceFlowBasis, o2.verdict], [872, 'building total (no source in the drawing)', 'not judged']);
  for (const lang of ['ar', 'en']) {
    const P = page(lang); P.load('i18n.js'); P.load('takeoff.js');
    const api = { takeoffGet: async () => ({ ok: true, meta: { id: 'T1', drawing: '/d/p.dxf', unit: 'mm' }, questions: { questions: [] }, answers: R.emptyAnswers(), memory: R.emptyMemory(), view: R.resultView(tk, { questions: [] }) }) };
    const view = P.h('main', {});
    P.win.MGTakeoff.init({ h: P.h, api, view, go() {}, toast() {}, errText: (r) => r.error, state: { info: { busy: false } }, fmtDate: String, fmtTime: String });
    await P.win.MGTakeoff.viewResult({ runId: 'T1' });
    const t = allText(view);
    assert.ok(t.includes('872'), lang);
    assert.ok(t.includes(lang === 'en' ? 'building total (no source in the drawing)' : 'مجموع المبنى (المصدر ليس في الرسمة)'), lang);
  }
});

// ---------- round 6 item 6: display in Arabic ----------
async function resultPage(lang) {
  const P = page(lang); P.load('i18n.js'); P.load('takeoff.js');
  const tk = FX('takeoff-incomplete.json');
  const api = { takeoffGet: async () => ({ ok: true, meta: { id: 'T1', drawing: '/d/piped.dxf', unit: 'mm' }, questions: DEAD, answers: R.emptyAnswers(), memory: R.emptyMemory(), view: R.resultView(tk, DEAD) }), takeoffImage: async () => ({ ok: false }) };
  const view = P.h('main', {});
  P.win.MGTakeoff.init({ h: P.h, api, view, go() {}, toast() {}, errText: (r) => r.error, state: { info: { busy: false } }, fmtDate: String, fmtTime: String });
  return { P, view };
}
const ltr = (view) => view.byTag('span').filter((x) => x.getAttribute('dir') === 'ltr').map((x) => x.textContent);

test('numbers with their units are kept left-to-right, and the verdict words are in the language of the page', async () => {
  const ar = await resultPage('ar');
  await ar.P.win.MGTakeoff.viewResult({ runId: 'T1' });
  assert.ok(ltr(ar.view).includes('0.0347 / 3 psi'), JSON.stringify(ltr(ar.view)));
  assert.ok(ltr(ar.view).includes('1.6522 / 50 mmHg'));
  assert.deepStrictEqual(ar.view.byClass('badge').map((b) => b.textContent), ['ضمن الحد', 'لم يُحكم', 'ضمن الحد']);
  const en = await resultPage('en');
  await en.P.win.MGTakeoff.viewResult({ runId: 'T1' });
  assert.deepStrictEqual(en.view.byClass('badge').map((b) => b.textContent), ['within the limit', 'not judged', 'within the limit']);
});

test('a long option wraps inside its button, its drawing words stay left-to-right, and "if you do not answer" reads right-to-left', async () => {
  const ar = await resultPage('ar');
  await ar.P.win.MGTakeoff.viewQuestions({ runId: 'T1' });
  const btn = ar.view.byClass('qs-ans')[0];
  assert.match(btn.style.cssText, /white-space:normal/);
  assert.match(btn.style.cssText, /height:auto/);
  const why = ar.view.byTag('p').find((p) => p.textContent.startsWith('إن لم تجب: '));
  assert.ok(why, 'the paragraph');
  assert.strictEqual(why.getAttribute('dir'), null);              // the page's own direction, not left-to-right
  assert.deepStrictEqual(why.byTag('span').filter((x) => x.getAttribute('dir') === 'ltr').map((x) => x.textContent), [DEAD.questions[0].blocks.text]);
  // an option that names places on the picture: the Arabic words, then the numbers and drawing words apart, left-to-right
  const q = { id: 'diameter_conflict|O2|35|28', kind: 'diameter_conflict', options: ['layer', 'text'], recommended: 'layer', targets: [],
    places: [{ marks: { candidates: [{ tag: 1, option: 'layer', label: 'layer 35 mm' }, { tag: 2, option: 'text', label: 'text 28 mm' }] } }] };
  assert.deepStrictEqual(T.optionButtons(q).map((o) => [o.value, o.label]), [['layer', '1 · layer 35 mm'], ['text', '2 · text 28 mm']]);
});

// ---------- round 6 item 7: finished runs can be reopened ----------
test('the finished calculation-only runs are listed newest first, with their result, and reopen', async () => {
  const tk = FX('takeoff-incomplete.json');
  const list = R.runList([
    { meta: { id: 'T20261210010000', drawing: '/d/a.dxf', unit: 'cm', started: '2026-12-10T01:00:00Z', finished: '2026-12-10T01:01:00Z' }, tk: FX('takeoff-complete.json') },
    { meta: { id: 'T20261211020000', drawing: 'C:\\x\\b.dxf', unit: 0.1, started: '2026-12-11T02:00:00Z', finished: '2026-12-11T02:03:00Z' }, tk },
    { meta: { id: 'T20261211030000', drawing: '/d/c.dxf', unit: 'mm', started: '2026-12-11T03:00:00Z' }, tk: null },                        // still running or broken off: not listed
    { meta: { id: 'T20261211040000', drawing: '/d/d.dxf', unit: 'mm', started: '2026-12-11T04:00:00Z', finished: '2026-12-11T04:00:05Z', cancelled: true }, tk: null },
    { meta: { id: 'T20261211050000', drawing: '/d/e.dxf', unit: 'm', started: '2026-12-11T05:00:00Z', finished: '2026-12-11T05:00:02Z' }, tk: { status: 'stopped', reason: 'x' } }]);
  assert.deepStrictEqual(list, [
    { id: 'T20261211050000', drawing: 'e.dxf', unit: 'm', started: '2026-12-11T05:00:00Z', result: 'stopped', questions: false },
    { id: 'T20261211020000', drawing: 'b.dxf', unit: '0.1 m', started: '2026-12-11T02:00:00Z', result: 'INCOMPLETE', questions: true },
    { id: 'T20261210010000', drawing: 'a.dxf', unit: 'cm', started: '2026-12-10T01:00:00Z', result: 'COMPLETE', questions: false }]);
  const { view, went, M, P } = startPage();
  M.init({ h: P.h, api: { takeoffList: async () => ({ ok: true, runs: list }), pickDxf: async () => null }, view, go: (n, a) => went.push([n, a]), toast() {}, errText: (r) => r.error,
    state: { info: { units: ['mm', 'cm', 'm'], busy: false } }, fmtDate: (x) => x, fmtTime: String });
  await M.viewStart();
  const rows = view.byTag('tr').filter((r) => r.byTag('td').length);
  assert.deepStrictEqual(rows.map((r) => r.byTag('td').slice(0, 3).map((c) => c.textContent)), [
    ['e.dxf', 'm', 'stopped'], ['b.dxf', '0.1 m', 'INCOMPLETE'], ['a.dxf', 'cm', 'COMPLETE']]);
  rows[1].byTag('button')[0].dispatch('click');
  assert.deepStrictEqual(JSON.parse(JSON.stringify(went)), [['takeoffResult', { runId: 'T20261211020000' }]]);
  assert.match(src('preload.js'), /takeoffList:\s*call\('takeoff:list'\)/);
});

// ---------- round 7: dead ends declared as units without a symbol ----------
test('a dead-end place may be answered "a unit without a symbol", per place or all, with the unit type; never by itself', async () => {
  const q = DEAD.questions.find((x) => x.kind === 'dead_end');
  assert.deepStrictEqual(T.deadPlaces(q), [{ tag: 1, key: '16000,7000', label: '2.0 m' }, { tag: 2, key: '20000,6500', label: '1.5 m' }]);
  // the value the page builds: the chosen places and the type; nothing chosen or no type = no answer
  assert.deepStrictEqual(T.declareValue(q, ['20000,6500'], 'wall_outlet', null), { units: ['20000,6500'], unit_type: 'wall_outlet', rest: null });
  assert.deepStrictEqual(T.declareValue(q, ['20000,6500', '16000,7000'], 'pendant', 'ignore'), { units: ['16000,7000', '20000,6500'], unit_type: 'pendant', rest: 'ignore' });
  assert.strictEqual(T.declareValue(q, [], 'pendant', null), null);
  assert.strictEqual(T.declareValue(q, ['16000,7000'], '', null), null);
  // the main process accepts it against the question, and refuses a place or a type the question does not offer
  const ok = R.applyAnswers(R.emptyAnswers(), DEAD.questions, [{ qid: q.id, value: { units: ['16000,7000'], unit_type: 'bedhead', rest: null } }]);
  assert.deepStrictEqual(ok.doc.answers[q.id], { value: { units: ['16000,7000'], unit_type: 'bedhead', rest: null }, targets: q.targets });
  for (const bad of [{ units: ['1,1'], unit_type: 'bedhead', rest: null }, { units: ['16000,7000'], unit_type: 'sofa', rest: null }, { units: [], unit_type: 'bedhead', rest: null }, { units: ['16000,7000'], unit_type: 'bedhead', rest: 'keep' }]) {
    assert.strictEqual(R.applyAnswers(R.emptyAnswers(), DEAD.questions, [{ qid: q.id, value: bad }]).ok, false, JSON.stringify(bad));
  }
  // after a re-run the question holds the remaining places only: the places declared before stay in the answer
  const later = JSON.parse(JSON.stringify(q)); later.places = later.places.slice(1);
  const before = { units: ['16000,7000'], unit_type: 'pendant', rest: null };
  assert.deepStrictEqual(T.declareValue(later, ['20000,6500'], 'pendant', null, before), { units: ['16000,7000', '20000,6500'], unit_type: 'pendant', rest: null });
  const kept = R.applyAnswers({ format: R.FORMAT, answers: { [q.id]: { value: before, targets: q.targets } } }, [later], [{ qid: q.id, value: { units: ['16000,7000', '20000,6500'], unit_type: 'pendant', rest: null } }]);
  assert.strictEqual(kept.ok, true);
  // one place declared, the other not settled: the question still blocks; with the rest ignored it does not
  assert.strictEqual(T.openBlocking(DEAD.questions, ok.doc), 1);
  const all = R.applyAnswers(R.emptyAnswers(), DEAD.questions, [{ qid: q.id, value: { units: ['16000,7000'], unit_type: 'bedhead', rest: 'ignore' } }]).doc;
  assert.strictEqual(T.openBlocking(DEAD.questions, all), 0);
  // the page: tick place 2, choose "wall outlet", press the button
  const P = page('ar'); P.load('i18n.js'); P.load('takeoff.js');
  const saved = [];
  const api = { takeoffGet: async () => ({ ok: true, meta: { id: 'T1', drawing: '/d/p.dxf', unit: 'mm' }, questions: DEAD, answers: R.emptyAnswers(), memory: R.emptyMemory(), view: R.resultView(null, DEAD) }),
    takeoffAnswer: async (runId, items) => { saved.push(items); const r = R.applyAnswers(R.emptyAnswers(), DEAD.questions, items); return { ok: r.ok, doc: r.doc }; }, takeoffImage: async () => ({ ok: false }) };
  const view = P.h('main', {});
  P.win.MGTakeoff.init({ h: P.h, api, view, go() {}, toast() {}, errText: (r) => r.error, state: { info: { busy: false } }, fmtDate: String, fmtTime: String });
  await P.win.MGTakeoff.viewQuestions({ runId: 'T1' });
  const go = findButton(view, 'هذه وحدات بلا رمز');
  assert.strictEqual(go.getAttribute('disabled'), '');                  // nothing ticked, no type: never by itself
  const boxes = view.byTag('input').filter((i) => i.getAttribute('type') === 'checkbox');
  assert.strictEqual(boxes.length, 2);
  boxes[1].checked = true; boxes[1].dispatch('change');
  assert.strictEqual(go.getAttribute('disabled'), '');                  // the unit type is still not chosen
  const type = view.byTag('select').find((x) => x.getAttribute('aria-label') === 'نوع الوحدة');
  type.value = 'wall_outlet'; type.dispatch('change');
  assert.strictEqual(go.getAttribute('disabled'), null);
  go.dispatch('click'); await tick();
  assert.deepStrictEqual(JSON.parse(JSON.stringify(saved)), [[{ qid: q.id, value: { units: ['20000,6500'], unit_type: 'wall_outlet', rest: null } }]]);
});

test('"the source is not in this drawing" is offered in the language of the page', async () => {
  const q = { id: 'source|O2', kind: 'source', gas: 'O2', text: 't', options: ['cand:0:9', 'not_in_drawing'], recommended: null, targets: ['0:9'], tier: 1,
    places: [{ floor: 'G', whole_floor: true, marks: { candidates: [{ tag: 1, option: 'cand:0:9', label: 'open pipe end', xy: [1, 2] }] } }], blocks: { level: 'gas', text: 'x' } };
  assert.deepStrictEqual(T.optionButtons(q).map((o) => [o.value, o.label]), [['cand:0:9', '1 · open pipe end'], ['not_in_drawing', 'not_in_drawing']]);
  assert.strictEqual(T.OPTION.not_in_drawing, 'المصدر ليس في هذه الرسمة');
  assert.strictEqual(english().tr('المصدر ليس في هذه الرسمة'), 'The source is not in this drawing');
});

// ---------- round 8 item 3: every place of a question, and an answer per place where it may differ ----------
function threeLabels() {
  const place = (h, i) => ({ floor: 'GROUND FLOOR PLAN', sheet: 0, xy: [i, 2], xy_m: [i, 2], title: 'GROUND FLOOR PLAN | text ' + h, picture: 'pictures/amb-' + (i + 1) + '.png', thumbnail: 'pictures/amb-' + (i + 1) + '-floor.png', target: h,
    marks: { texts: [h], candidates: [{ tag: 1, option: 'nearest', label: 'nearest pipe' }, { tag: 2, option: null, label: 'as near' }] } });
  return { id: 'ambiguous_label|O2|15', kind: 'ambiguous_label', gas: 'O2', per_place: true, text: 'three texts', options: ['nearest', 'ignore'], recommended: 'ignore', targets: ['A1', 'B2', 'C3'], tier: 3,
    places: ['A1', 'B2', 'C3'].map(place), blocks: { level: 'verdict', gases: ['O2'], units: 0, flow_lpm: 0, text: 'paths are not judged' } };
}

test('an answer per place: the value keeps the places answered before, and the question is settled when every place has one', () => {
  const q = threeLabels();
  assert.deepStrictEqual(T.placeValue(q, 'B2', 'nearest', null), { per_place: { B2: 'nearest' } });
  const two = T.placeValue(q, 'A1', 'ignore', { per_place: { B2: 'nearest' } });
  assert.deepStrictEqual(two, { per_place: { A1: 'ignore', B2: 'nearest' } });
  assert.deepStrictEqual(T.placeValue(q, 'B2', 'ignore', 'nearest'), { per_place: { B2: 'ignore' } });     // after "same for all": that place alone
  const r1 = R.applyAnswers(R.emptyAnswers(), [q], [{ qid: q.id, value: two }]);
  assert.deepStrictEqual(r1.doc.answers[q.id], { value: two, targets: ['A1', 'B2', 'C3'] });
  assert.strictEqual(T.openBlocking([q], r1.doc), 1);                                    // C3 has no answer yet
  const all = R.applyAnswers(r1.doc, [q], [{ qid: q.id, value: T.placeValue(q, 'C3', 'nearest', two) }]).doc;
  assert.strictEqual(T.openBlocking([q], all), 0);
  assert.strictEqual(T.openBlocking([q], R.applyAnswers(R.emptyAnswers(), [q], [{ qid: q.id, value: 'ignore' }]).doc), 0);   // same for all
  for (const bad of [{ per_place: { ZZ: 'nearest' } }, { per_place: { A1: 'maybe' } }, { per_place: {} }]) assert.strictEqual(R.applyAnswers(R.emptyAnswers(), [q], [{ qid: q.id, value: bad }]).ok, false);
  // a kind that is not answered per place refuses it
  const dq = DEAD.questions.find((x) => x.kind === 'dead_end');
  assert.strictEqual(R.applyAnswers(R.emptyAnswers(), DEAD.questions, [{ qid: dq.id, value: { per_place: { '4C': 'ignore' } } }]).ok, false);
});

test('the question page shows every place in turn (place 2 of 3) with its own picture, and answers that place or all', async () => {
  const q = threeLabels();
  const P = page('ar'); P.load('i18n.js'); P.load('takeoff.js');
  const saved = [], asked = [];
  let doc = R.emptyAnswers();
  const api = { takeoffGet: async () => ({ ok: true, meta: { id: 'T1', drawing: '/d/p.dxf', unit: 'mm' }, questions: { questions: [q], items_to_check_questions: [] }, answers: doc, memory: R.emptyMemory(), view: R.resultView(null, null) }),
    takeoffAnswer: async (runId, items) => { saved.push(items); const r = R.applyAnswers(doc, [q], items); if (r.ok) doc = r.doc; return { ok: r.ok, doc: r.doc }; },
    takeoffImage: async (runId, rel) => { asked.push(rel); return { ok: true, src: 'data:image/png;base64,' + rel }; } };
  const view = P.h('main', {});
  P.win.MGTakeoff.init({ h: P.h, api, view, go() {}, toast() {}, errText: (r) => r.error, state: { info: { busy: false } }, fmtDate: String, fmtTime: String });
  await P.win.MGTakeoff.viewQuestions({ runId: 'T1' }); await tick(); await tick();
  assert.ok(allText(view).includes('الموضع 1 من 3'));
  const img = () => view.byTag('img').map((i) => i.getAttribute('src'))[0];
  assert.strictEqual(img(), 'data:image/png;base64,pictures/amb-1.png');
  findButton(view, 'الموضع التالي').dispatch('click'); await tick(); await tick();
  assert.ok(allText(view).includes('الموضع 2 من 3'));
  assert.strictEqual(img(), 'data:image/png;base64,pictures/amb-2.png');
  // "for this place": nearest, at place 2
  view.byClass('qs-ans').find((b) => b.dataset.scope === 'place' && b.dataset.value === 'nearest').dispatch('click'); await tick();
  assert.deepStrictEqual(JSON.parse(JSON.stringify(saved)), [[{ qid: q.id, value: { per_place: { B2: 'nearest' } } }]]);
  // "same for all"
  view.byClass('qs-ans').find((b) => b.dataset.scope === 'all' && b.dataset.value === 'ignore').dispatch('click'); await tick();
  assert.deepStrictEqual(JSON.parse(JSON.stringify(saved[1])), [{ qid: q.id, value: 'ignore' }]);
  // a question that is not per place has one set of buttons only
  const dq = DEAD.questions.find((x) => x.kind === 'dead_end');
  assert.strictEqual(dq.places.length, 2);
});

// ---------- round 8 item 4 ----------
test('"other" unit in the header reads number then unit; a symbol is "not a medical-gas unit"; a dead end partly declared is not "answered"', async () => {
  const sym = { id: 'symbol|QX', kind: 'symbol', gas: null, text: 't', options: ['terminal', 'plant', 'box', 'line_valve', 'bed', 'not_gas'], recommended: null, targets: ['QX'], tier: 2,
    places: [{ floor: 'G', marks: {} }], blocks: { level: 'units', text: 'x' } };
  const dq = DEAD.questions.find((x) => x.kind === 'dead_end');
  const doc = { questions: [dq, sym], items_to_check_questions: [] };
  const partly = R.applyAnswers(R.emptyAnswers(), doc.questions, [{ qid: dq.id, value: { units: ['16000,7000'], unit_type: 'bedhead', rest: null } }]).doc;
  const P = page('ar'); P.load('i18n.js'); P.load('takeoff.js');
  const api = { takeoffGet: async () => ({ ok: true, meta: { id: 'T1', drawing: '/d/p.dxf', unit: 0.1 }, questions: doc, answers: partly, memory: R.emptyMemory(), view: R.resultView(FX('takeoff-incomplete.json'), doc) }), takeoffImage: async () => ({ ok: false }) };
  const view = P.h('main', {});
  P.win.MGTakeoff.init({ h: P.h, api, view, go() {}, toast() {}, errText: (r) => r.error, state: { info: { busy: false } }, fmtDate: String, fmtTime: String });
  await P.win.MGTakeoff.viewQuestions({ runId: 'T1' }); await tick();
  assert.ok(ltr(view).includes('0.1 m'), JSON.stringify(ltr(view)));                 // one left-to-right run: the number, then the unit
  // the first question is the dead end, one of its two places declared: it still blocks, so no "answered" badge
  assert.deepStrictEqual(view.byClass('qs-head')[0].byClass('badge').map((b) => [b.textContent, b.className]), [['أُجيب جزئيًا', 'badge warn']]);
  assert.strictEqual(view.byClass('qs-li')[0].classList.contains('answered'), false);
  view.byClass('qs-li')[1].dispatch('click'); await tick();
  const labels = view.byClass('qs-ans').map((b) => b.textContent);
  assert.ok(labels.includes('ليس وحدة غاز طبي'), JSON.stringify(labels));
  assert.ok(!labels.some((x) => x.includes('ليست طبقة غاز')));
  assert.strictEqual(english().tr('ليس وحدة غاز طبي'), 'Not a medical-gas unit');
  const res = P.h('main', {});
  P.win.MGTakeoff.init({ h: P.h, api, view: res, go() {}, toast() {}, errText: (r) => r.error, state: { info: { busy: false } }, fmtDate: String, fmtTime: String });
  await P.win.MGTakeoff.viewResult({ runId: 'T1' });
  assert.ok(ltr(res).includes('0.1 m'));
});

// ---------- round 8 item 5 ----------
test('layers with only the colour of a gas sit collapsed under "other layers (not used)", outside the questions and the count', async () => {
  const OTHER = FX('questions-other-layer.json');
  const on = T.onScreen(OTHER);
  assert.deepStrictEqual([on.shown.map((q) => q.id), on.more, on.others.map((q) => q.id)], [['layer_gas|MA4_15', 'layer_gas|O2-22'], 0, ['layer_gas|CL-GRID']]);
  assert.strictEqual(T.openBlocking(on.shown.concat(on.others), R.emptyAnswers()), 2);        // the other layer blocks nothing
  const P = page('ar'); P.load('i18n.js'); P.load('takeoff.js');
  const saved = [];
  const api = { takeoffGet: async () => ({ ok: true, meta: { id: 'T1', drawing: '/d/p.dxf', unit: 'mm' }, questions: OTHER, answers: R.emptyAnswers(), memory: R.emptyMemory(), view: R.resultView(null, OTHER) }),
    takeoffAnswer: async (runId, items) => { saved.push(items); const r = R.applyAnswers(R.emptyAnswers(), OTHER.questions.concat(OTHER.items_to_check_questions), items); return { ok: r.ok, doc: r.doc }; }, takeoffImage: async () => ({ ok: false }) };
  const view = P.h('main', {});
  P.win.MGTakeoff.init({ h: P.h, api, view, go() {}, toast() {}, errText: (r) => r.error, state: { info: { busy: false } }, fmtDate: String, fmtTime: String });
  await P.win.MGTakeoff.viewQuestions({ runId: 'T1' });
  const det = view.byTag('details');
  assert.strictEqual(det.length, 1);
  assert.strictEqual(det[0].getAttribute('open'), null);                                    // collapsed
  assert.ok(det[0].byTag('summary')[0].textContent.includes('طبقات أخرى (غير مستعملة): 1'));
  assert.deepStrictEqual(det[0].byTag('tr').filter((r) => r.byTag('td').length).map((r) => r.byTag('td')[0].textContent), ['CL-GRID']);
  const main = view.byTag('tr').filter((r) => r.byTag('td').length).map((r) => r.byTag('td')[0].textContent);
  assert.deepStrictEqual(main, ['MA4_15', 'O2-22', 'CL-GRID']);                              // the two asked layers, then the collapsed one
  assert.ok(!allText(view).includes('بعد أن تجيب عن هذه'));                                 // it is not "one more question"
  findButton(view, 'اعتمد الكل').dispatch('click'); await tick();
  assert.deepStrictEqual(saved[0].map((x) => x.qid), ['layer_gas|MA4_15', 'layer_gas|O2-22']);   // never the other layer
});

test('a remembered "not a gas layer" on a layer whose name says a gas is shown, not selected, and "confirm all" leaves the row', () => {
  const mem = R.remember(R.emptyMemory(), LAYERS.questions, [{ qid: 'layer_gas|VAC 35mm', value: 'not_gas' }, { qid: 'layer_gas|MA4_15', value: { gas: 'O2', diameter_mm: 15 } }], 'x');
  const rows = T.layerRows(LAYERS.questions, R.emptyAnswers(), mem);
  assert.deepStrictEqual(rows.map((r) => [r.layer, r.value, r.source, r.earlier === undefined ? null : r.earlier]), [
    ['MA4_15', { gas: 'O2', diameter_mm: 15 }, 'earlier', { gas: 'O2', diameter_mm: 15 }],
    ['O2-22', { gas: 'O2', diameter_mm: 22 }, 'proposal', null],
    ['VAC 35mm', { gas: 'VAC', diameter_mm: 35 }, 'earlier_not_gas', 'not_gas']]);
  const all = T.confirmAll(rows, {});
  assert.deepStrictEqual([all.items.map((x) => x.qid), all.remaining], [['layer_gas|MA4_15', 'layer_gas|O2-22'], 1]);
  // the engineer's own choice on that row is confirmed like any other
  assert.deepStrictEqual(T.confirmAll(rows, { 'layer_gas|VAC 35mm': 'not_gas' }).items.map((x) => x.value)[2], 'not_gas');
});

// ---------- round 8 item 1: nothing that is not text or an element reaches the page ----------
// one question of every kind the takeoff asks (the two real fixtures, the others built to the same shape)
function everyKind() {
  const place = (cands) => ({ floor: 'GROUND FLOOR PLAN', sheet: 0, xy: [1, 2], xy_m: [1, 2], title: 'GROUND FLOOR PLAN | title', picture: 'pictures/a-1.png', thumbnail: 'pictures/a-1-floor.png', marks: cands ? { candidates: cands } : {} });
  const q = (kind, options, recommended, cands, level) => ({ id: kind + '|x', kind, gas: 'O2', text: 'English text of ' + kind, options, recommended, targets: ['t1'], tier: 2, places: [place(cands)],
    blocks: { level: level || 'gas', gases: ['O2'], units: 1, flow_lpm: 10, text: 'gas O2 is not calculated' } });
  return [].concat(WEAK.questions, DEAD.questions, [
    q('colour_conflict', ['layer', 'VAC'], 'VAC'), q('gas_conflict', ['layer', 'N2O'], 'layer'),
    q('diameter_conflict', ['layer', 'text'], 'layer', [{ tag: 1, option: 'layer', label: 'layer 35 mm' }, { tag: 2, option: 'text', label: 'text 28 mm' }]),
    q('ambiguous_label', ['nearest', 'ignore'], 'ignore', [{ tag: 1, option: 'nearest', label: 'nearest pipe 22 mm' }]),
    q('text_conflict', ['text:1A', 'text:2B', 'computed'], null, [{ tag: 1, option: 'text:1A', label: 'text 22 mm' }, { tag: 2, option: 'text:2B', label: 'text 15 mm' }]),
    q('attach', ['attach', 'not_attached'], 'attach'), q('source', ['n1'], null, [{ tag: 1, option: 'n1', label: 'open end' }]),
    q('source_choice', ['n7', 'n9'], 'n7', [{ tag: 1, option: 'n7', label: 'plant A' }, { tag: 2, option: 'n9', label: 'plant B' }]),
    q('symbol', ['terminal', 'plant', 'box', 'line_valve', 'bed', 'not_gas'], null), q('department', ['ward', 'theatre'], null),
    q('size_differs', ['keep_written', 'use_computed'], 'keep_written', null, 'none')]);
}
const badText = (root) => { const out = []; const walk = (n) => { for (const k of n.children || []) { if (k.nodeType === 3 && /\[object|\bnull\b|\bundefined\b/.test(k.textContent)) out.push(k.textContent); walk(k); } }; walk(root); return out; };

test('no view shows "[object …]", "null" or "undefined": every page, every question kind, both languages', async () => {
  const qs = everyKind();
  assert.deepStrictEqual(Array.from(new Set(qs.map((x) => x.kind))).sort(), Object.keys(T.KIND_TITLE).sort());
  const doc = { questions: qs, items_to_check_questions: [] };
  for (const lang of ['ar', 'en']) {
    for (const tk of [FX('takeoff-incomplete.json'), FX('takeoff-complete.json'), { status: 'stopped', reason: 'UnitSanityError: x', units_that_pass: [0.01] }]) {
      const P = page(lang); P.load('i18n.js'); P.load('takeoff.js');
      const partly = R.applyAnswers(R.emptyAnswers(), qs, [{ qid: 'dead_end|O2|GROUND FLOOR PLAN', value: { units: ['16000,7000'], unit_type: 'bedhead', rest: null } }, { qid: 'attach|x', value: 'attach' }]).doc;
      const api = { takeoffGet: async () => ({ ok: true, meta: { id: 'T1', drawing: '/d/p.dxf', unit: 0.1 }, questions: doc, answers: partly, memory: R.emptyMemory(), view: R.resultView(tk, doc), result: { status: 'x', message: 'm' } }),
        takeoffImage: async () => ({ ok: true, src: 'data:image/png;base64,AA==' }), takeoffList: async () => ({ ok: true, runs: [{ id: 'T1', drawing: 'p.dxf', unit: '0.1 m', started: 'd', result: 'INCOMPLETE', questions: true }] }), pickDxf: async () => null };
      for (const name of ['viewStart', 'viewRun', 'viewQuestions', 'viewResult']) {
        const view = P.h('main', {});
        P.win.MGTakeoff.init({ h: P.h, api, view, go() {}, toast() {}, errText: (r) => r.error, state: { info: { units: ['mm', 'cm', 'm'], busy: false } }, fmtDate: String, fmtTime: String });
        await P.win.MGTakeoff[name]({ runId: 'T1' });
        assert.deepStrictEqual(badText(view), [], lang + ' ' + name + ' first question');
        if (name === 'viewQuestions') {
          const items = view.byClass('qs-li');
          for (let k = 0; k < items.length; k++) {                      // every picture question in turn
            view.byClass('qs-li')[k].dispatch('click'); await tick(); await tick();
            assert.deepStrictEqual(badText(view), [], lang + ' question ' + k);
          }
        }
      }
    }
  }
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

// ---------- round 9: the questions page and the result count the same blocking questions ----------
test('after an answers round trip the questions page counts what the result and the workbook count', () => {
  const base = DEAD.questions.find((x) => x.kind === 'dead_end');
  const mk = (id) => Object.assign(JSON.parse(JSON.stringify(base)), { id });
  // the run applied "ignore" to A and still asks it (an answer that did not settle it); B is new, unanswered
  const qd = { questions: [mk('dead_end|O2|A'), mk('dead_end|O2|B')], items_to_check_questions: [mk('dead_end|O2|C')],
    answers_seen: { 'dead_end|O2|A': 'ignore', 'dead_end|O2|C': 'ignore' } };
  const doc = R.applyAnswers(R.emptyAnswers(), qd.questions.concat(qd.items_to_check_questions),
    [{ qid: 'dead_end|O2|A', value: 'ignore' }, { qid: 'dead_end|O2|C', value: 'ignore' }]).doc;
  const tk = { status: 'questions', calc: { status: 'INCOMPLETE', gases: {}, summary: { questions_open: 3, items_to_check_rows: 1 } } };
  const all = qd.questions.concat(qd.items_to_check_questions);
  assert.strictEqual(T.openBlocking(all, doc, qd.answers_seen), R.resultView(tk, qd).blocking);
  assert.strictEqual(T.openBlocking(all, doc, qd.answers_seen), 3);
  // an answer given since the run settles its question on the page (and the next run's count follows)
  const later = R.applyAnswers(doc, all, [{ qid: 'dead_end|O2|B', value: 'remove' }]).doc;
  assert.strictEqual(T.openBlocking(all, later, qd.answers_seen), 2);
  // the page counts every question the run asks, not only the ones on screen
  const src = fs.readFileSync(path.join(__dirname, '..', 'renderer', 'takeoff.js'), 'utf8');
  assert.match(src, /openBlocking\(asked, doc, seen\)/);
});

// ---------- round 9: one option label per place in the pager, the note of a place without a picture ----------
test('a per-place question labels each option once, from the place shown; a place beyond the pictures says so', async () => {
  const pl = (i) => ({ sheet: 0, floor: 'F', xy: [i, 0], target: 'H' + i, title: 't' + i,
    marks: { texts: ['H' + i], candidates: [{ tag: 1, option: 'nearest', label: 'nearest pipe' }, { tag: 2, option: null, label: 'as near' }] } });
  const q = { id: 'ambiguous_label|MA4|12', kind: 'ambiguous_label', gas: 'MA4', per_place: true, options: ['nearest', 'ignore'], recommended: 'ignore',
    targets: Array.from({ length: 22 }, (_, i) => 'H' + i), places: Array.from({ length: 22 }, (_, i) => pl(i)), text: 'x', tier: 3,
    blocks: { level: 'verdict', gases: ['MA4'], units: 0, flow_lpm: 0, text: 'y' } };
  assert.deepStrictEqual(T.optionButtons(q, 13).map((o) => [o.value, o.label]), [['nearest', '1 · nearest pipe'], ['ignore', 'ignore']]);
  assert.deepStrictEqual(T.optionButtons(q).map((o) => [o.value, o.label]), [['nearest', '1 · nearest pipe'], ['ignore', 'ignore']]);
  q.places[21].picture_note = 'no picture: only the first 30 places of a question have one; this place is listed';
  const P = page('en'); P.load('i18n.js'); P.load('takeoff.js');
  const doc = { questions: [q], items_to_check_questions: [] };
  const api = { takeoffGet: async () => ({ ok: true, meta: { id: 'T1', drawing: '/d/p.dxf', unit: 'mm' }, questions: doc, answers: R.emptyAnswers(), memory: R.emptyMemory(), view: R.resultView(null, doc) }),
    takeoffImage: async () => ({ ok: true, src: 'data:image/png;base64,AA==' }) };
  const view = P.h('main', {});
  P.win.MGTakeoff.init({ h: P.h, api, view, go() {}, toast() {}, errText: (r) => r.error, state: { info: { busy: false } }, fmtDate: String, fmtTime: String });
  await P.win.MGTakeoff.viewQuestions({ runId: 'T1' }); await tick(); await tick();
  assert.ok(!/1, 1/.test(allText(view)), 'a run of tags "1, 1, ..." in a button');
  for (let k = 0; k < 21; k++) { findButton(view, 'Next place').dispatch('click'); await tick(); await tick(); }
  assert.ok(allText(view).includes('only the first 30 places of a question have one'), allText(view).slice(0, 300));
});

test('a building total partly unknown shows the known sum as a lower bound with the count of groups without a formula, never as the total', async () => {
  const tk = FX('takeoff-complete.json');
  Object.assign(tk.calc.gases.O2, { status: 'source_not_in_drawing', source_flow_lpm: null, source_flow_basis: 'building total (no source in the drawing)',
    not_judged_because: ['the source is not in this drawing (engineer\'s answer): flows are given, no pressure drop is calculated'] });
  delete tk.calc.gases.O2.index_path;
  tk.calc.building_flows = { O2: { flow_lpm: null, known_lpm: 1007.5, unknown_groups: 3, basis: 'direct sum of group flows (no diversity between groups)' } };
  const o2 = R.resultView(tk, { questions: [] }).gases.find((g) => g.gas === 'O2');
  assert.deepStrictEqual([o2.sourceFlow, o2.sourceFlowAtLeast, o2.sourceFlowUnknownGroups], ['unknown', 1007.5, 3]);
  // a total that is known, or a figure at the source, has no lower bound
  const tk2 = FX('takeoff-complete.json');
  tk2.calc.building_flows = { O2: { flow_lpm: 500, known_lpm: 500, unknown_groups: 0 } };
  const o2b = R.resultView(tk2, { questions: [] }).gases.find((g) => g.gas === 'O2');
  assert.deepStrictEqual([o2b.sourceFlowAtLeast, o2b.sourceFlowUnknownGroups], [null, null]);
  for (const lang of ['ar', 'en']) {
    const P = page(lang); P.load('i18n.js'); P.load('takeoff.js');
    const api = { takeoffGet: async () => ({ ok: true, meta: { id: 'T1', drawing: '/d/p.dxf', unit: 'mm' }, questions: { questions: [] }, answers: R.emptyAnswers(), memory: R.emptyMemory(), view: R.resultView(tk, { questions: [] }) }) };
    const view = P.h('main', {});
    P.win.MGTakeoff.init({ h: P.h, api, view, go() {}, toast() {}, errText: (r) => r.error, state: { info: { busy: false } }, fmtDate: String, fmtTime: String });
    await P.win.MGTakeoff.viewResult({ runId: 'T1' });
    const t = allText(view);
    if (lang === 'en') {
      assert.ok(t.includes('at least 1007.5'), t);
      assert.ok(t.includes('3 groups without a formula'), t);
      assert.ok(!/unknown\s*\(building total/.test(t), 'the known part hidden behind "unknown"');
    } else {
      assert.ok(t.includes('على الأقل 1007.5'), t);
      assert.ok(t.includes('3 مجموعات بلا معادلة'), t);
    }
  }
});
