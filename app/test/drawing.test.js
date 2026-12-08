// The project keeps its own copy of the drawing. When the engineer corrects his file and checks or draws again, the
// run must read the corrected file; runs already made must keep pointing at the copy they were made from.
'use strict';
const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const os = require('os');
const path = require('path');
const { currentDrawing } = require('../lib/drawing');

function setup() {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'mg-'));
  const original = path.join(dir, 'hospital.dxf');
  fs.writeFileSync(original, 'v1');
  const input = path.join(dir, 'input'); fs.mkdirSync(input);
  const copy = path.join(input, 'hospital.dxf'); fs.copyFileSync(original, copy);
  return { dir, input, original, project: { drawing: copy, original } };
}

test('unchanged original: the existing copy is used', () => {
  const s = setup();
  const r = currentDrawing(s.project, s.input, 'R1');
  assert.deepStrictEqual(r, { drawing: s.project.drawing, refreshed: false });
});

test('changed original: a new copy is made and the old copy is left as it was', () => {
  const s = setup();
  fs.writeFileSync(s.original, 'v2 corrected');
  const r = currentDrawing(s.project, s.input, 'R2');
  assert.strictEqual(r.refreshed, true);
  assert.notStrictEqual(r.drawing, s.project.drawing);
  assert.strictEqual(fs.readFileSync(r.drawing, 'utf8'), 'v2 corrected');
  assert.strictEqual(fs.readFileSync(s.project.drawing, 'utf8'), 'v1');
  assert.strictEqual(path.dirname(path.dirname(r.drawing)), s.input);
  assert.strictEqual(path.basename(r.drawing), 'hospital.dxf');
});

test('original moved or deleted: the existing copy is used and nothing fails', () => {
  const s = setup();
  fs.unlinkSync(s.original);
  assert.deepStrictEqual(currentDrawing(s.project, s.input, 'R3'), { drawing: s.project.drawing, refreshed: false });
});

test('same content saved again (new date only): no new copy', () => {
  const s = setup();
  fs.writeFileSync(s.original, 'v1');
  assert.strictEqual(currentDrawing(s.project, s.input, 'R4').refreshed, false);
});
