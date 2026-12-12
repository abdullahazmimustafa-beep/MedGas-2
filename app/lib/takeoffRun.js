// The calculation-only button after a run: the engineer's answers (checked against the run's own questions, written as
// the takeoff's answers file), the layer answers remembered per layer name for the next drawing, and what the result
// screen shows, read from takeoff.json only (the interface invents no number). Pure: main.js does the file work.
'use strict';

const { unitChoices, unitLabel } = require('./takeoff');
const FORMAT = 'medgas-takeoff-answers/1';             // medgas_takeoff/answers.py
const MEMORY_FORMAT = 'medgas-takeoff-layer-memory/1';
const UNKNOWN = 'unknown';

const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);
const emptyAnswers = () => ({ format: FORMAT, answers: {} });
const emptyMemory = () => ({ format: MEMORY_FORMAT, layers: {} });

// null when `value` is an answer the question takes, else the reason (the takeoff's own check, answers.check_value)
function checkValue(q, value, prev) {
  if (q.kind === 'layer_gas') {
    if (value === 'not_gas') return null;
    const gases = (q.options || []).filter((o) => o && typeof o === 'object').map((o) => o.gas);
    const tubes = (q.layer && q.layer.tube_mm) || [];
    if (value && typeof value === 'object' && gases.includes(value.gas) && (value.diameter_mm === null || value.diameter_mm === undefined || tubes.includes(value.diameter_mm))) return null;
    return 'not a gas of ' + gases.join('/') + ' with a tube diameter of ' + tubes.join('/') + ', nor "not_gas"';
  }
  if (q.kind === 'dead_end' && value && typeof value === 'object' && !Array.isArray(value)) {
    // places declared units without a symbol: {units: [place keys], unit_type, rest}; a place declared in an earlier
    // answer of this question stays valid after the re-run that no longer lists it
    const keys = new Set((q.places || []).flatMap((p) => ((p.marks && p.marks.candidates) || []).map((c) => c.key)).filter(Boolean));
    for (const k of (prev && prev.value && typeof prev.value === 'object' && prev.value.units) || []) keys.add(k);
    const types = (q.declare_units && q.declare_units.unit_types) || [];
    if (!Array.isArray(value.units) || !value.units.length || !value.units.every((k) => keys.has(k))) return 'the places are not places of this question';
    if (!types.includes(value.unit_type)) return 'the unit type is not one of ' + types.join('/');
    if (![null, 'ignore', 'remove'].includes(value.rest === undefined ? null : value.rest)) return 'rest must be ignore, remove or nothing';
    return null;
  }
  if (q.per_place && value && typeof value === 'object' && !Array.isArray(value)) {
    // {per_place: {target: option}}: an answer for some or all places; a place answered before stays valid after a re-run
    const per = value.per_place;
    const targets = new Set(q.targets || []);
    for (const k of Object.keys((prev && prev.value && typeof prev.value === 'object' && prev.value.per_place) || {})) targets.add(k);
    if (!per || typeof per !== 'object' || !Object.keys(per).length || Object.keys(value).length !== 1) return 'per_place must give an option for at least one place';
    if (!Object.keys(per).every((k) => targets.has(k))) return 'a place answered is not a place of this question';
    if (!Object.values(per).every((o) => (q.options || []).some((x) => same(x, o)))) return 'an option given for a place is not offered';
    return null;
  }
  if (value && typeof value === 'object') return 'not one of the offered options';
  if ((q.options || []).some((o) => same(o, value))) return null;
  return 'not one of the offered options';
}

// the value as the file keeps it: a layer answer always names its diameter (null = no diameter given)
function normal(q, value) {
  if (q.kind === 'layer_gas' && value && typeof value === 'object') return { gas: value.gas, diameter_mm: value.diameter_mm === undefined || value.diameter_mm === '' ? null : value.diameter_mm };
  return value;
}

// items [{qid, value}] answered on the run's questions -> {ok, doc} (the whole answers file) or {ok: false, error, qid}.
// An answer carries the question's targets, so the takeoff applies it to exactly what was asked.
function applyAnswers(doc, questions, items, sha256) {
  if (sha256 && doc && doc.sha256 && doc.sha256 !== sha256) return { ok: false, error: 'stale-takeoff' };
  const out = { format: FORMAT, answers: Object.assign({}, (doc && doc.format === FORMAT && doc.answers) || {}) };
  if (sha256 || (doc && doc.sha256)) out.sha256 = sha256 || doc.sha256;
  const byId = new Map((questions || []).map((q) => [q.id, q]));
  for (const it of items || []) {
    const q = byId.get(it && it.qid);
    if (!q) return { ok: false, error: 'question', qid: it && it.qid };
    const v = normal(q, it.value);
    const bad = checkValue(q, v, out.answers[q.id]);
    if (bad) return { ok: false, error: 'value', qid: q.id, detail: bad };
    const before = out.answers[q.id];
    const partial = before && before.value && ((q.kind === 'ambiguous_label' && before.value.per_place) ||
      (q.kind === 'dead_end' && Array.isArray(before.value.units) && !before.value.rest));
    // Later rounds can omit resolved targets. Keep their original opaque keys for exact-set validation.
    const targets = partial ? Array.from(new Set([...(before.targets || []), ...(q.targets || [])])) : (q.targets || []).slice();
    out.answers[q.id] = { value: v, targets };
  }
  const sorted = {};
  for (const k of Object.keys(out.answers).sort()) sorted[k] = out.answers[k];
  out.answers = sorted;
  return { ok: true, doc: out };
}

