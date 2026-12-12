// The calculation-only button (kind "takeoff", outside the five steps of a project): what a request needs, which
// engine and helper bundles it runs with, and the spec the runner reads (runner/job.py, _takeoff). No project needed.
'use strict';
const path = require('path');
const { bedCount } = require('../renderer/inputs');
const { compare } = require('./version');

const UNITS = ['mm', 'cm', 'm'];
const supportsBeds = (helper) => !!helper && compare(helper.version, '0.1.1') >= 0;
const MIN_ENGINE = '4.1';                 // the takeoff imports the engine's approved rules, tables and sizing (4.1)

// The unit of a takeoff: one of the unit words, or "other" = metres per drawing unit as a number (a drawing in
// decimetres is 0.1). The five project steps keep their own list (main.js UNITS).
const WORD = { 0.001: 'mm', 0.01: 'cm', 1: 'm' };
const okUnit = (u) => UNITS.includes(u) || (typeof u === 'number' && Number.isFinite(u) && u > 0 && u <= 1000);
const unitLabel = (u) => (typeof u === 'number' ? String(u) + ' m' : String(u));
// the units an engine stop says would pass (metres per drawing unit) as choices: the unit word where there is one
const unitChoices = (list) => (list || []).filter((x) => okUnit(x)).map((x) => (WORD[x] ? { unit: WORD[x], label: WORD[x] } : { unit: x, label: unitLabel(x) }));

// {ok: true} or {ok: false, error: 'dxf' | 'unit' | 'answers'}; exists(path) -> boolean (fs.existsSync in the app)
function checkRequest({ drawing, unit, answers, beds }, exists) {
  if (typeof drawing !== 'string' || path.extname(drawing).toLowerCase() !== '.dxf' || !exists(drawing)) return { ok: false, error: 'dxf' };
  if (!okUnit(unit)) return { ok: false, error: 'unit' };
  if (bedCount(beds) === undefined) return { ok: false, error: 'beds' };
  if (answers !== undefined && answers !== null && answers !== '') {
    if (typeof answers !== 'string' || path.extname(answers).toLowerCase() !== '.json' || !exists(answers)) return { ok: false, error: 'answers' };
  }
  return { ok: true };
}

const newest = (list) => list.slice().sort((a, b) => compare(a.version, b.version)).pop() || null;

// the engine: the named one when given, else the newest medgas-architect; null when it is older than 4.1
function pickEngine(bundles, name, version) {
  const cands = (bundles || []).filter((b) => b.name === 'medgas-architect' && compare(b.version, MIN_ENGINE) >= 0);
  if (name || version) return cands.find((b) => b.name === name && b.version === version) || null;
  return newest(cands);
}

const pickHelper = (bundles) => newest((bundles || []).filter((b) => b.name === 'medgas-takeoff'));

function spec({ drawing, unit, beds, answers, engine, helper, out, runId, appVersion }) {
  return { kind: 'takeoff', bundle_dir: engine.dir, helper_dir: helper.dir, drawing, out, unit, answers: answers || null,
    ...(beds === undefined ? {} : { beds: bedCount(beds) }), app_version: appVersion, run_id: runId };
}

module.exports = { supportsBeds, UNITS, MIN_ENGINE, okUnit, unitLabel, unitChoices, checkRequest, pickEngine, pickHelper, spec };
