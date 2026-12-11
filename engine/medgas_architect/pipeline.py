"""Understand -> Plan -> Generate -> Validate, with a checkpoint after each stage.

    python -m medgas_architect.pipeline ARCH.dxf OUT_DIR --unit m [--project project.json]
           [--decisions agent-decisions.json] [--agent anthropic] [--stop-after understand|plan]

Outputs in OUT_DIR: understanding.json, demand-registry.json, plan.json, network.json, calculation.json,
validation.json, check-items.json (task M), <name>-MGA.dxf, <name>-MGA.xlsx, maps/*.png, checkpoints.json. The input is never modified.
"""
from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

from .understand.engine import understand, load_state, _slug
from .plan.planner import plan as make_plan
from .plan.grid import Prefs
from .plan.maps import plan_map
from .generate.router import generate, network_json
from .calc.calculate import calculate
from .export.dxf_out import export_dxf, add_check_markers
from .export.excel_out import export_excel
from .validate.validator import validate
from .verify.independent import verify as verify_independent
from .validate.invariants import check_run

VERSION = "MedGas-Architect 5.0"


def _json(path, obj):
    Path(path).write_text(json.dumps(obj, indent=1, ensure_ascii=False, default=_default))


def _default(o):
    try:
        import numpy as np
        if isinstance(o, (np.integer,)):
            return int(o)
        if isinstance(o, (np.floating,)):
            return float(o)
        if isinstance(o, np.ndarray):
            return o.tolist()
    except Exception:
        pass
    if isinstance(o, (set, frozenset)):
        return sorted(o)
    return str(o)


def _read_marks(arch, state, book, project=None):
    """What the engineer marked on the drawing (the engine's equipment reader, with the rule book's gas overrides and,
    engine 4.1, the assumption rules the engineer declined for this project: project["assumptions_off"], and the rules whose
    proposals he accepted: project["proposals_accepted"])."""
    from .equipment.read import read_equipment
    return read_equipment(arch, state["drawing"], state["floors"], state["f"],
                          gas_overrides=[(rx, g, r.id) for r in book.of("terminal.gases") for rx, g in [(r.params["block_name_regex"], r.params["gases"])]],
                          assumptions_off=tuple((project or {}).get("assumptions_off") or ()), spaces=state.get("spaces"),
                          proposals_accepted=tuple((project or {}).get("proposals_accepted") or ()))


