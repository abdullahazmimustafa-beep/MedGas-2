# Component record (MedGas-Unified v1.6 → MedGas Architect v1.0)

The latest package in the project folder is **MedGas-Unified v1.6** (frozen copy plus zip). The v1.7/v1.8
releases recorded in the project notes were not in the folder, so v1.6 is the reuse source. The old package
and the hospital files were not changed.

| Component | Decision | Where | Evidence |
|---|---|---|---|
| Flow formulas, counting answers, limits (`calculation/medgas`: approved.py, pressure.py, tables.py, edition2006.py, flow.py, network.py, data/*.json) | **Reused unchanged** | `medgas_architect/legacy/medgas` | the v1.6 test of the approved rules (9 cases) is copied and passes; the v1.6 network/reader tests were not copied because their modules were replaced |
| Drawing-unit rule (`shared/medgas_units.py`) | **Reused unchanged** | `legacy/medgas_units.py` | used by `floors.determine_unit` |
| Model provider (`unified/providers.py`) | **Reused unchanged** | `agent/providers.py` | — |
| Agent boundary (`unified/agent.py`) | **Replaced** | `agent/exchange.py` + `agent/schema/agent-contract-1.0.json` | new contract with request-level and item-level caching, semantic checks |
| Unit proposal (`unified/units.py`) | **Replaced** | `understand/classify.py`, `understand/demand.py` | Royal diagnosis: 25/95 reference positions read by name. The rest needed a live agent, never reached it, or had no symbol |
| Rooms (`unified/rooms.py`, `routing/rooms.py`) | **Replaced** | `understand/rooms.py` | multi-scale barrier-aware segmentation, X-mark shafts, label overrides |
| Drawing roles / concrete (`unified/roles.py`, `routing/structural_*`) | **Replaced in scope** | `understand/rooms.py` (structure from structural layers/column families) | concrete detection by agent is not reimplemented: see unresolved issues |
| Routing engine (`routing/medgas_routing_claude/*`) | **Replaced** by hierarchical generation. Old engine kept as the Experiment B comparator | `plan/`, `generate/` | Experiment B |
| Closed loop / bridge / sizing (`unified/loop.py`, `bridge.py`, `sizing.py`) | **Replaced** | `calc/calculate.py` (sizing on the generated tree) | — |
| Workbook writer (`calculation/make_workbook.py`) | **Replaced** | `export/excel_out.py` | one workbook with validator status per demand |
| Independent validation (`routing/validate.py`, `verify_export.py`) | **Replaced** | `validate/validator.py` reads the exported DXF | — |
| Engineering knowledge (AGENTS.md §4–6, Mohammed's answers) | **Carried forward** | `KNOWLEDGE.md` | — |
| New | — | `understand/extract.py`, `floors.py`, `vision.py`, `render.py`, `maps.py`, `plan/*`, `pipeline.py`, `config/*.json`, tests, experiments | — |

## Skills used during development

| Skill | Invocation | Result |
|---|---|---|
| Matt Pocock `improve-codebase-architecture` | **Not invocable by the agent** (`disable-model-invocation`). The tool asked that only the user run it. Its workflow was not replicated | `mattpocock-skills:codebase-design` (deep modules, seams) was invoked instead: one-call stage modules; the agent provider is the one real seam with two adapters |
| Superpowers `systematic-debugging` | invoked (`superpowers:systematic-debugging`) | trace of 95 reference positions → three root causes, each with a failing synthetic test before the fix (tests/test_understand.py). Also used for the validator-found structure crossings (cause: centre-line clearance ignored the gas bundle) and for a non-monotonic SA7 flow |
| Trail of Bits `property-based-testing` | invoked (`property-based-testing:property-based-testing`) | Hypothesis metamorphic/invariant tests in tests/test_properties.py. They found one real bug: a head end lying exactly on a wall line fell in the wrong raster cell in mm drawings |
| Context7 | not used (as instructed) | — |

# Component record v1.0 → v2.0 (2026-11-29)

| Component | Decision | Where | Evidence |
|---|---|---|---|
| Independent verifier | **New** | `verify/independent.py`, `config/verification.json` | VALIDATOR_AUDIT.md |
| v1.0 validator | **Kept**, relabelled "routing-raster checks" | `validate/validator.py` | still checks hydraulics and Excel/DXF consistency |
| Routing grid | **Modified**: network ownership, crossing rule, restricted cost, AVSU spacing | `plan/grid.py` | 10/51 → 51/51 |
| Generator | **Modified**: owner per network, AVSU = unique backbone leaf | `generate/router.py` | same |
| Room interpretation | **Modified**: `exterior` kind from labels; restricted note | `understand/rooms.py`, `config/conventions.json` | Royal Roof |
| DXF export | **Modified**: per-gas valve points (`MGA-VALVE`) | `export/dxf_out.py` | verifier reads them |
| Excel export | **Modified**: independent verdict on Summary | `export/excel_out.py` | — |
| Pipeline | **Modified**: runs the verifier; explicit stop when nothing is plannable | `pipeline.py` | held-out crash |
| Calculation engine, tables, agent contract, cache, clarification | **Unchanged** | — | 9/9 legacy tests; agent counts unchanged |

## Skills used during v2.0 development (actual invocations)
| Skill | Invoked | What it did here |
|---|---|---|
| `superpowers:systematic-debugging` | yes | each defect reproduced on Royal and in a failing synthetic test before its fix: Roof classification; AVSU isolation (three successive root causes, each confirmed with traces); verifier false alarms (basement perimeter, entrance gap); held-out failure diagnosed, not fixed |
| `property-based-testing:property-based-testing` | yes | verifier properties (translation invariance; an exterior segment never improves the verdict) and 5 mutation tests |
| `superpowers:verification-before-completion` | yes | test runs, byte-identical re-run, artifact inspection (workbook Summary found misleading and corrected), image inspection, final zip check |
| Context7, Mega Combo | not used (as instructed) | — |
| Subagents | none | one primary agent |
