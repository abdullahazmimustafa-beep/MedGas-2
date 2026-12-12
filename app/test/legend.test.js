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
  assert.match(main, /if \(legend\) \{ spec\.mode = 'legend'; spec\.learning_store = learningFile\(\); spec\.learning_key = projectId; \}/);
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

// ---- B2: the questions page with the legend cards (the cards of a real run's shapes)
const legendCard = (id, kind, extra) => Object.assign({ id, kind, stage: 'legend', floor: 'F1', picture: { floor: 'F1' }, default: { answer: 'x' } }, extra);
function legendCards() {
  const many = Array.from({ length: 30 }, (_, i) => legendCard('bb' + String(i).padStart(14, '0'), 'valve_box', { writes: 'valve_boxes',
    subjects: [{ key: 'F1|Z' + i, block: 'AVSU 3 GASES', gases: ['O2', 'MA4', 'VAC'], rooms: ['Ward 1'] }],
    answers: [{ value: 'accept', text: 'place it' }, { value: 'skip', text: 'do not place' }], suggestion: { by: 'engine', answers: { ['F1|Z' + i]: 'accept' } } }));
  return [corridors, riser, capacity, roomBlock, frame,
    legendCard('ab00000000000009', 'riser', { writes: 'risers', subjects: [{ key: 'region 4', candidates: 0 }], answers: [], suggestion: null })].concat(many);
}
async function questionsPage(lang, saved) {
  const p = page(lang);
  for (const f of ['i18n.js', 'questions.js']) p.load(f);
  const view = p.h('div', {});
  const pics = [];
  const api = {
    project: async () => ({ id: 'P1', name: 'H' }),
    questions: async () => ({ ok: true, stage: 'legend', questions: { stage: 'legend', page_size: 25, summary: { cards: 36 }, cards: legendCards() }, choices: {}, started: '2026-12-11' }),
    questionImage: async () => ({ ok: true, src: 'data:image/png;base64,AA' }),
    saveAnswer: async (pid, rid, cid, choice) => { saved.push([cid, choice]); return { ok: true, choice: { values: choice.values || {}, notSure: false, note: '' } }; },
    legendPicture: async (pid, rid, name) => { pics.push(name); return { ok: true, src: 'data:image/png;base64,BB' }; },
    legendBlocks: async () => ({ ok: true, blocks: [{ name: 'Patient BHU 3 GASES', role: 'terminal_unit', gases: ['O2'] }, { name: 'ICU Bridge', role: 'terminal_unit', gases: ['O2', 'VAC'] }, { name: 'AVSU', role: 'valve_box' }] }),
  };
  p.win.MGQuestions.init({ h: p.h, api, toast() {}, go() {}, errText: String, fmtDate: String, state: { info: { busy: false } }, view });
  await p.win.MGQuestions.view({ projectId: 'P1', runId: 'R1' });
  return { p, view, pics };
}
test('the legend questions: 25 cards on screen and the rest counted, never a card without options, every card with its options', async () => {
  for (const lang of ['ar', 'en']) {
    const saved = [];
    const { view } = await questionsPage(lang, saved);
    const items = view.byClass('qs-li');
    assert.strictEqual(items.length, 25, lang);
    const chips = view.byClass('chip').map((c) => c.textContent).join(' | ');
    assert.match(chips, lang === 'ar' ? /أسئلة أخرى بعد هذه: 10/ : /more questions after these: 10/i);
    assert.match(chips, lang === 'ar' ? /بلا خيارات \(في قائمة البنود\): 1/ : /without options \(in the items list\): 1/i);
    assert.match(view.byTag('h1')[0].textContent, lang === 'ar' ? /أسئلة الدليل/ : /Legend questions/);
    // the first card: corridors per floor, one toggle per region and "confirm the floor"
    const side = view.byClass('qs-side')[0];
    assert.strictEqual(side.byClass('qs-row').length, 3, 'header + two regions');
    const confirm = side.byTag('button').find((b) => /أكّد ممرات هذا الطابق|Confirm this floor/.test(b.textContent));
    assert.ok(confirm, lang);
    confirm.dispatch('click'); await tick();
    assert.deepStrictEqual(JSON.parse(JSON.stringify(saved[0])), [corridors.id, { action: 'all_as_suggested' }]);
    if (lang === 'en') assert.ok(!/[؀-ۿ]/.test(side.textContent), 'Arabic left on the English side: ' + side.textContent);
  }
});
test('each legend kind shows its options: riser numbered by the picture and "not on this floor", capacity 1-4, room block with the block picture and another block', async () => {
  const saved = [];
  const { view, pics } = await questionsPage('en', saved);
  const items = view.byClass('qs-li');
  const side = () => view.byClass('qs-side')[0];
  items[1].dispatch('click'); await tick();
  let t = side().textContent;
  assert.match(t, /Where does the riser serve this floor\?/);
  assert.match(t, /Point c0 on the picture · shaft R71/);
  assert.match(t, /None of these: this floor is not connected until its riser is given/);
  assert.ok(!/answers file/.test(t), 'the app never asks to edit the answers file');
  items[2].dispatch('click'); await tick();
  t = side().textContent;
  for (const n of ['1 patient per unit', '2 patients per unit', '3 patients per unit', '4 patients per unit']) assert.ok(t.includes(n), n + ' in ' + t);
  items[3].dispatch('click'); await tick(); await tick();
  t = side().textContent;
  assert.match(t, /Which standard block serves these rooms\?/);
  assert.match(t, /Standard block: Patient BHU 3 GASES/);
  assert.ok(pics.includes('Patient BHU 3 GASES'));
  const other = side().byTag('select')[0];
  assert.deepStrictEqual(JSON.parse(JSON.stringify(other.children.map((o) => o.textContent))), ['— another standard block from the legend —', 'ICU Bridge · O2 VAC']);
  other.value = 'ICU Bridge'; other.dispatch('change'); await tick();
  assert.deepStrictEqual(JSON.parse(JSON.stringify(saved.pop())), [roomBlock.id, { action: 'set', values: { ward: 'ICU Bridge' } }]);
  items[4].dispatch('click'); await tick();
  t = side().textContent;
  assert.match(t, /sheet frame/i); assert.match(t, /Part of the building/);
});

