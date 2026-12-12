# Changelog

## 5.4
Engine 5.4 is a new bundle beside 5.3 (kept as released). From the study of a seven-floor hospital drawing with every
medical-gas layer and block removed (project note of 2026-12-13): the run proposed 34 units where the engineer's own
design has 175, and reported itself complete. Owner's decisions of 2026-12-13.

- **An unclear block is suggested from its own name, and the suggestion is used when the card is not answered**
  (`plan/proposals.py` `unit_suggestion`; words in `legend/rooms.json` `unit_type_words`). The name must say what kind of
  unit it is (bed head, bridge, pendant, column, wall trunk); gases or a gas count written in the name, then the kind of
  room most inserts stand in, choose among the standard blocks of that kind; a bed head unit nothing else decides is the
  one for daily patient use when no room is read. Words that also name structure, lights or furniture (column, pendant,
  bridge, wall trunk) count only with other evidence of medical gas (gas layer, outlet symbols, gas texts, or gases
  written in the name); a name that contradicts every candidate, or a read room kind without such a unit, gives no
  suggestion (independent review). Shape is not used. The card shows the basis (`suggested_by_name`); the units are ASSUMED and
  listed like every default. A block whose name says nothing keeps neutral options and its old default. On the study
  drawing an architectural symbol named `BHU` (130 inserts, at the bed heads) is now read as the patient bed head unit:
  175 units proposed with no answer at all.
- **Room words** (`legend/rooms.json`, general vocabulary, whole labels only): a room labelled just "Surgery" or
  "surgical room" (with a number) is a theatre; "single/double/twin/triple bed (room)" and "isolated room" are ward
  rooms; "mamograph" (one m) is imaging. "Minor surgery" stays a special-procedures room; a longer label that only
  contains these words (a store, a lobby, a waiting area) is not read.
- **One compiled pattern per word list** (`understand/rooms.py` `_rx`): the same regular expression was compiled for
  every line and block (14 million times in the independent verification of the study drawing). Same patterns, same
  results; that verification 222 s to 192 s. It is still most of the draw after the page (its wall-buffer unions).
- Generalisation: the suggestion rule was shaped on two drawings (the study drawing and a generated test drawing whose
  blocks are named with their gases); not yet run on a drawing that took no part.

## 5.3
Engine 5.3 is a new bundle beside 5.2 (kept as released). Owner, 2026-12-12 23:20 and 23:45: the app must start by proposing the
blocks; the check and the reading took too long.

- **Few questions, only those that change the result most** (owner, 2026-12-12 23:45; `plan/budget.py` `ASK_KINDS`,
  `BUDGET` 10, was 25). Asked: pipes already drawn, the standard block of a room kind, an unclear block, a look-alike
  block, the riser of a floor, a part drawn outside a floor (its blocks wait for the answer). Not asked: corridors (the engine's own reading is used), unit places and capacities,
  valve boxes, sheet frames. They take their default, ASSUMED and listed, to be corrected at the edit
  stage. `project["question_budget"]` still sets another number.
- **The one page starts with the blocks, and no kind of question takes the whole page** (`plan/budget.py` `select`,
  `PAGE_ORDER`). In 5.2 the gatekeeper kinds came first and one of them could fill the page: on a three-floor test
  drawing all 25 questions were sheet frames (no suggestion) and the 39 block questions were never shown. Now the kinds
  are served in turn (pipes already drawn; the standard block of a room kind; an unclear block; a look-alike; the place
  and capacity of a unit; corridors; risers; valve boxes; floor parts; sheet frames), one card of each kind per turn,
  the card that gates most units first. What is not asked takes its default, ASSUMED, as before.
- **Faster reading, same results.** The openings and corridor proposals of a floor do not depend on the answers but were
  computed on every proposal round (6 times in one draw): now once per floor reading (`understand/corridors.py`
  `_read_floor`). `rooms.oriented_extents` finds the distinct cell corners on one integer key instead of a row-wise
  unique (same array, same hull). Measured on the three-floor test drawing (537 units, 2 cores): check 76 s to 15 s,
  first draw 74 s to 14 s, draw after the page 120 s to 63 s; every output file identical to 5.2 before the page order
  changed (34 files, 73,664 workbook cells).

## 5.2
Engine 5.2 is a new bundle beside 5.0 and 5.1 (both kept as released). Design: amendment "engine 5.2: one round, always
draw" at the end of `docs/superpowers/specs/2026-12-11-engine-5.0-design.md`. Owner's decision of 2026-12-12 04:27, after
an hour of question rounds on Al-Warith (plain, mm) that never reached the edit stage: ONE round of at most 25 questions,
everything else drawn with the engine's best guess and marked ASSUMED, then straight to the edit stage.

- **Question budget** (`plan/budget.py`; `project["one_round"]`, on by default in `api.run_job(mode="legend")`;
  `project["question_budget"]`, default 25): the settle loop answers every open card with its default until nothing new
  opens, so it sees every candidate of every stage; candidates are ranked by the units they gate (gatekeepers first:
  pipes already drawn, floor parts, sheet frames; then units gated; cards without a suggestion before those with one;
  card order; id), exact repeats (same kind and evidence) are merged, and the top 25 are the one page
  (`questions.json` `one_round`). The rest take their default, ASSUMED: the suggestion, else `budget.guess` (look-alike
  block: first candidate; unknown block: "not a medical-gas item" unless it stands on a gas layer, then the nearest
  legend block by fingerprint; room kind with several blocks: the first; pipes already drawn: routed anew). Every default
  is listed (`legend-stage.json` `one_round.assumptions`, item `L-ASSUMED`, workbook sheet "Assumptions"). After the page
  (answers marker `legend._round_done`, schema updated) nothing is asked again. With no candidate the run draws at once.
- **Guesses where 5.1 stopped** (`proposals.propose` with `_guess`): a riser without a candidate is guessed
  (`guess_riser`: legend shaft mark, else shaft region or diagonal box, else stair or lift core, nearest the floor
  centroid, else the centroid; taken at the nearest confirmed corridor cell, else the nearest free cell) and offered as
  option "g" (also clickable); a unit of a room without a corridor door stands on the wall facing another door of the
  room, else at its middle (`L-ASSUMED-PLACE`); a valve box with no corridor cell beside its group stands at the nearest
  corridor cell, else the nearest free cell (`L-ASSUMED-BOX`); a floor without any corridor proposal is routed by the
  fallback (`L-NO-CORRIDOR` becomes a "look" item).
- **Fallback router** (`generate/router.py`, `Prefs.fallback`, `Prefs.cost_wall_fallback` 400, provisional): strict
  routing first; what it cannot route is routed in passes on the same grid: **room** (any room interior, no wall cell),
  **wall** (wall cells at a cost that keeps their count minimal; openings are free cells, so doors come first), **direct**
  (an orthogonal L from the nearest routed point). Riser, valve box, backbone and branch each fall back the same way.
  Every edge carries `route`; a shared piece keeps the less certain level; each floor records `routes` (riser, zones,
  units, crossings). Engineer rules stay strict: a drop across a space his rules close is still a failure.
- **Drawn and listed**: assumed pieces are drawn again on `MG-ASSUMED-ROOM` (colour 30), `MG-ASSUMED-WALL` (6),
  `MG-ASSUMED-DIRECT` (1) with XDATA `MEDGAS` ("assumed route", level, floor, zone), beside the gas-layer lines, which
  stay so the calculation, labels and checks are unchanged; every wall crossing has a ring and "WALL" and an item
  `L-WALL-CROSSING` (place, floor); `L-ASSUMED-ROUTE` per level, `L-NO-GAS` for units with no gas.
- **Completeness and workbook**: `COMPLETE-WITH-ASSUMPTIONS` when every unit is connected and something was assumed;
  `route_levels` (strict / room / wall / direct / none / no gas); Summary row "Routes by level", Sections column "Route"
  ("assumed route (level): lengths and diameters provisional"), sheet "Assumptions" (defaults and wall crossings).
- **No recovery rounds**: `legend_mode.recovery` is not called in one-round runs; 5.1's recovery stays for
  `one_round: False` (tests, command line without the API default).
- Kept: stage cache, visual reading proposals, learning store, takeoff. The legend mode still adds no source.
- Tests: `tests/test_v52_one_round.py`.

## 5.1
Engine 5.1 is a new bundle beside 5.0 (5.0 stays as released). Design: amendment "engine 5.1" at the end of
`docs/superpowers/specs/2026-12-11-engine-5.0-design.md`. Owner's decision of 2026-12-11 16:13 after the hybrid reading
experiment: adopt what succeeded as PROPOSALS the engineer confirms; doors stay on Python's reading; then fix "nothing is
asked again after a stop" and the blockers found on the first real drawing prepared with the legend.

- **Visual reading** (`understand/visual.py`, `config/visual.json`, prompt `agent/prompts/floor-reading-1.1.md`, schema
  `agent/schema/hybrid-floor-reading-1.json`): per plan floor the request of the experiment (whole-floor picture with the
  region ids and metre ticks, the geometry in metres, the legend names; long block and text lists shortened, what was left
  out is stated in `geometry.limits`). Zoom is a tool the provider may call (`zoom(x0, y0, x1, y1)`, rendered from the
  DXF, at most `max_zoom_calls` = 12 per floor); a provider without tools gets 2 x 2 pre-rendered tiles. The reply is
  validated in Python with the experiment's validator, version 1 (tolerances unchanged); one retry with the reasons;
  items still invalid are dropped. Replies are cached by the request's hash in `<cache>/visual-replies.json` (transport
  parts such as tiles are not in the key), so the same drawing, settings and engine replay the same reply; a live
  provider itself is not deterministic. On when a provider is configured (an API key), off otherwise ("visual reading
  not run"; the project's `visual_reading` true/false overrides). Results: `visual-reading.json`, `visual/<floor>/`.
  Doors and beds of the reply are recorded and never used.
- **Agent contract** (`agent/exchange.py` `ask_document`, `agent/providers.py`): document tasks (one JSON reply with its
  own schema) beside contract 1.0; the Anthropic provider runs the tool loop and records input/output tokens and zoom
  calls. `ReplayProvider` (label REPLAY, development only): answers a floor with the reply an independent agent gave in
  the experiment for the same drawing and floor; when the reading has changed since, region ids are translated by area
  overlap (recorded); every replayed reply is validated like a live one.
- **Proposals on the cards** (`plan/proposals.py`): the corridors card pre-selects the regions the visual reading calls
  corridor and adds its corridor areas that are no region (polygons drawn hatched on the picture), each with "visual
  reading" and its evidence; the suggestion says "engine and visual reading". The riser card offers its point as a
  numbered option after the engine's check (outside the building, in a wall, or more than 3 m from a confirmed corridor:
  not offered, item `L-VISUAL-RISER`). Block cards show its identity first with the reason. Nothing is accepted from it.
