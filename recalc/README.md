# MedGas-Recalc 0.3.2 (experiment)

Recalculates a medical-gas network whose routes the engineer completed or changed by hand. Python only, no agent.
Independent package: MedGas-Architect (3.1 to 4.0) is imported, never edited or copied; one copy of every table,
equation, drawing style and check.

    python -m medgas_recalc.run export-edit <run_dir> <architect.dxf> <edit.dxf>
    python -m medgas_recalc.run recalc      <run_dir> <architect.dxf> <edited.dxf> <out_dir>

`<run_dir>` is any finished run folder in the bundle's format (a first run, or a repaired one), made from a marked drawing (equipment mode) or planned automatically from an unmarked one (auto-planned, engine 4.0). `recalc` writes a
complete new run folder in the same format (drawing, workbook, validation, rule report) plus `recalc-report.json`
and `.md`. It never touches `<run_dir>` and never changes a route.

## The edit file
The architect's drawing with every layer locked, plus:
- `MG-ROUTE` (open, current layer, magenta ByLayer): one LINE per straight piece of the current network, written in
  cyan (0.2) so that magenta means only what the engineer draws now. The engineer draws, erases and stretches here.
  Lines are read by layer, never by colour. Anything magenta in the architect's drawing is grey in this copy (0.2). One line per route; gases are derived from the outlets each line feeds.
- `MG-OUTLET`, `MG-BOX`, `MG-RISER`, `MG-SOURCE` (locked): a POINT at every fixed marker (exact snap point).
- `MG-TODO` (locked): a red ring and a number at every outlet that has no pipe.

## Reading rules (see `medgas_recalc/reader.py`)
- A joint exists where a line end or polyline corner meets something. Lines that only cross are not joined.
- Free ends within `HEAL_M` (0.10 m) of a marker, a joint, another free end or a line are joined, nearest pair
  first, never swallowing a piece, never joining two markers, never by more than the tolerance. Every join is logged.
- A gap larger than that which leaves something without gas stops the calculation (`NEAR_MISS`, with its place).
- Blocking: curved entity on the route layer; markers moved, deleted or added (also a file saved in another unit);
  loop; outlet not fed through its own valve box, or through another box as well; outlets on pipes not joined to the
  riser; near miss.
- Notices: joined gaps; dead ends and loose pieces (left out); outlets with no pipe (left out of the calculation and
  listed: unknown is not zero).
- An outlet may be the end of a line or lie on a line that runs on to the next outlet.
- Deterministic: the same file gives the same result, whatever order the lines were drawn in.

## Settings
`medgas_recalc/config.py`: layer names and tolerances. Nothing names a drawing.

## Tests
    MEDGAS_BUNDLE=<engine folder> pytest tests                      # geometry, file reading, a real run when present
    python tests/campaign.py <run_dir> <architect.dxf> <work_dir>   # rule-breaking campaign with full recalculation

## How the mode is chosen (0.3)
The mode is read from the run, never guessed (`medgas_recalc/project.py: run_mode`): `plan.json` says `equipment` for a
marked drawing and carries no mode for an automatic plan (the engine's own convention); `job-result.json["mode"]`, when
present, must agree or the package stops. The calculation then takes the sizing path the engine used for that mode:
the rule book's sizing for `equipment`, none for `auto-planned` (and no rule book is loaded or required for it).
`recalc-report.json` records it as `run_mode`.

## Known limits (0.3)
- Works on runs made from a marked drawing (equipment mode) and on automatically planned runs (engine 4.0).
- A room branch is read back as a zone branch (the edit file cannot tell them apart); lengths, flows and diameters are unchanged.
  A stub of the original run that feeds no outlet (no flow) is not read back.
- The valve box, riser and source stay where the first run put them; the engineer cannot move them in the edit file.
- An outlet is fed from the zone the engineer marked for it; changing an outlet's zone is done in the input drawing.
- The bundle's validation of hand-drawn routes (structure, closed spaces) is reported, not enforced.

## Changes
- 0.3 (2026-12-09): the edit file and the recalculation work for runs the engine planned automatically (engine 4.0, unmarked
  drawing), as well as for marked ones; the mode and its sizing path are read from the run. Results for marked runs are unchanged
  (tested byte for byte against 0.2). Build: `python3 tools/build_bundle.py . ../bundles/medgas-recalc-0.3.zip` (reproducible).
- 0.2 (2026-12-07): edit file colours. Current routes in cyan on MG-ROUTE; new lines ByLayer (magenta); magenta layers
  and entities of the architect's drawing greyed in the copy only. Reading and calculation unchanged.
- 0.1 (2026-12-06): first release.

## Running the edit tests

In a full checkout, run `python -m pytest recalc/tests`. The 31 edit cases build
a separate synthetic five-zone network by default. For an audited field run,
set both MEDGAS_RUN and MEDGAS_ARCH to a trusted local run folder and its
matching architectural DXF. State files can contain executable Python data.
Use only locally generated, trusted inputs. Missing selected files fail the
fixture. A usable input needs long terminal branches on the same valve zone,
more than one zone on a floor and enough independent segments for overlap tests.
Do not treat fixture preconditions as engineering verdicts.

Release 0.3.2 writes coincident endpoint pairs only once per floor in the edit
DXF, even if a terminal and through-run share the segment. It retains both
logical records in the reader. Re-export an older edit file from its source run
before beginning new edits. Retain a separate copy of manual changes.
