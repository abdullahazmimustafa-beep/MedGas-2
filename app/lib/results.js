// What one finished run computed, read from the files the engine wrote in its output folder, for the result page.
// Nothing is recomputed: every value is the engine's own. Two things are chosen here and said so in the page:
//  - the "units read" and "units in the drawing" counts and the list of units left out (equipment.json, demand-registry.json);
//  - the zone feed flow, taken as the largest section flow among the sections that serve that zone only.
// A value the engine did not write stays null (unknown) and is never turned into 0.
'use strict';
const fs = require('fs');
const path = require('path');

const readJson = (f) => { try { return JSON.parse(fs.readFileSync(f, 'utf8')); } catch (e) { return null; } };
const num = (v) => (v === null || v === undefined || v === '' || Number.isNaN(Number(v)) ? null : Number(v));
// Engine issue kinds that leave a terminal unit out of the drawing (their detail starts with "terminal").
const LEAVE_OUT = { no_zone: 'no_zone', zone_overlap: 'zone_overlap', floor: 'outside_floor' };

// "F1:10.49,33.29" -> { floor: 'F1', xy: [10.49, 33.29] }
function point(s) {
  const m = /^([^:]*):(-?[\d.eE+-]+),(-?[\d.eE+-]+)$/.exec(String(s || ''));
  return m ? { floor: m[1] || null, xy: [Number(m[2]), Number(m[3])] } : null;
}

function coverage(eq, registry, result) {
  if (!eq && !registry) return null;
  const r = result || {};
  const o = r.outlets || {}, q = r.recalc || {};
  const lg = r.legend || {};
  if (num(lg.units) !== null) {
    // engine 5.1 legend mode (integration 9): one count, the completeness one: every unit of the drawing (placed,
    // proposed and accepted, or left to the edit stage), and those whose every service is connected
    return { read: num(lg.units), inDrawing: num(lg.units), connected: num(lg.complete), connectedBasis: 'complete', excludedCount: 0, excluded: [],
      listComplete: true, notConnected: [] };
  }
  const read = num(eq && eq.terminals);
  const inDrawing = registry ? registry.length : num(o.marked);
  const routed = num(o.routed) !== null ? num(o.routed) : num(q.outlets_with_pipe);
  const byId = new Map();
  for (const i of (eq && eq.issues) || []) {
    const code = LEAVE_OUT[i.kind];
    if (!code || !/^terminal/i.test(String(i.detail || ''))) continue;
    const id = String(i.id || '');
    const e = byId.get(id) || { id, name: i.name || null, floor: i.floor || null, xy: Array.isArray(i.xy) ? i.xy : null, reasons: [] };
    if (!e.reasons.includes(code)) e.reasons.push(code);
    if (!e.floor && i.floor) e.floor = i.floor;
    byId.set(id, e);
  }
  const excluded = [...byId.values()].sort((a, b) => String(a.floor || '~').localeCompare(String(b.floor || '~')) || a.id.localeCompare(b.id));
  const excludedCount = read !== null && inDrawing !== null ? Math.max(0, read - inDrawing) : null;
  const reg = new Map((registry || []).map((d) => [String(d.id), d]));
  const notConnected = (o.not_routed || []).map((x) => {
    const d = reg.get(String(x.id)) || {};
    const rep = (d.representations || [{}])[0] || {};
    return { id: String(x.id), floor: x.floor || d.floor || null, zone: d.zone || null, block: rep.family || null, gases: d.gases || [], xy: Array.isArray(d.xy) ? d.xy : null, reason: x.reason || null };
  });
  return { read, inDrawing, connected: routed, connectedBasis: num(o.routed) !== null ? 'routed' : 'with_pipe',
    excludedCount, excluded, listComplete: excludedCount === null || excluded.length === excludedCount, notConnected };
}

function sectionState(row, gasDoc) {
  if (!gasDoc.pressure) return 'na';                         // AGSS: sized by flow only
  if (num(row.drop) === null) return 'not_calculated';
  if (row.table_ok === false) return 'out_of_table';
  return 'ok';
}

function calc(doc, registry) {
  if (!doc || !doc.gases) return null;
  const reg = new Map((registry || []).map((d) => [String(d.id), d]));
  const gases = [], sections = [], paths = [], zones = new Map();
  for (const [gas, g] of Object.entries(doc.gases)) {
    const w = g.worst_path || null;
    gases.push({ gas, unit: g.unit || null, limit: num(g.limit), pressure: !!g.pressure, paths: (g.terminals || []).length,
      sections: (g.rows || []).length, unconnected: (g.unconnected || []).length,
      worst: w ? { terminal: String(w.demand), total: num(w.total), length_m: num(w.length_m), within: w.within_limit === undefined ? null : !!w.within_limit, sections: (w.rows || []).length } : null });
    for (const row of g.rows || []) {
      const a = point(row.from), b = point(row.to);
      sections.push({ id: row.id, gas, floor: row.floor || (a && a.floor) || null, level: row.level || null, zones: row.zones || [],
        from: a ? a.xy : null, to: b ? b.xy : null, d: num(row.diameter_mm), flow: num(row.flow_lpm), n: num(row.n),
        design_m: num(row.design_m), drop: num(row.drop), unit: g.unit || null, state: sectionState(row, g), basis: row.flow_basis || null });
      if ((row.zones || []).length === 1 && num(row.flow_lpm) !== null) {
        const key = row.zones[0] + '|' + gas;
        const cur = zones.get(key);
        if (!cur || num(row.flow_lpm) > cur.flow) zones.set(key, { zone: row.zones[0], gas, floor: row.floor || null, department: (row.departments || [])[0] || null, n: num(row.n), flow: num(row.flow_lpm), section: row.id });
      }
    }
    for (const t of g.terminals || []) {
      const d = reg.get(String(t.demand)) || {};
      paths.push({ terminal: String(t.demand), gas, floor: d.floor || null, zone: d.zone || null, total: num(t.total), length_m: num(t.length_m),
        within: t.within_limit === undefined ? null : !!t.within_limit, unit: g.unit || null, limit: num(g.limit), sections: t.rows || [] });
    }
  }
  const nat = (a, b) => String(a || '').localeCompare(String(b || ''), 'en', { numeric: true });
  const byZone = [...zones.values()].sort((x, y) => nat(x.floor, y.floor) || nat(x.zone, y.zone) || nat(x.gas, y.gas));
  return { gases, zones: byZone, sections, paths, notes: (doc.issues || []).length };
}

function runDetails(outDir) {
  const eq = readJson(path.join(outDir, 'equipment.json'));
  const registry = readJson(path.join(outDir, 'demand-registry.json'));
  const result = readJson(path.join(outDir, 'job-result.json'));
  return { coverage: coverage(eq, registry, result), calc: calc(readJson(path.join(outDir, 'calculation.json')), registry) };
}

// Name offered when the engineer saves a copy: project, kind of run, date and run id, letters of any language, digits,
// spaces and . _ - only (other characters break links when the desktop saves the file).
function copyName(project, kind, started, runId, ext) {
  const clean = (s) => String(s || '').replace(/[^\p{L}\p{N} ._-]+/gu, ' ').replace(/\s+/g, ' ').trim();
  const day = started && !Number.isNaN(Date.parse(started)) ? new Date(started).toISOString().slice(0, 10) : '';
  return [clean(project) || 'MedGas 2', clean(kind), day, clean(runId)].filter(Boolean).join(' - ') + ext;
}

module.exports = { runDetails, coverage, calc, point, copyName };