- **Corridor polygons are an input** (`legend.corridor_polygons` {floor name: [{id, polygon_m, corridor}]},
  `proposals.apply_corridor_polygons`, `visual.carve_polygons`): a confirmed polygon becomes a corridor region (free
  cells only, no wall cell opened, shafts kept (review round below); slivers between it and the wall faces of the regions it
  covers join it); regions that lost cells keep their centroid, so answers about them still match.
- **Recovery after a stop** (`plan/recovery.py`, `legend_mode.recovery`, called by the pipeline after routing): a riser
  point the router cannot use (re-asked with the reason, the nearest point of the floor's main corridor network, a
  click), a valve box it cannot reach (`legend.valve_box_places`: move to the nearest point of the corridor network that
  reaches the riser / keep and connect at the edit stage / a click), a room whose units are unrouted for want of a corridor
  door or of any door (`legend.room_doors`: through a neighbour's door to its corridor door, a door in the wall toward a
  confirmed corridor at a side Python finds, a click, or "I decide at the edit stage") become new cards of the same run
  (`questions.json` `summary.after_routing`). A declared door opens the wall cells (never structure) within half a door
  width (1.0 m door, provisional). The job result counts them as open questions, so the app offers them after a stop.
- **Orphaned corridor answers** (defect): a floor whose corridor answers no longer all match the reading (the drawing or
  the reading changed) is asked again until every corridor proposal of the floor is answered; the answers that still
  match are its suggestion. Before, the orphans left the floor "confirmed with no corridor": nothing was asked or routed.
- **Grid axes are not walls** (defect found on the first real legend drawing; `config/conventions.json`
  `layer_role_patterns.annotation`, `note_on_grid_axes`): lines on layers named like grid/axis/centre lines (GRID,
  AXIS/AXES, AKS/AKSLAR, ACHSE, CENTER/CENTRE LINE, محور/محاور) are annotation. On that drawing they had cut every corridor
  into bay-sized regions (8 to 16 per floor) that were not connected, the cause of "riser point not on a passable cell",
  "AVSU point not passable" and "no passable route". General vocabulary; generalisation beyond that drawing unproven.
