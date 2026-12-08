'use strict';
// The PDF of a step's problems: a picture for each problem with a place, words for the others, never both.
const test = require('node:test');
const assert = require('node:assert');
const { buildHtml } = require('../lib/problemsPdf');

const words = { effect: 'Effect', action: 'Review', floor: 'Floor', id: 'ID', centre: 'Centre', command: 'Cmd', unverified: 'UNVERIFIED', noPlace: 'NO PLACE', page: 'p', made: 'made', floorMap: 'where', count: '3 problems' };
const doc = { lang: 'en', title: 'Before the manual edit', project: 'Hospital <7>', run: 'Draw', unit: 'cm', words,
  items: [{ kind: 'not_routed', id: '1A', floor: 'F1', title: 'Outlet not connected', label: 'Unconnected', effect: 'no pipe', action: 'connect it' },
    { kind: 'rule', textOnly: true, title: 'Rule failed: ENG-001', detail: 'pipes <inside>', effect: 'breaks a rule', action: 'review' },
    { kind: 'no_zone', id: '9Z', floor: 'F2', title: 'Unit outside', label: 'Outside', effect: 'left out', action: 'fix' }] };
const pv = [{ ok: true, verified: true, svg: '<svg viewBox="0 -10 10 10"><g transform="scale(1,-1)"><path class="arch" d="M0 0L1 1"/></g></svg>',
  floor_map: '<svg viewBox="0 0 1 1"><rect class="here"/></svg>', target: { bbox: [1, 1, 2, 2] }, floor: { id: 'F1', name: 'Ground' }, cad: { centre: [1.5, 1.5], command: 'ZOOM C 1.5,1.5 10' } },
  null, { ok: false, reason: 'no_location' }];

test('a problem with a picture shows the picture and its marker, not the no-place words', () => {
  const html = buildHtml(doc, pv);
  const first = html.split('<section')[1];
  assert.match(first, /<svg/);
  assert.match(first, /class="mark/);
  assert.doesNotMatch(first, /NO PLACE/);
});
test('a problem without a place is written out, with no picture', () => {
  const html = buildHtml(doc, pv);
  const second = html.split('<section')[2];
  assert.doesNotMatch(second, /<svg/);
  assert.match(second, /pipes &lt;inside&gt;/);
  const third = html.split('<section')[3];
  assert.doesNotMatch(third, /<svg/);
  assert.match(third, /NO PLACE/);
});
test('text from the drawing and the project is escaped and the page direction follows the language', () => {
  const html = buildHtml(doc, pv);
  assert.match(html, /Hospital &lt;7&gt;/);
  assert.match(html, /<html lang="en" dir="ltr">/);
  assert.match(buildHtml(Object.assign({}, doc, { lang: 'ar' }), pv), /dir="rtl"/);
});
test('an unverified picture says so on its page', () => {
  const html = buildHtml(doc, [Object.assign({}, pv[0], { verified: false }), null, null]);
  assert.match(html.split('<section')[1], /UNVERIFIED/);
});
