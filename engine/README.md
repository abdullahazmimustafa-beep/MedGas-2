# MedGas Architect v5.2.1

Review build for MedGas 2 alpha.10. All deliverables require engineering review.
Keep the original drawing. Review every assumption, unresolved service, source boundary, unjudged loss and
reported crossing in the new output. A connected service does not imply compliant routing or pressure.
Use Recalc 0.3.1 to review edits. The experimental normalizer is outside the runtime and has no authority
to change an input, system schedule, opening, route or calculation.


**New in 5.1 (2026-12-11):** an optional visual reading of each floor by an engineering agent gives proposals the
engineer confirms on the cards (corridors and corridor areas, the riser point, block identity); what the router cannot
reach after a run is asked again as new cards (riser, valve box, way into a room); grid axes are no longer walls. See
CHANGELOG.md (5.1).

# MedGas Architect v5.0

**New in 5.0 (2026-12-11): the legend mode.** A drawing as received (no marks): the engine recognises or proposes the
engineer's standard blocks (`medgas_architect/legend/`), asks picture questions, routes the bundle in confirmed
corridors only and enters each room by its door, checks every block service by service and says COMPLETE or INCOMPLETE
first. `python -m medgas_architect.pipeline IN.dxf OUT --unit m --legend --answers ANSWERS.json`. See CHANGELOG.md (5.0)
for what each part does and what is unproven: no drawing prepared with the legend exists yet.

# MedGas Architect v3.1

**New in 3.1 (2026-12-05):** the engineer's written rules are in the rule book and applied strictly: closed
spaces and fixtures, starting and minimum diameters, theatre pendant gases, gas presence checks
(`rules/engineer-rules.json` ENG-010..110, `reports/V31_RULES.md`).

**What changed:** the engineer now marks the source, risers, AVSUs, terminal units and the AVSU groups on the
drawing (`docs/INPUT_CONVENTIONS.md`). The package no longer guesses positions: it routes, sizes and draws the
pipes the way he does, on any architect's drawing, and applies his own rules strictly (`rules/`).

**Applications** call one function, `medgas_architect.api.run_job` (`docs/APP_INTEGRATION.md`).

## Quick start
```sh
python -m pip install -r requirements.txt
python -m pytest -q tests                                   # 256 tests
python -m medgas_architect.pipeline DRAWING.dxf OUT --unit m --equipment --cache CACHE
```
Outputs in OUT: `<name>-MGA.dxf` (pipes on the engineer's gas layers, diameter labels, red markers on
`MG-CHECK-FAIL`), `<name>-MGA.xlsx` (with the sheet "Engineer rules"), `equipment.json` (what was read and what
could not be), `plan.json`, `network.json`, `calculation.json`, `validation.json`, `independent-verification.json`,
`rules-report.json`.

