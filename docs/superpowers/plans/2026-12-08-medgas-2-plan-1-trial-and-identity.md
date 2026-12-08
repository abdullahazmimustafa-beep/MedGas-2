# MedGas 2, plan 1: agent accuracy trial and separate identity — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Learn how well the AI agent reads rooms and symbols from floor pictures of known hospitals, and make this repository's copy of the application installable beside the first one under the name "MedGas 2".

**Architecture:** Task 1 is a throwaway trial outside the product code (`experiments/agent-trial/`): it runs the engine 3.3 reading stage, renders numbered floor pictures, asks the agent, and reports numbers. Task 2 changes names and identifiers only; no behaviour changes. The spec's steps 3–8 get their own plans after the trial's numbers are in, because those numbers can change them.

**Tech Stack:** Python 3.13 (ezdxf, shapely, numpy, scipy, matplotlib), Claude API over HTTPS, Electron shell, Node test runner, pytest.

**Spec:** `docs/superpowers/specs/2026-12-08-medgas-2-design.md` (sections 9 and 10, steps 1 and 2).

## Global Constraints

- English for code, file names, docs and tests; Arabic stays the source language of interface text.
- No hospital name, coordinate or saved result inside any rule, prompt or threshold.
- The API key comes from the environment variable `ANTHROPIC_API_KEY` only. It is never written to a file, a commit, a log or a report.
- Hospital drawings are never committed. `experiments/agent-trial/work/` is git-ignored.
- The first application's repository (`abdullahazmimustafa-beep/MedGas`) is not touched.
- The original drawing file is never modified.

## Review Focus

1. A floor with hundreds of regions: one picture is unreadable; the trial must tile it and report how many requests that costs.
2. A drawing whose room names sit inside blocks (Royal, a Revit export): regions arrive without labels; the report must count these separately, not mix them with named rooms.
3. An agent reply that names a region id that does not exist, or a kind outside the list: rejected and counted, never scored as an answer.
4. The API failing mid-run (network, quota): the trial keeps what it has, says which floors are missing, and can resume from its cache.
5. MedGas 2 started on a machine where the first application has projects: it must open with an empty project list and leave the first application's data folder byte-identical.

---

### Task 1: Agent accuracy trial (throwaway)

**Files:**
- Create: `experiments/agent-trial/README.md`, `read_floor.py`, `render_floor.py`, `ask_agent.py`, `score.py`, `kinds.json`, `tests/test_trial.py`
- Create: `.gitignore` entry `experiments/agent-trial/work/`
- Output (not committed): `experiments/agent-trial/work/<drawing>/…`; committed: `experiments/agent-trial/RESULTS.md`

**Interfaces:**
- Consumes: bundle `bundles/medgas-architect-v3.3.zip`, unpacked to `work/engine/`; `medgas_architect.understand.engine.understand(dxf, outdir, unit=None, decisions=None, project=None, provider=None)` and its `understanding.json`.
- Produces: `RESULTS.md` with, per drawing and in total: regions, regions the code named, regions the agent named, agreement, rejected replies, sampled accuracy, symbol families read, and the estimated number of engineer questions under spec section 6 grouping.

- [ ] **Step 1: Write the failing tests** in `tests/test_trial.py`

```python
def test_validate_reply_rejects_unknown_region_and_kind():
    regions = {"R1": {}, "R2": {}}
    reply = [{"region": "R1", "kind": "ward", "confidence": 0.9, "reason": "beds"},
             {"region": "R9", "kind": "ward", "confidence": 0.9, "reason": "x"},
             {"region": "R2", "kind": "spaceship", "confidence": 0.9, "reason": "x"}]
    ok, rejected = validate_reply(reply, regions, load_kinds())
    assert [r["region"] for r in ok] == ["R1"] and len(rejected) == 2

def test_group_questions_one_per_distinct_label():
    unknown = [{"region": "R1", "label": "STORE"}, {"region": "R2", "label": "store "}, {"region": "R3", "label": ""}]
    assert count_questions(unknown) == 2          # one for the label, one for the unnamed region

def test_tiles_cover_floor_without_gaps():
    tiles = make_tiles((0, 0, 100, 60), max_regions=40, regions=[(i, i % 100, i % 60) for i in range(120)])
    assert sum(len(t["regions"]) for t in tiles) == 120 and all(len(t["regions"]) <= 40 for t in tiles)
```

