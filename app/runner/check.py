"""Drawing pre-check: read a marked drawing with the engine's own reading stage and say what must be fixed.

Nothing is routed, sized or written to a drawing. The engine is run up to its plan stage (the same code a full run
starts with), and what it reports is sorted into things the engineer must fix (outlets would be lost) and things he
should confirm (the package filled a value in). No agent is called. An item the app has no text for keeps the
engine's own sentence, so nothing is hidden.
"""
from __future__ import annotations

import json
from collections import OrderedDict
from pathlib import Path

# engine issue kind -> (code shown by the app, level)
KINDS = {
    "no_zone": ("no_zone", "fix"),
    "zone_avsu_count": ("zone_avsu_count", "fix"),
    "zone_label_conflict": ("zone_label_conflict", "fix"),
    "zone_overlap": ("zone_overlap", "confirm"),
    "unknown_equipment": ("unknown_block", "fix"),
    "floor": ("outside_floor", "fix"),
    "extra_riser_circles": ("extra_riser_circles", "confirm"),
    "repeated_riser_gas": ("repeated_riser_gas", "confirm"),
    "extra_plant_group": ("extra_plant_group", "confirm"),
    "plant_outside_floors": ("plant_outside_floors", "fix"),
    "gas_name_vs_labels": ("gas_name_vs_labels", "confirm"),      # engine 3.3
    "terminal_off_gas_layer": ("terminal_off_gas_layer", "fix"),  # engine 4.0: inside a group, it gets no gas
}
# plan item id prefix -> (code, level); E-* items repeat the equipment issues and are skipped
PLAN_IDS = [("P-RISER-", "no_riser", "fix"), ("P-ZONEFLOOR-", "unit_on_other_floor", "fix"), ("P-PENDANTGAS-", "pendant_gas_no_riser", "fix"),
            ("P-ZONEDEPT-", "mixed_departments", "confirm"), ("P-AVSUGAS-", "box_gas_gap", "confirm"), ("P-SOURCE", "source", "confirm")]
LEVELS = ["fix", "confirm"]
# engine 4.1: elements a general rule settled, by (rule, declined by the engineer) -> (code, proposal, choices)
ASSUMED_CODES = (
    ("nearest_zone", False, "zone_assumed", "assumed", ["accept_all", "exclude_all", "look"]),
    ("non_gas_layer", False, "layer_assumed", "assumed", ["accept_all", "exclude_all", "look"]),
    ("nearest_zone", True, "zone_excluded", "excluded", ["restore", "look"]),          # review I-3: left out, undoable
    ("non_gas_layer", True, "layer_excluded", "excluded", ["restore", "look"]),
    ("duplicate_symbol", False, "duplicate_symbols", "default", ["accept_all", "look"]),   # review I-4: ignored, not read
    ("nearest_zone", "proposed", "zone_proposed", "proposed", ["accept_all", "look"]),   # r2 N-1: walls not read: left out
    ("duplicate_symbol", "proposed", "duplicate_proposed", "proposed", ["accept_all", "look"]),   # r2 N-4
    ("service_block", False, "service_blocks_not_read", None, ["look"]),               # review I-1: never an outlet
)
GROUP_OF_CODE = {code: (rule, declined, proposal, choices) for rule, declined, code, proposal, choices in ASSUMED_CODES}


def group_of(it, declined=()):
    """Task Z: every finding is ONE group with its count and ONE decision for the engineer, whatever its kind.
    proposal: "assumed" (a 4.1 rule settled the elements: accept all, exclude all, or look at them), "excluded" (the
    engineer excluded them: they are left out of the runs; restore, or look), "default" (the app goes on with the value it
    filled in: accept all or look), None (nothing can be proposed: look at them, then fix the drawing if needed).
    Fix-level groups offer "look" only: their elements are not drawn until the drawing changes, and the global
    "draw excluding N units" already is their "exclude all" (review M-1)."""
    if it["code"] in GROUP_OF_CODE:
        rule, dec, proposal, choices = GROUP_OF_CODE[it["code"]]
        return {"count": it["n"], "proposal": proposal,
                "rule": rule if rule in ("nearest_zone", "non_gas_layer") or proposal == "proposed" else None,
                "choices": list(choices), "declined": dec is True or (rule in declined and proposal == "assumed")}
    if it["level"] == "confirm":
        return {"count": it["n"], "proposal": "default", "rule": None, "choices": ["accept_all", "look"], "declined": False}
    return {"count": it["n"], "proposal": None, "rule": None, "choices": ["look"], "declined": False}


