# MedGas 2 — design (2026-12-08)

Status: short design approved by the owner on 2026-12-08 ("start writing the document and building MedGas 2").
Section 6.1 added after the agent trial, with the owner's approval (2026-12-09). This is the full version of that design. The repository starts as an unmodified copy
of MedGas Desktop 0.3.8 with its bundles (first commit); the first application is frozen in its own repository and
is never changed by this work.

## 1. Intent and why

Eng. Mohammed Rabee designs medical gas pipe networks for hospitals. By hand, one hospital takes him a long time,
up to a week (owner's statement; no finer measurement exists). The first application routes, sizes and calculates,
but before a drawing can enter it Mohammed must prepare it in AutoCAD by ten rules. The owner judges that these
rules cost too much time, that Mohammed will certainly get them wrong, and that he will tire of the program.

MedGas 2 removes the preparation. Mohammed looks at the drawing briefly, loads it as it arrived, answers a short
set of picture questions inside the application, and gets routes he then corrects by hand and an exact
calculation. Success, in the owner's words: the application completes a large part of the task and saves about
80% of the time. Mohammed wants the time; that is the whole point.

## 2. Goals, non-goals, anti-goals

Goals
- G1 No preparation in AutoCAD. The ten rules of the first application are not asked of the engineer.
- G2 After loading, Python and the AI agent read the whole drawing without the engineer.
- G3 The engineer answers about 15–20 picture questions per drawing (target; measured, see 9). Each question shows
  an enlarged picture of the place with the whole floor small in the top-left corner, like the first
  application's problems page. Answers are a button, a click on the picture, or text.
- G4 A question is about a kind, not a place: "this symbol appears 170 times, what is it?" One answer applies to all.
- G5 Placing AVSU boxes, the source and the riser is one question per floor, on the whole floor picture with zoom.
- G6 A stronger agent role in reading the drawing: it answers questions before the engineer sees them, may add
  questions, and turns free-text answers into engine commands. The engineer reviews after it; small agent
  mistakes are accepted because of that review.
- G7 From the draw step on, the flow is the first application's: draw and calculate, the engineer's corrections
  on MG-ROUTE in the edit file, recalculation, a DXF with his corrected routes as gas lines in their colours, and
  an exact Excel workbook from the approved tables and rules.
- G8 Same drawing + same saved answers + same versions ⇒ identical engineering results.

Non-goals (this version)
- Better routing style. Routes only need to be good enough that correcting them is faster than drawing from
  nothing. The owner stated route paths are not important because Mohammed corrects them.
- A free drawing canvas or any CAD editing inside the application beyond clicking positions on a floor picture.
- Any change to the first application, its repository or its installed copy.
- Measuring Mohammed's hours before starting (owner: not needed).

Anti-goals (failure even if it runs)
- An agent reading entering the calculation without code validation or without being recorded as an assumption.
- A question list so long the engineer stops reading. Above the limit, questions become stated assumptions listed
  in the report, never hidden ones.
- A rule, word list or threshold fitted to one hospital (project instruction 1).
- The agent taking any part in sizing, flow or pressure calculation.
- Unknown shown as zero, or an estimate shown as confirmed (project instruction 4).

## 3. Constraints

- Base: MedGas Desktop 0.3.8 (Electron shell + Python runner) and bundles medgas-architect 3.3, medgas-repair 0.2,
  medgas-recalc 0.2. Engine entry `medgas_architect.api.run_job`; the check runs the engine to its plan stage.
- The engine already holds: nested-block extraction, unit check, floor split, room segmentation on a 0.10 m grid,
  symbol-family classification with an agent task (`classify_symbol_families`, JSON Schema, cached and replayed),
  engineer decisions by family, `project["source"]` / `project["riser"]` overrides, older automatic zoning
  (`zone_link_m`, `max_zone_positions`), picture crops with frame checks (`runner/preview.py`).
- Known weak point to replace: building layers are given a role from the layer name only, and an unread layer is
  treated as a wall (`understand/rooms.py: layer_role`).
- Python 3.13; ezdxf, shapely, numpy, scipy, matplotlib, openpyxl, jsonschema. English for code, docs and tests;
  Arabic (and the existing English option) for interface text.
- Agent: Claude API, key entered in Settings and kept in the OS keychain as today. The key is never written to the
  repository, project documents, logs or problem reports.
- MedGas 2 installs beside the first application: its own name, bundle identifier, data folder and update feed.

## 4. Approaches considered

| | Approach | Trade-off | Decision |
|---|---|---|---|
| A | Guided wizard on an interactive floor canvas | Strongest for large hospitals; the largest build | Deferred |
| B | Picture question cards generated from a fixed catalogue, answered by button, click or text | Close to the existing problems page; smaller build; the engineer never sees a free canvas | **Chosen by the owner** |
| C | Keep marking in AutoCAD, shorten the ten rules, add a confirmation page | Was the earlier plan; still leaves preparation outside the app | Dropped by the owner |

Earlier documents `2026-12-08-preparation-rules-reduction-design.md` and `2026-12-08-medgas-normalize-design.md`
(in the first repository's local branch and the project documents) are superseded by this one. Their
content-based layer reading is kept here as section 7.

## 5. Flow

1. Load: DXF (DWG conversion is a later step, section 10). Bed count typed (optional as today).
2. Read (no engineer): extraction, unit, floors, building roles (section 7), rooms, symbol families, existing gas
   marks if any. Then the question generators run (section 6), the agent pre-answers, and the list is cut to the limit.
3. Questions page: cards in a fixed order of kinds (floors and unit first, then symbols, rooms, then placement,
   then zone assignment). Each card: enlarged crop with the subject marked, whole floor small top-left, the
   question, answer controls, "not sure". Placement cards show the whole floor with zoom and pan.
4. Answers are written to `answers.json` in the project (schema-validated). A changed answer that affects what
   was read re-runs only the reading, not the draw.
5. Check (as today, now mostly empty) → draw and calculate → complete connections (optional) → edit file →
   recalculate → results. Unchanged from the first application except that the engine reads `answers.json`.

## 6. Question catalogue

A question kind is data in a catalogue file, not code scattered in the engine. Each kind defines:
- `trigger`: the condition a Python generator checks (and whether the agent may also raise it);
- `picture`: what to render (crop of one example, whole floor, markers);
- `answers`: the allowed controls and values;
- `writes`: the field of `answers.json` the answer fills, and its JSON Schema;
- `grouping`: what one answer applies to (a symbol family, all rooms with the same label, a layer, a floor);
- `effect`: a number used to order and cut the list (how much of the result depends on it);
- `default`: the stated assumption used when the question is cut or answered "not sure" (may be "unknown, not routed").

Initial kinds (the builder may split or merge them; the set must stay a closed list):

| Kind | Trigger | Answer |
|---|---|---|
| floors | always | confirm the detected floors and their names; mark one to ignore |
| unit | unit evidence disagrees or is weak | choose the unit from the evidence shown |
| symbol_role | a repeated symbol family with no confirmed role | bed, terminal unit, AVSU, plant, furniture, ignore, other (text) |
| terminal_gases | a terminal family whose gases are assumed | tick the gases |
| layer_role | a layer or entity group with conflicting or weak role evidence | wall, structure, opening, furniture, annotation, ignore |
| room_kind | rooms sharing a label the vocabulary and agent cannot place, or unnamed rooms that matter to routing | clinical department from the list, corridor, prohibited, non-clinical |
| source | no source read from the drawing | click the gas-plant room on a floor |
| riser | no riser read | click its position; tick the floors it serves |
| avsu_place | a floor with terminals and too few or no AVSUs | click box positions on the whole floor |
| terminals | rooms that need gases by their kind and hold no terminal | accept, add or remove proposed terminals by clicking |
| zones | always when a floor has more than one AVSU | terminals coloured by box; click a room or terminal, then a box |
| theatre | a room read as a theatre | specialty from the list; role of each pendant |
| free_note | always available | text; see 8.3 |

Where the first application's marks exist in a drawing (gas-layer blocks, MG-ZONE rings, riser circles, plant
blocks), they are read as today, shown as already answered, and remove the matching questions.

Limit: default 20 cards per drawing excluding the per-floor placement and zone cards, which are counted
separately. Order by `effect`. What is cut takes its `default` and is listed in the workbook's audit sheet and
the problems page as "assumed, not asked".

Limit of the method, stated to the owner: the application cannot ask about something no kind covers. Such a case
shows up as an error in the result and is fixed by adding a kind to the catalogue in a later release.

### 6.1 Focused rule (owner approved 2026-12-09, after the agent trial)

The trial (`experiments/agent-trial/RESULTS.md`) found 106–136 questions per hospital when everything unclear is
asked, and 3, 24 and 18 cards when only what changes the result is asked. The catalogue therefore asks only:
1. `symbol_role` for families not confirmed or rejected that produce at least one unsettled patient position;
2. `room_kind` for the distinct labels of rooms holding unsettled positions, and one card per floor for the
   unnamed rooms holding unsettled positions that the picture reading did not settle;
3. after the first draft route: one card per floor for the unnamed rooms a pipe crosses that the picture reading
   did not settle ("may the pipe pass here?").
Everything else takes its stated default and is listed. A card may hold many rooms; it offers "all as suggested"
and per-room exceptions. The agent's suggestion is pre-selected on every card. A department card offers
"not a patient position here".

## 7. Reading the building from content

Replaces the name-only layer roles. For each layer (per floor) a fingerprint is computed from its content:
share of long segments, parallel pairs at wall-thickness spacing, small closed hatches or outlines of column
size, many small closed shapes inside rooms, text and dimension density, a rectangle enclosing a sheet. Roles:
wall, structure, opening, furniture/fixture, annotation, frame, room name, gas marking (untouched), ignore,
unknown. The layer name is one scored clue. A layer that fits no single role is scored per entity group.
Clear cases are decided by code; unclear ones go to the agent and then, if still unclear, become `layer_role`
questions. An unknown role is never a wall by default: it is reported, and its `default` is "ignored for routing,
listed". Thresholds live in a config file and must be justified on more than one drawing.

Rooms and floors "as a person sees them": the agent is given a rendered picture of each floor with the room
regions the code found, numbered, plus the texts inside each region, and returns per region a kind and a
confidence. Code validates each reply (region exists, kind allowed, consistent with what the region contains,
for example a region holding bed symbols cannot be a corridor) before using it.

## 8. The agent

8.1 Pre-answering. For every generated question the agent gets the same picture and evidence the engineer
would, and replies in the question kind's schema with a confidence and a one-sentence reason. Code validates.
Accepted with high confidence: recorded in `answers.json` as `by: agent`, not shown as a question, listed as an
assumption the engineer can open and change. Otherwise the question goes to the engineer with the agent's
suggestion pre-selected and labelled as a suggestion. Thresholds in config.

8.2 Raising questions. The agent may return extra questions, each of a catalogue kind with its fields filled.
Anything outside the catalogue is rejected and logged.

8.3 Free text. A text answer or a `free_note` is turned by the agent into one or more engine commands from a
fixed list (a role, a gas set, a room kind, a forbidden room, an excluded terminal, an engineer rule of an
existing type). The application shows "I understood: …" and applies it only after the engineer agrees. Text with
no matching command is stored as "needs a manual edit" and named in the run stamp, never reported as applied.

8.4 Determinism. Every agent reply is stored with its request hash in the project. A re-run replays stored
replies and calls the API only for new requests. Results therefore depend on the stored answers, not on a new
model reply. The run stamp lists how many answers came from the agent.

8.5 Learning. An engineer correction of an agent or code reading is saved in the project. Corrections that are
general (a word meaning a room kind, a symbol shape meaning a bed) are collected into a candidate list; only
entries the owner approves enter a shared vocabulary file shipped with a later release. Nothing learned from one
hospital is applied to another without that approval.

8.6 Without a key. Everything runs; all unclear cases become engineer questions, so the list is longer.

## 9. Tests and measures

- Agent accuracy trial, first, before the questions page is built: on floors of the five development drawings
  (Royal, Al-Warith, Karbala, Hospital 7, Korean centre), share of rooms and symbol families the agent reads
  correctly against a hand-written key, and the number of questions left for the engineer. If the number is far
  above 20, the plan is revised with the owner before further building.
- Unit tests on synthetic drawings for every question kind (trigger, answer written, effect on the engine) and
  for every layer-role feature. No hospital-specific values.
- Determinism: two independent runs from the same drawing and `answers.json` give identical results.
- Regression: a drawing prepared by the old rules gives the same engineering result in MedGas 2 as in 0.3.8
  with engine 3.3.
- Zone assignment: share of terminals assigned to the same box as in Mohammed's own drawings, and clicks needed
  to reach his grouping (known difficulty: Al-Warith sheet 1, treatment rooms falling into ward groups).
- Held-out: the new drawing the owner will supply, not opened during development. Reported separately as the
  only generality evidence: number of questions, answers changed by the engineer, connected terminals, and the
  engineer's time from load to hand-over.

## 10. Order of work

1. Agent accuracy trial (section 9). Throwaway code; its findings come back into this document.
2. Rename and separate the copy: product name "MedGas 2", its own bundle identifier, data folder, update feed
   pointing at this repository, window title and icon mark.
3. `answers.json` schema, the catalogue file, and engine support for answers in place of drawn marks.
4. Questions page with the reading kinds: floors, unit, symbol_role, terminal_gases, room_kind.
5. Placement kinds: source, riser, avsu_place, terminals; then zones with automatic assignment.
6. Building roles from content, and the layer_role kind.
7. Agent pre-answering, raising, free text; then the learning list.
8. Held-out test with the new drawing; DWG input afterwards if the owner still wants it.

Each step ends with tests passing and a version the owner can install.

## 11. Calls made by the designer (the owner should check these)

- Terminal units are treated like AVSU boxes: read where drawn, proposed by room kind where not, corrected by
  clicking. The owner did not answer this point directly.
- Buttons and clicks are converted to JSON by code; only text goes through the agent (owner agreed).
- The limit of 20 excludes the per-floor placement and zone cards.
- An unread layer is no longer a wall by default.
- The first commit of this repository is an unmodified copy of 0.3.8; renaming is step 2, not part of the copy.

## 12. Left to the builder

- Exact schemas and file layout; how the reading pass is cached between the questions page, the check and the
  draw; picture rendering; card layout within the existing interface style.
- Thresholds (confidence, effect, purity), in config, justified on more than one drawing.
- Whether the changed engine is released as medgas-architect 4.0 or as a new bundle name.

## 13. Open

- The owner's new drawing for the held-out test.
- Access to the development drawings (on the owner's Mac) for the agent trial.
- Pressure tables are still unverified against the printed HTM 02-01 pages (inherited from the first application).
