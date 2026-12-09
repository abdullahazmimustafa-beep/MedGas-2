'use strict';
// The automatic run of a new project: check, then draw and calculate, then complete connections, then the edit file;
// it stops where the engineer has to act.
const test = require('node:test');
const assert = require('node:assert');
const { nextStep, afterQuestions, drawStart } = require('../lib/chain');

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

// ---- questions (engine 4.0 bundles): reading cards before the first draw, crossing cards after it ----
const asks = { asks: true, hasKey: true };
test('a ready check asks the reading questions when the engine can ask them', () => {
  assert.deepStrictEqual(nextStep('check', ok, Object.assign({ runId: 'R1' }, asks)), { kind: 'questions', stage: 'reading' });
  // a marked drawing still asks (the questions may be none)
  const marked = { status: 'checked', check: { ready: true, mode: 'equipment', items: [] } };
  assert.deepStrictEqual(nextStep('check', marked, Object.assign({ runId: 'R1' }, asks)), { kind: 'questions', stage: 'reading' });
  assert.deepStrictEqual(nextStep('check', { status: 'checked', check: { ready: false, items: [] } }, asks), { stop: 'check_fix' });
});
test('reading questions stop the chain', () => {
  const q = { status: 'questions', kind: 'questions', stage: 'reading', cards: 3 };
  assert.deepStrictEqual(nextStep('questions', q, Object.assign({ runId: 'Q1', stage: 'reading' }, asks)), { stop: 'questions', runId: 'Q1' });
});
test('no cards goes straight to draw', () => {
  const q = { status: 'none', kind: 'questions', stage: 'reading', cards: 0 };
  assert.deepStrictEqual(nextStep('questions', q, Object.assign({ runId: 'Q1', stage: 'reading' }, asks)), { kind: 'draw', decisionsFrom: 'Q1' });
});
test('a questions run that failed stops the chain', () => {
  assert.deepStrictEqual(nextStep('questions', { status: 'error', kind: 'questions' }, Object.assign({ runId: 'Q1', stage: 'reading' }, asks)), { stop: 'failed' });
});
test('after the reading questions are answered, Continue draws with their replies', () => {
  assert.deepStrictEqual(afterQuestions('reading', { runId: 'Q1' }), { kind: 'draw', decisionsFrom: 'Q1' });
});
test('crossing questions after the first draw', () => {
  const d = { status: 'done', outlets: { routed: 10, marked: 12 } };
  assert.deepStrictEqual(nextStep('draw', d, Object.assign({ runId: 'R2' }, asks)), { kind: 'questions', stage: 'crossing', fromRunId: 'R2' });
  const q = { status: 'questions', kind: 'questions', stage: 'crossing', cards: 2 };
  assert.deepStrictEqual(nextStep('questions', q, Object.assign({ runId: 'Q2', stage: 'crossing', from: 'R2' }, asks)), { stop: 'questions', runId: 'Q2' });
  // without the question builder (bundles before 4.0) the draw goes on as before
  assert.deepStrictEqual(nextStep('draw', d, { runId: 'R2', hasKey: true }), { kind: 'repair', fromRunId: 'R2' });
});
test('Continue after the crossing questions draws again, replaying the replies so far', () => {
  assert.deepStrictEqual(afterQuestions('crossing', { runId: 'Q2' }), { kind: 'draw', decisionsFrom: 'Q2', afterCrossing: true });
});
test('the second draw goes on to repair or edit', () => {
  const d = { status: 'done', outlets: { routed: 10, marked: 12 } };
  assert.deepStrictEqual(nextStep('draw', d, Object.assign({ runId: 'R3', afterCrossing: true }, asks)), { kind: 'repair', fromRunId: 'R3' });
  const all = { status: 'done', outlets: { routed: 12, marked: 12 } };
  assert.deepStrictEqual(nextStep('draw', all, Object.assign({ runId: 'R3', afterCrossing: true }, asks)), { kind: 'edit', fromRunId: 'R3', skipped: 'repair_not_needed' });
});
test('no crossing cards: the first draw goes on to repair or edit without drawing again', () => {
  const d = { status: 'done', outlets: { routed: 10, marked: 12 } };
  const q = { status: 'none', kind: 'questions', stage: 'crossing', cards: 0 };
  assert.deepStrictEqual(nextStep('questions', q, Object.assign({ runId: 'Q2', stage: 'crossing', from: 'R2', fromResult: d }, asks)), { kind: 'repair', fromRunId: 'R2' });
  assert.deepStrictEqual(nextStep('questions', q, { runId: 'Q2', stage: 'crossing', from: 'R2', fromResult: d, hasKey: false, asks: true }), { kind: 'edit', fromRunId: 'R2', skipped: 'repair_no_key' });
});
test('unknown questions stage never goes on', () => {
  assert.deepStrictEqual(nextStep('questions', { status: 'none', cards: 0 }, { runId: 'Q', stage: 'later' }), { stop: 'failed' });
  assert.deepStrictEqual(afterQuestions('later', { runId: 'Q' }), { stop: 'failed' });
});

