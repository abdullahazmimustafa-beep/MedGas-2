# MedGas-Takeoff 0.1

Reads a hospital DXF whose medical-gas pipes are already drawn in full by the engineer (one layer per gas) and
calculates flow and pressure drop on that network. It draws nothing and never writes to the input drawing.
Independent helper bundle: the engine (`medgas_architect`) is imported for every table, formula and sizing rule,
never copied or edited.

Design: `docs/superpowers/specs/2026-12-09-calc-only-takeoff-design.md`.

## Layout
- `medgas_takeoff/config.py`: every tolerance and word list, each with a one-line note. Nothing names a drawing.
- `medgas_takeoff/reader/`: port of the reference package's drawing reader (v1.27, reader v2), one process.
  - `dump.py` reads the DXF once into plain records (in memory); `geom.py`, `net.py` geometry and the pipe graph;
  - `gread.py` sheets, floor titles, symbols, per-gas pipe graphs, gap repairs, valve-box zones, terminal units;
  - `groups.py` one group per valve-box zone with counts per gas and a proposed department;
  - `pipes.py` the joined network of every gas: source, risers, shortest-path tree, size labels, units.
- `medgas_takeoff/calc.py`: sections, flows, design lengths, computed and written diameters, pressure drop.
- `medgas_takeoff/api.py`: entry points.

## Reading rules
- The drawing unit is always given by the engineer. A unit that makes the largest plan sheet smaller or larger than
  a building stops the read (`UnitSanityError`); nothing is calculated on it.
- A pipe is a LINE or polyline on a layer whose whole name is a known gas (`GAS_LAYER_PATTERNS`). A layer that
  matches no gas but whose lines behave like pipes is listed as a layer question and its pipes are left out, said.
- Two runs are joined at a shared end or a tee. Runs that only cross are not joined. Small drafting gaps are
  repaired by the rules of `gread._repair`; a repair never bridges the two sides of a valve box.
- A size label is a leader text "GAS nn mm"; it sizes the pipe its tip touches. A tip as near to two pipes as to
  one is ambiguous: the label is used for neither.
- The department of a group is proposed from room texts and block names and is always shown for confirmation;
  when nothing tells it, it is unknown (None), never a default.
- Deterministic: sorted iteration and fixed tie-breaks; the same drawing and unit give the same result.

## Calculation (`calc.py`)
- Section = maximal chain of the gas's shortest-path tree between branch points, terminal units, valve boxes,
  risers and the source. Flow = sum over the valve-box groups served of the engine's `approved_flow(department,
  gas, n)`, n = the group's counting units downstream (a theatre counts once per valve box); the engine's
  monotonic rule applies. Design length = the engine's `design_length`.
- Computed diameters come from the engine's own sizing (`medgas_architect.calc.calculate._size`) with the engine's
  rule book. The used diameter is the engineer's answer, else the one written in the drawing, else the computed
  one marked `estimated`. A written diameter the pressure table cannot serve is reported and kept; its drop and
  every path through it are unknown, never replaced silently.
- A group with no department, or a department with no approved formula for the gas, has an unknown flow (None),
  and so has every section it loads. AGSS: flow only.

## Kinds of knowledge
Read from the drawing: units, boxes, pipe lengths, written diameters. Calculated: flows, design lengths, drops,
computed diameters (engine functions). Inferred: departments, unit types, estimated riser links and assumed
lengths (each marked). Needs the engineer: unknown departments, ambiguous labels, layer questions, a missing source.

## Tests
    python3 -m pytest -q takeoff/tests

Synthetic drawings only (`tests/synthetic.py`). Real drawings stay outside the repository; the characterization
check against the reference reader is `experiments/takeoff/characterize.py` and the one-run report on real drawings
is `experiments/takeoff/real_runs.py` (paths as arguments; reports are written outside the repository).
