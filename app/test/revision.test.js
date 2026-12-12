'use strict';
// The release IPC handlers run against temporary projects. Only Electron, the job process and bundle discovery are fakes.
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const os = require('node:os');
const vm = require('node:vm');
const { createRequire } = require('node:module');
const { EventEmitter } = require('node:events');

const write = (file, object) => fs.writeFileSync(file, JSON.stringify(object));
const read = (file) => JSON.parse(fs.readFileSync(file, 'utf8'));
function scenario(t) {
  const base = fs.mkdtempSync(path.join(os.tmpdir(), 'medgas-revision-'));
  t.after(() => fs.rmSync(base, { recursive: true, force: true }));
  const entry = path.resolve(__dirname, '../main.js');
  const load = createRequire(entry);
  const handlers = {}, processes = [];
  const electron = { app: { commandLine: { appendSwitch() {} }, whenReady: () => ({ then() {} }), on() {}, getAppPath: () => path.dirname(entry) },
    ipcMain: { handle: (name, fn) => { handlers[name] = fn; } } };
  function spawn() {
    const child = Object.assign(new EventEmitter(), { stdout: new EventEmitter(), stderr: new EventEmitter() });
    processes.push(child);
    return child;
  }
  const drawing = path.join(base, 'input.dxf');
  fs.writeFileSync(drawing, 'Revision A');
  const arch = path.join(base, 'medgas_architect');
  fs.mkdirSync(arch);
  fs.writeFileSync(path.join(arch, 'legend_mode.py'), '');
  const bundle = { name: 'medgas-architect', version: '5.2.1', dir: base };
  const ctx = { __dirname: path.dirname(entry), Date: class extends Date { constructor() { super('2026-03-03T01:02:03Z'); } },
    bundles: [bundle, { ...bundle, version: '5.2' }, { name: 'medgas-takeoff', version: '0.2', dir: base }],
    process: { env: { MEDGAS_DATA_DIR: base, MEDGAS_PYTHON: 'fake' }, platform: 'darwin' }, setInterval() {}, clearInterval() {},
    require: (name) => name === 'electron' ? electron : name === 'child_process' ? { spawn }
      : name === 'fs' ? { ...fs, createWriteStream: () => ({ write() {}, end() {} }) } : load(name) };
  vm.runInNewContext(fs.readFileSync(entry, 'utf8') + '\nlistBundles = async () => bundles; handlers();', ctx);
  const call = (name, ...args) => handlers[name](null, ...args);
  const create = (beds) => call('projects:create', { drawing, bundle, mode: 'legend', name: 'Synthetic', unit: 'mm', beds });
  const run = (id, rid) => path.join(base, 'projects', id, 'runs', rid);
  const draw = (id, version = bundle.version) => call('job:start', { projectId: id, kind: 'draw', bundleName: bundle.name, bundleVersion: version });
  const finish = (status = 'stopped') => {
    const c = processes.at(-1);
    c.stdout.emit('data', 'MEDGAS-RESULT ' + JSON.stringify({ status }) + '\n');
    c.emit('close', 0);
  };
  async function question() {
    const id = (await create(120)).project.id;
    const rid = (await draw(id)).runId;
    write(path.join(run(id, rid), 'out/questions.json'), { stage: 'legend', one_round: { asked: 1 }, cards: [
      { id: 'q1', stage: 'legend', kind: 'drawn_pipes', writes: 'drawn_pipes', subjects: [{ key: 'drawing' }], answers: [{ value: 'route_anew' }, { value: 'stop' }] }] });
    finish();
    return [id, rid];
  }
  return { base, drawing, create, call, run, draw, finish, question, processes };
}

test('two creates in the same second preserve both snapshots and isolate project state', async (t) => {
  const s = scenario(t);
  const a = (await s.create(null)).project;
  fs.writeFileSync(s.drawing, 'Revision B');
  const b = (await s.create('120')).project;
  assert.notEqual(a.id, b.id);
  assert.equal(fs.readFileSync(a.drawing, 'utf8'), 'Revision A');
  assert.equal(fs.readFileSync(b.drawing, 'utf8'), 'Revision B');
  assert.equal(a.beds, null);
  assert.equal(b.beds, 120);
});

test('project and takeoff reject supplied invalid bed counts before creating files or launching jobs', async (t) => {
  const s = scenario(t);
  for (const n of [0, -5, '3.7', '123abc', '0x10', 1e30, Infinity, true, [], {}, '   ']) {
    assert.equal((await s.create(n)).error, 'beds');
    assert.equal((await s.call('job:start', {kind: 'takeoff', drawingPath: s.drawing, unit: 'mm', beds:n})).error, 'beds');
  }
  assert.equal(s.processes.length, 0);
  assert.equal((await s.create('٢٤٠')).project.beds, 240);
});