// what a layer question proposed and how strongly: an earlier answer on a name without a gas word is proposed again only
// for the same proposal
const proposalKey = (q) => { const p = (q.layer && q.layer.proposed) || null; return JSON.stringify([p ? p.gas : null, p ? p.diameter_mm : null, (q.layer && q.layer.confidence) || 'none']); };
// the earlier answer that may be PROPOSED for a layer question (never confirmed by itself), or undefined
function earlier(memory, q) {
  const name = (q.layer && q.layer.name) || (q.targets || [])[0];
  const m = memory && memory.layers && memory.layers[name];
  if (!m || m.value === undefined) return undefined;
  const nameGas = !!(q.layer && q.layer.confidence === 'strong');
  if (nameGas) return m.name_gas === false ? undefined : m.value;
  return m.value === 'not_gas' && m.proposal === proposalKey(q) ? m.value : undefined;
}

// the layer answers among items, kept per layer name (the next drawing proposes them as "your earlier answer")
function remember(memory, questions, items, when) {
  const m = { format: MEMORY_FORMAT, layers: Object.assign({}, (memory && memory.format === MEMORY_FORMAT && memory.layers) || {}) };
  const byId = new Map((questions || []).map((q) => [q.id, q]));
  for (const it of items || []) {
    const q = byId.get(it.qid);
    if (!q || q.kind !== 'layer_gas') continue;
    const nameGas = !!(q.layer && q.layer.confidence === 'strong');      // the layer NAME carries a gas word
    const v = normal(q, it.value);
    // a name with no gas word (walls, centre lines ...) is never remembered as a gas: on another drawing it is another thing
    if (!nameGas && v !== 'not_gas') continue;
    for (const name of q.targets || []) m.layers[name] = { value: v, saved: when || null, name_gas: nameGas, proposal: proposalKey(q) };
  }
  return m;
}

const num = (x) => (typeof x === 'number' && Number.isFinite(x) ? x : UNKNOWN);

// what the result screen shows: the status line and one row per gas, as the workbook's Summary sheet has them
function resultView(tk, questions) {
  const calc = (tk && tk.calc) || null;
  if (!calc) return { ok: false, status: (tk && tk.status) || UNKNOWN, reason: (tk && tk.reason) || null, unitChoices: unitChoices(tk && tk.units_that_pass) };
  const qs = (questions && questions.questions) || [];
  const more = (questions && questions.items_to_check_questions) || [];
  const gases = Object.entries(calc.gases || {}).map(([gas, g]) => {
    const idx = g.index_path || null;
    const pressure = !!g.pressure;
    // a building total that is partly unknown (groups without an approved formula): the known sum is a lower bound,
    // shown as "at least" with the count of those groups, never as the total (calc.building_flows)
    const b = ((calc.building_flows || {})[gas]) || null;
    const partBuilding = num(g.source_flow_lpm) === UNKNOWN && g.source_flow_basis === 'building total (no source in the drawing)' && b
      && typeof b.known_lpm === 'number' && Number.isFinite(b.known_lpm) && typeof b.unknown_groups === 'number' && b.unknown_groups > 0;
    return { gas, status: g.status || UNKNOWN, sourceFlow: num(g.source_flow_lpm),
      sourceFlowAtLeast: partBuilding ? b.known_lpm : null, sourceFlowUnknownGroups: partBuilding ? b.unknown_groups : null, sourceFlowBasis: typeof g.source_flow_basis === 'string' ? g.source_flow_basis : null, sourceFlowPartial: g.source_flow_partial === true ? true : g.source_flow_partial === false ? false : UNKNOWN,
      // a number only for a judged path; not judged: the words, and the estimate with computed sizes kept apart
      drop: !pressure ? UNKNOWN : !idx || idx.verdict === 'not judged' ? 'not judged' : num(idx.total),
      estimate: pressure && idx && idx.verdict === 'not judged' && typeof idx.total_computed === 'number' ? idx.total_computed : null, limit: pressure ? num(g.limit) : null, unit: pressure ? (g.unit || UNKNOWN) : null,
      pathsOverLimit: Number.isInteger(g.paths_over_limit) ? g.paths_over_limit : null,
      verdict: pressure ? (g.pressure_verdict || (idx && idx.verdict) || 'not judged') : 'flow only', notJudgedBecause: (g.not_judged_because || []).slice() };
  });
  const sm = calc.summary || {};
  // the workbook's own counts (run.py writes them): questions that still block, rows of the "Items to check" sheet
  const blocking = typeof sm.questions_open === 'number' && sm.items_to_check_rows !== undefined ? sm.questions_open : qs.concat(more).filter((q) => q.blocks && q.blocks.level !== 'none').length;
  return { ok: true, status: tk.status, result: calc.status, summary: calc.summary || {}, beds: calc.hospital_beds || null, gases,
    blocking, itemsToCheck: num(sm.items_to_check_rows), questions: qs.length, beyondCap: more.length,
    answersNotApplied: ((tk.meta && tk.meta.answers_not_applied_list) || []).length };
}

// The finished calculation-only runs, newest first: [{meta: run.json, tk: takeoff.json or null}] -> what the list shows.
// A run that was cancelled or never finished is not listed.
function runList(entries) {
  return (entries || []).filter((e) => e && e.meta && e.meta.finished && !e.meta.cancelled && e.tk)
    .map((e) => ({ id: e.meta.id, drawing: String(e.meta.drawing || '').split(/[\\/]/).pop(), unit: unitLabel(e.meta.unit), started: e.meta.started || null,
      result: (e.tk.calc && e.tk.calc.status) || e.tk.status || UNKNOWN, questions: e.tk.status === 'questions' }))
    .sort((a, b) => (a.id < b.id ? 1 : a.id > b.id ? -1 : 0));
}

module.exports = { runList, FORMAT, MEMORY_FORMAT, UNKNOWN, emptyAnswers, emptyMemory, checkValue, applyAnswers, remember, earlier, proposalKey, resultView };
