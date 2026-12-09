"""Questions for the engineer, built from everything the reader and the calculation raise.

``build(model, networks, calc) -> (questions, items_to_check)``

Each question: ``id`` (stable: kind + the drawing's own references, so that an answer survives a re-run), ``kind``,
``gas``, ``places`` (sheet, floor, xy in drawing units, xy_m), ``text`` (short English), ``options``,
``recommended``, ``targets`` (what an answer is applied to; answers.py), ``blocks`` (level gas | units | verdict |
none, gases, units, flow_lpm or "unknown", text) and ``tier`` (1 a whole gas, 2 units, 3 path verdicts,
9 information). Repeats of one cause are one question with all their places: one answer applies to all.
Order: tier, then the flow blocked, then the units blocked, then the id. At most CAP questions; the rest go to the
"Items to check" list (still answerable). ``size_differs`` is information: the written diameter stays used.
"""
from __future__ import annotations

import hashlib
import re
from collections import defaultdict

from . import config as C

CAP = 25
KIND_ORDER = ("source", "source_choice", "colour_conflict", "gas_conflict", "layer_gas", "symbol", "department", "attach",
              "diameter_conflict", "ambiguous_label", "size_differs")


def file_key(qid):
    """A file-name-safe, deterministic key of a question id."""
    slug = re.sub(r"[^A-Za-z0-9]+", "-", qid).strip("-")[:48]
    return "%s-%s" % (slug, hashlib.sha256(qid.encode("utf-8")).hexdigest()[:8])


def _place(model, sheet, xy):
    s = model["scale"]
    floor = next((sh["name"] for sh in model["sheets"] if sh["id"] == sheet), None)
    return {"sheet": sheet, "floor": floor, "xy": [round(float(xy[0]), 3), round(float(xy[1]), 3)],
            "xy_m": [round(float(xy[0]) * s, 2), round(float(xy[1]) * s, 2)]}


def _sheet_of(model, xy):
    for sh in model["sheets"]:
        b = sh["bbox"]
        if b[0] <= xy[0] <= b[2] and b[1] <= xy[1] <= b[3]:
            return sh["id"]
    best = min(model["sheets"], key=lambda sh: (max(sh["bbox"][0] - xy[0], 0, xy[0] - sh["bbox"][2]) + max(sh["bbox"][1] - xy[1], 0, xy[1] - sh["bbox"][3]), sh["id"]),
               default=None)
    return best["id"] if best else None


def _gas_flow(calc, gas):
    b = calc.get("building_flows", {}).get(gas)
    if not b:
        return "unknown"
    return b["flow_lpm"] if b["flow_lpm"] is not None else "unknown"


def _gas_units(model, gas):
    return sum(g["units"].get(gas, 0) for g in model["groups"] if not g.get("repeat_of"))


