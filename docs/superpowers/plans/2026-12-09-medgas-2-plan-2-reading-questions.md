# MedGas 2, plan 2: reading questions and answers — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A drawing loaded without any preparation is read by Python and the agent, the engineer answers the
focused picture cards (symbols, room departments, unnamed rooms, rooms a pipe crosses), and the draw uses his answers.

**Architecture:** The engine source (medgas-architect 3.3) moves into this repository as `engine/` and becomes
4.0. It gains an answers file, region-level overrides, the picture task from the trial, and a question builder
implementing spec 6.1. The runner gets a `questions` job; the app gets a questions page and two chain stops
(reading cards before the draw, crossing cards after the first draw). Placement of source, riser, valve boxes and
zones is plan 3; until then a drawing without the engineer's marks uses the engine's automatic planning.

**Tech Stack:** Python 3.13 (ezdxf, shapely, numpy, scipy, matplotlib, jsonschema, pytest, hypothesis), Electron, Node test runner.

**Spec:** `docs/superpowers/specs/2026-12-08-medgas-2-design.md` (sections 5, 6, 6.1, 8.1, 8.4, 8.6, 9). Trial: `experiments/agent-trial/RESULTS.md`.

## Global Constraints

- English for code, file names, docs and tests; Arabic is the source language of interface text (`i18n.js` holds English).
- No hospital name, coordinate or saved result in any rule, prompt, threshold or test fixture. Tests use `engine/tests/synthetic.py`.
- Thresholds live in `engine/medgas_architect/config/questions.json`: picture confidence `0.8`, regions per picture `40`, minimum region area `4.0` m².
- Same drawing + same `answers.json` + same versions ⇒ identical engineering results (spec G8). Agent replies are cached and replayed (spec 8.4).
- Everything runs without an API key; then no card has a suggestion (spec 8.6).
- A drawing prepared by the first application's rules keeps giving the 3.3 result (spec 9, regression).
- The agent never touches sizing, flow or pressure.
- Original drawing never modified. Bundles never overwritten: a changed engine is a new version number.
- No Windows build (owner, 2026-12-08).

## Review Focus

1. The drawing is changed and re-loaded: region ids can shift, so a stored room answer could land on another room. Each region answer stores a signature (floor, rounded centroid in metres, label); an answer whose signature no longer matches is listed as "no longer matches the drawing" and not applied. Test in Task 2.
2. A crossing card with dozens of rooms: the engineer must be able to accept all suggestions at once and click exceptions. Test in Task 6.
3. No API key: cards are produced without suggestions and the count is reported. Test in Task 4.
4. An agent reply naming a region not asked, a kind outside the list, or a confidence outside 0..1: rejected and logged, never applied. Test in Task 3.
5. A marked drawing (old rules) gets no card it already answers and the same engineering result as 3.3. Test in Task 7.

---

### Task 1: Engine source in the repository, version 4.0, reproducible bundle

