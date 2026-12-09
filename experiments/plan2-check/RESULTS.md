# Plan 2 task 7 (trimmed): real drawings, determinism, regression

Date: 2026-12-09. Branch `plan-2-reading-questions` at dde9811. Engine bundles: `bundles/medgas-architect-v4.0.zip`
(sha256 133fa0c3…) and `bundles/medgas-architect-v3.3.zip` (sha256 60fdc22e…). Both were installed with
`app/runner/bundle.py`. Every stage ran through `app/runner/job.py`, with specs built the way `app/main.js` builds them.
The stages followed `app/lib/chain.js`. Script: `run.py` in this folder. Outputs went to `/tmp/plan2-check/` and are
not committed.

**None of these drawings is a held-out drawing.** Royal, Al-Warith and Karbala were used during development (the agent
trial and tasks B1, 6c and M). Atrium was used in testing: its 3.3 test led to task 6c. Each run is a regression check
on a known drawing. None of them shows that the engine generalises to a new hospital.

## How it was run

```
python run.py all --repo <repo> --bundles <bundles dir> --work <out dir> \
  --drawing royal:<royal.dxf>:m:<trial>/royal --drawing warith:<warith.dxf>:mm:<trial>/warith \
  --drawing karbala:<karbala.dxf>:cm:<trial>/karbala --drawing atrium:<atrium.dxf>:m \
  --repeat atrium --sample <repo>/app/build/ci/sample-8-outlets.dxf:m
```

The script can be resumed. A step is skipped when its `out/job-result.json` already has a final status.

- **Agent.** No key was available. `ANTHROPIC_API_KEY` and `MEDGAS_AGENT_MODEL` are removed from the child
  environment, and every spec says `agent: "none"`.
  - Royal, Al-Warith and Karbala replayed the replies saved by the earlier agent trial
    (`<trial>/<name>/{live,route}/agent-decisions.json`, merged). The runner has no input for that on the reading
    stage, so the file was placed in the reading run's own answer cache, `<out>/agent-decisions.json`, which the
    engine's Exchange replays. From there the draws received it through the runner's `decisions_from`, as the app
    does.
  - The request-level cache keys of 3.3 did not match 4.0: 0 requests were replayed. The item-level memory did match:
    accepted family / room-label decisions were Royal 3 / 60, Al-Warith 35 / 110 and Karbala 144 / 39.
  - Requests nobody answered were left pending: Royal 2, Al-Warith 8 and Karbala 7 at the reading stage.
  - Atrium ran with agent none and nothing to replay.
- **Lazy engineer.** The app's own `app/lib/answers.js` does the merge (`mergeAnswers`, `forEngine`, through node).
  - A card that offers "all as suggested" gets that answer.
  - A card with a suggestion but without that button gets each suggested value with `set`.
  - Every other card is answered "not sure", so its stated default stands.
  - The project `answers.json` is copied without its notes into each draw or questions run (`main.js`).
- **Check with "fix" items (Atrium).** `chain.js` stops there. The lazy engineer then presses Draw, which the app
  offers as "draw with the exclusion". On an engine that asks, that draw starts with the reading questions.
- **Units.** Each unit was declared and confirmed by the engine's own unit check. The `$INSUNITS` headers are wrong
  for three of the four drawings.

  | drawing | $INSUNITS | unit used | engine evidence |
  |---|---|---|---|
  | Royal | 1 (inch) | m | door median 1.092 units; block footprint 0.521. Declaring mm fails: "UnitError: declared unit mm contradicts the drawing … plausible: [1.0]" |
  | Al-Warith | 1 (inch) | mm | block footprint 1047 units |
  | Karbala | 4 (mm) | cm | block footprint 74.37 units. Declaring mm fails with UnitError |
  | Atrium | 6 (m) | m | declared and checked |

## 1. Lazy-engineer chain (engine 4.0)

