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
import math
import re
from collections import defaultdict

from . import config as C
from .reader.gread import end_key

CAP = 25
KIND_ORDER = ("source", "source_choice", "colour_conflict", "gas_conflict", "layer_gas", "symbol", "department", "attach",
              "diameter_conflict", "text_conflict", "ambiguous_label", "dead_end", "size_differs")


def file_key(qid):
    """A file-name-safe, deterministic key of a question id."""
    slug = re.sub(r"[^A-Za-z0-9]+", "-", qid).strip("-")[:48]
    return "%s-%s" % (slug, hashlib.sha256(qid.encode("utf-8")).hexdigest()[:8])


def _place(model, sheet, xy, marks=None, title=""):
    """A place of a question. ``marks`` say what its picture shows: layers / handles (lines), texts, symbols, points,
    segments (network geometry) in the question colour, and numbered ``candidates`` ({tag, option, label, xy and/or
    segments}) whose tags match the options. ``title``: gas, floor and what the options mean."""
    s = model["scale"]
    floor = next((sh["name"] for sh in model["sheets"] if sh["id"] == sheet), None)
    return {"sheet": sheet, "floor": floor, "xy": [round(float(xy[0]), 3), round(float(xy[1]), 3)],
            "xy_m": [round(float(xy[0]) * s, 2), round(float(xy[1]) * s, 2)], "marks": marks or {},
            "title": "%s | %s" % (floor or "?", title) if title else (floor or "?")}


def _seg(net, eid_list):
    by = {e["id"]: e for e in net["edges"]}
    out = []
    for eid in eid_list:
        e = by.get(eid)
        if e and e["kind"] in ("pipe", "assumed"):
            out.append(net["nodes"][e["a"]]["xy"] + net["nodes"][e["b"]]["xy"])
    return out


def recommend_source(cands, gas):
    """The candidate whose plant symbol may feed the gas (it names the gas, or no gas) and is clearly the main plant:
    at least config.MAIN_PLANT_RATIO times the area of every other such candidate's plant. Otherwise None (no evidence)."""
    ok = [c for c in cands if not c.get("plant_gases") or gas in c["plant_gases"]]
    if not ok:
        return None
    ok = sorted(ok, key=lambda c: (-(c.get("plant_area_m2") or 0.0), c["id"]))
    if len(ok) == 1 and len(cands) == 1:
        return ok[0]["id"]
    if len(ok) >= 2 and (ok[0].get("plant_area_m2") or 0.0) < C.MAIN_PLANT_RATIO * (ok[1].get("plant_area_m2") or 0.0):
        return None
    if not (ok[0].get("plant_area_m2") or 0.0) > 0:
        return None
    return ok[0]["id"]


def _sheet_of(model, xy):
    for sh in model["sheets"]:
        b = sh["bbox"]
        if b[0] <= xy[0] <= b[2] and b[1] <= xy[1] <= b[3]:
            return sh["id"]
    best = min(model["sheets"], key=lambda sh: (max(sh["bbox"][0] - xy[0], 0, xy[0] - sh["bbox"][2]) + max(sh["bbox"][1] - xy[1], 0, xy[1] - sh["bbox"][3]), sh["id"]),
               default=None)
    return best["id"] if best else None


