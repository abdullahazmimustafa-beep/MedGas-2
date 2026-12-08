# MedGas 2

The second, independent MedGas application. It started as an unmodified copy of MedGas Desktop 0.3.8 (first commit)
and is installed beside it under its own name, identifiers, data folder and update feed. The first application
lives in its own repository and is not changed from here.

- Design: `docs/superpowers/specs/2026-12-08-medgas-2-design.md`
- Plans: `docs/superpowers/plans/`
- Agent accuracy trial and its results: `experiments/agent-trial/`
- No Windows build for now (owner, 2026-12-08): `.github/workflows/windows.yml` runs by hand only.

The text below is inherited from the first application and still describes the layout.

---

# MedGas

Private repository for the MedGas desktop application and its engine bundles.

- `app/` — the desktop application (Electron shell + Python runner). Build notes: `app/build/`.
- `bundles/` — runtime engine bundles (pure Python + rules), one ZIP per version. Never overwritten: a changed
  bundle gets a new version number.
- `updates.json` — the update feed the application reads: latest application version and the list of bundles with
  their SHA-256.

Bundles are installed side by side in the application; the engineer chooses the version per run.

## Helper packages (stages 2 and 3)

| Package | Version | File | Stage |
|---|---|---|---|
| medgas-repair | 0.2 (experiment) | `bundles/medgas-repair-0.2.zip` | 2, optional: connects units the first pass left unconnected, only where proven (agent chooses among proven candidates) |
| medgas-recalc | 0.1 (experiment) | `bundles/medgas-recalc-0.1.zip` | 3: recalculates and redraws after the engineer completes or changes routes by hand (Python only) |

Both import MedGas-Architect and never edit it; all three exchange a run folder in the engine's format.
They are listed under `more_bundles` in `updates.json` and are used by application 0.3.0 and later.
