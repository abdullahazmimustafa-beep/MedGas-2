'use strict';
// Task Z addendum (owner): MedGas 2 has no drawing preparation. The new-project screen has no preparation-rules card, no
// checkbox and no link to the rules; nothing about the rules gates a project or a run. It says only that the drawing is
// uploaded as received and the app reads it and asks. The rules stay reachable from the start screen, as optional.
const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const src = (f) => fs.readFileSync(path.join(__dirname, '..', 'renderer', f), 'utf8');

test('the new-project screen has no preparation card, no checkbox about the rules and no link to them', () => {
  const s = src('newproject.js');
  assert.ok(!/type: 'checkbox', id: 'ack'/.test(s), 'the rules checkbox is still there');
  assert.ok(!/R\.checklist|R\.rules|قواعد تجهيز الرسمة|اقرأ القواعد|go\('rules'\)/.test(s), 'a rules card or link is still there');
  assert.ok(!/ack\.checked|أكّد قراءة القواعد/.test(s), 'starting still depends on the rules');
  assert.match(s, /ارفع الرسمة كما وصلتك؛ التطبيق يقرأها ويسألك\./);
  // the only conditions of the start button: a drawing, a unit and an installed engine
  assert.match(s, /startBtn\.disabled = !\(ok\[1\] && ok\[2\]\) \|\| !list\.length;/);
});

test('the rules stay reachable from the start screen only, as optional, in both languages', () => {
  const app = src('app.js');
  assert.match(app, /go\('rules'\) }, tr\('للرسومات التي تعلّمها بنفسك \(اختياري\)'\)/);
  const root = { localStorage: { getItem: () => 'en', setItem() {} } };
  vm.runInNewContext(src('i18n.js'), { window: root, globalThis: root });
  assert.strictEqual(root.tr('للرسومات التي تعلّمها بنفسك (اختياري)'), 'For drawings you mark yourself (optional)');
  assert.strictEqual(root.tr('ارفع الرسمة كما وصلتك؛ التطبيق يقرأها ويسألك.'), 'Upload the drawing as you received it; the app reads it and asks you.');
  for (const f of ['rules-ar.js', 'rules-en.js']) assert.ok(fs.existsSync(path.join(__dirname, '..', 'renderer', f)));
  assert.match(fs.readFileSync(path.join(__dirname, '..', 'renderer', 'index.html'), 'utf8'), /rules-ar\.js/);
});
