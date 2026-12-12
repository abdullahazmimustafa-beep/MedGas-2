"""Run one job of one stage, then stamp the outputs.

    python job.py <spec.json>

spec = {"kind": "check" | "draw" | "questions" | "repair" | "edit" | "recalc" | "takeoff", "bundle_dir", "drawing", "out", "unit", "beds" (or null),
        "agent" ("none" | "anthropic"), "cache_dir", "app_version", "run_id",
        and for the helper stages: "helper_dir", "from_out" (the run folder the stage starts from),
        "stage" and "from_run" (questions: "reading" | "crossing", and the draw run the crossing starts from), "answers" (the answers file, draw and questions), "mode" ("legend": engine 5.0 legend mode) and "learning_store" (its file), "decisions_from" (draw: the questions run whose agent replies are replayed),
        "edited" (recalc: the drawing the engineer edited), "edit_name" (edit: file name to write), "max_calls" (repair)}
takeoff (calculation only, outside the five steps): "bundle_dir" (engine), "helper_dir" (medgas-takeoff), "drawing", "out",
        "unit" (m | cm | mm, or metres per drawing unit), "answers" (optional answers file of the takeoff questions).

Stages hand a run folder to each other; nothing is saved or uploaded by hand between them.
The agent key and model come from the environment only (ANTHROPIC_API_KEY, MEDGAS_AGENT_MODEL), set by the
application for this process. They are never written to a file. The last line of stdout is the result JSON; the
same record is in <out>/job-result.json with a "stamp" entry added.
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import time
import traceback
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

# The steps of a project come from the app's one step list (renderer/steps.js, also drawn by the interface): the stamp
# says "<step number> <name>" of the step a run belongs to. Runs stamped before this keep their old stamps.
STEPS_JS = HERE.parent / "renderer" / "steps.js"


def load_steps(path=STEPS_JS):
    import re
    text = Path(path).read_text(encoding="utf-8")
    m = re.search(r"/\*STEPS-JSON\*/(.*?)/\*END-STEPS-JSON\*/", text, re.S)
    if not m:
        raise ValueError("no step list in " + str(path))
    return json.loads(m.group(1))


def load_outside(path=STEPS_JS):
    """Kinds of run outside the five steps (steps.js, between the OUTSIDE-JSON markers): {kind: stamp name}."""
    import re
    text = Path(path).read_text(encoding="utf-8")
    m = re.search(r"/\*OUTSIDE-JSON\*/(.*?)/\*END-OUTSIDE-JSON\*/", text, re.S)
    return json.loads(m.group(1)) if m else {}


def stage_name(kind, path=STEPS_JS):
    """The stamp's stage of a kind of run: "<step number> <name>" for a step of the project, the name alone (no number)
    for a kind outside the steps, the kind alone when the list cannot be read (never a second list)."""
    try:
        for n, step in enumerate(load_steps(path), start=1):
            kinds = step.get("kinds") or {}
            if kind in kinds:
                name = kinds[kind]
                return f"{n} {name}" if isinstance(name, str) and name else kind
        name = load_outside(path).get(kind)
        if isinstance(name, str) and name:
            return name
    except (OSError, ValueError, TypeError, AttributeError, KeyError):   # unreadable, or JSON of the wrong shape
        pass
    return kind


def _draw(spec, out):
    import inspect
    from medgas_architect.api import run_job
    extra = {}
    have = inspect.signature(run_job).parameters          # engines before 4.0 know neither the answers file nor the mode
    if "answers_file" in have:
        extra["answers_file"] = spec.get("answers") or None
    if "mode" in have:
        extra["mode"] = "auto"
    # engine 5.0: a legend project runs in legend mode, with the application's learning store (engine docs/LEARNING_STORE.md);
    # an engine without the legend mode runs as before
    if spec.get("mode") == "legend" and "learning_store" in have:
        extra["mode"] = "legend"
        extra["learning_store"] = spec.get("learning_store") or None
    proj = {k: list(spec[k]) for k in ("assumptions_off", "proposals_accepted") if spec.get(k)}   # engine 4.1: his decisions
    if extra.get("mode") == "legend" and spec.get("learning_key"):
        proj["learning_key"] = str(spec["learning_key"])   # engine 5.0: learned answers are counted once per project, not per round
    if proj and "project" in have:
        extra["project"] = proj
    src = spec.get("decisions_from")
    if src and (Path(src) / "agent-decisions.json").is_file():   # the replies of the reading questions are replayed, not asked again
        Path(out).mkdir(parents=True, exist_ok=True)
        if not (Path(out) / "agent-decisions.json").exists():
            shutil.copyfile(Path(src) / "agent-decisions.json", Path(out) / "agent-decisions.json")
    return run_job(spec["drawing"], out, unit=spec["unit"], hospital_beds=spec.get("beds") or None,
                   agent=spec.get("agent") or "none", cache_dir=spec.get("cache_dir") or None, **extra)


def _questions(spec, out):
    import questions_job
    return questions_job.run_questions(spec, out)


def application_name(spec):
    """The application name and version written in every stamp."""
    return f"MedGas 2 {spec.get('app_version', '?')}"


def _check(spec, out):
    import check
    return check.run_check(spec, out)


def _project(spec):
    beds = spec.get("beds")
    if beds is None or beds == "":
        return {}
    if isinstance(beds, str) and beds.isascii() and beds.isdigit():
        beds = int(beds)
    if type(beds) is not int or not 1 <= beds <= 9007199254740991:
        raise ValueError("Hospital capacity must be a positive integer or left unspecified.")
    return {"hospital_beds": beds}


def _repair(spec, out):
    import summary
    from medgas_repair.api import repair
    work = out / "_work"
    rep = repair(spec["from_out"], spec["drawing"], work, model=os.environ.get("MEDGAS_AGENT_MODEL") or "claude-opus-5-5",
                 max_calls=int(spec.get("max_calls") or 50), project=_project(spec))
    oc = rep.get("outcomes") or {}
    acc = rep.get("acceptance") or {}
    info = {"connected": oc.get("connected", 0), "to_engineer": oc.get("to engineer", 0), "not_attempted": oc.get("not attempted", 0),
            "unconnected_before": rep.get("unconnected_before"), "model_calls": rep.get("agent_calls"), "tokens": rep.get("agent_tokens"),
            "accepted": acc.get("accepted"), "worse": acc.get("worse_than_first_run") or [],
            "units": [{k: u.get(k) for k in ("ref", "floor", "zone", "outcome", "confidence", "detail", "why")} for u in rep.get("units", [])]}
    if (work / "repair").exists():
        shutil.move(str(work / "repair"), str(out / "repair"))
        info["report"] = str(out / "repair" / "repair-report.md")
    run2 = work / "run2"
    if info["connected"] and acc.get("accepted") and run2.exists():
        for f in run2.iterdir():
            shutil.move(str(f), str(out / f.name))
        res = summary.result_from_out(out)
        res["agent"] = {"used": True, "calls": rep.get("agent_calls") or 0, "pending_requests": 0}
        res["message"] = f"{info['connected']} unit(s) connected and proven, {info['to_engineer']} left to the engineer. " + res["message"]
    else:
        why = ("no connection could be proven" if not info["connected"] else "the repaired run was not better than the run it started from: " + "; ".join(info["worse"]))
        res = {"status": "nothing", "message": f"Nothing was changed: {why}. The run it started from stands. {info['to_engineer']} unit(s) are left to the engineer.",
               "agent": {"used": True, "calls": rep.get("agent_calls") or 0, "pending_requests": 0}}
    shutil.rmtree(work, ignore_errors=True)
    res["repair"] = info
    return res


TAKEOFF_UNITS = {"m": 1.0, "cm": 0.01, "mm": 0.001}


def takeoff_unit(unit):
    """The drawing unit as metres per drawing unit: the app's unit word (m | cm | mm) or a number."""
    if isinstance(unit, str) and unit in TAKEOFF_UNITS:
        return TAKEOFF_UNITS[unit]
    try:
        v = float(unit)
    except (TypeError, ValueError):
        raise ValueError(f"unknown drawing unit {unit!r}") from None
    if not v > 0:
        raise ValueError(f"unknown drawing unit {unit!r}")
    return v