// ---- B3: "What the app learned"
const L = require('../lib/learning');
const storeDoc = { format: 'medgas-learning/1.0', entries: {
  aaa: { kind: 'room_block', evidence: { room_kind: 'ward' }, state: 'active', answers: [{ answer: 'Patient BHU 3 GASES', source: 'hospital-a.dxf', date: '2026-12-11', by: 'engineer' }],
    sources: ['hospital-a.dxf'], times_applied: 3, text: "Rooms of kind 'ward' take the block: Patient BHU 3 GASES" },
  bbb: { kind: 'unit_capacity', evidence: { block: 'ICU Bridge' }, state: 'DISPUTED', answers: [{ answer: 2, source: 'a.dxf', date: '2026-12-10', by: 'engineer' }, { answer: 1, source: 'b.dxf', date: '2026-12-11', by: 'engineer' }],
    sources: ['a.dxf', 'b.dxf'], times_applied: 0, text: "One 'ICU Bridge' serves 2 patient(s)" } } };
async function learnedPage(lang, calls, doc) {
  const p = page(lang);
  for (const f of ['i18n.js', 'learned.js']) p.load(f);
  const view = p.h('div', {});
  let d = doc;
  const api = { learningList: async () => ({ ok: true, rows: L.listing(d) }),
    learningSettle: async (id, a) => { calls.push(['settle', id, a]); d = L.settle(d, id, a, '2026-12-12'); return { ok: true, rows: L.listing(d) }; },
    learningDelete: async (id) => { calls.push(['delete', id]); d = L.remove(d, id); return { ok: true, rows: L.listing(d) }; } };
  p.win.MGLearned.init({ h: p.h, api, toast() {}, go() {}, view });
  await p.win.MGLearned.view();
  return { p, view };
}
test('the learned page lists each entry (text, kind, source, date, times applied, state), settles a dispute and deletes with a second click', async () => {
  for (const lang of ['ar', 'en']) {
    const calls = [];
    const { view } = await learnedPage(lang, calls, storeDoc);
    assert.match(view.byTag('h1')[0].textContent, lang === 'ar' ? /ما تعلّمه التطبيق/ : /What the app learned/);
    let rows = view.byTag('tbody')[0].children;
    assert.strictEqual(rows.length, 2);
    const cells = rows[0].children.map((c) => c.textContent);
    assert.deepStrictEqual(cells.slice(0, 5), ["Rooms of kind 'ward' take the block: Patient BHU 3 GASES", lang === 'ar' ? 'بلوك نوع الغرفة' : 'Block of a room kind', 'hospital-a.dxf', '2026-12-11', '3']);
    assert.match(rows[0].textContent, lang === 'ar' ? /نشط/ : /ACTIVE/);
    assert.match(rows[1].textContent, lang === 'ar' ? /متعارض/ : /DISPUTED/);
    const pick = rows[1].byTag('button').find((b) => /اعتمد: 1|Use: 1/.test(b.textContent));
    pick.dispatch('click'); await tick();
    assert.deepStrictEqual(calls.pop(), ['settle', 'bbb', 1]);
    rows = view.byTag('tbody')[0].children;
    assert.match(rows[1].textContent, lang === 'ar' ? /نشط/ : /ACTIVE/);
    const del = rows[0].byTag('button').find((b) => /احذف|Delete/.test(b.textContent));
    del.dispatch('click'); await tick();
    assert.strictEqual(calls.length, 0, 'the first click only asks to confirm');
    del.dispatch('click'); await tick();
    assert.deepStrictEqual(calls.pop(), ['delete', 'aaa']);
    assert.strictEqual(view.byTag('tbody')[0].children.length, 1);
    if (lang === 'en') assert.ok(!/[؀-ۿ]/.test(view.textContent), 'Arabic left: ' + view.textContent);
  }
});
test('the learned page is in the main navigation and in the page', () => {
  const fs = require('fs'), path = require('path');
  const html = fs.readFileSync(path.join(__dirname, '..', 'renderer', 'index.html'), 'utf8');
  assert.match(html, /<button data-go="learned" data-tr>ما تعلّمه التطبيق<\/button>/);
  assert.match(html, /<script src="learned\.js"><\/script>/);
  assert.match(fs.readFileSync(path.join(__dirname, '..', 'renderer', 'app.js'), 'utf8'), /learned: \(\) => window\.MGLearned\.view\(\)/);
});

