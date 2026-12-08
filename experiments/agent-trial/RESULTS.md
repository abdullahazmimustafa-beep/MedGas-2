# Agent accuracy trial: results (2026-12-09)

Updated the same day with a recount under the focused rule the owner approved (section "Recount").

Engine: medgas-architect 3.3 reading stage (`understand`). Agent: `claude-opus-5-5` through the Claude API.
Drawings: the three hospitals without pipes (Al-Warith, Karbala, Royal). All three took part in earlier rule
development, so nothing here is evidence of behaviour on an unseen drawing.

## What was run

1. The engine's own two agent tasks, live for the first time (earlier releases recorded "live call never tested"):
   `classify_symbol_families` (pictures of unread symbols) and `room_department` (room label texts).
2. A new picture task written for this trial: every region the code left unnamed (area ≥ 4 m²) is numbered on a
   picture of its part of the floor, at most 40 per picture, and the agent says what kind of room each is.

## Numbers

| | Al-Warith | Karbala | Royal |
|---|---|---|---|
| Plan floors | 7 | 11 | 5 |
| Regions ≥ 4 m² (not outside) | 804 | 293 | 295 |
| Engine agent calls / items rejected by the code | 5 / 0 | 10 / 0 | 2 / 0 |
| Room labels asked / agent "cannot tell" / agent high confidence | 110 / 43 / 21 | 39 / 23 / 3 | 60 / 17 / 13 |
| Symbol families asked / high confidence | 35 / 15 | 144 / 56 | 3 / 0 |
| Repeated symbol families still unread or only candidates | 13 | 47 | 65 |
| Unnamed regions asked by picture / pictures | 285 / 12 | 155 / 10 | 57 / 5 |
| … agent confident (≥ 0.8, not "unknown") | 37 | 26 | 6 |
| … agent says "unknown" | 112 | 88 | 11 |
| … clinical or prohibited but unsure (< 0.8) | 34 | 23 | 7 |
| Picture replies rejected by the code / API errors | 0 / 0 | 0 / 0 | 0 / 0 |
| Time: engine reading with its agent tasks + picture task | 2 min 22 s + 3 min 18 s | 6 min 6 s in total | 2 min 20 s in total |
| Naive count of engineer questions (see below) | 136 | 106 | 119 |

Al-Warith only (the one drawing also read without the agent): symbol instances unread 659 → 39; demands
unresolved 108 → 17; regions read as clinical 84 → 121.

Naive count = unsure clinical/prohibited unnamed regions + room labels the agent could not place with high
confidence + repeated symbol families still unread. One question per label and per family, as spec section 6 groups them.

## Findings

1. **The agent boundary works.** 17 live calls, every reply parsed and passed the code's validation. No reply
   named a region or family that was not asked.
2. **The 15–20 question target is not met by asking about everything unclear: 106–136 per hospital.** The spec
   (section 9) says this case goes back to the owner before more is built.
3. **Most of that count is things that do not matter to the result.** Unnamed regions are largely corridor
   fragments, slivers and empty rooms (the agent answered "unknown" or "corridor" for most). Unread symbol
   families are largely doors, furniture and annotation. A room's kind changes the result only when the room
   holds terminal units (its department sets the flow rule) or when a pipe would cross it (prohibited or not).
4. **Where it matters, the picture reading is confident:** rooms with beds and headwall units were named ward or
   critical at 0.8 or above (37, 26 and 6 regions).
5. **Pictures cut by region bounding box come out as thin strips** when the asked regions are spread along a
   corridor; the agent still read them, but tiles should be cut to a sensible aspect ratio in the product.
6. **Reading time** is minutes, not seconds, and memory peaked at about 1.9 GB on Al-Warith. Larger than the
   spec's "short pass" wish; the 1,000-outlet case was not tried.

## Not done

- **Sampled accuracy against a hand-written key (plan step 6).** Not done: it needs Mohammed's drawings with
  pipes beside each picture and a reviewer who is not the builder. So this report says how many answers the
  agent gave and how sure it was, not how many were right. Finding 4 rests on reading a few pictures, not on a count.
- Hospital 7 and the Korean centre were not run.
- Confidence threshold 0.8 and 40 regions per picture are trial values, not product decisions.

## Proposal for the owner

Ask only what changes the result, in this order:
- symbol families that sit in rooms and could be patient positions or gas equipment (not every unread family);
- the department of rooms that hold terminal units, one question per distinct label;
- after a first draft route exists: rooms a pipe crosses whose kind is unknown ("may the pipe pass here?").
Everything else takes a stated default and is listed in the report. This needs a re-count on the same three
drawings before the questions page is built.

## Recount under the focused rule (owner approved, 2026-12-09)

Rule (`score.focused_questions`, tested in `tests/test_focused.py`): ask only what changes the result.
1. **Symbols:** families not confirmed or rejected that produce at least one unsettled patient position.
2. **Departments:** one card per distinct room label of unsettled positions; unnamed rooms holding unsettled
   positions whose picture answer is not confident, one card per floor.
3. **Rooms a pipe crosses:** unnamed rooms crossed by a draft route whose picture answer is not confident,
   one card per floor.

The draft route came from the engine's automatic planning (source, riser and valve groups proposed by the code,
no engineer marks), so step 3 counts are indicative: in MedGas 2 the engineer places those first, and the route
will differ. Labelled rooms whose label stayed undecided are not in step 3 (only regions the code left unnamed).

| | Royal | Al-Warith | Karbala |
|---|---|---|---|
| Patient positions / still unsettled | 99 / 2 | 229 / 74 | 242 / 79 |
| Cards: symbols | 0 | 3 | 8 |
| Cards: department labels | 0 | 8 | 1 |
| Cards: unnamed rooms with positions (one per floor) | 1 (1 room) | 7 (17 rooms) | 4 (11 rooms) |
| Cards: rooms a pipe crosses (one per floor) | 2 (14 rooms) | 6 (65 rooms) | 5 (19 rooms) |
| **Cards in total** | **3** | **24** | **18** |
| Draft route time | 88 s | 237 s | 50 s |

Not counted in these totals, as the spec says: the per-floor placement cards (source, riser, valve boxes, zones).

Findings
- **The card count is now near the 15–20 target** (3, 24, 18), against 106–136 before.
- **A card can still hold many answers.** Al-Warith's six crossing cards ask about 65 rooms. The engineer's
  effort is closer to the number of rooms than to the number of cards; the card design must let him answer a
  whole floor quickly (for example "all allowed" with exceptions clicked).
- **Some symbol questions are obvious from the name** (Karbala: surgeon's stool, Mayo stand, endoscopy cart
  were left as possible patient positions by geometry). The symbol question should show the agent's suggestion
  pre-selected, so the engineer confirms with one click.
- **Some department labels hold positions that are probably not patient positions** (Al-Warith: "w.c", "doctor
  office", "nurse station"). The question should offer "not a patient position here" as an answer.
