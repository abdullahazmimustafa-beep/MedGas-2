# Engineering routing patterns

How Mohammed routes, measured from his drawn networks. It records how he routes, not where. No historical coordinate reaches the router. Only the classified conclusions below do, through `config/routing_patterns.json` (machine-readable, versioned).

**Evidence base.** Royal Hospital (development benchmark: also used to build the understanding rules, so it is not unseen) and Al-Warith Hospital, Samawah (a different exporter, a one-layer architecture in mm; used only to measure frequency, and no rule was tuned on it). Measured by `experiments/patterns/measure_patterns.py`, which reads the pipes on gas layers against the program's own reading of the architecture.

## Measurements

| Metric | Royal | Al-Warith | Denominator |
|---|---|---|---|
| Drawn pipe length | 4401.6 m | 6364.2 m | segments ≥ 0.2 m on gas layers |
| Axis-parallel share | 99.8% | 100.0% | total length |
| Gap between parallel pipes of different gases (median, p10–p90) | 0.1 m (0.099–0.102) | 0.1 m (0.096–0.135) | 568 / 789 pairs |
| Axis pipes with a parallel neighbour of another gas | 72% | 72% | axis segments ≥ 1 m |
| Corridor pipe distance to nearest wall (median; p25–p75) | 0.92 m (0.57–1.2) | 0.9 m (0.6–1.02) | 0.25 m samples in corridors |
| Direction changes per 10 m | 1.61 | 1.73 | total length |
| Share of length in spaces read as prohibited | 0.2% | 0.5% | sampled length |
| Share of length in spaces read as corridor | 7.1% | 2.1% | sampled length (inconclusive: unlabelled corridors read as rooms) |

## Pattern library

| Id | Pattern | Classification | Implemented in |
|---|---|---|---|
| RP-01 | Pipes never pass through structural columns/concrete and never leave the building envelope. | mandatory engineering constraint | `plan/grid.py RoutingGrid (hard), validate/validator.py _check_segment` |
| RP-02 | Pipes do not pass through wet areas, electrical rooms or other prohibited spaces unless the terminal is inside them. | verified general engineering rule | `plan/grid.py blocked_kind` |
| RP-03 | Runs are orthogonal (axis-parallel) to the building grid. | verified general engineering rule | `plan/grid.py DIRS` |
| RP-04 | Corridor runs keep a band from the corridor wall rather than hugging it or running down the middle. | configurable routing preference | `plan/grid.py RP-04 block` |
| RP-05 | Gases sharing a route run in parallel at a fixed spacing, in a fixed gas order. | observed historical pattern (adopted as configurable preference) | `generate/router.py gas_offsets` |
| RP-06 | Main distribution follows circulation; rooms are fed by branches from the corridor network. | unverified hypothesis (implemented as configurable preference) | `plan/grid.py costs; generate/router.py hierarchical order` |
| RP-07 | Room entry through door openings rather than through walls. | unverified hypothesis (weak configurable preference) | `plan/grid.py cost_wall_cross` |
| RP-08 | Bends are limited. | configurable routing preference | `plan/grid.py cost_bend` |
| RP-09 | Each patient position is connected at its head wall (or at its service symbol), not at the bed centre. | verified general engineering rule | `understand/demand.py _head_end` |
| RP-10 | Branch structure: positions of one room share one room branch; rooms of one zone share the zone branch from the AVSU. | verified general engineering rule (hierarchy from HTM); historical frequency not measurable | `generate/router.py` |

## Per-pattern detail

### RP-01 — Pipes never pass through structural columns/concrete and never leave the building envelope.
- Rationale: Mohammed's two confirmed drawing rules (2026-11-24): no pipe through concrete, no pipe outside the hospital (weathering).
- Evidence: Engineer's written answers; consistent with HTM 02-01 installation practice.
- Conditions: always; geometry: hard mask: structure dilated by clearance + half the gas bundle width; outside-envelope cells impassable
- Exceptions: a riser through a slab at an approved shaft; parameters: `{"clearance_m": 0.1}`
- Verification: verified by the independent validator on every run; approval: engineer-stated
- Tests: tests/test_generate.py::test_offset_pipes_clear_structure, tests/test_properties.py::test_routes_never_cross_structure

### RP-02 — Pipes do not pass through wet areas, electrical rooms or other prohibited spaces unless the terminal is inside them.
- Rationale: General MGPS installation practice (no routes through toilets/electrical rooms).
- Evidence: Royal: 0.2% of drawn pipe length in prohibited spaces; Al-Warith: 0.5% (both near walls; within room-reading error).
- Conditions: spaces classified prohibited by vocabulary or accepted decision; geometry: hard mask dilated by bundle half-width
- Exceptions: terminal inside the space; parameters: `{}`
- Verification: observed near-zero in both hospitals; validator checks; approval: pending engineer confirmation of the prohibited-space list
- Tests: tests/test_generate.py::test_prohibited_space_avoided

### RP-03 — Runs are orthogonal (axis-parallel) to the building grid.
- Rationale: Installation practicality: supports, clips and ceiling coordination follow the grid.
- Evidence: Royal 99.8% and Al-Warith 100% of drawn pipe length axis-parallel (denominator: total drawn length; 4,402 m and 6,364 m).
- Conditions: orthogonal buildings; a rotated wing needs a local grid (not implemented: known exception); geometry: 4-neighbour grid search
- Exceptions: angled wings (Royal First floor has one; routed stair-stepped); parameters: `{}`
- Verification: two hospitals; approval: not required (practice)
- Tests: tests/test_properties.py::test_routes_are_orthogonal