// ---- B4: the results of a legend draw: COMPLETE / INCOMPLETE first, the completeness items, the label layer
const legendRun = (status, extra) => ({ id: 'R9', meta: { kind: 'draw', legend: true, bundle: { name: 'medgas-architect', version: '5.0' } },
  result: Object.assign({ status, stage: 'draw', mode: 'legend', legend: { status: 'INCOMPLETE', headline: 'INCOMPLETE: 15 of 16 units miss a service; 3 question(s) not answered',
    open_questions: 3, learned: [{ kind: 'room_block' }], recommended_answers: false,
    items: [{ unit: 'U-F4-R116-1', block: 'Wall Trunk 2 GASES O2. VAC', floor: 'THIRD FLOOR PLAN', room: 'Examination Room', code: 'C-UNIT', level: 'fix', missing: ['O2', 'VAC'], reason: 'no riser is settled on THIRD FLOOR PLAN (a riser is never invented)' },
      { code: 'L-NO-VALVE-BOX', level: 'fix', floor: 'SECOND FLOOR PLAN', message: 'SECOND FLOOR PLAN: no valve box can be proposed for Ward 1' }] } }, extra || {}) });
test('a legend draw: the summary carries COMPLETE / INCOMPLETE and its items; open legend questions are the next step, even when the draw stopped', () => {
  const S = require('../renderer/stages.js');
  for (const st of ['done', 'stopped']) {
    const s = S.summary(legendRun(st, st === 'done' ? { outlets: { routed: 1, marked: 16, not_routed: [] }, rules: {}, for_engineer: [] } : { message: 'No outlet could be routed' }), {});
    assert.strictEqual(s.legend.status, 'INCOMPLETE');
    assert.strictEqual(s.legend.items.length, 2);
    assert.deepStrictEqual(s.legend.items[0], { what: 'U-F4-R116-1 · Wall Trunk 2 GASES O2. VAC', floor: 'THIRD FLOOR PLAN', room: 'Examination Room', missing: ['O2', 'VAC'], reason: 'no riser is settled on THIRD FLOOR PLAN (a riser is never invented)', level: 'fix', code: 'C-UNIT', where: null });   // integ10: code and place kept
    assert.deepStrictEqual(s.legend.items[1], { what: 'L-NO-VALVE-BOX', floor: 'SECOND FLOOR PLAN', room: '', missing: [], reason: 'SECOND FLOOR PLAN: no valve box can be proposed for Ward 1', level: 'fix', code: 'L-NO-VALVE-BOX', where: null });
    assert.strictEqual(s.next.primary.action, 'questions', st);
  }
  const done = legendRun('done', { outlets: { routed: 16, marked: 16, not_routed: [] }, rules: {}, for_engineer: [] });
  done.result.legend = Object.assign({}, done.result.legend, { status: 'COMPLETE', headline: 'COMPLETE: 16 of 16 units have every service', open_questions: 0, items: [] });
  const s = S.summary(done, {});
  assert.strictEqual(s.legend.status, 'COMPLETE');
  assert.strictEqual(s.next.primary.action, 'edit');
  assert.strictEqual(S.summary({ id: 'R1', meta: { kind: 'draw' }, result: { status: 'done', outlets: {} } }, {}).legend, undefined, 'a run of another mode has no legend part');
});
test('the legend block of the results shows COMPLETE / INCOMPLETE first, the items with missing gases and reason, and the MG-LABEL hint', () => {
  for (const lang of ['ar', 'en']) {
    const p = page(lang);
    for (const f of ['i18n.js', 'steps.js', 'stages.js']) p.load(f);
    const S = p.win.MGStages;
    const el = S.legendBlock(p.h, S.summary(legendRun('done', { outlets: { routed: 1, marked: 16, not_routed: [] }, rules: {}, for_engineer: [] }), {}).legend);
    assert.strictEqual(el.children[0].textContent.startsWith(lang === 'ar' ? 'غير مكتمل' : 'INCOMPLETE'), true, el.children[0].textContent);
    const t = el.textContent;
    assert.match(t, /U-F4-R116-1/); assert.match(t, /O2 VAC/); assert.match(t, /no riser is settled/);
    assert.match(t, /MG-LABEL/);
    assert.match(t, lang === 'ar' ? /أسئلة الدليل/ : /legend questions/i);
    assert.match(t, lang === 'ar' ? /متعلَّم/ : /learned/i);
    if (lang === 'en') assert.ok(!/[؀-ۿ]/.test(t), t);
  }
});
test('the project page puts the legend block first in a run panel', () => {
  const src = require('fs').readFileSync(require('path').join(__dirname, '..', 'renderer', 'project.js'), 'utf8');
  assert.match(src, /if \(s\.legend\) box\.append\(S\.legendBlock\(h, s\.legend\)\);\s*\n\s*const stop = stopBlock\(s\);/);
});
test('the badge of a legend draw: waiting for answers, else COMPLETE / INCOMPLETE', () => {
  const S = require('../renderer/stages.js');
  assert.strictEqual(S.headline(legendRun('stopped')).level, 'warn');
  const r = legendRun('done'); r.result.legend = Object.assign({}, r.result.legend, { open_questions: 0, status: 'COMPLETE' });
  assert.deepStrictEqual(S.headline(r), { text: 'مكتمل', level: 'ok' });
});

