# Show the problem on the drawing (app 0.3.5)

A button on every attention item that has a place in the drawing opens a panel with a cropped picture of the
drawing the run used, a marker on the element, the whole floor with a square where the picture is (top left of the
picture), the floor in the whole drawing, the CAD coordinates and a `ZOOM C x,y h` command to paste in AutoCAD, and
what the problem does and what to review.

## How it works
- At the end of a check, draw, repair or recalculation run, `runner/geomindex.py` keeps a light index of the drawing
  the engine read (line work per floor, blocks with their CAD handles, room texts), from the engine state the run left.
  The index belongs to the drawing file (SHA-256) and is shared by every run of that file
  (`<data>/projects/<id>/geom/<sha>/`). A recalculation also keeps the engineer's MG-ROUTE lines (`route-lines.json`).
- `runner/preview.py` builds one preview on request (about 0.05 to 0.3 s on Mohammed's drawings): it finds the
  element by its CAD handle (or, when the item has none, by the engine's coordinates, and says so), frames it with the
  context its kind needs (for a unit outside the groups: the nearest MG-ZONE boundary within 15 m, shown but never used
  to assign the unit), and writes SVG in drawing coordinates. Pipes come from the run's calculation.json.
- The app draws the marker and the label itself on top of the picture (they can be hidden), so zooming keeps them readable.
- A preview is cached by drawing hash, run, item and method version (`<data>/projects/<id>/previews/`).

## Checks (all deterministic; no model is called and no picture is generated)
Must pass for "verified": the element is on the named floor; the whole element is in the frame; the frame holds line
work of the drawing; without a handle, only one unit-sized block is at the point. Shown as notes: handle not found in
this drawing, no group boundary within 15 m, place outside the floor frame. An unverified preview is shown with an amber
marker and the failed checks; an item without a reliable place says so and shows the coordinates the engine gave.

## Not covered
Rule results without one place (main-line diameter, pressure) open the Calculations section instead. Runs made before
0.3.5: a draw or recalculation run builds its index on first use from the engine state it kept; a check run kept no
state, so it must be run again. Pointing an external CAD program at one entity is not possible; the coordinates and
the ZOOM command are given instead.
