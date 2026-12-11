'use strict';
// Engine 5.0 (legend mode) in the application: the automatic run goes check -> draw (legend), stops at the legend
// questions of that draw, and a draw without open questions goes on to the edit file; the legend answers are written in
// the "legend" section the engine reads; the results put COMPLETE / INCOMPLETE first.
const test = require('node:test');
const assert = require('node:assert');
const { nextStep, afterQuestions, drawStart } = require('../lib/chain');
const AN = require('../lib/answers');

const ok = { status: 'checked', check: { ready: true, items: [] } };
test('legend: a ready check goes straight to the draw (no reading questions), even with an engine that asks', () => {
  assert.deepStrictEqual(nextStep('check', ok, { runId: 'R1', asks: true, legend: true }), { kind: 'draw' });
  assert.deepStrictEqual(nextStep('check', ok, { runId: 'R1', asks: true }), { kind: 'questions', stage: 'reading' });
  assert.deepStrictEqual(drawStart({ chain: true }, { asks: true, legend: true }), { kind: 'draw', decisionsFrom: null });
});
test('legend: a draw with open legend questions stops at them, whether it routed or stopped', () => {
  const lg = { status: 'INCOMPLETE', open_questions: 3 };
  assert.deepStrictEqual(nextStep('draw', { status: 'stopped', legend: lg }, { runId: 'R2', legend: true, asks: true }), { stop: 'questions', runId: 'R2' });
  assert.deepStrictEqual(nextStep('draw', { status: 'done', legend: lg, outlets: { routed: 1, marked: 4 } }, { runId: 'R2', legend: true, asks: true }), { stop: 'questions', runId: 'R2' });
});
test('legend: a done draw without open questions goes to the edit file (no crossing questions, no repair)', () => {
  const r = { status: 'done', mode: 'legend', legend: { status: 'COMPLETE', open_questions: 0 }, outlets: { routed: 4, marked: 4 } };
  assert.deepStrictEqual(nextStep('draw', r, { runId: 'R3', legend: true, asks: true, hasKey: true }), { kind: 'edit', fromRunId: 'R3', skipped: 'repair_not_needed' });
  const r2 = Object.assign({}, r, { outlets: { routed: 2, marked: 4 } });
  assert.deepStrictEqual(nextStep('draw', r2, { runId: 'R3', legend: true, asks: true, hasKey: true }), { kind: 'edit', fromRunId: 'R3', skipped: 'repair_not_for_auto' });
  assert.deepStrictEqual(nextStep('draw', { status: 'stopped', legend: { open_questions: 0 } }, { runId: 'R3', legend: true }), { stop: 'failed' });
});
test('legend: Continue on the legend questions starts the next legend draw', () => {
  assert.deepStrictEqual(afterQuestions('legend', { runId: 'R2' }), { kind: 'draw', legendFrom: 'R2' });
});

// ---- the legend section of the answers file
const corridors = { id: 'aa00000000000001', kind: 'corridors', stage: 'legend', floor: 'F5', writes: 'corridors',
  subjects: [{ key: 'F5|R3', floor: 'F5', region: 'R3', signature: { floor_name: 'SECOND', centroid_m: [1, 2], label: '' } },
    { key: 'F5|R13', floor: 'F5', region: 'R13', signature: { floor_name: 'SECOND', centroid_m: [5, 6], label: 'CORRIDOR' } }],
  answers: [{ value: 'corridor', text: 'corridor' }, { value: 'not corridor', text: 'not a corridor' }],
  suggestion: { by: 'engine', answers: { 'F5|R3': 'corridor', 'F5|R13': 'not corridor' } } };
const riser = { id: 'aa00000000000002', kind: 'riser', stage: 'legend', floor: 'F4', writes: 'risers', subjects: [{ key: 'THIRD FLOOR PLAN', candidates: 2 }],
  answers: [{ value: 'c0', text: 'shaft R71: the corridor point beside it', xy_m: [78.93, 544.14] }, { value: 'c1', text: 'shaft R78', xy_m: [71.73, 544.14] },
    { value: 'none', text: 'none of these (give the point in the answers file)' }], suggestion: null };
const capacity = { id: 'aa00000000000003', kind: 'unit_capacity', stage: 'legend', floor: 'F1', writes: 'unit_capacity', subjects: [{ key: 'ICU Bridge' }],
  answers: [1, 2, 3, 4].map((n) => ({ value: n, text: n + ' patients per unit' })), suggestion: { by: 'engine', answers: { 'ICU Bridge': 1 } } };
