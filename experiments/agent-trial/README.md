# Agent accuracy trial (throwaway)

Plan 1, task 1 of MedGas 2. Not product code. It answers one question before the questions page is built: after the
code and the agent have read a drawing, how many things are left that only the engineer can answer?

    python read_floor.py <name> --live     # needs work/<name>.dxf, work/engine/ (bundle 3.3 unpacked), ANTHROPIC_API_KEY
    python score.py <name> ...             # one JSON row per drawing
    python -m pytest tests -q

`work/` is git-ignored: drawings, pictures of drawings and agent replies never enter the repository.
Results: `RESULTS.md`.
