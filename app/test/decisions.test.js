'use strict';
const test = require('node:test');
const assert = require('node:assert');
const D = require('../lib/decisions');

test('exclude all declines the rule behind the group; accept all takes it back', () => {
  let p = { id: 'P1' };
  p = D.decide(p, 'zone_assumed', 'exclude_all');
  assert.deepStrictEqual(p.assumptions_off, ['nearest_zone']);
  assert.strictEqual(D.stateOf(p, 'zone_assumed'), 'excluded');
  assert.deepStrictEqual(D.specExtras(p, 'draw'), { assumptions_off: ['nearest_zone'], proposals_accepted: [] });
  assert.deepStrictEqual(D.specExtras(p, 'check'), { assumptions_off: ['nearest_zone'], proposals_accepted: [] });
  assert.deepStrictEqual(D.specExtras(p, 'recalc'), {});
  p = D.decide(p, 'zone_assumed', 'accept_all');
  assert.deepStrictEqual(p.assumptions_off, []);
  assert.strictEqual(D.stateOf(p, 'zone_assumed'), 'accepted');
});

test('accepting a group the app filled in by default is recorded; it cannot be excluded; look changes nothing', () => {
  let p = D.decide({}, 'assumed_gases', 'accept_all');
  assert.strictEqual(D.stateOf(p, 'assumed_gases'), 'accepted');
  assert.throws(() => D.decide(p, 'no_zone', 'exclude_all'));
  assert.deepStrictEqual(D.decide(p, 'no_zone', 'look'), Object.assign({}, p));
  assert.strictEqual(D.stateOf({}, 'layer_assumed'), null);
});

test('review I-3: an excluded group can be restored at any time from its own line', () => {
  let p = D.decide({}, 'layer_assumed', 'exclude_all');
  assert.strictEqual(D.stateOf(p, 'layer_excluded'), 'excluded');      // the next check shows the excluded group
  p = D.decide(p, 'layer_excluded', 'restore');
  assert.deepStrictEqual(p.assumptions_off, []);
  assert.strictEqual(D.stateOf(p, 'layer_excluded'), 'restored');
  assert.deepStrictEqual(D.specExtras(p, 'draw'), { assumptions_off: [], proposals_accepted: [] });
  assert.throws(() => D.decide(p, 'duplicate_symbols', 'restore'));
});

test('review r2: accepting a proposal group reads its elements in the next runs; it can be taken back', () => {
  let p = D.decide({}, 'zone_proposed', 'accept_all');
  assert.deepStrictEqual(p.proposals_accepted, ['nearest_zone']);
  assert.strictEqual(D.stateOf(p, 'zone_proposed'), 'accepted');
  assert.deepStrictEqual(D.specExtras(p, 'draw'), { assumptions_off: [], proposals_accepted: ['nearest_zone'] });
  p = D.decide(p, 'zone_proposed', 'restore');
  assert.deepStrictEqual(p.proposals_accepted, []);
  assert.strictEqual(D.stateOf(p, 'zone_proposed'), null);
  p = D.decide(p, 'duplicate_proposed', 'accept_all');
  assert.deepStrictEqual(p.proposals_accepted, ['duplicate_symbol']);
});
