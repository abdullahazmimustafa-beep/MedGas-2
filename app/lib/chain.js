// The automatic run of a project: check -> draw and calculate -> complete connections -> edit file. Each finished job
// says what comes next, or why the chain stops. The chain stops where the engineer has to act: a drawing that needs
// fixing, a run that failed, or the edit file ready for his own corrections (the hand-over).
'use strict';
const num = (v) => (v === null || v === undefined || Number.isNaN(Number(v)) ? null : Number(v));

function nextStep(kind, result, ctx) {
  const c = ctx || {};
  const r = result || {};
  if (c.cancelled) return { stop: 'cancelled' };
  if (kind === 'check') {
    const ch = r.check || {};
    return r.status === 'checked' && ch.ready && !ch.stopped ? { kind: 'draw' } : { stop: 'check_fix' };
  }
  if (kind === 'draw') {
    if (r.status !== 'done') return { stop: 'failed' };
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

module.exports = { nextStep };
