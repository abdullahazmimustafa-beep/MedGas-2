# MedGas Normalizer shadow evaluation

Keep this experiment outside the release bundles and the production route planner. It is a read-only adapter over the existing floor reader, not an independent floor detector. It writes a separate, versioned JSON view. Original coordinates, source strings, candidate openings, competing evidence and the drawing digest stay visible. A region mask can reconstruct the reader's raster exactly, which does not demonstrate agreement with original CAD boundaries. No inferred room supplies a gas schedule or authorizes passage. Doors remain candidates. Missing or repeated region endpoints are quarantined.

## Reproduce

Run in this directory using the engine environment and Python 3.13. Pick an unused output directory. Work only with trusted, locally generated state. The reader stores Python pickles. Never open third-party state. Keep the reference keys away from the provider.

```sh
export PYTHONPATH="$PWD/../../engine${PYTHONPATH:+:$PYTHONPATH}"
trial_dir="$(mktemp -d)"
python -m pytest -q test_shadow.py
python fixtures.py "$trial_dir"
python prepare.py "$trial_dir"
for case in a b c; do
    python shadow.py "$trial_dir/$case" "$trial_dir/$case.dxf" "$trial_dir/$case/observed.json" --trial
done
python score.py "$trial_dir" --details
```

The optional --trial exchange prints the fixed region_kind prompt with evidence and a picture path. A fresh provider must inspect the picture and return one line of Agent Contract 1.0 JSON per request, using only the given evidence. The script contacts no external API. It allows one retry. Omit --trial for deterministic Python-only runs. Use a new directory for each trial. Never replay prior decisions. The score uses native coordinates and no nearest-room fallback. Do not upload trial states, pictures, answers or customer drawings.

## Observed results on this revision

Three newly generated single-storey fixtures with different languages, styles and units share a simple rectangular corridor layout. Synthetic reference points were kept separate from provider evidence. The generator author checked point placement independently. No class thresholds were tuned to the scores. The third input exposed orphan openings and informed the quarantine change. Subsequent runs are regressions.

| DXF | Points | Python correct / wrong / abstain | Visual correct / wrong / abstain |
|---|---:|---:|---:|
| A | 11 | 6 / 3 / 2 | 10 / 0 / 1 |
| B | 10 | 5 / 4 / 1 | 9 / 0 / 1 |
| C | 12 | 3 / 7 / 2 | 10 / 0 / 2 |
| All | 33 | 14 / 14 / 5 | 29 / 0 / 4 |

These are two proposals over the same segmentation, with one visual trial. The visual provider recognized all three keyed corridors. Neither method produced a false corridor on those points. Eight additional opening records had unresolved endpoints, 27 were linked and zero doors were certified. No door truth was supplied. The scored samples cannot establish field accuracy, time saved or a safe threshold.

Three earlier private, unlabelled drawings were read locally without visual inference. Their 30 candidate floor scopes contained 2,297 regions, 1,205 unknowns, 40 classification conflicts, 1,568 linked opening candidates and 329 unresolved links. Classification conflicts and unknowns can overlap. All three header units conflicted with geometry-based estimates. Raster round trips and input hashes passed. These counts are diagnostics, not ground truth.

## Decision

Keep shadow-only. Separate exact vector boundaries, openings and topological adjacency from semantic suggestions. Resolve scale and floor scope with the engineer. Validate both sides of a door, adverse cases such as a forbidden room between corridors, and independent held-out sites with engineer-labelled doors and rooms. Compare blocked routes, missed units, accidental wall penetrations, time to edit and questions against the same unchanged routing engine. Only surface high-impact ambiguities in the existing single round. Store explicit decisions with their supporting evidence. Never infer engineering approval from a model label.

