'use strict';
// Task U: the app describes the workflow MedGas 2 actually runs. The step list has one source (MGStages.STATIONS),
// which must equal the stages the automatic run (lib/chain.js) reaches, for unmarked and for marked drawings; the
// new-project screen and the project page both draw it; steps that do not apply are shown as such; texts of the first
// application (four steps, ten rules as a requirement, complete connections on planned runs) are gone, in both languages.
const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const path = require('path');
const vm = require('vm');
const S = require('../renderer/stages.js');
const chain = require('../lib/chain.js');
const { page } = require('./fakedom.js');

const R = (f) => fs.readFileSync(path.join(__dirname, '..', 'renderer', f), 'utf8');
const keys = () => S.STATIONS.map((s) => s.key);

// Walk the automatic run the way main.js does: each finished job asks chain.nextStep what comes next; a questions stop
// is answered by the engineer (Continue: chain.afterQuestions); the hand-over is followed by his recalculation.
function walk(results, ctx) {
  const visited = [];
  let kind = 'check', stage = null, runId = 0, fromResult = null, afterCrossing = false, from = null;
  for (let i = 0; i < 20; i++) {
    runId += 1;
    visited.push(kind);
    const r = results(kind, stage, afterCrossing);
    const step = chain.nextStep(kind, r, Object.assign({ runId, from, stage, afterCrossing, fromResult }, ctx));
    if (kind === 'draw') fromResult = r;
    if (step.stop === 'questions') { const a = chain.afterQuestions(stage, { runId }); kind = a.kind; afterCrossing = !!a.afterCrossing; stage = null; continue; }
    if (step.stop === 'handover') { visited.push('recalc'); break; }
    if (step.stop) throw new Error('the walk stopped: ' + step.stop);
    from = kind === 'draw' ? runId : from;
    kind = step.kind; stage = step.stage || null; afterCrossing = kind === 'draw' ? afterCrossing : false;
  }
  return visited;
}
const firstVisits = (kinds) => kinds.map((k) => S.stationOf(k)).filter((k, i, a) => a.indexOf(k) === i);
const isSubsequence = (a, b) => { let j = 0; for (const x of b) if (x === a[j]) j += 1; return j === a.length; };

const unmarked = (kind, stage) => (kind === 'check' ? { status: 'checked', check: { ready: true, mode: 'auto-planned', items: [] } }
  : kind === 'questions' ? (stage === 'reading' ? { status: 'questions', cards: 3 } : { status: 'none', cards: 0 })
    : kind === 'draw' ? { status: 'done', mode: 'auto-planned', outlets: { marked: 40, routed: 37 } }
      : kind === 'edit' ? { status: 'edit-ready' } : { status: 'done' });
const marked = (kind, stage) => (kind === 'check' ? { status: 'checked', check: { ready: true, mode: 'equipment', items: [] } }
  : kind === 'questions' ? { status: 'none', cards: 0 }
    : kind === 'draw' ? { status: 'done', mode: 'equipment', outlets: { marked: 40, routed: 37 } }
      : kind === 'repair' ? { status: 'done', mode: 'equipment', outlets: { marked: 40, routed: 40 } }
        : kind === 'edit' ? { status: 'edit-ready' } : { status: 'done' });

test('the step list is the stages the automatic run reaches, in the order it first reaches them', () => {
  const auto = firstVisits(walk(unmarked, { asks: true, hasKey: true }));
  const mark = firstVisits(walk(marked, { asks: true, hasKey: true }));
  assert.deepStrictEqual(auto, ['check', 'questions', 'draw', 'edit3']);                 // no complete connections on a planned run
  assert.deepStrictEqual(mark, ['check', 'questions', 'draw', 'repair', 'edit3']);
  assert.ok(isSubsequence(auto, keys()) && isSubsequence(mark, keys()));
  const union = keys().filter((k) => auto.includes(k) || mark.includes(k));
  assert.deepStrictEqual(union, keys(), 'a step in the list that the run never reaches, or the reverse');
  // every kind of run the chain or the engineer starts belongs to a step
  for (const k of ['check', 'questions', 'draw', 'repair', 'edit', 'recalc']) assert.ok(keys().includes(S.stationOf(k)), k);
  assert.strictEqual(S.STATIONS.length, 5);
});

