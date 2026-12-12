# MedGas 2

## Review build 2.0.0-alpha.11

The default engine for new projects is Architect 5.2.1. Calculation-only jobs use Takeoff 0.1.1.
Recalc 0.3.2 writes each coincident, undirected edit segment once per floor. The network reader
retains both logical roles at inline outlets. Existing projects retain their engine. To try the new
exporter, create a new edit file and keep previous hand edits in a separate copy.

The first application and its data folder remain separate. This build is for engineering review.
No project drawing, workbook, saved run, agent key or local profile is required to reproduce the
synthetic checks. Run from a full checkout with the engine and test dependencies installed.

```sh
node --test app/test/*.test.js
python -m pytest -q recalc/tests
python recalc/tools/run_synthetic_control.py
```

The 31 edit cases now generate a multi-zone control in a source checkout by default. To run them on
a trusted local project, set both MEDGAS_RUN and MEDGAS_ARCH to the completed run directory and its
corresponding DXF. Never load serialized state from untrusted sources. The real drawing needs a
sufficiently large network, an eligible terminal leg and separate branches on the same valve group.
The tests exercise reading and editing, not clinical design approval. On a separate densely spaced
stress case, endpoint perturbations produced blocking loop diagnostics. Review close junctions in CAD.
A connected terminal count alone cannot resolve an independent routing violation.

The [Normalizer evaluation](experiments/normalizer/CHALLENGE.md) remains outside the routing engine.
No classification, room schedule or door candidate from this experiment can authorize a route.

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
