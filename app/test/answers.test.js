'use strict';
// The engineer's answers to the question cards: one card's choice merged into answers.json (medgas-answers/1.0).
const test = require('node:test');
const assert = require('node:assert');
const { mergeAnswers, validateShape, choiceOf, emptyAnswers, forEngine } = require('../lib/answers');

const sig = (label, x) => ({ floor_name: 'Ground', centroid_m: [x, 2], label });
const subject = (rid, x) => ({ key: `F1|${rid}`, floor: 'F1', region: rid, label: '', signature: sig('', x) });
const ALL = { value: 'all_as_suggested', text: 'All as suggested' };
const crossing = {
  id: 'c0ffee0000000001', kind: 'crossing', floor: 'F1', writes: 'crossing',
  subjects: [subject('R1', 1), subject('R2', 5), subject('R3', 9)],
  answers: [{ value: 'pass', text: 'pass' }, { value: 'no pass', text: 'no pass' }, ALL],
  all_as_suggested_scope: 'subjects_with_suggestion',
  suggestion: { by: 'agent', answers: { 'F1|R1': 'pass', 'F1|R2': 'pass' } },
  default: { answer: 'pass', listed: ['R1', 'R2', 'R3'] },
};
const unnamed = {
  id: 'c0ffee0000000002', kind: 'room_kind_unnamed', floor: 'F1', writes: 'regions',
  subjects: [subject('R7', 3), subject('R8', 7)],
  answers: [{ value: 'ward', text: 'ward' }, { value: 'corridor', text: 'corridor' }, { value: 'exterior', text: 'outside the building' }],
  suggestion: null, default: { answer: 'unknown', listed: [] },
};
const symbol = {
  id: 'c0ffee0000000003', kind: 'symbol_role', floor: null, writes: 'symbols',
  subjects: [{ key: 'BED-A', family: 'BED-A', role: null, positions: 4 }],
  answers: [{ value: 'patient_bed', text: 'patient bed' }, { value: 'furniture', text: 'furniture' }],
  suggestion: { by: 'agent', answers: { 'BED-A': 'patient_bed' } }, default: { answer: 'keep', listed: [] },
};
const label = {
  id: 'c0ffee0000000004', kind: 'room_kind_label', floor: null, writes: 'labels',
  subjects: [{ key: 'post op', label: 'POST  OP', positions: 2 }],
  answers: [{ value: 'recovery', text: 'recovery' }, { value: 'ward', text: 'ward' }],
  suggestion: null, default: { answer: 'unknown', listed: [] },
};

test('all as suggested writes every room of a crossing card', () => {
  const a = mergeAnswers(emptyAnswers(), crossing, { action: 'all_as_suggested' });
  assert.deepStrictEqual(a.crossing, [
    { floor: 'F1', region: 'R1', signature: sig('', 1), pass: true, by: 'engineer' },
    { floor: 'F1', region: 'R2', signature: sig('', 5), pass: true, by: 'engineer' },
  ]);
  // R3 has no suggestion: it keeps its default (nothing written for it)
  assert.ok(!a.crossing.some((c) => c.region === 'R3'));
  assert.deepStrictEqual(validateShape(a), []);
});

test('one exception overrides one room only', () => {
  let a = mergeAnswers(emptyAnswers(), crossing, { action: 'all_as_suggested' });
  a = mergeAnswers(a, crossing, { action: 'set', values: { 'F1|R2': 'no pass' } });
  assert.deepStrictEqual(a.crossing.map((c) => [c.region, c.pass]), [['R1', true], ['R2', false]]);
  assert.deepStrictEqual(choiceOf(a, crossing).values, { 'F1|R1': 'pass', 'F1|R2': 'no pass' });
});

test('not sure writes nothing', () => {
  const before = mergeAnswers(emptyAnswers(), symbol, { action: 'set', values: { 'BED-A': 'furniture' } });
  const a = mergeAnswers(before, symbol, { action: 'not_sure', confirm: true });
  assert.deepStrictEqual(a.symbols, {});                       // the earlier answer is taken back: the default stays
  assert.strictEqual(choiceOf(a, symbol).notSure, true);
  const fresh = mergeAnswers(emptyAnswers(), crossing, { action: 'not_sure' });
  assert.deepStrictEqual(fresh.crossing, []);
  // a later answer clears "not sure"
  const b = mergeAnswers(a, symbol, { action: 'set', values: { 'BED-A': 'patient_bed' } });
  assert.strictEqual(choiceOf(b, symbol).notSure, false);
  assert.deepStrictEqual(b.symbols, { 'BED-A': 'patient_bed' });
});

