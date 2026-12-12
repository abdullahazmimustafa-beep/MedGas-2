// The learning store of engine 5.0 (medgas-learning/1.0; engine docs/LEARNING_STORE.md): one JSON file under the app's
// data folder, written by the engine during legend runs and read here for the page "What the app learned".
// Pure functions mirroring the engine's learning.Store page operations (listing, settle, delete); the main process
// reads and writes the file. The sentence of an entry is the engine's own (_text in learning.py), so a settled entry
// reads the same whichever side wrote it.
'use strict';

const FORMAT = 'medgas-learning/1.0';
const isObj = (v) => v !== null && typeof v === 'object' && !Array.isArray(v);
const empty = () => ({ format: FORMAT, entries: {} });

function load(doc) {
  if (doc === null || doc === undefined) return empty();
  if (!isObj(doc) || doc.format !== FORMAT || (doc.entries !== undefined && !isObj(doc.entries))) throw new Error(`the learning store is not ${FORMAT}`);
  return { format: FORMAT, entries: JSON.parse(JSON.stringify(doc.entries || {})) };
}

function text(kind, e, answer) {
  e = e || {};
  if (kind === 'room_block') return answer !== 'none' ? `Rooms of kind '${e.room_kind}' take the block: ${answer}` : `Rooms of kind '${e.room_kind}' get no medical gas unit`;
  if (kind === 'unit_capacity') return `One '${e.block}' serves ${answer} patient(s)`;
  if (kind === 'unit_place') {
    const how = e.basis === 'bed head' ? 'one unit at each drawn patient position' : 'one unit on the wall facing the door when no position is drawn (assumed)';
    return `'${e.room_kind}' rooms: ${how}: ${answer === 'accept' ? 'placed' : 'not placed'}`;
  }
  if (kind === 'unknown_block') {
    const what = { none: 'not a medical-gas item', plant: 'plant or source equipment' }[answer] || `the standard block ${answer}`;
    return `A block with this content (first met as '${e.first_name === undefined ? '?' : e.first_name}') is: ${what}`;
  }
  if (kind === 'legend_block') return `A block close to ${(e.candidates || []).join(', ')} (drawn as '${e.block_name}') is: ${answer}`;
  return `${kind}: ${answer}`;
}

// rows for the page, in the engine's order (kind, text, id)
function listing(doc) {
  const d = load(doc);
  const rows = Object.entries(d.entries).map(([sid, e]) => {
    const first = (e.answers || [])[0] || {};
    const answers = [];
    for (const a of e.answers || []) if (!answers.some((x) => JSON.stringify(x) === JSON.stringify(a.answer))) answers.push(a.answer);
    return { id: sid, kind: e.kind, text: e.text, state: String(e.state || '').toUpperCase() === 'DISPUTED' ? 'DISPUTED' : e.kind === 'description' ? 'DESCRIBED' : 'ACTIVE', source: first.source || '',
      date: first.date || '', sources: (e.sources || []).slice(), times_applied: Number(e.times_applied) || 0, answers,
      rows: (e.answers || []).map((a) => ({ answer: a.answer, source: a.source, date: a.date, by: a.by })), evidence: isObj(e.evidence) ? e.evidence : {} };
  }).sort((a, b) => (a.kind < b.kind ? -1 : a.kind > b.kind ? 1 : a.text < b.text ? -1 : a.text > b.text ? 1 : a.id < b.id ? -1 : 1));
  return withDiffers(rows);
}
// Two cases can read the same sentence when their evidence differs where the sentence does not say (a unit_place case
// names no block). Each such row gets the evidence fields that differ within its group, with its own values.
function withDiffers(rows) {
  const groups = new Map();
  for (const r of rows) { const k = r.kind + '\u0000' + r.text; if (!groups.has(k)) groups.set(k, []); groups.get(k).push(r); }
  return rows.map((r) => {
    const g = groups.get(r.kind + '\u0000' + r.text);
    const keys = g.length < 2 ? [] : [...new Set(g.flatMap((x) => Object.keys(x.evidence)))].sort()
      .filter((k) => new Set(g.map((x) => JSON.stringify(x.evidence[k] === undefined ? null : x.evidence[k]))).size > 1);
    const out = Object.assign({}, r, { differs: keys.map((k) => ({ key: k, value: r.evidence[k] === undefined ? null : r.evidence[k] })) });
    delete out.evidence;
    return out;
  });
}

// the engineer settles a disputed entry (or edits an active one) with one of its answers: one answer stays, active
function settle(doc, sid, answer, date) {
  const d = load(doc);
  const e = d.entries[sid];
  if (!e) throw new Error(`no learned entry ${sid}`);
  const selected = (e.answers || []).find((a) => JSON.stringify(a.answer) === JSON.stringify(answer));
  if (!selected) throw new Error(`answer ${answer} is not one of entry ${sid}`);
  if (e.kind === 'description') {
    e.answers = [{ answer, source: selected.source, date, by: 'engineer' }];
    e.state = 'described';
    e.text = `Engineer's description, not applied automatically (${(e.evidence || {}).question}: ${e.subject}): ${answer}`;
    return d;
  }
  e.answers = [{ answer, source: selected.source || 'settled by the engineer', date, by: 'engineer' }];
  e.state = 'active';
  e.text = text(e.kind, Object.assign({}, e.evidence, { first_name: e.subject }), answer);
  return d;
}

function remove(doc, sid) {
  const d = load(doc);
  delete d.entries[sid];
  return d;
}

module.exports = { FORMAT, empty, load, listing, settle, remove, text };
