# DEVELOPMENT_CHECKPOINT — MedGas Architect v2.0 (2026-11-29)

## Baseline and provenance
- Baseline: `MedGas-Architect-v1.0.zip`, SHA-256 `fe5f5dacdbc852b66f7eb2d4d7be0cef6188007e4886f7ba76613941796a6b31`.
  The v1.1 folder was empty on disk; the engineer chose v1.0 as the base. v1.1's fixes are not in this source.
- v1.0 reproduced on Royal before any change: 94/94, 0 violations, 3 min.

## Completed
1. Validator audit → independent verifier (ADOPT). 2. AVSU isolation fixed (51/51). 3. Exterior spaces impassable.
4. Experiments E1–E8 with pre-registered thresholds (decisions in reports/ADOPTION_DECISIONS.md).
5. Royal end to end v2.0, deterministic re-run, three-way images. 6. Implementation frozen (reports/FREEZE.json)
before the held-out hospital; held-out run recorded honestly (stopped at understanding).

## Resume here (v2.1)
1. Read room-tag blocks: texts that are attributes of a block repeated once per enclosed space (e.g. a room-tag
   family) are room names. General rule, no family names in code; test on synthetic room-tag blocks first.
2. Tighten the geometry-only role rule: a footprint match alone may propose, never confirm, and furniture/sanitary
   vocabularies (multi-language, config) veto bed/cot roles.
3. Then evaluate on a further hospital that has not been opened (MUSIL is partly exposed now).
4. Shorten networks without breaking isolation: a shared trunk per zone group that stays upstream of every AVSU.
5. Engineer inputs: programme (P-08), partition_policy / authorised penetrations, source/riser, basement route.

## Reproduce
```sh
python -m pytest -q tests && python -m pytest -q medgas_architect/legacy/medgas_tests
python -m medgas_architect.pipeline ROYAL_ARCH.dxf OUT --unit m --project experiments/royal/project-TEST.json \
       --decisions experiments/royal/agent-decisions-dev-review.json
python experiments/v2/compare_three_way.py ROYAL_GAS.dxf BASE_RUN OUT IMAGES Z15 Z10 Z06
python experiments/v2/e1_resolution.py OUT F4 F5 F6
python experiments/v2/e3_corridor_medial_axis.py OUT WARITH_RUN   # needs requirements-experimental.txt
python experiments/v2/e4_fingerprint.py OUT WARITH_RUN
```
