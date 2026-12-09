# Calculation-only button ("takeoff") — design, 2026-12-09

## Intent
The engineer loads a hospital drawing whose medical-gas pipes are already drawn in full (one layer and colour per
gas). The application draws nothing and changes nothing: it reads the network, calculates flow rate and pressure
drop, and exports one Excel workbook. Owner's order of 2026-12-09; first of two additions (the second, corridor
routing from a block list, is a separate design).

## Goals
- A home-page button, independent of the five project steps.
- Diameters written on the pipes are used for the pressure calculation and take priority.
- The application also calculates its own diameters, compares, and only alerts the engineer, through picture
  questions ("this pipe is written 15 mm, the calculation gives 22 mm"). His answer decides.
- Calculation follows the rules already in the application's engine (HTM 02-01 tables and the approved rules in
  `engine/medgas_architect/legacy/medgas`, engineer sizing rules in `rules/`). One copy of tables and formulas.
- Never silently wrong: a gap, an isolated pipe, an unreadable diameter or an undecided layer is a question or a
  listed item, never a guess and never a zero.

## Non-goals
Drawing or changing pipes; routing; the corridor/block-placement feature; a Windows build; any change to the
calculation rules or to the engine bundles.

## Anti-goals
Fitting the reader to the four hospitals used to test it; a second copy of tables or formulas; modifying the input.

## Approaches
1. **New helper bundle `medgas-takeoff` that imports the engine (chosen).** Reader ported from the proven
   drawing-to-Excel reader of the reference package v1.27 (it reads units, valve boxes, per-gas pipe graphs, risers,
   source and size labels on Royal, Karbala, MGS and the Korean centre). Calculation calls the engine's own
   approved-rule, pressure and sizing functions. Same pattern as medgas-recalc and medgas-repair.
2. Adapt the drawn network into the engine's `Network` and call `calculate()` unchanged. Rejected: that model is
   one shared route with gas sets and one riser per floor, while an engineer's drawing has a separate line and
   riser per gas; and it has no notion of a diameter fixed by the drawing.
3. Extend medgas-recalc. Rejected: recalc depends on a run folder and marker layers the application wrote.

## Design
- Input: DXF, drawing unit chosen by the engineer (always asked), optional answers file.
- Stages: read (units, boxes, per-gas pipe trees, risers, source, size labels) → confirm layer-to-gas table →
  connectivity per gas from source to every unit → sections → flow per section (approved formulas, n per valve-box
  group and department) → design length (drawn + 10 % + 5 m per floor + unit drop, rounded up) → computed
  diameters (engine sizing) → pressure drop with the written diameter where one is read, else the computed one
  marked ESTIMATED → comparison → workbook and questions.
- Provenance of every value: read / calculated / inferred / needs the engineer.
- A size label that could belong to two pipes is a question, not a guess. A pipe with no label is ESTIMATED.
- Department of a group is inferred from room text and block evidence and is always shown for confirmation.
- Output: `<name> - calculation.xlsx` (sheets: Summary, Flow, one pressure sheet per gas with written / computed /
  difference columns, Items to check, Audit), `takeoff.json`, `questions.json` with picture crops. The input
  drawing is never written.
- Deterministic: same drawing, unit, answers and versions give identical results; tested by an independent re-run.

## Left to the builder
Module boundaries inside the bundle; the tolerance values (kept in one config file with their evidence).

## Verification limits
Reference workbooks exist for Royal, Karbala and Al-Warith. Agreement with them is evidence, not proof: the
engineer's workbooks contain known slips. Hospital 7 stays held out and is run once, frozen.
