'use strict';
const test = require('node:test');
const assert = require('node:assert');
const S = require('../renderer/stages.js');

const run = (id, kind, result, extra) => ({ id, meta: Object.assign({ kind, started: `2026-12-07T0${id.length}:00:00Z` }, extra || {}), result });
const drawDone = (routed, marked, more) => Object.assign({ status: 'done', stage: 'draw', outlets: { routed, marked, not_routed: [] }, rules: { PASS: 20, FAIL: 0 },
  pressure_within_limit: { O2: true, VAC: true }, for_engineer: [], files: { dxf: '/o/a.dxf', xlsx: '/o/a.xlsx' } }, more || {});
const checkOk = { status: 'checked', check: { ready: true, counts: { units: 10 }, items: [] } };

test('edit and recalc are one station', () => {
  assert.strictEqual(S.stationOf('edit'), 'edit3');
  assert.strictEqual(S.stationOf('recalc'), 'edit3');
  assert.strictEqual(S.stationOf('check'), 'check');
});

test('kind of an old run without meta.kind comes from its result', () => {
  assert.strictEqual(S.kindOf({ id: 'R1', meta: {}, result: { stage: 'draw', status: 'done' } }), 'draw');
  assert.strictEqual(S.kindOf({ id: 'R1', meta: {}, result: null }), 'unknown');
});

test('no runs: the check is current and every station is idle', () => {
  const st = S.stationStates([]);
  assert.deepStrictEqual(Object.values(st).map((x) => x.state), ['idle', 'idle', 'idle', 'idle', 'idle']);
  assert.strictEqual(S.currentStation([]), 'check');
});

test('after a good check the draw is current', () => {
  assert.strictEqual(S.currentStation([run('R1', 'check', checkOk)]), 'draw');
});

test('after a draw with missing outlets: repair is current with a key, edit without', () => {
  const runs = [run('R2', 'draw', drawDone(170, 173)), run('R1', 'check', checkOk)];
  assert.strictEqual(S.currentStation(runs, { hasKey: true }), 'repair');
  assert.strictEqual(S.currentStation(runs, { hasKey: false }), 'edit3');
  assert.strictEqual(S.summary(runs[0], { hasKey: false }).next.primary.action, 'edit');
  assert.strictEqual(S.summary(runs[0], { hasKey: true }).next.primary.action, 'repair');
});

test('a draw with every outlet connected goes straight to the edit stage', () => {
  assert.strictEqual(S.currentStation([run('R2', 'draw', drawDone(5, 5))], { hasKey: true }), 'edit3');
});

test('a stopped latest draw makes the draw station failed and current', () => {
  const runs = [run('R3', 'draw', { status: 'stopped', stage: 'draw', message: 'No AVSU group can be routed' }), run('R2', 'draw', drawDone(5, 5))];
  const st = S.stationStates(runs);
  assert.strictEqual(st.draw.state, 'failed');
  assert.strictEqual(st.draw.run.id, 'R3');
  assert.strictEqual(S.currentStation(runs), 'draw');
});

test('a check the engine could not finish fails the check station', () => {
  const runs = [run('R1', 'check', { status: 'checked', check: { ready: false, stopped: 'No riser is marked', items: [] } })];
  assert.strictEqual(S.stationStates(runs).check.state, 'failed');
  assert.strictEqual(S.currentStation(runs), 'check');
});

test('recalc with blocking problems fails the edit station', () => {
  const runs = [run('R5', 'recalc', { status: 'problems', stage: 'recalc', recalc: { blocking: [{ code: 'LOOP' }] } }), run('R4', 'edit', { status: 'edit-ready', edit: { todo: 3 } })];
  assert.strictEqual(S.stationStates(runs).edit3.state, 'failed');
  assert.strictEqual(S.currentStation(runs), 'edit3');
});

