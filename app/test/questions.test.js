'use strict';
// The questions page: the state of each card from the answers file, the suggestion pre-selected, the questions station,
// and every interface text of the page translated.
const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const path = require('path');
const Q = require('../renderer/questions.js');
const S = require('../renderer/stages.js');

const sub = (rid) => ({ key: `F1|${rid}`, floor: 'F1', region: rid, label: '', signature: { floor_name: 'G', centroid_m: [1, 1], label: '' } });
const crossing = {
  id: 'c0ffee0000000001', kind: 'crossing', floor: 'F1', writes: 'crossing', subjects: [sub('R1'), sub('R2'), sub('R3')],
  answers: [{ value: 'pass', text: 'pass' }, { value: 'no pass', text: 'no pass' }, { value: 'all_as_suggested', text: 'All as suggested' }],
  suggestion: { by: 'agent', answers: { 'F1|R1': 'pass', 'F1|R2': 'no pass' } }, default: { answer: 'pass', listed: [] },
};
const symbol = {
  id: 'c0ffee0000000003', kind: 'symbol_role', floor: null, writes: 'symbols', subjects: [{ key: 'BED-A', family: 'BED-A', positions: 4 }],
  answers: [{ value: 'patient_bed', text: 'patient bed' }, { value: 'furniture', text: 'furniture' }], suggestion: null, default: { answer: 'keep', listed: [] },
};
const none = { values: {}, notSure: false, note: '' };

test('a card is open, partly answered, answered or "not sure" from what the answers file says', () => {
  assert.strictEqual(Q.cardState(crossing, none), 'open');
  assert.strictEqual(Q.cardState(crossing, { values: { 'F1|R1': 'pass' }, notSure: false, note: '' }), 'partial');
  assert.strictEqual(Q.cardState(crossing, { values: { 'F1|R1': 'pass', 'F1|R2': 'pass', 'F1|R3': 'no pass' }, notSure: false, note: '' }), 'answered');
  assert.strictEqual(Q.cardState(symbol, { values: {}, notSure: true, note: '' }), 'not_sure');
});

test('the suggestion is pre-selected but not counted as answered until the engineer confirms it', () => {
  const rows = Q.subjectRows(crossing, none);
  assert.deepStrictEqual(rows.map((r) => [r.key, r.selected, r.suggested, r.saved]),
    [['F1|R1', 'pass', 'pass', null], ['F1|R2', 'no pass', 'no pass', null], ['F1|R3', null, null, null]]);
  const after = Q.subjectRows(crossing, { values: { 'F1|R2': 'pass' }, notSure: false, note: '' });
  assert.deepStrictEqual(after[1], Object.assign({}, after[1], { selected: 'pass', suggested: 'no pass', saved: 'pass' }));
});

test('"all as suggested" is offered only when the card offers it', () => {
  assert.strictEqual(Q.offersAll(crossing), true);
  assert.strictEqual(Q.offersAll(symbol), false);
  assert.deepStrictEqual(Q.choices(crossing).map((a) => a.value), ['pass', 'no pass']);
});

test('the counts at the top of the page', () => {
  const choices = { [crossing.id]: none, [symbol.id]: { values: { 'BED-A': 'furniture' }, notSure: false, note: '' } };
  assert.deepStrictEqual(Q.counts([crossing, symbol], choices), { cards: 2, answered: 1, open: 1, notSure: 0 });
});

test('the questions station sits between the check and the draw, for both rounds', () => {
  assert.deepStrictEqual(S.STATIONS.map((s) => s.key), ['check', 'questions', 'draw', 'repair', 'edit3']);
  assert.strictEqual(S.stationOf('questions'), 'questions');
  const run = (id, kind, result, extra) => ({ id, meta: Object.assign({ kind, started: '2026-12-09T01:00:00Z', finished: '2026-12-09T01:01:00Z' }, extra || {}), result });
  const q = run('R2', 'questions', { status: 'questions', kind: 'questions', stage: 'reading', cards: 4, summary: { cards: 4, without_suggestion: 1 } }, { stage: 'reading' });
  const runs = [q, run('R1', 'check', { status: 'checked', check: { ready: true, items: [] } })];
  assert.strictEqual(S.kindOf(q), 'questions');
  assert.strictEqual(S.stationStates(runs).questions.state, 'done');
  assert.strictEqual(S.currentStation(runs), 'questions');
  assert.strictEqual(S.summary(q).next.primary.action, 'questions');
  const zero = run('R2', 'questions', { status: 'none', kind: 'questions', stage: 'reading', cards: 0, summary: { cards: 0 } }, { stage: 'reading' });
  assert.strictEqual(S.currentStation([zero, runs[1]]), 'draw');
  const failed = run('R2', 'questions', { status: 'error', kind: 'questions', message: 'x' }, { stage: 'reading' });
  assert.strictEqual(S.stationStates([failed]).questions.state, 'failed');
});

test('every interface text of the questions page has its English', () => {
  global.window = undefined;
  const src = fs.readFileSync(path.join(__dirname, '..', 'renderer', 'questions.js'), 'utf8');
  const i18n = { };
  require('vm').runInNewContext(fs.readFileSync(path.join(__dirname, '..', 'renderer', 'i18n.js'), 'utf8'), { window: i18n, globalThis: i18n });
  const EN = i18n.MGLang.EN;
  const found = [...src.matchAll(/\btrn?\('((?:[^'\\]|\\.)*)'/g)].map((m) => m[1]);
  const plural = [...src.matchAll(/trn\([^,]+,\s*\[([^\]]*)\]/g)].flatMap((m) => [...m[1].matchAll(/'((?:[^'\\]|\\.)*)'/g)].map((x) => x[1]));
  const missing = found.concat(plural).filter((s) => /[؀-ۿ]/.test(s) && !Object.prototype.hasOwnProperty.call(EN, s));
  assert.ok(found.length > 20);
  assert.deepStrictEqual(missing, []);
});

test('the bridge offers the questions page only named actions', () => {
  const preload = fs.readFileSync(path.join(__dirname, '..', 'preload.js'), 'utf8');
  for (const [name, ch] of [['questions', 'questions:get'], ['questionImage', 'questions:image'], ['saveAnswer', 'answers:save'], ['continueQuestions', 'questions:continue']]) {
    assert.match(preload, new RegExp(`${name}:\\s*call\\('${ch}'\\)`));
  }
  const main = fs.readFileSync(path.join(__dirname, '..', 'main.js'), 'utf8');
  assert.match(main, /'questions', 'draw', 'repair', 'edit', 'recalc'\]\.includes\(kind\)/);
  assert.match(main, /questions:image[\s\S]{0,200}\[0-9a-f\]/);           // card ids only, never a path from the page
});

test('the riser click card says the filled areas are the confirmed corridors and states the acceptance tolerance', () => {
  const card = { id: 'c0ffee0000000009', kind: 'riser', pick: { kind: 'point', writes: 'risers', transform: 'questions/x.json', tolerance_m: 3.0, shows: 'confirmed corridors (filled)' } };
  const t = Q.pickHint(card, true);
  assert.match(t, /3 م/);                                               // the tolerance from the card, not a fixed text
  assert.match(t, /المساحات الملوّنة/);
  assert.match(Q.pickHint({ ...card, pick: { ...card.pick, tolerance_m: 2.5 } }, true), /2\.5 م/);
  assert.doesNotMatch(Q.pickHint({ ...card, pick: { kind: 'point' } }, true), /undefined|NaN/);   // an older engine: no tolerance named
  assert.match(Q.pickHint(card, false), /لا تحويل/);
});