// ---- the riser placed by a click on the floor picture (engine 5.0: card.pick, the picture's own transform)
const Q = require('../renderer/questions.js');
const T1 = { format: 'medgas-picture-transform/1.0', width_px: 1100, height_px: 400, origin: [-1.5, 17.0], scale: [0.025, 0.025], flip_y: true, unit: 'drawing', metres_per_unit: 1 };
const pickRiser = legendCard('ac00000000000001', 'riser', { writes: 'risers', floor: 'F1', subjects: [{ key: 'FIRST FLOOR PLAN', candidates: 0 }],
  answers: [{ value: 'none', text: 'none of these (click the riser on the picture)' }], suggestion: null,
  pick: { kind: 'point', writes: 'risers', transform: 'questions/ac00000000000001.json' } });
test('a click on the picture becomes drawing coordinates through the picture\'s own transform', () => {
  assert.deepStrictEqual(Q.pixelToDrawing(T1, 0, 0), [-1.5, 17]);
  assert.deepStrictEqual(Q.pixelToDrawing(T1, 200, 400), [3.5, 7]);
  assert.deepStrictEqual(Q.drawingToPixel(T1, 3.5, 7), [200, 400]);
  assert.deepStrictEqual(Q.pixelToDrawing(Object.assign({}, T1, { flip_y: false, origin: [0, 0] }), 40, 40), [1, 1]);
  // the picture shown at half size, 10 px from the window's left and 20 px from its top
  assert.deepStrictEqual(Q.clickPixel({ left: 10, top: 20, width: 550, height: 200 }, 1100, 400, 110, 70), [200, 100]);
  assert.strictEqual(Q.clickPixel({ left: 10, top: 20, width: 550, height: 200 }, 1100, 400, 5, 70), null, 'outside the picture');
  assert.strictEqual(Q.pixelToDrawing(null, 1, 1), null);
});
test('the click answer is written in the legend section and read back; only a card that offers the click takes it', () => {
  let a = AN.mergeAnswers(null, pickRiser, { action: 'point', key: 'FIRST FLOOR PLAN', point: [3.5, 7] });
  assert.deepStrictEqual(a.legend.risers['FIRST FLOOR PLAN'], { kind: 'riser', floor: 'FIRST FLOOR PLAN', point: [3.5, 7], source: 'engineer-click' });
  assert.deepStrictEqual(AN.validateShape(a), []);
  const ch = AN.choiceOf(a, pickRiser);
  assert.deepStrictEqual(ch.values, { 'FIRST FLOOR PLAN': 'engineer-click' });
  assert.deepStrictEqual(ch.points, { 'FIRST FLOOR PLAN': [3.5, 7] });
  assert.deepStrictEqual(AN.forEngine(a).legend.risers['FIRST FLOOR PLAN'].point, [3.5, 7]);
  assert.throws(() => AN.mergeAnswers(null, riser, { action: 'point', key: 'THIRD FLOOR PLAN', point: [1, 2] }), /does not take a point/);
  assert.throws(() => AN.mergeAnswers(null, pickRiser, { action: 'point', key: 'FIRST FLOOR PLAN', point: [1] }), /point/);
  assert.throws(() => AN.mergeAnswers(null, pickRiser, { action: 'point', key: 'OTHER', point: [1, 2] }), /not on card/);
  a = AN.mergeAnswers(a, pickRiser, { action: 'clear', keys: ['FIRST FLOOR PLAN'] });
  assert.deepStrictEqual(a.legend.risers, {});
  const bad = { format: AN.FORMAT, legend: { risers: { X: { kind: 'riser', floor: 'X', point: ['a', 2], source: 'engineer-click' } } } };
  assert.ok(AN.validateShape(bad).length);
});
test('the riser card: clicking the picture shows a marker, "use this point" saves it, "clear" takes it away; the options stay', async () => {
  for (const lang of ['ar', 'en']) {
    const p = page(lang);
    for (const f of ['i18n.js', 'questions.js']) p.load(f);
    const view = p.h('div', {});
    const saved = [];
    const api = {
      project: async () => ({ id: 'P1', name: 'H' }),
      questions: async () => ({ ok: true, stage: 'legend', questions: { stage: 'legend', page_size: 25, summary: { cards: 1 }, cards: [pickRiser] }, choices: {}, started: '2026-12-11' }),
      questionImage: async () => ({ ok: true, src: 'data:image/png;base64,AA', transform: T1 }),
      saveAnswer: async (pid, rid, cid, choice) => { saved.push([cid, choice]); return { ok: true, choice: choice.action === 'point' ? { values: { [choice.key]: 'engineer-click' }, points: { [choice.key]: choice.point }, notSure: false, note: '' } : { values: {}, points: {}, notSure: false, note: '' } }; },
    };
    p.win.MGQuestions.init({ h: p.h, api, toast() {}, go() {}, errText: String, fmtDate: String, state: { info: { busy: false } }, view });
    await p.win.MGQuestions.view({ projectId: 'P1', runId: 'R1' });
    await tick(); await tick();
    const box = view.byClass('qs-pic')[0];
    assert.ok(box && box.classList.contains('pick'), lang + ': the picture takes a click');
    const img = box.byTag('img')[0];
    img.naturalWidth = 1100; img.naturalHeight = 400;
    img.getBoundingClientRect = () => ({ left: 10, top: 20, width: 550, height: 200 });
    const fire = (type, x, y) => { for (const f of box.listeners[type] || []) f({ type, clientX: x, clientY: y, pointerId: 1, target: box, currentTarget: box, preventDefault() {} }); };
    box.setPointerCapture = () => {};
    fire('pointerdown', 110, 70); fire('pointerup', 110, 70);              // a click, not a drag
    const marker = box.byClass('qs-marker')[0];
    assert.ok(marker && !marker.hidden, lang + ': a marker');
    assert.match(marker.style.cssText, /left:\s*200px/); assert.match(marker.style.cssText, /top:\s*100px/);
    let side = view.byClass('qs-side')[0];
    assert.match(side.textContent, /3\.50, 14\.50/);
    const use = side.byTag('button').find((b) => /استعمل هذه النقطة|Use this point/.test(b.textContent));
    assert.ok(use, lang);
    use.dispatch('click'); await tick();
    assert.deepStrictEqual(JSON.parse(JSON.stringify(saved.pop())), [pickRiser.id, { action: 'point', key: 'FIRST FLOOR PLAN', point: [3.5, 14.5] }]);
    // a drag pans and never places a point
    fire('pointerdown', 110, 70); fire('pointermove', 160, 90); fire('pointerup', 160, 90);
    side = view.byClass('qs-side')[0];
    assert.match(side.textContent, /3\.50, 14\.50/);
    assert.ok(side.byTag('button').some((b) => /^(لا شيء من هذه|None of these)/.test(b.textContent)) || /None of these|ولا واحدة منها/.test(side.textContent), 'the "none" option stays');
    const clear = side.byTag('button').find((b) => /^(امسح النقطة|Clear)/.test(b.textContent));
    clear.dispatch('click'); await tick();
    assert.deepStrictEqual(JSON.parse(JSON.stringify(saved.pop())), [pickRiser.id, { action: 'clear', keys: ['FIRST FLOOR PLAN'] }]);
    assert.ok(box.byClass('qs-marker')[0].hidden, lang + ': the marker goes');
    if (lang === 'en') assert.ok(!/[؀-ۿ]/.test(side.textContent), 'Arabic left: ' + side.textContent);
  }
});

