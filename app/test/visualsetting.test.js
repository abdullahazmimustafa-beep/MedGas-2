// The visual reading of floors is a setting of the application, off by default: a legend draw tells the engine so.
'use strict';
const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const path = require('path');
const { spawnSync } = require('child_process');
const root = path.join(__dirname, '..');
const main = fs.readFileSync(path.join(root, 'main.js'), 'utf8');

test('the setting is off unless stored as true, and only a boolean is saved', () => {
  assert.match(main, /visualReading: s\.visualReading === true/);
  assert.match(main, /typeof patch\.visualReading === 'boolean'\) clean\.visualReading = patch\.visualReading/);
});
test('a legend draw writes the setting into its spec', () => {
  assert.match(main, /if \(legend\) \{[^}]*spec\.visual_reading = s\.visualReading === true/);
});
test('the runner passes the setting to the engine project of a legend run only', () => {
  const py = process.env.MEDGAS_PYTHON || 'python3';
  const code = [
    'import sys, types, json', `sys.path.insert(0, ${JSON.stringify(path.join(root, 'runner'))})`,
    'seen = {}', 'api = types.ModuleType("medgas_architect.api")',
    'def run_job(drawing, out, *, unit, hospital_beds=None, agent="none", project=None, cache_dir=None, answers_file=None, mode="auto", learning_store=None):',
    '    seen[mode] = project; return {}',
    'api.run_job = run_job', 'sys.modules["medgas_architect"] = types.ModuleType("medgas_architect"); sys.modules["medgas_architect.api"] = api',
    'import job',
    'job._draw({"drawing": "d", "unit": "m", "mode": "legend", "learning_store": "s", "visual_reading": False}, "/tmp/x-vr")',
    'a = seen["legend"]',
    'job._draw({"drawing": "d", "unit": "m", "mode": "legend", "learning_store": "s", "visual_reading": True}, "/tmp/x-vr")',
    'b = seen["legend"]',
    'job._draw({"drawing": "d", "unit": "m", "visual_reading": True}, "/tmp/x-vr")',
    'print(json.dumps([a, b, seen.get("auto")]))'].join('\n');
  const r = spawnSync(py, ['-B', '-c', code], { encoding: 'utf8' });
  assert.strictEqual(r.status, 0, r.stderr);
  const [off, on, marked] = JSON.parse(r.stdout.trim().split('\n').pop());
  assert.strictEqual(off.visual_reading, false);
  assert.strictEqual(on.visual_reading, true);
  assert.ok(!marked || !('visual_reading' in marked));
});