| | Royal | Al-Warith | Karbala | Atrium |
|---|---|---|---|---|
| check | ready, unmarked (94 positions) | ready, unmarked (370) | ready, unmarked (330) | **2 fix kinds**: terminal_off_gas_layer 60, no_zone 40 (940 units, 40 groups) |
| reading cards | 1 | 18 | 14 | 0 |
| reading cards by kind | unnamed 1 | symbol 3, label 8, unnamed 7 | symbol 8, label 1, unnamed 5 | none |
| without a suggestion | 1 | 16 | 12 | 0 |
| subjects / positions asked | 1 / 2 | 53 / 71 | 47 / 70 | 0 / 0 |
| lazy answers | 1 not sure | 2 set, 16 not sure | 2 set, 12 not sure | none |
| positions settled at reading (proposed / total) | 96 / 99 | 131 / 229 | 85 / 242 | 1000 / 1000 (marked: positions not used) |
| draw 1 | done | done | done | **stopped**: 0 of 900 routed |
| crossing cards | 2 (15 rooms) | 6 (70 rooms) | 5 (19 rooms) | not reached: draw 1 stopped |
| crossing answers | all "not sure" (default pass) | all "not sure" | all "not sure" | not reached |
| answered cards asked again (I-ANSWERS) | 0 | 0 | 0 | 0 |
| final draw | draw 2 | draw 2 | draw 2 | draw 1 |
| outlets routed / planned | 96 / 96 | 130 / 131 | 85 / 85 | 0 / 900 |
| position states (settled / assumed / unknown / failed) | 1 / 96 / 2 / 0 | 24 / 130 / 74 / 1 | 72 / 85 / 85 / 0 | 0 / 0 / 0 / 900 |
| not routed: reasons | none | 1 × connection point lies on another zone's pipe run | none | 822 × no passable route; 55 × no path to the source; 23 × source-riser has no passable route |
| items to check (for_engineer) | 3: P-ALIGN, P-RISER, P-SOURCE | 2: P-RISER, P-SOURCE | 2: P-RISER, P-SOURCE | 100: E-TERMINAL_OFF_GAS_LAYER 60, E-NO_ZONE 40 |
| MG-CHECK markers | 0 | 1 | 0 | 900 |
| wall crossings (G7 PASS / FAIL / UNVERIFIED) | 0 / 0 / 238 | 0 / 0 / 460 | 11 / 0 / 121 | 0 / 0 / 28 |
| structure crossings (G6) | 0 / 0 / 0 | 0 / 0 / 0 | 0 / 0 / 0 | 0 / 0 / 0 |
| exterior (G1) | 0 / 0 / **6** | 0 / 0 / 0 | 0 / 0 / 0 | 0 / 0 / 0 |
| pressure within limit | all gases | all gases | all gases | all gases (no outlet connected) |

Run time, check / reading / draw 1 / crossing / draw 2, in seconds:

| drawing | check | reading | draw 1 | crossing | draw 2 |
|---|---|---|---|---|---|
| Royal | 53 | 47 | 131 | 6 | 129 |
| Al-Warith | 54 | 61 | 280 | 9 | 277 |
| Karbala | 48 | 37 | 86 | 3 | 85 |
| Atrium | 10 | 9 | 17 (stopped) | n/a | n/a |

Royal and Al-Warith ran in parallel on 2 CPUs.

Total pipe length per gas in the final draw, as drawn and as design length (calculation.json rows, m):

| gas | Royal | Al-Warith | Karbala | Atrium (stopped) |
|---|---|---|---|---|
| O2 | 953.5 / 1378 | 1682.2 / 2305 | 354.7 / 719 | 570.0 / 743 |
| MA4 | 908.1 / 1322 | 1609.4 / 2202 | 327.0 / 681 | 570.0 / 743 |
| VAC | 953.5 / 1378 | 1682.2 / 2305 | 354.7 / 719 | 570.0 / 743 |
| N2O | 192.0 / 239 | 162.8 / 221 | 146.6 / 267 | n/a |
| SA7 | 124.2 / 157 | 97.1 / 139 | 146.6 / 267 | n/a |
| AGSS | 192.0 / 239 | 162.8 / 221 | 146.6 / 267 | n/a |

On all three hospitals, draw 2 (after the crossing answers) gives the same network.json and calculation.json as draw 1.
This is expected: every crossing answer was the default, "pass".

## 2. Determinism

**Atrium**: the whole chain ran three times, in three new folders. The results are identical:
- network.json: no difference.
- calculation.json: no difference.
- workbook: no difference across 23,006 cells (openpyxl `data_only`; a formula cell without a cached value is
  compared by its formula text).
- questions.json and answers.json: no difference.

Two adjustments were made before comparing:
- The run folder written in the workbook's Summary!B4 was replaced by `<RUN>`.
- The stamp's `run_id` and `date_utc` were set apart. A stopped run carries no stamp, so on Atrium there were none.

Limitation: the Atrium chain stops at draw 1 with 0 of 900 outlets routed. So this test covers reading, planning and
the failed routing, but neither sizing nor the crossing stage.

**Karbala**: added as a supplement, so that a complete chain with routes and sizes is also covered. It ran three times
(the step 1 run plus two new folders, the two run in parallel). network.json, calculation.json, the workbook (12,504
cells), both questions.json files and answers.json are identical. Only the stamp's `run_id` and `date_utc` differ.

