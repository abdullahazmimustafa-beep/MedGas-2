// The five steps of a MedGas 2 project, in order: the ONE list the interface (stages.js) and the stamp written into
// every output Excel and DXF (runner/job.py) are built from. Each step names the kinds of run that belong to it and,
// for each kind, its English name in the stamp ("<number> <name>", the number is the step's place in this list).
// Loaded as a page script (window.MGSteps), by Node (require) and by the runner, which reads the JSON between the
// two markers below: keep that part plain JSON (double quotes, no comments, no trailing commas).
'use strict';
(function (root) {
  const STEPS = /*STEPS-JSON*/[
    { "key": "check", "kinds": { "check": "drawing check" } },
    { "key": "questions", "kinds": { "questions": "questions" } },
    { "key": "draw", "kinds": { "draw": "draw and calculate" } },
    { "key": "repair", "kinds": { "repair": "complete connections" } },
    { "key": "edit3", "kinds": { "edit": "edit file", "recalc": "recalculate" } }
  ]/*END-STEPS-JSON*/;
  if (typeof module !== 'undefined' && module.exports) module.exports = STEPS;
  else root.MGSteps = STEPS;
})(typeof window !== 'undefined' ? window : globalThis);