- [ ] **Step 2: Run** `python -m pytest experiments/agent-trial/tests -q` — expected: fail, names not defined.

- [ ] **Step 3: Implement**
  - `kinds.json`: the closed list of room kinds — the engine's departments (`ward`, `treatment`, `radiology`, `critical`, `recovery`, `newborn`, `nicu`, `ldr`, `emergency`, `theatre`) plus `corridor`, `prohibited`, `non_clinical`, `exterior`, `unknown`.
  - `read_floor.py`: `read(dxf: Path, out: Path) -> dict` runs `understand` with no provider and returns floors, regions (id, kind, labels, area, bbox, symbol families inside) and symbol families with their status.
  - `render_floor.py`: `make_tiles(bbox, max_regions, regions) -> list[dict]` and `render(tile, drawing, out_png)`: grey line work, region ids at region centres, room texts as drawn; 40 regions per tile at most.
  - `ask_agent.py`: `ask(tile_png, regions, kinds, model) -> list[dict]` posts one message with the picture and the region table (id, texts inside, symbols inside, area) and asks for JSON `[{region, kind, confidence, reason}]`; `validate_reply(reply, regions, kinds) -> (ok, rejected)`; replies cached in `work/<drawing>/cache/<sha256 of request>.json`; a failed call is recorded and the run continues.
  - `score.py`: `count_questions(unknown) -> int` (one per distinct normalised label, one per unnamed region that holds or borders clinical symbols); writes `RESULTS.md`.
  - Model: `MEDGAS_AGENT_MODEL`, default `claude-opus-5-5`. Thresholds used for "confident": 0.8, stated in `RESULTS.md` as a trial value.

- [ ] **Step 4: Run the tests** — expected: 3 passed.

- [ ] **Step 5: Run the trial** on the three drawings without pipes (Royal, Al-Warith, Karbala):
  `python experiments/agent-trial/read_floor.py <dxf> work/<name>` then render, ask, score. Record wall time, peak memory and API calls per drawing.

- [ ] **Step 6: Sampled accuracy.** Draw 40 regions per drawing with a fixed seed (`random.Random(20261208)`), stratified half named / half unnamed. Judge each from the tile picture and Mohammed's "with pipes" drawing of the same hospital (a room where he placed terminals is clinical). Write the key to `work/<name>/key.json`; report agreement of code alone and of code + agent with the key. State in `RESULTS.md` that the key was written by the builder and needs the owner's or Mohammed's review, and that all three drawings took part in earlier rule development.

- [ ] **Step 7: Commit** `experiments/agent-trial/` (code, tests, `RESULTS.md`; no drawings, no pictures of drawings, no key).

- [ ] **Step 8: Report to the owner** the numbers and one of: continue as designed / raise the question limit / change how rooms are grouped. Update spec section 9 with the findings.

### Task 2: Separate identity "MedGas 2"

**Files:**
- Modify: `app/package.json` (name, productName, description, version)
- Modify: `app/main.js:19` (`UPDATE_REPO`), `:117` (User-Agent), `:536` (window title), problem-report and template default names
- Modify: `app/renderer/index.html` (title, home button), `app/renderer/app.js`, `app/renderer/i18n.js` (start-screen alt text, both languages)
- Modify: `app/runner/job.py:149` (application name in the stamp)
- Modify: `app/build/assemble-mac.sh`, `build-mac.command`, `update-mac.command` (app name, executable, bundle identifier, volume name, archive name)
- Modify: `app/build/windows/medgas.iss` (AppId, names, install folder), `.github/workflows/windows.yml` (names, paths, asset name; restore the push trigger)
- Modify: `updates.json` (app version, no installers), `README.md`
- Test: `app/test/identity.test.js` (new), `app/runner/tests/test_identity.py` (new)