def run(arch, out, *, unit=None, project=None, decisions=None, provider=None, stop_after=None, cache_dir=None, maps=True, resume_from=None, equipment=False, legend=False):
    out = Path(out); out.mkdir(parents=True, exist_ok=True)
    project = project or {}
    if legend:                                 # 5.0: the legend mode reads doors with their swings (understand/corridors.py)
        project = dict(project, door_swings=True, drawn_pipes_out=True)   # and takes pipes already drawn out of the wall reading
    cp = []
    t0 = time.time()
    from .rules import load_rules, RuleError
    try:                                       # v3.0: the engineer's rule book is read first; a rule that cannot be
        book = load_rules(project.get("rules_file"))   # applied exactly stops the run before anything else
    except RuleError as ex:
        (out / "STOPPED.md").write_text("# Run stopped: engineer rule book\n\n" + str(ex) + "\n\nFix the rule in rules/engineer-rules.json "
                                        "(see rules/README.md) or set its status to draft.\n")
        _json(out / "checkpoints.json", [{"stage": "rules", "stopped": True, "reason": str(ex)}])
        return {"stopped": {"stage": "rules", "reason": str(ex)}}
    if resume_from == "plan" and (out / "state.pkl").exists():
        model = json.loads((out / "understanding.json").read_text())      # v2.1: reuse the saved understanding
    else:
        model = understand(arch, out, unit=unit, project=project, provider=provider, decisions_file=decisions, cache_dir=cache_dir, maps=maps)
    cp.append({"stage": "understand", "s": round(time.time() - t0, 1), "summary": model["registry_summary"]})
    if stop_after == "understand":
        _json(out / "checkpoints.json", cp); return {"understanding": model}
    state = load_state(out)
    prefs = Prefs.from_dict(project.get("routing_preferences"))
    t = time.time()
    eq = None
    if equipment == "auto":
        # 4.0: a drawing is marked when the engine's own equipment reader finds a terminal unit on a gas layer
        eq = _read_marks(arch, state, book, project)
        equipment = bool(eq.terminals)
        if not equipment:
            eq = None
            if stop_after == "plan":              # the check of an unmarked drawing is the reading only
                _json(out / "checkpoints.json", cp); return {"understanding": model, "mode": "auto-planned"}
    stage = None
    if legend:
        # 5.0: recognise or propose the standard blocks, ask, and route only what the engineer (or an exactly matching
        # learned answer) settled; the accepted items become the equipment the marked-drawing path reads
        from . import legend_mode as LMod
        stage = LMod.run_stage(arch, out, state, model, project, pictures=project.get("question_pictures", True), provider=provider, cache_dir=cache_dir)
        cp.append({"stage": "legend", "s": round(time.time() - t, 1), "ready": stage["ready"], "questions": stage["stage"]["questions"]})
        if not stage["ready"]:
            why = "; ".join(stage["stage"]["why_not_ready"]) or "no unit was accepted"
            reason = {"stage": "legend questions", "stopped": True, "questions": stage["stage"]["questions"],
                      "reason": f"INCOMPLETE: nothing is routed yet. Open: {why}. Answer the legend questions and run again."}
            if stage["stage"].get("stop"):          # the engineer's own choice for a drawing that already has pipes
                reason["reason"] = "INCOMPLETE: " + stage["stage"]["stop"]["reason"]
            cp.append(reason); _json(out / "checkpoints.json", cp)
            _json(out / "legend-result.json", {"status": "INCOMPLETE", "headline": reason["reason"], "stage": stage["stage"]})
            return {"understanding": model, "legend": stage["stage"], "stopped": reason, "mode": "legend"}
        eq, equipment = stage["equipment"], True
        t = time.time()
    mode = "legend" if legend else ("equipment" if equipment else "auto-planned")
    if equipment:
        # v3.0: the engineer marked source, risers, AVSUs, terminal units and AVSU groups; nothing is guessed
        import pickle
        from .equipment import vocab as EV
        from .plan.from_equipment import plan_from_equipment
        from .understand import demand as DM
        style = book.apply_style(EV.learned())
        eq = eq or _read_marks(arch, state, book, project)
        pr = book.of("terminal.theatre_pendants")
        P, dems = plan_from_equipment(state, eq, project, drop_m=style.get("rule_drop_m", 0.6),
                                      pendant_rule=(pr[0].id, pr[0].params) if pr else None)
        from .plan.from_equipment import nothing_routable
        why = nothing_routable(P, eq)
        if why:
            (out / "STOPPED.md").write_text("# Run stopped: nothing to route\n\n" + why + "\n")
            cp.append({"stage": "plan (equipment)", "stopped": True, "reason": why}); _json(out / "checkpoints.json", cp)
            _json(out / "equipment.json", {"terminals": len(eq.terminals), "avsus": len(eq.avsus), "zones": len(eq.zones),
                                             "issues": eq.issues, "ignored": dict(eq.ignored), "assumed": eq.assumed})
            return {"stopped": {"stage": "plan", "reason": why}, "mode": mode}
        P["drafting"] = {k: v for k, v in style.items() if k.startswith("rule_") and k != "rule_terminal_gases"}
        P["rule_book"] = {"path": book.path, "active": [r.id for r in book.active], "draft": [r.id for r in book.rules if r.status == "draft"]}
        if legend:
            P["legend_mode"] = True
            P["legend"] = LMod.plan_block(stage, state)
        state["demands"] = dems
        reg = DM.registry_json(dems)
        for r_, d_ in zip(reg, dems):
            r_["approach"] = getattr(d_, "approach", None); r_["approach_basis"] = getattr(d_, "approach_basis", None)
        (out / "demand-registry.json").write_text(json.dumps(reg, indent=1, ensure_ascii=False, default=str))
        with open(out / "state.pkl", "wb") as fh:
            pickle.dump(state, fh)
        _json(out / "equipment.json", {"terminals": len(eq.terminals), "avsus": len(eq.avsus), "zones": len(eq.zones),
                                         "routable_zones": len(P["zones"]), "risers": eq.risers, "sources": eq.sources,
                                         "issues": eq.issues, "ignored": dict(eq.ignored), "assumed": eq.assumed})
        prefs = book.apply_prefs(Prefs.from_style(EV.learned(), project=project.get("routing_preferences")))   # defaults < learned < project < rules
        prefs.envelope_clearance = False      # B1: the engineer-style export fits each gas's offset to the space (v3.2)
        prefs.rule_forbidden_boxes = [b[:4] for b in book.fixture_boxes(state["drawing"], state["f"])]
        prefs.label_xy = {t.id: (t.x, t.y) for t in state["drawing"].texts}
        prefs.unit_xy = [tuple(x.xy) for x in state["demands"]]
        if legend:
            prefs.corridor_only = stage["masks"]          # the bundle in confirmed corridors, a room by its corridor door
        project = dict(project, gas_spacing_m=style.get("rule_bundle_spacing_m", project.get("gas_spacing_m", 0.10)))
        cp.append({"stage": "plan (equipment)", "s": round(time.time() - t, 1), "zones": len(P["zones"]), "terminals": len(dems),
                   "issues": len(eq.issues), "unresolved": len(P["unresolved"])})
        if stop_after == "plan":
            _json(out / "plan.json", P); _json(out / "checkpoints.json", cp); return {"plan": P, "mode": mode}
    elif not any(x.status in ("confirmed_required", "proposed") for x in state["demands"]):
        # v2.0: explicit stop instead of a planner crash when nothing can be planned (found on the held-out drawing)
        reason = {"stage": "plan", "stopped": True, "reason": "no demand is confirmed or proposed: every position is unresolved, ambiguous or excluded. "
                  "Answer the grouped questions in understanding.json (open_questions) or run with a live agent, then re-run.",
                  "registry": model["registry_summary"]}
        cp.append(reason); _json(out / "checkpoints.json", cp)
        (out / "STOPPED.md").write_text("# Run stopped before planning\n\n" + reason["reason"] + "\n")
        return {"understanding": model, "stopped": reason, "mode": mode}
    if not equipment:
        P = make_plan(state, project, zone_link_m=project.get("zone_link_m", 30.0), max_zone_positions=project.get("max_zone_positions", 16))
        cp.append({"stage": "plan", "s": round(time.time() - t, 1), "zones": len(P["zones"]), "unresolved": len(P["unresolved"])})
        if stop_after == "plan":
            _json(out / "plan.json", P); _json(out / "checkpoints.json", cp); return {"plan": P, "mode": mode}
    t = time.time()
    N = generate(state, P, prefs, gas_spacing_m=project.get("gas_spacing_m", 0.10))
    if legend:                                 # 5.0: every block checked service by service; COMPLETE / INCOMPLETE first
        from .validate import completeness as CPL
        # 5.1: what the router could not reach is asked again in this run (riser, valve box, way into a room)
        LMod.recovery(out, state, stage, N, prefs, pictures=project.get("question_pictures", True))
        P["legend"]["open_cards"] = len(stage["R"]["cards"])
        acc, room_names = LMod.access_of(stage)
        P["legend"]["completeness"] = CPL.check(stage["R"]["units"], N, state["f"], access=acc, room_names=room_names,
                                                open_items=stage["R"]["items"], open_cards=len(stage["R"]["cards"]))
    _json(out / "plan.json", P)
    _json(out / "network.json", network_json(N))
    cp.append({"stage": "generate", "s": round(time.time() - t, 1), "failures": sum(len(v["failures"]) for v in N.floors.values())})
    t = time.time()
    from .rules import sizing as _SZ
    C = calculate(state, P, N, sizing=_SZ.rules_of(book) if equipment else None)
    if equipment:
        from .rules.checks import check_rules
        P["rule_violations"] = [{"rule": r_["id"], "what": r_["type"], **loc} for r_ in check_rules(book, state, P, N, calc=C)
                                if r_["status"] == "FAIL" for loc in r_["locations"]]
    cp.append({"stage": "calculate", "s": round(time.time() - t, 1), "issues": len(C["issues"])})
    name = _slug(Path(arch).stem) or "drawing"
    dxf_out = out / f"{name}-MGA.dxf"
    xlsx_out = out / f"{name}-MGA.xlsx"
    t = time.time()
    # v2.1: the extracted drawing is not needed to write the DXF; release it while the (possibly very large)
    # original drawing is loaded for writing, then reload the saved state
    import gc
    state["drawing"] = None; gc.collect()
    export_dxf(arch, dxf_out, state, P, N, C)
    gc.collect()
    state = load_state(out)
    prov = []
    if "TEST" in str(project.get("label", "")).upper():
        prov.append(f"TEST configuration ({project['label']}): its answers are not the engineer's")
    if not project.get("programme", {}).get("approved"):
        prov.append("department gas programme not approved")
    marked = P.get("mode") == "equipment"
    if not project.get("source") and not (marked and P["source"]["basis"].startswith("marked")):
        prov.append("source location proposed by the program")
    if not project.get("riser") and not marked:
        prov.append("riser proposed by the program")
    if any(x.status == "proposed" for x in state["demands"]):
        prov.append("some demands are proposed, not confirmed")
    prov.append("pressure tables match the engineer's typed copy; not yet checked against the printed HTM 02-01 pages")
    meta = {"package": VERSION, "input": str(arch), "run": str(out), "provisional_reasons": prov, "audit": _audit(project, P, C)}
    # first pass Excel (validation needs it), then the final one with validation results
    V0 = {"summary": {}, "demands": []}
    export_excel(xlsx_out, state, P, N, C, V0, meta)
    V = validate(dxf_out, xlsx_out, state, P, C, net=N)
    # Independent verification: original vector geometry + exported DXF only (never the routing raster)
    t_iv = time.time()
    reg = json.loads((out / "demand-registry.json").read_text())
    floors = [{"id": x.id, "bbox": x.bbox, "auxiliary": bool(x.auxiliary) and x.auxiliary != "False"} for x in state["floors"]]
    IV = verify_independent(dxf_out, state["drawing"], floors, reg, P, state["f"], project)
    CHK = check_run(V, P, N, C, reg, floors, state["f"],        # task M: every breach of the run's invariants is an item
                    orphans=(model.get("answers") or {}).get("orphans"), IV=IV, spaces=state["spaces"])
    meta["check"] = CHK
    export_excel(xlsx_out, state, P, N, C, dict(V, independent=IV), meta)
    add_check_markers(dxf_out, CHK, state["f"], plan_items=P.get("unresolved"))
    cp.append({"stage": "export+validate", "s": round(t_iv - t, 1), "validation": V["summary"]})
    cp.append({"stage": "independent-verification", "s": round(time.time() - t_iv, 1), "verdict": IV["verdict"], "summary": IV["summary"]})
    _json(out / "calculation.json", C)
    _json(out / "validation.json", V)
    _json(out / "independent-verification.json", IV)
    _json(out / "check-items.json", CHK)
    if equipment:
        from .rules.checks import check_rules
        RR = check_rules(book, state, P, N, IV, calc=C)
        _json(out / "rules-report.json", {"rule_book": book.path, "results": RR})
        _rules_sheet(xlsx_out, book, RR)
    if maps:
        (out / "maps").mkdir(exist_ok=True)
        for fl in state["floors"]:
            if fl.id in N.floors:
                plan_map(state["drawing"], state["f"], fl, state["spaces"][fl.id], P, N, state["demands"],
                         out / "maps" / f"plan-{_slug(fl.name)}.png")
    legend_res = None
    if legend:
        LMod.workbook(xlsx_out, P)
        comp = P["legend"]["completeness"]
        legend_res = {"status": comp["status"], "headline": comp["headline"], "completeness": comp, "stage": stage["stage"],
                      "export": P["legend"].get("export"), "recommended_answers": P["legend"]["recommended"]}
        _json(out / "legend-result.json", legend_res)
        _json(out / "plan.json", P)
    cp.append({"stage": "total", "s": round(time.time() - t0, 1)})
    _json(out / "checkpoints.json", cp)
    return {"understanding": model, "plan": P, "network": N, "calculation": C, "validation": V, "independent": IV, "check": CHK,
            "dxf": dxf_out, "xlsx": xlsx_out, "mode": mode, "legend": legend_res}


