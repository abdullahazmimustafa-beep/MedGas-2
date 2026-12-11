// Test helper (not a test): answers every open legend card of a questions.json the way an engineer would in the app
// (lib/answers.js): accept the app's proposal, else the first point of a riser, else the first option; writes the
// project's answers file and the copy the engine reads.  node answer_legend.js <questions.json> <answers.json> <engine copy>
'use strict';
const fs = require('fs');
const AN = require('../../lib/answers');
const [qf, af, ef] = process.argv.slice(2);
const q = JSON.parse(fs.readFileSync(qf, 'utf8'));
let a = fs.existsSync(af) ? JSON.parse(fs.readFileSync(af, 'utf8')) : AN.emptyAnswers();
for (const c of q.cards) {
  if (c.suggestion && c.suggestion.answers && Object.keys(c.suggestion.answers).length) a = AN.mergeAnswers(a, c, { action: 'all_as_suggested' });
  else {
    const opt = (c.answers || []).find((x) => x.value !== 'none') || (c.answers || [])[0];
    if (opt) a = AN.mergeAnswers(a, c, { action: 'set', values: Object.fromEntries(c.subjects.map((s) => [s.key, opt.value])) });
  }
}
const bad = AN.validateShape(a);
if (bad.length) throw new Error(bad.join('; '));
fs.writeFileSync(af, JSON.stringify(a));
fs.writeFileSync(ef, JSON.stringify(AN.forEngine(a)));
process.stdout.write(JSON.stringify({ cards: q.cards.length }) + '\n');
