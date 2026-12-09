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

## Amendment 1 — owner's direction and decisions, 2026-12-09 (evening)
The button is built for the future input: an **organised drawing**, every pipe on its own layer that carries the
gas name, its colour and the diameter. Today's hospitals are not organised this way; they test the calculation,
they are not the acceptance standard for reading. Consequences:
- No rule exists to rescue a disorganised drawing. What does not meet the convention is a listed deviation with
  its place. Gap healing is limited to drafting tolerance (ends that miss by centimetres), never metres.
- **Diameter:** from the layer name first; a size text beside the pipe is used when the layer gives none; when
  both exist and differ, a question, neither is used until answered.
- **Layer names are the engineer's own.** The application proposes gas and diameter for each candidate layer
  (from its name, colour and what its lines touch) and asks once in a confirmation table; answers are kept for
  later projects. A layer not confirmed is excluded and listed, never calculated.
- **A drawing that deviates:** calculate what is sound, exclude what deviates, and say so. The summary sheet
  states first whether the result is COMPLETE or INCOMPLETE, with the number of units and metres of pipe left
  out. A path verdict (within limit) is given only for a path whose every part was read; otherwise it is
  "not judged".
- Flow still needs the terminal units, valve boxes and source in the drawing; their meaning comes from the block
  table the engineer supplies (separate design), until then from the confirmation of symbols.

## Amendment 2 — independent review of bdeccae (2026-12-09)
Evidence in the development log outside the repository. Findings to correct before any export work:
1. Gas identity by layer name alone is not enough: lines of one gas drawn on another gas's layer in the first
   gas's colour were calculated under the wrong gas. General rule: where a line's own colour equals another gas
   layer's colour, or the size texts of gas A sit on pipes of layer B, the gas of those lines is a conflict:
   asked, and blocked until answered.
2. No "within limit" verdict when units entered virtually, are unconnected, or pipe is isolated on that gas.
3. Every terminal symbol ends as exactly one of: unit on the network, unit unconnected (listed), or listed as
   not a unit with its reason. None disappears.
4. Candidate gas layers are found without requiring valve boxes: line ends at units, riser marks and plant count.
5. A size text is ambiguous relative to its own distance from the nearest pipe, not by a fixed tie margin; a
   written size narrower than both neighbours along a path is listed.
6. An estimated diameter is never smaller than the largest written diameter downstream of it.
7. No source proven: candidates are trunk ends that feed nothing; asked by picture or click; flows of groups and
   floors, which do not depend on the source, are still exported.
Thresholds in config carry their evidence (drawings, n, spread) or are marked "provisional, unproven".
Vocabulary that names blocks of particular drawings moves to a learned-symbols file filled by confirmation, not
shipped defaults; the reader must work without it by asking.