def _open_ends(model, net, gas):
    """Every open end of the gas's pipes (an end at no symbol), then every pipe end at a riser mark (the source may come
    up a riser from a floor that is not drawn), trunk ends first, as source options:
    [{"id": "cand:<node>", "node", "sheet", "xy"}]. Used when no source candidate can be proven."""
    s = model["scale"]
    tol = max(C.NODE_TOL_M, C.HEAL_MAX_M) / s
    deg = defaultdict(int)
    for e in net["edges"]:
        if e["kind"] in ("pipe", "assumed"):
            deg[e["a"]] += 1
            deg[e["b"]] += 1
    loose = defaultdict(list)
    for n, d in deg.items():
        if d == 1:
            loose[net["nodes"][n]["sheet"]].append(n)
    out, seen = [], set()
    for c in model.get("components", []):
        if c["gas"] != gas:
            continue
        for e in c["ends"]:
            if e["kind"] not in ("open", "riser"):
                continue
            near = min(loose.get(c["sheet"], []), key=lambda n: (math.hypot(net["nodes"][n]["xy"][0] - e["p"][0], net["nodes"][n]["xy"][1] - e["p"][1]), n), default=None)
            if near is None or near in seen or math.hypot(net["nodes"][near]["xy"][0] - e["p"][0], net["nodes"][near]["xy"][1] - e["p"][1]) > tol:
                continue
            seen.add(near)
            out.append({"id": "cand:%s" % near, "node": near, "sheet": c["sheet"], "xy": list(net["nodes"][near]["xy"]),
                        "label": "open pipe end" if e["kind"] == "open" else "pipe end at a riser mark",
                        "rank": (e["kind"] != "open", c.get("role") == "zone", c["sheet"], -c.get("len_m", 0.0), near)})
    out.sort(key=lambda c: c["rank"])
    for c in out:
        c.pop("rank")
    return out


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
    others = []                                     # layers with only the colour of a gas: answerable, outside the cap
    for p in list(model.get("layer_questions", [])) + list(model.get("other_layers", [])):
        gas = p.get("gas")
        other = bool(p.get("other"))
        add = others.append if other else qs.append
        xy = p.get("at") or [0, 0]
        title = "the lines in blue are on layer %r: which gas and diameter? (proposed %s)" % (p["layer"], ("%s %s mm" % (gas, p.get("diameter_mm")) if p.get("diameter_mm") else gas) if gas else "nothing")
        add({"id": "layer_gas|%s" % p["layer"], "kind": "layer_gas", "gas": gas,
             # the app's layer table shows these as columns (it never parses the text)
             "layer": {"name": p["layer"], "length_m": round(float(p["length_m"]), 1),
                       "proposed": {"gas": gas, "diameter_mm": p.get("diameter_mm")} if gas else None,
                       "confidence": p.get("strength", "none"), "other": other,
                       "tube_mm": list(C.TUBE_MM), "evidence": list(p.get("evidence", []))},
             "places": [_place(model, _sheet_of(model, xy), xy, {"layers": [p["layer"]]}, title)],
             "text": "Layer %r (%.1f m of lines): which gas and diameter? %s" % (p["layer"], p["length_m"], "; ".join(p.get("evidence", []))),
             "options": [{"gas": g, "diameter_mm": None} for g in gases_all] + ["not_gas"],
             # a weak proposal (colour alone, or pipes alone) is never recommended: the engineer chooses
             "recommended": ({"gas": gas, "diameter_mm": p.get("diameter_mm")} if p.get("strength") in ("strong", "medium") else None) if gas else "not_gas",
             "targets": [p["layer"]], "tier": 9 if other else 1 if gas else 3,
             "blocks": {"level": "gas" if (gas and not other) else "none", "gases": [gas] if (gas and not other) else [],
                        "units": _gas_units(model, gas) if (gas and not other) else 0,
                        "flow_lpm": _gas_flow(calc, gas) if (gas and not other) else 0.0,
                        "text": "other layer (not used): only its colour suggests %s; its lines are not pipes unless you say so" % gas if other
                                else "lines of this layer are not calculated" + (" (proposed %s)" % gas if gas else "")}})
    add = qs.append
    # ---- colour conflicts
    for c in model.get("conflicts", []):
        if c.get("answer") is not None:
            continue
        add({"id": "colour_conflict|%s|%s" % (c["layer"], c["colour"]), "kind": "colour_conflict", "gas": c["layer_gas"],
             "places": [_place(model, _sheet_of(model, c["at"]), c["at"], {"handles": c.get("handles", []), "layers": [c["layer"]]},
                               "%s: lines in blue are on layer %r but in the %s colour: %s or %s?" % (c["layer_gas"], c["layer"], c["colour_gas"], c["layer_gas"], c["colour_gas"]))],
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
                 "places": [_place(model, _sheet_of(model, c["at"]), c["at"], {"texts": [c["id"].split(":", 1)[1]], "handles": c["handles"]},
                                   "%s: the text in blue says %s; the pipe in blue is %s. layer = keep %s, %s = the pipe is %s" % (pg, tg, pg, pg, tg, tg)) for c in cs],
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
                 "places": [_place(model, c["sheet"], c["at"], {"texts": c["texts"], "candidates": [
                     {"tag": 1, "option": "layer", "label": "layer %d mm" % lm, "segments": c.get("segments", [])},
                     {"tag": 2, "option": "text", "label": "text %s mm" % tm, "xy": c["at"]}]},
                     "%s: 1 = the pipe's layer says %d mm, 2 = the text says %s mm: which is right?" % (gas, lm, tm)) for c in cs],
                 "text": "%s: the layer says %d mm, a size text beside the pipe says %s mm (%d place(s)): which is right?" % (gas, lm, tm, len(cs)),
                 "options": ["layer", "text"], "recommended": "layer", "targets": sorted({h for c in cs for h in c["texts"]}), "tier": 3,
                 "blocks": {"level": "verdict", "gases": [gas], "units": units, "flow_lpm": 0.0,
                            "text": "paths through these sections are not judged; the section keeps its computed size"}})
        # two different size texts on one section (each assigned to it by the drawing or by the engineer's answer):
        # one question per section, asked once; its answer never brings back a question about either text
        for c in net.get("text_conflicts", []):
            if c.get("answer") is not None:
                continue
            hs = [t["handle"] for t in c["texts"]]
            add({"id": "text_conflict|%s" % c["id"], "kind": "text_conflict", "gas": gas,
                 "places": [_place(model, c["sheet"], c["at"], {"texts": hs, "segments": c["segments"], "candidates": [
                     {"tag": i + 1, "option": "text:%s" % t["handle"], "label": "text %d mm" % t["mm"], "xy": t["point"]} for i, t in enumerate(c["texts"])]},
                     "%s: one section in blue carries %s: which is right, or use the computed size?"
                     % (gas, ", ".join("%d = text %d mm%s" % (i + 1, t["mm"], " (your answer)" if t["provenance"] == "engineer" else "") for i, t in enumerate(c["texts"]))))],
                 "text": "%s: one section carries %d different size texts (%s): which is right, or use the computed size?"
                         % (gas, len(hs), ", ".join("%d mm" % t["mm"] for t in c["texts"])),
                 "options": ["text:%s" % h for h in hs] + ["computed"], "recommended": None, "targets": hs, "tier": 3,
                 "blocks": {"level": "verdict", "gases": [gas], "units": 0, "flow_lpm": 0.0,
                            "text": "the section keeps an estimated diameter; paths through it are not judged"}})
        grp = defaultdict(list)
        for lb in net.get("labels", []):
            if lb["state"] == "ambiguous":
                grp[lb["mm"]].append(lb)
        for mm, ls in sorted(grp.items()):
            ls = sorted(ls, key=lambda lb: str(lb["handle"]))
            add({"id": "ambiguous_label|%s|%s" % (gas, mm), "kind": "ambiguous_label", "gas": gas,
                 # each place is one size text (its "target"): the answer may be one option for all, or
                 # {"per_place": {target: option}} (answers.check_value)
                 "per_place": True,
                 "places": [dict(_place(model, _sheet_of(model, lb["point"]), lb["point"], {"texts": [str(lb["handle"])], "candidates": [
                     {"tag": i + 1, "option": "nearest" if i == 0 else None, "label": "nearest pipe" if i == 0 else "as near", "segments": segs}
                     for i, segs in enumerate(lb.get("chain_segments") or [])]},
                     "%s: text '%d mm' in blue; 1 = nearest pipe (answer nearest), %s; ignore = size none"
                     % (gas, mm, ", ".join(str(i + 1) for i in range(1, len(lb.get("chain_segments") or []))) + " as near" if len(lb.get("chain_segments") or []) > 1 else "no other")), target=str(lb["handle"])) for lb in ls],
                 "text": "%s: %d size text(s) '%d mm' stand as near to two or more pipes: use each for the nearest pipe, or ignore?" % (gas, len(ls), mm),
                 "options": ["nearest", "ignore"], "recommended": "ignore", "targets": sorted({str(lb["handle"]) for lb in ls}), "tier": 3,
                 "blocks": {"level": "verdict", "gases": [gas], "units": 0, "flow_lpm": 0.0,
                            "text": "the pipes they may size keep an estimated diameter; their paths are not judged"}})
        if net.get("source_choice"):
            ch = net["source_choice"]
            legend = "; ".join("%d = %s" % (i + 1, c["plant"]) for i, c in enumerate(ch))
            add({"id": "source_choice|%s" % gas, "kind": "source_choice", "gas": gas,
                 "places": [_place(model, c["sheet"], net["nodes"][c["node"]]["xy"], {"symbols": [c.get("plant_handle")] if c.get("plant_handle") else [],
                                   "candidates": [{"tag": i + 1, "option": c["id"], "label": c["plant"], "xy": net["nodes"][c["node"]]["xy"]}]},
                                   "%s: which pipe end is the source? %s" % (gas, legend)) for i, c in enumerate(ch)],
                 "text": "%s: %d pipe ends touch plant symbols (%s): which is the source?" % (gas, len(ch), "; ".join(c["why"] for c in ch)),
                 "options": [c["id"] for c in ch], "recommended": recommend_source(ch, gas), "targets": [c["node"] for c in ch], "tier": 1,
                 "blocks": {"level": "gas", "gases": [gas], "units": _gas_units(model, gas), "flow_lpm": _gas_flow(calc, gas),
                            "text": "paths of %s are not judged" % gas}})
        elif net.get("source") is None and net.get("source_candidates") is not None and calc["gases"].get(gas, {}).get("status") == "no_source":
            ch = net["source_candidates"][:C.SOURCE_OPTIONS_MAX]
            if ch:
                places = [_place(model, c["sheet"], net["nodes"][c["node"]]["xy"], {"candidates": [{"tag": i + 1, "option": c["id"], "label": c["why"], "xy": net["nodes"][c["node"]]["xy"]}]},
                                 "%s: which numbered pipe end is the source? (candidate %d of %d)" % (gas, i + 1, len(ch))) for i, c in enumerate(ch)]
                said = "%d numbered pipe end(s)" % len(ch)
            else:
                # no candidate can be proven: every open end of the gas's pipes is offered, numbered on whole-floor pictures
                ch = _open_ends(model, net, gas)[:C.SOURCE_OPEN_ENDS_MAX]
                places, by_sheet = [], defaultdict(list)
                for i, c in enumerate(ch):
                    by_sheet[c["sheet"]].append({"tag": i + 1, "option": c["id"], "label": c["label"], "xy": c["xy"]})
                for sid, cands in sorted(by_sheet.items(), key=lambda kv: kv[1][0]["tag"]):
                    b = next(sh["bbox"] for sh in model["sheets"] if sh["id"] == sid)
                    pl = _place(model, sid, [(b[0] + b[2]) / 2.0, (b[1] + b[3]) / 2.0], {"candidates": cands},
                                "%s pipes in red, the whole floor: which numbered pipe end is the source (%s), or is the source not in this drawing?"
                                % (gas, ", ".join(str(c["tag"]) for c in cands)))
                    pl["whole_floor"] = True
                    places.append(pl)
                said = "%d numbered pipe end(s) (open ends, riser marks)" % len(ch)
            options = [c["id"] for c in ch] + ["not_in_drawing"]
            add({"id": "source|%s" % gas, "kind": "source", "gas": gas,
                 "places": places or [_place(model, model["sheets"][0]["id"], model["sheets"][0]["bbox"][:2])],
                 "text": "%s: no pipe end touches a plant symbol. Which pipe end is the source? (%d options: %s, or the source is not in this drawing)"
                         % (gas, len(options), said),
                 # "not_in_drawing": the gas's flows are given, no pressure drop is calculated, the result is INCOMPLETE
                 "options": options, "recommended": ch[0]["id"] if (ch and net["source_candidates"]) else None, "targets": [c["node"] for c in ch], "tier": 1,
                 "blocks": {"level": "gas", "gases": [gas], "units": _gas_units(model, gas), "flow_lpm": _gas_flow(calc, gas),
                            "text": "nothing of %s along its pipes is calculated" % gas}})
    # ---- unknown blocks at pipe ends
    for u in model.get("unknown_symbols", []):
        xy = u["at"]
        add({"id": "symbol|%s" % u["name"], "kind": "symbol", "gas": None,
             "places": [_place(model, u["sheets"][0] if u["sheets"] else _sheet_of(model, xy), xy, {"symbols": u.get("handles", []), "points": [xy]},
                               "block %r in blue at open pipe ends of %s: terminal, plant, box, line valve, bed or not gas?" % (u["name"], ", ".join(u["gases"])))],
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
             "places": [_place(model, g.get("sheet"), xy, {"symbols": ([box] if box else []) + sorted(g.get("unit_at", {}))[:24],
                                                           "points": [list(v) for v in sorted(g.get("unit_at", {}).values())][:24]},
                               "valve box in blue, its units marked: which department? (room texts read: %s)" % (", ".join(g.get("room_texts", [])) or "none"))],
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
             "places": [_place(model, _sheet_of(model, x["at"]), x["at"], {"symbols": [x["symbol"]], "points": [x["at"]]},
                               "%s: unit in blue, pipe end (red dot) %.2f m away: attach the unit to it?" % (", ".join(gs), x["gap_m"])) for x in xs],
             "text": "%d unit(s) %r stand beside pipe ends of %s that stop %.2f-%.2f m short: attach them?"
                     % (len(xs), name, ", ".join(gs), min(x["gap_m"] for x in xs), max(x["gap_m"] for x in xs)),
             "options": ["attach", "not_attached"], "recommended": "attach", "targets": sorted(x["symbol"] for x in xs), "tier": 2,
             "blocks": {"level": "units", "gases": list(gs), "units": len(xs), "flow_lpm": "unknown",
                        "text": "these units are left out and the paths of %s are not judged" % ", ".join(gs)}})
    # ---- pipe in no section (dead ends): one question per gas and floor, its pieces numbered (coordinator decision
    # 2026-12-10): ignore or remove applies to all of them, so that the gas can be judged
    for gas, g in calc["gases"].items():
        by_floor = defaultdict(list)
        for pc in g.get("dead_ends", []):
            by_floor[pc["sheet"]].append(pc)
        for sid, pcs in sorted(by_floor.items(), key=lambda kv: (kv[0] is None, kv[0])):
            floor = next((sh["name"] for sh in model["sheets"] if sh["id"] == sid), "sheet %s" % sid)
            total = sum(pc["length_m"] for pc in pcs)
            add({"id": "dead_end|%s|%s" % (gas, floor), "kind": "dead_end", "gas": gas,
                 "places": [_place(model, pc["sheet"], pc["at"], {"points": [pc["at"]], "candidates": [
                     {"tag": i + 1, "option": None, "label": "%.1f m" % pc["length_m"], "segments": pc.get("segments", []),
                      "sheet": sid, "key": end_key(pc["at"])}]},
                     "%s: %d dead end(s), %.1f m in all, numbered: ignore them (or remove them from the drawing)?" % (gas, len(pcs), total))
                            for i, pc in enumerate(pcs)],
                 "text": "%s, %s: %d piece(s) of pipe, %.1f m in all, connected to the source end at no unit (dead ends): ignore them?" % (gas, floor, len(pcs), total),
                 "options": ["ignore", "remove"], "recommended": None, "targets": sorted({h for pc in pcs for h in pc["handles"]}), "tier": 3,
                 # besides the options: places (by their key) may be answered as units without a symbol, with the unit type
                 # (answers.check_value); never proposed, never automatic
                 "declare_units": {"unit_types": list(C.DECLARED_UNIT_TYPES)},
                 "blocks": {"level": "verdict", "gases": [gas], "units": 0, "flow_lpm": 0.0,
                            "text": "paths of %s are not judged while a dead end is unanswered" % gas}})
    # ---- written differs from computed (information)
    for gas, g in calc["gases"].items():
        grp = defaultdict(list)
        rows = {r["id"]: r for r in g.get("rows", [])}
        for c in g.get("comparison", []):
            grp[(c["written_mm"], c["computed_mm"])].append(c)
        for (w, cmp_), cs in sorted(grp.items()):
            add({"id": "size_differs|%s|%s|%s" % (gas, w, cmp_), "kind": "size_differs", "gas": gas,
                 "places": [_place(model, rows[c["row"]]["sheet"], rows[c["row"]]["to_xy"], {"segments": _seg(networks[gas], rows[c["row"]]["edges"])},
                                   "%s: section %s in blue, written %d mm, calculated %d mm" % (gas, c["row"], w, cmp_)) for c in cs],
                 "text": "%s: %d section(s) written %d mm, the calculation gives %d mm. The written size is used." % (gas, len(cs), w, cmp_),
                 "options": ["keep_written", "use_computed"], "recommended": "keep_written",
                 "targets": ["row:%s:%d" % (c["row"], cmp_) for c in cs], "tier": 9,
                 "blocks": {"level": "none", "gases": [gas], "units": 0, "flow_lpm": 0.0, "text": "information only"}})
    top, rest = rank_and_cap(qs, CAP)
    return top, rest + sorted(others, key=lambda q: q["id"])


def _flow_key(q):
    f = q["blocks"].get("flow_lpm")
    return f if isinstance(f, (int, float)) else float("inf") if f == "unknown" and q["tier"] == 1 else 0.0


def rank_and_cap(qs, cap=CAP):
    """(the first ``cap`` questions, the rest), ordered: tier, flow blocked, units blocked, id."""
    order = sorted(qs, key=lambda q: (q["tier"], -_flow_key(q), -(q["blocks"].get("units") or 0), q["id"]))
    return order[:cap], order[cap:]


def blocking(qs):
    return [q for q in qs if q["blocks"]["level"] != "none"]
