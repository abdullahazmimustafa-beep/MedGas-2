# MedGas 2, plan 3: placement by clicking and automatic zones — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** On a drawing with no marks, the engineer places the source, the riser and the valve boxes by clicking on
the floor pictures, adds or removes outlets, and corrects an automatic outlet-to-box assignment; the draw uses these
exactly as it uses marks drawn in AutoCAD today.

**Architecture:** The engine already routes from an `Equipment` object (`equipment/read.py`: terminals, avsus,
risers, sources, zones) built by reading marks. Plan 3 builds the same object from the answers file (plus any marks
the drawing has; marks and answers are merged, the engineer's answers win), so routing, sizing and the edit file stay
the engine's equipment path. New question stages `placement` (per floor: source, riser, boxes, outlets) and `zones`
(per floor: assignment) come after the reading questions and before the draw.

**Tech Stack:** Python 3.13 (engine, runner), Electron, Node test runner.

**Spec:** `docs/superpowers/specs/2026-12-08-medgas-2-design.md` (sections 5, 6: kinds source, riser, avsu_place,
terminals, zones; 9: zone assignment measure). Prerequisite: plan 2 merged.

## Global Constraints

- **Generality first (owner, repeated):** every rule works on a hospital the app has never seen. No hospital name,
  fixed coordinate, drawing-specific layer/block name or saved result in rules, thresholds or tests. Thresholds in
  config with a reason; tests on `engine/tests/synthetic.py` drawings.
- Same drawing + same answers + same versions ⇒ identical results. Deterministic assignment with stated tie-breaks.
- The engineer's answers win over marks read from the drawing, marks win over proposals.
- A drawing prepared by the first application's rules gives the same result as before (no placement cards for what its marks answer).
- English for code/docs/tests; Arabic interface source with English in `i18n.js`.
- Original drawing never modified; no Windows build.

## Review Focus

1. A box placed outside every room or inside a prohibited room: refused with the reason, nothing placed.
2. A floor with outlets but no box after the placement stage: the zones stage reports it and the draw skips that floor's outlets with the reason (never silently).
3. Two boxes at the same cost from one room: tie-break by box id, flagged "close call" on the zones card.
4. The drawing changes after placement: placed points are kept by coordinate and re-checked (still on the floor, still in a passable room); invalid ones listed, not applied.
5. A marked drawing plus a placement answer for the same thing (e.g. a riser clicked where circles exist): the answer wins and the conflict is listed.

---

### Task 1: Answers 1.1 — placement section and an Equipment built from answers

**Files:** Create `engine/medgas_architect/equipment/from_answers.py`, `engine/tests/test_v41_placement_answers.py`; modify `engine/medgas_architect/config/answers-1.0.schema.json` → add `answers-1.1.schema.json` (1.0 still accepted), `engine/medgas_architect/answers.py`, `engine/medgas_architect/pipeline.py` (equipment path when placement answers exist).

**Interfaces:**
- `answers.json` 1.1 adds `"placement": {"source": {"floor", "xy"} | null, "risers": {floor: {"xy"}}, "avsus": [{"id", "floor", "xy", "gases": [..]}], "terminals_added": [{"id", "floor", "xy", "gases"}], "terminals_removed": [ids], "zones": {terminal_id: avsu_id}}` (xy in drawing units, with the drawing's sha256 recorded once at the top).
- `equipment_from_answers(state, placement, marks: Equipment | None) -> (Equipment, list[issue])`: terminals = marked terminals, else the engine's patient positions (demand id, xy, gases from the department programme); then added/removed; boxes, risers, source from answers over marks; zones from answers over the automatic assignment (Task 2).
- Validation per Review Focus 1, 4, 5 → issues `placement_refused`, `placement_stale`, `placement_overrides_mark`.

- [ ] Tests first (RED): placement answers on an unmarked synthetic floor produce an Equipment the existing `plan_from_equipment` routes to completion; a box in a prohibited room is refused; a riser answer overrides marked circles and is listed; a 1.0 answers file still loads. **Then implement, run engine suite, commit** `engine 4.1: placement answers`.

### Task 2: Automatic outlet-to-box assignment

**Files:** Create `engine/medgas_architect/plan/assign.py`, `engine/tests/test_v41_assign.py`; config in `engine/medgas_architect/config/questions.json` (`zone_close_call_margin`, `zone_max_outlets`).

**Interfaces:** `assign_terminals(state, terminals, avsus) -> {"assignment": {terminal_id: avsu_id}, "flags": [{"kind": "close_call"|"mixed_departments"|"over_size"|"no_box", ...}]}`.
Rules (spec 4.2 of the earlier rules design, general): per floor only; cost = path cost through the floor's room grid (the router's own costs; walls expensive, concrete and prohibited impassable); all outlets of one room go to one box; a box serves only gases it lists; avoid mixing departments when another box is within the close-call margin; tie-break lower cost, then box id.

- [ ] Tests first: synthetic two-wing floor (expected grouping by wing); same-room constraint; gas constraint; mixed-department avoidance; tie-break determinism; no box → flag. **Measure** (report only, not a test): share of outlets assigned like the engineer's own MG-ZONE rings on the marked drawings available, and clicks to reach his grouping. **Commit** `engine 4.1: automatic outlet-to-box assignment`.

### Task 3: Placement and zones cards

**Files:** Modify `engine/medgas_architect/questions.py`, `config/question_catalogue.json`; tests `engine/tests/test_v41_placement_cards.py`.

**Interfaces:** `build_cards("placement", state, model)` → per floor with positions: one `place_floor` card (subjects: the floor; picture: whole floor; tools: source (once per building), riser, box, add outlet, remove outlet; suggestions: shaft rooms for the riser, plant room labels for the source, corridor points near groups for boxes — from existing engine proposals, marked as suggestions); cards skipped for what marks already answer. `build_cards("zones", state, model)` → per floor with ≥ 2 boxes: one `zones` card (subjects: rooms with outlets; per-room answer = box id; suggestion = Task 2 assignment; flags shown).

- [ ] Tests first: a marked synthetic floor gets no placement card; an unmarked one gets one per floor and the source tool on one card only; zones card subjects and suggestions come from `assign_terminals`. **Commit** `engine 4.1: placement and zones cards`.

### Task 4: Runner stages, bundle 4.1

**Files:** `app/runner/questions_job.py`, `app/runner/job.py`, tests; `bundles/medgas-architect-v4.1.zip`, `updates.json`.
- Questions job stages `placement` and `zones` (zones reads the placement answers to know the boxes). Draw uses the equipment path when placement answers exist (engine decides; runner passes answers as today). Pre-4.1 bundles: no placement stage (capability check as in plan 2).
- [ ] Tests first; **commit** `runner: placement and zones stages; engine 4.1 bundle`.

### Task 5: Click-to-place page and chain

**Files:** `app/renderer/placement.js` (new), `app/renderer/questions.js`, `app/lib/answers.js`, `app/lib/chain.js`, `app/main.js`, `app/preload.js`, `app/renderer/i18n.js`, `app/renderer/style.css`, tests.
- The floor picture with zoom/pan from plan 2; a tool bar (source, riser, box, add outlet, remove outlet); a click places a point in drawing coordinates (the PNG's frame from questions.json maps pixels to drawing units); placed items drawn on top, draggable, removable; refused clicks show the engine's reason (validated on save by a quick runner call, or on the next stage run — builder's call, stated).
- Zones card: outlets coloured by box; click a room (or an outlet) then a box to move it; "accept the automatic assignment".
- Chain: check → reading → placement → zones → draw → crossing → draw → repair/edit. Zero cards → straight on.
- [ ] Tests first for pixel↔drawing mapping, merge of placement answers, chain order; headless screenshots at 1360×860 looked at. **Commit** `app: placement and zones pages`.

### Task 6: Real drawings and determinism

- [ ] On the three hospitals without pipes and the owner's test drawing: answer placement as a "lazy engineer" (accept every suggestion; place one box per group where the suggestion is missing, by a fixed general rule written in the test script, never per hospital), run the chain, record cards, clicks needed, connected outlets, time; repeat three times → identical results. Report in `experiments/plan3-check/RESULTS.md`; state which drawings took part in development.

## Not in this plan

Building roles from content (plan 4), free-text commands and learning (plan 5), the held-out drawing.
