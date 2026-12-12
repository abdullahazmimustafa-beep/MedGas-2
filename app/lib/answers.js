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
//
// Engine 5.0 (legend mode): cards of stage "legend" write the "legend" section in the shapes the engine reads
// (engine answers-1.0 schema, plan/proposals.py): frames [{bbox_m, answer}], corridors [{floor, region, signature,
// corridor}], risers {floor name: {xy_m, basis} | "none"}, unit_capacity {block: integer}, and {subject: value} for
// legend_blocks, room_blocks, unit_places, valve_boxes. A legend card with a suggestion may be accepted as proposed.
// Engine 5.1: a declared corridor of the visual reading (subject with "declared") writes corridor_polygons {floor name:
// [{id, polygon_m, corridor, by}]}; the recovery cards write valve_box_places and room_doors {key: value | point}.
// A card that offers a click on its picture (card.pick, kind "point": the riser card) also takes
//   point            {action: 'point', key, point: [x, y]}  the point clicked, in drawing coordinates (the picture's own
//                    transform), written {kind: 'riser', floor: key, point, source: 'engineer-click'}; the engine checks it
'use strict';

const FORMAT = 'medgas-answers/1.0';
const ALL_AS_SUGGESTED = 'all_as_suggested';
const PARTS = ['symbols', 'labels', 'regions', 'crossing'];
const LEGEND_LISTS = ['frames', 'corridors'];
const LEGEND_MAPS = ['legend_blocks', 'room_blocks', 'unit_capacity', 'unit_places', 'risers', 'valve_boxes', 'drawn_pipes', 'floor_parts',
  'valve_box_places', 'room_doors', 'corridor_polygons', 'room_door_history', 'corridor_links'];
// the engineer's free text on a legend question, by card id (engine: kept, listed, never applied automatically)
const LEGEND_KINDS = ['drawn_pipes', 'sheet_frame', 'floor_part', 'legend_block', 'unknown_block', 'corridors', 'room_block', 'unit_capacity', 'unit_place', 'riser', 'valve_box',
  'valve_box_place', 'room_door', 'branch_blocked', 'corridor_split'];
const LEGEND_PARTS = LEGEND_LISTS.concat(LEGEND_MAPS);
const LEGEND_SENT = LEGEND_PARTS.concat(['descriptions', '_round_done', '_round_cards']);   // what the engine's schema knows; descriptions are made by forEngine
// engine 5.2: the one round of questions is over (Continue on the one page): nothing is asked again, what is not answered
// takes the engine's default (ASSUMED) and everything is drawn
const isLegend = (card) => LEGEND_PARTS.includes(card && card.writes) && (card && card.writes) !== 'corridor_polygons';
const NOTE_MAX = 2000;
const CLICK = 'engineer-click';
const isPoint = (p) => Array.isArray(p) && p.length === 2 && p.every((v) => typeof v === 'number' && Number.isFinite(v));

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
  if (isObj(e.legend)) out.legend = JSON.parse(JSON.stringify(e.legend));
  return out;
}

const offered = (card) => new Set((card.answers || []).map((a) => a.value));
// the option a value names (a <select> gives the value as text: capacity options are numbers)
const optionOf = (card, value) => (card.answers || []).find((a) => a.value === value || String(a.value) === String(value));
const sameBox = (a, b) => Array.isArray(a) && Array.isArray(b) && a.length === b.length && a.every((v, i) => Math.abs(Number(v) - Number(b[i])) < 1e-6);
const near = (a, b) => Array.isArray(a) && Array.isArray(b) && a.length === 2 && b.length === 2 && Math.hypot(a[0] - b[0], a[1] - b[1]) <= 0.01;