def build(model, networks, calc):
    qs = []
    add = qs.append
    gases_all = [g for g in C.GAS_ORDER]

    # ---- layer table
    for p in model.get("layer_questions", []):
        gas = p.get("gas")
        xy = p.get("at") or [0, 0]
        add({"id": "layer_gas|%s" % p["layer"], "kind": "layer_gas", "gas": gas, "places": [_place(model, _sheet_of(model, xy), xy)],
             "text": "Layer %r (%.1f m of lines): which gas and diameter? %s" % (p["layer"], p["length_m"], "; ".join(p.get("evidence", []))),
             "options": [{"gas": g, "diameter_mm": None} for g in gases_all] + ["not_gas"],
             "recommended": {"gas": gas, "diameter_mm": p.get("diameter_mm")} if gas else "not_gas",
             "targets": [p["layer"]], "tier": 1 if gas else 3,
             "blocks": {"level": "gas" if gas else "none", "gases": [gas] if gas else [], "units": _gas_units(model, gas) if gas else 0,
                        "flow_lpm": _gas_flow(calc, gas) if gas else 0.0,
                        "text": "lines of this layer are not calculated" + (" (proposed %s)" % gas if gas else "")}})
    # ---- colour conflicts
    for c in model.get("conflicts", []):
        if c.get("answer") is not None:
            continue
        add({"id": "colour_conflict|%s|%s" % (c["layer"], c["colour"]), "kind": "colour_conflict", "gas": c["layer_gas"],
             "places": [_place(model, _sheet_of(model, c["at"]), c["at"])],
             "text": "%d line(s) on layer %r (%s) are drawn in colour %s, the colour of the %s layer: which gas are they?"
                     % (c["lines"], c["layer"], c["layer_gas"], c["colour"], c["colour_gas"]),
             "options": ["layer", c["colour_gas"]], "recommended": c["colour_gas"], "targets": [c["id"]], "tier": 1,
             "blocks": {"level": "gas", "gases": [c["layer_gas"]], "units": _gas_units(model, c["layer_gas"]), "flow_lpm": _gas_flow(calc, c["layer_gas"]),
                        "text": "gas %s is not calculated along its pipes" % c["layer_gas"]}})
    # ---- per gas: label conflicts, diameter conflicts, ambiguous labels, sources
    for gas, net in networks.items():
        grp = defaultdict(list)
        for c in net.get("conflicts", []):
            if c.get("answer") is None:
                grp[(c["text_gas"], c["pipe_gas"])].append(c)
        for (tg, pg), cs in sorted(grp.items()):
            add({"id": "gas_conflict|%s|%s" % (tg, pg), "kind": "gas_conflict", "gas": pg,
                 "places": [_place(model, _sheet_of(model, c["at"]), c["at"]) for c in cs],
                 "text": "%d size text(s) name %s but stand on %s pipes with no %s pipe near: are those pipes %s?" % (len(cs), tg, pg, tg, tg),
                 "options": ["layer", tg], "recommended": "layer",
                 "targets": [c["id"] for c in cs] + ["line:%s" % h for c in cs for h in c["handles"]], "tier": 1,
                 "blocks": {"level": "gas", "gases": [pg], "units": _gas_units(model, pg), "flow_lpm": _gas_flow(calc, pg),
                            "text": "gas %s is not calculated along its pipes" % pg}})
        rows = calc["gases"].get(gas, {}).get("rows", [])
        terms = calc["gases"].get(gas, {}).get("terminals", [])
        grp = defaultdict(list)
        for c in net.get("diameter_conflicts", []):
            if c.get("answer") is None:
                grp[(c["layer_mm"], c["text_mm"])].append(c)
        conflict_rows = {r["id"] for r in rows if r["label_state"] == "conflict"}
        for (lm, tm), cs in sorted(grp.items(), key=lambda kv: (kv[0][0], kv[0][1] or 0)):
            units = sum(1 for t in terms if conflict_rows & set(t["rows"]))
            add({"id": "diameter_conflict|%s|%s|%s" % (gas, lm, tm), "kind": "diameter_conflict", "gas": gas,
                 "places": [_place(model, c["sheet"], c["at"]) for c in cs],
                 "text": "%s: the layer says %d mm, a size text beside the pipe says %s mm (%d place(s)): which is right?" % (gas, lm, tm, len(cs)),
                 "options": ["layer", "text"], "recommended": "layer", "targets": sorted({h for c in cs for h in c["texts"]}), "tier": 3,
                 "blocks": {"level": "verdict", "gases": [gas], "units": units, "flow_lpm": 0.0,
                            "text": "paths through these sections are not judged; the section keeps its computed size"}})
        grp = defaultdict(list)
        for lb in net.get("labels", []):
            if lb["state"] == "ambiguous":
                grp[lb["mm"]].append(lb)
        for mm, ls in sorted(grp.items()):
            add({"id": "ambiguous_label|%s|%s" % (gas, mm), "kind": "ambiguous_label", "gas": gas,
                 "places": [_place(model, _sheet_of(model, lb["point"]), lb["point"]) for lb in ls],
                 "text": "%s: %d size text(s) '%d mm' stand as near to two or more pipes: use each for the nearest pipe, or ignore?" % (gas, len(ls), mm),
                 "options": ["nearest", "ignore"], "recommended": "ignore", "targets": sorted({str(lb["handle"]) for lb in ls}), "tier": 3,
                 "blocks": {"level": "verdict", "gases": [gas], "units": 0, "flow_lpm": 0.0,
                            "text": "the pipes they may size keep an estimated diameter; their paths are not judged"}})
        if net.get("source_choice"):
            ch = net["source_choice"]
            add({"id": "source_choice|%s" % gas, "kind": "source_choice", "gas": gas,
                 "places": [_place(model, c["sheet"], net["nodes"][c["node"]]["xy"]) for c in ch],
                 "text": "%s: %d pipe ends touch plant symbols (%s): which is the source?" % (gas, len(ch), "; ".join(c["why"] for c in ch)),
                 "options": [c["id"] for c in ch], "recommended": ch[0]["id"], "targets": [c["node"] for c in ch], "tier": 1,
                 "blocks": {"level": "gas", "gases": [gas], "units": _gas_units(model, gas), "flow_lpm": _gas_flow(calc, gas),
                            "text": "paths of %s are not judged" % gas}})
        elif net.get("source") is None and net.get("source_candidates") is not None and calc["gases"].get(gas, {}).get("status") == "no_source":
            ch = net["source_candidates"][:10]
            add({"id": "source|%s" % gas, "kind": "source", "gas": gas,
                 "places": [_place(model, c["sheet"], net["nodes"][c["node"]]["xy"]) for c in ch] or [_place(model, model["sheets"][0]["id"], model["sheets"][0]["bbox"][:2])],
                 "text": "%s: no pipe end touches a plant symbol. Which pipe end is the source? (%d candidate(s))" % (gas, len(net["source_candidates"])),
                 "options": [c["id"] for c in ch], "recommended": ch[0]["id"] if ch else None, "targets": [c["node"] for c in ch], "tier": 1,
                 "blocks": {"level": "gas", "gases": [gas], "units": _gas_units(model, gas), "flow_lpm": _gas_flow(calc, gas),
                            "text": "nothing of %s along its pipes is calculated" % gas}})
    # ---- unknown blocks at pipe ends
    for u in model.get("unknown_symbols", []):
        xy = u["at"]
        add({"id": "symbol|%s" % u["name"], "kind": "symbol", "gas": None, "places": [_place(model, u["sheets"][0] if u["sheets"] else _sheet_of(model, xy), xy)],
             "text": "Block %r stands at %d open pipe end(s) of %s: what is it?" % (u["name"], u["pipe_ends"], ", ".join(u["gases"])),
             "options": ["terminal", "plant", "box", "line_valve", "bed", "not_gas"], "recommended": None, "targets": [u["name"]], "tier": 2,
             "blocks": {"level": "units", "gases": u["gases"], "units": u["pipe_ends"], "flow_lpm": "unknown",
                        "text": "the pipe ends at it feed nothing until it is named"}})
    # ---- departments not read
    try:
        from medgas_architect.legacy.medgas import approved as AP
        deps = [d for d, _ in AP.departments()]
    except ImportError:                                  # the engine is not on the path: the department words of config
        deps = [d for d, _ in C.DEPARTMENT_WORDS]
    sym = {r["h"]: r for r in model.get("symbols", [])}
    for g in model["groups"]:
        if g["department"] is not None or g.get("repeat_of"):
            continue
        box = g["box_handles"][0] if g["box_handles"] else None
        xy = sym[box]["c"] if box in sym else next(iter(g.get("unit_at", {}).values()), [0, 0])
        add({"id": "department|%s" % g.get("box_key", "+".join(sorted(g["box_handles"]))), "kind": "department", "gas": None,
             "places": [_place(model, g.get("sheet"), xy)],
             "text": "Valve-box group %s on %s (%s): which department? Room texts near it: %s" % (g["id"], g["floor"], g["box"], ", ".join(g.get("room_texts", [])) or "none"),
             "options": deps, "recommended": None, "targets": [g.get("box_key", "+".join(sorted(g["box_handles"])))], "tier": 2,
             "blocks": {"level": "units", "gases": sorted(g["units"]), "units": max(g["units"].values() or [0]), "flow_lpm": "unknown",
                        "text": "the flow of this group is unknown, and so is every section it loads"}})
    # ---- units beside pipe ends (attach?)
    grp = defaultdict(list)
    for q in calc.get("questions", []):
        if q["kind"] == "attach":
            grp[(q["name"], tuple(q["gases"]))].append(q)
    for (name, gs), xs in sorted(grp.items()):
        add({"id": "attach|%s|%s" % (name, "+".join(gs)), "kind": "attach", "gas": gs[0] if len(gs) == 1 else None,
             "places": [_place(model, _sheet_of(model, x["at"]), x["at"]) for x in xs],
             "text": "%d unit(s) %r stand beside pipe ends of %s that stop %.2f-%.2f m short: attach them?"
                     % (len(xs), name, ", ".join(gs), min(x["gap_m"] for x in xs), max(x["gap_m"] for x in xs)),
             "options": ["attach", "not_attached"], "recommended": "attach", "targets": sorted(x["symbol"] for x in xs), "tier": 2,
             "blocks": {"level": "units", "gases": list(gs), "units": len(xs), "flow_lpm": "unknown",
                        "text": "these units are left out and the paths of %s are not judged" % ", ".join(gs)}})
    # ---- written differs from computed (information)
    for gas, g in calc["gases"].items():
        grp = defaultdict(list)
        rows = {r["id"]: r for r in g.get("rows", [])}
        for c in g.get("comparison", []):
            grp[(c["written_mm"], c["computed_mm"])].append(c)
        for (w, cmp_), cs in sorted(grp.items()):
            add({"id": "size_differs|%s|%s|%s" % (gas, w, cmp_), "kind": "size_differs", "gas": gas,
                 "places": [_place(model, rows[c["row"]]["sheet"], rows[c["row"]]["to_xy"]) for c in cs],
                 "text": "%s: %d section(s) written %d mm, the calculation gives %d mm. The written size is used." % (gas, len(cs), w, cmp_),
                 "options": ["keep_written", "use_computed"], "recommended": "keep_written",
                 "targets": ["row:%s:%d" % (c["row"], cmp_) for c in cs], "tier": 9,
                 "blocks": {"level": "none", "gases": [gas], "units": 0, "flow_lpm": 0.0, "text": "information only"}})
    return rank_and_cap(qs, CAP)


def _flow_key(q):
    f = q["blocks"].get("flow_lpm")
    return f if isinstance(f, (int, float)) else float("inf") if f == "unknown" and q["tier"] == 1 else 0.0


def rank_and_cap(qs, cap=CAP):
    """(the first ``cap`` questions, the rest), ordered: tier, flow blocked, units blocked, id."""
    order = sorted(qs, key=lambda q: (q["tier"], -_flow_key(q), -(q["blocks"].get("units") or 0), q["id"]))
    return order[:cap], order[cap:]


def blocking(qs):
    return [q for q in qs if q["blocks"]["level"] != "none"]
