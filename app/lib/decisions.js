// Task Z (engine 4.1): the engineer's ONE decision on a group of check findings that share a cause.
//   accept_all   the app goes on with what it proposed for every element of the group (a 4.1 rule stays on)
//   exclude_all  the elements of the group are left out: the 4.1 rule behind it is declined for this project, so the
//                next check and draw leave them out of the run and list them once, restorable (read_equipment(assumptions_off))
//   accept_all   on a PROPOSAL group (walls not read near its elements, review r2): the engineer accepts the proposal of
//                that rule for this project (proposals_accepted); the next check and draw read them, the reason recorded
//   restore      undo "exclude all": the rule is on again, the next check and draw read the elements (review I-3)
//   look         nothing changes; the elements are shown on the drawing
// Excluded elements are left out of the runs and listed (one group, its count); they are never turned into items to fix.
// Kept in project.json: assumptions_off (rules declined), proposals_accepted (rules whose proposals he accepted) and
// check_accepted (codes acknowledged). Pure functions (tested).
'use strict';
const RULE_OF = { zone_assumed: 'nearest_zone', layer_assumed: 'non_gas_layer', zone_excluded: 'nearest_zone', layer_excluded: 'non_gas_layer' };
const CHOICES = ['accept_all', 'exclude_all', 'restore', 'look'];
const PROPOSAL_RULE = { zone_proposed: 'nearest_zone', duplicate_proposed: 'duplicate_symbol' };

function decide(project, code, choice) {
  if (!CHOICES.includes(choice)) throw new Error('unknown choice ' + choice);
  const p = Object.assign({}, project);
  const off = new Set(p.assumptions_off || []);
  const acc = new Set(p.check_accepted || []);
  const props = new Set(p.proposals_accepted || []);
  const rule = RULE_OF[code] || null;
  const prule = PROPOSAL_RULE[code] || null;
  if (choice === 'exclude_all') {
    if (!rule) throw new Error('nothing to exclude for ' + code + ': only a group the app settled by a rule can be excluded');
    off.add(rule); acc.delete(code);
  } else if (choice === 'restore') {
    if (!rule && !prule) throw new Error('nothing to restore for ' + code);
    if (rule) off.delete(rule);
    if (prule) props.delete(prule);                                    // a proposal taken back: left out again
  } else if (choice === 'accept_all') {
    if (rule) off.delete(rule);
    if (prule) props.add(prule);
    acc.add(code);
  }
  p.assumptions_off = [...off].sort();
  p.check_accepted = [...acc].sort();
  p.proposals_accepted = [...props].sort();
  return p;
}

// The current state of a group: 'accepted' | 'excluded' | 'restored' | null (not decided yet).
function stateOf(project, code) {
  const rule = RULE_OF[code];
  if (PROPOSAL_RULE[code]) return (project.proposals_accepted || []).includes(PROPOSAL_RULE[code]) ? 'accepted' : null;
  if (rule && (project.assumptions_off || []).includes(rule)) return 'excluded';
  if (rule && /_excluded$/.test(code)) return 'restored';           // excluded at the check, restored since
  if ((project.check_accepted || []).includes(code)) return 'accepted';
  return null;
}

// What a job of this kind needs from the decisions: the rules declined, for the check and the draw.
function specExtras(project, kind) {
  return kind === 'check' || kind === 'draw'
    ? { assumptions_off: [...(project.assumptions_off || [])].sort(), proposals_accepted: [...(project.proposals_accepted || [])].sort() } : {};
}

module.exports = { decide, stateOf, specExtras, RULE_OF, PROPOSAL_RULE };