test('a marked drawing without a key, or with every outlet connected, goes from the draw to the edit file', () => {
  assert.deepStrictEqual(firstVisits(walk(marked, { asks: true, hasKey: false })), ['check', 'questions', 'draw', 'edit3']);
  const all = (k, st) => (k === 'draw' ? { status: 'done', mode: 'equipment', outlets: { marked: 40, routed: 40 } } : marked(k, st));
  assert.deepStrictEqual(firstVisits(walk(all, { asks: true, hasKey: true })), ['check', 'questions', 'draw', 'edit3']);
});

test('every step says how it runs and what it does, in both languages', () => {
  const en = page('en');
  en.load('i18n.js');
  for (const s of S.STATIONS) {
    for (const f of ['name', 'mode', 'about']) {
      assert.ok(s[f] && /[؀-ۿ]/.test(s[f]), `${s.key}.${f}`);
      assert.ok(Object.prototype.hasOwnProperty.call(en.win.MGLang.EN, s[f]), `${s.key}.${f} has no English: ${s[f]}`);
    }
  }
  assert.match(S.STATIONS.find((s) => s.key === 'repair').mode, /المعلَّمة/);
  assert.match(S.STATIONS.find((s) => s.key === 'questions').about, /بالصور/);
});

const run = (id, kind, result, meta) => ({ id, meta: Object.assign({ kind, started: '2026-12-09T08:00:00Z' }, meta || {}), result });
const draw = (mode, routed, marked0) => ({ status: 'done', stage: 'draw', mode, outlets: { marked: marked0, routed, not_routed: [] }, rules: { PASS: 1, FAIL: 0 }, for_engineer: [] });

test('complete connections is shown as not needed on a planned drawing, or when every outlet is connected', () => {
  const auto = S.stationStates([run('R3', 'draw', draw('auto-planned', 37, 40)), run('R2', 'questions', { status: 'none', cards: 0 }), run('R1', 'check', { status: 'checked', check: { ready: true, items: [] } })]);
  assert.strictEqual(auto.repair.state, 'skipped');
  assert.match(auto.repair.figure, /آليًا/);
  const full = S.stationStates([run('R3', 'draw', draw('equipment', 40, 40))]);
  assert.strictEqual(full.repair.state, 'skipped');
  const open = S.stationStates([run('R3', 'draw', draw('equipment', 37, 40))]);
  assert.strictEqual(open.repair.state, 'idle', 'a marked run with outlets left can still be completed');
  // the step the engineer is on is not changed by a skipped step
  assert.strictEqual(S.currentStation([run('R3', 'draw', draw('auto-planned', 37, 40))], { hasKey: true }), 'edit3');
});

test('a draw by an engine that asks nothing shows the questions step as skipped, not as waiting', () => {
  const st = S.stationStates([run('R2', 'draw', draw(undefined, 40, 40)), run('R1', 'check', { status: 'checked', check: { ready: true, items: [] } })]);
  assert.strictEqual(st.questions.state, 'skipped');
  assert.ok(st.questions.figure.length > 0);
  // a marked drawing whose questions run found nothing to ask: done, with "no questions"
  const none = S.stationStates([run('R2', 'questions', { status: 'none', cards: 0 })]);
  assert.strictEqual(none.questions.state, 'done');
  assert.strictEqual(none.questions.figure, 'لا أسئلة');
});

function newProject(lang) {
  const p = page(lang);
  for (const f of ['i18n.js', 'rules-ar.js', 'rules-en.js', 'stages.js', 'newproject.js']) p.load(f);
  const view = p.h('div', {});
  const state = { draft: {}, settings: { hasKey: false }, info: { units: ['mm', 'cm', 'm'], memoryGb: 16 },
    bundles: [{ name: 'medgas-architect', version: '4.1' }, { name: 'medgas-recalc', version: '0.3' }, { name: 'medgas-repair', version: '0.2' }] };
  p.win.viewNewProject({ h: p.h, api: {}, state, go() {}, toast() {}, errText: String, ERR: {}, view,
    architect: () => state.bundles.filter((b) => b.name === 'medgas-architect'), defaultBundle: () => state.bundles[0] });
  return { p, view };
}