test('draw summary: four figures, red attention before amber, missing values shown as unknown', () => {
  const r = drawDone(170, 173, { rules: { PASS: 20, FAIL: 1, REVIEW: 2 }, pressure_within_limit: { O2: true, VAC: false }, for_engineer: [{ id: 'X' }],
    outlets: { routed: 170, marked: 173, not_routed: [{ id: 'a', floor: 'F1', reason: 'no route' }] } });
  const s = S.summary(run('R2', 'draw', r), {});
  assert.strictEqual(s.figures.length, 4);
  assert.deepStrictEqual(s.figures[0], { value: '170', of: '173', label: 'مخرج موصول', level: 'warn' });
  const levels = s.attention.map((a) => a.level);
  assert.deepStrictEqual(levels, [...levels].sort((a, b) => ['bad', 'warn'].indexOf(a) - ['bad', 'warn'].indexOf(b)));
  assert.ok(s.attention.some((a) => a.text.includes('VAC')));
  const blank = S.summary(run('R9', 'draw', { status: 'done', stage: 'draw' }), {});
  assert.strictEqual(blank.figures[0].value, '؟');
});

test('check summary puts the things to fix first and offers to draw only when ready', () => {
  const r = { status: 'checked', check: { ready: false, counts: { units: 9, groups_usable: 2, groups: 3, floors_with_riser: 1, source_found: true },
    items: [{ code: 'mixed_departments', level: 'confirm', n: 2, where: [] }, { code: 'no_zone', level: 'fix', n: 3, where: [] }] } };
  const s = S.summary(run('R1', 'check', r), {});
  assert.strictEqual(s.attention[0].level, 'bad');
  assert.strictEqual(s.next.primary.action, 'check');
  const ok = S.summary(run('R1', 'check', checkOk), {});
  assert.strictEqual(ok.next.primary.action, 'draw');
});

test('rule counts are given in Arabic words, not PASS/FAIL', () => {
  const s = S.summary(run('R2', 'draw', drawDone(5, 5, { rules: { PASS: 3, FAIL: 1, REVIEW: 1, UNVERIFIED: 1 } })), {});
  assert.deepStrictEqual(s.rules, { met: 3, failed: 1, review: 2 });
  assert.ok(!JSON.stringify(s.figures).match(/PASS|FAIL|REVIEW/));
});

// ---- one status for the project, used by the start page, the projects list and the project page
const runNow = { id: 'R9', meta: { kind: 'draw', started: '2026-12-07T09:00:00Z' }, result: null };
const checkDone = { id: 'R1', meta: { kind: 'check', started: '2026-12-07T08:00:00Z', finished: '2026-12-07T08:01:00Z' }, result: { status: 'checked', check: { ready: true, items: [] } } };

test('a job running on a project with no result yet: running, and no "nothing run yet"', () => {
  const st = S.projectStatus([runNow], { projectId: 'P1', runId: 'R9', kind: 'draw' }, 'P1');
  assert.strictEqual(st.running, 'draw');
  assert.strictEqual(st.latest, null);
  assert.strictEqual(st.text, 'يعمل الآن: الرسم والحساب');
});

test('the running station is marked even when the project has older results', () => {
  const st = S.projectStatus([runNow, checkDone], { projectId: 'P1', runId: 'R9', kind: 'draw' }, 'P1');
  assert.strictEqual(st.states.draw.state, 'running');
  assert.strictEqual(st.states.check.state, 'done');
  assert.strictEqual(st.latest.id, 'R1');
});

test('a job on another project does not change this one', () => {
  const st = S.projectStatus([checkDone], { projectId: 'P2', runId: 'R5', kind: 'draw' }, 'P1');
  assert.strictEqual(st.running, null);
  assert.strictEqual(st.states.draw.state, 'idle');
  assert.strictEqual(st.text, 'فحص الرسمة: جاهزة');
});