const roomBlock = { id: 'aa00000000000004', kind: 'room_block', stage: 'legend', floor: 'F3', writes: 'room_blocks', subjects: [{ key: 'ward', rooms: 12 }],
  answers: [{ value: 'Patient BHU 3 GASES', text: 'Patient BHU 3 GASES' }, { value: 'none', text: 'no medical gas unit in these rooms' }],
  suggestion: { by: 'engine', answers: { ward: 'Patient BHU 3 GASES' } } };
const frame = { id: 'aa00000000000005', kind: 'sheet_frame', stage: 'legend', floor: 'F10', writes: 'frames', subjects: [{ key: '-1|2|3|4', bbox_m: [-1, 2, 3, 4] }],
  answers: [{ value: 'frame', text: 'sheet frame' }, { value: 'building', text: 'part of the building' }], suggestion: null };
const boxes = { id: 'aa00000000000006', kind: 'valve_box', stage: 'legend', floor: 'F1', writes: 'valve_boxes', subjects: [{ key: 'F1|Z1' }, { key: 'F1|Z2' }],
  answers: [{ value: 'accept', text: 'place it' }, { value: 'skip', text: 'do not place' }], suggestion: { by: 'engine', answers: { 'F1|Z1': 'accept', 'F1|Z2': 'accept' } } };

test('legend answers go to the legend section in the engine\'s shapes, and read back as the card\'s choice', () => {
  let a = AN.mergeAnswers(null, corridors, { action: 'set', values: { 'F5|R3': 'corridor', 'F5|R13': 'not corridor' } });
  assert.deepStrictEqual(a.legend.corridors, [
    { floor: 'F5', region: 'R3', signature: corridors.subjects[0].signature, corridor: true },
    { floor: 'F5', region: 'R13', signature: corridors.subjects[1].signature, corridor: false }]);
  a = AN.mergeAnswers(a, riser, { action: 'set', values: { 'THIRD FLOOR PLAN': 'c1' } });
  assert.deepStrictEqual(a.legend.risers['THIRD FLOOR PLAN'], { xy_m: [71.73, 544.14], basis: 'shaft R78' });
  a = AN.mergeAnswers(a, capacity, { action: 'set', values: { 'ICU Bridge': '2' } });          // a <select> gives a string
  assert.strictEqual(a.legend.unit_capacity['ICU Bridge'], 2);
  a = AN.mergeAnswers(a, frame, { action: 'set', values: { '-1|2|3|4': 'frame' } });
  assert.deepStrictEqual(a.legend.frames, [{ bbox_m: [-1, 2, 3, 4], answer: 'frame' }]);
  a = AN.mergeAnswers(a, boxes, { action: 'all_as_suggested' });
  assert.deepStrictEqual(a.legend.valve_boxes, { 'F1|Z1': 'accept', 'F1|Z2': 'accept' });
  assert.deepStrictEqual(AN.validateShape(a), []);
  assert.deepStrictEqual(AN.choiceOf(a, corridors).values, { 'F5|R3': 'corridor', 'F5|R13': 'not corridor' });
  assert.deepStrictEqual(AN.choiceOf(a, riser).values, { 'THIRD FLOOR PLAN': 'c1' });
  assert.deepStrictEqual(AN.choiceOf(a, capacity).values, { 'ICU Bridge': 2 });
  assert.deepStrictEqual(AN.choiceOf(a, frame).values, { '-1|2|3|4': 'frame' });
  a = AN.mergeAnswers(a, riser, { action: 'set', values: { 'THIRD FLOOR PLAN': 'none' } });
  assert.strictEqual(a.legend.risers['THIRD FLOOR PLAN'], 'none');
  assert.deepStrictEqual(AN.choiceOf(a, riser).values, { 'THIRD FLOOR PLAN': 'none' });
  a = AN.mergeAnswers(a, corridors, { action: 'clear', keys: ['F5|R3'] });
  assert.deepStrictEqual(a.legend.corridors.map((x) => x.region), ['R13']);
  assert.ok(!('legend' in AN.forEngine(AN.emptyAnswers())) || AN.forEngine(AN.emptyAnswers()).legend === undefined, 'an empty legend section is not sent');
  assert.deepStrictEqual(AN.forEngine(a).legend.unit_capacity, { 'ICU Bridge': 2 });
});
test('room_block: another standard block from the legend list is accepted only when the main process names the list', () => {
  assert.throws(() => AN.mergeAnswers(null, roomBlock, { action: 'set', values: { ward: 'ICU Bridge' } }), /not offered/);
  const a = AN.mergeAnswers(null, roomBlock, { action: 'set', values: { ward: 'ICU Bridge' } }, { legendBlocks: ['ICU Bridge', 'Patient BHU 3 GASES'] });
  assert.strictEqual(a.legend.room_blocks.ward, 'ICU Bridge');
  assert.throws(() => AN.mergeAnswers(null, roomBlock, { action: 'set', values: { ward: 'Made Up' } }, { legendBlocks: ['ICU Bridge'] }), /not offered/);
});
test('legend cards with a suggestion offer "accept as proposed"; a riser card without one does not', () => {
  const Q = require('../renderer/questions.js');
  assert.strictEqual(Q.offersAll(corridors), true);
  assert.strictEqual(Q.offersAll(riser), false);
});

