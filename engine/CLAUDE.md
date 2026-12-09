# MedGas Architect — working rules for Claude

Medical-gas design for hospital drawings (DXF): read the drawing, route the pipes, size them, draw them in the
engineer's style, and check everything independently. Owner: Abody; engineer: Mohammed Rabee.

## Standing rules (agreed with the owner; apply to every change)
1. **General, never fitted to one hospital.** No hospital name, coordinate, block or layer name of one drawing in
   code, config or defaults. Learn patterns from drawings; turn them into general rules with their evidence
   (drawings, n, spread). Test a rule on a drawing that did not shape it whenever one exists.
2. **Separate** general logic / configurable settings (`medgas_architect/config/`, `rules/`) / the current drawing's data.
3. **Never modify an input drawing**; outputs go to a new file. (A hook blocks edits to *.dxf / *.dwg.)
4. **Keep kinds of knowledge apart:** read from the drawing / computed by formula / inferred / needs the engineer.
   Unknown is not zero; estimated is not confirmed.
5. **Check units, scale and floor extent** before measuring. Treat names and colours as evidence of varying strength;
   show conflicts instead of guessing.
6. **Connection is topology, not a visual crossing.** If a path or proof is impossible, name the part and the reason.
7. **Every formula, factor and table has a source, version, units and scope** (calculation engine: approved rules).
8. **Deterministic:** same input + config + version ⇒ identical routes, quantities and calculations (test it by an
   independent re-run). Say which steps still rely on a model.
9. **Fix root causes** with a failing test first (superpowers TDD / systematic-debugging); re-test a case that was right.
10. **Reviewable outputs:** Excel shows results and units, notes only what changes understanding or needs action;
    DXF additions are distinguishable and traceable (XDATA `MEDGAS`, layers).
11. **Reviews:** impactful errors first, each with evidence, effect and fix; separate optional improvements.
12. **English** for code, comments, file names, docs and tests. Answer the owner in Arabic.

## Engineer rules are strict
`rules/engineer-rules.json` (guide: `rules/README.md`). An active rule is applied exactly or the run stops;
violations are drawn red on `MG-CHECK-FAIL` and listed in the Excel sheet "Engineer rules". Use the
`add-engineer-rule` skill to enter a new one.
His rules of 2026-12-05 are in the book (ENG-010..110): closed spaces and fixtures, starting and minimum diameters
(`sizing.*`, minimums under the HTM pressure sizing), theatre pendant gases, gas presence checks, and `note.design`
for what a plan cannot show. Never soften one to make a drawing pass: a breach is drawn red and reported.
Where a statement leaves a gap, the entry's `interpretation` says what was assumed and it is listed for him.

## Evaluation discipline
Learning drawings: Royal, Al-Warith, Karbala. Held-out: Hospital 7 (MUSIL) — do not study its pipes; run it only
with a frozen configuration. Score with `experiments/v3/agreement.py`; images with `experiments/v3/compare.py`.

## Commands
- Tests: `python -m pytest -q tests` (fast v3 subset: `python -m pytest -q tests/test_v3_*.py`)
- Run on a marked drawing: `python -m medgas_architect.pipeline IN.dxf OUT --unit m|cm|mm --equipment --cache CACHE`
- Re-route after a change, reusing the understanding: add `--resume-from plan`
- Build a test input from an engineer drawing: `python experiments/v3/make_inputs.py GAS.dxf UNIT OUT_PREFIX`
