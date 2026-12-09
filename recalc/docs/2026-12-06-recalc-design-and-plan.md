# MedGas-Recalc 0.1 — design and implementation plan (2026-12-06)

**Goal:** after the engineer completes or changes pipe routes by hand in an easy-to-edit DXF, recalculate flow,
pressure drop and diameters for the whole drawing and redraw the gas lines in their colours, without changing any
route. Python only, no agent. Independent package; MedGas-Architect v3.1 is imported, never edited or copied.

**Why:** the engineer keeps every routing decision; the application takes the counting, sizing and colouring.
Wanted by the user as the feature that makes the engineer rely on the application.

## Approaches considered
1. **One line per route on one layer; gases derived from the outlets each line feeds** (chosen by the user:
   easiest for the engineer, no colour to choose, so no colour mistake is possible).
2. One line per gas on per-gas layers (his old drawings): five times the drawing work, colour/layer conflicts.
3. Editing the application's per-gas output directly: every edit must be repeated per gas; rejected.

## Design
- **Edit file** (`export-edit`): the architect's drawing with every existing layer LOCKED, plus
  `MG-ROUTE` (unlocked; one LINE per straight centre-line piece of the current network), and locked marker layers
  `MG-OUTLET`, `MG-BOX`, `MG-RISER`, `MG-SOURCE`, `MG-TODO` (red ring + number at every outlet without a pipe).
- **Read back** (`recalc`): only `MG-ROUTE` is read (streamed). LINE and straight LWPOLYLINE/POLYLINE pieces.
  Anything else on the layer (arc, spline, bulged polyline) is a blocking problem.
- **Joints:** a joint exists only where a line END meets something. Ends within `HEAL_M` (0.05 m) of a marker,
  another end, or a line are joined by the code and logged. Ends between `HEAL_M` and `NEAR_M` (0.30 m) are
  reported as near misses and NOT joined. Two lines crossing mid-span are a crossing, never a joint.
- **Checks (blocking):** non-straight entity; marker moved or deleted; loop; outlet not at a line end (pipe
  continues through it); outlet not fed through its own valve box, or fed through another box; outlets on a piece
  not joined to the riser; a floor whose outlets have pipes but nothing reaches the riser.
- **Notices (not blocking):** healed gaps; near misses; dead-end pieces (carry no gas; left out of the result);
  outlets with no pipe (left out of the calculation and listed; unknown is not zero).
- **Calculation and output:** the hand network becomes the bundle's own `Network` (levels backbone / zone /
  terminal from the tree), then the bundle's `assign_gases`, `calculate`, `export_dxf`, `resume_after_export`
  run unchanged: one copy of every table and equation; workbook, DXF, validation and rule report as in a first run.
  The bundle's validation of hand-drawn routes is informative only (the route is the engineer's decision).
- **Determinism:** segments, nodes and problems are sorted; the same file gives the same result.

## What is left to the builder (my calls)
Layer colours and marker sizes; report wording; English report with stable problem codes (the application
translates); tolerances kept in `config.py`.

## Tasks
1. `reader.build(segments, anchors, tol)` — pure geometry (heal, tee, crossing, loop, leaf, box rule). Tests first:
   `tests/test_reader.py`.
2. `dxf_io.read_routes(path)` / `edit_file.export_edit(run, arch, out)`.
3. `network.to_network(...)` + `run.recalc(run, edited, out)` + report (json + md).
4. Tests on real runs: round trip without edits must reproduce the first run's calculation exactly
   (small synthetic run, Al-Warith); edited cases (two blocked units connected by hand; 3 cm gap healed; 20 cm gap
   reported; loop; bypass); Hospital 7 round trip for size.

## Review focus (inputs the design implies but are easy to miss)
- A line drawn over an existing line (collinear overlap): must not create a loop or double pipe.
- A polyline whose vertex sits on another line: that vertex is a line end for joint purposes? No: only the two ends
  of each drawn entity piece are ends; interior polyline vertices are bends. (Decision: every vertex of a polyline
  is treated as a potential joint, because a tee drawn as one polyline through the junction is common.)
- Zero-length lines and duplicates: ignored.
- A valve box or riser lying on a line without a vertex there: the marker becomes a node (the valve is on the line).
- Drawing saved in another unit or moved: detected through the marker check.
