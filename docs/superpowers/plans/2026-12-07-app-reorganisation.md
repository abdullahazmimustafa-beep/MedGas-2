# App reorganisation Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Reorganise MedGas Desktop around a stage pipe and one ordered result panel per project, and align every page to one look and one vocabulary.

**Architecture:** The deciding logic (which station a run belongs to, which station is current, the figures, the attention list and the next action of a run) moves into a pure module `renderer/stages.js` that runs in the page and under `node --test`. The project page, projects list and running view are rebuilt in `renderer/project.js` on top of it. `app.js` keeps navigation, rules, settings and helpers. No change to `main.js`, `preload.js` or `runner/`.

**Tech Stack:** Electron renderer, plain JS (no framework), CSS; tests with `node --test`; headless renders with Playwright + Chrome and the stand-in bridge `/home/claude/shots/mock.js`.

**Spec:** `docs/superpowers/specs/2026-12-07-app-reorganisation-design.md`

## Global Constraints

- CSP `script-src 'self'`: no inline scripts, no remote fonts or scripts.
- Interface text Arabic; English only for gas, layer, block and file names and coordinates.
- Old runs (app 0.1–0.3.2) must render: every result field read defensively; unknown kind → generic panel.
- Start page and new-project page unchanged.
- Colours carry state only: red `#ff7a7a` fail/not drawn, amber `#ffbe40` decision/current, green `#7dffb0` fine, cyan `#75fff2` done/primary.
- `prefers-reduced-motion`: no pulse.

## Review Focus

1. A project with no runs: pipe all grey, panel replaced by an invitation to check or draw.
2. A stopped or error run as the latest of its stage: station red ring, panel shows the Arabic reason, engine text folded.
3. Runs from 0.1/0.2 without `meta.kind` or `result.outlets`: kind inferred from `result.stage`, figures show «؟», nothing throws.
4. No API key: the draw panel's primary next action is «عدّل بيدك», not «أكمل الوصل».
5. A job running for this project: the station pulses and the panel shows progress; the rerun buttons are disabled.

---

### Task 1: Stage logic (`renderer/stages.js`)

**Files:** Create `app/renderer/stages.js`; Test `app/test/stages.test.js`

**Interfaces — Produces** (attached to `window.MGStages` in the page, `module.exports` under node):
- `STATIONS: [{key:'check'},{key:'draw'},{key:'repair',optional:true},{key:'edit3'}]` — `edit` and `recalc` both map to `edit3`.
- `kindOf(run) -> 'check'|'draw'|'repair'|'edit'|'recalc'|'unknown'`
- `stationOf(kind) -> station key`
- `stationStates(runs) -> {check|draw|repair|edit3: {state:'done'|'failed'|'idle', run, figure}}` (latest run per station; `failed` when its status is stopped/error/problems/no result)
- `currentStation(runs) -> key` (rule in spec: failed latest wins; else the station after the most advanced done one; repair skipped when edit3 has a run)
- `summary(run, {hasKey}) -> {title, badge:{text,level}, figures:[{value,of,label,level}], attention:[{level,text,count,where}], files:[{kind,path}], next:{text,hint,primary:{label,action},secondary?}, folded:{...}}`

- [ ] Write tests: station mapping; current station for: no runs → check; check done → draw; draw done no key → edit3 next with primary 'edit'; draw done with key and missing outlets → primary 'repair'; latest draw stopped → draw failed and current; edit then recalc problems → edit3 failed; old run without meta.kind → kind from result.stage; summary of draw lists red items before amber; figures use «؟» for missing values.
- [ ] Run `node --test app/test` → fail (module missing).
- [ ] Implement.
- [ ] Run → pass. Commit.

### Task 2: Project page (`renderer/project.js`, CSS)

**Files:** Create `app/renderer/project.js`; Modify `app/renderer/app.js` (route `project`, `projects`, `run` call into it; delete old `resultCard`, `viewProject`, `viewProjects`, `viewRun` bodies), `app/renderer/index.html` (load `stages.js`, `project.js` before `app.js`), `app/renderer/style.css`.

**Interfaces — Consumes:** `MGStages.*`; from app.js a context `{h, api, state, go, toast, errText, launch, fmtDate, CODE, CHECK, stopText, defaultBundle, architect}` passed as `window.MGProject.init(ctx)`.
**Produces:** `MGProject.viewProject(id)`, `MGProject.viewProjects()`, `MGProject.viewRun(arg)`, `MGProject.pipe(states, current, {mini})`.

- [ ] Page header, pipe (stations clickable), panel in fixed order (figures, attention + files, next, details fold), history list (click shows run), rerun inline row (engine select; agent switch for draw).
- [ ] Panel kinds: check (fix/confirm items with «عرض» row expansion; assumed-gas table in «كل البنود»), draw, repair, edit (four conditions full the first time, folded after; remembered in localStorage `medgas.seen3`, wrapped in try/catch), recalc, stopped/error.
- [ ] «كل البنود» inline table, 50 rows per page.
- [ ] Words: تحقّقت / لم تتحقّق / للمراجعة; «دوائر المخارج بلا أنبوب».
- [ ] Render check at 1280 and 1100 px for each kind; commit.

### Task 3: Projects list and running view

- [ ] Projects: card per project with mini pipe, last activity, headline; newest activity first; empty state.
- [ ] Running: pipe with pulsing station, elapsed time, engine step, cancel; amber «يعمل» pill in the top bar linking to it (`state.info.job`).
- [ ] Render check; commit.

### Task 4: Rules and settings, top bar

- [ ] Rules: two tabs; template bar at the top of «قبل الرسم»; rule 3 text updated for 3.3 (name or labels inside the block) in `rules-ar.js`.
- [ ] Settings: three panels with a purpose line; packages table with Arabic names, ⋯ menu (export, delete), fingerprints folded; default engine chooser here; top-bar chip removed.
- [ ] Render check; commit.

### Task 5: Verify and ship

- [ ] Renders of every page with real results (Hospital 7 draw, Al-Warith draw, check runs, a stopped run, an error run, repair, edit, recalc problems) at 1280 and 1100 px; compare with the spec.
- [ ] `node --test app/test`, `pytest app/runner/tests`.
- [ ] Bump app to 0.3.3, build Mac pack, push main, update `updates.json`, copy pack to the Mac.