test('the result shown by default is the newest finished run, never a run still in progress', () => {
  const recalc = { id: 'R5', meta: { kind: 'recalc', started: '2026-12-07T10:00:00Z', finished: '2026-12-07T10:04:00Z' }, result: { status: 'done', outlets: { routed: 3, marked: 3 } } };
  const draw = { id: 'R3', meta: { kind: 'draw', started: '2026-12-07T09:00:00Z', finished: '2026-12-07T09:30:00Z' }, result: { status: 'done', outlets: { routed: 3, marked: 3 } } };
  assert.strictEqual(S.latestRun([runNow, recalc, draw]).id, 'R5');
  assert.strictEqual(S.latestRun([runNow]), null);
});

test('a check with units outside the groups names the cost of drawing anyway', () => {
  const r = { id: 'R1', meta: { kind: 'check' }, result: { status: 'checked', check: { ready: false, counts: { units: 532, units_in_groups: 527 }, items: [{ code: 'no_zone', level: 'fix', n: 5, where: [] }] } } };
  const s = S.summary(r, {});
  assert.strictEqual(s.next.secondary.label, 'ارسم مع استبعاد 5 وحدات');
  assert.strictEqual(s.figures[0].value, '527');
  assert.strictEqual(s.figures[0].of, '532');
});

test('while a job runs, its station is the current one (not the step before it)', () => {
  const st = S.projectStatus([runNow], { projectId: 'P1', runId: 'R9', kind: 'draw' }, 'P1');
  assert.strictEqual(st.current, 'draw');
});

// ---- time under each step, and the total
const timed = (id, kind, start, mins, result) => ({ id, meta: { kind, started: start, finished: new Date(Date.parse(start) + mins * 60000).toISOString() }, result });
test('each step shows the time of the run it shows, and the edit step adds its edit file and recalculation', () => {
  const runs = [timed('R5', 'recalc', '2026-12-07T10:00:00Z', 4, { status: 'done', outlets: { routed: 3, marked: 3 } }),
    timed('R4', 'edit', '2026-12-07T09:50:00Z', 1.5, { status: 'edit-ready' }),
    timed('R3', 'repair', '2026-12-07T09:00:00Z', 50, { status: 'done', outlets: { routed: 3, marked: 3 } }),
    timed('R2', 'draw', '2026-12-07T08:20:00Z', 38, { status: 'done', outlets: { routed: 2, marked: 3 } }),
    timed('R1', 'check', '2026-12-07T08:18:00Z', 0.75, { status: 'checked', check: { ready: true, items: [] } })];
  const t = S.times(runs);
  assert.deepStrictEqual(t.station, { check: 45, questions: null, draw: 2280, repair: 3000, edit3: 330 });
  assert.strictEqual(t.total, 45 + 2280 + 3000 + 330);
});
test('a step not run has no time, and unknown is not zero', () => {
  const t = S.times([timed('R1', 'check', '2026-12-07T08:18:00Z', 1, { status: 'checked', check: { ready: true, items: [] } })]);
  assert.strictEqual(t.station.draw, null);
  assert.strictEqual(t.total, 60);
  assert.strictEqual(S.times([{ id: 'R1', meta: { kind: 'check', started: 'x' }, result: { status: 'checked' } }]).station.check, null);
});
test('durations are written short, in hours, minutes and seconds', () => {
  assert.strictEqual(S.duration(45), '45 ث');
  assert.strictEqual(S.duration(2280), '38 د');
  assert.strictEqual(S.duration(5655), '1 س 34 د');
  assert.strictEqual(S.duration(null), '');
});

// ---- who does the work, shown under each step and button
test('who does each step: Python alone, or Python with the agent and rough shares', () => {
  assert.strictEqual(S.who('check'), 'Python only');
  assert.strictEqual(S.who('draw', { agent: false }), 'Python only');
  assert.strictEqual(S.who('draw', { agent: true }), 'Python ≈95% + AI agent ≈5%');
  assert.strictEqual(S.who('repair'), 'Python ≈80% + AI agent ≈20%');
  assert.strictEqual(S.who('edit3'), 'Engineer + Python');
  assert.strictEqual(S.who('recalc'), 'Python only');
  assert.strictEqual(S.who('preview'), 'Python only');
});