MAX_WHERE = 60


def _add(items, code, level, where=None, n=1):
    it = items.setdefault(code, {"code": code, "level": level, "n": 0, "where": []})
    it["n"] += n
    if where and len(it["where"]) < MAX_WHERE:
        it["where"].append(where)


def build_report(equipment, plan, registry, declined=()):
    items = OrderedDict()
    for i in equipment.get("issues") or []:
        code, level = KINDS.get(i.get("kind"), ("other", "confirm"))
        w = {"floor": i.get("floor"), "xy": i.get("xy"), "name": i.get("name") or i.get("id"), "id": i.get("id")}
        if code in ("other", "zone_avsu_count", "zone_label_conflict", "extra_riser_circles", "repeated_riser_gas", "gas_name_vs_labels",
                    "terminal_off_gas_layer"):
            w["detail"] = i.get("detail")
        _add(items, code, level, w)
    # blocks off the gas layers: those inside a group are already a "fix" item above (engine 4.0); the rest stay a question
    in_group = sum(1 for i in equipment.get("issues") or [] if i.get("kind") == "terminal_off_gas_layer")
    for what, n in (equipment.get("ignored") or {}).items():
        if "non-gas layer" in what and what.startswith("terminal"):
            n -= min(in_group, n)
        if "non-gas layer" in what and n:
            _add(items, "not_on_gas_layer", "confirm", {"detail": what}, n)
    for u in (plan or {}).get("unresolved") or []:
        uid = str(u.get("id") or "")
        if uid.startswith("E-"):
            continue
        for prefix, code, level in PLAN_IDS:
            if uid.startswith(prefix):
                _add(items, code, level, {"floor": uid[len(prefix):] if code == "no_riser" else None, "name": uid[len(prefix):] or None,
                                          "detail": u.get("proposal")})
                break
        else:
            _add(items, "other", "confirm", {"name": uid, "detail": f"{u.get('decision')}: {u.get('proposal')}"})
    # engine 4.1 (task Z): units a general rule settled are read and drawn; one confirm item per rule, every place listed
    # (the same list the draw run turns into its I-ASSUMED items: plan["assumed_terminals"], from the engine's reader)
    assumed = (plan or {}).get("assumed_terminals")
    if assumed is None:
        assumed = equipment.get("assumed") or []
    kind = lambda a: "proposed" if a.get("proposed") else bool(a.get("declined"))
    for rule, dec, code, _, _ in ASSUMED_CODES:
        xs = sorted((a for a in assumed if a.get("rule") == rule and kind(a) == dec),
                    key=lambda a: (str(a.get("floor")), str(a.get("id"))))
        if xs:
            floors = OrderedDict()
            for a in xs:
                floors[a.get("floor")] = floors.get(a.get("floor"), 0) + 1
            items[code] = {"code": code, "level": "confirm", "n": len(xs), "floors": dict(floors),
                           "where": [{"floor": a.get("floor"), "xy": a.get("xy"), "name": a.get("name") or a.get("id"), "id": a.get("id"),
                                      "zone": a.get("zone"), "detail": a.get("detail")} for a in xs]}
    blocks = OrderedDict()
    for d in registry or []:
        basis = str(d.get("gases_basis") or "")
        if basis.startswith("name") or basis.startswith("engineer rule") or basis in ("block labels", "block attributes"):   # written
            continue
        rep = (d.get("representations") or [{}])[0]
        key = (rep.get("family") or "?", tuple(d.get("gases") or []), basis)
        blocks[key] = blocks.get(key, 0) + 1
    if blocks:
        items["assumed_gases"] = {"code": "assumed_gases", "level": "confirm", "n": sum(blocks.values()), "where": [],
                                  "blocks": [{"name": k[0], "units": n, "gases": list(k[1]), "basis": k[2]} for k, n in blocks.items()]}
    ordered = sorted(items.values(), key=lambda it: LEVELS.index(it["level"]))
    for it in ordered:
        it["group"] = group_of(it, declined)
    risers = equipment.get("risers") or {}
    counts = {"units": equipment.get("terminals", 0), "units_in_groups": len(registry or []), "avsus": equipment.get("avsus", 0),
              "groups": equipment.get("zones", 0), "groups_usable": equipment.get("routable_zones", 0),
              "floors_with_riser": len(risers), "source_found": bool(equipment.get("sources"))}
    return {"ready": not any(it["level"] == "fix" for it in ordered), "counts": counts, "items": ordered,
            "assumptions_off": sorted(declined)}


