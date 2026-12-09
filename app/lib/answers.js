// The engineer's answers file (medgas-answers/1.0, <project>/answers.json): one question card's choice merged in.
// Pure functions: the main process reads the file, merges, checks the shape and writes it back. The engine validates
// the file fully against its schema when a run reads it; validateShape is a light check so the app never writes a file
// of the wrong shape.
//
// A card writes only its own part ("writes": symbols | labels | regions | crossing), and only its own subjects:
//   set              {action: 'set', values: {subjectKey: answerValue}}  the subjects named, the others untouched
//   all_as_suggested {action: 'all_as_suggested'}  every subject that has a suggestion (cards that offer it only)
//   not_sure         {action: 'not_sure'}  takes back the card's answers: its default stays (marked in notes); when the
//                    card has saved answers it needs {confirm: true}
//   per room         {action: 'not_sure' | 'clear', keys: [subjectKey]}  takes back those subjects only (their defaults stay)
//   note             {action: 'note', text}  free text kept in notes; never changes an answer
// Everything the app writes is by "engineer".
'use strict';

const FORMAT = 'medgas-answers/1.0';
const ALL_AS_SUGGESTED = 'all_as_suggested';
const PARTS = ['symbols', 'labels', 'regions', 'crossing'];
const NOTE_MAX = 2000;

const emptyAnswers = () => ({ format: FORMAT, symbols: {}, labels: {}, regions: [], crossing: [], notes: [] });
const isObj = (v) => v !== null && typeof v === 'object' && !Array.isArray(v);

function normalise(existing) {
  const e = isObj(existing) ? existing : {};
  const out = emptyAnswers();
  if (isObj(e.symbols)) out.symbols = Object.assign({}, e.symbols);
  if (isObj(e.labels)) out.labels = Object.assign({}, e.labels);
  if (Array.isArray(e.regions)) out.regions = e.regions.map((x) => Object.assign({}, x));
  if (Array.isArray(e.crossing)) out.crossing = e.crossing.map((x) => Object.assign({}, x));
  if (Array.isArray(e.notes)) out.notes = e.notes.map((x) => Object.assign({}, x));
  return out;
}

const offered = (card) => new Set((card.answers || []).map((a) => a.value));
const subjectByKey = (card) => new Map((card.subjects || []).map((s) => [s.key, s]));
const sameRoom = (s) => (x) => x.floor === s.floor && x.region === s.region;
// Final review I2: the engine applies a region answer only when its signature still matches the room (answers.py,
// ORPHAN_M): the same floor name, the same words of the label in any order (M4), the centroid within 0.5 m. The page
// shows a saved answer as this subject's answer under the same test, so a room whose id now names another room is open.
const ORPHAN_M = 0.5;
const labelKey = (l) => String(l || '').toUpperCase().replace(/[^\p{L}\p{N}_]+/gu, ' ').trim().split(' ').filter(Boolean).sort().join(' ');
function sameSignature(a, b) {
  if (!isObj(a) || !isObj(b)) return false;
  const c = a.centroid_m, d = b.centroid_m;
  if (!Array.isArray(c) || !Array.isArray(d) || c.length !== 2 || d.length !== 2) return false;
  return a.floor_name === b.floor_name && labelKey(a.label) === labelKey(b.label) && Math.hypot(c[0] - d[0], c[1] - d[1]) <= ORPHAN_M + 1e-9;
}
const answeredRoom = (s) => (x) => sameRoom(s)(x) && (!s.signature || sameSignature(x.signature, s.signature));

// Writes one subject's value into the card's part (replacing an earlier answer for the same subject).
function put(a, card, s, value) {
  if (card.writes === 'symbols') a.symbols[s.key] = value;
  else if (card.writes === 'labels') a.labels[s.key] = value;
  else if (card.writes === 'regions' || card.writes === 'crossing') {
    const list = a[card.writes].filter((x) => !sameRoom(s)(x));
    const base = { floor: s.floor, region: s.region, signature: s.signature };
    list.push(card.writes === 'regions' ? Object.assign(base, { kind: value, by: 'engineer' }) : Object.assign(base, { pass: value === 'pass', by: 'engineer' }));
    a[card.writes] = list;
  } else throw new Error(`card ${card.id} writes an unknown part: ${card.writes}`);
}
function drop(a, card, s) {
  if (card.writes === 'symbols') delete a.symbols[s.key];
  else if (card.writes === 'labels') delete a.labels[s.key];
  else if (card.writes === 'regions' || card.writes === 'crossing') a[card.writes] = a[card.writes].filter((x) => !sameRoom(s)(x));
}
function setNote(a, card, patch) {
  const i = a.notes.findIndex((n) => n.card === card.id);
  const n = Object.assign(i >= 0 ? a.notes[i] : { card: card.id, kind: card.kind }, patch);
  if (!n.text) delete n.text;
  if (!n.not_sure) delete n.not_sure;
  const keep = !!(n.text || n.not_sure);
  if (i >= 0) { if (keep) a.notes[i] = n; else a.notes.splice(i, 1); } else if (keep) a.notes.push(n);
}