test('the recalculation of the same edit file keeps one clear name on every screen', () => {
  const bad = S.summary(run('R5', 'recalc', { status: 'problems', stage: 'recalc', recalc: { blocking: [{ code: 'LOOP' }] } }), {});
  assert.strictEqual(bad.next.primary.action, 'recalc-again');
  assert.strictEqual(bad.next.primary.label, 'أعد الحساب على ملف التعديل بعد حفظه');
});

// review finding 6: questions runs call the picture task when a key is saved
test('questions runs count as using the agent when a key is saved', () => {
  assert.strictEqual(S.usesApi('questions', { agent: true }), true);
  assert.strictEqual(S.usesApi('questions', { agent: false }), false);
  assert.strictEqual(S.who('questions', { agent: true }), 'Python + AI agent (room pictures)');
  assert.strictEqual(S.who('questions', { agent: false }), 'Python only');
  assert.match(S.who('chain', { agent: true }), /questions/);
  const app = require('fs').readFileSync(require('path').join(__dirname, '..', 'renderer', 'app.js'), 'utf8');
  assert.ok(!app.includes('خطوتان فقط تستعملان'));
  assert.match(app, /«الأسئلة»/);
});

// task M review I2: what the run could not settle is shown, on the questions stage and on draw runs
test('questions summary lists the cards asked again after their answer (I-ANSWERS)', () => {
  const item = { id: 'I-ANSWERS-c3-F1|R4', question: 'question already answered', note: 'card c3 asks again', code: 'I-ANSWERS', level: 'confirm', floor: 'F1', where_m: [12.3, 4.5], message: 'card c3 asks again' };
  const s = S.summary(run('R2', 'questions', { status: 'questions', stage: 'reading', cards: 3, summary: { without_suggestion: 3 }, for_engineer: [item] }), {});
  const a = s.attention.find((x) => x.code === 'answered_again');
  assert.ok(a, JSON.stringify(s.attention));
  assert.strictEqual(a.count, 1);
  assert.deepStrictEqual(a.list, [item]);
  assert.ok(a.text && a.text.includes('1'));
  const none = S.summary(run('R3', 'questions', { status: 'questions', stage: 'reading', cards: 3, summary: {}, for_engineer: [] }), {});
  assert.ok(!none.attention.some((x) => x.code === 'answered_again'));
});

test('a done draw says how many items there are to check (outlets not routed + items for the engineer)', () => {
  const r = drawDone(170, 173, { for_engineer: [{ id: 'P-RISER' }, { id: 'I-PRESSURE-VAC', code: 'I-PRESSURE', level: 'fix' }],
    outlets: { routed: 170, marked: 173, not_routed: [{ id: 'a' }, { id: 'b' }, { id: 'c' }] } });
  const s = S.summary(run('R2', 'draw', r), {});
  assert.strictEqual(s.done.count, 5);
  assert.ok(s.done.text.includes('5'));
  assert.strictEqual(S.summary(run('R4', 'draw', drawDone(5, 5)), {}).done.count, 0);
});

test('final review C1: an auto-planned draw with missing outlets offers the edit file, not complete connections', () => {
  const runs = [run('R2', 'draw', drawDone(130, 131, { mode: 'auto-planned' })), run('R1', 'check', checkOk)];
  assert.strictEqual(S.currentStation(runs, { hasKey: true }), 'edit3');
  assert.strictEqual(S.summary(runs[0], { hasKey: true }).next.primary.action, 'edit');
  const marked = [run('R2', 'draw', drawDone(10, 12, { mode: 'equipment' }))];
  assert.strictEqual(S.summary(marked[0], { hasKey: true }).next.primary.action, 'repair');
});

