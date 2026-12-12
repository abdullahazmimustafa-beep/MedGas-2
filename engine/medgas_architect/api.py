"""Application entry point (v3.1, unchanged in v3.2 and v3.3): what a desktop app or a web back end calls.

    from medgas_architect.api import run_job
    result = run_job("drawing.dxf", "jobs/0001", unit="m", hospital_beds=240, agent="none")

One call does the whole job on a drawing the engineer marked (docs/INPUT_CONVENTIONS.md) and returns a plain
dictionary, also written to ``<out>/job-result.json``. The app shows that file; it never needs to read the other
outputs to know what happened.

result = {
  "status": "done" | "stopped" | "error",
  "package": "MedGas-Architect 5.2.1",
  "message": one sentence for the user,
  "files": {"dxf": path, "xlsx": path}                      (status done; also kept when a run routed 0 outlets and
                                                             is "stopped" for that reason, engine 4.0)
  "outlets": {"routed": n, "marked": n, "not_routed": [{"id", "floor", "reason", "where_m"}],
              "states": {"settled": n, "assumed": n, "unknown": n, "failed": n}},     (task M: where_m in metres; states
                                                             of every position of the registry, check-items.json)
  "rules": {"PASS": n, "FAIL": n, "REVIEW": n, "UNVERIFIED": n, "NOT CHECKED": n, "NOT CHECKABLE": n,
            "attention": [{"id", "status", "statement", "measured"}]},
  "for_engineer": [{"id", "question", "note"}]                 open items only he can settle; task M adds the run's
                 invariant breaches with {"code", "level": "fix"|"confirm", "gas", "floor", "where_m", "message"}
                 (validate/invariants.py); the message starts "Done with N items to check" (N = not routed + for_engineer)
  "pressure_within_limit": {gas: true | false},
  "agent": {"used": bool, "calls": n, "pending_requests": n}
}

The agent: ``agent="anthropic"`` lets a model read unread room names and symbols (medgas_architect/agent). It needs
the environment variables ANTHROPIC_API_KEY and MEDGAS_AGENT_MODEL, set by the app at launch. The key is read from
the environment only: it is never written to a file, a log or a result. With ``agent="none"`` (or no key) the job
still runs; what a model would have read stays in "for_engineer". The agent never draws, sizes or overrides a rule.

Command line (prints the same JSON):  python -m medgas_architect.api IN.dxf OUT --unit m [--beds N] [--agent anthropic]
"""
from __future__ import annotations

import json
import os
import sys
import traceback
from collections import Counter
from pathlib import Path

UNITS = ("mm", "cm", "m")

from .validate.invariants import not_routed  # noqa: E402,F401  (B1; kept importable from here)


def _provider(agent):
    if agent in (None, "", "none"):
        return None, None
    if agent != "anthropic":
        return None, f"unknown agent {agent!r} (available: none, anthropic)"
    if not os.environ.get("ANTHROPIC_API_KEY") or not os.environ.get("MEDGAS_AGENT_MODEL"):
        return None, "agent not started: set ANTHROPIC_API_KEY and MEDGAS_AGENT_MODEL in the environment; the job ran without it"
    try:
        from .agent.providers import AnthropicProvider
        return AnthropicProvider(), None
    except ValueError as ex:
        return None, f"agent not started: {ex}; the job ran without it"


