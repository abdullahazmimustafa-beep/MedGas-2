# Learning store (engine 5.0) — file format for the application's page

One JSON file, chosen by the application and passed to the engine as `project["learning_store"]`
(`python -m medgas_architect.pipeline ... --legend --learning STORE.json`). The engine reads and writes it; the
application lists it, and lets the engineer edit, settle and delete entries with `medgas_architect.learning.Store`.

```json
{"format": "medgas-learning/1.0",
 "entries": {
  "<signature id>": {
   "kind": "room_block",
   "evidence": {"room_kind": "ward", "candidates": ["Patient BHU 3 GASES"]},
   "subject": "ward",
   "writes": "room_blocks",
   "state": "active",
   "answers": [{"answer": "Patient BHU 3 GASES", "source": "hospital-a.dxf", "date": "2026-12-11", "by": "engineer"}],
   "sources": ["hospital-a.dxf"],
   "times_applied": 2,
   "applied_in": ["P20261211061500", "P20261211071000"],
   "text": "Rooms of kind 'ward' take the block: Patient BHU 3 GASES"}}}
```

| Field | Meaning |
|---|---|
| signature id | first 20 hex digits of SHA-256 over `{"kind", "evidence"}` (keys sorted): the case signature |
| `kind` | question kind: `room_block`, `unit_capacity`, `unit_place`, `legend_block`, `unknown_block` (evidence: the fingerprint of the block's content), or `description` (the engineer's free text on a question: state `described`, listed, never applied) |
| `evidence` | the exact evidence the question rested on; any difference is another case |
| `state` | `active` (reused on an exact match) or `DISPUTED` (two different answers: never applied, asked again) |
| `answers` | one row when active; every differing answer when disputed, each with source drawing, date and who |
| `times_applied` | how many drawing runs the entry answered a question in: once per run key, however many answer rounds |
| `applied_in` | the run keys counted: `project["learning_key"]` (the application passes its project id), else a hash of the drawing file's path |
| `text` | the sentence the page shows |

Page operations (all in `learning.Store`): `listing()` rows (text, source, date, times applied, state);
`settle(id, answer, date)` to edit an entry or settle a dispute; `delete(id)`; `save()`.

Rules the engine keeps
- Corridors, risers, valve boxes and sheet frames belong to one drawing: never stored, always asked.
- A test run answered "as recommended" is never stored.
- The engineer's answer in the answers file always wins over a stored one.
- A reused answer is reported: `legend-stage.json` (`learned.applied`), the workbook sheet "Legend items" (LEARNED),
  the place basis in the sheet "Completeness" ("learned answer"), and the word LEARNED beside the unit on layer
  `MG-CHECK-ASSUMED` of the output drawing.