function putLegend(a, card, s, value) {
  const L = a.legend = a.legend || {};
  const w = card.writes;
  if (w === 'corridors' && s.declared) {
    // engine 5.1: a corridor area of the visual reading (no region of the reading): its polygon, by floor name
    const list = ((L.corridor_polygons || {})[s.floor_name] || []).filter((x) => x.id !== s.declared);
    list.push({ id: s.declared, polygon_m: s.polygon_m, corridor: value === 'corridor', by: 'visual reading' });
    L.corridor_polygons = Object.assign({}, L.corridor_polygons, { [s.floor_name]: list });
  } else if (w === 'corridors') {
    L.corridors = (L.corridors || []).filter((x) => !sameRoom(s)(x));
    L.corridors.push({ floor: s.floor, region: s.region, signature: s.signature, corridor: value === 'corridor' });
  } else if (w === 'frames') {
    L.frames = (L.frames || []).filter((x) => !sameBox(x.bbox_m, s.bbox_m));
    L.frames.push({ bbox_m: s.bbox_m, answer: value });
  } else if (w === 'corridor_links') {
    // integ8/9: every answer on a split floor is kept in order (join clicks and "edit stage"): a later "edit stage" applies
    // only to the pieces still unjoined and never erases a join
    const prev = (L.corridor_links || {})[s.key];
    const list = Array.isArray(prev) ? prev : (prev ? [prev] : []);
    L.corridor_links = Object.assign({}, L.corridor_links, { [s.key]: list.concat([value]) });
  } else if ((w === 'risers' || w === 'valve_box_places' || w === 'room_doors') && isObj(value) && value.source === CLICK) {
    L[w] = Object.assign({}, L[w], { [s.key]: value });
    if (w === 'room_doors') keepHistory(L, s.key, value);
  } else if (w === 'risers') {
    const o = optionOf(card, value);
    L.risers = Object.assign({}, L.risers, { [s.key]: value === 'none' || !o || !o.xy_m ? 'none' : { xy_m: o.xy_m, basis: String(o.text || 'answered by the engineer').replace(/: the corridor point beside it$/, '') } });
  } else {
    L[w] = Object.assign({}, L[w], { [s.key]: value });
    if (w === 'room_doors') keepHistory(L, s.key, value);
  }
}
// engine 5.1: every answer given to a room's recovery card, oldest first; the engine shows a re-asked room's failed
// answers and, after two, offers only the edit stage
function keepHistory(L, key, value) {
  const h = ((L.room_door_history || {})[key] || []).slice();
  if (!h.length || JSON.stringify(h[h.length - 1]) !== JSON.stringify(value)) h.push(value);
  L.room_door_history = Object.assign({}, L.room_door_history, { [key]: h });
}
function dropLegend(a, card, s) {
  const L = a.legend;
  if (!L) return;
  const w = card.writes;
  if (w === 'corridors' && s.declared) {
    const list = ((L.corridor_polygons || {})[s.floor_name] || []).filter((x) => x.id !== s.declared);
    if (L.corridor_polygons) L.corridor_polygons[s.floor_name] = list;
  } else if (w === 'corridors') L.corridors = (L.corridors || []).filter((x) => !sameRoom(s)(x));
  else if (w === 'frames') L.frames = (L.frames || []).filter((x) => !sameBox(x.bbox_m, s.bbox_m));
  else if (L[w]) delete L[w][s.key];
}
function legendValue(a, card, s) {
  const L = a.legend || {};
  const w = card.writes;
  if (w === 'corridors' && s.declared) { const x = ((L.corridor_polygons || {})[s.floor_name] || []).find((y) => y.id === s.declared); return x ? (x.corridor ? 'corridor' : 'not corridor') : undefined; }
  if (w === 'corridors') { const x = (L.corridors || []).find(answeredRoom(s)); return x ? (x.corridor ? 'corridor' : 'not corridor') : undefined; }
  if (w === 'frames') { const x = (L.frames || []).find((y) => sameBox(y.bbox_m, s.bbox_m)); return x ? x.answer : undefined; }
  const v = (L[w] || {})[s.key];
  if ((w === 'risers' || w === 'valve_box_places' || w === 'room_doors') && isObj(v) && v.source === CLICK) return CLICK;
  if (w === 'corridor_links' && Array.isArray(v)) return !v.length ? undefined : v[v.length - 1] === 'edit_stage' ? 'edit_stage' : CLICK;
  if (w === 'risers' && isObj(v)) { const o = (card.answers || []).find((x) => near(x.xy_m, v.xy_m)); return o ? o.value : undefined; }
  return v;
}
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
  if (isLegend(card)) return putLegend(a, card, s, value);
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
  if (isLegend(card)) return dropLegend(a, card, s);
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

