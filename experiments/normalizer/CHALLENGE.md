# MedGas 2 shadow challenge

**Keep mg-shadow/0.1 read-only.** On Architect 5.2.1 the adapter preserved all 256 point predictions from the room reader. It flagged one conflicting corridor proposal that would have connected two corridors through a WC. Two other false connections survived in the candidate graph. Neither the reader nor the adapter ran the router or an agent.

## Reproduce

Use Python 3.13.18 with the engine requirements. Run from this directory. The fixed generator hash seed stabilizes DXF class ordering. The two reader processes use different seeds (11 and 97) and fresh output folders. Use a new root each time. The reader uses only state it writes locally.

```sh
export PYTHONPATH="$PWD/../../engine${PYTHONPATH:+:$PYTHONPATH}"
work="$(mktemp -d)"
PYTHONHASHSEED=0 python challenge.py "$work/run"
python -m pytest -q test_shadow.py test_challenge.py
```

Inspect `results.json` for case counts, paired predictions, native-coordinate links and path outcomes. `keys.json` holds the scoring design. Each reader receives the DXF and its design unit. No provider, answer cache or scoring key is supplied to the reading engine. Identical canonical shadow snapshots were observed for all 24 inputs across both fresh reads. All required review, schedule and door gates remained in place.

## Primary comparison

Sixteen synthetic single-storey cases were specified before scoring. They include perpendicular and oblique wings, a courtyard, twin doors, signed rotations, LINE and LWPOLYLINE walls, and metre, centimetre and millimetre drawings. The CAD generator and answer keys come from one independent design specification. The tests reopen the DXF and check door arcs, wall clearances, obstacle controls and interior probes. No reader threshold was tuned.

| Sample | Points | Correct | Wrong | Abstained | Missing | Prohibited recognized |
|---|---:|---:|---:|---:|---:|---:|
| English, 10 cases | 160 | 158 | 2 | 0 | 0 | 27/27 |
| Arabic, 6 cases | 96 | 52 | 42 | 2 | 0 | 0/16 |
| Both methods, each | 256 | 210 | 44 | 2 | 0 | 27/43 |

The baseline maps the existing reader's circulation to corridor, clinical to its department, shaft to prohibited and outside to exterior. Other unmapped kinds abstain. Both methods use the same raster. One tile centre per design space determines the class, with no proximity fallback. Five spaces have deliberately hidden labels. Both methods found 34/34 corridor points and misclassified two stores as corridors. The two corridor sections in `blank_spine` share one inferred region. All 330 tile probes mapped, with one merge and no observed split. These sparse probes cannot establish exact room boundaries.

**Language diagnostic.** In the six Arabic cases, 15 labelled prohibited spaces including دورة مياه, مطبخ and سلم became non-clinical. The one unlabelled prohibited room received an abstention. After observing this, we reran those six layouts with only the visible room text translated to English. Correct predictions rose from 52 to 93 of 96. Prohibited recognition rose from 0 to 14 of 16. STAIRS was still missed and the blank room remained unknown. Matched openings stayed at 82/93. This diagnostic isolates the supplied wording on these layouts. Repeated labels and related geometries limit generalization.

## Openings and blocked paths

Of 243 designed openings (241 swings and two open gaps), 237 had a linked candidate within 0.35 m of the designed midpoint. The scoring radius was fixed before extraction and the matching disks are disjoint. A match also needs both endpoint regions to map uniquely to the intended unordered room pair. Each design opening gets at most one match.

- 227/243 matched (93.4%), including 226 swings and one open gap. Ten of the 237 links were ambiguous because the merged corridor in `blank_spine` touches ten keyed rooms. Six openings had no linked candidate within tolerance.
- 18 additional records were quarantined for missing or repeated endpoints. No linked candidate hit the four negative controls comprising two swing symbols over solid walls, glazing and a 0.25 m drawing leak. No door was certified.
- A hypothetical graph connected linked candidates whose regions were both proposed corridors. The existing corridor proposals and shadow each reached all eight positive pairs, one via the merged region with no distinct opening. The existing proposals also reached three of eight blocked pairs. Shadow reached two. It rejected the WC conflict, yet accepted a long unlabelled store with ten neighbours and a store labelled CORRIDOR SIGN STORE.

Two separate header controls returned conflict for a centimetre drawing labelled millimetres and unknown for a unitless header. The correct physical unit was supplied independently. Both header controls and all six translated controls are excluded from the primary totals.

The synthetic stress cases share vocabulary and layouts. They measure candidate errors. Actual pipeline crossings, field accuracy, model-assisted gains and editing time remain unmeasured. Before operational adoption, verify ambiguous room uses and both opening endpoints on unseen engineer-labelled plans, then measure actual route changes and review workload with the production gates intact.

## Additional field screening

Four further distinct drawings were screened without an agent. Two mixed drawings lacked a unique
plausible scale. Two files from a single archive were inspected, one with a header that disagreed
with the scale evidence. These are diagnostic counts from the existing reader. The three candidate
scopes include two without confirmed floor titles.

| Scope | Regions | Unknown | Conflicts within unknown | Linked candidates | Unresolved |
| --- | ---: | ---: | ---: | ---: | ---: |
| Header conflicts with inferred unit, untitled | 698 | 656 | 0 | 35 | 0 |
| Matching header, untitled | 460 | 457 | 0 | 28 | 0 |
| Matching header, titled | 628 | 472 | 3 | 85 | 6 |

The 1,585 unknowns among 1,786 segmented regions are not a room error rate. No independent field
door key was available. In a small text-anchor diagnostic, the reader excluded 81 of 87 exact label
matches. These occurred inside small framed tag blocks instead of zero-size tag blocks or large
plan references. All 16 literal corridor anchors were among the excluded texts. An insertion point
can lie outside its room, and annotations can include existing services. This is evidence to test
framed-tag extraction on independent labelled plans, not permission to infer a route from the text.
