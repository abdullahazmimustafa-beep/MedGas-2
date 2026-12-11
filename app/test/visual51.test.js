'use strict';
// Engine 5.1 in the app: the visual reading's proposals on the cards (labelled, never confirmed by themselves), the
// corridor polygons and the recovery cards written in the shapes the engine reads, and stop causes in the engineer's
// language.
const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const path = require('path');
const A = require('../lib/answers.js');
const Q = require('../renderer/questions.js');

const sig = { floor_name: 'GROUND FLOOR PLAN', centroid_m: [10, 5], label: '' };
const corridors = {
  id: 'c0ffee00000051a1', kind: 'corridors', stage: 'legend', floor: 'F1', writes: 'corridors',
  subjects: [
    { key: 'F1|R3', floor: 'F1', region: 'R3', label: '', proposal: 'visual reading', evidence: [], signature: sig,
      visual: { kind: 'corridor', status: 'inferred', evidence: 'long band between the room rows', by: 'visual reading' } },
    { key: 'F1|D1', floor: 'F1', declared: 'D1', floor_name: 'GROUND FLOOR PLAN', label: '', proposal: 'visual reading', evidence: ['corridor west end'],
      polygon_m: [[0, 0], [5, 0], [5, 2], [0, 2]], visual: { kind: 'corridor', status: 'inferred', evidence: 'corridor west end', by: 'visual reading' } }],
  answers: [{ value: 'corridor', text: 'corridor' }, { value: 'not corridor', text: 'not a corridor' }],
  suggestion: { by: 'engine and visual reading', answers: { 'F1|R3': 'corridor', 'F1|D1': 'corridor' } },
};

test('a corridor polygon of the visual reading is written to legend.corridor_polygons, a region to legend.corridors', () => {
  let a = A.mergeAnswers(null, corridors, { action: 'all_as_suggested' });
  assert.deepStrictEqual(a.legend.corridor_polygons, { 'GROUND FLOOR PLAN': [{ id: 'D1', polygon_m: [[0, 0], [5, 0], [5, 2], [0, 2]], corridor: true, by: 'visual reading' }] });
  assert.strictEqual(a.legend.corridors.length, 1);
  assert.strictEqual(A.choiceOf(a, corridors).values['F1|D1'], 'corridor');
  a = A.mergeAnswers(a, corridors, { action: 'set', values: { 'F1|D1': 'not corridor' } });
  assert.strictEqual(a.legend.corridor_polygons['GROUND FLOOR PLAN'][0].corridor, false);
  assert.strictEqual(A.choiceOf(a, corridors).values['F1|D1'], 'not corridor');
  assert.deepStrictEqual(A.validateShape(a), []);
  assert.ok(A.forEngine(a).legend.corridor_polygons);
});

const box = {
  id: 'c0ffee00000051b2', kind: 'valve_box_place', stage: 'legend', floor: 'F2', writes: 'valve_box_places',
  subjects: [{ key: 'FIRST FLOOR PLAN|drawn|149.77|59.64', block: 'AVSU 2 GASES O2 and VAC', units: 3, rooms: ['ICU'], xy_m: [149.77, 59.64],
    reason: 'its point is not on a passable corridor cell', router: 'AVSU point not passable' }],
  answers: [{ value: 'move', text: 'move it', xy_m: [151.2, 59.6] }, { value: 'keep', text: 'keep it' }],
  suggestion: { by: 'engine', answers: { 'FIRST FLOOR PLAN|drawn|149.77|59.64': 'move' } },
  pick: { kind: 'point', writes: 'valve_box_places', transform: 'questions/x.json', tolerance_m: 3.0 }, recovery: { cause: 'AVSU point not passable', units: 3 },
};
const room = {
  id: 'c0ffee00000051c3', kind: 'room_door', stage: 'legend', floor: 'F1', writes: 'room_doors',
  subjects: [{ key: 'GROUND FLOOR PLAN|8.95|3.00', region: 'R3', label: 'WARD 2', state: 'no corridor door', units: 2, opens_to: [{ region: 'R2', label: 'WARD 1' }] }],
  answers: [{ value: 'o2', text: 'through the door to WARD 1', xy_m: [6, 3] }, { value: 's0', text: 'a door in the wall toward the corridor', xy_m: [8.95, 5.95] },
    { value: 'edit_stage', text: 'I decide the way in at the edit stage' }],
  suggestion: null, pick: { kind: 'point', writes: 'room_doors', transform: 'questions/y.json', tolerance_m: 0.6 }, recovery: { cause: 'no corridor door', units: 2 },
};