## 3. Regression (app/build/ci/sample-8-outlets.dxf, unit m, marked)

- Engine 3.3 (check, then draw) and engine 4.0 (the full chain) give the same calculation.json, except for one
  string: `method[1]`, the method's text.
  - The 4.0 text adds that sizing enlarges "the section with the largest loss per metre on the worst path among the
    sections that can still grow (engine 4.0)".
  - This is the recorded 4.0 rule: CHANGELOG 4.0, "Upsizing past a maxed section".
  - All numbers are equal: 8 of 8 routed; the same pipe lengths (53.3 m drawn and 66 m design per gas); the same
    diameters and pressure drops.
- **Reading cards: 1, failed.** One `room_kind_label` card asks about the label "Z01" (2 ambiguous bed positions).
  - "Z01" is the engineer's zone mark (TEXT on layer MG-ZONE), read as a room name.
  - On a marked drawing the outlets are the marked terminals, so the marks already answer this question.
  - The answer changes nothing: "not sure" was given, and the calculation equals 3.3.
- Crossing: 1 card (an unnamed room R14 that the backbone crosses). This is not a marks question.

## Faults (no engine or app code was changed)

Classification under the owner's mechanism:
- (a) already visible as an item or marker;
- (b) silent: it must become an item;
- (c) cosmetic.

| # | fault | evidence | class |
|---|---|---|---|
| F1 | Positions left open (state "unknown") are neither items nor markers. The app's coverage sentence counts them as "not connected", together with the excluded positions (registry length − routed), but its "not connected" list (`outlets.not_routed`) does not contain them. | Karbala: 242 positions, 85 routed, 85 unknown + 72 excluded, not_routed = []. The message says "Done with 2 items to check". Al-Warith: 74 unknown; Royal: 2. The cards' default promises "left unresolved and listed". They are listed only in the workbook (Demand sheet; "Position states" line on Items to check). | (b) |
| F2 | Wall penetrations that need the engineer's authorisation (G7 UNVERIFIED, policy conditional) are neither items nor markers. | Royal 238, Al-Warith 460, Karbala 121, Atrium 28, sample 3. The message says "0 need review". They appear only as counts in the workbook Summary (G7 row). The verifier has the xy of each crossing. | (b) |
| F3 | Pipe whose position inside the building cannot be proved is not an item. I-ENVELOPE uses only the router's raster test, not the verifier's G1. | Royal F3 (basement): one 35 m run per gas (6 segments) is G1 UNVERIFIED, "the drawing does not close this floor's perimeter: inside/outside not provable". There is no item and no marker; the workbook Summary shows only the count. | (b) |
| F4 | Atrium: on each floor, one region of about 3,900–4,800 m² is read as a shaft. Its labels are RISER plus MG-ZONE zone texts (plus STAFF LOUNGE on F4), so every route is blocked. This is the 3.3 fault A class, not covered by the 6c fix (which covers "CORRIDOR + RISER"). | F1 R99 4755 m², F2 R83 4535 m², F3 R72 4091 m², F4 R63 3868 m², all kind "shaft". Draw: 0 of 900 routed, status stopped, 900 NOT ROUTED markers, reasons listed. No P-SHAFTLABEL item names the cause; the message only points to understanding.json. | (a): the failure is visible, but the cause is not named |
| F5 | Atrium check: 60 terminals on a non-gas layer inside groups and 40 terminals outside every group. | Check "fix" items; E-TERMINAL_OFF_GAS_LAYER and E-NO_ZONE items in the draw. | (a) |
| F6 | Al-Warith: one outlet is not routed (D0085, F2): "connection point lies on another zone's pipe run". | not_routed with where_m; 1 MG-CHECK marker. | (a) |
| F7 | A wrong declared unit stops the check. | Royal and Karbala with mm: UnitError with its evidence, in job-result.json. | (a) |
| F8 | On a marked drawing, a reading card asks about the zone mark "Z01" as a room name. | Section 3. | (c): result unchanged; it fails the brief's "no reading card for what the marks answer" |
| F9 | The app's result view never shows `outlets.states` (settled / assumed / unknown / failed). | grep of app/renderer and app/lib: no reader of `states`. Part of F1. | (c) (display) |
| F10 | When every crossing answer is the default, draw 2 repeats draw 1 exactly and costs 85–280 s. | network.json and calculation.json are identical between draw 1 and draw 2 on all three hospitals. | (c) (time) |
