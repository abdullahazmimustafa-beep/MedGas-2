# MedGas Architect v1.0 — Architecture

**Understand → Plan → Generate → Validate.** Each stage is one deep module with one call. Each writes a
checkpoint that the next stage reads. Python does all geometry, counting, routing, calculation, export and
validation. The agent is called only through `agent/exchange.py`, under contract 1.0. Every reply it gives is
checked against the schema and then by Python before it is used.

```
 architectural DXF
       │
 ┌─────▼──────────────────────────────── STAGE 1  understand/engine.py: understand(dxf, out) ─────────┐
 │ extract.py   recursive INSERT expansion, families, signatures, texts, segments, hatches (canonical) │
 │ floors.py    sheet border removal → floor regions → floor titles; unit check (declared + evidence) │
 │ rooms.py     barrier raster → multi-scale door closure → regions → kinds (clinical / corridor /    │
 │              prohibited / shaft (X-mark) / source) → barrier-aware label association               │
 │ classify.py  symbol families: vocabulary → gas count → geometry candidate → agent → engineer       │
 │ vision.py    family crops / floor tiles with exact image↔DXF transforms; vector_support()         │
 │ demand.py    physical positions, head-wall connection points, room-level demand for empty clinical │
 │              rooms, statuses, counting basis → Engineering Demand Registry                          │
 │ maps.py      understanding PNGs (no pipes)                                                         │
 └─────┬───────────────────────────────────────────────────────────────────────────────────────────────┘
       │ state.pkl, understanding.json, demand-registry.json, maps/understanding-*.png
 ┌─────▼──────────────────────────────── STAGE 2  plan/planner.py: plan(state, project) ──────────────┐
 │ source (plant symbols / project) · floor alignment by column voting · riser (X-marked shaft present │
 │ on most floors) · zones = department × floor × single-linkage, capped per AVSU · AVSU in corridor  │
 │ nearest the zone · circuits (one per gas unless the project defines more) · unresolved decisions   │
 └─────┬───────────────────────────────────────────────────────────────────────────────────────────────┘
       │ plan.json (no geometry), maps/plan-*.png
 ┌─────▼──────────────────────────────── STAGE 3  generate/router.py: generate(state, plan) ──────────┐
 │ grid.py  cost grid: hard = structure (+clearance +bundle half-width), envelope, prohibited/shaft;   │
 │          preferences = corridor cheap, rooms dearer, wall crossing, corridor wall band, bends,      │
 │          reuse discount. Orthogonal A* with direction states and a deterministic tie-break.         │
 │ order:   riser→AVSUs (shared trunk) → AVSU→rooms → shared room branch → terminal drop               │
 │ assign_gases: each segment carries exactly the gases of the demands it feeds                        │
 │ calc/calculate.py  sections, flows (approved formulas), design lengths, Q18 sizing, path losses    │
 │ export/  DXF (new file, MGA-* layers) + one Excel workbook                                         │
 └─────┬───────────────────────────────────────────────────────────────────────────────────────────────┘
 ┌─────▼──────────────────────────────── STAGE 4  validate/validator.py: validate(dxf, xlsx, ...) ────┐
 │ re-reads the exported DXF: per-gas connectivity from line ends (a visual crossing is not a          │
 │ connection), structure/envelope/prohibited checks on every offset pipe, final status per demand,    │
 │ pressure limits, flow monotonicity, Excel↔DXF consistency                                           │
 └─────────────────────────────────────────────────────────────────────────────────────────────────────┘
```

## Seams and adapters

| Seam | Interface | Adapters |
|---|---|---|
| Agent provider | `provider(task, prompt, request) -> reply` | `AnthropicProvider` (live API); no provider = requests written to `agent-requests/` and the decision cache is replayed; `Exchange.record()` for reviewed offline answers |
| Decision cache | `Exchange.ask / remember / recall` | Request-level key (SHA-256 of canonical request). Item-level memory per label/family, invalidated by a changed prompt or contract version |
| Calculation tables | `legacy/medgas` (unchanged from v1.6) | approved_rules.json, pressure_loss.json |
| Project data | `project.json` | programme approval, source, riser, circuits, room-label departments, family decisions, routing preferences |

## Separation required by the mission (§5)

| Layer | Where |
|---|---|
| General engineering requirements | `legacy/medgas/data/approved_rules.json` (Mohammed's approved formulas and limits); RP-01/02 in `config/routing_patterns.json` |
| General geometry rules | `understand/*.py`, `plan/grid.py` (documented thresholds marked as assumptions) |
| Configurable drawing conventions | `config/conventions.json` (vocabularies, layer-role patterns, name normalisers) |
| Project configuration | `project.json` per hospital (never inside the package) |
| Current drawing information | `state.pkl` / `understanding.json` of the run |
| Unconfirmed assumptions | statuses `proposed`, `unresolved` items in `plan.json`, the `Audit` sheet |

## Determinism

The extraction is canonicalised: lists are sorted by geometry and ids are renumbered, so entity order does not
matter (tested). The heaps carry (cost, row, col, direction), and zones, rooms and demands are processed in sorted
order. Floating coordinates are rounded to 1e-4 drawing units for graph nodes. Same input, same configuration,
same accepted decisions and same version give an identical calculation JSON (tested by
`test_deterministic_repeat`, which runs the pipeline twice). This says nothing about live agent behaviour. Live
variability is measured by `agent.exchange.measure_variability`, which has **not** been run, because the
development environment has no API key.
