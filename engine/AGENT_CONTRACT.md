# Agent contract 1.0

Schema: `medgas_architect/agent/schema/agent-contract-1.0.json` (JSON Schema 2020-12, versioned; the version
is part of every reply and of every remembered decision).

Python calls the agent through `Exchange.ask(task, prompt, request, known_refs)`. The reply must:

1. validate against the schema;
2. name only `ref`s that appear in the request (family ids, label ids, tile ids, zone ids);
3. use a decision allowed for that task (`x-allowed-decisions`).

Python never accepts coordinates in drawing units from the agent. For `locate_missed_elements` the agent
returns a **pixel box of a named image**. Python converts it through that image's `Viewport` and searches
the vector entities in the region (`vision.vector_support`). A box without vector support stays
`unresolved_visual`, and no outlet is created from it.

| Task | Sent | Returned | Python then |
|---|---|---|---|
| `classify_symbol_families` | one crop per unresolved family (instance outlined, 3 m context), Python's view | role per family | applies the role to every instance of the family; engineer decisions outrank it |
| `room_department` | each distinct unread room-label text, with occurrences | department, non_clinical, circulation, prohibited or cannot_tell | applies it to every region carrying that text |
| `locate_missed_elements` | overlapping floor tiles with Python candidates labelled | pixel boxes of unlabelled elements | maps to DXF, searches vectors, adds candidates as `unresolved`/`proposed` |
| `plan_network` | zone/corridor ids, registry, constraints | grouping recommendations by id | validates against geometry; never draws |

## Caching and replay

- Request level: SHA-256 of the canonical request (images by content hash). A cached reply is replayed without
  a call.
- Item level: an accepted decision about one label or family is remembered with the prompt hash and the contract
  version. A new drawing that shares the label reuses it. A changed prompt or contract invalidates it.
- Replay is deterministic. Live variability is a separate measurement (`measure_variability`), and it has not
  been run yet: there is no API key in the development environment.

## What happened in this development session

No API key was available. The Royal requests (4 symbol families, 58 room labels) were answered by a
**development-session review**: Claude Opus 5.5 looked at the rendered crops and the label texts. The answers
were recorded with `Exchange.record()`, each item tagged `[development-session review …]`
(`experiments/royal/dev_review_decisions.py`). They are project data for the benchmark. They are not engine
rules and not the engineer's answers.


## Engineer rules and the agent (v3.1)

The engineer's rule book (`rules/engineer-rules.json`) binds the agent as it binds the code:

- `room_department`: the prompt names the spaces the engineer closes (ENG-010..019). A label the agent calls
  `prohibited` is closed to pipes exactly like a label the rule's own pattern matches. The agent never opens a
  space a rule closes: rule patterns are applied after the agent's answer.
- The agent does not choose diameters, gases of pendants or routes around a rule. Sizes come from the `sizing.*`
  rules and the pressure calculation; pendant gases from ENG-110; both are deterministic Python.
- A changed prompt invalidates remembered model answers (prompt hash); recorded review decisions survive.
- Development agents (Claude Code in this repository) follow `CLAUDE.md`: a new statement from the engineer goes
  through the `add-engineer-rule` skill, in his words, with a test.