// ---- fix round of 2026-12-11: the check of a legend project, unknown blocks, pipes already drawn
const LEGEND_CHECK = { status: 'checked', stage: 'check', message: 'Read 3 floor(s)', check: { ready: true, mode: 'legend',
  counts: { units: 73, valve_boxes: 24, standard_blocks: 128, questions: 17, floors: 3, block_names_to_ask: 3 },
  items: [
    { code: 'legend_look_alike', level: 'confirm', n: 11, where: [{ floor: 'F2', xy: [154536.8, 50555.3], id: '9049', name: 'pen1', detail: 'the block is drawn at another size' }],
      names: [{ name: 'pen1', count: 11, candidates: ['Pendant'], floors: { 'FIRST FLOOR PLAN': 11 } }] },
    { code: 'legend_unknown_block', level: 'confirm', n: 6, where: [{ floor: 'F1', xy: [1, 2], id: 'A1', name: '2GAS MODULE', detail: 'layer, name' }],
      names: [{ name: '2GAS MODULE', count: 5, candidates: [], floors: { 'GROUND FLOOR PLAN': 5 } }, { name: 'AVSU 2 GASES', count: 1, candidates: [], floors: {} }] },
    { code: 'legend_recognised', level: 'info', n: 128, where: [], legend_blocks: [{ name: 'Patient BHU 3 GASES', role: 'terminal_unit', count: 73, evidence: { name: 45, 'alias name': 28 }, floors: { F3: 45 }, drawn_as: { 'hb1-doğum': 28 } }] },
    { code: 'legend_frames_removed', level: 'info', n: 16, where: [] }] } };