test('the recovery cards write legend.valve_box_places and legend.room_doors, a click as an engineer point', () => {
  let a = A.mergeAnswers(null, box, { action: 'set', values: { [box.subjects[0].key]: 'move' } });
  assert.strictEqual(a.legend.valve_box_places[box.subjects[0].key], 'move');
  a = A.mergeAnswers(a, box, { action: 'point', key: box.subjects[0].key, point: [151, 60] });
  assert.deepStrictEqual(a.legend.valve_box_places[box.subjects[0].key], { kind: 'valve_box_place', floor: box.subjects[0].key, point: [151, 60], source: 'engineer-click' });
  a = A.mergeAnswers(a, room, { action: 'set', values: { [room.subjects[0].key]: 's0' } });
  assert.strictEqual(a.legend.room_doors[room.subjects[0].key], 's0');
  assert.strictEqual(A.choiceOf(a, room).values[room.subjects[0].key], 's0');
  assert.deepStrictEqual(A.validateShape(a), []);
  const e = A.forEngine(A.mergeAnswers(a, room, { action: 'note', text: 'the door is on the east wall' }));
  assert.strictEqual(e.legend.descriptions[room.id], 'the door is on the east wall');     // free text always
});

test('the new kinds have their titles, answers and defaults in Arabic and English', () => {
  for (const k of ['valve_box_place', 'room_door']) {
    assert.ok(Q.KIND_TITLE[k] && Q.KIND_SHORT[k] && Q.LEGEND_DEFAULT[k], k);
  }
  assert.match(Q.answerText(box.answers[1], box), /التعديل/);
  assert.match(Q.answerText(room.answers[2], room), /التعديل/);
  assert.match(Q.answerText(room.answers[0], room), /o2/);
});

test('a proposal of the visual reading is labelled as such with its evidence, never as the engine\'s', () => {
  assert.strictEqual(Q.sugName(corridors), 'اقتراح التطبيق والقراءة البصرية');
  assert.strictEqual(Q.sugName({ suggestion: { by: 'visual reading' } }), 'اقتراح القراءة البصرية');
  const riser = { kind: 'riser', stage: 'legend', answers: [] };
  const t = Q.answerText({ value: 'c2', text: 'suggested by visual reading', by: 'visual reading', evidence: 'SHAFT DOWN STREAM mark at the north wall' }, riser);
  assert.match(t, /c2/); assert.match(t, /القراءة البصرية/);
  assert.match(Q.visualNote({ by: 'visual reading', evidence: 'long band' }), /القراءة البصرية/);
  assert.strictEqual(Q.visualNote(null), '');
});