- Tests: `tests/test_v51_visual.py`, `tests/test_v51_recovery.py`, `tests/test_v51_grid_lines.py`, `tests/test_v51_bundle.py`.
- **Review round (independent reviewer of 5a21ebe; his tests kept in `tests/test_v51_review.py`):** a provider failure on
  a floor no longer breaks the run (the floor goes on without visual reading, item `L-VISUAL-FAILED`); validation and
  carving follow the coordinator's wall rule: a corridor polygon is refused when a piece of the engine's wall reading longer
  than 1.0 m lies inside it shrunk by 0.3 m ("crosses the wall at (x, y)", provisional), carving never opens a wall cell,
  shafts keep their cells, and overlapping a region the engine reads as a room is a warning on the card ("overlaps a
  region read as a room (name, m2)"), never a refusal, and such a polygon is never pre-selected; stored corridor polygons are
  checked again against the current reading (refused: `L-POLYGON-REFUSED` and the floor's corridors asked again with the
  reason); units whose branch found no route get a card `branch_blocked` (door at one of Python's openings `d<n>`, a side,
  a click, or the edit stage); a valve-box move is recommended only when every unit of the box can reach the moved point;
  grid-axis layer words are whole words checked after walls and structure; the visual reading's cache key holds the
  provider and the prompt (not the picture's bytes) and the provider is kept per floor; room door answers that match no
  room are listed as orphans.
- **Integration round in the application (first real legend drawing):** a valve box kept for the edit stage leaves the
  routing and is not asked again (its units EDIT STAGE, the engineer's decision, not an open question); a riser suggested
  after a refusal is one the router accepts (its own 5 % rule) and farther than 3 m from the refused point, and the card
  says the previous answer failed; one recovery thread per room (same card, the failed answer and why; after two failed
  answers only the edit stage, a click and free text; `legend.room_door_history`); the valve-box move states its distance
  and the units it leaves unreachable; a floor whose confirmed corridors are separate pieces (riser on one, boxes on
  others) is a card `corridor_split` (pieces numbered; a click confirms the joining region, `legend.corridor_links`; or
  the edit stage); the job result says whether the visual reading ran.
- **Stage cache** (`stagecache.py`; owner's requirement of 2026-12-11 22:13): a round of answers recomputes only what it
  can change. Stages reading, recognition, visual, picture, routing per floor, tail (calculation, export, validation,
  independent verification) are stored in `<project>/cache/stages` under the sha256 of everything they read, with the
  engine identity and the drawing's sha256; the router routes one floor at a time, so an answer on one floor does not
  recompute another's routing. `stage-cache.json` and the job result say what was reused and recomputed; the app offers
  "recalculate everything". Tests compare cached rounds with full recomputes (`tests/test_v51_stagecache.py`).
- **Integration round 9:** `legend.corridor_links` is a list of every answer (a later "edit stage" never erases a join and
  applies only to the boxes still off the riser's piece); an answer that cannot be applied is listed
  (`L-ANSWER-NOT-APPLIED`) and shown on the room's next card; door options carry their place (`o|d|s<x cm>_<y cm>`) and are
  offered only on both regions' edges; options and reasons name regions as "<name> (R<n>)"; pending agent requests are
  restored with the cached stages; each corridor piece has its own colour; the job result carries the completeness counts.

## 5.0
Engine 5.0 is a new bundle beside 4.1 (design `docs/superpowers/specs/2026-12-11-engine-5.0-design.md`, plan
`docs/superpowers/plans/2026-12-11-engine-5.0.md` of the MedGas 2 repository). Baseline before any change of behaviour:
the 4.1 suite, `657 passed` (349.61 s). Milestone A (engine side, command line). The marked-drawing and auto-planned modes
are unchanged; everything below belongs to the new **legend mode**
(`python -m medgas_architect.pipeline IN.dxf OUT --unit m --legend [--answers A.json] [--learning STORE.json]`,
`api.run_job(..., mode="legend")`). No drawing prepared with the legend exists yet: the rules are tested on synthetic
drawings and run on three earlier hospitals without their pipes; their generalisation is unproven.

- **Legend library** (`tools/build_legend.py`, `medgas_architect/legend/`): the engineer's legend of 2026-12-10 as product
  data: `legend.json` (38 placed blocks: role, unit type, services with counts, rooms served, fingerprint) and `legend.dxf`
  (those blocks only). Where a description row disagrees with the block's name and content the content wins and the
  disagreement is recorded (`description_conflict`: 3 rows). The pendant's row states no services: `services` is null.
  Spellings in `legend/aliases.json`, room words in several languages in `legend/rooms.json`.
- **Recognition** (`legend/recognise.py`): every INSERT (also nested in plan blocks, and GROUP objects) is a legend block
  by exact name, normalised name or fingerprint (renamed, turned, mirrored, uniformly scaled), or none; a near match is a
  question, never a decision. Loose entities of an exploded block that were not regrouped are not recognised.
- **Sheet frames and far-off entities** (`understand/frames.py`, all modes): a rectangle around a plan with nothing of the
  plan attached, no door on it and clearance from the plan is a frame and leaves the reading, with its title cell; an
  outer wall is never taken as one; uncertain outlines are a question (`sheet_frame`). Groups of entities more than
  1,000 m from the main drawing are left out and listed (they exhausted the memory of the floor finder).
- **Doors and corridors** (`understand/corridors.py`, `config/corridors.json`): door openings from drawn swings (arc and
  leaf: the arcs are now kept by the extraction), door symbols and wall gaps; corridor proposals per floor from room
  words and from shape and doors; each room's access: corridor door, no corridor door (named neighbours), no door found,
  open to corridor. A corridor is confirmed by the engineer, per floor, on a picture.
- **Block proposals** (`plan/proposals.py`): room kind -> legend block; one unit per drawn patient position at its head
  wall, else one on the wall facing the door, ASSUMED; capacity of bridges and columns asked; risers at shafts beside a
  confirmed corridor; valve boxes in the corridor beside the group's door nearest the riser (a gas no legend box carries
  runs past the box and is listed). Picture questions grouped by kind (`questions.json`, stage `legend`); answers in the
  answers file, section `legend`. Nothing proposed is used without an answer. Drawn legend blocks are kept.
- **Corridors only** (`plan/from_legend.py`, `Prefs.corridor_only`): the existing grid router, constrained: the bundle in
  confirmed corridors, a room only through its corridor door, never through a wall. No second router; calculation and
  export are the existing ones. A unit that cannot be reached keeps a red ring and an item with the reason.
- **Completeness** (`validate/completeness.py`): every unit checked service by service on the routed network; the run
  says COMPLETE or INCOMPLETE first (console, `legend-result.json`, Summary sheet, sheet "Completeness").
- **Labels** (`export/labels.py`): text height from the written scale, else from the room names; one label per section
  beside the pipe on `MG-LABEL`; a label that would overlap a label, a block or a pipe is shifted, else omitted and counted.
- **Learning store** (`learning.py`, `docs/LEARNING_STORE.md`): answers stored with the question kind and its exact
  evidence; reused only on an exact match of an entry that is not DISPUTED; reused answers are marked learned.
- A floor whose questions are settled is routed while another still waits; waiting units are listed with the reason.
- **Riser by a click on the floor picture** (`plan/proposals.py` `clicked_riser`, `legend_mode.write_transform`): every
  card picture has its world-to-pixel transform beside it (`questions/<card id>.json`, `medgas-picture-transform/1.0`:
  origin, scale, flip_y, drawing units, metres per unit). A riser card carries `pick` (kind `point`); the app turns a
  click into drawing coordinates and writes `legend.risers[floor] = {"kind": "riser", "floor", "point": [x, y],
  "source": "engineer-click"}`. The engine refuses a point outside the floor's building outline or inside a wall, else
  moves it to the nearest confirmed-corridor cell within `riser_click_snap_m` (3.0 m, provisional, the basis of
  `riser_reach_m`; refused when none); a refused point is item `L-RISER-POINT` (fix) with its reason and the card is
  asked again with `subjects[0].rejected`. An accepted point has provenance engineer and is routed from. The numbered
  candidates and "none" stay. No card asks for the source/plant position in legend mode: none is added.
  Tests `tests/test_v50_riser_click.py`.
- **Riser card picture shows where a click is accepted**: the riser card's picture fills the floor's confirmed corridors
  (`picture.regions`, light blue) and `pick` names the tolerance (`tolerance_m` = `riser_click_snap_m`) and what is
  filled (`shows`), so the card text can state it. Before, the picture showed line work only and a click in a visible
  but unconfirmed corridor was refused ("no confirmed corridor within 3 m"). The transform is unchanged (a corridor-cell
  centre to pixels and back within 1 px).
- **Fix round of 2026-12-11 (the first real drawing partly prepared with the legend; it is now a regression case, not
  proof of generality).** Principle kept: what is not understood is asked as a picture question with ranked suggestions,
  and may be described in free text; nothing is ignored and nothing proposed is used without an answer.
  - *Check in legend terms* (`legend_mode.check`, `legend-check.json`): the application's check of a 5.0 project ran the
    marked-drawing reader (units "outside every MG-ZONE polygon", blocks "ignored"). The legend check lists the standard
    blocks by kind, count, floor and evidence, what will be asked, what was kept as placed, frames removed; no
    marked-drawing item exists in it.
  - *Old names from the legend file* (`tools/build_legend.py find_aliases`, `legend.json` 1.1 `aliases`,
    `ambiguous_aliases`): other definitions of the legend file with the same fingerprint are the block's old names
    (12 blocks have one). Evidence level "alias name" when the content is the legend's; an old name on a close older
    drawing of the block, a block drawn at another size than the legend's (also under its exact name), and an old name
    standing for several blocks are questions listing only their candidates, the likely one suggested. The fingerprint
    itself was already invariant to scale, mirroring and rotation (tested again here).
  - *Unknown blocks* (`recognise.py gas_clues`, `nearest`, `fingerprint_id`; card `unknown_block`): a block that is no
    legend block but looks like medical gas (its layer, its name in the existing equipment vocabulary, outlet symbols or
    gas texts inside it) is one question per block name, every place marked: the nearest legend blocks first (share of
    primitives in common, with the reason), then the rest of the legend, "not a medical-gas item", "plant or source
    equipment". Learned by the fingerprint of its content: the same content on another drawing is not asked again,
    another content under the same name is. Blocks too large to fingerprint are asked on every drawing.
  - *Free text* (`answers.legend.descriptions`, by card id): a question described in the engineer's words keeps its
    default, is listed (`L-DESCRIBED`), is kept in the learning store as "Engineer's description, not applied
    automatically", no longer counts as waiting (`questions.summary.open`) and unblocks nothing.
  - *Placed blocks are kept*: a recognised terminal unit is a unit wherever it stands on a floor (before: only in a room
    whose text reads as a legend room kind and whose block was answered); its room gets no proposal. Drawn valve boxes
    are offered with the units nearest to each (nearest drawn box of the floor that carries the unit's gases) and used
    when accepted; a drawn box no unit goes to is listed. A unit in no room the reading found is listed (`L-UNIT-NO-ROOM`).
  - *Where a block stands*: hatches drawn in a mirrored plane (extrusion (0, 0, -1)) were read without their own
    coordinate system, so a block's box reached to the mirror image of its place; a block is placed by the middle of
    its geometry, not by its insertion point (a base point can lie far off).
  - *Sheet frames* (`understand/frames.py`): the line merge swallowed the frame edges of sheets side by side whose
    coordinates differed by a few centimetres (cause of three "uncertain" frames); every line of a multi-line frame
    and the field above its title strip is a frame when nothing is attached to it and no door stands on it. What a
    floor's region holds outside its sheet frame (a plant detail above the sheet) is a question (`floor_part`, "not part
    of the floor" suggested; `answers.legend.floor_parts`); only the answer cuts the floor, and the blocks there wait.
  - *Pipes already drawn* (`understand/drawn_pipes.py`): lines drawn directly on gas layers are never walls in legend
    mode. A drawn network (at least 10 m on the floors AND reaching at least 2 placed units or boxes within 0.5 m; all
    provisional) is asked about first (`drawn_pipes`: calculation only / route anew / stop); other such lines are listed
    with their length (`L-GAS-LAYER-LINES`).
  - Tests: `tests/test_v50_check.py`, and additions to `test_v50_legend.py`, `test_v50_frames.py`,
    `test_v50_proposals.py`, `test_v50_learning.py`.
- Thresholds of 5.0 are provisional and say so where they are defined.
- Tests: `tests/test_v50_*.py`, builder `tests/synthetic_e5.py`.

## 4.1
- **Recurring marking slips are assumptions, not one fix per block** (task Z; `equipment/read.py`, settings in
  `config/conventions.json` `marked_drawing_assumptions`; tests `tests/test_v41_assumed_marks.py`):
  - *Near-zone unit* (rule `nearest_zone`): a terminal outside every MG-ZONE polygon whose distance to the nearest polygon
    is at most `zone_snap_m` (1.0 m, measured in metres whatever the drawing unit) belongs to that group when every other
    group is at least `zone_snap_margin_ratio` (2.0) times farther. Farther units, and units about as near two groups,
    stay `no_zone` (fix); the ambiguity is written in the issue.
  - *Unit on a non-gas layer* (rule `non_gas_layer`): a terminal-unit block on a non-gas layer inside a group whose own
    name or labels declare its gases (basis `name` / `block labels`) is read with those gases. A block that declares no
    gases (a count, a type or nothing) stays `terminal_off_gas_layer` (fix); a block standing on a unit already read on a
    gas layer is not read twice. Only blocks that stay unread are counted in `ignored`.
  - *One item per floor and rule*: `plan["assumed_terminals"]` (also `equipment.json` `assumed`) feeds the run's check
    (`validate/invariants.py` `assumed_items`: `I-ASSUMED-ZONE-<floor>` / `I-ASSUMED-LAYER-<floor>`, level confirm) and
    the app's drawing check (`zone_assumed` / `layer_assumed`, every place listed). Each unit is marked `ASSUMED <id>` on
    the grey layer `MG-CHECK-ASSUMED` and listed under "Marked places" in the workbook sheet "Items to check" with its
    reason; its demand carries the reason and needs the engineer; its position state is `assumed`.
  - *Ranked evidence, one principle* (`equipment/read.py` docstring, `docs/INPUT_CONVENTIONS.md`): what the block declares
    (name > attributes > labels inside its definition) > the layer it sits on > the geometry around it. A stronger,
    unambiguous clue settles the element as assumed; conflicting clues (name against attributes or labels), two groups
    about as near, or two slips on one element (a non-gas layer AND outside every ring) are never guessed.
  - *Block attributes* (`vocab.gases_of_attributes`, `read.unit_gases`): an insert's attributes that name gases ("O2, VAC",
    "O2/VAC/MA4", or a gas tag with a positive count) declare its gases (basis `block attributes`), after the name and
    before the labels; a block with an unknown name whose attributes list gases is a terminal unit.
  - *Declining a rule* (`read_equipment(assumptions_off=...)`, `project["assumptions_off"]`): the engineer's "exclude all"
    for a rule puts its units back among the items to fix, as in 4.0; the app passes it to the check and the draw.
  - *Review round 1* (`tests/test_v41_review_r1.py`):
    - a block is terminal-like by its name or definition only; attributes give the gases of such a block, never its
      role. Blocks that list gases without being terminal-like (room tags, room-data and schedule blocks) are not read
      and are listed once per floor (`service_block`, check `service_blocks_not_read`, look only);
    - rule `nearest_zone` needs room evidence (`read.room_evidence`, setting `zone_room_overlap_min` 0.5): the unit's
      own room lies mostly inside the ring, or no wall lies between it and the ring; a unit in an un-ringed room back
      to back with a ringed one stays `no_zone`, with the reason;
    - an off-layer unit symbol within `duplicate_symbol_m` (0.5 m) of a unit marked on a gas layer in the same room is a
      duplicate, not a second outlet, listed once (`duplicate_symbol`, check `duplicate_symbols`);
    - "exclude all" (a declined rule) leaves its units out of the runs and lists them once (`zone_excluded` /
      `layer_excluded`, `I-ASSUMED-XZONE-` / `-XLAYER-`, markers EXCLUDED), never as fix items; the check stays ready
      and the group offers "restore";
    - settings read once (cached); markers say ASSUMED / EXCLUDED / DUPLICATE / NOT READ.
  - *Review round 2*: evidence from the room counts only where walls were read near the unit (`wall_evidence_radius_m`
    3.0 m). Where none were read (an unread wall layer, walls inside a large block, an unbound xref) "no wall" cannot be
    told from "wall not read": the unit is a *proposal* (`zone_proposed` / `duplicate_proposed`, `I-ASSUMED-PZONE-` /
    `-PDUP-`, markers PROPOSED), left out of the runs until the engineer accepts the proposal of that rule
    (`project["proposals_accepted"]`); then it is read and its item records the acceptance. A passing line test says
    "no wall read between". A symbol beside a marked unit is a duplicate only when the gases it declares are among the
    marked unit's; otherwise it is a CONFLICT item to fix.
  - A drawing without such slips gives the same network and calculation as 4.0 (CI sample pinned).
  - Tests: `tests/test_v41_assumed_marks.py`, `tests/test_v41_assumed_property.py` (property test over turned zones in
    m / cm / mm), `tests/acceptance_6c/test_rule_z_assumed.py` (runner, Arabic and French layer and block names, cm and
    mm, turned frames, attributes, partial gases, conflicts, a declined rule).

## 4.0
- Source moved into the MedGas 2 repository (`engine/`); the engine is developed and tested here from now on.
- Reproducible bundle builder: `tools/build_bundle.py <src> <out_zip>` writes the runtime bundle with sorted entries,
  a fixed timestamp and fixed permissions, so the same tree always gives a byte-identical zip (prints its sha256).
- Answers file `medgas-answers/1.0` (`answers.py`, `config/answers-1.0.schema.json`): symbol roles, label departments, and
  region-level answers (`regions`, `crossing`) tied to a region by a signature (floor name, centroid in metres, label). A
  signature that no longer matches is an orphan: reported in `understanding.json` `answers.orphans`, never applied.
  `run_job(..., answers_file=...)` loads it; engineer answers come after any agent override and win.
  An optional `notes` list (`{card, kind, text, not_sure}`) keeps the engineer's free text and "not sure" per question
  card; the engine reads past it.
- **Picture task** (`understand/region_pictures.py`, task `region_kind`, thresholds in `config/questions.json`): for unnamed
  regions (kind `unlabelled`, at least 4 m2) that hold an ambiguous or unresolved position, the agent gets the plan's own line
  work with the region ids written on it (`vision/regions/<floor>-<nn>.png`, at most 40 regions and aspect at most 3:1 per
  picture) and names the kind of each. Answers with confidence 0.8 or more and a kind other than `unknown` become region
  overrides `by: "agent"`; the engineer's answers are applied again afterwards and win. Demands are recomputed once. Every
  answer, weak ones too, is kept in `understanding.json` `pictures`. The contract takes a number 0..1 as confidence for this
  task only. With no provider and no cached reply nothing changes and the request is recorded in `agent-requests/`.
- **Question builder** (`questions.py`, `config/question_catalogue.json`): `build_cards("reading" | "crossing", state, model,
  network)` turns the reading into picture cards under the focused rule (spec 6.1): a `symbol_role` card for each family not
  confirmed or rejected that makes an unsettled position, a `room_kind_label` card for each distinct room label holding
  unsettled positions, one `room_kind_unnamed` card per floor for unnamed rooms the picture task did not settle, and, after the
  first drafted route, one `crossing` card per floor for the unnamed rooms a pipe crosses (`pass` / `no pass`). Every card
  carries its default ("assumed, not asked"), the agent's not-confident reply as a pre-selected suggestion (none without one),
  and, for rooms, the signature an answers file needs. Card ids are a hash of kind, floor and subjects, so they are stable.
  `write_questions` writes `questions.json` (`medgas-questions/1.0`) and `questions/<id>.png` (enlarged area, floor thumbnail
  top left). Sizes live in `config/questions.json`.
  Suggestions are keyed by subject key and use only values the card offers (`circulation` reads as `corridor`); "all as
  suggested" appears only when a subject has a suggestion; label cards group by the engine's own room-text key; positions
  without a region still get a whole-floor picture; `questions.json` carries a `summary`.
- **Mode** (`api.run_job(..., mode="auto")`): a drawing is marked when the equipment reader finds a terminal unit on a gas layer.
  `auto` routes the marks of a marked drawing (equipment mode, unchanged) and plans an unmarked one automatically; `equipment`
  and `auto-planned` force one. The mode is written to `job-result.json` (`"equipment"` | `"auto-planned"`). With
  `stop_after="plan"` an unmarked drawing returns after the reading. `understand.ask_pictures` asks the picture task for chosen
  regions outside `understand` (the crossing stage), with the same answer cache.
- **Three general faults** (first seen on a large test drawing; fixed by general rules, tested on synthetic floors in
  `tests/test_v40_atrium_faults.py`):
  - *Shaft size* (`understand/rooms.py`, setting `shaft_max_area_m2` = 30 in `config/conventions.json` with its reason):
    a label matching `shaft_vocabulary` makes a region a shaft when the region is at most 30 m2, or when nothing else
    says what the region is. A larger region with other evidence of its kind (a circulation text, the long-and-narrow
    corridor shape, or a department text) keeps that kind (a RISER tag in a corridor no longer closes the corridor); the
    overruled label is written in the region's notes and listed for the engineer as plan item
    `P-SHAFTLABEL-<floor>-<region>` (label, area, kept kind), in both planning modes. A large region labelled only as
    a shaft (a lift bank) stays a shaft. The drawn-cross shaft rule is unchanged.
  - *Zero routed is not done* (`api.run_job`): a run that routes 0 of its planned outlets (at least one) ends with status
    `stopped`, the most frequent reasons in the message; outlets, files and the detail are still in the result.
  - *Upsizing past a maxed section* (`calc/calculate.py` `_size`): the section to enlarge is chosen among the sections
    that can still grow (same order and tie-breaks as before); the gas stops with "largest table diameter still
    insufficient" only when none can. Results are unchanged wherever no section reached the largest table diameter.
  - *Terminals off the gas layers inside a group* (`equipment/read.py`): a terminal-unit block (same name/definition
    rules) on a non-gas layer inside an MG-ZONE group is reported as issue `terminal_off_gas_layer` with its place and
    group (it gets no gas); the app's check shows it as a "fix" item. Such blocks outside every group stay counted in
    `ignored` only.
- **Reading faults of blind test 1** (general rules, tested on synthetic floors turned through a sweep of angles in
  `tests/test_v40_b1_reading.py`; marked drawings give the same network and calculation as before, pinned there):
  - *Rotation* (`understand/rooms.py`): the corridor shape test measures a region's length as the long side of its
    minimum-area rectangle (`oriented_extents`), not of its axis-aligned box, which on a turned drawing is longer than
    the room (7.5 x 6 m bed rooms at 15-60 degrees were read as corridors and their questions lost). `line_of_sight`
    no longer slips through the corner pair of a wall rasterised as a staircase.
  - *Shape is not enough to drop a bed* (`understand/demand.py`): a position of a confirmed patient role (vocabulary,
    engineer or agent) in a space read as circulation from its shape alone (no circulation text) is `ambiguous`
    ("holds a patient position") instead of `excluded`; the space keeps the kind `circulation` (routing unchanged)
    and gets a note (`note_bedded_shape_circulation`); the picture task and the unnamed-room card include it. A region
    the engineer or the agent answered is never reopened (its shape notes are dropped by the answer). Positions of an
    unconfirmed role keep their earlier outcome.
  - *Unnamed rooms asked as unnamed* (`questions.py`): a position whose own region carries no name and whose label
    came by line of sight from another region is asked in its region's unnamed card, not under that other label.
  - *Lost outlet* (`plan/grid.py`, `api.py`): in the automatic planner a routing cell is passable only when every gas
    of the parallel bundle drawn at it stays out of regions read as outside or exterior (`Prefs.envelope_clearance`;
    an upright floor routes as before; off in equipment mode, whose
    export fits the offsets); on a turned drawing an outer gas was drawn outside an oblique outer wall and the check
    found the outlet invalid. `job-result.json` `outlets.not_routed` now lists every planned outlet the check does not
    find connected (router failure, the floor's failure such as no riser, or the check's finding), never an empty list
    when fewer outlets are routed than planned.
  - *Unknown room names* (`understand/rooms.py`, `understand/demand.py`): a named room whose names no vocabulary reads
    and that neither the engineer nor the agent decided keeps its kind for routing but carries the note
    "room name not recognised"; its positions of a confirmed patient role are `ambiguous` with that reason instead of
    `excluded`, so a `room_kind_label` card is built (unconfirmed roles keep their earlier outcome). A label answer settles them. Recognised non-clinical names and
    rooms named only by codes or numbers are unchanged.
- **Never silently wrong** (task M, `validate/invariants.py`; owner decision 2026-12-09: what the run cannot settle reaches
  the engineer as a visible item instead of being fixed case by case). At the end of every draw run (and of a resumed
  run) the engine checks its own outputs: `I-OUTLETS` (routed + listed not routed = planned; every outlet not routed has
  id, floor, position and reason), `I-ENVELOPE` (no pipe segment outside the building by the validator's own test; one
  item per connected run of one gas), `I-PRESSURE` (each gas within its limit, or the worst terminal, drop and limit are
  named together with the sections of that path still below the largest diameter the gas uses; a section without a table
  value is a "not calculated" item). On the questions stage `I-ANSWERS` reports a card about a subject the answers file
  already answers. Each breach is a `for_engineer` item `{id, question, note, code, level, gas, floor, where_m, message}`,
  a row of the workbook sheet "Items to check", and, when it has a place, a circle (0.5 m) with its code on layer
  `MG-CHECK` of the output DXF (outlets not routed too). `check-items.json` holds the items, `not_routed` (with
  `where_m`) and the state of every position (`settled | assumed | unknown | failed`); `job-result.json` adds
  `outlets.states` and `outlets.not_routed[].where_m`, and the message starts "Done with N items to check" (N = outlets
  not routed + for_engineer items). Nothing is re-routed or re-sized: network.json and calculation.json are unchanged.
- **Vocabulary** (configuration only, `config/conventions.json`): shaft words `SCHACHT\b` (German compounds such as
  INSTALLATIONSSCHACHT read; SCHACHTEL does not), `\bGAINES?\b`, `\bŞAFT\b`, `\bCAVEDIO`, `\bDUCTO\b`, ШАХТА, مجرى, شافت
  (Arabic and Cyrillic unbounded so an article prefix reads); gas-layer words `gas_layer_words` (SAUERSTOFF, OXYGÈNE,
  SURGICAL AIR, MEDICAL AIR alone; VAKUUM, VIDE, DRUCKLUFT, AIR only in a medical-gas name, `medical_context`: MEDICAL GAS,
  MED GAS, GAZ MEDICAUX, MEDIKAL GAZ, MEDIZINISCHE GASE, MGPS, MG- prefix; a plain GAS or GAZ is fuel gas and not enough,
  so NATURAL GAS AIR or GAZ VIDE are not gas layers; AIR and DRUCKLUFT yield to a specific gas id). Every vocabulary of
  the file is matched ignoring case and diacritics.
- **Items with a place are marked** (review I3): P-SHAFTLABEL plan items carry `floor` and `where_m` (region centroid) in
  plan.json and `for_engineer`, and get an MG-CHECK marker and a row in "Items to check". A resumed run replaces the
  MG-CHECK markers instead of adding a second set.
- **Shaft label kept against other evidence** is listed (`P-SHAFTLABEL`): a small room the rule keeps as a shaft although it
  also carries a circulation or department text is no longer decided silently (its kind and the routing are unchanged).
- **Final fix wave** (plan 2 final review and Task 7t; general rules, tested in `tests/test_v40_fixwave.py`; marked drawings
  give the same network and calculation as before, pinned on the CI sample):
  - *Shaft label only for a small region* (Task 7t F4, `understand/rooms.py`): a shaft label makes a region a shaft only
    when the region is at most `shaft_max_area_m2` (30 m2, reason and measurements in `config/conventions.json`). A larger
    region keeps the kind it has without the label, whatever else it carries, and is listed (`P-SHAFTLABEL`, marker on
    MG-CHECK). Replaces "a large region labelled only as a shaft stays a shaft": on one test hospital a 3,900-4,800 m2
    open-plan region per floor carrying a RISER tag closed every route (0 of 900 routed).
  - *Zone marks are never room names* (final review I1): a text on a zone layer (`zone_layer_patterns`) is not a room-name
    candidate (`rooms.is_zone_mark`). The questions job builds no reading card for a marked drawing (the app's runner).
  - *Answers that no longer match the drawing* (final review I2): an orphan keeps its place, label and answer; it is an item
    `I-ORPHAN` (questions result, draw result, workbook, marker). Region signatures sort their labels and the match ignores
    the order of the words (M4), so a re-saved DXF does not orphan an answer.
  - *What was silent is an item* (Task 7t F1-F3, `validate/invariants.py`), one item per floor, one marker per place:
    `I-POSITIONS` positions left open (marker `OPEN <id>`); `I-WALLS` wall crossings the independent verifier finds needing
    the engineer's authorisation (G7 UNVERIFIED, confirm) or against the policy (G7 FAIL, fix) (marker `WALL`); `I-ENVELOPE`
    also takes the verifier's G1 (pipe not provable inside the building; marker `ENVELOPE` per run of segments). The
    verifier keeps its G7 and G1 lists whole (other checks stay capped at 400). The places are listed in `check-items.json`
    `markers` and on the workbook sheet "Items to check" ("Marked places"); the run message counts the items.
  - *Marker layers* (re-review N1): confirm-level places go on their kind's layer in grey (ACI 8): `MG-CHECK-WALL`,
    `MG-CHECK-OPEN`, `MG-CHECK-ENVELOPE`; `MG-CHECK` (red) keeps what needs action, fix-level markers included. A resumed
    run removes exactly these four layers' entities (never `MG-CHECK-FAIL`). The workbook's "Marked places" names the
    layer of each place; markers carry `level` in `check-items.json`.
  - *A floor with nothing routed names its cause* (`I-STOPPED`): the router's failure for the floor, or the region the riser
    or source stands in when no pipe may pass it, or the most frequent reasons; a stopped run's message quotes it.

## 3.3 (2026-12-07)
One defect with one root: the gases of a unit were read from the block NAME only. Checked against the engineer's own
block library and quantities workbook, the name misreads 8 of his blocks (a bed-head unit named "6 gases" has six
outlets of three services; the engine drew five services). v3.1 and v3.2 are kept unchanged beside this version.
Rules are general: none names a block, a drawing or a result.
- **Gases from inside the block:** `equipment/definition.py` reads the BLOCKS section in one pass and takes, for every
  block, the gas labels written inside it (whole texts only: `O2`, `Vac`, `Air`, `Air7`...; spellings are settings,
  `conventions.json` `gas_names_in_text`), the outlet symbols named by a gas and the outlet symbols on a gas layer,
  through nested blocks. Order for a terminal unit: an engineer rule, then gases written in the name, then the labels
  inside the block (`block labels`), then the old readings from type and count (still shown as assumed).
- **A number in a terminal's name is its outlet count.** Outlets per gas are recorded only when the labels add up to
  that number; otherwise they stay unknown. Flows were and are counted per unit position, not per outlet.
- **A block with an unknown name and gas labels is a terminal unit** on its own evidence (before: only inside an
  AVSU group, with the bed-head default). A role the name gives (AVSU, plant, line valve) is never overridden.
- **Valve boxes:** the valves a box lists inside its block are its gases (before: a set assumed from the count, which
  put AGSS into 5- and 6-gas boxes). When a group needs a gas its box does not list, the plan says so
  (`P-AVSUGAS-<group>`); the pipe is still drawn past the box and the engineer confirms how that gas is isolated.
- **Name against labels:** when the name gives a full gas set that differs from the labels, the name is used and the
  difference is reported (`gas_name_vs_labels`), never settled silently.
- **Count spelling:** `5 GASESS`, `5 GASES2` are read as a count.
- **Line valves:** a block named with a size (`LV 28 mm`, `BALL VALVE 22`) is a line valve, never a terminal unit
  (v3.2 counted it as a unit with the bed-head default when it stood inside a group).
- **No riser anywhere:** when groups exist but no floor that holds them has a riser mark, the run stops with that
  reason instead of finishing with 0 outlets routed.
- **Test tool:** `equipment/strip.py` no longer fails on entities whose vertex list holds plain points (MLINE, MESH).
- Unchanged where a block has no labels and no gases in its name (a pendant drawn as plain geometry): the engineer
  marks its role in the name, as before.
- Not in this version: several risers on one floor; dead stubs; the feed of a valve box none of whose units
  connected; a layer/colour disagreement on a drawn line.

## 3.2 (2026-12-07)
Corrections found by an independent review of a first real test in the desktop application (a 300-bed, two-floor
drawing no rule had seen). v3.1 is kept unchanged beside this version. Rules are general: none names a drawing, a
coordinate or a result of that test.
- **Riser:** every gas ends on the riser circle the engineer drew for it. v3.1 kept only the centre of the row of
  circles, moved it to the nearest passable routing cell and ended all pipes there (2 to 5 m from the circles on the
  test drawing). The circles are now carried through plan and network (`risers[floor].by_gas`); the exporter draws
  the last piece of each gas from the routing cell to its circle (xdata level `riser-tail`), and the calculation
  counts that length in the riser section. A gas with no drawn circle gets no tail. Two circles of one gas in the
  row are reported (`repeated_riser_gas`).
- **Last piece at a unit:** the per-gas drawing offset is no longer applied past the unit on the wall it hangs on
  (`terminal_gas_points`), and at any network point the offset is reduced (1, 1/2, 1/4, 0) until the way to the
  offset position is clear of walls, structure and outside regions (`fitted_offset`). Valve points, ports and riser
  tails use the same fitted offset. v3.1 drew the outer gas inside or beyond the wall.
  A reduction that would lay a gas's line on another line of the same gas that the network does not join it to
  (a branch beside its valve touching the main) is taken back to the full offset (`resolve_offsets`).
- **Department of a unit:** a pendant or column says "theatre" on its own only when it carries a theatre-only gas
  (N2O, AGSS, surgical air, CO2). With bed gases only, in a room that names another department, the room stands
  (a ceiling column in an ICU). A unit whose gases are not known keeps the v3.1 reading; a unit with a theatre gas
  in a room named otherwise stays theatre with the conflict shown, as before.
- **Zone layer spellings are settings:** `config/conventions.json` `zone_layer_patterns` (rings: MG-ZONE, MG-ZONES;
  labels also on MG-ZONE-ID / -NAME / -LABEL / -TEXT / -TAG). v3.1 read the one name MG-ZONE.
- **Workbook:** a section that ends at a unit whose drop is not applied says `NOT INCLUDED` in the "Unit drop"
  column, and the Audit sheet says the pressure margin is larger than the real one until the levels are set.
- Not changed, waiting for the engineer: whether an anaesthesia preparation room counts as a theatre; the pipe and
  outlet levels for the drop; real storey heights instead of 5 m per crossing.
- Not in this version (known from v3.1, still open): dead stubs that feed nothing; the feed of a valve box none of
  whose units connected.

## 3.1 (2026-12-05)
The engineer's rules of 2026-12-05 entered the strict rule book (ENG-010..110) in code and in the agent prompt.
New rule types: `route.forbidden_fixtures`, `sizing.start_diameter`, `sizing.min_diameter`,
`terminal.theatre_pendants`, `check.gas_companion`, `check.gas_rooms`, `note.design`.
- Closed spaces: toilets, showers, drain/sewage rooms, dirty utility, waste, chemical rooms, lifts, water
  tanks/treatment, flammable stores (by room name) and basins/sinks (by block). A region shared by a room and a
  closed space is divided among its names and marked units; only the closed share is shut. The drop to a unit may
  not cross a closed space (failure with a red marker).
- Sizing: his starting and minimum diameters by gas, beds, theatres, department, length and hospital size, as
  minimums under the HTM 02-01 pressure sizing. AGSS now gets diameters. VAC final branches of 5 m or less start at
  15 mm (was 22 mm everywhere); CO2 starts at 15 mm (was 12 mm).
- Theatre pendants: gases and outlet counts by speciality and role; unnamed speciality = general surgery; a gas
  without a riser on the floor is listed, not invented. Theatres count once per room in the flow formulas.
- Router: cells at a terminal unit are kept for its zone. A unit named NICU is NICU before its type.
- Application entry point `medgas_architect.api.run_job` (one call, one `job-result.json`, never raises, the agent
  key only from the environment) and `docs/APP_INTEGRATION.md`.
- Excel: minimum and its rule per section; outlets per pendant. Tests 184 → 256. Code review of the rule entries: department conflicts between unit type and room name shown, VAC 15 mm only on the pipe to the first split, hospital-size rules UNVERIFIED on an estimated size, tighter room-name patterns.

## 3.0 (2026-12-03)
Equipment-given mode (`--equipment`): the engineer marks source, risers, AVSUs, terminal units and AVSU groups;
the package routes, sizes and draws in his style. New: `equipment/` (reader, vocabulary, test-input builder),
`plan/from_equipment.py`, `export/engineer_style.py`, `rules/` (strict engineer rule book), learned style
(`config/learned_style.json`, `reports/V3_PATTERNS.md`), `experiments/v3/` (input builder, pattern learner,
agreement score, comparison images), Claude Code setup (`CLAUDE.md`, `.claude/`, `.mcp.json`). Router: wall band in
every space, room cost 1.3, wall crossing 40 (chosen on the learning drawings), orthogonal drops. Review fixes:
unverified is never a pass, missing rule book stops, nothing routable stops, defaults flagged. Tests 87 → 126.
After the first held-out run (Hospital 7, failed on reading the drawing) and the learning finals: a gas named inside
a layer name in any language; floors and walls drawn inside inserted plan blocks; stacked plans joined by a stray
line split between their titles; overlapping AVSU-group rings keep their own labels; A* never stops on a fixed budget
(Karbala trunk 0/83 → 81/83 connected). Code-review round on those fixes: frames inserted as blocks never outline
a floor; titled tower floors smaller than the podium are floors; room names inside plan blocks are read; other
building services are not gas layers; an unreachable target is refused at once; the independent verifier reads walls
inside plan blocks; T-junction splitting is linear (the validator had never finished on Hospital 7). Tests 126 → 184.


## 2.1 — 2026-11-29 (built on 2.0)
Thirty-three fixes, each from a demonstrated failure on Royal, Al-Warith, Karbala or Hospital 7 (reports/V21_FIXES.md):
room-name tags in blocks, multilingual not-patient veto, live agent contract + batching + confidence policy
(`confirmed_by: agent`), clearer room-category prompt, floor alignment as a graph over all floors by columns → labelled grid axes → vertical cores →
unambiguous footprint → distinct wall pattern (SciPy FFT), tested both ways, consensus of agreeing links, provisional source when none is drawn, provisional riser common to the served floors, floors ordered by level, floors crossed by rank,
ceiling pendants not columns, riser out of enclosed pockets, partition walls crossable inside the building
(structure stays hard), AVSU never on a trunk or riser cell, streamed DXF reading and memory release (Hospital 7),
`--resume-from`, sheet frame / title block treated as outside, verifier ports and mixed-cell rule, `OR` read as a
conjunction inside phrases, a source at the riser foot feeds the riser (validator and verifier), preflight profile, "not calculated" pressure status. Tests 43 → 87.

## 2.0 — 2026-11-29 (built on 1.0; v1.1 source unavailable)
- New: independent vector verifier (`verify/independent.py`, `config/verification.json`) run on every pipeline.
- Fix: AVSU isolation — network ownership on the routing grid (`plan/grid.py`, `generate/router.py`): a path shares
  cells only with its own network and crosses others straight, perpendicular, never at a vertex; AVSU cells are
  backbone leaves, unique and at least 1 m apart.
- Fix: exterior-label regions are impassable (`understand/rooms.py`, `config/conventions.json`); restricted labels
  get a cost (`Prefs.cost_restricted`).
- Export: per-gas valve points at every AVSU (`MGA-VALVE`).
- Tests: 21 → 43 (12 verifier cases, 5 mutation tests, 2 verifier properties, 2 isolation tests, 1 regression from a Hypothesis counterexample; the 21 earlier tests kept and passing).
- Fix: terminal connector shares the rounded network node (latent since 1.0; found by Hypothesis).
- Fix: explicit stop instead of a planner crash when nothing is plannable (found on the held-out drawing).
- Experiments E1–E8 with pre-registered thresholds; no machine-learning model shipped.

## 1.0 — 2026-11-28
New package (separate from MedGas-Unified, which is unchanged). Understand → Plan → Generate → Validate.
- Hospital Understanding Engine: recursive block extraction, family/geometry classification, multi-scale room
  segmentation, X-mark shafts, demand registry with statuses, diagnostic maps, grouped questions.
- Royal diagnosis: three root causes fixed at their source, each with a failing synthetic test before the fix.
- Hierarchical planner (source, aligned riser, zones/AVSUs, circuits) and hierarchical generator (trunk → zone →
  room → terminal) with a bundle-aware clearance.
- Calculation on the generated tree with the v1.6 engine reused unchanged; non-monotonic diversity guard.
- Independent validator that reads the exported DXF; one Excel workbook carrying the validator's status per demand.
- Agent contract 1.0 with request- and item-level validated caching.
- Routing pattern library from two hospitals' drawn networks (RP-01…RP-10).
