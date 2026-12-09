# Engineer rule book (strict)

`engineer-rules.json` holds the engineer's own rules for drawing and routing medical-gas pipes. The package
applies them **strictly**: a rule is either applied exactly, and checked on the drawing where the drawing can
show it, or the run stops before anything is read. Nothing is skipped silently.

## How a new rule gets in
1. **The engineer states the rule** in his own words, in any language. That text goes in `statement`
   unchanged (an English rendering may go in `statement_en`). Record who, when and how in `source`.
2. **Its machine form** is one of the supported `type`s below with its `params`. The person entering the rule
   (Abody, or Claude on his behalf) picks the type that says exactly what the statement says. If none does,
   enter the rule with `"status": "draft"`: it is listed in the Excel sheet but not applied, and the package
   must gain a new type (see the end) before it can be made active.
3. **Status** `active` applies it; `draft` lists it only; `retired` keeps it for history.
4. Run the package. The Excel sheet **Engineer rules** lists every rule with its check result; `rules-report.json`
   has the details; a violation is drawn as a red circle with the rule id on layer `MG-CHECK-FAIL`.

## What stops a run
* an active rule of a type this version does not support;
* a missing, unknown or invalid parameter (e.g. `min_m` not below `max_m`);
* two rules with the same id; two active rules of a single-valued type that disagree;
* a file that is not valid JSON or lacks `"format": "medgas-engineer-rules/1"`.
The run writes `STOPPED.md` naming the rule and the reason.

## Precedence
Engineer rules > learned style (`medgas_architect/config/learned_style.json`, measured on his drawings) >
package defaults. Calculation rules he approved (flow formulas, pressure limits, 5 m per floor, +10 % length, drop heights) are
built into the calculation engine. Starting and minimum diameters are `sizing.*` rules here (2026-12-05) and
replace the engine's per-gas minimum for the gases they name.

## Supported types (v3.1)
| type | required params | optional params | what it changes | how it is checked |
|---|---|---|---|---|
| `check.verifier` | `check` | — | names an existing independent check that enforces the rule | that check must have no FAIL |
| `drawing.bundle_spacing_m` | `value` | — | spacing between parallel gases | exported spacing |
| `drawing.gas_layer` | `gas`, `layer` | `color` | layer (and colour) of a gas | exported layer |
| `drawing.label` | — | `layer`, `text_height_m`, `font` | diameter label layer / height / font | exported labels |
| `drawing.lineweight_by_diameter` | `enabled` | — | line weight grows with diameter | exported lineweights |
| `route.forbidden_rooms` | `room_text_regex` | — | rooms whose name matches are closed to pipes | no pipe inside such a room (each crossing marked) |
| `route.max_wall_crossings_per_100m` | `value` | — | a wall crossing costs more until met | wall crossings per 100 m of pipe on each floor <= value |
| `route.room_cost` | `room_text_regex`, `factor` | — | routing through rooms whose name matches costs factor x | not checkable on the drawing (preference) |
| `route.wall_offset` | `min_m`, `max_m` | `min_share` | router keeps runs between min_m and max_m from the wall they follow (every space) | share of pipe length within the band >= min_share (default 0.6) |
| `terminal.drop_m` | `value` | — | length of the drop in front of a wall unit | exported drops |
| `route.forbidden_fixtures` | `block_name_regex` | `clearance_m` | the plan box of fixture blocks whose name matches (basins, sinks) is closed to pipes | no pipe sample over such a fixture |
| `sizing.start_diameter` | `gas`, `diameter_mm` | — | smallest tube of the gas; replaces the calculation engine's minimum for that gas | no section below it |
| `sizing.min_diameter` | `gas` (one or a list), `diameter_mm` | `section` (`any`/`tail`/`not_tail`/`main`), `departments`, `units_gt`, `theatres_gt`, `tail_length_gt_m`, `path_length_gt_m`, `hospital_beds_gt`, `hospital_beds_ge`, `expected_max_mm` | a section meeting every condition is never smaller; pressure sizing may still enlarge it | sections the rule governs; larger than `expected_max_mm` is REVIEW |
| `terminal.theatre_pendants` | `pendant_block_regex`, `surgeon_regex`, `anaesthetist_regex`, `default`, `specialities` | — | gases and outlet counts of pendants in operating theatres by speciality (room name) and role (block name) | pendants read; flagged ones and gases without a riser are REVIEW |
| `check.gas_companion` | `gas`, `requires` | — | nothing | every unit with `gas` also has `requires` |
| `check.gas_rooms` | `gas`, `strict` | `room_text_regex`, `departments` | nothing | units with the gas stand in the named rooms / departments (`strict`: FAIL, else REVIEW; unnamed room: UNVERIFIED) |
| `note.design` | — | `topic` | nothing: an installation, coordination or method rule a plan cannot show | listed as NOT CHECKABLE for the engineer and the site |

### Sizing rules (v3.1)
* `tail` = the section that ends at a terminal unit (to the first split); `main` = the sections that carry every
  terminal of the gas; `units` = counting units downstream (a theatre counts once whatever its pendants);
  `theatres` = theatres downstream; `path_length` = design length from the source to the farthest terminal through
  the section.
* Hospital size comes from `"hospital_beds"` in the project file. Without it the package counts the marked units
  outside theatres and labels the figure an ESTIMATE in `calculation.json`.
* Every size is a minimum. The HTM 02-01 pressure sizing enlarges what needs it (ENG-032), and a section is never
  narrower than a section it feeds.
* An optional `"interpretation"` key records how a statement was turned into its machine form and what still needs
  the engineer's word. It is documentation: the package does not read it.
| `terminal.gases` | `block_name_regex`, `gases` | — | gases of terminal units whose block name matches | terminals read with these gases |

## Example entries
```json
{"id": "ENG-010", "status": "active",
  "statement": "لا تمر الأنابيب فوق غرف الكهرباء",
  "statement_en": "Pipes never pass over electrical rooms.",
  "source": {"by": "Mohammed Rabee", "date": "2026-12-05", "channel": "WhatsApp"},
  "type": "route.forbidden_rooms", "params": {"room_text_regex": "ELEC|SMDB|MDB|كهرباء"}}

{"id": "ENG-011", "status": "active",
  "statement": "الخط الرئيسي يبعد عن الجدار بين 60 و100 سم",
  "type": "route.wall_offset", "params": {"min_m": 0.6, "max_m": 1.0, "min_share": 0.7}}
```

## Adding a new rule type (developers)
1. Add the type to `SUPPORTED` in `medgas_architect/rules/book.py` with validators for its parameters.
2. Apply it where it acts (`RuleBook.apply_prefs` / `apply_style`, or the reader/planner) and check it in
   `medgas_architect/rules/checks.py` when the drawing can show it.
3. Add a test in `tests/test_v3_rules.py` that fails without the change, then bump the version.