test('main.js: a legend project runs its draws in legend mode with the learning store under the data folder; the bridge names the new actions', () => {
  const fs = require('fs'), path = require('path');
  const main = fs.readFileSync(path.join(__dirname, '..', 'main.js'), 'utf8');
  assert.match(main, /if \(mode === 'legend'\) p\.mode = 'legend';/);
  assert.match(main, /const legendRun = \(p, b\) => !!\(p && p\.mode === 'legend' && hasLegend\(b\)\);/);
  assert.match(main, /if \(legend\) \{ spec\.mode = 'legend'; spec\.learning_store = learningFile\(\); \}/);
  assert.match(main, /const learningFile = \(\) => path\.join\(dir\('learning'\), 'learning-store\.json'\);/);
  const preload = fs.readFileSync(path.join(__dirname, '..', 'preload.js'), 'utf8');
  for (const [k, ch] of [['learningList', 'learning:list'], ['learningSettle', 'learning:settle'], ['learningDelete', 'learning:delete'], ['legendBlocks', 'legend:blocks'], ['legendPicture', 'legend:picture']]) {
    assert.match(preload, new RegExp(`${k}: call\\('${ch}'\\)`));
    assert.match(main, new RegExp(`ipcMain\\.handle\\('${ch}'`));
  }
});

// ---- B1: engine 5.0 in the new-project page
const { page } = require('./fakedom');
function newProject(lang, calls) {
  const p = page(lang);
  for (const f of ['i18n.js', 'rules-ar.js', 'rules-en.js', 'steps.js', 'stages.js', 'newproject.js']) p.load(f);
  const view = p.h('div', {});
  const state = { draft: { drawing: '/x/a.dxf', unit: 'm' }, settings: { hasKey: false }, info: { units: ['mm', 'cm', 'm'], memoryGb: 16 },
    bundles: [{ name: 'medgas-architect', version: '4.1', asks: true, legend: false }, { name: 'medgas-architect', version: '5.0', asks: true, legend: true }] };
  const api = { createProject: async (spec) => { calls.push(spec); return { ok: false, error: 'x' }; } };
  p.win.viewNewProject({ h: p.h, api, state, go() {}, toast() {}, errText: String, ERR: {}, view,
    architect: () => state.bundles, defaultBundle: () => state.bundles[0] });
  return { p, view };
}
const tick = () => new Promise((r) => setImmediate(r));
test('new project: the default engine stays as it is; picking 5.0 says so and creates a legend project', async () => {
  for (const lang of ['ar', 'en']) {
    const calls = [];
    const { view } = newProject(lang, calls);
    const sel = view.byTag('select')[0];
    const hint = view.byClass('np-legend')[0];
    assert.ok(hint && hint.hidden, 'the legend hint is hidden with the default engine');
    view.byClass('np-go')[0].dispatch('click'); await tick();
    assert.strictEqual(calls[0].mode, undefined);
    sel.value = '5.0'; sel.dispatch('change');
    assert.ok(!hint.hidden);
    if (lang === 'ar') assert.match(hint.textContent, /وضع الدليل/); else assert.match(hint.textContent, /legend mode/i);
    view.byClass('np-go')[0].disabled = false;
    view.byClass('np-go')[0].dispatch('click'); await tick();
    assert.strictEqual(calls[1].mode, 'legend', lang);
  }
});