// ---- every chained draw on an engine that asks goes through the reading questions (review finding 1) ----
const eng = { name: 'medgas-architect', version: '4.0' };
const reading = (id, extra) => Object.assign({ id, stage: 'reading', bundle: eng, drawingSha: 'abc', status: 'questions' }, extra || {});
test('a draw on an engine that asks starts the reading questions first', () => {
  assert.deepStrictEqual(drawStart({ chain: true }, { asks: true, bundle: eng, drawingSha: 'abc', readingRuns: [] }), { kind: 'questions', stage: 'reading' });
});
test('a draw reuses the newest reading questions of the same drawing and engine', () => {
  const runs = [reading('Q3', { status: 'error' }), reading('Q2', { status: 'none' }), reading('Q1')];
  assert.deepStrictEqual(drawStart({ chain: true }, { asks: true, bundle: eng, drawingSha: 'abc', readingRuns: runs }), { kind: 'draw', decisionsFrom: 'Q2' });
  assert.deepStrictEqual(drawStart({ chain: true }, { asks: true, bundle: eng, drawingSha: 'other', readingRuns: runs }), { kind: 'questions', stage: 'reading' });
  assert.deepStrictEqual(drawStart({ chain: true }, { asks: true, bundle: { name: eng.name, version: '4.1' }, drawingSha: 'abc', readingRuns: runs }), { kind: 'questions', stage: 'reading' });
  assert.deepStrictEqual(drawStart({ chain: true }, { asks: true, bundle: eng, drawingSha: 'abc', readingRuns: [reading('Q4', { stage: 'crossing' })] }), { kind: 'questions', stage: 'reading' });
  assert.deepStrictEqual(drawStart({ chain: true }, { asks: true, bundle: eng, drawingSha: null, readingRuns: runs }), { kind: 'questions', stage: 'reading' });
});
test('a draw that already replays questions, follows the crossing, is not chained, or whose engine cannot ask goes as it is', () => {
  const ctx = { asks: true, bundle: eng, drawingSha: 'abc', readingRuns: [] };
  assert.deepStrictEqual(drawStart({ chain: true, decisionsFrom: 'Q9' }, ctx), { kind: 'draw', decisionsFrom: 'Q9' });
  assert.deepStrictEqual(drawStart({ chain: true, decisionsFrom: 'Q9', afterCrossing: true }, ctx), { kind: 'draw', decisionsFrom: 'Q9' });
  assert.deepStrictEqual(drawStart({ chain: false }, ctx), { kind: 'draw', decisionsFrom: null });
  assert.deepStrictEqual(drawStart({ chain: true }, Object.assign({}, ctx, { asks: false })), { kind: 'draw', decisionsFrom: null });
});
test('the main process sends every draw through drawStart', () => {
  const src = require('fs').readFileSync(require('path').join(__dirname, '..', 'main.js'), 'utf8');
  assert.match(src, /drawStart\(\{ chain, decisionsFrom, afterCrossing \}/);
});

// ---- final review C1: complete connections (medgas-repair 0.2) repairs marked (equipment-mode) runs only ----
test('an auto-planned draw with unrouted outlets goes to the edit file, never to complete connections', () => {
  const d = { status: 'done', mode: 'auto-planned', outlets: { routed: 130, marked: 131 } };
  assert.deepStrictEqual(nextStep('draw', d, Object.assign({ runId: 'R3', afterCrossing: true }, asks)), { kind: 'edit', fromRunId: 'R3', skipped: 'repair_not_for_auto' });
  assert.deepStrictEqual(nextStep('draw', d, { runId: 'R3', hasKey: true }), { kind: 'edit', fromRunId: 'R3', skipped: 'repair_not_for_auto' });
  // through the crossing stage with no cards too
  const q = { status: 'none', kind: 'questions', stage: 'crossing', cards: 0 };
  assert.deepStrictEqual(nextStep('questions', q, Object.assign({ runId: 'Q2', stage: 'crossing', from: 'R2', fromResult: d }, asks)), { kind: 'edit', fromRunId: 'R2', skipped: 'repair_not_for_auto' });
});
test('a marked draw (or a 3.x run that names no mode) still goes to complete connections', () => {
  const d = { status: 'done', mode: 'equipment', outlets: { routed: 10, marked: 12 } };
  assert.deepStrictEqual(nextStep('draw', d, Object.assign({ runId: 'R3', afterCrossing: true }, asks)), { kind: 'repair', fromRunId: 'R3' });
  const { repairable } = require('../lib/chain');
  assert.strictEqual(repairable({ status: 'done' }), true);
  assert.strictEqual(repairable({ status: 'done', mode: 'equipment' }), true);
  assert.strictEqual(repairable({ status: 'done', mode: 'auto-planned' }), false);
});
test('the main process refuses complete connections on a run that is not marked', () => {
  const src = require('fs').readFileSync(require('path').join(__dirname, '..', 'main.js'), 'utf8');
  assert.match(src, /kind === 'repair' && !repairable\(/);
});