test('takeoff bed count persists across a rerun and a revised drawing requires a new takeoff', async (t) => {
  const s = scenario(t);
  const first = await s.call('job:start', {kind:'takeoff', drawingPath:s.drawing, unit:'mm', beds:240});
  assert.equal(read(path.join(s.base, 'takeoff', first.runId, 'spec.json')).beds, 240);
  s.finish();
  const second = await s.call('takeoff:rerun', first.runId, { unit: 'cm' });
  assert.equal(read(path.join(s.base, 'takeoff', second.runId, 'spec.json')).beds, 240);
  s.finish();
  fs.writeFileSync(s.drawing,'Revision B');
  assert.equal((await s.call('takeoff:rerun', first.runId)).error, 'stale-takeoff');
});

test('busy continuation cannot suppress the next round', async (t) => {
  const s = scenario(t), [id, rid] = await s.question();
  await s.draw(id);
  assert.equal((await s.call('questions:continue',id,rid)).error, 'busy');
  s.finish();
  const next = await s.draw(id);
  const copied = read(path.join(s.run(id, next.runId), 'spec.json')).answers;
  assert.ok(!copied || !read(copied).legend?._round_done);
});

test('a continuation marks only its own input and engine. Revised input rejects stale answers and continuation', async (t) => {
  const s = scenario(t), [id, rid] = await s.question();
  const save = () => s.call('answers:save',id,rid,'q1',{action:'set',values:{drawing:'route_anew'}});
  assert.ok((await save()).ok);
  const r = await s.call('questions:continue',id,rid);
  const a = read(path.join(s.run(id,r.runId),'answers.json'));
  assert.equal(a.legend._round_done, true);
  assert.deepEqual(a.legend._round_cards, ['q1']);
  assert.equal(a.legend.drawn_pipes.drawing, 'route_anew');
  s.finish('done');
  const changed = await s.draw(id,'5.2');
  const other = read(path.join(s.run(id,changed.runId),'spec.json')).answers;
  assert.ok(!other || !read(other).legend);
  s.finish();
  fs.writeFileSync(s.drawing,'Revision B');
  assert.equal((await save()).error, 'stale-questions');
  assert.equal((await s.call('questions:continue',id,rid)).error,'stale-questions');
  const next = await s.draw(id);
  const spec = read(path.join(s.run(id, next.runId), 'spec.json'));
  assert.equal(fs.readFileSync(spec.drawing, 'utf8'),'Revision B');
  assert.ok(!spec.answers || !read(spec.answers).legend);
  assert.equal(fs.readFileSync(read(path.join(s.run(id, rid), 'spec.json')).drawing,'utf8'),'Revision A');
});

test('simultaneous starts admit one worker and a failed handoff leaves the next round open', async (t) => {
  const s = scenario(t), [id, rid] = await s.question();
  const rs = await Promise.all([s.call('questions:continue',id,rid), s.call('questions:continue',id,rid)]);
  assert.equal(rs.filter(r=>r.ok).length,1);
  assert.equal(rs.filter(r=>r.error==='busy').length,1);
  s.finish('error');
  const next=await s.draw(id);
  assert.equal(read(path.join(s.run(id,next.runId),'spec.json')).answers, null);
});
test('an unscoped historical marker alone cannot suppress the next question page', async (t) => {
  const s = scenario(t), [id] = await s.question();
  write(path.join(s.base,'projects',id,'answers.json'),{format:'medgas-answers/1.0',legend:{_round_done:true,_round_cards:['old']}});
  const next = await s.draw(id);
  const copied = read(path.join(s.run(id,next.runId),'spec.json')).answers;
  assert.ok(!copied || !read(copied).legend?._round_done);
});
test('takeoff checks the drawing before saving an answer or changing layer memory',async(t)=>{
  const s=scenario(t);
  const r=await s.call('job:start',{kind:'takeoff',drawingPath:s.drawing,unit:'mm'});
  s.finish('questions');
  write(path.join(s.base,'takeoff',r.runId,'out/questions.json'),{questions:[
    {id:'q1',kind:'layer_gas',targets:['O2'],layer:{confidence:'strong'},options:[{gas:'O2'}]}]});
  fs.writeFileSync(s.drawing,'Revision B');
  const save=await s.call('takeoff:answer',r.runId,[{qid:'q1',value:'not_gas'}]);
  assert.equal(save.error,'stale-takeoff');
  assert.equal(fs.existsSync(path.join(s.base,'takeoff','layer-answers.json')),false);
});
