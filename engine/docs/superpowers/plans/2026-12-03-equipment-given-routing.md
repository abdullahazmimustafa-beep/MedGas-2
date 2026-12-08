# Equipment-given routing (MedGas Architect 3.0) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Route, size and draw medical-gas pipes on any architect's drawing in which the engineer has marked the source, risers, AVSUs, terminal units and AVSU groups, following rules learned from his own drawings and his strict rule book.

**Architecture:** A new `equipment` stage replaces position inference: it reads the marked equipment and builds the same `plan` dict the v2.1 router, calculator and exporter already consume. Router preferences come from `config/learned_style.json` (measured on the learning drawings, with evidence) and are overridden by `rules/engineer-rules.json`. The exporter draws in the engineer's style.

**Tech Stack:** Python 3.11, ezdxf, numpy, scipy, shapely, networkx, openpyxl, pytest, hypothesis.

**Spec:** `docs/superpowers/specs/2026-12-03-equipment-given-routing-design.md`

## Global Constraints
- English for code, comments, file names, docs and tests.
- No hospital name, coordinate, or single-drawing block/layer name in rules, code or defaults (vocabularies are general tokens; anything learned carries its evidence).
- Never modify an input file; outputs go to a new file.
- Learning set: Royal, Al-Warith, Karbala. Held-out test: Hospital 7 (MUSIL) — its pipes are never read except by the input builder (zone membership) and the final scorer.
- A rule that cannot be met is drawn with a red marker and the rule id on `MG-CHECK-FAIL`; an engineer rule the package cannot enforce stops the run.
- Unknown stays distinct from zero; estimated stays distinct from confirmed.
- Deterministic: same input + config + version ⇒ byte-identical plan/network/calculation.

## Review Focus
1. Terminal outside every `MG-ZONE` polygon → reported `no_zone`, not routed, not counted connected (Task 2 test).
2. Zone polygon with zero or two AVSUs → zone reported `zone_avsu_count`, its terminals not routed (Task 2 test).
3. Block on a gas layer whose name has no known token → `unknown_equipment`, reported, never a terminal (Task 2 test).
4. A floor with no riser mark → no riser invented; open question `P-ALIGN-<floor>` (Task 4 test).
5. Engineer rule of an unknown type, or with a missing parameter → run stops with `STOPPED.md` naming the rule (Task 7 test).

---

### Task 1: Test-input builder (strip pipes, keep equipment, reproduce zones)
**Files:** Create `medgas_architect/equipment/__init__.py`, `medgas_architect/equipment/strip.py`, `experiments/v3/make_inputs.py`; Test `tests/test_v3_strip.py`
**Interfaces:** Produces `strip_pipes(src_path, dst_path, gas_layers: set[str]) -> dict` (counts removed/kept) and `zone_membership(segments, terminals, avsus, f) -> dict[terminal_id, avsu_id]`, `write_zones(doc, zones: dict[avsu_id, list[xy]], f, layer="MG-ZONE") -> int`.
- [ ] Test: synthetic DXF with gas LINEs, a diameter TEXT "O2 12 mm", an INSERT on layer O2 and a CIRCLE r=0.05 → after `strip_pipes` the LINE and size TEXT are gone, INSERT and CIRCLE remain, source file unchanged (sha256).
- [ ] Test: two AVSUs each feeding two terminals by lines → `zone_membership` maps each terminal to its own AVSU; a terminal on a line crossing (no shared end) is not linked.
- [ ] Implement; run; commit.

### Task 2: Equipment reader
**Files:** Create `medgas_architect/equipment/read.py`, `medgas_architect/config/equipment.json`; Test `tests/test_v3_equipment.py`
**Interfaces:** Produces `read_equipment(drawing, f, cfg) -> Equipment` with `terminals: list[Terminal(id, xy, floor, gases, gas_basis, kind, block)]`, `avsus: list[Avsu(id, xy, floor, gases, block)]`, `risers: dict[floor_id, xy]`, `sources: list[xy]`, `zones: dict[avsu_id, list[terminal_id]]`, `issues: list[dict]`.
- [ ] Tests (one each): block classification by general tokens (AVSU/ZVB/valve box → avsu; LVA/valve/vana → line_valve; manifold/tank/pump/compressor/cylinder/plant/filter → source; BHU/outlet/pendant/bridge/column/module/terminal → terminal); gas set from name tokens ("WALL OUTLET 6 GASES SA7" ⊇ SA7), from count ("3 GASES" → learned default) with `gas_basis="count"`; Review Focus 1, 2, 3.
- [ ] Implement; run; commit.

