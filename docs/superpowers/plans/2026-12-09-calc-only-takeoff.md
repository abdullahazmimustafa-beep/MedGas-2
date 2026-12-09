# Calculation-only button (takeoff) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A home-page button that reads a fully piped hospital DXF and exports a flow-rate and pressure-drop workbook, with diameter comparison questions.

**Architecture:** A new helper bundle `takeoff/medgas_takeoff` (pure Python) that imports the engine bundle for every rule, table and formula. The reader is a port of the reference package's `claude_reader`. The app gets a job kind `takeoff` and a home-page entry.

**Tech Stack:** Python 3, ezdxf, networkx, openpyxl, pytest; Electron renderer (existing patterns).

**Spec:** `docs/superpowers/specs/2026-12-09-calc-only-takeoff-design.md`

## Global Constraints
- English for code, comments, file names, docs, tests. Source CAD labels kept as they are.
- No hospital name, coordinate, block or layer name of one drawing in code, config or defaults.
- The engine bundles and `engine/` are not edited. Tables and formulas are imported, never copied.
- The input drawing is opened read-only; outputs go to a new folder.
- Unknown is not zero; ESTIMATED is not confirmed; every exported value carries its provenance.
- Deterministic: sorted iteration, fixed tie-breaks, tolerances only from `medgas_takeoff/config.py`.
- Real hospital drawings and workbooks stay outside the repository; packaged tests use synthetic fixtures.

## Review Focus
1. A drawing in another unit than chosen: lengths must fail a sanity stop, not produce a workbook.
2. A pipe that visually crosses another of the same gas without a shared end: not connected.
3. A size label near two pipes: question, both pipes ESTIMATED until answered.
4. A gas layer with pipes but no source reachable: listed per gas, other gases still calculated.
5. A gas drawn on a layer whose name matches no known gas: layer question, pipes excluded and listed, never dropped silently.

---

## Milestone 1 — bundle core, run from the command line

### Task 1: Scaffold and reader port
**Files:** Create `takeoff/README.md`, `takeoff/VERSION` (0.1), `takeoff/medgas_takeoff/{__init__,config,api}.py`, `takeoff/medgas_takeoff/reader/{dump,geom,net,gread,pipes,groups}.py`, `takeoff/tests/synthetic.py`, `takeoff/tests/test_reader.py`.
**Interfaces:** Produces `reader.read(dxf_path, unit_m: float) -> dict` with keys `scale, sheets, symbols, units, gases, issues` and `reader.pipes.networks(model) -> {gas: {"nodes","edges","source","risers","labels","review"}}`; every edge `{id, a, b, drawn_m, sheet, written_mm|None, label_state: "read"|"none"|"ambiguous"}`.
- [ ] Synthetic fixture builder: two floors, two gases, one valve box per floor, 6 units, riser circles, source symbol, leader size labels; variants for each Review Focus line.
- [ ] Failing tests: unit and box counts, per-gas connectivity, riser link, label states, the five Review Focus variants.
- [ ] Port the reference reader (source: `/home/claude/data/old_reader`) into the modules above: one process (no subprocess), English, constants moved to `config.py` with their evidence.
- [ ] Characterization check outside the repo: on the four staged drawings the ported reader gives the same unit-per-box counts as the reference reader (`/home/claude/data/base/*`).
- [ ] Tests pass; commit.

### Task 2: Sections, flows, sizes, pressure
**Files:** Create `takeoff/medgas_takeoff/calc.py`, `takeoff/tests/test_calc.py`.
**Interfaces:** Consumes Task 1. Produces `calc.calculate(model, networks, answers: dict|None) -> dict` shaped like the engine's result (`gases[gas].rows`, `terminals`, `index_path`, `worst_path`, `limit`, `unit`) plus per row `written_mm`, `computed_mm`, `used_mm`, `size_source` ("written"|"estimated"|"engineer"), `drop_written`, `drop_computed`.
- [ ] Tests on the synthetic fixture with hand-computed values taken from `medgas_architect.legacy.medgas` calls: flow per section, design length, drop per row, path totals, limit check; computed sizes equal the engine's `calc.calculate._size` on the same tree; a written size smaller than computed shows in `comparison`.
- [ ] Implement: sections as maximal chains; flow = sum over valve-box groups of `approved_flow(department, gas, n)`; `design_length`; computed sizes by calling the engine's `_size`; second pass of `segment_drop` with `used_mm`.
- [ ] Tests pass; commit.

### Task 3: Questions and workbook
**Files:** Create `takeoff/medgas_takeoff/{questions,excel_out,pictures}.py`, `takeoff/tests/test_outputs.py`.
**Interfaces:** Produces `questions.build(model, networks, calc) -> list[dict]` (kinds `layer_gas`, `gap`, `isolated_pipe`, `ambiguous_label`, `size_differs`, `department`; each with `id`, `xy`, `sheet`, `options`, `default`), `excel_out.export(path, model, networks, calc, questions, meta)`.
- [ ] Tests: reopen the workbook and check values, units, provenance marks and the written/computed/difference columns against `calc`; one question per distinct cause (repeats grouped), total capped at 25 with the rest listed in "Items to check".
- [ ] Implement; picture crops reuse the app's existing preview approach where possible.
- [ ] Tests pass; commit.

### Task 4: Entry point, determinism, real-drawing report
**Files:** Create `takeoff/medgas_takeoff/run.py`, `takeoff/tools/build_bundle.py`, `takeoff/tests/test_run.py`, `experiments/takeoff/compare.py`.
**Interfaces:** `api.run_takeoff(drawing, out_dir, unit, answers_file=None, log=print) -> dict` (status `done`|`questions`|`stopped`).
- [ ] Tests: two independent runs give byte-identical `takeoff.json`; answers file changes only what it addresses; input file hash unchanged.
- [ ] Run on Royal, Karbala, Al-Warith, MGS; `compare.py` reports, per gas, first point of divergence from the engineer's workbook (count → department → formula → length → diameter → total). Report saved outside the repo.
- [ ] Commit.

## Milestone 2 — the button
### Task 5: Runner job and bundle feed
`app/runner/job.py` kind `takeoff`, `app/main.js` HELPER entry, `bundles/medgas-takeoff-0.1.zip`, `updates.json`, stamp name; runner tests.
### Task 6: Home-page entry, layer table, picture questions
Renderer entry on the start screen, unit choice, layer-to-gas confirmation, questions page reused, result page with the workbook; UI tests in the existing harness; Arabic and English texts.
### Task 7: Integration and generality agents, Mac build
Independent integration run through the real entry point; frozen run on Hospital 7; version bump and DMG script.
