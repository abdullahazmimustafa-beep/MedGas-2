'use strict';
// The page "What the app learned" reads the engine's learning store (medgas-learning/1.0) and settles or deletes entries
// as the engine's learning.Store does.
const test = require('node:test');
const assert = require('node:assert');
const L = require('../lib/learning');

const store = { format: 'medgas-learning/1.0', entries: {
  aaa: { kind: 'room_block', evidence: { room_kind: 'ward', candidates: ['Patient BHU 3 GASES'] }, subject: 'ward', writes: 'room_blocks', state: 'active',
    answers: [{ answer: 'Patient BHU 3 GASES', source: 'hospital-a.dxf', date: '2026-12-11', by: 'engineer' }], sources: ['hospital-a.dxf'], times_applied: 3,
    text: "Rooms of kind 'ward' take the block: Patient BHU 3 GASES" },
  bbb: { kind: 'unit_capacity', evidence: { block: 'ICU Bridge' }, subject: 'ICU Bridge', writes: 'unit_capacity', state: 'DISPUTED',
    answers: [{ answer: 2, source: 'a.dxf', date: '2026-12-10', by: 'engineer' }, { answer: 1, source: 'b.dxf', date: '2026-12-11', by: 'engineer' }],
    sources: ['a.dxf', 'b.dxf'], times_applied: 0, text: "One 'ICU Bridge' serves 2 patient(s)" } } };

test('the listing shows text, kind, source, date, times applied and ACTIVE / DISPUTED', () => {
  const rows = L.listing(store);
  assert.deepStrictEqual(rows.map((r) => [r.id, r.kind, r.state, r.source, r.date, r.times_applied]),
    [['aaa', 'room_block', 'ACTIVE', 'hospital-a.dxf', '2026-12-11', 3], ['bbb', 'unit_capacity', 'DISPUTED', 'a.dxf', '2026-12-10', 0]]);
  assert.deepStrictEqual(rows[1].answers, [2, 1]);
  assert.deepStrictEqual(L.listing(null), []);
  assert.throws(() => L.listing({ format: 'other' }), /not medgas-learning/);
});
test('settling a disputed entry keeps one of its answers, makes it active and rewrites its sentence as the engine does', () => {
  const d = L.settle(store, 'bbb', 1, '2026-12-12');
  assert.deepStrictEqual(d.entries.bbb.answers, [{ answer: 1, source: 'settled by the engineer', date: '2026-12-12', by: 'engineer' }]);
  assert.strictEqual(d.entries.bbb.state, 'active');
  assert.strictEqual(d.entries.bbb.text, "One 'ICU Bridge' serves 1 patient(s)");
  assert.strictEqual(store.entries.bbb.state, 'DISPUTED', 'the input is not changed');
  assert.throws(() => L.settle(store, 'bbb', 7, '2026-12-12'), /not one of/);
});
test('delete removes the entry only', () => {
  const d = L.remove(store, 'aaa');
  assert.deepStrictEqual(Object.keys(d.entries), ['bbb']);
});