test('final review I2: answers that no longer match the drawing are their own line on the questions stage', () => {
  const again = { id: 'I-ANSWERS-c3-F1|R4', code: 'I-ANSWERS', level: 'confirm', question: 'question already answered', note: 'x' };
  const orphan = { id: 'I-ORPHAN-F1-R12', code: 'I-ORPHAN', level: 'confirm', question: 'answer no longer matches the drawing', note: 'y', floor: 'F1', where_m: [1, 2] };
  const s = S.summary(run('R2', 'questions', { status: 'none', stage: 'reading', cards: 0, summary: {}, for_engineer: [again, orphan] }), {});
  const a = s.attention.find((x) => x.code === 'answered_again');
  const o = s.attention.find((x) => x.code === 'orphan_answers');
  assert.ok(a && o, JSON.stringify(s.attention));
  assert.deepStrictEqual(a.list, [again]);
  assert.deepStrictEqual(o.list, [orphan]);
  assert.ok(o.text && o.text.includes('1'));
});

test('fix wave: the per-floor items of a run are one problem line per kind, fix-level apart', () => {
  const fs = require('fs'), path = require('path'), vm = require('vm');
  const win = { MGStages: S, MGViewer: { itemsOf: () => [] } };
  vm.runInNewContext(fs.readFileSync(path.join(__dirname, '..', 'renderer', 'problems.js'), 'utf8'), { window: win, tr: (s, a) => (a ? s.replace(/\{(\d)\}/g, (_, i) => a[i]) : s) });
  const it = (id, level) => ({ id, code: id.split('-').slice(0, 2).join('-'), level, question: id, note: 'n' });
  const r = drawDone(10, 10, { for_engineer: [it('I-WALLS-F1-UNVERIFIED', 'confirm'), it('I-WALLS-F2-UNVERIFIED', 'confirm'), it('I-WALLS-F2-FAIL', 'fix'),
    it('I-POSITIONS-F1', 'confirm'), it('I-POSITIONS-F2', 'confirm')] });
  const list = win.MGProblems.problemsOf(run('R2', 'draw', r), null).filter((x) => x.kind === 'decision');
  assert.strictEqual(list.length, 3);
  assert.strictEqual(JSON.stringify(list.map((x) => x.group)), JSON.stringify(['fix', 'decide', 'decide']));
});

test('re-review N1 + m1: line texts name the marker layer; fix-level walls and envelope lines have their own wording', () => {
  const fs = require('fs'), path = require('path'), vm = require('vm');
  const win = { MGStages: S, MGViewer: { itemsOf: () => [] } };
  vm.runInNewContext(fs.readFileSync(path.join(__dirname, '..', 'renderer', 'problems.js'), 'utf8'), { window: win, tr: (s, a) => (a ? s.replace(/\{(\d)\}/g, (_, i) => a[i]) : s) });
  const it = (id, level) => ({ id, code: id.split('-').slice(0, 2).join('-'), level, question: id, note: 'n' });
  const r = drawDone(10, 10, { for_engineer: [it('I-WALLS-F1-UNVERIFIED', 'confirm'), it('I-WALLS-F2-FAIL', 'fix'),
    it('I-ENVELOPE-VERIFY-F1-UNVERIFIED', 'confirm'), it('I-ENVELOPE-VERIFY-F2-FAIL', 'fix'), it('I-POSITIONS-F1', 'confirm')] });
  const titles = win.MGProblems.problemsOf(run('R2', 'draw', r), null).filter((x) => x.kind === 'decision').map((x) => x.title);
  assert.strictEqual(titles.length, 5);
  assert.ok(titles.includes(S.CHECK.walls_against_policy) && titles.includes(S.CHECK.envelope_outside), titles.join(' | '));
  assert.notStrictEqual(S.CHECK.walls_against_policy, S.CHECK.walls_to_authorise);
  assert.match(S.CHECK.walls_to_authorise, /MG-CHECK-WALL/);
  assert.match(S.CHECK.open_positions, /MG-CHECK-OPEN/);
  assert.match(S.CHECK.envelope_unproved, /MG-CHECK-ENVELOPE/);
  assert.match(S.CHECK.walls_against_policy, /MG-CHECK[^-]/);
});

