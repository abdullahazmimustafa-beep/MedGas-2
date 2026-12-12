# MedGas-Takeoff 0.1.1

Summary checks all paths for a gas. Inspect the per-terminal paths, the longest run and the worst pressure loss separately.
Written diameters stay in force until an explicit choice for that row of this drawing. The drawing digest and
target identity constrain answer reuse. Supply hospital_beds as a positive integer when known. An inferred count
is not confirmation. Riser pairing requires two-axis registration. Review inferred title-only alignment, unresolved
links and diameter conflicts before accepting results.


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

## Reading rules (round 2: the organised drawing, owner's decisions of 2026-12-09)
- The drawing unit is always given by the engineer. A unit that makes the largest plan sheet smaller or larger than
  a building stops the read (`UnitSanityError`); nothing is calculated on it.
- **Layer table** (`reader/layers.py`): every layer holding lines gets a proposal (gas and diameter from its name,
  e.g. `O2-22`, `VAC 28mm`, `MA4_15`; evidence from colour and from what its line ends touch: units, plant, riser
  marks, valve boxes, boxes not required). The engineer confirms once: `answers["layers"]`. An unconfirmed layer is
  never calculated; it is excluded and listed. One gas on several diameter layers is one network.
- **Diameter:** the layer's first; a size text beside the pipe (leader tip or plain text) when the layer gives none;
  both present and different: a question, neither used. A text is ambiguous when a second pipe lies within twice its
  own distance (or within drafting precision).
- **An engineer's answer about a size text is final** (round 9): the text stays assigned (provenance engineer). Two
  different size texts on one section are their own question (`text_conflict`, options `text:<handle>` per text or
  `computed`), asked once per section; never the same question again.
- **Gas identity conflicts** block the gas until answered: lines on a gas layer drawn in another gas layer's colour;
  a size text naming a gas, standing on a pipe of another gas with none of its own near.
- Two runs are joined at a shared end or a tee; runs that only cross are not joined. Gap healing only within
  drafting tolerance (`HEAL_MAX_M` = 0.08 m, measured); nothing is bridged across metres, no link or length is
  borrowed from another gas, no unit's flow is moved to a riser.
- The source is proven only where a pipe end touches a plant symbol; otherwise candidates are listed
  (`answers["sources"]`). Group and floor flows are still given. Answered "not in this drawing": the building total
  is the gas's source flow figure (`source_flow_basis` "building total (no source in the drawing)"), pressure not
  judged.
- Pictures: every place of a question up to `PICTURE_PLACES_MAX` (30); a place beyond carries a `picture_note`.
- Every terminal symbol is accounted for (unit, unit not connected, not a unit with its reason). A block at a pipe end
  that no vocabulary names is a question (`answers["symbols"]`).
- Vocabularies are general words; block names of particular drawings live in `learned_symbols.json` (empty in the
  bundle). The reader finishes without them and asks.
- Deterministic: sorted iteration and fixed tie-breaks; the same drawing, unit and answers give the same result.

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
- An estimated diameter is never smaller than the largest diameter written downstream. A written diameter narrower
  than both written neighbours on a path is listed.
- A path verdict (within limit) is given only when every part of it was read and nothing of its gas is excluded;
  otherwise "not judged" with the reasons. `status` is COMPLETE or INCOMPLETE, with units and metres excluded and
  the reason per item; `questions` lists what the engineer must answer.

## Kinds of knowledge
Read from the drawing: units, boxes, pipe lengths, written diameters. Calculated: flows, design lengths, drops,
computed diameters (engine functions). Inferred: departments, unit types, estimated riser links and assumed
lengths (each marked). Needs the engineer: unknown departments, ambiguous labels, layer questions, a missing source.

## Runtime
With an answers file the run reads the drawing again for each round of answers that make new questions appear (the
layer table first, then what it reveals): a run with answers takes up to about twice as long as a run without
(accepted by the coordinator on 2026-12-10).

## Tests
    python3 -m pytest -q takeoff/tests

Synthetic drawings only (`tests/synthetic.py`). Real drawings stay outside the repository; the characterization
check against the reference reader is `experiments/takeoff/characterize.py` and the one-run report on real drawings
is `experiments/takeoff/real_runs.py`; `experiments/takeoff/measure_layers.py` gives the evidence of the
candidate-layer thresholds (paths as arguments; reports are written outside the repository).
