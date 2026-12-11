'use strict';
// Engine 5.1 stage cache in the app: the run panel says what was reused and what recomputed; a button clears the cache
// of the project ("recalculate everything") through a named bridge call.
const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const path = require('path');
const S = require('../renderer/stages.js');

test('the run summary says which stages were reused and which recomputed', () => {
  const t = S.cacheText({ on: true, reused: ['reading', 'recognition', 'routing:F2', 'routing:F3', 'tail'], recomputed: ['routing:F1', 'picture'] });
  assert.match(t, /أُعيد استعماله/); assert.match(t, /F2/); assert.match(t, /F3/); assert.match(t, /F1/);
  assert.match(t, /القراءة/);
  assert.strictEqual(S.cacheText(null), '');
  assert.strictEqual(S.cacheText({ on: false, reused: [], recomputed: [] }), '');
  const run = { id: 'R1', meta: { kind: 'draw' }, result: { status: 'done', legend: { status: 'INCOMPLETE', headline: 'x', items: [] },
    stage_cache: { on: true, reused: ['reading'], recomputed: ['routing:F1'] } } };
  const s = S.summary(run, {});
  assert.match(s.cache || '', /القراءة/);
});

test('"recalculate everything" clears the project\'s stage cache through a named call', () => {
  const preload = fs.readFileSync(path.join(__dirname, '..', 'preload.js'), 'utf8');
  assert.match(preload, /clearStageCache:\s*call\('cache:clearStages'\)/);
  const main = fs.readFileSync(path.join(__dirname, '..', 'main.js'), 'utf8');
  assert.match(main, /ipcMain\.handle\('cache:clearStages'[\s\S]{0,400}'stages'/);
  const proj = fs.readFileSync(path.join(__dirname, '..', 'renderer', 'project.js'), 'utf8');
  assert.match(proj, /clearStageCache\(/);
});