def _takeoff(spec, out):
    """Calculation only (outside the five steps): the takeoff bundle reads a drawing whose pipes are drawn and writes the
    workbook, takeoff.json, questions.json and pictures/ to out. The engine bundle is on the path (bundle_dir)."""
    from medgas_takeoff.api import run_takeoff
    r = run_takeoff(spec["drawing"], str(out), takeoff_unit(spec["unit"]), answers_file=spec.get("answers") or None,
                    log=lambda *a: None, **_project(spec))
    xlsx = out / ("%s - calculation.xlsx" % Path(spec["drawing"]).stem)
    files = {k: str(v) for k, v in (("xlsx", xlsx), ("takeoff", out / "takeoff.json"), ("questions", out / "questions.json")) if v.is_file()}
    info = {k: r.get(k) for k in ("result", "summary", "questions", "beyond_cap", "answers_not_applied")}
    if r.get("units_that_pass") is not None:
        info["units_that_pass"] = r["units_that_pass"]        # a unit stop: the units whose plan sizes would pass
    if r["status"] == "stopped":
        msg = "Not calculated: " + str(r.get("reason"))
    else:
        msg = "Result %s; %d question(s) for the engineer%s." % (r.get("result"), r.get("questions") or 0,
                                                                  " (and %d more in Items to check)" % r["beyond_cap"] if r.get("beyond_cap") else "")
    return {"status": r["status"], "files": files, "takeoff": info, "message": msg, "agent": {"used": False, "calls": 0, "pending_requests": 0}}