**Files:**
- Create: `engine/` = `MedGas-Architect-v3.3/` without `experiments/` and `.claude/` (source: the owner's `Claude fable model/MedGas-Architect-v3.3.zip`)
- Modify: `engine/VERSION` → `4.0`, `engine/medgas_architect/__init__.py` version, `engine/CHANGELOG.md` (new 4.0 heading)
- Create: `engine/tools/build_bundle.py`, `engine/tests/test_v40_bundle.py`

**Interfaces:**
- Produces: `build_bundle(src: Path, out_zip: Path) -> str` (returns sha256). Bundle layout identical to `bundles/medgas-architect-v3.3.zip`: top folder `medgas-architect-v<version>/` holding `medgas_architect/`, `rules/`, `docs/`, the top-level `*.md`, `VERSION`, `requirements.txt`; no `tests/`, no `__pycache__`.

- [ ] **Step 1: Copy the source and run its suite.** `python -m pytest engine/tests -q` → Expected: `313 passed`.
- [ ] **Step 2: Write the failing tests**

```python
def test_bundle_layout_matches_the_runtime_bundle(tmp_path):
    sha = build_bundle(ENGINE, tmp_path / "b.zip")
    names = zipfile.ZipFile(tmp_path / "b.zip").namelist()
    assert all(n.startswith("medgas-architect-v4.0/") for n in names)
    assert "medgas-architect-v4.0/medgas_architect/api.py" in names
    assert not [n for n in names if "/tests/" in n or "__pycache__" in n or "/experiments/" in n]

def test_bundle_is_reproducible(tmp_path):
    assert build_bundle(ENGINE, tmp_path / "a.zip") == build_bundle(ENGINE, tmp_path / "b.zip")
```

- [ ] **Step 3: Run** → FAIL (no `build_bundle`). **Step 4: Implement** (sorted entries, fixed timestamp 1980-01-01, fixed permissions). **Step 5: Run the whole engine suite** → `315 passed`.
- [ ] **Step 6: Commit** `engine: medgas-architect source as 4.0-dev, reproducible bundle builder`.

### Task 2: Answers file and region overrides in the engine

**Files:**
- Create: `engine/medgas_architect/answers.py`, `engine/medgas_architect/config/answers-1.0.schema.json`, `engine/tests/test_v40_answers.py`
- Modify: `engine/medgas_architect/understand/engine.py` (apply region overrides after `interpret_rooms`, before families and demands), `engine/medgas_architect/api.py` (`run_job(..., answers_file=None)`)

**Interfaces:**
- `answers.json` 1.0:
  `{"format": "medgas-answers/1.0", "symbols": {family: role}, "labels": {label: department|"non_clinical"|"prohibited"|"corridor"},
    "regions": [{"floor": id, "region": id, "signature": {"floor_name": str, "centroid_m": [x, y], "label": str}, "kind": kind, "by": "engineer"|"agent"}],
    "crossing": [{"floor": id, "region": id, "signature": {...}, "pass": bool, "by": ...}]}`
  Allowed roles: the engine's symbol roles plus `furniture`, `not_a_medical_gas_element`. Allowed kinds: departments of `understand/demand.py` plus `corridor`, `prohibited`, `non_clinical`, `exterior`.
- `load_answers(path) -> dict` (schema-validated; raises `AnswersError` with the failing path).
- `to_project(answers, project) -> dict`: `symbols` → `family_decisions`, `labels` → `room_label_departments`, `regions` + `crossing` → `region_overrides` = `{floor: {region: {"kind": k, "signature": sig, "by": b}}}`; `crossing.pass == False` → kind `prohibited`; `True` → kind `corridor` unless the region already has a clinical kind.
- `apply_region_overrides(spaces, overrides, f) -> list[dict]` mutates region kind/department and returns orphans `[{"floor", "region", "why"}]` (region missing, or signature centroid more than 0.5 m away, or label differs).
- `understanding.json` gains `"answers": {"applied": n, "orphans": [...]}`.

- [ ] **Step 1: Write the failing tests** (synthetic floor from `make_floor(path, {"rooms_per_side": 3})`):
  - `test_region_override_settles_an_unnamed_room`: a bed in a room whose label is removed is `unresolved`; with a `regions` answer `ward` it becomes `proposed` or `confirmed_required`, department `ward`.
  - `test_prohibited_region_blocks_the_route`: with the room between the bed and the corridor answered `crossing.pass=false`, no network edge's sampled points fall in that region.
  - `test_orphan_answer_is_reported_not_applied`: an answer whose signature centroid is moved 2 m is listed in `orphans` and the region keeps its kind.
  - `test_label_and_symbol_answers_reach_the_engine`: `to_project` output gives `family_decisions` and `room_label_departments` equal to the answers.
  - `test_invalid_answers_file_stops_with_its_path`: kind `spaceship` → `AnswersError` naming `regions[0].kind`.
- [ ] **Step 2: Run** → FAIL. **Step 3: Implement.** **Step 4: Run engine suite** → all pass.
- [ ] **Step 5: Commit** `engine 4.0: answers file and region overrides`.

### Task 3: Picture task in the engine

**Files:**
- Create: `engine/medgas_architect/understand/region_pictures.py`, `engine/tests/test_v40_region_pictures.py`
- Modify: `engine/medgas_architect/understand/engine.py`, `engine/medgas_architect/agent/schema/agent-contract-1.0.json` (task `region_kind`), `engine/medgas_architect/config/questions.json` (create)

**Interfaces:**
- Consumes: `Exchange.ask(task, prompt, request, known_refs)` and `remember/recall` (existing); trial code `experiments/agent-trial/render_floor.py` (`make_tiles`, `render`) and `ask_agent.py` (`PROMPT`, `validate_reply`) are ported, not imported.
- Produces: `picture_requests(state, region_ids_by_floor, out_dir) -> list[(request, index)]`; `apply_picture_answers(spaces, accepted, threshold) -> dict[(floor, region), answer]`. Called in `understand` for unnamed regions (area ≥ 4 m²) holding unsettled positions; also callable later for crossed regions (Task 4). Confident answers (≥ 0.8, kind ≠ unknown) become region overrides `by: "agent"`; all answers are kept as card suggestions in `understanding.json["pictures"]`.
- Tile rule (trial finding 5): tiles are split until each holds ≤ 40 regions **and** its aspect ratio is ≤ 3:1.

- [ ] **Step 1: Write the failing tests** with a fake provider (as `test_v21_agent.py` does):
  - `test_reply_with_unknown_region_kind_or_confidence_is_rejected` (Review Focus 4).
  - `test_confident_answer_becomes_an_agent_override_and_weak_one_only_a_suggestion`.
  - `test_replay_uses_cache_without_provider`: second run with `provider=None` and the same `agent-decisions.json` gives identical `understanding.json["pictures"]`.
  - `test_tiles_hold_at_most_40_regions_and_ratio_at_most_3` (hypothesis over random centres).
- [ ] **Step 2: Run** → FAIL. **Step 3: Implement.** **Step 4: Engine suite** → all pass.
- [ ] **Step 5: Commit** `engine 4.0: region picture task`.

### Task 4: Question builder (spec 6.1)

**Files:**
- Create: `engine/medgas_architect/questions.py`, `engine/medgas_architect/config/question_catalogue.json`, `engine/tests/test_v40_questions.py`

**Interfaces:**
- Consumes: registry (`demand-registry.json` records), families (`understanding.json["families"]`), pictures (Task 3), crossed regions.
- Produces:
  - `crossed_unsettled(network: dict, spaces: dict) -> dict[floor, list[region]]` (port of `experiments/agent-trial/score.crossed_regions`, kind `unlabelled`).
  - `build_cards(stage: "reading"|"crossing", state, model, network=None) -> list[Card]`; `Card` = `{"id": str, "kind": "symbol_role"|"room_kind_label"|"room_kind_unnamed"|"crossing", "floor": id|None, "subjects": [...], "picture": {"floor": id, "bbox": [..], "marks": [[x, y, text], ...]}, "answers": [..], "suggestion": {...}|None, "default": {...}, "writes": "symbols"|"labels"|"regions"|"crossing"}`.
  - Card `id` = sha256 of (kind, floor, sorted subjects) — stable across runs.
  - Rule exactly as `experiments/agent-trial/score.focused_questions`; `room_kind_label` answers include `non_clinical` labelled "not a patient position here"; `crossing` cards hold every crossed room of a floor and offer per room `pass` / `no pass`, plus one "all as suggested".
  - Defaults: symbol → keep the code's reading; label → `unknown`, positions stay unresolved and are listed; unnamed → same; crossing → `pass` (the route stays), listed.
  - `write_questions(cards, out_dir)` writes `questions.json` and one PNG per card (`render` from Task 3; floor thumbnail in the top-left corner).

- [ ] **Step 1: Write the failing tests:** port the five tests of `experiments/agent-trial/tests/test_focused.py` and the two crossing tests to `build_cards`/`crossed_unsettled`, plus:
  - `test_card_ids_are_stable_across_runs`.
  - `test_without_a_key_cards_have_no_suggestion` (Review Focus 3).
  - `test_every_card_png_exists_and_is_not_blank` (≥ 3 distinct pixel values outside the frame).
- [ ] **Step 2: Run** → FAIL. **Step 3: Implement.** **Step 4: Engine suite** → all pass.
- [ ] **Step 5: Commit** `engine 4.0: question builder`.

### Task 5: Engine mode for unmarked drawings, runner `questions` job, bundle 4.0

**Files:**
- Modify: `engine/medgas_architect/api.py` (`run_job(..., answers_file=None, mode="auto")`: `mode="auto"` uses `equipment=True` when the drawing holds terminal units on gas layers, else the automatic planner; the choice is written to `job-result.json["mode"]`), `app/runner/job.py` (`_questions(spec, out)`, `_draw` passes `answers_file`), `app/runner/tests/test_questions_job.py` (create), `updates.json`, `bundles/medgas-architect-v4.0.zip` (built by Task 1's tool)

**Interfaces:**
- Runner spec gains `"answers": path|None` and kind `"questions"` with `"stage": "reading"|"crossing"` and `"from_run"` (the draw whose `network.json` gives the crossings).
- `_questions` result: `{"status": "questions", "stage": ..., "cards": n, "file": "questions.json", "agent": {...}}`; `"status": "none"` when there is no card.

- [ ] **Step 1: Write the failing tests:** `test_questions_job_on_a_synthetic_floor` (cards written, PNGs present), `test_draw_passes_answers_file`, `test_unmarked_drawing_uses_auto_mode`, `test_marked_drawing_uses_equipment_mode` (on `app/build/ci/sample-8-outlets.dxf`).
- [ ] **Step 2: Run** → FAIL. **Step 3: Implement; build the bundle; add it to `updates.json` with its sha256.** **Step 4: Run** runner tests and engine suite → all pass.
- [ ] **Step 5: Commit** `runner: questions job; engine 4.0 bundle`.

### Task 6: Questions page and chain stops in the app

**Files:**
- Create: `app/renderer/questions.js`, `app/lib/answers.js`, `app/test/answers.test.js`, `app/test/questions.test.js`
- Modify: `app/lib/chain.js`, `app/test/chain.test.js`, `app/main.js` (IPC `questions:get`, `answers:save`), `app/preload.js`, `app/renderer/app.js`, `app/renderer/stages.js` (station `questions`), `app/renderer/i18n.js`, `app/renderer/style.css`

**Interfaces:**
- `answers.js`: `mergeAnswers(existing, card, choice) -> answers` (pure; writes the card's `writes` field; "all as suggested" writes every subject with `by: "engineer"`), `validateShape(answers) -> string[]` (light check; the engine validates fully).
- Chain: `check` → `questions(reading)` → stop `questions` when `cards > 0` → after "Continue" `draw` → `questions(crossing, from_run)` → stop when `cards > 0` → after "Continue" `draw` again → existing repair/edit steps. With zero cards the chain goes straight on.
- Page: one card at a time with the list on the side; enlarged picture with the subject marked, floor thumbnail top-left (existing problems page layout); buttons for the card's answers with the suggestion pre-selected and labelled "suggested by the agent"; "not sure" keeps the default; text box → kept as a note in `answers.json["notes"]` (free-text commands are plan 5).

- [ ] **Step 1: Write the failing tests:** `test('all as suggested writes every room of a crossing card')` (Review Focus 2), `test('one exception overrides one room only')`, `test('not sure writes nothing')`, chain tests: `reading questions stop the chain`, `no cards goes straight to draw`, `crossing questions after the first draw`, `the second draw goes on to repair or edit`.
- [ ] **Step 2: Run** → FAIL. **Step 3: Implement.** **Step 4: Run** `node --test app/test` → all pass; render the page headless with the stand-in bridge and look at the screenshot.
- [ ] **Step 5: Commit** `app: questions page and chain stops`.

### Task 6b: Edit file and recalculation for auto-planned runs (medgas-recalc 0.3)

Added during execution (controller ruling, 2026-12-09): with an unmarked drawing the chain stops "failed" at the edit
file, because medgas-recalc 0.2 refuses any run whose plan is not in equipment mode (`project.load_run`). MedGas 2's
whole flow ends in that step (the engineer corrects routes on MG-ROUTE), so it is load-bearing. The auto planner's
plan has the same structure the edit file needs (zones with `demands`, `avsu_xy`, `avsu_cell_xy`; risers; source
`cell_xy`).

**Files:**
- Create: `recalc/` = the source of `bundles/medgas-recalc-0.2.zip` (with its tests), version 0.3
- Modify: `recalc/medgas_recalc/project.py` (accept auto-planned runs), and any calculation call that assumed equipment mode (use the same sizing path the engine used for the run's mode, read from the run, never guessed)
- Create: `recalc/tests/test_v03_auto_planned.py`; `bundles/medgas-recalc-0.3.zip` (reproducible build, same layout as 0.2), `updates.json` entry
- Modify: app runner/chain only if the recalc bundle version is pinned somewhere (check `more_bundles`, first_install, main.js)

**Interfaces:**
- Consumes: a finished draw run from engine 4.0 in either mode; the run records its mode (`job-result.json["mode"]`, plan).
- Produces: the edit file and recalculation work for `mode` `equipment` (unchanged results) and `auto-planned`.

- [ ] **Step 1: Copy the 0.2 source and run its suite** → all pass (with engine 4.0 installed or importable).
- [ ] **Step 2: Write the failing tests:** `test_edit_file_from_an_auto_planned_run` (synthetic unmarked floor → engine draw → edit file written with locked outlets, boxes, riser, source), `test_recalculate_an_auto_planned_run_unchanged_routes` (recalc on the untouched edit file gives the draw's own flows and diameters), `test_equipment_runs_unchanged` (an equipment-mode run gives byte-identical recalc results to 0.2).
- [ ] **Step 3: Run** → FAIL. **Step 4: Implement.** **Step 5: Run** recalc, runner, engine suites → all pass.
- [ ] **Step 6: Commit** `recalc 0.3: edit file and recalculation for auto-planned runs`.

### Task 6c: Engine faults found on the Atrium test drawing (engine 4.0)

Added during execution (controller ruling, 2026-12-09). The owner supplied an AI-generated 1,000-bed test hospital
(`Atrium_1000_Test.dxf`) to test the app on. Its earlier test with engine 3.3 (project doc
`medgas-atrium-1000-real-test-2026-12-08`) found three general faults that 4.0 inherited unchanged; Task 7 cannot
pass on it without them.

**Files:**
- Modify: `engine/medgas_architect/understand/rooms.py` (shaft kind), `engine/medgas_architect/calc/calculate.py` (`_size`), the run status where 0 routed outlets is reported as done (find it in pipeline/api), `app/runner/check.py` (severity)
- Create: `engine/tests/test_v40_atrium_faults.py`, `app/runner/tests/test_check_severity.py` (or extend test_check.py)

**Faults and required behaviour:**
- A. A region becomes `shaft` because of its label even when it is a large connected circulation space, which then
  blocks every route. Required: a shaft label makes a region a shaft only when the region is small (threshold in
  config, starting 30 m², justified on more than one drawing); a larger region keeps its circulation/other kind and
  the label is reported. A run that routes 0 of its outlets is never `done` (status `stopped` with the reason).
- B. Pressure upsizing stops for the whole gas when the steepest section on the worst path is already the largest
  table diameter. Required: choose among the sections that can still grow; stop only when none can.
- C. The check marks recognised terminal blocks on a non-gas layer inside a zone as "confirm"; they silently get no
  gas. Required: level "fix".

- [ ] **Step 1: Write the failing tests** on synthetic drawings: a riser label inside a large corridor region → region not a shaft, routes reach outlets; a run with 0 routed outlets → status stopped; a worst path whose steepest section is at the table maximum while another section can grow → limit met; terminal blocks on a non-gas layer inside a zone → check item level "fix".
- [ ] **Step 2: Run** → FAIL. **Step 3: Implement** (general rules only; no Atrium-specific value). **Step 4:** engine suite, runner tests → all pass; Karbala-like regression: the existing engine tests that cover real-drawing patterns stay green.
- [ ] **Step 5: Rebuild `bundles/medgas-architect-v4.0.zip`** (unreleased, so rebuilt in place — controller ruling) and update its sha256/bytes in `updates.json`. **Commit** `engine 4.0: shaft size, upsizing past a maxed section, zero-routed status; check severity`.

### Task 7: Real drawings, determinism, regression

**Files:**
- Create: `experiments/plan2-check/run.py`, `experiments/plan2-check/RESULTS.md`

- [ ] **Step 1:** For Royal, Al-Warith and Karbala (without pipes), and the owner's AI-generated test drawing Atrium_1000_Test (marked; work/atrium.dxf): run `questions(reading)` with the key; accept every suggestion and answer the remaining cards with the defaults (a "lazy engineer"); `draw`; `questions(crossing)`; accept suggestions; `draw`. Record cards per stage, positions settled, terminals routed, wall and structure crossings, time.
- [ ] **Step 2: Determinism (owner: run it several times):** repeat the whole sequence three times in fresh folders with `provider=None` and the saved `agent-decisions.json`; `network.json`, `calculation.json` and the workbook values must be identical.
- [ ] **Step 3: Regression (Review Focus 5):** `sample-8-outlets.dxf` and Al-Warith with pipes through engine 4.0 vs 3.3: identical `calculation.json`; no reading card for what the marks answer.
- [ ] **Step 4:** Write `RESULTS.md`; state that all three drawings took part in development. Commit; push `main`.

---

## Not in this plan

Plan 3: placement cards (source, riser, valve boxes) and zones. Plan 4: building roles from content (`layer_role`). Plan 5: free-text commands, the agent raising questions, the learning list. Then the held-out drawing.