test('the engine\'s stop causes are shown in Arabic', () => {
  for (const [en, ar] of [['riser point not on a passable cell', /الصاعد/], ['AVSU point not passable', /صندوق/],
    ['no passable route (blocked by structure, envelope or prohibited spaces)', /مسار/], ['no door of the room was found: the engineer decides the way in at the edit stage', /باب/],
    ['the room has no door onto a confirmed corridor (it opens only to WARD 1): the engineer decides the crossing at the edit stage', /باب/],
    ['the route finder found no passable corridor cell within 6 m of it (a pocket closed by walls, or a wall)', /6/]]) {
    const t = Q.causeText(en);
    assert.match(t, ar, en);
    assert.doesNotMatch(t, /[a-z]{6,}/, en);                 // Arabic, not the engine's English
  }
  assert.strictEqual(Q.causeText('something new'), 'something new');
  const msg = 'No outlet could be routed (0 of 110 planned outlets). floor F1: none of its 37 planned outlet(s) is routed. Cause: riser: riser point not on a passable cell.';
  assert.match(Q.stopCauses(msg), /لم يُوصل أي مخرج/);
  assert.match(Q.stopCauses(msg), /الصاعد/);
  const proj = fs.readFileSync(path.join(__dirname, '..', 'renderer', 'project.js'), 'utf8');
  assert.match(proj, /MGQuestions\.stopCauses/);
});

test('every new interface text has its English', () => {
  const i18n = {};
  require('vm').runInNewContext(fs.readFileSync(path.join(__dirname, '..', 'renderer', 'i18n.js'), 'utf8'), { window: i18n, globalThis: i18n });
  const EN = i18n.MGLang.EN;
  for (const f of ['questions.js', 'project.js']) {
    const src = fs.readFileSync(path.join(__dirname, '..', 'renderer', f), 'utf8');
    const found = [...src.matchAll(/\btrn?\('((?:[^'\\]|\\.)*)'/g)].map((m) => m[1]);
    const missing = found.filter((s) => /[؀-ۿ]/.test(s) && !Object.prototype.hasOwnProperty.call(EN, s));
    assert.deepStrictEqual(missing, [], f);
  }
});

test('review 4: a blocked-branch card has its texts and writes legend.room_doors (a door at an opening, or the edit stage)', () => {
  const card = { id: 'c0ffee00000051d4', kind: 'branch_blocked', stage: 'legend', floor: 'F1', writes: 'room_doors',
    subjects: [{ key: 'G|8.95|3.00', region: 'R3', room: 'WARD 2', label: 'WARD 2', units: 2, unit: 'U-F1-R3-1', box: 'V-F1-1', reason: 'no passable route (blocked by structure, envelope or prohibited spaces)' }],
    answers: [{ value: 'd2', text: 'a door is here', xy_m: [6, 3] }, { value: 'edit_stage', text: 'I connect it at the edit stage' }],
    suggestion: null, pick: { kind: 'point', writes: 'room_doors', transform: 'questions/z.json', tolerance_m: 0.6 }, recovery: { cause: 'branch', units: 2 } };
  assert.ok(Q.KIND_TITLE.branch_blocked && Q.KIND_SHORT.branch_blocked && Q.LEGEND_DEFAULT.branch_blocked);
  assert.match(Q.answerText(card.answers[0], card), /d2/);
  assert.match(Q.answerText(card.answers[1], card), /التعديل/);
  assert.match(Q.pickHint(card, true), /باب/);
  let a = A.mergeAnswers(null, card, { action: 'set', values: { 'G|8.95|3.00': 'd2' } });
  assert.strictEqual(a.legend.room_doors['G|8.95|3.00'], 'd2');
  a = A.mergeAnswers(a, card, { action: 'point', key: 'G|8.95|3.00', point: [7, 3] });
  assert.strictEqual(a.legend.room_doors['G|8.95|3.00'].source, 'engineer-click');
  assert.deepStrictEqual(A.validateShape(a), []);
});

test('fix 2 revised: a corridor area over a region read as a room shows the warning and is not pre-selected', () => {
  const src = fs.readFileSync(path.join(__dirname, '..', 'renderer', 'questions.js'), 'utf8');
  assert.match(src, /s\.warning \?/);
  assert.match(Q.warningText('overlaps a region read as a room (WARD 2, 41.5 m2)'), /غرفة/);
  assert.match(Q.warningText('overlaps a region read as a room (WARD 2, 41.5 m2)'), /WARD 2, 41\.5 m2/);
  assert.strictEqual(Q.warningText(''), '');
});

