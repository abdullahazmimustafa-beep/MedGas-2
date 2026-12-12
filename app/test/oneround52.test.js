'use strict';
// Engine 5.2 in the app (owner, 2026-12-12 04:27): ONE page of at most 25 questions, then the draw, then the edit stage.
// The default engine for a new project is 5.2, defined in the app itself (not by the update feed); 4.1 stays selectable;
// a project keeps its engine. Continue on a one-round page marks the round over in the answers (legend._round_done).
const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const path = require('path');
const E = require('../renderer/engines.js');
const AN = require('../lib/answers.js');
const CH = require('../lib/chain.js');
const S = require('../renderer/stages.js');
const { page } = require('./fakedom');

const eng = (v, legend) => ({ name: 'medgas-architect', version: v, asks: true, legend: !!legend });
const four = [eng('4.1'), eng('5.0', true), eng('5.1', true), eng('5.2', true)];
const feed = JSON.parse(fs.readFileSync(path.join(__dirname, '..', '..', 'updates.json'), 'utf8'));
const src = (f) => fs.readFileSync(path.join(__dirname, '..', f), 'utf8');
const tick = () => new Promise((r) => setImmediate(r));

test('engine 5.2 is the default for a new project, with or without the feed flags', () => {
  for (const flags of [{}, E.flagsFromFeed(feed)]) {
    const list = E.withFlags(four, flags);
    assert.strictEqual(E.pickDefault(list, null).version, '5.2');
    assert.deepStrictEqual(E.forNewProject(list).map((b) => b.version), ['4.1', '5.2']);
  }
  // without 5.2 installed, the experimental engines the app knows (5.0, 5.1) are still never the default
  assert.strictEqual(E.pickDefault(E.withFlags(four.slice(0, 3), {}), null).version, '4.1');
});

test('a saved default on a superseded experimental engine gives way to 5.2; a saved 4.1 is kept; a project keeps its engine', () => {
  const list = E.withFlags(four, {});
  assert.strictEqual(E.pickDefault(list, { name: 'medgas-architect', version: '5.1' }).version, '5.2');
  assert.strictEqual(E.pickDefault(list, { name: 'medgas-architect', version: '4.1' }).version, '4.1');
  assert.strictEqual(E.engineFor({ bundle: { name: 'medgas-architect', version: '5.1' }, mode: 'legend' }, list, null).version, '5.1');
  assert.strictEqual(E.engineFor({ bundle: { name: 'medgas-architect', version: '4.1' } }, list, null).version, '4.1');
});

test('the feed lists 5.2 as a normal (not experimental) engine for app 2.0.0-alpha.9', () => {
  const e = feed.bundles.find((b) => b.name === 'medgas-architect' && b.version === '5.2');
  assert.ok(e, 'a 5.2 entry');
  assert.notStrictEqual(e.experimental, true);
  assert.strictEqual(e.file, 'bundles/medgas-architect-v5.2.zip');
  assert.strictEqual(e.min_app, '2.0.0-alpha.9');
  assert.strictEqual(feed.app.latest, '2.0.0-alpha.9');
  assert.ok(fs.existsSync(path.join(__dirname, '..', '..', e.file)));
  for (const v of ['5.0', '5.1']) assert.ok(fs.existsSync(path.join(__dirname, '..', '..', `bundles/medgas-architect-v${v}.zip`)), v);
});