test('task Z: units settled by a general rule are confirm items under the engineering decision, and the draw needs no exclusion', () => {
  const where = (n, f) => Array.from({ length: n }, (_, k) => ({ floor: f, xy: [k, 0], id: 'H' + k, name: 'BHU O2 MA4 VAC', detail: 'd' }));
  const c = { status: 'checked', check: { ready: true, counts: { units: 1000, units_in_groups: 1000, groups: 40, groups_usable: 40, floors_with_riser: 4, source_found: true },
    items: [{ code: 'zone_assumed', level: 'confirm', n: 40, floors: { F1: 40 }, where: where(40, 'F1') },
      { code: 'layer_assumed', level: 'confirm', n: 60, floors: { F1: 60 }, where: where(60, 'F1') }] } };
  const s = S.summary(run('R1', 'check', c), {});
  assert.deepStrictEqual(s.attention.map((a) => [a.code, a.level, a.count]), [['zone_assumed', 'warn', 40], ['layer_assumed', 'warn', 60]]);
  assert.match(S.CHECK.zone_assumed, /MG-CHECK-ASSUMED/);
  assert.match(S.CHECK.layer_assumed, /MG-CHECK-ASSUMED/);
  assert.strictEqual(s.next.primary.action, 'draw');
  assert.ok(!JSON.stringify(s.next).includes('استبعاد'), JSON.stringify(s.next));
  assert.strictEqual(S.headline(run('R1', 'check', c)).level, 'ok');
});

test('task Z: the draw lists the I-ASSUMED items of each rule as one line to decide', () => {
  const fs = require('fs'), path = require('path'), vm = require('vm');
  const win = { MGStages: S, MGViewer: { itemsOf: () => [] } };
  vm.runInNewContext(fs.readFileSync(path.join(__dirname, '..', 'renderer', 'problems.js'), 'utf8'), { window: win, tr: (s, a) => (a ? s.replace(/\{(\d)\}/g, (_, i) => a[i]) : s) });
  const it = (id) => ({ id, code: 'I-ASSUMED', level: 'confirm', question: id, note: 'n' });
  const r = drawDone(1000, 1000, { for_engineer: [it('I-ASSUMED-ZONE-F1'), it('I-ASSUMED-ZONE-F2'), it('I-ASSUMED-LAYER-F1')] });
  const list = win.MGProblems.problemsOf(run('R2', 'draw', r), null).filter((x) => x.kind === 'decision');
  assert.strictEqual(list.length, 2);
  assert.ok(list.every((x) => x.group === 'decide'));
  assert.ok(list[0].title.startsWith(S.CHECK.zone_assumed) && list[1].title.startsWith(S.CHECK.layer_assumed), list.map((x) => x.title).join(' | '));
});

test('task Z: every check finding of every kind is one group with its count and one decision', () => {
  const c = { status: 'checked', check: { ready: false, counts: { units: 50, units_in_groups: 20 }, items: [
    { code: 'no_zone', level: 'fix', n: 30, where: [], group: { count: 30, proposal: null, choices: ['look'] } },
    { code: 'zone_assumed', level: 'confirm', n: 12, where: [], group: { count: 12, proposal: 'assumed', choices: ['accept_all', 'exclude_all', 'look'] } },
    { code: 'extra_plant_group', level: 'confirm', n: 1, where: [] }] } };       // an older runner: no group in the result
  const s = S.summary(run('R1', 'check', c), {});
  assert.deepStrictEqual(s.attention.map((a) => [a.code, a.group.count, a.group.choices.join('/')]),
    [['no_zone', 30, 'look'], ['zone_assumed', 12, 'accept_all/exclude_all/look'], ['extra_plant_group', 1, 'accept_all/look']]);
  for (const ch of ['accept_all', 'exclude_all', 'look']) assert.ok(S.CHOICE[ch]);
  assert.ok(S.DECIDED.accepted && S.DECIDED.excluded);
});