**Interfaces:**
- Produces: product name `MedGas 2`; package name `medgas-2`; version `2.0.0-alpha.1`; macOS bundle identifier `iq.medgas.two`; executable `MedGas 2` (macOS) / `MedGas2.exe` (Windows); Windows AppId `{B3E0A6C4-7D52-4F1E-8A39-5C2D1E9F7B60}`; install folder `%LOCALAPPDATA%\Programs\MedGas 2`; data folder = Electron `userData` for the new name (`…/MedGas 2`); update repository `abdullahazmimustafa-beep/MedGas-2`; installer asset `MedGas2-Setup-<version>-win-x64.exe`; stamp text `MedGas 2 <version>`.
- Unchanged on purpose: bundle names (`medgas-architect`, …), DXF layer names (`MG-*`), the Excel sheet name `MedGas Info`, `MedGas-EDIT.dxf`, `MedGas-Block-Template.dxf`, the preload bridge `window.medgas`.

- [ ] **Step 1: Write the failing tests**

```js
// app/test/identity.test.js
test('package identity', () => { const p = require('../package.json');
  assert.equal(p.name, 'medgas-2'); assert.equal(p.productName, 'MedGas 2'); assert.match(p.version, /^2\./); });
test('update feed is this repository', () => {
  assert.match(fs.readFileSync(path.join(__dirname, '../main.js'), 'utf8'), /UPDATE_REPO = 'abdullahazmimustafa-beep\/MedGas-2'/); });
test('no build file keeps the first application identifiers', () => {
  for (const f of ['build/assemble-mac.sh', 'build/windows/medgas.iss', '../.github/workflows/windows.yml']) {
    const s = fs.readFileSync(path.join(__dirname, '..', f), 'utf8');
    assert.ok(!s.includes('iq.medgas.desktop') && !s.includes('6D1C2B7E-4A0F-4E59-9B1A-2F6E8C0D9A41') && !/Programs\\MedGas\\/.test(s), f); } });
```

```python
# app/runner/tests/test_identity.py
def test_stamp_names_medgas_2(tmp_path):
    spec = {"app_version": "2.0.0-alpha.1"}          # build the stamp fields the way job.py does
    assert job.application_name(spec) == "MedGas 2 2.0.0-alpha.1"
```

- [ ] **Step 2: Run** `node --test app/test` and `python -m pytest app/runner/tests -q` — expected: the new tests fail, the existing 66 node tests and runner tests pass.

- [ ] **Step 3: Apply the identity** listed under Interfaces to the files listed above. In `job.py` extract `application_name(spec) -> str` and use it for the stamp. In `updates.json` set `app.latest` to `2.0.0-alpha.1`, rewrite `app.notes` to one sentence, and remove `app.installers`.

- [ ] **Step 4: Run all tests** — expected: all pass.

- [ ] **Step 5: Data separation check** (Review Focus 5): start the shell with `MEDGAS_DATA_DIR` unset under a temporary HOME that holds a fake first-application data folder with one project; assert the project list is empty and the fake folder's file hashes are unchanged. Add as `app/test/datadir.test.js` using the same helper the existing tests use for `dataDir()`.

- [ ] **Step 6: Restore the Windows workflow's push trigger** (`paths: ['app/**', 'bundles/**', '.github/workflows/windows.yml']`) now that the installer cannot install over the first application.

- [ ] **Step 7: Commit and push.** Tell the owner how to build the Mac copy (`app/build/build-mac.command`) and that both applications can now be installed together.

---

## Not in this plan

Spec steps 3–8 (answers file and catalogue, questions page, placement and zones, building roles from content, agent pre-answering and learning, held-out test). Each gets its own plan after Task 1 reports.