test('the new-project screen lists the five steps of the project page, in Arabic and in English', () => {
  for (const lang of ['ar', 'en']) {
    const { p, view } = newProject(lang);
    const MG = p.win.MGStages;
    const stages = view.byClass('np-stage');
    assert.strictEqual(stages.length, 5, lang);
    const names = stages.map((s) => s.children.find((c) => c.tagName === 'B').textContent);
    assert.deepStrictEqual(names, [...MG.STATIONS.map((s) => s.name)], lang);
    const side = view.byClass('np-side')[0].textContent;
    const go = view.byClass('np-go')[0].textContent;
    if (lang === 'ar') {
      assert.deepStrictEqual(names, ['فحص الرسمة', 'الأسئلة', 'الرسم والحساب', 'إكمال الوصل', 'التعديل وإعادة الحساب']);
      assert.match(side, /للرسمة المعلَّمة فقط/);
      assert.match(go, /الأسئلة/);
      assert.match(view.textContent, /ارفع الرسمة كما وصلتك؛ التطبيق يقرأها ويسألك\./);
    } else {
      assert.deepStrictEqual(names, ['Drawing check', 'Questions', 'Draw and calculate', 'Complete connections', 'Edit and recalculate']);
      assert.match(side, /marked drawings only/);
      assert.match(go, /questions/i);
      assert.ok(!/[؀-ۿ]/.test(side), 'Arabic left on the English side: ' + side);
    }
  }
});

test('the project page draws one station per step, sizes itself to their number and marks a skipped step', () => {
  const p = page('ar');
  for (const f of ['i18n.js', 'stages.js']) p.load(f);
  p.win.MGStages = p.win.MGStages || S;
  p.load('project.js');
  p.win.MGProject.init({ h: p.h, state: { settings: { hasKey: false } } });
  const runs = [run('R3', 'draw', draw('auto-planned', 37, 40)), run('R1', 'check', { status: 'checked', check: { ready: true, items: [] } })];
  const MG = p.win.MGStages;
  const pipe = p.win.MGProject.pipe(MG.stationStates(runs), MG.currentStation(runs), {});
  const stations = pipe.byClass('station');
  assert.strictEqual(stations.length, MG.STATIONS.length);
  assert.match(pipe.style.cssText, new RegExp('--n:' + MG.STATIONS.length));
  const repair = stations[MG.STATIONS.findIndex((s) => s.key === 'repair')];
  assert.ok(repair.classList.contains('skipped'));
  assert.strictEqual(repair.byClass('valve')[0].textContent, '–');
  assert.match(repair.getAttribute('aria-label'), /لا يلزم/);
});

test('the edit step is numbered from the list, not written as step 4', () => {
  const s = R('project.js');
  assert.ok(!/class: 'ho-step' \}, '4'/.test(s), 'the hand-over still says step 4');
  assert.match(s, /class: 'ho-step' \}, String\(/);
});

test('the check of an unmarked drawing says the app reads and plans it, without the figures of a marked drawing', () => {
  const r = { status: 'checked', check: { ready: true, mode: 'auto-planned', items: [], counts: { units: 212, units_in_groups: 0, groups: 0, groups_usable: 0, floors_with_riser: 0, source_found: false } } };
  const s = S.summary(run('R1', 'check', r), {});
  assert.ok(s.figures.every((f) => f.level !== 'bad'), 'a red figure on an unmarked drawing');
  assert.ok(!s.figures.some((f) => /صاعد|مجموعة/.test(f.label)), 'zones or risers counted on an unmarked drawing');
  assert.strictEqual(s.figures[0].value, '212');
  assert.match(s.next.text, /الأسئلة/);
  const m = S.summary(run('R1', 'check', { status: 'checked', check: { ready: true, mode: 'equipment', items: [], counts: { units: 9, units_in_groups: 9, groups: 2, groups_usable: 2, floors_with_riser: 1, source_found: true } } }), {});
  assert.strictEqual(m.figures.length, 4, 'a marked drawing keeps its four figures');
  assert.match(m.next.text, /الأسئلة/);
});

test('without a key, the hint about complete connections is given only for a marked drawing with outlets left', () => {
  assert.ok(!S.summary(run('R2', 'draw', draw('auto-planned', 37, 40)), { hasKey: false }).next.hint);
  assert.ok(!S.summary(run('R2', 'draw', draw('equipment', 40, 40)), { hasKey: false }).next.hint);
  assert.match(S.summary(run('R2', 'draw', draw('equipment', 37, 40)), { hasKey: false }).next.hint, /مفتاح API/);
});

