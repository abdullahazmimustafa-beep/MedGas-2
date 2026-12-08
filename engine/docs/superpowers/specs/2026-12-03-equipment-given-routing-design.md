# MedGas Architect 3.0 — routing on drawings where the engineer has placed the equipment

Date: 2026-12-03. Status: written overnight from the owner's answers (multiple-choice, 2026-12-03 10:12);
not reviewed by him before building because he asked for the finished package on waking. Decisions he made
are marked **[owner]**; decisions made by Claude are marked **[Claude]** so he can check them.

## Intent
The owner judged v2.1's drawings "very bad". Measured against the engineer's own drawings, v2.1 put outlets in
other places (18–54 % of the engineer's outlets matched) and crossed walls 1.4–3.7 × as often. The engineer
(Mohammed Rabee) has agreed to mark, on every drawing before it enters the package: the gas source (plant),
the shafts / risers, the zone valve boxes (AVSU), the terminal-unit blocks, and which outlets each AVSU serves
**[owner]**. The package therefore no longer guesses positions; it must **route the pipes the way the engineer
routes them**, size them from the approved tables, and draw them in his style, on any architect's drawing.

## Goals
1. Read the marked equipment from any drawing (different architects, layers, block names).
2. Learn the engineer's routing and drafting patterns from drawings that already carry his pipes, and turn
   them into general rules (no hospital names, coordinates or block names of one drawing in the rules).
3. Route source → riser → floor main → AVSU → zone branches → terminal units with those rules.
4. Size every segment from the approved flow formulas and pressure-drop tables (existing engine).
5. Draw in the engineer's style: his gas layers and colours, 100 mm bundle in fixed gas order, diameter text
   in his format, line weight growing with diameter (switchable) **[owner]**.
6. A rule book inside the package for the engineer's own rules, applied strictly.
7. An honest test: learn from Royal, Al-Warith, Karbala; test once on Hospital 7, never studied **[owner]**.

## Non-goals
Placing outlets, AVSUs, risers or the source (the engineer marks them). Copying any drawing 1:1.

## Anti-goals (failure even if it "works")
Rules tuned to one hospital; silent violations; a test hospital whose pipes influenced the rules;
claiming "connected" without the exported geometry proving it.

## Decisions
* Test input = the engineer's drawing with **only the pipes removed** (pipe lines, their diameter texts and
  leaders); every block, riser circle and the architecture stay **[owner]**. The zone membership he will mark
  is reproduced from his own network topology (outlet → first AVSU upstream) and written as he would: a closed
  polyline per zone on layer `MG-ZONE` (an outlet belongs to the zone that contains it) **[owner: he marks it;
  Claude: the format]**. A zone label text inside the polygon and beside its AVSU is also accepted.
* A rule that cannot be met is still drawn, with a red marker and the rule id on `MG-CHECK-FAIL` **[owner]**.
* Learned rules live in `config/learned_style.json`, each with its evidence (drawings, sample count, spread);
  the engineer's rules in `rules/engineer-rules.json` override them; unknown or unenforceable engineer rules
  stop the run **[Claude: strict = never ignored]**.
* Builds on v2.1 (grid router, independent verifier, calculation engine) **[Claude]**.

## Approaches considered
| | Approach | Trade-off | Chosen |
|---|---|---|---|
| A | Keep the grid router, replace position inference by marked equipment, and set its preferences from measured patterns (wall-hugging offset, pass-through rooms, crossings, bends, headers) | Reuses tested, verified code; patterns become explicit, inspectable parameters | **yes** |
| B | Template matching: copy route shapes from the nearest similar room in the engineer's drawings | Looks closest on seen drawings; overfits, fails on new architects | no |
| C | Train a learned router (imitation learning) | Not enough labelled drawings (three); unverifiable | no |

## What is left to the builder
Exact cost values (derived from measurements, then checked on the learning drawings only), the equipment
vocabulary (general tokens, learned gas sets per outlet type), and the label placement rule.
