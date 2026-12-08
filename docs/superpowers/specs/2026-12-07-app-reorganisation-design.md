# MedGas Desktop: reorganising the whole app (design, 2026-12-07)

## Intent

The engineer (Mohammed) opens a project and cannot tell where he is or what to do next: every run is shown in full,
newest first, each card repeats the same buttons, version chips and stamps, and engine words in English (PASS, FAIL,
REVIEW, agent, TODO, raw engine text). The owner wants the whole app ordered, calm, easy to follow and good-looking,
**without dumbing it down**: the user is an engineer and every figure must stay reachable.

Success: a first-time user can open a project and, without help, say (1) which stage he is at, (2) what is wrong,
(3) which file to open, (4) what to press next. Nothing that exists today is lost; it is ranked and folded.

## Goals

- One clear place for "where am I and what next" on every project: the stage pipe.
- One result panel at a time, with the same order on every stage: figures, what needs attention, files, next step,
  folded details.
- Consistent words: one name per action across button, page title, toast and history.
- Arabic everywhere in the interface except gas names, layer names, block names, file names and coordinates.
- Same look on every page (one set of tokens, one panel style, one table style).

## Non-goals

- No change to the start page, the new-project page (design A with the heartbeat), or the window chrome.
- No change to job logic, file layout, runner outputs, bundles or update mechanics.
- No new feature beyond showing what exists; no Windows build in this work.

## Anti-goals

- A "simple mode" that hides engineering figures. Hiding is folding, never removing.
- Decoration that encodes nothing (numbered markers on non-sequences, gradients for their own sake, per-card hover animations).
- Different layouts per stage: the panel order is fixed so the eye learns it once.

## Approaches considered

1. **Stage pipe + one result panel + folded history** (chosen by the owner, option A). Answers "what next" directly;
   comparing two runs takes one click in the history.
2. Keep the history as the page, fold each run to one line. Smaller change, does not answer "what next".
3. Separate page per stage with tabs. More navigation, splits a project the engineer thinks of as one job.

## Visual system (kept from the current identity, tightened)

- Colours: ground `#031326`, panel `#0a2136`, line `#28465c`, text `#dbedf5`, muted `#9bb6c8`; done = cyan `#75fff2`;
  current = amber `#ffbe40`; problem = red `#ff7a7a`; fine = green `#7dffb0`; idle pipe `#1d4a5e`.
  Colour carries state only: red = will not be drawn / failed, amber = needs a decision, green = fine, cyan = done / primary action.
- Type: system Arabic face (SF Arabic on Mac, Segoe UI on Windows) for everything; one monospace for file names,
  layer/block names and coordinates only. Scale 13 / 15 / 18 / 24, figures 26 with tabular digits.
- One radius per level: panels 14, rows and files 10, buttons and badges pill.
- Motion: only the current valve of a running job pulses; disclosure open/close animates its height. Nothing else moves.
- The one bold element: the stage pipe (valves on a pipe, flow coloured up to the last finished stage).

## Pages

### Top bar
`MedGas` · مشروع جديد · المشاريع · القواعد · الإعدادات. The engine chip moves to the settings page (it is a setting,
not navigation). While a job runs, a small amber pill «يعمل: <stage> · <project>» appears; clicking it opens the run.

### Projects list
Card per project instead of a table row:

```
┌──────────────────────────────────────────────────────────────┐
│ مستشفى الوارث                         آخر تشغيل: اليوم 09:40 │
│ warith_input.dxf · ملم · 240 سريرًا                            │
│ ●━━━●━━━○━━━○   الرسم والحساب: 170 من 173 موصولة    [افتح]  │
└──────────────────────────────────────────────────────────────┘
```
Mini pipe shows the stage reached. Newest activity first. Empty state: one line and the «مشروع جديد» button.

### Project page (the core)

```
مستشفى الوارث                                   [تعديل بيانات المشروع]
warith_input.dxf · ملم · 240 سريرًا · المحرّك 3.3

 (✓)━━━━━━━━(✓)━━━━━━━━(3)━━━━━━━━(4)
 فحص الرسمة  الرسم والحساب  إكمال الوصل  التعديل وإعادة الحساب
 جاهزة        170 من 173    اختياري      لم يبدأ

┌ نتيجة <stage>   [badge]   <when · duration>       [إعادة] [⋯] ┐
│ figure │ figure │ figure │ figure                              │
│ ما يحتاج انتباهك (red first, 4 shown, "كل البنود (n)") │ الملفات │
│ الخطوة التالية: <sentence>                  [secondary] [PRIMARY] │
│ ▸ تفاصيل التشغيل                                              │
└───────────────────────────────────────────────────────────────┘

سجل التشغيلات
 <stage>  <when · engine>  <badge>  المعروض الآن / افتح
```

- **Pipe stations** (fixed): 1 فحص الرسمة, 2 الرسم والحساب, 3 إكمال الوصل (اختياري), 4 التعديل وإعادة الحساب.
  Station 4 covers both the edit file and the recalculation (one stage for the engineer). A station shows the latest
  run of that stage: ✓ done, amber = the next stage to do, red ring = latest run of it failed or stopped, grey = not
  started. Clicking a station shows its latest run in the panel. Station 3 is drawn dashed (optional).