def resume_after_export(arch, out, *, project=None, maps=True):
    """v2.1: continue a run whose network and DXF were already produced (e.g. a very large drawing stopped at the
    validation stage): rebuild the network from network.json, recalculate, then validate, verify and write the
    workbook and reports. The generated geometry is not recomputed."""
    from .generate.router import Network
    out = Path(out); project = project or {}
    state = load_state(out)
    P = json.loads((out / "plan.json").read_text())
    nj = json.loads((out / "network.json").read_text())
    tup = lambda v: tuple(v) if isinstance(v, list) else v
    N = Network(floors=nj["floors"], risers={k: dict(v, xy=tuple(v["xy"])) for k, v in nj["risers"].items()},
                gas_offsets={k: tuple(v) for k, v in nj["gas_offsets"].items()}, f=nj["f"],
                source={k: tup(v) for k, v in nj["source"].items()})
    for fn in N.floors.values():
        for e in fn["edges"]:
            e["pts"] = [tuple(p) for p in e["pts"]]
        if fn.get("root"):
            fn["root"] = tuple(fn["root"])
    book = None
    if P.get("mode") == "equipment":
        from .rules import load_rules
        book = load_rules(project.get("rules_file"))
        was = (P.get("rule_book") or {}).get("active")
        if was is not None and was != [r.id for r in book.active]:
            from .rules import RuleError
            raise RuleError("the rule book changed since this plan was made (active rules differ): re-run with --resume-from plan "
                            "so that gases, routes and sizes follow the same rules")
        if project.get("hospital_beds"):
            P["hospital_beds"] = project["hospital_beds"]
    from .rules import sizing as _SZ
    C = calculate(state, P, N, sizing=_SZ.rules_of(book) if book else None)
    if P.get("mode") == "equipment":
        from .rules.checks import check_rules
        P["rule_violations"] = [{"rule": r_["id"], "what": r_["type"], **loc} for r_ in check_rules(book, state, P, N, calc=C)
                                if r_["status"] == "FAIL" for loc in r_["locations"]]
    name = _slug(Path(arch).stem) or "drawing"
    dxf_out, xlsx_out = out / f"{name}-MGA.dxf", out / f"{name}-MGA.xlsx"
    meta = {"package": VERSION, "input": str(arch), "run": str(out), "provisional_reasons": ["resumed after export"],
            "audit": _audit(project, P, C)}
    export_excel(xlsx_out, state, P, N, C, {"summary": {}, "demands": []}, meta)
    V = validate(dxf_out, xlsx_out, state, P, C, net=N)
    reg = json.loads((out / "demand-registry.json").read_text())
    floors = [{"id": x.id, "bbox": x.bbox, "auxiliary": bool(x.auxiliary) and x.auxiliary != "False"} for x in state["floors"]]
    IV = verify_independent(dxf_out, state["drawing"], floors, reg, P, state["f"], project)
    U = json.loads((out / "understanding.json").read_text()) if (out / "understanding.json").exists() else {}
    CHK = check_run(V, P, N, C, reg, floors, state["f"], orphans=(U.get("answers") or {}).get("orphans"), IV=IV, spaces=state["spaces"])
    meta["check"] = CHK
    export_excel(xlsx_out, state, P, N, C, dict(V, independent=IV), meta)
    add_check_markers(dxf_out, CHK, state["f"], plan_items=P.get("unresolved"), clear=True)
    _json(out / "calculation.json", C); _json(out / "validation.json", V); _json(out / "independent-verification.json", IV)
    _json(out / "check-items.json", CHK)
    if P.get("mode") == "equipment":
        RR = check_rules(book, state, P, N, IV, calc=C)
        _json(out / "rules-report.json", {"rule_book": book.path, "results": RR})
        _rules_sheet(xlsx_out, book, RR)
    if maps:
        (out / "maps").mkdir(exist_ok=True)
        for fl in state["floors"]:
            if fl.id in N.floors:
                plan_map(state["drawing"], state["f"], fl, state["spaces"][fl.id], P, N, state["demands"], out / "maps" / f"plan-{_slug(fl.name)}.png")
    return {"plan": P, "network": N, "calculation": C, "validation": V, "independent": IV, "check": CHK}