### RP-04 — Corridor runs keep a band from the corridor wall rather than hugging it or running down the middle.
- Rationale: Access for supports and other services; observed drafting practice.
- Evidence: Distance from corridor pipe samples to nearest wall: Royal median 0.92 m (p25 0.57, p75 1.20, n=1282); Al-Warith median 0.90 m (p25 0.60, p75 1.02, n=557).
- Conditions: inside circulation spaces; geometry: extra cost outside the band
- Exceptions: narrow corridors; parameters: `{"corridor_band_m": [0.4, 1.3], "cost_corridor_off_band": 0.6}`
- Verification: observed in two hospitals; approval: preference only
- Tests: tests/test_generate.py::test_corridor_band_preference

### RP-05 — Gases sharing a route run in parallel at a fixed spacing, in a fixed gas order.
- Rationale: Coordinated installation; drafting legibility.
- Evidence: Gap between parallel pipes of different gases: Royal median 0.100 m (p10 0.099, p90 0.102; 568 pairs; 72% of axis pipes have a parallel neighbour); Al-Warith median 0.100 m (p10 0.096, p90 0.135; 789 pairs; 72%).
- Conditions: every shared run; geometry: per-gas translation vector (k·s, −k·s): perpendicular spacing s on both horizontal and vertical legs; connectivity preserved
- Exceptions: the 0.10 m is a drawing spacing, not a physical clearance: real installations follow clip spacing; parameters: `{"gas_spacing_m": 0.1}`
- Verification: two hospitals, identical median; approval: drafting convention
- Tests: tests/test_generate.py::test_gas_offsets_parallel_and_connected

### RP-06 — Main distribution follows circulation; rooms are fed by branches from the corridor network.
- Rationale: Shared, organised trunk; access for maintenance; AVSU at department entrance (HTM 02-01).
- Evidence: Measured share of drawn length in spaces the program reads as corridors is low (Royal 7%, Al-Warith 2%) because many corridors are unlabelled and the room reader classifies them as rooms; the measurement is therefore inconclusive.
- Conditions: floors with identifiable circulation; geometry: corridor cell cost 1 vs room 3; reuse discount 0.25 on built cells
- Exceptions: open-plan departments; parameters: `{"cost_circulation": 1.0, "cost_room": 3.0, "reuse_factor": 0.25}`
- Verification: not yet verified: corridor recognition must improve first; approval: pending
- Tests: tests/test_generate.py::test_backbone_prefers_corridor

### RP-07 — Room entry through door openings rather than through walls.
- Rationale: Fewer penetrations; but ceiling-void pipes do pass partitions, so a door is not a requirement.
- Evidence: Royal: 3 of 6 measured corridor→clinical transitions through openings (sample too small); Al-Warith: no measurable transition.
- Conditions: where a door opening exists; geometry: wall-crossing cell cost +8
- Exceptions: fire/smoke compartment walls need sleeves either way; parameters: `{"cost_wall_cross": 8.0}`
- Verification: insufficient evidence; approval: pending
- Tests: none yet

### RP-08 — Bends are limited.
- Rationale: Pressure loss, fittings and cost.
- Evidence: Royal 1.61 and Al-Warith 1.73 direction changes per 10 m of drawn pipe.
- Conditions: always; geometry: bend penalty in the search
- Exceptions: -; parameters: `{"cost_bend": 6.0}`
- Verification: observed in two hospitals; approval: preference
- Tests: tests/test_generate.py::test_bend_penalty_reduces_bends

### RP-09 — Each patient position is connected at its head wall (or at its service symbol), not at the bed centre.
- Rationale: The terminal unit is on the bed-head wall or on the headwall/pendant symbol.
- Evidence: In Royal's gas drawing the engineer's bedhead units sit at the head wall of the bed symbols (reference positions matched at the head end).
- Conditions: bed-type positions; geometry: head end = short end with a wall within 1.0 m; point 0.15 m off the wall face
- Exceptions: island beds (no wall): flagged; parameters: `{"WALL_SEARCH_M": 1.0, "CONNECTION_SETBACK_M": 0.15}`
- Verification: Royal benchmark; approval: pending
- Tests: tests/test_understand.py::test_connection_at_head_wall

### RP-10 — Branch structure: positions of one room share one room branch; rooms of one zone share the zone branch from the AVSU.
- Rationale: HTM 02-01: one AVSU per section; organised branches.
- Evidence: Drawn networks show very few explicit tee nodes (Royal 1.3%, Al-Warith 0.2% of end-point nodes) because the engineer draws branches ending on a pipe's interior: tee frequency cannot be measured from end points alone.
- Conditions: always; geometry: hierarchical construction in generate/router.py
- Exceptions: -; parameters: `{}`
- Verification: structure verified by tests; approval: pending
- Tests: tests/test_generate.py::test_room_positions_share_branch

## What the data does not show

- **Room entry through doors** (RP-07): too few measurable transitions (6 in Royal), so it stays a weak preference.
- **Corridor-following** (RP-06): the measurement depends on corridor recognition, which is still incomplete. The preference is engineering-motivated (HTM: shared trunks, AVSU at the department entrance), not proven by these drawings.
- **Tees**: the engineer ends branches on the interior of another pipe, so end-point statistics cannot count tees.

Annotated images: `reports/patterns/observed-*.png` (the engineer's pipes in red over the program's space reading). How the new application applies them: `reports/comparisons/E-crop-*.png`.