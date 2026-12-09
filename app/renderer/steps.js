// The five steps of a MedGas 2 project, in order: the ONE list the interface (stages.js) and the stamp written into
// every output Excel and DXF (runner/job.py) are built from. Each step names the kinds of run that belong to it and,
// for each kind, its English name in the stamp ("<number> <name>", the number is the step's place in this list).
// Loaded as a page script (window.MGSteps), by Node (require) and by the runner, which reads the JSON between the
// two markers below: keep that part plain JSON (double quotes, no comments, no trailing commas). The kinds outside
// the steps (OUTSIDE-JSON) follow the same rule.
'use strict';
(function (root) {
  const STEPS = /*STEPS-JSON*/[
    { "key": "check", "kinds": { "check": "drawing check" } },
    { "key": "questions", "kinds": { "questions": "questions" } },
    { "key": "draw", "kinds": { "draw": "draw and calculate" } },
    { "key": "repair", "kinds": { "repair": "complete connections" } },
    { "key": "edit3", "kinds": { "edit": "edit file", "recalc": "recalculate" } }
  ]/*END-STEPS-JSON*/;
  // Kinds of run OUTSIDE the five steps, with their stamp name (no step number): the calculation-only button. Plain JSON
  // between the markers (the runner reads it); kept off the list's items so that the five steps stay five.
  const OUTSIDE = /*OUTSIDE-JSON*/{ "takeoff": "Calculation only" }/*END-OUTSIDE-JSON*/;
  Object.defineProperty(STEPS, 'outside', { value: OUTSIDE, enumerable: false });
  if (typeof module !== 'undefined' && module.exports) module.exports = STEPS;
  else root.MGSteps = STEPS;
})(typeof window !== 'undefined' ? window : globalThis);