def _load(p):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _checked_unmarked(spec, out, r):
    model = r.get("understanding") or {}
    summ = model.get("registry_summary") or {}
    n = int(summ.get("total") or 0)
    rep = {"ready": True, "mode": "auto-planned", "items": [],
           "counts": {"units": n, "units_in_groups": 0, "avsus": 0, "groups": 0, "groups_usable": 0, "floors_with_riser": 0, "source_found": False}}
    return _finish(spec, out, rep, f"Nothing is marked on this drawing, so the program reads it and plans by itself. {n} position(s) read. Nothing was routed.")


def legend_report(rep):
    """Engine 5.0, legend mode: the engine's own check (legend_mode.check) as the app's check report. Its items speak of
    standard blocks and questions; none of the marked-drawing items (groups, polygons, ignored blocks) can appear."""
    items = []
    if rep.get("pipes_question"):
        dp = rep.get("drawn_pipes") or {}
        items.append({"code": "legend_drawn_pipes", "level": "confirm", "n": 1,
                      "where": [{"floor": None, "name": g, "detail": f"{v.get('length_m')} m"} for g, v in sorted((dp.get("by_gas") or {}).items())]})
    for kind, code in (("legend_block", "legend_look_alike"), ("unknown_block", "legend_unknown_block")):
        xs = [e for e in rep.get("to_ask") or [] if e.get("kind") == kind]
        if xs:
            where = [dict(w, detail=(e.get("reason") or ", ".join(e.get("clues") or []))) for e in xs for w in e.get("where") or []]
            items.append({"code": code, "level": "confirm", "n": sum(e["count"] for e in xs), "where": where[:MAX_WHERE],
                          "names": [{"name": e["name"], "count": e["count"], "candidates": e.get("candidates") or [], "floors": e.get("floors") or {}} for e in xs]})
    if rep.get("recognised"):
        items.append({"code": "legend_recognised", "level": "info", "n": sum(e["count"] for e in rep["recognised"]), "where": [],
                      "legend_blocks": [{"name": e["block"], "role": e["role"], "count": e["count"], "evidence": e["evidence"], "floors": e["floors"],
                                         "drawn_as": e.get("drawn_as") or {}} for e in rep["recognised"]]})
    kept = rep.get("kept") or {}
    if kept.get("valve_boxes_drawn"):
        items.append({"code": "legend_drawn_valve_boxes", "level": "info", "n": kept["valve_boxes_drawn"], "where": []})
    parts = [o for o in rep.get("outside_sheets") or [] if not o.get("answer")]
    if parts:
        items.append({"code": "legend_floor_part", "level": "confirm", "n": len(parts),
                      "where": [{"floor": o.get("floor_id"), "name": o.get("floor"), "detail": f"{o.get('side')}: {len(o.get('blocks') or [])} block(s)"} for o in parts]})
    outside = rep.get("outside_floors") or []
    if outside:
        items.append({"code": "legend_outside_sheets", "level": "info", "n": sum(e["count"] for e in outside), "where":
                      [{"floor": None, "name": e["name"], "detail": f"x{e['count']}"} for e in outside]})
    fr = rep.get("frames") or {}
    if fr.get("removed"):
        items.append({"code": "legend_frames_removed", "level": "info", "n": fr["removed"], "where": []})
    order = {"confirm": 0, "info": 1}
    items.sort(key=lambda it: order[it["level"]])
    c = rep.get("counts") or {}
    return {"ready": True, "mode": "legend", "items": items, "legend": rep,
            "counts": {"units": c.get("units", 0), "valve_boxes": c.get("valve_boxes", 0), "standard_blocks": c.get("standard_blocks", 0),
                       "questions": c.get("questions", 0), "floors": c.get("floors", 0), "block_names_to_ask": c.get("block_names_to_ask", 0)}}