test('legend check: the result speaks of standard blocks and questions, never of MG-ZONE groups or ignored blocks', () => {
  const S = require('../renderer/stages.js');
  const run = { id: 'R1', meta: { kind: 'check', started: '2026-12-11T08:00:00Z' }, result: LEGEND_CHECK };
  assert.deepStrictEqual(S.headline(run), { text: S.summary(run).badge.text, level: 'ok' });
  assert.ok(/17/.test(S.headline(run).text));
  const s = S.summary(run);
  assert.deepStrictEqual(s.figures.map((f) => f.value), ['128', '73', '24', '17']);
  assert.deepStrictEqual(s.attention.map((a) => [a.code, a.level, a.count]), [['legend_look_alike', 'warn', 11], ['legend_unknown_block', 'warn', 6], ['legend_recognised', 'info', 128], ['legend_frames_removed', 'info', 16]]);
  assert.ok(s.attention.every((a) => a.text && a.text !== a.code && !/MG-ZONE|مضلّع|أُهمل/.test(a.text)));
  assert.strictEqual(s.attention[0].group.choices.join(), 'look');             // the answer is given on the questions page
  assert.strictEqual(s.attention[2].group, null);
  assert.strictEqual(s.attention[2].legendBlocks[0].evidence['alias name'], 28);
  assert.strictEqual(s.next.primary.action, 'draw');
  assert.strictEqual(S.stationStates([run]).check.state, 'done');
  // the same counts read as a marked drawing gave the texts the owner saw: the legend branch must not fall through to them
  assert.ok(/MG-ZONE/.test(S.CHECK.no_zone) && !Object.keys(S.CHECK).filter((k) => /^legend_/.test(k)).some((k) => /MG-ZONE|مضلّع/.test(S.CHECK[k])));
  assert.deepStrictEqual(nextStep('check', LEGEND_CHECK, { runId: 'R1', asks: true, legend: true }), { kind: 'draw' });
});
test('legend check: main sends mode legend for the check of a legend project and the preview caption names no MG-ZONE', () => {
  const fs = require('fs'), path = require('path');
  const main = fs.readFileSync(path.join(__dirname, '..', 'main.js'), 'utf8');
  assert.ok(main.includes("if (kind === 'check' && legendRun(p, b)) spec.mode = 'legend';"));
  const viewer = fs.readFileSync(path.join(__dirname, '..', 'renderer', 'viewer.js'), 'utf8');
  assert.ok(/opts\.project && opts\.project\.mode === 'legend'[^\n]*\n\s*\? tr\('[^']*'/.test(viewer));
  const m = /opts\.project\.mode === 'legend'[^\n]*\n\s*\? tr\('([^']*)'/.exec(viewer);
  assert.ok(m && !/MG-ZONE/.test(m[1]));
});
test('legend answers: an unknown block takes a standard block, "none" or "plant"; drawn pipes take one of three choices', () => {
  const unknown = { id: 'u1', kind: 'unknown_block', stage: 'legend', writes: 'legend_blocks', subjects: [{ key: '2GAS MODULE', inserts: 5 }],
    answers: [{ value: 'Wall Trunk 2 GASES O2. VAC', text: 'Wall Trunk 2 GASES O2. VAC' }, { value: 'none', text: 'not a medical-gas unit' }, { value: 'plant', text: 'plant or source equipment' }], suggestion: null };
  let a = AN.mergeAnswers(null, unknown, { action: 'set', values: { '2GAS MODULE': 'Wall Trunk 2 GASES O2. VAC' } });
  assert.deepStrictEqual(a.legend.legend_blocks, { '2GAS MODULE': 'Wall Trunk 2 GASES O2. VAC' });
  a = AN.mergeAnswers(a, unknown, { action: 'set', values: { '2GAS MODULE': 'plant' } });
  assert.strictEqual(a.legend.legend_blocks['2GAS MODULE'], 'plant');
  const pipes = { id: 'p1', kind: 'drawn_pipes', stage: 'legend', writes: 'drawn_pipes', subjects: [{ key: 'drawing', length_m: 84.3 }],
    answers: [{ value: 'calculation_only', text: 'x' }, { value: 'route_anew', text: 'y' }, { value: 'stop', text: 'z' }], suggestion: null };
  assert.ok(AN.isLegend(pipes));
  a = AN.mergeAnswers(a, pipes, { action: 'set', values: { drawing: 'route_anew' } });
  assert.deepStrictEqual(a.legend.drawn_pipes, { drawing: 'route_anew' });
  assert.deepStrictEqual(AN.validateShape(a), []);
  assert.deepStrictEqual(AN.forEngine(a).legend.drawn_pipes, { drawing: 'route_anew' });
  assert.throws(() => AN.mergeAnswers(a, pipes, { action: 'set', values: { drawing: 'route over them' } }));
});
test('legend answers: free text on a legend question reaches the engine as a description of that card; other notes do not', () => {
  const unknown = { id: 'u1', kind: 'unknown_block', stage: 'legend', writes: 'legend_blocks', subjects: [{ key: 'X' }], answers: [{ value: 'none', text: 'n' }], suggestion: null };
  const part = { id: 'f1', kind: 'floor_part', stage: 'legend', writes: 'floor_parts', subjects: [{ key: 'GROUND|above|1|2|3|4' }], answers: [{ value: 'outside', text: 'o' }, { value: 'floor', text: 'f' }], suggestion: { by: 'engine', answers: { 'GROUND|above|1|2|3|4': 'outside' } } };
  const symbol = { id: 's1', kind: 'symbol_role', writes: 'symbols', subjects: [{ key: 'BED' }], answers: [{ value: 'patient_bed' }], suggestion: null };
  let a = AN.mergeAnswers(null, unknown, { action: 'note', text: ' an old two-gas wall module ' });
  a = AN.mergeAnswers(a, symbol, { action: 'note', text: 'a reading note' });
  a = AN.mergeAnswers(a, part, { action: 'set', values: { 'GROUND|above|1|2|3|4': 'outside' } });
  const e = AN.forEngine(a);
  assert.deepStrictEqual(e.legend, { floor_parts: { 'GROUND|above|1|2|3|4': 'outside' }, descriptions: { u1: 'an old two-gas wall module' } });
  assert.strictEqual(e.notes, undefined);
  assert.deepStrictEqual(AN.validateShape(e), []);
  a = AN.mergeAnswers(a, unknown, { action: 'note', text: '' });                // the note removed: nothing is sent
  assert.strictEqual(AN.forEngine(a).legend.descriptions, undefined);
});