// opts.legendBlocks: the names of the standard blocks of the run's engine (main process, from its legend.json): a
// room_block card may also be answered with any of them ("another standard block").
function mergeAnswers(existing, card, choice, opts) {
  if (!isObj(card) || !Array.isArray(card.subjects)) throw new Error('not a question card');
  const a = normalise(existing);
  const c = isObj(choice) ? choice : {};
  const subjects = subjectByKey(card);
  const values = offered(card);
  const extra = card.writes === 'room_blocks' && opts && Array.isArray(opts.legendBlocks) ? opts.legendBlocks : [];
  if (c.action === 'set') {
    const v = isObj(c.values) ? c.values : {};
    const resolved = {};
    for (const [key, value] of Object.entries(v)) {
      if (!subjects.has(key)) throw new Error(`subject ${key} is not on card ${card.id}`);
      const o = value === ALL_AS_SUGGESTED ? null : (values.has(value) ? { value } : (isLegend(card) ? optionOf(card, value) : null));
      if (o) resolved[key] = o.value;
      else if (extra.includes(value)) resolved[key] = value;
      else throw new Error(`answer ${value} is not offered by card ${card.id}`);
    }
    for (const [key, value] of Object.entries(resolved)) put(a, card, subjects.get(key), value);
    setNote(a, card, { not_sure: false });
  } else if (c.action === 'all_as_suggested') {
    if (!(values.has(ALL_AS_SUGGESTED) || isLegend(card)) || !card.suggestion) throw new Error(`"all as suggested" is not offered by card ${card.id}`);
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
  } else if (c.action === 'point') {
    if (!isObj(card.pick) || card.pick.kind !== 'point' || card.pick.writes !== card.writes) throw new Error(`card ${card.id} does not take a point`);
    if (!subjects.has(c.key)) throw new Error(`subject ${c.key} is not on card ${card.id}`);
    if (!isPoint(c.point)) throw new Error('the point must be [x, y] in drawing coordinates');
    put(a, card, subjects.get(c.key), { kind: card.kind, floor: c.key, point: [c.point[0], c.point[1]], source: CLICK });
    setNote(a, card, { not_sure: false });
  } else if (c.action === 'note') {
    setNote(a, card, { text: String(c.text || '').trim().slice(0, NOTE_MAX) });
  } else throw new Error(`unknown action ${c.action}`);
  return a;
}

// What the file says about one card: the saved value of each subject, "not sure", and the note.
function choiceOf(answers, card) {
  const a = normalise(answers);
  const values = {};
  const points = {};
  for (const s of card.subjects || []) {
    let v;
    if (isLegend(card)) v = legendValue(a, card, s);
    else if (card.writes === 'symbols') v = a.symbols[s.key];
    else if (card.writes === 'labels') v = a.labels[s.key];
    else if (card.writes === 'regions') { const x = a.regions.find(answeredRoom(s)); v = x && x.kind; }
    else if (card.writes === 'crossing') { const x = a.crossing.find(answeredRoom(s)); v = x ? (x.pass ? 'pass' : 'no pass') : undefined; }
    if (v !== undefined) values[s.key] = v;
    if (v === CLICK && isLegend(card)) points[s.key] = ((a.legend[card.writes] || {})[s.key] || {}).point;
  }
  const n = a.notes.find((x) => x.card === card.id) || {};
  const out = { values, notSure: !!n.not_sure, note: n.text || '' };
  if (Object.keys(points).length) out.points = points;          // only a card answered by a click on its picture
  return out;
}