test('Continue on a one-round page marks the round over; the marker is valid and reaches the engine', () => {
  const a = AN.roundDone(AN.emptyAnswers());
  assert.strictEqual(a.legend._round_done, true);
  assert.deepStrictEqual(AN.validateShape(a), []);
  assert.strictEqual(AN.forEngine(a).legend._round_done, true);
  assert.ok(AN.validateShape({ format: AN.FORMAT, legend: { _round_done: 'yes' } }).length);
  const main = src('main.js');
  assert.match(main, /one_round[\s\S]{0,200}AN\.roundDone\(readAnswers\(projectId\), /);
});

test('after the one round the draw goes straight to the edit file; it never stops for recovery questions', () => {
  const done = { status: 'done', mode: 'legend', legend: { status: 'COMPLETE-WITH-ASSUMPTIONS', open_questions: 0, edit_stage_ready: true }, outlets: { routed: 10, marked: 10 } };
  const nx = CH.nextStep('draw', done, { legend: true, runId: 'R3' });
  assert.deepStrictEqual([nx.kind, nx.fromRunId], ['edit', 'R3']);
  // the first draw of a 5.2 project stops at its one page
  const page1 = { status: 'stopped', legend: { open_questions: 7, one_round: { asked: 7, budget: 25 } } };
  assert.deepStrictEqual(CH.nextStep('draw', page1, { legend: true, runId: 'R2' }), { stop: 'questions', runId: 'R2' });
});

test('the result of a 5.2 draw: COMPLETE-WITH-ASSUMPTIONS, the units by route level and the wall crossings, in both languages', () => {
  const L = { status: 'COMPLETE-WITH-ASSUMPTIONS', headline: 'COMPLETE-WITH-ASSUMPTIONS: every service of all 9 units is connected; some answers and routes are assumed (check them at the edit stage)',
    units: 9, complete: 9, open_questions: 0, route_levels: { strict: 5, room: 2, wall: 1, direct: 1, none: 0, 'no gas': 0 }, wall_crossings: 3,
    one_round: { asked: 4, assumed: 11, budget: 25, round_done: true }, items: [] };
  const s = S.legendOf(L);
  assert.strictEqual(s.status, 'COMPLETE-WITH-ASSUMPTIONS');
  assert.deepStrictEqual(s.routes, { strict: 5, room: 2, wall: 1, direct: 1, none: 0, 'no gas': 0, crossings: 3 });
  for (const lang of ['ar', 'en']) {
    const p = page(lang);
    for (const f of ['i18n.js', 'rules-ar.js', 'rules-en.js', 'steps.js', 'stages.js']) p.load(f);
    const box = p.win.MGStages.legendBlock(p.h, p.win.MGStages.legendOf(L));
    const t = box.textContent;
    if (lang === 'ar') { assert.match(t, /مكتمل مع افتراضات/); assert.match(t, /عبر جدار/); assert.match(t, /اختراقات جدران: 3/); }
    else { assert.match(t, /Complete with assumptions/); assert.match(t, /through a wall: 1/); assert.match(t, /wall crossings: 3/); }
  }
});

const card = (id, kind, extra) => Object.assign({ id, kind, stage: 'legend', floor: 'F1', writes: 'room_blocks', subjects: [{ key: 'ward', rooms: 3 }],
  answers: [{ value: 'A', text: 'A' }, { value: 'none', text: 'none' }], suggestion: { by: 'engine', answers: { ward: 'A' } }, default: { note: '' },
  picture: { floor: 'F1' }, image: `questions/${id}.png` }, extra || {});

test('the one-round page: "x of N answered", "skip the rest: use the suggestions", and no "next round"', async () => {
  for (const lang of ['ar', 'en']) {
    const p = page(lang);
    for (const f of ['i18n.js', 'questions.js']) p.load(f);
    const view = p.h('div', {});
    const cards = [card('ab00000000000001', 'room_block'), card('ab00000000000002', 'room_block', { subjects: [{ key: 'icu', rooms: 1 }], suggestion: { by: 'engine', answers: { icu: 'A' } } })];
    let continued = 0, went = null;
    const api = {
      project: async () => ({ id: 'P1', name: 'H' }),
      questions: async () => ({ ok: true, stage: 'legend', questions: { stage: 'legend', page_size: 25, summary: { cards: 2 }, one_round: { asked: 2, candidates: 9, assumed: 7, budget: 25 }, cards },
        choices: { ab00000000000001: { values: { ward: 'A' }, points: {}, notSure: false, note: '' } }, started: '2026-12-12' }),
      questionImage: async () => ({ ok: true, src: 'data:image/png;base64,AA', transform: null }),
      continueQuestions: async () => { continued += 1; return { ok: true, runId: 'R9' }; },
    };
    p.win.MGQuestions.init({ h: p.h, api, toast() {}, go: (...a) => { went = a; }, errText: String, fmtDate: String, state: { info: { busy: false } }, view });
    await p.win.MGQuestions.view({ projectId: 'P1', runId: 'R1' });
    await tick(); await tick();
    const t = view.textContent;
    assert.match(t, lang === 'ar' ? /أُجيب 1 من 2/ : /1 of 2 answered/);
    assert.match(t, lang === 'ar' ? /7 سؤالًا آخر لن يُسأل/ : /7 other questions are not asked/);
    assert.ok(!/الجولة التالية|next round/.test(t), lang + ': no next round on a one-round page');
    const skip = view.byTag('button').find((b) => /تخطَّ الباقي|Skip the rest/.test(b.textContent));
    assert.ok(skip, lang + ': the skip button');
    skip.dispatch('click'); await tick();
    assert.strictEqual(continued, 1);
    assert.strictEqual(went[0], 'run');
  }
});

test('the first draw of a 5.2 project names its one page in the engineer\'s language', () => {
  const L = { status: 'INCOMPLETE', open_questions: 14, headline: "INCOMPLETE: nothing is routed yet. Open: one round of 14 question(s) (of 20 candidates; the rest take the engine's default, ASSUMED); FIRST: corridors not confirmed. Answer the legend questions and run again.",
    open: ["one round of 14 question(s) (of 20 candidates; the rest take the engine's default, ASSUMED)", 'FIRST: corridors not confirmed'] };
  assert.match(S.legendOf(L).headline, /جولة أسئلة واحدة: 14 سؤالًا من 20/);
});

test('integ10 item 2: the round record of the page reaches the result: asked, answered, suggestion used, not asked', () => {
  const a = AN.roundDone(AN.emptyAnswers(), ['c1', 'c2']);
  assert.deepStrictEqual(a.legend._round_cards, ['c1', 'c2']);
  assert.deepStrictEqual(AN.validateShape(a), []);
  assert.deepStrictEqual(AN.forEngine(a).legend._round_cards, ['c1', 'c2']);
  assert.match(src('main.js'), /AN\.roundDone\(readAnswers\(projectId\), \(qdoc\.cards \|\| \[\]\)\.map\(\(c\) => c\.id\)\)/);
  const L = { status: 'COMPLETE-WITH-ASSUMPTIONS', headline: '', items: [], one_round: { asked: 25, answered: 12, skipped: 13, not_asked: 4, assumed: 17, round_done: true } };
  for (const lang of ['ar', 'en']) {
    const p = page(lang);
    for (const f of ['i18n.js', 'rules-ar.js', 'rules-en.js', 'steps.js', 'stages.js']) p.load(f);
    const t = p.win.MGStages.legendBlock(p.h, p.win.MGStages.legendOf(L)).textContent;
    assert.match(t, lang === 'ar' ? /في الصفحة 25، أجبتَ عن 12، وأُخذ اقتراح التطبيق في 13؛ و4 لم تُسأل/ : /25 on the page, you answered 12, the app's suggestion was used for 13; 4 were not asked/);
  }
});

test('integ10 item 3: assumption and violation items show in Arabic on an Arabic page, in English on an English one', () => {
  const L = { status: 'INCOMPLETE', headline: '', items: [
    { code: 'L-ASSUMED-UNIT-ROOM', level: 'look', floor: 'GROUND', message: 'GROUND: a drawn Patient BHU stands in no room', message_ar: 'GROUND: Patient BHU مرسوم خارج كل غرفة' },
    { code: 'V-OUTSIDE', level: 'fix', floor: 'F1', where_m: [41.6, 70.0], message: 'F1: a pipe runs outside the building', message_ar: 'F1: أنبوب يمرّ خارج المبنى' }] };
  for (const lang of ['ar', 'en']) {
    const p = page(lang);
    for (const f of ['i18n.js', 'rules-ar.js', 'rules-en.js', 'steps.js', 'stages.js']) p.load(f);
    const t = p.win.MGStages.legendBlock(p.h, p.win.MGStages.legendOf(L)).textContent;
    if (lang === 'ar') { assert.match(t, /مرسوم خارج كل غرفة/); assert.match(t, /أنبوب يمرّ خارج المبنى/); assert.ok(!/stands in no room/.test(t)); }
    else { assert.match(t, /stands in no room/); assert.ok(!/مرسوم خارج/.test(t)); }
  }
});