# engine 5.2 (integration 10): what the edit stage shows under "needs your attention": the units without a pipe, the rules
# broken (validator, independent check, ASSUMED-DIRECT pieces) and the wall crossings of assumed routes, from the draw
LEGEND_ATTENTION = ("C-UNIT", "L-RULE-BROKEN", "V-PROHIBITED", "V-STRUCTURE", "V-OUTSIDE", "L-WALL-CROSSING")


def legend_attention(from_out):
    try:
        r = json.loads((Path(from_out) / "job-result.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    lg = r.get("legend") or {}
    items = [i for i in lg.get("items") or [] if i.get("code") in LEGEND_ATTENTION and (i.get("code") != "C-UNIT" or i.get("level") == "fix")]
    return {"items": items[:400], "violations": lg.get("violations"), "count": len(items)} if lg else None


def _edit(spec, out):
    from medgas_recalc.api import export_edit
    name = spec.get("edit_name") or "MedGas-EDIT.dxf"
    dest = out / name
    counts = export_edit(spec["from_out"], spec["drawing"], dest, project=_project(spec))
    res = {"status": "edit-ready", "files": {"edit": str(dest)}, "edit": counts,
           "message": f"Edit file written: {counts.get('route_lines')} route lines, {counts.get('outlets')} outlets, {counts.get('todo')} still without a pipe."}
    la = legend_attention(spec["from_out"])
    if la is not None:
        res["legend_attention"] = la
    return res


def _recalc(spec, out):
    import summary
    from medgas_recalc.api import recalc
    rep = recalc(spec["from_out"], spec["drawing"], spec["edited"], out, project=_project(spec))
    keep = ("code", "floor", "xy", "ref", "refs", "gap_m", "to", "text", "what", "layer", "missing", "not_expected", "pieces", "zone", "through")
    info = {k: rep.get(k) for k in ("status", "route_pieces_read", "outlets", "outlets_with_pipe", "outlets_without_pipe", "connected_by_the_engineer",
                                    "disconnected_by_the_engineer", "joining_tolerance_m", "blocking_counts", "notice_counts")}
    info["blocking"] = [{k: x.get(k) for k in keep if x.get(k) is not None} for x in rep.get("blocking", [])][:200]
    info["notices"] = [{k: x.get(k) for k in keep if x.get(k) is not None} for x in rep.get("notices", [])][:300]
    info["report"] = str(out / "recalc-report.md")
    info["edited"] = spec["edited"]
    if rep.get("status") == "done":
        res = summary.result_from_out(out)
        res["message"] = (f"Recalculated on the engineer's routes: {info['outlets_with_pipe']} of {info['outlets']} outlets have a pipe "
                          f"({info['connected_by_the_engineer']} connected by hand, {info['disconnected_by_the_engineer']} disconnected). " + res["message"])
    else:
        res = {"status": "problems", "message": f"Not calculated: the drawing has {len(rep.get('blocking', []))} problem(s) to fix first. No route was changed.",
               "agent": {"used": False, "calls": 0, "pending_requests": 0}}
    res["recalc"] = info
    return res


def _preview_ready(spec, out, kind):
    """What "show on the drawing" needs from this run: the index of the drawing the engine read (shared by every run of
    that file) and, for a recalculation, the route lines the engineer drew. A failure here never changes the result."""
    try:
        import geomindex
        geomindex.ensure_index(out, spec["drawing"], spec["geom_dir"])
        if kind == "recalc" and spec.get("edited") and Path(spec["edited"]).is_file():
            geomindex.route_lines(spec["edited"], out)
    except Exception as ex:
        try:
            (out / "geom-error.txt").write_text(f"{type(ex).__name__}: {ex}", encoding="utf-8")
        except OSError:
            pass


def main(argv):
    spec = json.loads(Path(argv[1]).read_text(encoding="utf-8"))
    kind = spec.get("kind") or "draw"
    out = Path(spec["out"])
    out.mkdir(parents=True, exist_ok=True)
    bundle_dir = Path(spec["bundle_dir"])
    info = json.loads((bundle_dir / "bundle.json").read_text(encoding="utf-8"))
    helper = None
    if spec.get("helper_dir"):
        helper = json.loads((Path(spec["helper_dir"]) / "bundle.json").read_text(encoding="utf-8"))
        sys.path.insert(0, str(spec["helper_dir"]))
    sys.path.insert(0, str(bundle_dir))
    try:
        capacity = _project(spec)
        spec["beds"] = capacity.get("hospital_beds")
        res = {"check": _check, "draw": _draw, "questions": _questions, "repair": _repair, "edit": _edit, "recalc": _recalc,
               "takeoff": _takeoff}[kind](spec, out)
    except Exception as ex:                       # the stage itself could not be loaded or called
        (out / "job-error.txt").write_text(traceback.format_exc(), encoding="utf-8")
        res = {"status": "error", "message": f"the stage could not be completed: {type(ex).__name__}: {ex}"}
    if kind == "questions":                       # a questions result names its own stage ("reading" | "crossing")
        res["kind"] = kind
    else:
        res["stage"] = kind
    if kind in ("draw", "repair", "recalc") and spec.get("geom_dir"):
        _preview_ready(spec, out, kind)
    import bundle as B
    import stamp as S
    files = res.get("files") or {}
    outlets = res.get("outlets") or {}
    agent = res.get("agent") or {}
    record = {
        "application": application_name(spec),
        "stage": stage_name(kind),
        "bundle": f"{info['name']} {info['version']}",
        "helper": f"{helper['name']} {helper['version']}" if helper else None,
        "bundle_sha256": info.get("sha256"),
        "rules_sha256": info.get("rules_sha256"),
        "input_file": Path(spec["drawing"]).name,
        "input_sha256": B.sha256_file(spec["drawing"]) if Path(spec["drawing"]).is_file() else None,
        "run_id": spec.get("run_id"),
        "date_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "drawing_unit": spec.get("unit"),
        "hospital_beds": spec.get("beds") if res.get("status") != "error" and spec.get("beds") else "not given",
        "agent": "used" if agent.get("used") else "not used",
        "agent_model": os.environ.get("MEDGAS_AGENT_MODEL") if agent.get("used") else None,
        "outlets_routed": outlets.get("routed"),
        "outlets_marked": outlets.get("marked"),
        "result_status": res.get("status"),
    }
    # what the agent actually did: answers recorded by the engine for this run, and requests left unanswered
    dec = out / "agent-decisions.json"
    try:
        d = json.loads(dec.read_text(encoding="utf-8")) if dec.exists() else None
        res.setdefault("agent", {})["decisions_recorded"] = len(d) if isinstance(d, (list, dict)) else 0
    except (OSError, ValueError):
        res.setdefault("agent", {})["decisions_recorded"] = None
    if res.get("status") == "done" or (kind == "takeoff" and files.get("xlsx")):   # the takeoff workbook is stamped whenever written
        record["written"] = S.apply(record, xlsx=files.get("xlsx"), dxf=files.get("dxf"))
    res["stamp"] = record
    try:
        (out / "job-result.json").write_text(json.dumps(res, indent=1, ensure_ascii=False, default=str), encoding="utf-8")
    except OSError:
        pass
    sys.stdout.write("\nMEDGAS-RESULT " + json.dumps(res, ensure_ascii=False, default=str) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