## What v3.0 does
1. **Reads the marked equipment** with general vocabulary (no single drawing's names): terminal units and AVSUs
   on gas layers (gas layers named in any language, e.g. `+MEDİKAL GAZ O2 HATTI`), riser circles per floor, plant
   items, `MG-ZONE` groups (overlapping rings allowed). What cannot be read is reported.
   Floors and walls are read wherever the architect drew them: at the top level or inside inserted plan blocks;
   stacked plans joined by a stray line are split between their titles; a titled tower floor smaller than the
   podium is still a floor.
2. **Routes like the engineer**, with rules measured on three of his drawings (`reports/V3_PATTERNS.md`,
   `medgas_architect/config/learned_style.json`, every number with its evidence): runs ~0.55–1.15 m from the wall
   they follow, in rooms as well as corridors; walls crossed sparingly; each gas drops into its unit
   perpendicular to the wall from the room side; a header in front of a row of units.
3. **Sizes** every section with the approved formulas and tables (unchanged calculation engine).
4. **Draws in his style:** his gas layers and colours, 0.10 m bundle, MULTILEADER diameter labels
   (`O2    12 mm`, Arial Narrow 0.09 m on "Copper pipe size text"), line weight growing with the diameter.
5. **Applies his rules strictly** (`rules/engineer-rules.json`, guide `rules/README.md`): applied exactly or the
   run stops; violations drawn in red and listed in Excel.
6. **Checks independently** (unchanged verifier: connection to the source, gas sets, AVSU isolation, walls).

Results and the honest test (learn on Royal, Al-Warith, Karbala; test on Hospital 7): `reports/V3_RESULTS.md`.
The first Hospital 7 run (configuration frozen before it was opened) failed on reading the drawing; its result is
kept in the report. The general reading rules it exposed were then fixed and tested on all drawings, so the second
Hospital 7 result is **no longer an unseen test**.
Claude Code setup for this repository: `CLAUDE.md`, `.claude/` (hooks, skills, auditor), `.mcp.json`.

## History: v2.1

Built on **MedGas Architect v2.0** (itself built on v1.0). 2.1 is a repair release: 33 fixes, each from a failure
demonstrated on Royal, Al-Warith, Karbala (Al-Amin) or Hospital 7 (MUSIL 600 BHU), each with a test
(`reports/V21_FIXES.md`). Results on the four hospitals: `reports/V21_RESULTS.md`; comparison images Mohammed vs
package per floor: `outputs/<hospital>/`.

**None of the four hospitals is unseen**: all were used to find the failures. The results show the fixes work on
those drawings, not that they generalise. Run a new hospital before trusting a number.

## What changed in 2.1 (main groups)
1. **Reading drawings**: room names carried inside annotation-tag blocks; floor titles and sheet frames are not
   rooms; the space between the building and the sheet frame is outside; `OR` is a conjunction inside a phrase;
   multilingual "not a patient position" veto; ceiling pendants are not columns.
2. **Live agent** (`--agent anthropic`, `MEDGAS_AGENT_MODEL`): reply contract, batching, retries, room-category
   prompt; policy: `high` confidence → confirmed, labelled `confirmed_by: agent`; lower → proposed.
3. **Floor alignment** as a graph over all floors: columns → labelled grid axes (`grid_axis_layer_vocabulary`) →
   vertical cores → unique footprint → distinct wall pattern; consensus of agreeing links. Floors that cannot be
   aligned get no riser and an open P-ALIGN question (never a guessed riser).
4. **Missing source / riser**: PROVISIONAL source at the riser foot; provisional riser at a circulation point
   common to the served floors. Both labelled; the plant-to-riser loss is not included.
5. **Routing**: partition walls inside the building crossable at a cost (structure stays hard); AVSU never on a
   trunk or riser cell; riser out of enclosed pockets.
6. **Checking**: verifier uses exported per-gas ports; mixed prohibited cells UNVERIFIED; a source at the riser foot
   feeds the riser (validator and verifier); "not calculated" instead of "false".
7. **Large drawings**: streamed DXF reading, memory release during export, `--resume-from plan|export`.

Not production-ready. Engineering approval stays with the qualified engineer.

## History: v2.0
### What changed in 2.0 (evidence in `reports/`)
1. **Independent verifier** (`medgas_architect/verify/independent.py`): rebuilds the building from the original
   vector geometry with Shapely and reads the network only from the exported DXF. PASS / FAIL / UNVERIFIED per item.
   The v1.0 validator re-used the router's own raster classification, so it could not see a space the router had
   mis-classified. Written to `independent-verification.json` on every run.
2. **AVSU isolation fixed at the source** (network ownership on the routing grid). On Royal the virtual valve
   closure went from **10/51 to 51/51**. Cause: every network's cells were cheaper for every later path, so branches
   merged with other zones and with the backbone away from their AVSU; AVSUs could share a point; a later backbone
   could start at another zone's AVSU.
3. **Exterior spaces**: labels such as roof / terrace / court make a region `exterior` (impassable). On Royal a
   1,369 m² "Roof" had been an ordinary passable room. Car-park-type labels are a cost and an UNVERIFIED item, never
   a hard block.
4. Exported DXF now carries one isolation valve per gas at each AVSU (`MGA-VALVE`).

Cost of (2): the Royal network is longer (centre line 1,137 → 1,546 m; O2 design length 1,582 → 2,035 m) because
networks no longer share runs. See `reports/V2_RESULTS.md`.

Not production-ready. Engineering approval stays with the qualified engineer.


A hospital medical-gas design engine. It reads an architectural DXF, works out the building and its demand,
plans a hierarchical network, generates the pipes and calculates flow and pressure drop. It then checks the
result independently and writes a new DXF and one Excel workbook.

**Status: development release.** The engineering approval stays with the qualified engineer. Every output
is labelled PROVISIONAL until the engineer approves the programme, the source and the riser.

## Install

```sh
python3.12 -m venv .venv && source .venv/bin/activate
python -m pip install -r requirements.txt          # pinned production + test dependencies
# experiments only: python -m pip install -r requirements-experimental.txt
```

## Run

```sh
# the whole workflow (the input is never modified; everything is written to OUT)
python -m medgas_architect.pipeline ARCH.dxf OUT --unit m --project project.json --decisions agent-decisions.json

# understanding only (no pipes): diagnostic maps + demand registry + grouped questions
python -m medgas_architect.pipeline ARCH.dxf OUT --unit m --stop-after understand

# with a live agent (needs ANTHROPIC_API_KEY in the environment, never in a file; MEDGAS_AGENT_MODEL e.g. claude-opus-5-5)
python -m medgas_architect.pipeline ARCH.dxf OUT --unit m --agent anthropic

# 2.1: re-plan with the saved understanding, or re-check after the DXF was written
python -m medgas_architect.pipeline ARCH.dxf OUT --unit m --project project.json --resume-from plan
```

`--unit` is checked against the drawing (door/furniture sizes). The run stops if they disagree. Without a
provider, agent requests are written to `OUT/agent-requests/`. Answers recorded in the decisions file are
replayed (see AGENT_CONTRACT.md).

### project.json (project data, never inside the package)

```json
{"programme": {"approved": true, "source": "engineer, date", "by_department": {"ward": ["O2","MA4","VAC"]}},
 "source": {"floor": "F3", "xy": [109.0, 14.0]},
 "riser": {"xy_ref": [147.3, 13.2]},
 "room_label_departments": {"OPR": "theatre"},
 "family_decisions": {"Some bed block": {"role": "patient_bed", "decided_by": "engineer", "why": "..."}},
 "circuits": {"O2": [{"id": "O2-A", "departments": ["critical", "theatre"]}, {"id": "O2-B", "departments": ["ward"]}]},
 "max_zone_positions": 16, "zone_link_m": 30, "gas_spacing_m": 0.10,
 "routing_preferences": {"cost_bend": 6, "cost_wall_cross": 8}}
```

## Outputs

| File | Content |
|---|---|
| `preflight.json` | (2.1) drawing profile before reading: texts, texts inside blocks, room names from tags, named-region share, warnings |
| `understanding.json`, `demand-registry.json` | floors, rooms, symbol families, every demand with status, evidence and reasons, grouped questions |
| `maps/understanding-*.png` | diagnostic maps before routing |
| `plan.json`, `maps/plan-*.png` | source, riser, zones/AVSUs, circuits, unresolved planning decisions |
| `network.json`, `calculation.json` | centre-line network, sections, flows, diameters, path losses |
| `<name>-MGA.dxf` | the architectural drawing plus the network on `MGA-*` layers |
| `<name>-MGA.xlsx` | Summary, Flow, Pressure-<gas>, Sections, Demand, Audit |
| `validation.json` | the v1.0 validator (kept): status per demand, raster violations, Excel/DXF consistency |
| `independent-verification.json` | the v2.0 verifier: verdict, PASS/FAIL/UNVERIFIED per check, coverage (what is not checked) |

## Tests

```sh
python -m pytest -q tests                                  # 87 tests: understanding, planning, generation, verifier cases, mutants, properties
python -m pytest -q medgas_architect/legacy/medgas_tests   # reused v1.6 calculation tests
```

## Documents

ARCHITECTURE.md · KNOWLEDGE.md · ENGINEERING_ROUTING_PATTERNS.md (+ config/routing_patterns.json) ·
AGENT_CONTRACT.md · COMPONENTS.md · reports/ (V21_FIXES, V21_RESULTS, V2_RESULTS, VALIDATOR_AUDIT, ADOPTION_DECISIONS, READINESS_v2.0, UNRESOLVED_ISSUES, EXPERIMENTS_PREREGISTERED, FREEZE.json) · DEVELOPMENT_CHECKPOINT.md

Comparison images: `experiments/v2/compare_hospital.py GAS.dxf CACHE OUT "Label=RUN" …`. Reproduce v2.0 evidence: `experiments/v2/` (compare_three_way.py, e1_resolution.py, e3_corridor_medial_axis.py, e4_fingerprint.py).