### Task 3: Pattern learner
**Files:** Create `experiments/v3/learn_patterns.py`, `medgas_architect/config/learned_style.json`; Test `tests/test_v3_learned_style.py`
**Interfaces:** Produces `learned_style.json` keys: `wall_offset_m {p25,p50,p75}`, `crossings_per_100m`, `bends_per_100m`, `room_passthrough_share`, `bundle_spacing_m`, `gas_order`, `layer_colors`, `label_format`, `terminal_gas_defaults {count: [gases]}`, each with `evidence {drawings, n}`.
- [ ] Test: the file validates (every key has evidence; no evidence names the held-out drawing).
- [ ] Run learner on the learning set; commit JSON + report `reports/V3_PATTERNS.md`.

### Task 4: Plan from equipment
**Files:** Create `medgas_architect/plan/from_equipment.py`; Test `tests/test_v3_plan_equipment.py`
**Interfaces:** Consumes `Equipment`, v2.1 `state` (floors, spaces). Produces `plan_from_equipment(state, eq, project) -> dict` with the v2.1 plan keys (`zones`, `risers`, `source`, `floor_alignment`, `unresolved`, `alignment`) and demand records for the calculator.
- [ ] Tests: floors aligned by riser marks; Review Focus 4; departments from terminal kind + room text.
- [ ] Implement; commit.

### Task 5: Router style from learned patterns
**Files:** Modify `medgas_architect/plan/grid.py`, `medgas_architect/generate/router.py`; Test `tests/test_v3_router_style.py`
**Interfaces:** `Prefs.from_style(style: dict, rules: dict) -> Prefs`.
- [ ] Tests: a pipe prefers the learned wall-offset band in rooms as well as corridors; a room without terminals costs more to pass through than one being served; a forced violation yields a `violations` record (rule id, xy).
- [ ] Implement; commit.

### Task 6: Export in the engineer's style
**Files:** Modify `medgas_architect/export/dxf_out.py`; Test `tests/test_v3_export_style.py`
- [ ] Tests: pipes on the drawing's own gas layers (or defaults) with their colours; one diameter label per section in the learned format; lineweight grows with diameter when enabled; red markers on `MG-CHECK-FAIL`; every added entity carries XDATA `MEDGAS` (system, floor, zone).
- [ ] Implement; commit.

### Task 7: Engineer rule book (strict)
**Files:** Create `rules/engineer-rules.json`, `rules/README.md`, `medgas_architect/rules/__init__.py`, `medgas_architect/rules/book.py`; Test `tests/test_v3_rules.py`
**Interfaces:** `load_rules(path) -> RuleBook` (raises `RuleError` on unknown type / missing parameter / conflict); `RuleBook.apply(prefs, style) -> (prefs, style)`; `RuleBook.check(network_geometry) -> list[RuleResult]`.
- [ ] Tests: Review Focus 5; a valid rule changes the router preference it names; each active rule appears in the Excel "Engineer rules" sheet with PASS/FAIL.
- [ ] Implement; commit.

### Task 8: Pipeline mode and end-to-end
**Files:** Modify `medgas_architect/pipeline.py`; Test `tests/test_v3_pipeline.py`
- [ ] Test: synthetic building with marked equipment → all terminals connected, verifier N1 PASS, no FAIL.
- [ ] Implement `--equipment` mode; commit.

### Task 9: Evaluation and held-out test
**Files:** Create `experiments/v3/agreement.py`, `experiments/v3/compare.py`, `reports/V3_RESULTS.md`
- [ ] Learning set: build inputs, run, score (recall, precision, outlet match, crossings, bends), iterate preferences only on these three.
- [ ] Held-out Hospital 7: build input, run once with frozen config, score, images. Report honestly.

### Task 10: Tooling, review, release
- [ ] Context7: confirm ezdxf calls used for MTEXT/XDATA/lineweight.
- [ ] Claude Code setup: CLAUDE.md + `.claude/` per the automation recommender.
- [ ] Code review: pr-review-toolkit agents + code-review plugin on the branch diff; fix confirmed findings with tests.
- [ ] Release: README, CHANGELOG, VERSION 3.0, zip, clean-extraction tests, deliver.