test('integ8 item 3: each answer to a room card is kept in legend.room_door_history; a re-asked card shows the failed answer', () => {
  let a = A.mergeAnswers(null, room, { action: 'set', values: { [room.subjects[0].key]: 's0' } });
  a = A.mergeAnswers(a, room, { action: 'point', key: room.subjects[0].key, point: [7, 3] });
  const h = a.legend.room_door_history[room.subjects[0].key];
  assert.strictEqual(h.length, 2); assert.strictEqual(h[0], 's0'); assert.strictEqual(h[1].source, 'engineer-click');
  assert.deepStrictEqual(A.validateShape(a), []);
  assert.ok(A.forEngine(a).legend.room_door_history);
  const t = Q.previousText({ answer: 's0', failed: 1, why: 'no corridor door' });
  assert.match(t, /s0/); assert.match(t, /ليس للغرفة باب/);
  assert.match(Q.previousText({ answer: 'a clicked point', failed: 2, why: 'no door found' }), /مرحلة التعديل/);
});

test('integ8 item 4: the valve-box move shows its distance and the units that still cannot reach the box', () => {
  const card = JSON.parse(JSON.stringify(box));
  card.answers[0] = { value: 'move', text: 'move it ...', xy_m: [151.2, 59.6], distance_m: 4.3, unreachable: 2, units: 3 };
  const t = Q.answerText(card.answers[0], card);
  assert.match(t, /4\.3/); assert.match(t, /2/); assert.match(t, /3/);
  const ok = Q.answerText({ value: 'move', xy_m: [1, 1], distance_m: 1.5, unreachable: 0, units: 3 }, card);
  assert.match(ok, /1\.5/); assert.doesNotMatch(ok, /لا تصل/);
});

test('integ8 item 5: the result headline and the unit reasons are shown in Arabic; visual reading not run is said; the new-project hint names the chosen engine', () => {
  const S = require('../renderer/stages.js');
  const L = S.legendOf({ status: 'INCOMPLETE', headline: 'INCOMPLETE: 46 of 122 units miss a service; 4 of 122 units left to the edit stage by the engineer; 11 other item(s) to fix; 3 question(s) not answered',
    items: [{ unit: 'U1', block: 'B', floor: 'F1', reason: 'riser: riser point not on a passable cell', level: 'fix', missing: ['O2'] }],
    visual_reading: { status: 'not run', reason: 'no engineering provider is configured (no API key): visual reading not run' } });
  assert.match(L.headline, /46 من 122/); assert.match(L.headline, /مرحلة التعديل/); assert.doesNotMatch(L.headline, /units miss/);
  assert.match(L.items[0].reason, /الصاعد/);
  assert.match(L.visual, /القراءة البصرية لم تُشغَّل/);
  assert.match(S.legendOf({ status: 'COMPLETE', headline: 'COMPLETE: every service of all 12 units is connected', items: [] }).headline, /12/);
  const np = fs.readFileSync(path.join(__dirname, '..', 'renderer', 'newproject.js'), 'utf8');
  assert.doesNotMatch(np, /المحرّك 5\.0\)/);
});

