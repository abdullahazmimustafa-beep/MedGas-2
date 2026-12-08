# Ready block template

`MedGas-Block-Template.dxf` (mm) holds the engineer's own gas blocks, imported unchanged (names and geometry) from his
block library and inserted on the layer and at the scale the library uses, plus one example AVSU group ring
(`MG-ZONE`) and one example riser row. `MedGas-Block-Template.json` lists, per block: what the engine reads from the
name (computed by `medgas_architect.equipment.vocab`, 3.2), what the block definition itself says (gas labels written inside the block and the gas layers of its
outlet symbols), what his earlier drawings show (pipe ends measured at the block, with counts), and a status:

- `agrees`: the engine's reading equals what every measured instance shows.
- `app_differs`: the block's own labels (and any pipe evidence) agree on the gases, but the engine reads the name
  differently or does not recognise it. The gases are known; the engine reading is the open defect.
- `confirm`: no evidence, mixed evidence, a name the engine does not recognise, or a reading that differs from his
  drawings. Nothing is guessed: the engineer confirms.
- `info`: plant items and line valves (not routed to).

Rebuild with `app/build/tools/make_template.py` when the library changes.
