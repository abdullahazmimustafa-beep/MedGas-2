"""Completeness of the legend mode (engine 5.0, design item 4): after routing, every block is checked service by service.

    r = check(units, net, f, access=None, room_names=None, open_items=(), open_cards=0)

A service of a unit is connected when the routed network of that gas joins the unit's connection point to the floor's
riser (topology of the gas's own lines: a crossing is not a connection). A unit missing any service is an item with its
place and the reason: the router's own reason, or, when the room has no door onto a confirmed corridor, that fact with
the rooms it opens to. A unit whose block states no services is unknown, never complete. The run is COMPLETE only when
every unit is complete and nothing else is open (declined or impossible proposals, unanswered questions).
``r["headline"]`` is the first line of every summary.
"""
from __future__ import annotations

GAS_ORDER = ["O2", "N2O", "MA4", "SA7", "VAC", "AGSS", "CO2"]


def _reason(u, fail, access, room_names):
    if u.get("edit_stage"):
        return "the engineer decides the way into the room at the edit stage"
    acc = ((access or {}).get(u["floor"]) or {}).get(u["region"]) or {}
    st = acc.get("state")
    if st == "no corridor door":
        names = [(room_names or {}).get(u["floor"], {}).get(r) or r for r in acc.get("opens_to", [])]
        return ("the room has no door onto a confirmed corridor" + (f" (it opens only to {', '.join(names)})" if names else "")
                + ": the engineer decides the crossing at the edit stage")
    if st == "no door found":
        return "no door of the room was found: the engineer decides the way in at the edit stage"
    if fail:
        return f"{fail.get('what', 'route')}: {fail.get('reason', 'not routed')}"
    return None


def route_levels(units, net):
    """5.2: {unit id: "strict" | "room" | "wall" | "direct" | "none" | "no gas"} from the router's record of each unit."""
    lv = {}
    for fn in net.floors.values():
        lv.update((fn.get("routes") or {}).get("units") or {})
    return {u["id"]: ("no gas" if not u.get("gases") else lv.get(u["id"], "none")) for u in units}


def check(units, net, f, access=None, room_names=None, open_items=(), open_cards=0, assumed=False):
    """``assumed`` (5.2): something of the run was assumed (answers not asked, routes outside the strict rules); a run that
    is otherwise complete is then COMPLETE-WITH-ASSUMPTIONS."""
    import networkx as nx
    from ..generate.router import floor_graph, _node
    graphs = {}
    fails = {fl.get("demand"): fl for fn in net.floors.values() for fl in fn["failures"] if fl.get("demand")}
    floor_fail = {fid: next((fl for fl in fn["failures"] if not fl.get("demand")), None) for fid, fn in net.floors.items()}
    rows, items = [], []
    for u in sorted(units, key=lambda u: (u["floor"], u["id"])):
        fid = u["floor"]
        where = [round(float(u["xy"][0]) * f, 2), round(float(u["xy"][1]) * f, 2)]
        base = {"unit": u["id"], "block": u["block"], "floor": u.get("floor_name", fid), "room": u.get("room_label"), "where_m": where}
        if not u.get("services"):
            rows.append(dict(base, state="INCOMPLETE", connected=[], missing=None))
            items.append(dict(base, code="C-UNIT", level="fix", connected=[], missing=None,
                              reason="the block states no services in the legend and no rule gave them: unknown, the engineer decides"))
            continue
        want = [g for g in GAS_ORDER if g in u["services"]]
        got = []
        riser = (net.risers.get(fid) or {}).get("xy")
        for g in want:
            if (fid, g) not in graphs:
                graphs[(fid, g)] = floor_graph(net.floors.get(fid, {}).get("edges", []), gas=g)
            G = graphs[(fid, g)]
            a, b = _node(u["xy"]), (_node(riser) if riser else None)
            if b is not None and a in G and b in G and nx.has_path(G, a, b):
                got.append(g)
        missing = [g for g in want if g not in got]
        decided = bool(missing) and not got and (u.get("edit_stage") or u.get("edit_stage_box"))
        rows.append(dict(base, state="COMPLETE" if not missing else ("EDIT STAGE" if decided else "INCOMPLETE"), connected=got, missing=missing))
        if decided:                                      # 5.1: the engineer's own decision, not an open question
            items.append(dict(base, code="C-UNIT", level="decided", connected=got, missing=missing, reason=u.get("not_routed_reason")
                              or "the engineer connects it at the edit stage"))
            continue
        if missing:
            why = _reason(u, fails.get(u["id"]) or floor_fail.get(fid), access, room_names)
            if not got and u.get("not_routed_reason"):
                why = u["not_routed_reason"]
            if why is None:
                why = ("its valve box was not accepted or not reached" if not got else
                       f"{', '.join(missing)} is not on the run that reaches the unit")
            items.append(dict(base, code="C-UNIT", level="fix", connected=got, missing=missing, reason=why))
    n, ok = len(rows), sum(1 for r in rows if r["state"] == "COMPLETE")
    edit = sum(1 for r in rows if r["state"] == "EDIT STAGE")
    others = [i for i in open_items if i.get("level") == "fix"]
    # 5.2: rules broken by an ASSUMED-DIRECT pipe (L-RULE-BROKEN) and found by the validator or the independent check (V-*)
    viol = [i for i in others if str(i.get("code", "")).startswith(("L-RULE-BROKEN", "V-"))]
    others = [i for i in others if i not in viol]
    complete = n > 0 and ok == n and not others and not open_cards and not viol
    levels = route_levels(units, net) if any((fn.get("routes") for fn in net.floors.values())) else None
    if levels is not None:
        for r in rows:
            if r.get("missing") and not r.get("connected") and levels.get(r["unit"]) not in (None, "no gas"):
                levels[r["unit"]] = "none"              # a pipe drawn but not joined to the riser is no pipe
            r["route"] = levels.get(r["unit"])
    if complete and assumed:
        head = f"COMPLETE-WITH-ASSUMPTIONS: every service of all {n} units is connected; some answers and routes are assumed (check them at the edit stage)"
    elif complete:
        head = f"COMPLETE: every service of all {n} units is connected"
    else:
        parts = []
        if n - ok - edit:
            parts.append(f"{n - ok - edit} of {n} units miss a service")
        elif n and viol:
            parts.append("every unit has a pipe")
        if viol:
            parts.append(f"{len(viol)} rule violation(s) to fix at the edit stage")
        if edit:
            parts.append(f"{edit} of {n} units left to the edit stage by the engineer")
        if not n:
            parts.append("no unit was placed")
        if others:
            parts.append(f"{len(others)} other item(s) to fix")
        if open_cards:
            parts.append(f"{open_cards} question(s) not answered")
        head = "INCOMPLETE: " + "; ".join(parts)
    status = ("COMPLETE-WITH-ASSUMPTIONS" if assumed else "COMPLETE") if complete else "INCOMPLETE"
    by_level = None
    if levels is not None:
        by_level = {k: 0 for k in ("strict", "room", "wall", "direct", "none", "no gas")}
        for v in levels.values():
            by_level[v] = by_level.get(v, 0) + 1
    return {"status": status, "headline": head, "units": n, "complete": ok, "route_levels": by_level,
            "items": items, "rows": rows, "other_items": list(open_items), "open_cards": open_cards}
