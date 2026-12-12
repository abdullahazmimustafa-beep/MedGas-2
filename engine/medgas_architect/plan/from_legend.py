"""From the accepted proposals of the legend mode to the objects the existing planner, router and calculation read
(engine 5.0). No second router: the accepted units, valve boxes and risers become the same ``Equipment`` a marked
drawing gives, and the grid router is constrained by masks (``Prefs.corridor_only``):

    eq = equipment(state, R, legend)
    masks = corridor_masks(state, R)        # {floor: {"corridor": bool mask, "rooms": {region number: bool mask}}}

corridor  cells of the confirmed corridor regions that are not wall
room      the room's own cells, plus the free cells of its openings onto a confirmed corridor (so the only way into a
          room is its corridor door); a room without such an opening has no way in and its units fail with the reason
"""
from __future__ import annotations

import numpy as np

from ..equipment.read import Equipment, Terminal, Avsu
from ..understand import corridors as CO

UNIT_LAYER = "MG-UNIT"


def equipment(state, R, lib):
    eq = Equipment()
    units = {u["id"]: u for u in R["units"]}
    grouped = set()
    for b in R["valve_boxes"]:
        if not b["accepted"] or b.get("edit_stage"):     # 5.1: kept for the edit stage: not routed, never asked again
            continue
        box = lib.by_name[b["block"]]
        eq.avsus.append(Avsu(id=b["id"], name=b["block"], xy=tuple(b["xy"]), bbox=(b["xy"][0], b["xy"][1], b["xy"][0], b["xy"][1]),
                             floor=b["floor"], gases=list(box["gases"]), gas_basis="block labels", zone=b["id"]))
        eq.zones[b["id"]] = {"avsu": b["id"], "terminals": list(b["units"]), "floor": b["floor"]}
        grouped |= set(b["units"])
    for uid in sorted(grouped):
        u = units[uid]
        t = Terminal(id=u["id"], name=u["block"], layer=UNIT_LAYER, xy=tuple(u["xy"]), bbox=tuple(u["bbox"]), obb=tuple(u["obb"]) if u["obb"] else None,
                     floor=u["floor"], gases=list(u["gases"]),
                     gas_basis="legend services" if u["services"] else "not stated in the legend",
                     zone=next(b["id"] for b in R["valve_boxes"] if b["accepted"] and uid in b["units"]),
                     outlets=dict(u["services"]) if u["services"] else None)
        t.unit_type = u.get("unit_type")
        t.department = u["department"]
        t.department_basis = f"legend room kind '{u['room_kind']}' (room text '{u['room_label']}')"
        eq.terminals.append(t)
    for fid, r in sorted(R["risers"].items()):
        gases = sorted({g for b in R["valve_boxes"] if b["accepted"] and b["floor"] == fid for g in b["gases"]})
        eq.risers[fid] = {"xy": tuple(r["xy"]), "basis": "riser answered: " + str(r["basis"]), "gases": gases, "circles": 0, "by_gas": {}}
    return eq


def corridor_masks(state, R):
    out = {}
    for fid, a in R["analysis"].items():
        conf = a["confirmed"]
        if conf is None:                                # 5.2: an empty list (no corridor) gives an empty corridor mask
            continue
        sp = state["spaces"][fid]
        corr = CO.corridor_mask(sp, conf)
        free = ~sp.barrier
        rooms = {}
        for rid, acc in a["access"].items():
            k = int(rid[1:])
            m = (sp.labels == k) & free
            th = acc.get("through")                     # 5.1: entered through a neighbour (the engineer's answer)
            if th:
                nk = int(th["neighbour"][1:])
                m |= (sp.labels == nk) & free
                x0, y0, x1, y1 = a["openings"][th["opening"]]["bbox"]
                r0, c0 = sp.cell_of(x0, y0); r1, c1 = sp.cell_of(x1, y1)
                sub = np.zeros_like(m)
                sub[max(r0, 0):r1 + 1, max(c0, 0):c1 + 1] = True
                m |= sub & free & ((sp.labels == 0) | (sp.labels == k) | (sp.labels == nk))
            for i in acc["corridor_doors"]:
                x0, y0, x1, y1 = a["openings"][i]["bbox"]
                r0, c0 = sp.cell_of(x0, y0); r1, c1 = sp.cell_of(x1, y1)
                sub = np.zeros_like(m)
                sub[max(r0, 0):r1 + 1, max(c0, 0):c1 + 1] = True
                m |= sub & free & ((sp.labels == 0) | (sp.labels == k) | corr)
            rooms[k] = m
        out[fid] = {"corridor": corr, "rooms": rooms}
    return out
