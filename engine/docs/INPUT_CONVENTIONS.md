# What the engineer marks on a drawing (v3.0 to v3.3, `--equipment` mode)

The package routes, sizes and draws the pipes. It does not place equipment. Before a drawing enters the package
the engineer marks, in the drawing itself:

| Item | How it is marked | How the package reads it |
|---|---|---|
| Terminal units (bed-head units, outlets, pendants, bridges, columns, modules) | blocks on a gas layer (layer named by a gas, or with one gas name as a word inside it in any language — `+MEDİKAL GAZ O2 HATTI`, `VAC PIPE` — or containing GAZ / MED GAS / MEDICAL GAS, or starting with MG-) | role and gases from the block name (general tokens: BHU, OUTLET, PENDANT, BRIDGE, COLUMN, MODULE, "n GASES", gas names); a name with no known token counts only if it lies inside an AVSU group |
| AVSUs (zone valve boxes) | blocks on a gas layer whose name contains AVSU / ABSU / ZONE VALVE / VALVE BOX | position = block centre; gas count from the name |
| Risers / shafts | small circles (r ≤ 0.15 m) on the gas layers, one per gas in a row, on every floor the riser serves | the largest row of circles on each floor; no circles on a floor = no riser there (P-RISER, never invented) |
| Source (plant) | plant blocks: manifold, tank, pump, compressor, cylinder, dryer, filter, PSA, AGSS plant | the floor with the most plant items; its centre |
| AVSU groups | one **closed polyline per group on layer `MG-ZONE`** around the group's outlets and its AVSU, with the group label (e.g. `Z07`) as text inside the polygon and beside its AVSU | an outlet belongs to the polygon containing it; a polygon must hold exactly one AVSU (several: the one with the label beside it). Rings of neighbouring groups may overlap: a label written inside one ring only names that ring, and an AVSU standing in the overlap joins the group whose label is written beside it. A ring holding two labels of its own is reported (`zone_label_conflict`) and not used |

**Gases of a unit or a valve box (v3.3).** In this order: an engineer rule (`terminal.gases`); gases written in the
block name (`BHU O2 MA4 VAC`); the gas labels inside the block definition (a text that is only a gas name, an outlet
symbol named by a gas or placed on a gas layer); and only then a set assumed from the unit type or the number in the
name, which the check and the workbook show as assumed. A number in a terminal's name is its outlet count. A block
with gas labels inside is a terminal unit even when its name says nothing.

Reported, never guessed: an outlet outside every group (`no_zone`), a group without exactly one AVSU
(`zone_avsu_count`), a gas-layer block with an unknown name outside every group (`unknown_equipment`).
Gas sets read from block names can be fixed by an engineer rule of type `terminal.gases`.

**Ranked evidence (engine 4.1).** What a block declares about itself (its name, then its attributes, then the labels
inside its definition) outranks the layer it sits on, which outranks the geometry around it (the ring it lies in or
near). A stronger clue that is unambiguous settles the element as *assumed*, listed once; clues that disagree, or two
slips on one element, are never guessed. Attributes declare gases when a value names gases (`O2, VAC`) or a gas tag has
a positive count (`O2` = `2`).

**Assumed, listed once (engine 4.1).** Two slips that recur are settled by a general rule and listed as one confirm item
per floor and rule (`I-ASSUMED`; grey markers `ASSUMED <id>` on layer `MG-CHECK-ASSUMED`; the check shows
`zone_assumed` / `layer_assumed`): a unit outside every group but within `zone_snap_m` (1.0 m) of one group, the next
group at least `zone_snap_margin_ratio` (2) times farther, belongs to that group; a terminal-unit block on a non-gas layer
inside a group whose own name or labels declare its gases is read with those gases. Farther or ambiguous units stay
`no_zone`, and blocks that declare no gases stay `terminal_off_gas_layer`, both to fix. Settings:
`config/conventions.json` `marked_drawing_assumptions` (with the geometric reason for each value). The engineer can
decline a rule for a project ("exclude all" on the check screen): its units are then left out of the runs and listed
once, and the group can be restored. A unit is assigned to the nearest ring only with room evidence (its room lies
mostly inside the ring, or no wall between). A block is a terminal unit by its name or definition only: attributes give
gases, never the role, so room tags listing services are listed, not read. An off-layer unit symbol within 0.5 m of a
marked unit in the same room, declaring no gas the unit lacks, is a duplicate, listed, not read. Room evidence counts only
where walls were read near the unit; where none were, the unit is a proposal, left out until the engineer accepts it.

## What the package reads from the architecture itself

- Floors are the large connected regions of the architecture's line work, whether it is drawn at the top level or
  inside blocks (department plans and cores inserted as blocks). The medical-gas marks never outline a floor; a block
  larger than any building (over 1 km, a mis-scaled detail) is ignored. Two plans that a stray line joins are split
  between their floor titles when the band between them is nearly empty.
- Walls drawn directly inside an inserted plan (a block longer than 20 m) are read by their own layers, as if drawn
  at the top level; furniture and equipment symbols nested inside it are never walls.

## What helps the engineer's rules (v3.1)

- **Theatre pendants** (ENG-110): write the pendant's role in its block name (`SURGEON PENDANT`, `ANAESTHESIA
  PENDANT`) and the theatre's speciality in the room name (orthopaedic, neuro, caesarean). Without a speciality the
  theatre is general surgery. Without a role, a pendant of a theatre whose two pendants differ gets both sets and
  is flagged.
- **A gas the table gives needs its riser circle** on that floor (for example CO2). Without one the gas is listed
  as an open item and not routed.
- **Hospital size**: put `"hospital_beds": <number>` in the project file. Otherwise the main-line rules (above 200
  beds) use an estimate counted from the marked units.
- **Basins and sinks** are recognised as blocks named BASIN, SINK, LAVABO, WHB and similar. Loose-line basins are
  not recognised.