// ---- texts: every interface text has its English, and none of the first application's texts is left
function usedTexts() {
  const dir = path.join(__dirname, '..', 'renderer');
  const out = [];
  for (const f of fs.readdirSync(dir).filter((x) => x.endsWith('.js') && !['i18n.js', 'rules-ar.js', 'rules-en.js'].includes(x))) {
    const src = R(f);
    out.push(...[...src.matchAll(/\btrn?\('((?:[^'\\]|\\.)*)'/g)].map((m) => [f, m[1]]));
    out.push(...[...src.matchAll(/trn0?\([^,]+,\s*\[([^\]]*)\]/g)].flatMap((m) => [...m[1].matchAll(/'((?:[^'\\]|\\.)*)'/g)].map((x) => [f, x[1]])));
  }
  out.push(...[...R('index.html').matchAll(/data-tr>([^<]+)</g)].map((m) => ['index.html', m[1]]));
  return out.filter(([, s]) => /[؀-ۿ]/.test(s));
}
function rules(lang) {
  const root = { localStorage: { getItem: () => lang, setItem() {} } };
  root.window = root;
  vm.runInNewContext(R('i18n.js'), { window: root, globalThis: root });
  vm.runInNewContext(R('rules-ar.js') + '\n' + R('rules-en.js'), { window: root, globalThis: root });
  return root.RULES_AR;
}
const flat = (o) => (typeof o === 'string' ? [o] : Array.isArray(o) ? o.flatMap(flat) : o && typeof o === 'object' ? Object.values(o).flatMap(flat) : []);
const shape = (o) => (typeof o === 'string' ? 's' : Array.isArray(o) ? o.map(shape) : Object.fromEntries(Object.entries(o).map(([k, v]) => [k, shape(v)])));

test('every interface text has its English, and the English rules have the shape of the Arabic ones', () => {
  const p = page('en'); p.load('i18n.js');
  const EN = p.win.MGLang.EN;
  const missing = usedTexts().filter(([, s]) => !Object.prototype.hasOwnProperty.call(EN, s));
  assert.ok(usedTexts().length > 500);
  assert.deepStrictEqual(missing, []);
  assert.strictEqual(JSON.stringify(shape(rules('en'))), JSON.stringify(shape(rules('ar'))));
});

// Derived from the inventory of task U: wording of the first application that no longer describes MedGas 2.
const DENY = [
  /الخطوات الآلية الثلاث/, /الخطوة 4/, /القواعد العشر/, /عشر قواعد/, /جهّزت الرسمة/, /تجهيز الرسمة/, /ثم إكمال الوصل/, /بإكمال الوصل أو بيدك/,
  /ما يجب أن تكون عليه الرسمة/, /يقرأ الرسمة فقط/, /أنت تضع المعدّات على الرسمة قبل الإدخال/, /ثم يكمل إلى إكمال الوصل أو/,
  /three automatic steps/i, /\bstep 4\b/i, /ten rules/i, /prepare(d)? the drawing/i, /What the drawing must contain/i, /You place the equipment on the drawing before/i,
];
test('no wording of the first application is left in the texts the app shows, in either language', () => {
  const p = page('en'); p.load('i18n.js');
  const EN = p.win.MGLang.EN;
  const texts = usedTexts().map(([f, s]) => [f, s, EN[s] || '']);
  texts.push(...flat(rules('ar')).map((s) => ['rules-ar.js', s, '']), ...flat(rules('en')).map((s) => ['rules-en.js', s, '']));
  texts.push(...S.STATIONS.flatMap((s) => [['stages.js', s.mode, EN[s.mode] || ''], ['stages.js', s.about, EN[s.about] || '']]));
  const hits = texts.filter(([, a, e]) => DENY.some((re) => re.test(a) || re.test(e)));
  assert.deepStrictEqual(hits, []);
  // the app is MedGas 2 wherever it names itself
  const feed = JSON.parse(fs.readFileSync(path.join(__dirname, '..', '..', 'updates.json'), 'utf8'));
  assert.strictEqual(feed.app.latest, require('../package.json').version);
});
