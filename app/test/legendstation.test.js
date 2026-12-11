'use strict';
// Integration test of 136f68a: after a legend run (engine 5.0) the project's Questions step still said "not started".
// A legend draw holds its own questions (no questions run): the step reflects them.
const test = require('node:test');
const assert = require('node:assert');
const S = require('../renderer/stages.js');

const check = { id: 'R1', meta: { kind: 'check', bundle: { name: 'medgas-architect', version: '5.0' }, finished: true }, result: { status: 'done', stage: 'check', check: { items: [] } } };
const legendDraw = (id, open, from) => ({ id, meta: { kind: 'draw', legend: true, legend_from: from || null, bundle: { name: 'medgas-architect', version: '5.0' }, finished: true },
  result: { status: 'done', stage: 'draw', mode: 'legend', legend: { status: open ? 'INCOMPLETE' : 'COMPLETE', open_questions: open } } });

test('a legend draw with open questions: the Questions step waits for the answers and is the current step', () => {
  const runs = [legendDraw('R2', 7), check];
  const st = S.stationStates(runs, { hasKey: false });
  assert.strictEqual(st.questions.state, 'waiting');
  assert.strictEqual(st.questions.run.id, 'R2');
  assert.match(st.questions.figure, /7/);
  assert.strictEqual(S.currentStation(runs, { hasKey: false }), 'questions');
});

test('answered and continued: the Questions step is done, with the run that asked them', () => {
  const runs = [legendDraw('R3', 0, 'R2'), legendDraw('R2', 7), check];
  const st = S.stationStates(runs, { hasKey: false });
  assert.strictEqual(st.questions.state, 'done');
  assert.strictEqual(st.questions.run.id, 'R2');
  assert.notStrictEqual(S.currentStation(runs, { hasKey: false }), 'questions');
  // still open questions after continuing (a new round asks again): waits on the newest draw
  const again = [legendDraw('R3', 2, 'R2'), legendDraw('R2', 7), check];
  assert.strictEqual(S.stationStates(again, {}).questions.state, 'waiting');
  assert.strictEqual(S.stationStates(again, {}).questions.run.id, 'R3');
});

test('a legend draw that asked nothing: the step is done with "no questions"', () => {
  const st = S.stationStates([legendDraw('R2', 0), check], {});
  assert.strictEqual(st.questions.state, 'done');
  assert.strictEqual(st.questions.figure, 'لا أسئلة');
});

test('a 4.1 project with no questions run is unchanged (the step stays idle until asked)', () => {
  const c = { id: 'R1', meta: { kind: 'check', bundle: { name: 'medgas-architect', version: '4.1' }, finished: true }, result: { status: 'done', check: { items: [] } } };
  assert.strictEqual(S.stationStates([c], {}).questions.state, 'idle');
});

test('the project pipe shows the waiting state', () => {
  const src = require('fs').readFileSync(require('path').join(__dirname, '..', 'renderer', 'project.js'), 'utf8');
  assert.match(src, /st\.state === 'waiting' \? '\?'/);
  assert.match(require('fs').readFileSync(require('path').join(__dirname, '..', 'renderer', 'style.css'), 'utf8'), /\.station\.waiting \.valve\{/);
});