def _rules_sheet(xlsx, book, results):
    """Excel sheet "Engineer rules": every rule in the book with its status and, for active ones, its check."""
    from openpyxl import load_workbook
    wb = load_workbook(xlsx)
    ws = wb.create_sheet("Engineer rules")
    ws.append(["Rule", "Status", "Type", "Engineer's statement", "Check", "Measured", "Locations"])
    by = {r["id"]: r for r in results}
    for r in book.rules:
        x = by.get(r.id, {})
        ws.append([r.id, r.status, r.type, r.statement, x.get("status", "not applied" if r.status != "active" else ""),
                   str(x.get("measured", "")), len(x.get("locations", []))])
    if not book.rules:
        ws.append(["(none)", "", "", "The rule book is empty: the learned style and package defaults apply.", "", "", ""])
    wb.save(xlsx)


def _audit(project, P, C):
    rows = [("Method", "Understand -> Plan -> Generate -> Validate (MedGas Architect 1.0). Calculation engine reused unchanged from MedGas-Unified v1.6 (legacy/medgas).")]
    rows += [("Calculation", m.strip()) for m in C.get("method", [])]
    rows += [("Planning hierarchy", " -> ".join(P["hierarchy"])),
             ("Zone rule", "AVSU groups marked by the engineer (MG-ZONE)" if P.get("mode") == "equipment"
              else f"single linkage {P['zone_link_m']} m per department and floor; at most {P['max_zone_positions']} positions per AVSU (assumption)")]
    rows += [(f"Unresolved {u['id']}", f"{u['decision']}: {u['proposal']}") for u in P["unresolved"]]
    rows += [("Not planned", f"{len(P['not_planned'])} demands (ambiguous/excluded/unresolved) — see Demand sheet")]
    rows += [("Project configuration", json.dumps(project, ensure_ascii=False)[:1000] or "{}")]
    rows += [("Calculation issues", "; ".join(C["issues"]) or "none")]
    return rows


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("arch"); ap.add_argument("out")
    ap.add_argument("--unit", choices=["mm", "cm", "m"])
    ap.add_argument("--project"); ap.add_argument("--decisions"); ap.add_argument("--agent", choices=["anthropic"])
    ap.add_argument("--stop-after", choices=["understand", "plan"])
    ap.add_argument("--no-maps", action="store_true")
    ap.add_argument("--resume-from", choices=["plan", "export"], help="plan: reuse the saved understanding; export: continue after the DXF was exported")
    ap.add_argument("--equipment", action="store_true", help="v3.0: the drawing carries the engineer's marked equipment (source, risers, AVSUs, terminal units, MG-ZONE groups)")
    ap.add_argument("--cache", help="folder for the cached vector extraction (keyed by the input's SHA-256)")
    ap.add_argument("--legend", action="store_true", help="5.0: recognise or propose the engineer's standard blocks, ask, route in corridors only")
    ap.add_argument("--answers", help="answers file (medgas-answers/1.0); its section \"legend\" answers the legend stage")
    ap.add_argument("--recommended", action="store_true", help="5.0, tests and reports only: answer every legend question as the engine suggests")
    ap.add_argument("--learning", help="5.0: learning store (JSON) to reuse exactly matching earlier answers")
    a = ap.parse_args()
    project = json.loads(Path(a.project).read_text()) if a.project else {}
    if a.answers:
        from .answers import load_answers, to_project
        project = to_project(load_answers(a.answers), project)
    if a.learning:
        project["learning_store"] = a.learning
    if a.legend and a.recommended:
        from .legend_mode import settle_recommended
        project["legend_answers"] = settle_recommended(a.arch, Path(a.out) / "recommended", unit=a.unit, project=project, cache_dir=a.cache)
    if a.resume_from == "export":
        r = resume_after_export(a.arch, a.out, project=project, maps=not a.no_maps)
        print(json.dumps(r["validation"]["summary"], indent=1, default=_default)); return
    provider = None
    if a.agent == "anthropic":
        from .agent.providers import AnthropicProvider
        provider = AnthropicProvider()
    r = run(a.arch, a.out, unit=a.unit, project=project, decisions=a.decisions, provider=provider, stop_after=a.stop_after, maps=not a.no_maps, cache_dir=a.cache, resume_from=a.resume_from, equipment=a.equipment, legend=a.legend)
    if r.get("legend") and r["legend"].get("headline"):
        print(r["legend"]["headline"])                  # COMPLETE / INCOMPLETE comes first
    if r.get("stopped"):
        print(json.dumps(r["stopped"], indent=1, default=_default))
    elif "validation" in r:
        print(json.dumps(r["validation"]["summary"], indent=1, default=_default))
    else:
        print(json.dumps(r.get("understanding", {}).get("registry_summary", {}), indent=1))


if __name__ == "__main__":
    main()