test('integ8 item 6: a split corridor network card; each click adds a link (legend.corridor_links), or the edit stage', () => {
  const card = { id: 'c0ffee00000051e5', kind: 'corridor_split', stage: 'legend', floor: 'F2', writes: 'corridor_links',
    subjects: [{ key: 'FIRST FLOOR PLAN', pieces: [{ piece: 'P1', area_m2: 61.9 }, { piece: 'P2', area_m2: 46.8 }], riser_piece: 'P2',
      boxes_elsewhere: [{ box: 'V-F2-D9', piece: 'P1', units: 3 }], units: 3 }],
    answers: [{ value: 'edit_stage', text: 'leave the valve boxes off the riser\'s piece to the edit stage' }], suggestion: null,
    pick: { kind: 'point', writes: 'corridor_links', transform: 'questions/s.json', tolerance_m: 0 }, recovery: { cause: 'corridor network split', units: 3 } };
  assert.ok(Q.KIND_TITLE.corridor_split && Q.KIND_SHORT.corridor_split && Q.LEGEND_DEFAULT.corridor_split);
  assert.match(Q.answerText(card.answers[0], card), /مرحلة التعديل/);
  assert.match(Q.pickHint(card, true), /انقر/);
  let a = A.mergeAnswers(null, card, { action: 'point', key: 'FIRST FLOOR PLAN', point: [160, 54] });
  a = A.mergeAnswers(a, card, { action: 'point', key: 'FIRST FLOOR PLAN', point: [152, 65] });
  assert.strictEqual(a.legend.corridor_links['FIRST FLOOR PLAN'].length, 2);
  assert.deepStrictEqual(A.validateShape(a), []);
  a = A.mergeAnswers(a, card, { action: 'set', values: { 'FIRST FLOOR PLAN': 'edit_stage' } });
  // integration 9: "edit stage" after the clicks keeps them (it applies only to the pieces still unjoined)
  const L = a.legend.corridor_links['FIRST FLOOR PLAN'];
  assert.strictEqual(L.length, 3); assert.strictEqual(L[2], 'edit_stage'); assert.strictEqual(L[0].source, 'engineer-click');
  assert.strictEqual(A.choiceOf(a, card).values['FIRST FLOOR PLAN'], 'edit_stage');
  assert.deepStrictEqual(A.validateShape(a), []);
  assert.match(Q.causeText('corridor network split'), /قطع/);
});

test('integ9 item 2: every door option of a room card (o, d, s) reads in Arabic, whatever the card kind', () => {
  for (const kind of ['room_door', 'branch_blocked']) {
    const card = { kind, stage: 'legend', answers: [] };
    for (const v of ['o3', 'd6', 's0']) {
      const t = Q.answerText({ value: v, text: 'a door is here (an opening 1.0 m wide toward R39)' }, card);
      assert.match(t, /النقطة/, `${kind} ${v}`); assert.doesNotMatch(t, /a door is here/, `${kind} ${v}`);
    }
  }
});

test('integ9 item 3: a door option carries its place; the card shows its picture mark', () => {
  const card = { kind: 'room_door', stage: 'legend', answers: [] };
  const t = Q.answerText({ value: 'o600_305', mark: 'o1', text: 'through the door to WARD 1 (R2)' }, card);
  assert.match(t, /o1/); assert.doesNotMatch(t, /600_305/);
  assert.match(Q.answerText({ value: 's895_595', mark: 's1' }, { kind: 'branch_blocked', stage: 'legend' }), /s1/);
  assert.match(Q.answerText({ value: 'd-120_40', mark: 'd2' }, { kind: 'branch_blocked', stage: 'legend' }), /d2/);
});

test('integ9 item 4: the status word is not repeated before the headline', () => {
  const S = require('../renderer/stages.js');
  const a = S.legendOf({ status: 'INCOMPLETE', headline: 'INCOMPLETE: 46 of 122 units miss a service', items: [] });
  assert.doesNotMatch(a.headline, /^غير مكتمل/);
  const b = S.legendOf({ status: 'COMPLETE', headline: 'COMPLETE: every service of all 12 units is connected', items: [] });
  assert.doesNotMatch(b.headline, /^مكتمل/);
});

test('integ9 item 7: a legend run counts units once, the completeness way (read = in the drawing = its units)', () => {
  const R = require('../lib/results.js');
  const cov = R.coverage({ terminals: 109, issues: [] }, new Array(109).fill({ id: 'x' }),
    { outlets: { routed: 58, marked: 109, not_routed: [] }, legend: { status: 'INCOMPLETE', units: 122, complete: 58 } });
  assert.strictEqual(cov.read, 122); assert.strictEqual(cov.inDrawing, 122); assert.strictEqual(cov.connected, 58);
  assert.strictEqual(cov.excludedCount, 0);
});
