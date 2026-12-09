// Task Z (engine 4.1): the engineer's ONE decision on a group of check findings that share a cause.
//   accept_all   the app goes on with what it proposed for every element of the group (a 4.1 rule stays on)
//   exclude_all  the elements of the group are left out: the 4.1 rule behind it is declined for this project, so the
//                next check and draw list its elements as items to fix again (engine read_equipment(assumptions_off))
//   look         nothing changes; the elements are shown on the drawing
// Kept in project.json: assumptions_off (rules declined) and check_accepted (codes accepted). Pure functions (tested).
'use strict';
const RULE_OF = { zone_assumed: 'nearest_zone', layer_assumed: 'non_gas_layer' };
const CHOICES = ['accept_all', 'exclude_all', 'look'];

function decide(project, code, choice) {
  if (!CHOICES.includes(choice)) throw new Error('unknown choice ' + choice);
  const p = Object.assign({}, project);
  const off = new Set(p.assumptions_off || []);
  const acc = new Set(p.check_accepted || []);
  const rule = RULE_OF[code] || null;
  if (choice === 'exclude_all') {
    if (!rule) throw new Error('nothing to exclude for ' + code + ': only a group the app settled by a rule can be excluded');
    off.add(rule); acc.delete(code);
  } else if (choice === 'accept_all') {
    if (rule) off.delete(rule);
    acc.add(code);
  }
  p.assumptions_off = [...off].sort();
  p.check_accepted = [...acc].sort();
  return p;
}

// The current state of a group: 'accepted' | 'excluded' | null (not decided yet).
function stateOf(project, code) {
  const rule = RULE_OF[code];
  if (rule && (project.assumptions_off || []).includes(rule)) return 'excluded';
  if ((project.check_accepted || []).includes(code)) return 'accepted';
  return null;
}

// What a job of this kind needs from the decisions: the rules declined, for the check and the draw.
function specExtras(project, kind) {
  return kind === 'check' || kind === 'draw' ? { assumptions_off: [...(project.assumptions_off || [])].sort() } : {};
}

module.exports = { decide, stateOf, specExtras, RULE_OF };