test('each card writes its own part of the file, labels unchanged', () => {
  let a = mergeAnswers(emptyAnswers(), label, { action: 'set', values: { 'post op': 'recovery' } });
  a = mergeAnswers(a, unnamed, { action: 'set', values: { 'F1|R8': 'exterior' } });
  assert.deepStrictEqual(a.labels, { 'post op': 'recovery' });
  assert.deepStrictEqual(a.regions, [{ floor: 'F1', region: 'R8', signature: sig('', 7), kind: 'exterior', by: 'engineer' }]);
  assert.deepStrictEqual(validateShape(a), []);
});

test('an answer the card does not offer, or a subject not on the card, is refused', () => {
  assert.throws(() => mergeAnswers(emptyAnswers(), symbol, { action: 'set', values: { 'BED-A': 'avsu' } }), /not offered/);
  assert.throws(() => mergeAnswers(emptyAnswers(), symbol, { action: 'set', values: { OTHER: 'furniture' } }), /not on card/);
  assert.throws(() => mergeAnswers(emptyAnswers(), unnamed, { action: 'all_as_suggested' }), /not offered/);
  assert.throws(() => mergeAnswers(emptyAnswers(), symbol, { action: 'jump' }), /unknown action/);
});

test('a note is kept with its card and never changes an answer', () => {
  let a = mergeAnswers(emptyAnswers(), crossing, { action: 'all_as_suggested' });
  a = mergeAnswers(a, crossing, { action: 'note', text: '  the store room is a shaft  ' });
  assert.deepStrictEqual(a.notes, [{ card: crossing.id, kind: 'crossing', text: 'the store room is a shaft' }]);
  assert.strictEqual(choiceOf(a, crossing).note, 'the store room is a shaft');
  assert.strictEqual(a.crossing.length, 2);
  a = mergeAnswers(a, crossing, { action: 'note', text: '' });
  assert.deepStrictEqual(a.notes, []);
});

test('the input answers object is not changed', () => {
  const a0 = emptyAnswers();
  const frozen = JSON.stringify(a0);
  mergeAnswers(a0, crossing, { action: 'all_as_suggested' });
  assert.strictEqual(JSON.stringify(a0), frozen);
});

test('validateShape names what is wrong', () => {
  assert.deepStrictEqual(validateShape(emptyAnswers()), []);
  assert.ok(validateShape({}).some((e) => /format/.test(e)));
  assert.ok(validateShape({ format: 'medgas-answers/1.0', crossing: [{ floor: 'F1', region: 'R1', signature: sig('', 1), pass: 'yes' }] }).some((e) => /crossing\[0\]\.pass/.test(e)));
  assert.ok(validateShape({ format: 'medgas-answers/1.0', regions: [{ floor: 'F1', region: 'R1', kind: 'ward' }] }).some((e) => /regions\[0\]\.signature/.test(e)));
  assert.ok(validateShape({ format: 'medgas-answers/1.0', symbols: { A: 3 } }).some((e) => /symbols\.A/.test(e)));
  assert.ok(validateShape({ format: 'medgas-answers/1.0', extra: 1 }).some((e) => /extra/.test(e)));
});

test('an old answers file without notes or parts is read as empty parts', () => {
  const a = mergeAnswers({ format: 'medgas-answers/1.0' }, symbol, { action: 'set', values: { 'BED-A': 'patient_bed' } });
  assert.deepStrictEqual(a.symbols, { 'BED-A': 'patient_bed' });
  assert.deepStrictEqual(choiceOf({ format: 'medgas-answers/1.0' }, crossing), { values: {}, notSure: false, note: '' });
});

test('the copy a run reads carries the answers without the notes (engine bundles before the notes field accept it)', () => {
  let a = mergeAnswers(emptyAnswers(), crossing, { action: 'all_as_suggested' });
  a = mergeAnswers(a, symbol, { action: 'not_sure' });
  a = mergeAnswers(a, crossing, { action: 'note', text: 'see the shaft' });
  const e = forEngine(a);
  assert.strictEqual(e.notes, undefined);
  assert.deepStrictEqual(e.crossing, a.crossing);
  assert.strictEqual(e.format, 'medgas-answers/1.0');
  assert.deepStrictEqual(validateShape(e), []);
});