def _checked_legend(spec, out):
    """A project of engine 5.0 is checked by the legend mode itself: the marked-drawing reader is never run on it."""
    from medgas_architect import legend_mode
    project = {"hospital_beds": int(spec["beds"])} if spec.get("beds") else {}
    rep = legend_report(legend_mode.check(str(spec["drawing"]), out, unit=spec["unit"], project=project, cache_dir=spec.get("cache_dir") or None))
    c = rep["counts"]
    msg = (f"Read {c['floors']} floor(s): {c['standard_blocks']} standard block(s) recognised ({c['units']} unit(s), {c['valve_boxes']} valve box(es)); "
           f"{c['questions']} picture question(s) wait in the next step. Nothing was routed.")
    return _finish(spec, out, rep, msg)


def legend_check_available():
    try:
        from medgas_architect import legend_mode
    except ImportError:
        return False
    return hasattr(legend_mode, "check")


def run_check(spec, out):
    out = Path(out)
    if spec.get("mode") == "legend" and legend_check_available():
        return _checked_legend(spec, out)
    from medgas_architect.pipeline import run
    project = {"hospital_beds": int(spec["beds"])} if spec.get("beds") else {}
    declined = [str(x) for x in spec.get("assumptions_off") or []]       # 4.1 rules the engineer declined (exclude all)
    if declined:
        project["assumptions_off"] = declined
    if spec.get("proposals_accepted"):                    # r2: rules whose proposals (walls not read) the engineer accepted
        project["proposals_accepted"] = [str(x) for x in spec["proposals_accepted"]]
    r = run(str(spec["drawing"]), out, unit=spec["unit"], project=project, provider=None, stop_after="plan", maps=False, equipment="auto")
    mode = r.get("mode") or "equipment"
    if mode == "auto-planned":                    # nothing is marked: the check is the reading only, and the equipment items do not apply
        return _checked_unmarked(spec, out, r)
    eq = _load(out / "equipment.json") or {}
    if r.get("stopped"):
        rep = build_report(eq, {}, [], declined)
        rep["ready"] = False
        rep["stopped"] = str((r["stopped"] or {}).get("reason") or "").strip()[:1500]
        msg = "The drawing cannot be run as it is."
    else:
        rep = build_report(eq, r.get("plan") or {}, _load(out / "demand-registry.json") or [], declined)
        fix = sum(1 for i in rep["items"] if i["level"] == "fix")
        msg = (f"Read {rep['counts']['units']} units in {rep['counts']['groups']} groups; "
               f"{fix} kind(s) of problem to fix, {len(rep['items']) - fix} to confirm. Nothing was routed.")
    rep["mode"] = mode
    return _finish(spec, out, rep, msg)


def _finish(spec, out, rep, msg):
    if spec.get("geom_dir"):                      # keep what a preview needs of the drawing, before the state goes
        try:
            import geomindex
            geomindex.ensure_index(out, spec["drawing"], spec["geom_dir"])
        except Exception as ex:                   # a preview is a convenience: the check result stands without it
            (out / "geom-error.txt").write_text(f"{type(ex).__name__}: {ex}", encoding="utf-8")
    for name in ("state.pkl",):                   # the check keeps its report only, not the engine's working state
        try:
            (out / name).unlink()
        except OSError:
            pass
    return {"status": "checked", "message": msg, "check": rep, "agent": {"used": False, "calls": 0, "pending_requests": 0}}