def run_job(drawing, out, *, unit, hospital_beds=None, agent="none", project=None, cache_dir=None, rules_file=None, answers_file=None, mode="auto",
            learning_store=None):
    """Run one drawing end to end: ``mode="auto"`` routes the engineer's marks when the drawing has them (a terminal unit on a
    gas layer) and otherwise plans automatically; "equipment" and "auto-planned" force one of the two. Never raises: every outcome is a result with a status and a message."""
    from .pipeline import run, VERSION
    out = Path(out)
    res = {"status": "error", "package": VERSION, "message": "", "input": str(drawing), "agent": {"used": False, "calls": 0, "pending_requests": 0}}

    def done(**k):
        res.update(k)
        try:
            out.mkdir(parents=True, exist_ok=True)
            (out / "job-result.json").write_text(json.dumps(res, indent=1, ensure_ascii=False, default=str), encoding="utf-8")
        except OSError as ex:
            res["message"] += f" (job-result.json not written: {ex})"
        return res

    if mode not in ("auto", "equipment", "auto-planned", "legend"):
        raise ValueError(f"mode must be auto, equipment, auto-planned or legend, not {mode!r}")
    if unit not in UNITS:
        return done(message=f"unit must be one of {', '.join(UNITS)} (the drawing unit; it is never guessed)")
    if not Path(drawing).is_file() or Path(drawing).suffix.lower() != ".dxf":
        return done(message="the input must be an existing .dxf file (save a DWG as DXF first)")
    project = dict(project or {})
    if hospital_beds:
        project["hospital_beds"] = int(hospital_beds)
    if rules_file:
        project["rules_file"] = str(rules_file)
    if answers_file:
        from .answers import load_answers, to_project, AnswersError
        try:
            project = to_project(load_answers(answers_file), project)
        except AnswersError as ex:
            return done(message=f"the answers file was not used: {ex}")
    if learning_store:
        project["learning_store"] = str(learning_store)
    if mode == "legend":
        project.setdefault("one_round", True)      # 5.2 (owner, 2026-12-12): one round of questions, then everything is drawn
    provider, note = _provider(agent)
    res["agent"]["used"] = provider is not None
    if note:
        res["agent"]["note"] = note
    try:
        r = run(str(drawing), out, unit=unit, project=project, provider=provider, cache_dir=cache_dir, maps=False,
                equipment={"auto": "auto", "equipment": True, "auto-planned": False, "legend": False}[mode], legend=mode == "legend")
    except Exception as ex:                      # the app shows the reason; the trace goes to a file, never the key
        (out / "job-error.txt").write_text(traceback.format_exc(), encoding="utf-8") if out.exists() else None
        return done(message=f"the run failed: {type(ex).__name__}: {ex}")
    res["mode"] = r.get("mode")
    if r.get("stage_cache") is not None:                 # 5.1: which stages were reused, which recomputed
        res["stage_cache"] = r["stage_cache"]
    req = out / "agent-requests"
    res["agent"]["pending_requests"] = len(list(req.glob("*.json"))) if req.exists() else 0
    if mode == "legend":
        # 5.0: COMPLETE / INCOMPLETE first; the cards of questions.json (stage "legend") are what the engineer answers next
        lg = r.get("legend") or {}
        res["legend"] = {"status": lg.get("status", "INCOMPLETE"), "headline": lg.get("headline") or (r.get("stopped") or {}).get("reason"),
                         "questions": str(out / "questions.json"), "open_questions": (lambda q: q.get("open", q.get("cards")))((lg.get("stage") or lg).get("questions") or {}),
                         "open": list((lg.get("stage") or lg).get("why_not_ready") or []),
                         "learned": ((lg.get("stage") or lg).get("learned") or {}).get("applied", []),
                         "recommended_answers": bool(lg.get("recommended_answers")),
                         # 5.1: whether the visual reading ran ("not run" with its reason when there is no provider)
                         "visual_reading": {k: ((lg.get("stage") or lg).get("visual_reading") or {}).get(k) for k in ("status", "reason")},
                         # 5.2: the one round (asked, assumed) and, after drawing, the units by route level and the wall crossings
                         "one_round": {k: v for k, v in ((lg.get("stage") or lg).get("one_round") or {}).items() if k not in ("will_assume",)} or None}
    if r.get("stopped") or (out / "STOPPED.md").exists() and "validation" not in r:
        why = (r.get("stopped") or {}).get("reason") or (out / "STOPPED.md").read_text(encoding="utf-8")
        return done(status="stopped", message=str(why).strip()[:1500])
    V, P, N = r["validation"], r["plan"], r["network"]
    chk = r.get("check") or {}
    not_routed_ = chk.get("not_routed") if "not_routed" in chk else not_routed(V, N, P)
    rules = json.loads((out / "rules-report.json").read_text(encoding="utf-8"))["results"] if (out / "rules-report.json").exists() else []
    count = Counter(x["status"] for x in rules)
    routed, _, marked = str(V["summary"].get("connection_rate", "0/0")).partition("/")
    res.update(files={"dxf": str(r["dxf"]), "xlsx": str(r["xlsx"])},
               outlets={"routed": int(routed), "marked": int(marked or 0), "not_routed": not_routed_,
                        "states": chk.get("state_counts")},
               rules=dict({k: count.get(k, 0) for k in ("PASS", "FAIL", "REVIEW", "UNVERIFIED", "NOT CHECKED", "NOT CHECKABLE")},
                          attention=[{"id": x["id"], "status": x["status"], "statement": x["statement"], "measured": str(x.get("measured"))}
                                     for x in rules if x["status"] in ("FAIL", "REVIEW", "UNVERIFIED")]),
               for_engineer=[dict({"id": u["id"], "question": u.get("decision"), "note": u.get("proposal")},
                                  **{k: u[k] for k in ("floor", "where_m") if u.get(k) is not None}) for u in P.get("unresolved", [])]
                            + list(chk.get("items") or []),
               pressure_within_limit=V["summary"].get("pressure_within_limit"))
    n_fail = count.get("FAIL", 0)
    if int(routed) == 0 and int(marked or 0) > 0:
        # engine 4.0: a run that connects none of its outlets has produced no design: never report it as done
        why = Counter(str(x.get("reason") or "no reason given") for x in not_routed_).most_common(3)
        reasons = "; ".join(f"{n} x {w}" for w, n in why) or "no reason was recorded"
        causes = [x["message"] for x in chk.get("items") or [] if x.get("code") == "I-STOPPED"]
        return done(status="stopped", message=(f"No outlet could be routed (0 of {marked} planned outlets). "
                                               + (" ".join(causes[:3]) + (f" (and {len(causes) - 3} more floor(s))" if len(causes) > 3 else "")
                                                  if causes else f"Most frequent reasons: {reasons}.")
                                               + " Each floor's cause is an item for the engineer (I-STOPPED).")[:1500])
    n_items = len(not_routed_) + len(res["for_engineer"])
    if mode == "legend":
        comp = r["legend"]["completeness"]
        res["legend"]["items"] = comp["items"] + [i for i in comp.get("other_items", [])]
        res["legend"]["units"], res["legend"]["complete"] = comp["units"], comp["complete"]     # one count (integration 9)
        res["legend"]["route_levels"] = comp.get("route_levels")
        res["legend"]["violations"] = r["legend"].get("violations")      # 5.2: valid routes X of Y, violations by kind
        res["legend"]["wall_crossings"] = len(P["legend"].get("crossings") or []) if P.get("legend") else None
        res["legend"]["edit_stage_ready"] = bool(project.get("one_round"))          # 5.2: the app goes on to the edit stage
        return done(status="done", message=f"{r['legend']['headline']}. {routed} of {marked} units routed; {len(res['for_engineer'])} items for the engineer; "
                                           f"{n_fail} engineer rules failed.")
    return done(status="done", message=f"Done with {n_items} items to check: {routed} of {marked} marked outlets routed; {n_fail} engineer rules failed, "
                                       f"{count.get('REVIEW', 0) + count.get('UNVERIFIED', 0)} need review; {len(res['for_engineer'])} open items for the engineer.")


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description="MedGas Architect: run one marked drawing (application entry point)")
    ap.add_argument("drawing"); ap.add_argument("out")
    ap.add_argument("--unit", required=True, choices=UNITS)
    ap.add_argument("--beds", type=int, help="hospital size in beds (for the main-line rules)")
    ap.add_argument("--agent", default="none", choices=["none", "anthropic"])
    ap.add_argument("--cache"); ap.add_argument("--rules"); ap.add_argument("--answers")
    ap.add_argument("--mode", default="auto", choices=["auto", "equipment", "auto-planned", "legend"])
    ap.add_argument("--learning", help="5.0: learning store file (legend mode)")
    a = ap.parse_args(argv)
    res = run_job(a.drawing, a.out, unit=a.unit, hospital_beds=a.beds, agent=a.agent, cache_dir=a.cache, rules_file=a.rules, answers_file=a.answers,
                  mode=a.mode, learning_store=a.learning)
    json.dump(res, sys.stdout, indent=1, ensure_ascii=False, default=str); sys.stdout.write("\n")
    return 0 if res["status"] == "done" else (2 if res["status"] == "stopped" else 1)


if __name__ == "__main__":
    sys.exit(main())
