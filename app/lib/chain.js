// The automatic run of a project: check -> draw and calculate -> complete connections -> edit file. Each finished job
// says what comes next, or why the chain stops. The chain stops where the engineer has to act: a drawing that needs
// fixing, questions to answer, a run that failed, or the edit file ready for his own corrections (the hand-over).
// With an engine that asks questions (ctx.asks, bundles from 4.0): check -> reading questions -> draw -> crossing
// questions -> draw again -> complete connections -> edit file. A questions run with cards stops the chain until the
// engineer presses Continue (afterQuestions); one without cards goes straight on.
'use strict';
const num = (v) => (v === null || v === undefined || Number.isNaN(Number(v)) ? null : Number(v));

function nextStep(kind, result, ctx) {
  const c = ctx || {};
  const r = result || {};
  if (c.cancelled) return { stop: 'cancelled' };
  if (kind === 'check') {
    const ch = r.check || {};
    if (!(r.status === 'checked' && ch.ready && !ch.stopped)) return { stop: 'check_fix' };
    return c.asks ? { kind: 'questions', stage: 'reading' } : { kind: 'draw' };
  }
  if (kind === 'questions') {
    if (!['reading', 'crossing'].includes(c.stage) || !['questions', 'none'].includes(r.status)) return { stop: 'failed' };
    if (r.status === 'questions' && (num(r.cards) || 0) > 0) return { stop: 'questions', runId: c.runId };
    if (c.stage === 'reading') return { kind: 'draw', decisionsFrom: c.runId };
    // nothing to ask about the crossings: the first draw stands and goes on as a draw would
    return nextStep('draw', c.fromResult, Object.assign({}, c, { runId: c.from, afterCrossing: true }));
  }
  if (kind === 'draw') {
    if (r.status !== 'done') return { stop: 'failed' };
    if (c.asks && !c.afterCrossing) return { kind: 'questions', stage: 'crossing', fromRunId: c.runId };
    const o = r.outlets || {};
    const missing = num(o.marked) !== null && num(o.routed) !== null ? num(o.marked) - num(o.routed) : 0;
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
  return { stop: 'failed' };
}

module.exports = { nextStep, afterQuestions };