// A light check of the file's shape: the messages name the JSON path. [] when the shape is right.
function validateShape(answers) {
  const errs = [];
  if (!isObj(answers)) return ['(root): not an object'];
  if (answers.format !== FORMAT) errs.push(`format: must be ${FORMAT}`);
  for (const k of Object.keys(answers)) if (!['format', 'notes', 'legend'].concat(PARTS).includes(k)) errs.push(`${k}: not part of ${FORMAT}`);
  if (answers.legend !== undefined) {
    if (!isObj(answers.legend)) errs.push('legend: must be an object');
    else {
      for (const [k, v] of Object.entries(answers.legend)) {
        if (!LEGEND_SENT.includes(k)) errs.push(`legend.${k}: not part of the legend answers`);
        else if (k === '_round_done') { if (typeof v !== 'boolean') errs.push('legend._round_done: must be true or false'); }
        else if (k === '_round_cards') { if (!Array.isArray(v) || !v.every((x) => typeof x === 'string')) errs.push('legend._round_cards: a list of card ids'); }
        else if (LEGEND_LISTS.includes(k) ? !Array.isArray(v) : !isObj(v)) errs.push(`legend.${k}: must be a ${LEGEND_LISTS.includes(k) ? 'list' : 'object'}`);
      }
      for (const [k, v] of Object.entries(isObj(answers.legend.risers) ? answers.legend.risers : {})) {
        if (isObj(v) && v.source === CLICK && (v.kind !== 'riser' || typeof v.floor !== 'string' || !isPoint(v.point))) errs.push(`legend.risers.${k}: a clicked point needs kind "riser", floor and point [x, y]`);
      }
      for (const [k, v] of Object.entries(isObj(answers.legend.room_door_history) ? answers.legend.room_door_history : {})) if (!Array.isArray(v)) errs.push(`legend.room_door_history.${k}: must be a list`);
      for (const [k, v] of Object.entries(isObj(answers.legend.corridor_links) ? answers.legend.corridor_links : {})) {
        if (!(v === 'edit_stage' || (Array.isArray(v) && v.every((x) => x === 'edit_stage' || (isObj(x) && x.source === CLICK && isPoint(x.point)))))) errs.push(`legend.corridor_links.${k}: a list of clicked points and "edit_stage"`);
      }
      for (const [k, v] of Object.entries(isObj(answers.legend.corridor_polygons) ? answers.legend.corridor_polygons : {})) {
        if (!Array.isArray(v) || !v.every((x) => isObj(x) && typeof x.id === 'string' && typeof x.corridor === 'boolean' && Array.isArray(x.polygon_m) && x.polygon_m.length >= 3 && x.polygon_m.every(isPoint))) errs.push(`legend.corridor_polygons.${k}: a list of {id, polygon_m: [[x, y], ...], corridor}`);
      }
      for (const part of ['valve_box_places', 'room_doors']) {
        for (const [k, v] of Object.entries(isObj(answers.legend[part]) ? answers.legend[part] : {})) {
          if (isObj(v) ? !(v.source === CLICK && isPoint(v.point)) : typeof v !== 'string') errs.push(`legend.${part}.${k}: an option value or a clicked point`);
        }
      }
      for (const [k, v] of Object.entries(answers.legend.unit_capacity || {})) if (!Number.isInteger(v) || v < 1 || v > 12) errs.push(`legend.unit_capacity.${k}: must be an integer from 1 to 12`);
    }
  }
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
  // a note written on a legend question goes to the engine as the engineer's description of that card: the engine
  // lists it and keeps it in the learning store, and applies nothing from it
  const described = {};
  for (const n of a.notes) if (LEGEND_KINDS.includes(n.kind) && typeof n.card === 'string' && typeof n.text === 'string' && n.text.trim()) described[n.card] = n.text.trim();
  if (Object.keys(described).length) a.legend = Object.assign({}, a.legend, { descriptions: described });
  else if (a.legend) delete a.legend.descriptions;
  delete a.notes;
  if (a.legend) {                                // empty legend parts are not sent
    for (const k of Object.keys(a.legend)) if (k !== '_round_done' && k !== '_round_cards' && ((Array.isArray(a.legend[k]) && !a.legend[k].length) || (isObj(a.legend[k]) && !Object.keys(a.legend[k]).length))) delete a.legend[k];
    if (!Object.keys(a.legend).length) delete a.legend;
  }
  return a;
}

// engine 5.2: the answers with the one round marked over (Continue on a one-round page)
// cardIds: the cards of the page (the engine keeps the round record: asked, answered, skipped, not asked)
function roundDone(answers, cardIds) {
  const a = normalise(answers);
  a.legend = Object.assign({}, a.legend, { _round_done: true }, Array.isArray(cardIds) ? { _round_cards: cardIds.map(String) } : {});
  return a;
}

module.exports = { roundDone, LEGEND_PARTS, isLegend, sameSignature, FORMAT, ALL_AS_SUGGESTED, emptyAnswers, mergeAnswers, choiceOf, validateShape, forEngine };
