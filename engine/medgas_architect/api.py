"""Application entry point (v3.1, unchanged in v3.2 and v3.3): what a desktop app or a web back end calls.

    from medgas_architect.api import run_job
    result = run_job("drawing.dxf", "jobs/0001", unit="m", hospital_beds=240, agent="none")

One call does the whole job on a drawing the engineer marked (docs/INPUT_CONVENTIONS.md) and returns a plain
dictionary, also written to ``<out>/job-result.json``. The app shows that file; it never needs to read the other
outputs to know what happened.

result = {
  "status": "done" | "stopped" | "error",
  "package": "MedGas-Architect 4.0",
  "message": one sentence for the user,
  "files": {"dxf": path, "xlsx": path}                      (status done; also kept when a run routed 0 outlets and
                                                             is "stopped" for that reason, engine 4.0)
  "outlets": {"routed": n, "marked": n, "not_routed": [{"id", "floor", "reason"}]},
  "rules": {"PASS": n, "FAIL": n, "REVIEW": n, "UNVERIFIED": n, "NOT CHECKED": n, "NOT CHECKABLE": n,
            "attention": [{"id", "status", "statement", "measured"}]},
  "for_engineer": [{"id", "question", "note"}]                 open items only he can settle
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


def run_job(drawing, out, *, unit, hospital_beds=None, agent="none", project=None, cache_dir=None, rules_file=None, answers_file=None, mode="auto"):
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

    if mode not in ("auto", "equipment", "auto-planned"):
        raise ValueError(f"mode must be auto, equipment or auto-planned, not {mode!r}")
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
    provider, note = _provider(agent)
    res["agent"]["used"] = provider is not None
    if note:
        res["agent"]["note"] = note
    try:
        r = run(str(drawing), out, unit=unit, project=project, provider=provider, cache_dir=cache_dir, maps=False,
                equipment={"auto": "auto", "equipment": True, "auto-planned": False}[mode])
    except Exception as ex:                      # the app shows the reason; the trace goes to a file, never the key
        (out / "job-error.txt").write_text(traceback.format_exc(), encoding="utf-8") if out.exists() else None
        return done(message=f"the run failed: {type(ex).__name__}: {ex}")
    res["mode"] = r.get("mode")
    req = out / "agent-requests"
    res["agent"]["pending_requests"] = len(list(req.glob("*.json"))) if req.exists() else 0
    if r.get("stopped") or (out / "STOPPED.md").exists() and "validation" not in r:
        why = (r.get("stopped") or {}).get("reason") or (out / "STOPPED.md").read_text(encoding="utf-8")
        return done(status="stopped", message=str(why).strip()[:1500])
    V, P, N = r["validation"], r["plan"], r["network"]
    not_routed_ = not_routed(V, N, P)
    rules = json.loads((out / "rules-report.json").read_text(encoding="utf-8"))["results"] if (out / "rules-report.json").exists() else []
    count = Counter(x["status"] for x in rules)
    routed, _, marked = str(V["summary"].get("connection_rate", "0/0")).partition("/")
    res.update(files={"dxf": str(r["dxf"]), "xlsx": str(r["xlsx"])},
               outlets={"routed": int(routed), "marked": int(marked or 0), "not_routed": not_routed_},
               rules=dict({k: count.get(k, 0) for k in ("PASS", "FAIL", "REVIEW", "UNVERIFIED", "NOT CHECKED", "NOT CHECKABLE")},
                          attention=[{"id": x["id"], "status": x["status"], "statement": x["statement"], "measured": str(x.get("measured"))}
                                     for x in rules if x["status"] in ("FAIL", "REVIEW", "UNVERIFIED")]),
               for_engineer=[{"id": u["id"], "question": u.get("decision"), "note": u.get("proposal")} for u in P.get("unresolved", [])],
               pressure_within_limit=V["summary"].get("pressure_within_limit"))
    n_fail = count.get("FAIL", 0)
    if int(routed) == 0 and int(marked or 0) > 0:
        # engine 4.0: a run that connects none of its outlets has produced no design: never report it as done
        why = Counter(str(x.get("reason") or "no reason given") for x in not_routed_).most_common(3)
        reasons = "; ".join(f"{n} x {w}" for w, n in why) or "no reason was recorded"
        return done(status="stopped", message=f"No outlet could be routed (0 of {marked} planned outlets). Most frequent reasons: "
                                              f"{reasons}. Check the room kinds and walls read on the drawing (understanding.json).")
    return done(status="done", message=f"{routed} of {marked} marked outlets routed; {n_fail} engineer rules failed, "
                                       f"{count.get('REVIEW', 0) + count.get('UNVERIFIED', 0)} need review; {len(res['for_engineer'])} open items for the engineer.")


def not_routed(V, N, P=None):
    """B1: every planned outlet that the independent check does not find correctly connected, with its floor and
    reason. The reason is, in this order: the router's failure for that outlet; the router's failure for the whole
    floor (e.g. no riser on a floor that could not be aligned); the check's own finding (unconnected, or a path
    crossing a constraint). Positions never planned (awaiting the engineer) are not outlets and are not listed.
    Ordered by demand id. Before B1 only the router's per-outlet failures were listed, so an outlet routed but found
    invalid by the check, or one on a floor without a riser, was counted as not routed and yet missing from the list."""
    failure, floor_failure, floor_of = {}, {}, {}
    for z in (P or {}).get("zones", []):
        for d_ in z.get("demands", []):
            floor_of.setdefault(d_, z.get("floor"))
    for fid in sorted(N.floors):
        for e in N.floors[fid].get("edges", []):
            if e.get("demand"):
                floor_of.setdefault(e["demand"], fid)
        for x in N.floors[fid]["failures"]:
            if x.get("demand"):
                failure.setdefault(x["demand"], (x.get("floor") or fid, x.get("reason")))
            else:
                floor_failure.setdefault(fid, f"{x.get('what') or 'floor'}: {x.get('reason')}")
    final = {x["demand"]: x for x in V.get("demands", []) if x.get("demand")}
    ids = {d_ for d_, x in final.items() if x.get("final") not in ("correctly connected", "awaiting engineering clarification")}
    ids |= {d_ for d_ in failure if (final.get(d_) or {}).get("final") != "correctly connected"}
    out = []
    for d_ in ids:
        x = final.get(d_) or {}
        fl, why = failure.get(d_, (floor_of.get(d_), None))
        why = why or floor_failure.get(fl) or f"{x.get('final')}: {x.get('detail') or 'no detail'}"
        out.append({"id": d_, "floor": fl, "reason": why})
    return sorted(out, key=lambda x: str(x["id"]))


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description="MedGas Architect: run one marked drawing (application entry point)")
    ap.add_argument("drawing"); ap.add_argument("out")
    ap.add_argument("--unit", required=True, choices=UNITS)
    ap.add_argument("--beds", type=int, help="hospital size in beds (for the main-line rules)")
    ap.add_argument("--agent", default="none", choices=["none", "anthropic"])
    ap.add_argument("--cache"); ap.add_argument("--rules"); ap.add_argument("--answers")
    a = ap.parse_args(argv)
    res = run_job(a.drawing, a.out, unit=a.unit, hospital_beds=a.beds, agent=a.agent, cache_dir=a.cache, rules_file=a.rules, answers_file=a.answers)
    json.dump(res, sys.stdout, indent=1, ensure_ascii=False, default=str); sys.stdout.write("\n")
    return 0 if res["status"] == "done" else (2 if res["status"] == "stopped" else 1)


if __name__ == "__main__":
    sys.exit(main())