// ---- review findings 2 and 3 ----
test('"not sure" on one room clears that room only', () => {
  let a = mergeAnswers(emptyAnswers(), crossing, { action: 'all_as_suggested' });
  a = mergeAnswers(a, crossing, { action: 'not_sure', keys: ['F1|R2'] });
  assert.deepStrictEqual(a.crossing.map((c) => c.region), ['R1']);
  assert.strictEqual(choiceOf(a, crossing).notSure, false);              // the card itself is not marked
  assert.throws(() => mergeAnswers(a, crossing, { action: 'not_sure', keys: ['F9|R9'] }), /not on card/);
});
test('"not sure" for a whole card that has saved answers needs confirmation', () => {
  const a = mergeAnswers(emptyAnswers(), crossing, { action: 'all_as_suggested' });
  assert.throws(() => mergeAnswers(a, crossing, { action: 'not_sure' }), /confirm/);
  const b = mergeAnswers(a, crossing, { action: 'not_sure', confirm: true });
  assert.deepStrictEqual(b.crossing, []);
  assert.strictEqual(choiceOf(b, crossing).notSure, true);
  // no saved answer: nothing to lose, no confirmation needed
  assert.strictEqual(choiceOf(mergeAnswers(emptyAnswers(), crossing, { action: 'not_sure' }), crossing).notSure, true);
});
test('choosing "not answered" for a room clears its saved answer', () => {
  let a = mergeAnswers(emptyAnswers(), unnamed, { action: 'set', values: { 'F1|R7': 'ward', 'F1|R8': 'exterior' } });
  a = mergeAnswers(a, unnamed, { action: 'clear', keys: ['F1|R8'] });
  assert.deepStrictEqual(a.regions.map((r) => r.region), ['R7']);
  assert.deepStrictEqual(choiceOf(a, unnamed).values, { 'F1|R7': 'ward' });
  let s = mergeAnswers(emptyAnswers(), symbol, { action: 'set', values: { 'BED-A': 'furniture' } });
  s = mergeAnswers(s, symbol, { action: 'clear', keys: ['BED-A'] });
  assert.deepStrictEqual(s.symbols, {});
  assert.throws(() => mergeAnswers(a, unnamed, { action: 'clear', keys: ['nope'] }), /not on card/);
});

// ---- final review I2: a saved region answer counts for a card subject only when its signature still matches ----
test('a saved answer whose room moved (ids shifted) does not show as this subject\'s answer', () => {
  let a = mergeAnswers(emptyAnswers(), unnamed, { action: 'set', values: { 'F1|R7': 'ward' } });
  assert.deepStrictEqual(choiceOf(a, unnamed).values, { 'F1|R7': 'ward' });
  // the drawing changed: region id R7 is now another room, 4 m away
  const shifted = Object.assign({}, unnamed, { subjects: [subject('R7', 7), subject('R8', 11)] });
  assert.deepStrictEqual(choiceOf(a, shifted).values, {});
  // a different label is another room too
  const renamed = Object.assign({}, unnamed, { subjects: [Object.assign(subject('R7', 3), { signature: sig('STORE', 3) })] });
  assert.deepStrictEqual(choiceOf(a, renamed).values, {});
  // within 0.5 m, the same floor name and the same words in any order: the same room
  a = mergeAnswers(emptyAnswers(), Object.assign({}, unnamed, { subjects: [Object.assign(subject('R7', 3), { signature: sig('WARD 3 bed bay', 3) })] }), { action: 'set', values: { 'F1|R7': 'ward' } });
  const same = Object.assign({}, unnamed, { subjects: [Object.assign(subject('R7', 3.3), { signature: sig('Bed Bay  ward 3', 3.3) })] });
  assert.deepStrictEqual(choiceOf(a, same).values, { 'F1|R7': 'ward' });
  const { sameSignature } = require('../lib/answers');
  assert.strictEqual(sameSignature(sig('A', 1), Object.assign(sig('A', 1), { floor_name: 'First' })), false);
});
