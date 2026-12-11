// The automatic run of a project: check -> draw and calculate -> complete connections -> edit file. Each finished job
// says what comes next, or why the chain stops. The chain stops where the engineer has to act: a drawing that needs
// fixing, questions to answer, a run that failed, or the edit file ready for his own corrections (the hand-over).
// With an engine that asks questions (ctx.asks, bundles from 4.0): check -> reading questions -> draw -> crossing
// questions -> draw again -> complete connections -> edit file. A questions run with cards stops the chain until the
// engineer presses Continue (afterQuestions); one without cards goes straight on.
'use strict';
const num = (v) => (v === null || v === undefined || Number.isNaN(Number(v)) ? null : Number(v));
// Complete connections (medgas-repair 0.2) repairs runs made from a marked drawing (equipment mode) only; a run of an
// engine before 4.0 names no mode and is always a marked run (final review C1).
const repairable = (r) => !(r && r.mode) || r.mode === 'equipment';

function nextStep(kind, result, ctx) {
  const c = ctx || {};
  const r = result || {};
  if (c.cancelled) return { stop: 'cancelled' };
  if (kind === 'check') {
    const ch = r.check || {};
    if (!(r.status === 'checked' && ch.ready && !ch.stopped)) return { stop: 'check_fix' };
    // engine 5.0 legend mode: the draw itself asks its picture questions (legend stage), so no reading questions first
    return c.asks && !c.legend ? { kind: 'questions', stage: 'reading' } : { kind: 'draw' };
  }
  if (kind === 'questions') {
    if (!['reading', 'crossing'].includes(c.stage) || !['questions', 'none'].includes(r.status)) return { stop: 'failed' };
    if (r.status === 'questions' && (num(r.cards) || 0) > 0) return { stop: 'questions', runId: c.runId };
    if (c.stage === 'reading') return { kind: 'draw', decisionsFrom: c.runId };
    // nothing to ask about the crossings: the first draw stands and goes on as a draw would
    return nextStep('draw', c.fromResult, Object.assign({}, c, { runId: c.from, afterCrossing: true }));
  }
  if (kind === 'draw' && c.legend) {
    // legend mode: open legend questions stop the run at them (the draw run holds questions.json, stage "legend"),
    // whether it routed part of the drawing or stopped; without open questions a done draw goes to the edit file
    if (num(r.legend && r.legend.open_questions) > 0) return { stop: 'questions', runId: c.runId };
    if (r.status !== 'done') return { stop: 'failed' };
    return nextStep('draw', r, Object.assign({}, c, { legend: false, afterCrossing: true }));
  }
  if (kind === 'draw') {
    if (r.status !== 'done') return { stop: 'failed' };
    if (c.asks && !c.afterCrossing) return { kind: 'questions', stage: 'crossing', fromRunId: c.runId };
    const o = r.outlets || {};
    const missing = num(o.marked) !== null && num(o.routed) !== null ? num(o.marked) - num(o.routed) : 0;
    if (missing > 0 && !repairable(r)) return { kind: 'edit', fromRunId: c.runId, skipped: 'repair_not_for_auto' };
    if (missing > 0 && c.hasKey) return { kind: 'repair', fromRunId: c.runId };
    return { kind: 'edit', fromRunId: c.runId, skipped: missing > 0 ? 'repair_no_key' : 'repair_not_needed' };
  }
  if (kind === 'repair') {
    if (r.status === 'done') return { kind: 'edit', fromRunId: c.runId };
    if (r.status === 'nothing' && c.from) return { kind: 'edit', fromRunId: c.from };
    return { stop: 'failed' };
  }
  if (kind === 'edit') return r.status === 'edit-ready' ? { stop: 'handover' } : { stop: 'failed' };
  return { stop: 'end' };
}

// The engineer pressed Continue on a questions page: the draw that follows, with the replies recorded so far replayed
// (the crossing run's replies include the reading ones: the draw copied them and the crossing run copied the draw's).
function afterQuestions(stage, ctx) {
  const c = ctx || {};
  if (stage === 'reading') return { kind: 'draw', decisionsFrom: c.runId };
  if (stage === 'crossing') return { kind: 'draw', decisionsFrom: c.runId, afterCrossing: true };
  if (stage === 'legend') return { kind: 'draw', legendFrom: c.runId };
  return { stop: 'failed' };
}

// A chained draw on an engine that asks: the reading questions come first, unless a finished reading questions run of the
// same drawing content (drawingSha) and the same engine already exists; then the draw replays that run's replies.
// readingRuns: questions runs of the project, newest first: {id, stage, bundle: {name, version}, drawingSha, status}.
// A draw that already names its questions run, or that is not chained, or whose engine cannot ask, goes as it is.
function drawStart(spec, ctx) {
  const s = spec || {}, c = ctx || {};
  if (s.decisionsFrom || s.afterCrossing || !s.chain || !c.asks || c.legend) return { kind: 'draw', decisionsFrom: s.decisionsFrom || null };
  const b = c.bundle || {};
  const same = (c.readingRuns || []).find((r) => r.stage === 'reading' && ['questions', 'none'].includes(r.status) && !!c.drawingSha
    && r.drawingSha === c.drawingSha && r.bundle && r.bundle.name === b.name && r.bundle.version === b.version);
  return same ? { kind: 'draw', decisionsFrom: same.id } : { kind: 'questions', stage: 'reading' };
}

module.exports = { nextStep, afterQuestions, drawStart, repairable };