function mergeAnswers(existing, card, choice) {
  if (!isObj(card) || !Array.isArray(card.subjects)) throw new Error('not a question card');
  const a = normalise(existing);
  const c = isObj(choice) ? choice : {};
  const subjects = subjectByKey(card);
  const values = offered(card);
  if (c.action === 'set') {
    const v = isObj(c.values) ? c.values : {};
    for (const [key, value] of Object.entries(v)) {
      if (!subjects.has(key)) throw new Error(`subject ${key} is not on card ${card.id}`);
      if (value === ALL_AS_SUGGESTED || !values.has(value)) throw new Error(`answer ${value} is not offered by card ${card.id}`);
    }
    for (const [key, value] of Object.entries(v)) put(a, card, subjects.get(key), value);
    setNote(a, card, { not_sure: false });
  } else if (c.action === 'all_as_suggested') {
    if (!values.has(ALL_AS_SUGGESTED) || !card.suggestion) throw new Error(`"all as suggested" is not offered by card ${card.id}`);
    for (const [key, value] of Object.entries(card.suggestion.answers || {})) {
      if (subjects.has(key) && values.has(value) && value !== ALL_AS_SUGGESTED) put(a, card, subjects.get(key), value);
    }
    setNote(a, card, { not_sure: false });
  } else if ((c.action === 'not_sure' || c.action === 'clear') && Array.isArray(c.keys)) {
    for (const key of c.keys) if (!subjects.has(key)) throw new Error(`subject ${key} is not on card ${card.id}`);
    for (const key of c.keys) drop(a, card, subjects.get(key));
  } else if (c.action === 'not_sure') {
    const saved = Object.keys(choiceOf(a, card).values).length;
    if (saved && !c.confirm) throw new Error(`card ${card.id} has ${saved} saved answer(s): "not sure" for the whole card needs confirm`);
    for (const s of subjects.values()) drop(a, card, s);
    setNote(a, card, { not_sure: true });
  } else if (c.action === 'note') {
    setNote(a, card, { text: String(c.text || '').trim().slice(0, NOTE_MAX) });
  } else throw new Error(`unknown action ${c.action}`);
  return a;
}

// What the file says about one card: the saved value of each subject, "not sure", and the note.
function choiceOf(answers, card) {
  const a = normalise(answers);
  const values = {};
  for (const s of card.subjects || []) {
    let v;
    if (card.writes === 'symbols') v = a.symbols[s.key];
    else if (card.writes === 'labels') v = a.labels[s.key];
    else if (card.writes === 'regions') { const x = a.regions.find(answeredRoom(s)); v = x && x.kind; }
    else if (card.writes === 'crossing') { const x = a.crossing.find(answeredRoom(s)); v = x ? (x.pass ? 'pass' : 'no pass') : undefined; }
    if (v !== undefined) values[s.key] = v;
  }
  const n = a.notes.find((x) => x.card === card.id) || {};
  return { values, notSure: !!n.not_sure, note: n.text || '' };
}

// A light check of the file's shape: the messages name the JSON path. [] when the shape is right.
function validateShape(answers) {
  const errs = [];
  if (!isObj(answers)) return ['(root): not an object'];
  if (answers.format !== FORMAT) errs.push(`format: must be ${FORMAT}`);
  for (const k of Object.keys(answers)) if (!['format', 'notes'].concat(PARTS).includes(k)) errs.push(`${k}: not part of ${FORMAT}`);
  for (const part of ['symbols', 'labels']) {
    if (answers[part] === undefined) continue;
    if (!isObj(answers[part])) { errs.push(`${part}: must be an object`); continue; }
    for (const [k, v] of Object.entries(answers[part])) if (typeof v !== 'string') errs.push(`${part}.${k}: must be a string`);
  }
  const sigOk = (s) => isObj(s) && typeof s.floor_name === 'string' && typeof s.label === 'string' && Array.isArray(s.centroid_m)
    && s.centroid_m.length === 2 && s.centroid_m.every((v) => typeof v === 'number');
  for (const [part, field, type] of [['regions', 'kind', 'string'], ['crossing', 'pass', 'boolean']]) {
    if (answers[part] === undefined) continue;
    if (!Array.isArray(answers[part])) { errs.push(`${part}: must be a list`); continue; }
    answers[part].forEach((x, i) => {
      const at = `${part}[${i}]`;
      if (!isObj(x)) { errs.push(`${at}: must be an object`); return; }
      if (typeof x.floor !== 'string') errs.push(`${at}.floor: must be a string`);
      if (typeof x.region !== 'string') errs.push(`${at}.region: must be a string`);
      if (!sigOk(x.signature)) errs.push(`${at}.signature: must have floor_name, centroid_m [x, y] and label`);
      if (typeof x[field] !== type) errs.push(`${at}.${field}: must be a ${type}`);
      if (x.by !== undefined && !['engineer', 'agent'].includes(x.by)) errs.push(`${at}.by: must be engineer or agent`);
    });
  }
  if (answers.notes !== undefined) {
    if (!Array.isArray(answers.notes)) errs.push('notes: must be a list');
    else answers.notes.forEach((n, i) => { if (!isObj(n) || typeof n.card !== 'string') errs.push(`notes[${i}].card: must be a string`); });
  }
  return errs;
}

// The copy a run reads (<run>/answers.json): the answers as they were when the run started, without the notes, so that
// a run always records what it used and engine bundles whose schema has no notes field accept it.
function forEngine(answers) {
  const a = normalise(answers);
  delete a.notes;
  return a;
}

module.exports = { sameSignature, FORMAT, ALL_AS_SUGGESTED, emptyAnswers, mergeAnswers, choiceOf, validateShape, forEngine };
