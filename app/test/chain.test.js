'use strict';
// The automatic run of a new project: check, then draw and calculate, then complete connections, then the edit file;
// it stops where the engineer has to act.
const test = require('node:test');
const assert = require('node:assert');
const { nextStep } = require('../lib/chain');

const ok = { status: 'checked', check: { ready: true, items: [] } };
test('a check with nothing to fix goes on to draw', () => {
  assert.deepStrictEqual(nextStep('check', ok, { runId: 'R1' }), { kind: 'draw' });
});
test('a check with something to fix stops and says why', () => {
  const r = { status: 'checked', check: { ready: false, items: [{ level: 'fix', code: 'no_zone', n: 5 }] } };
  assert.deepStrictEqual(nextStep('check', r, { runId: 'R1' }), { stop: 'check_fix' });
});
test('a check the engine could not finish stops', () => {
  assert.deepStrictEqual(nextStep('check', { status: 'checked', check: { ready: false, stopped: 'no riser' } }, {}), { stop: 'check_fix' });
});
test('a draw with unconnected outlets goes to complete connections when a key is saved', () => {
  const d = { status: 'done', outlets: { routed: 1043, marked: 1072 } };
  assert.deepStrictEqual(nextStep('draw', d, { runId: 'R2', hasKey: true }), { kind: 'repair', fromRunId: 'R2' });
});
test('without a key, or with every outlet connected, the draw goes straight to the edit file', () => {
  const d = { status: 'done', outlets: { routed: 1043, marked: 1072 } };
  assert.deepStrictEqual(nextStep('draw', d, { runId: 'R2', hasKey: false }), { kind: 'edit', fromRunId: 'R2', skipped: 'repair_no_key' });
  const all = { status: 'done', outlets: { routed: 10, marked: 10 } };
  assert.deepStrictEqual(nextStep('draw', all, { runId: 'R2', hasKey: true }), { kind: 'edit', fromRunId: 'R2', skipped: 'repair_not_needed' });
});
test('a draw that stopped or failed stops the chain', () => {
  assert.deepStrictEqual(nextStep('draw', { status: 'stopped' }, { runId: 'R2' }), { stop: 'failed' });
  assert.deepStrictEqual(nextStep('draw', { status: 'error' }, { runId: 'R2' }), { stop: 'failed' });
});
test('complete connections hands its run to the edit file; with nothing proven the draw it started from is used', () => {
  assert.deepStrictEqual(nextStep('repair', { status: 'done' }, { runId: 'R3', from: 'R2' }), { kind: 'edit', fromRunId: 'R3' });
  assert.deepStrictEqual(nextStep('repair', { status: 'nothing' }, { runId: 'R3', from: 'R2' }), { kind: 'edit', fromRunId: 'R2' });
});
test('the edit file is where the engineer takes over', () => {
  assert.deepStrictEqual(nextStep('edit', { status: 'edit-ready' }, { runId: 'R4' }), { stop: 'handover' });
});
test('a cancelled run never goes on', () => {
  assert.deepStrictEqual(nextStep('check', ok, { cancelled: true }), { stop: 'cancelled' });
});
test('the main process runs the chain from the finished job', () => {
  const src = require('fs').readFileSync(require('path').join(__dirname, '..', 'main.js'), 'utf8');
  assert.match(src, /nextStep\(kind, result, \{[^}]*cancelled/);
});