- **Current stage rule:** the first stage after the most advanced finished one; if the latest run of a stage stopped
  or errored, that stage is current. Stage 1 is optional for advancing (a draw can run without a check).
- **Panel per kind**, same order every time:
  - Check: figures = units read · groups usable · floors with riser · source; attention = fix items then confirm
    items (one line each: count + Arabic text + "عرض" opens the locations); files = none; next = «ارسم» (primary)
    or «أعد الفحص» when items to fix exist. Assumed-gas table moves into the "كل البنود" view.
  - Draw: figures = routed / marked · rules not met · pressure over limit (gas names) · items waiting for a decision;
    attention = not-routed outlets, failed rules, pressure, engineer items; files = DXF, Excel (open, save a copy),
    folder; next = «أكمل الوصل» primary if an API key exists and outlets are missing, else «عدّل بيدك» primary.
  - Repair: figures = connected and verified · left for the engineer · routed / marked; files = DXF, Excel, report;
    next = «عدّل بيدك».
  - Edit file: figures = route lines · outlets · outlets without a pipe; the four drawing conditions show in full the
    first time only, then fold to «الشروط الأربعة» (remembered per machine); files = the edit file (open, folder,
    save a copy); next = «أعد الحساب» (needs the tick the first time).
  - Recalculate: figures = outlets with a pipe · connected by you · cut by you; attention = blocking problems with
    floor and coordinates; files = DXF, Excel, report; next = «أعد الحساب بعد التصحيح» / «افتح ملف التعديل».
  - Stopped / error: one sentence in Arabic on what to do, the engine text folded under it, «أرسل تقرير المشكلة».
- **«إعادة» in the panel header** reruns the shown stage. For check and draw it opens a small inline row with the
  engine version (default from settings) and, for draw, the «مع الـ agent» switch, then «ابدأ». This replaces the
  always-visible run form of today's project page.
- **Details fold** (one per panel): engine and helper versions, stamp (file written OK), full rules table
  (تحقّقت / لم تتحقّق / للمراجعة instead of PASS / FAIL / REVIEW), agent model and calls, «أرسل تقرير المشكلة».
- **«كل البنود» view:** opens inline below the attention list as one table: level, count, text, floor, coordinates,
  block name. Long lists page at 50 rows.
- **History:** one line per run, newest first; the shown run is marked; clicking shows it in the panel. Kind names in
  Arabic; badge = the run's headline figure.
- **Running:** the panel is replaced by progress (stage name, elapsed time, the engine's last step in Arabic where
  known, cancel). The station pulses.

### Rules page
- Two tabs at the top: «قبل الرسم» (the ten rules) and «المرحلة 3: الرسم في ملف التعديل» (the four conditions).
- Rule 3 text updated for engine 3.3: gases are taken from the block name **or from the labels inside the block**.
- The ready block template moves to the top of «قبل الرسم» as a slim bar: one sentence + «نزّل ملف القطع الجاهزة».
- The consequence line («ما يخالف هذه القواعد لا يُخمَّن…») stays, directly under the cards.

### Settings page
Grouped as three panels, each with one sentence of purpose: «مفتاح الـ agent» (key, model), «التحديثات» (repository,
token, «حدّث الكل», installed app version), «الحزم» (table: name in Arabic + package id, version, default badge,
installed date; actions in a ⋯ menu: export, delete; «ثبّت من ملف» below). Fingerprints move into a fold.
Default engine chooser lives here (moved from the top bar chip).

## Words (one name per action)

| Action | Button | Toast / history |
|---|---|---|
| read the drawing only | افحص الرسمة | اكتمل الفحص |
| stage 1 | ارسم | اكتمل الرسم |
| stage 2 | أكمل الوصل | اكتمل إكمال الوصل |
| make edit file | عدّل بيدك | ملف التعديل جاهز |
| stage 3 calc | أعد الحساب | اكتمل الحساب |
| problem report | أرسل تقرير المشكلة | أُنشئ التقرير |
PASS / FAIL / REVIEW → تحقّقت / لم تتحقّق / للمراجعة. agent → الـ agent (kept: the owner uses the word).
TODO circles → «دوائر المخارج بلا أنبوب».

## Constraints

- Renderer only (HTML/CSS/JS under `app/renderer`, CSP `script-src 'self'`, no frameworks, no remote fonts);
  `main.js` and `runner/` unchanged except where a page needs a figure the runner already writes.
- Old runs (0.1–0.3.2) must display: every field read defensively; unknown kinds fall back to the generic panel.
- RTL first; window widths 1100–1600 px; keyboard focus visible; `prefers-reduced-motion` stops the pulse.

## Left to the builder

Exact spacing values, icon glyphs, disclosure markup, how "عرض" reveals locations (inline row expansion is the default).

## Verification

Headless renders (stand-in bridge with real results from Hospital 7, Al-Warith, the check runs, a stopped run, an
error run) of every page and every panel kind at 1280 and 1100 px wide; compare against this document; then install
on the Mac and walk through one project with the owner.