test('review I-3 + I-1 + I-4: excluded, duplicate and not-read groups have texts, decisions and their draw lines', () => {
  for (const c of ['zone_excluded', 'layer_excluded', 'duplicate_symbols', 'service_blocks_not_read']) assert.match(S.CHECK[c], /MG-CHECK-ASSUMED/, c);
  assert.ok(S.CHOICE.restore && S.DECIDED.restored && S.DECIDED.acknowledged);
  const c = { status: 'checked', check: { ready: true, counts: { units: 96, units_in_groups: 96 },
    items: [{ code: 'layer_excluded', level: 'confirm', n: 4, where: [], group: { count: 4, proposal: 'excluded', rule: 'non_gas_layer', choices: ['restore', 'look'], declined: true } }] } };
  const s = S.summary(run('R1', 'check', c), {});
  assert.deepStrictEqual(s.attention.map((a) => [a.code, a.level, a.group.choices.join('/')]), [['layer_excluded', 'warn', 'restore/look']]);
  assert.strictEqual(s.next.primary.action, 'draw');
  const fs = require('fs'), path = require('path'), vm = require('vm');
  const win = { MGStages: S, MGViewer: { itemsOf: () => [] } };
  vm.runInNewContext(fs.readFileSync(path.join(__dirname, '..', 'renderer', 'problems.js'), 'utf8'), { window: win, tr: (x, a) => (a ? x.replace(/\{(\d)\}/g, (_, i) => a[i]) : x) });
  const it = (id) => ({ id, code: 'I-ASSUMED', level: 'confirm', question: id, note: 'n' });
  const r = drawDone(96, 96, { for_engineer: [it('I-ASSUMED-XLAYER-F1'), it('I-ASSUMED-DUP-F1'), it('I-ASSUMED-TAG-F1'), it('I-ASSUMED-ZONE-F1')] });
  const titles = win.MGProblems.problemsOf(run('R2', 'draw', r), null).filter((x) => x.kind === 'decision').map((x) => x.title);
  assert.strictEqual(JSON.stringify(titles), JSON.stringify([S.CHECK.layer_excluded, S.CHECK.duplicate_symbols, S.CHECK.service_blocks_not_read, S.CHECK.zone_assumed]));
});

test('review r2: proposal groups have texts and draw lines', () => {
  assert.match(S.CHECK.zone_proposed, /PROPOSED/);
  assert.match(S.CHECK.duplicate_proposed, /PROPOSED/);
  const fs = require('fs'), path = require('path'), vm = require('vm');
  const win = { MGStages: S, MGViewer: { itemsOf: () => [] } };
  vm.runInNewContext(fs.readFileSync(path.join(__dirname, '..', 'renderer', 'problems.js'), 'utf8'), { window: win, tr: (x, a) => (a ? x.replace(/\{(\d)\}/g, (_, i) => a[i]) : x) });
  const it = (id) => ({ id, code: 'I-ASSUMED', level: 'confirm', question: id, note: 'n' });
  const r = drawDone(10, 10, { for_engineer: [it('I-ASSUMED-PZONE-F1'), it('I-ASSUMED-PDUP-F1')] });
  const titles = win.MGProblems.problemsOf(run('R2', 'draw', r), null).filter((x) => x.kind === 'decision').map((x) => x.title);
  assert.strictEqual(JSON.stringify(titles), JSON.stringify([S.CHECK.zone_proposed, S.CHECK.duplicate_proposed]));
});
