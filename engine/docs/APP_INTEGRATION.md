# Building an application on MedGas Architect 3.1

The package is the engine. An application (Windows, macOS, or a web app / PWA) is a thin shell around one call.

## The one call
```python
from medgas_architect.api import run_job
result = run_job("drawing.dxf", "jobs/0001", unit="m", hospital_beds=240, agent="none")
```
or as a process: `python -m medgas_architect.api drawing.dxf jobs/0001 --unit m --beds 240 --agent none`
(exit code 0 done, 2 stopped, 1 error; the JSON result is printed and written to `jobs/0001/job-result.json`).

`run_job` never raises. `status` is `done`, `stopped` (the drawing or the rule book must be fixed; `message` says
what) or `error`. The schema is in the docstring of `medgas_architect/api.py`.

## What the app asks the user for
| Input | Why |
|---|---|
| the marked DXF | `docs/INPUT_CONVENTIONS.md`: source, risers, AVSUs, terminal units, one `MG-ZONE` ring per AVSU group |
| drawing unit (mm / cm / m) | never guessed |
| hospital size in beds (optional) | the main-line rules above 200 beds; without it they are reported UNVERIFIED |

## What the app shows from `job-result.json`
1. `message` and `outlets` (routed / marked, and each outlet not routed with its reason).
2. `rules.attention`: each rule that failed or needs review, in the engineer's own words.
3. `for_engineer`: the open items only he can settle.
4. Download buttons for `files.dxf` (his drawing plus the pipes, never the input changed) and `files.xlsx`.

## Shapes of application
- **Desktop (Windows / macOS):** bundle Python and `requirements.txt` with the package (PyInstaller or a private
  virtual environment) and call `python -m medgas_architect.api` as a child process per job. A job folder per
  drawing; the app only reads `job-result.json` and the two output files.
- **Web app / PWA:** the engine cannot run in a browser (it needs Python, NumPy, SciPy and several GB of memory on
  large drawings). The PWA is the front end; a small back end receives the DXF, runs `run_job` in a worker (one job
  at a time per 8 GB of memory), and serves `job-result.json` and the files. Jobs are long (minutes to an hour on a
  thousand-outlet hospital): the front end polls `checkpoints.json` in the job folder for progress.

## The agent inside
- Optional. `agent="anthropic"` needs `ANTHROPIC_API_KEY` and `MEDGAS_AGENT_MODEL` in the process environment, set
  by the app (desktop: the OS keychain; web: a server secret). The key is never an argument, never in a file the
  package writes, never in a log. A leaked key must be revoked.
- What it does (contract: `AGENT_CONTRACT.md`): reads room names and symbols the vocabulary could not read, and
  only answers in the fixed JSON contract, which Python validates. It never draws, never sizes, never overrides an
  engineer rule; its prompt names the spaces the engineer closes.
- Without a key the job still runs. What a model would have read stays in `for_engineer`, and the unanswered
  requests are kept in `<job>/agent-requests/`.
- Answers are cached in `<job>/agent-decisions.json`: the same drawing run again gives the same result without a
  call. A live model can answer differently on a new drawing: this is the one step that is not deterministic.
- **Not yet proven:** the live call has only been tested with a stand-in client. Run one real drawing with a key and
  read `agent-decisions.json` before relying on it.

## Limits to design the app around
- Time and memory: about 5 minutes and 2 GB for 100 outlets; about an hour and 6–7 GB for 1,000 outlets.
- One sheet holding several stacked floor plans can be read as one floor (reported, not solved).
- The engineer's rule book (`rules/engineer-rules.json`) is part of the installation. A new rule goes through
  `rules/README.md`; an invalid rule stops every job with the reason.
