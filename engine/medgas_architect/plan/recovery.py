"""Recovery after a stop (engine 5.1, item 4): what the router could not do becomes new questions of the same run.

    new_cards = cards(state, R, net, masks, prefs)      # after generate(), legend mode

Before 5.1 a legend run that stopped (or left units unrouted) because a point was not passable said so in English and
asked nothing: the engineer could only "run again" with the same answers. Now every such cause is a picture card:

  riser        "riser point not on a passable cell": asked again with the refusal reason, the nearest point of the
               floor's largest confirmed-corridor network as a numbered option, "none", and a click on the picture
  valve box    "AVSU point not passable" / "no free cell for the AVSU" / no route from the box to the riser: move it to
               the nearest point of the corridor network that reaches the riser (shown), keep it where it is and connect
               it at the edit stage, or click a point (``legend.valve_box_places``)
  room         a room whose units are unrouted because it has no door onto a confirmed corridor or no door was found:
               the room and its neighbours; the door is one of Python's openings of the room (through that neighbour),
               or in the wall toward a confirmed corridor at a side Python finds (a point), or a click, or "I decide at
               the edit stage" (``legend.room_doors``)

Free text is always possible (the app's note on any card). The answers are read by plan/proposals.py on the next run:
``valve_box_places`` (``apply_box_place``), ``room_doors`` (``apply_room_doors``). Deterministic: sorted by floor, key.
Settings: ``SETTINGS`` (provisional, with their bases).
"""
from __future__ import annotations

import math

import numpy as np

SETTINGS = {
    "door_width_m": 1.0,         # an engineer-declared door: a 1.0 m opening, the synthetic and common single door leaf
    "side_wall_max_m": 0.6,      # a room side "faces" a confirmed corridor when the wall between is at most this thick
    "side_min_m": 1.0,           # a side shorter than this is not offered (no door fits)
    "room_card_pad_m": 4.0,      # the room card's picture: the room grown by this, so its neighbours show
    "point_snap_m": 3.0,         # a clicked box point moves at most this far to the corridor network (riser_click_snap_m)
    "riser_avoid_m": 3.0,        # a riser suggested after a refusal lies farther than this from the refused point (the
                                 # click tolerance: anything nearer is the same place for the engineer and the router)
    "max_failed": 2,             # after this many failed answers for one room only the edit stage, a click and free text
    "riser_min_share": 0.05,     # the router's own rule (grid.nearest_free_main): a riser joins a corridor piece that holds
                                 # at least this share of the floor's passable corridor cells
}


def _m(xy, f):
    return [round(float(xy[0]) * f, 2), round(float(xy[1]) * f, 2)]


def region_name(sp, rid):
    """How a region is named on the cards, in the reasons and on the pictures: its text and its number, "WARD 1 (R2)"."""
    r = sp.regions.get(rid)
    label = " ".join(t for _, t in r.labels) if r is not None else ""
    return f"{label} ({rid})" if label else rid


def pt_value(prefix, xy, f):
    """An option that is a place (o: through a neighbour's opening, d: a door at an opening, s: a door in the wall toward
    a corridor) carries the place itself, in centimetres of the metre frame: an answer stays valid when other doors are
    opened meanwhile (integration 9: numbers into a list changed between rounds)."""
    return f"{prefix}{int(round(xy[0] * f * 100))}_{int(round(xy[1] * f * 100))}"


def parse_pt(v, f):
    import re
    m = re.fullmatch(r"([ods])(-?\d+)_(-?\d+)", str(v))
    return (m.group(1), (int(m.group(2)) / 100 / f, int(m.group(3)) / 100 / f)) if m else (None, None)


def on_boundary(sp, xy, rid, f, tol_m=0.75):
    """True when a cell of region ``rid`` lies within ``tol_m`` of ``xy`` (the option really is on that region's edge)."""
    r0, c0 = sp.cell_of(*xy)
    n = int(np.ceil(tol_m / (sp.cell * f)))
    sub = sp.labels[max(0, r0 - n):r0 + n + 1, max(0, c0 - n):c0 + n + 1]
    return bool((sub == int(rid[1:])).any())


def room_key(floor_name, reg, f):
    """A room's key for ``legend.room_doors``: floor name and centroid in metres (stable for one reading)."""
    return f"{floor_name}|{reg.centroid[0] * f:.2f}|{reg.centroid[1] * f:.2f}"


def network(state, fid, corridor_mask, riser_xy, prefs=None):
    """(grid, ok, main): the routing grid, its passable corridor cells, and the cells of the corridor network that holds
    the riser (else the largest one)."""
    from scipy import ndimage
    from .grid import RoutingGrid, Prefs
    sp = state["spaces"][fid]
    g = RoutingGrid(sp, state["f"], prefs or Prefs())
    ok = g.passable() & g.pooled_all(corridor_mask)
    lab, n = ndimage.label(ok)
    if n == 0:
        return g, ok, ok
    keep = None
    if riser_xy is not None:                             # the piece the router itself would join the riser to
        c = g.nearest_free_main(*riser_xy, ok, max_m=6.0, min_share=SETTINGS["riser_min_share"])
        if c is not None:
            keep = lab[c]
    if keep is None:
        sizes = np.bincount(lab.ravel()); sizes[0] = 0
        keep = int(np.argmax(sizes))
    return g, ok, lab == keep


def riser_candidate(g, ok, refused_xy):
    """A riser point the router accepts (a cell of a corridor piece holding at least ``riser_min_share`` of the floor's
    corridor cells, checked with the router's own grid.nearest_free_main) and farther than ``riser_avoid_m`` from the
    refused point: the nearest such cell, ties by row and column; None when there is none."""
    from scipy import ndimage
    lab, n = ndimage.label(ok)
    if n == 0:
        return None
    sizes = np.bincount(lab.ravel()); sizes[0] = 0
    big = sizes >= max(1, SETTINGS["riser_min_share"] * sizes.sum())
    cand = ok & big[lab]
    rr, cc = np.nonzero(cand)
    if not len(rr):
        return None
    X = g.origin[0] + (cc + 0.5) * g.cell; Y = g.origin[1] + (rr + 0.5) * g.cell
    d = np.hypot(X - refused_xy[0], Y - refused_xy[1]) * g.f
    for i in np.lexsort((cc, rr, np.round(d, 6))):
        if d[i] <= SETTINGS["riser_avoid_m"]:
            continue
        p = (float(X[i]), float(Y[i]))
        if g.nearest_free_main(*p, ok, max_m=6.0, min_share=SETTINGS["riser_min_share"]) is not None:
            return p
    return None


def nearest_on(g, mask, xy, max_m=None):
    """The centre of the nearest cell of ``mask`` to ``xy`` (drawing units) and its distance in metres; ties: row, column."""
    rr, cc = np.nonzero(mask)
    if not len(rr):
        return None, None
    X = g.origin[0] + (cc + 0.5) * g.cell; Y = g.origin[1] + (rr + 0.5) * g.cell
    d = np.hypot(X - xy[0], Y - xy[1])
    i = int(np.lexsort((cc, rr, np.round(d, 6)))[0])
    dm = float(d[i]) * g.f
    if max_m is not None and dm > max_m:
        return None, dm
    return (float(X[i]), float(Y[i])), dm


def cards(state, R, net, masks, prefs=None, answers=None):
    """New cards for what the router could not do (see the module text). ``R``: plan/proposals.propose result;
    ``net``: the routed network; ``masks``: from_legend.corridor_masks; ``answers``: the legend answers of the run (a room
    asked again keeps one thread: ``thread``)."""
    from .proposals import _card, _bbox_of, _region_sig
    f = state["f"]
    names = {fl.id: fl.name for fl in state["floors"] if fl.id in state["spaces"]}
    by_id = {u["id"]: u for u in R["units"]}
    out = []
    for fid in sorted(net.floors):
        fails = net.floors[fid]["failures"]
        if not fails or fid not in masks:
            continue
        sp = state["spaces"][fid]
        fl = next(x for x in state["floors"] if x.id == fid)
        riser = R["risers"].get(fid)
        g, ok, main = network(state, fid, masks[fid]["corridor"], riser["xy"] if riser else None, prefs)
        conf = R["analysis"][fid]["confirmed"] or []
        # riser
        rf = [x for x in fails if x.get("what") == "riser" and "passable" in str(x.get("reason"))]
        if rf and riser:
            p = riser_candidate(g, ok, riser["xy"])
            units = sum(1 for u in R["units"] if u["floor"] == fid)
            opts = ([{"value": "c0", "text": "the nearest point of the floor's main corridor network", "xy_m": _m(p, f)}] if p else []) \
                + [{"value": "none", "text": "none of these (click the riser on the picture)"}]
            c = _card("riser", fid, [{"key": fl.name, "candidates": 1 if p else 0,
                                      "rejected": {"point": [round(riser["xy"][0], 3), round(riser["xy"][1], 3)], "failed": True,
                                                   "previous_answer": str(riser.get("basis") or ""),
                                                   "reason": "the route finder found no passable corridor cell within 6 m of it "
                                                             "(a pocket closed by walls, or a wall)"}}],
                      {"floor": fid, "bbox": [round(v, 3) for v in fl.bbox], "regions": sorted(conf, key=lambda r: int(r[1:])),
                       "marks": [[riser["xy"][0], riser["xy"][1], "X"]] + ([[p[0], p[1], "c0"]] if p else [])},
                      opts, {fl.name: "c0"} if p else None,
                      {"answer": "no riser", "note": "nothing is routed on this floor: a riser is never invented"},
                      {"floor": fl.name, "recovery": "riser not passable"}, 950)
            c["pick"] = {"kind": "point", "writes": "risers", "transform": f"questions/{c['id']}.json", "tolerance_m": 3.0,
                         "shows": "confirmed corridors (filled)"}
            c["recovery"] = {"cause": "riser point not passable", "units": units}
            out.append(c)
            continue                                        # nothing else on this floor was tried
        # valve boxes
        zone_fail = {}
        for x in fails:
            if x.get("zone") and x.get("what") in ("avsu", "backbone"):
                zone_fail.setdefault(x["zone"], x)
        for b in sorted((b for b in R["valve_boxes"] if b["accepted"] and b["floor"] == fid and b["id"] in zone_fail), key=lambda b: b["key"]):
            x = zone_fail[b["id"]]
            p, d = nearest_on(g, main, b["xy"])
            cause = ("its point is not on a passable corridor cell" if x["what"] == "avsu"
                     else "no corridor route joins it to the riser (the corridors between are not confirmed, or a wall closes them)")
            # 5.1 review: the move is recommended only when every unit of the box can still reach the moved point
            cut = unreachable(state, fid, g, masks[fid], [by_id[i] for i in b["units"] if i in by_id], p) if p else []
            mtext = f"move it to the nearest point of the corridor network that reaches the riser ({d:.1f} m away)" if p else ""
            if cut:
                mtext += f"; {len(cut)} of its {len(b['units'])} units cannot reach it from there (a wall or an unconfirmed corridor between)"
            opts = ([{"value": "move", "text": mtext, "xy_m": _m(p, f), "unreachable_units": cut, "unreachable": len(cut),
                      "units": len(b["units"]), "distance_m": round(d, 1)}] if p else []) \
                + [{"value": "keep", "text": "keep it where it is; I connect it at the edit stage"}]
            c = _card_any(_card, "valve_box_place", fid,
                          [{"key": b["key"], "block": b["block"], "units": len(b["units"]), "rooms": b["rooms"], "xy_m": _m(b["xy"], f),
                            "reason": cause, "router": x.get("reason")}],
                          {"floor": fid, "bbox": _bbox_of([(b["xy"][0], b["xy"][1], b["xy"][0], b["xy"][1])] + ([(p[0], p[1], p[0], p[1])] if p else []), 6.0 / f),
                           "regions": sorted(conf, key=lambda r: int(r[1:])),
                           "marks": [[b["xy"][0], b["xy"][1], b["id"]]] + ([[p[0], p[1], "move"]] if p else [])},
                          opts, {b["key"]: "move"} if p and not cut else None,
                          {"answer": "not routed", "note": "its rooms stay unconnected and listed"},
                          {"floor": fl.name, "box": b["block"], "recovery": cause}, 700 + len(b["units"]))
            c["pick"] = {"kind": "point", "writes": "valve_box_places", "transform": f"questions/{c['id']}.json",
                         "tolerance_m": SETTINGS["point_snap_m"], "shows": "confirmed corridors (filled)"}
            c["recovery"] = {"cause": x.get("reason"), "units": len(b["units"])}
            out.append(c)
        # integ8: the confirmed corridors are separate pieces and valve boxes stand off the riser's piece
        sc = split_card(state, R, fid, fl, g, ok, main, conf, fails, answers or {})
        if sc:
            out.append(sc)
        # 5.1 review: units whose branch found no route although their room has a door onto a corridor
        bfail = {}
        for x in fails:
            if x.get("what") in ("branch", "terminal") and x.get("demand") in by_id:
                u = by_id[x["demand"]]
                st = (R["analysis"][fid]["access"].get(u["region"]) or {}).get("state")
                if not u.get("edit_stage") and st not in ("no corridor door", "no door found"):
                    bfail.setdefault(u["region"], []).append((u, x))
        for rid in sorted(bfail, key=lambda r: int(r[1:])):
            out.append(branch_card(state, R, fid, fl, rid, bfail[rid], conf))
        # rooms without a way in, whose units are unrouted
        failed_units = {x.get("demand") for x in fails if x.get("demand")}
        acc = R["analysis"][fid]["access"]
        ops = R["analysis"][fid]["openings"]
        rooms = {}
        for uid in sorted(failed_units):
            u = by_id.get(uid)
            if u is None or u.get("edit_stage"):
                continue
            st = (acc.get(u["region"]) or {}).get("state")
            if st in ("no corridor door", "no door found"):
                rooms.setdefault(u["region"], []).append(u)
        for rid in sorted(rooms, key=lambda r: int(r[1:])):
            reg = sp.regions[rid]
            a = acc[rid]
            key = room_key(fl.name, reg, f)
            opts, marks = [], []
            for oid in sorted(a["other_doors"]):
                o = ops[oid]
                nb = o["b"] if o["a"] == rid else o["a"]
                nb_acc = acc.get(nb) or {}
                if not nb_acc.get("corridor_doors") or not (on_boundary(sp, o["xy"], rid, f) and on_boundary(sp, o["xy"], nb, f)):
                    continue                                # a door into a room without a corridor door, or not on both edges
                mk = f"o{sum(1 for x in opts if x['value'][0] == 'o') + 1}"
                opts.append({"value": pt_value("o", o["xy"], f), "mark": mk, "region": nb,
                             "text": f"through the door to {region_name(sp, nb)} ({o['width_m']:.1f} m wide), then by its corridor door", "xy_m": _m(o["xy"], f)})
                marks.append([o["xy"][0], o["xy"][1], mk])
            for i, (p, cr, length) in enumerate(sides(state, fid, rid, conf)):
                mk = f"s{i + 1}"
                opts.append({"value": pt_value("s", p, f), "mark": mk, "region": cr,
                             "text": f"a door in the wall toward the corridor {region_name(sp, cr)} here (the wall side is {length:.1f} m long)", "xy_m": _m(p, f)})
                marks.append([p[0], p[1], mk])
            opts.append({"value": "edit_stage", "text": "I decide the way in at the edit stage"})
            label = " ".join(t for _, t in reg.labels)
            nbs = sorted(set(a.get("opens_to") or []) | {c_ for c_ in conf if _touches(sp, rid, c_, f)}, key=lambda r: int(r[1:]))
            c = _card_any(_card, "room_door", fid,
                          [{"key": key, "region": rid, "label": label, "state": a["state"], "units": len(rooms[rid]),
                            "opens_to": [{"region": r, "label": region_name(sp, r)} for r in a.get("opens_to") or []],
                            "signature": _region_sig(reg, fl.name, f)}],
                          {"floor": fid, "bbox": [round(v, 3) for v in _grow(reg.bbox, SETTINGS["room_card_pad_m"] / f)],
                           "regions": [rid] + nbs, "marks": marks, "outline": [round(v, 3) for v in reg.bbox]},
                          opts, None,
                          {"answer": "not connected", "note": "the room's units stay unconnected and listed; the engineer decides at the edit stage"},
                          {"floor": fl.name, "room": label, "state": a["state"]}, 600 + len(rooms[rid]))
            c["pick"] = {"kind": "point", "writes": "room_doors", "transform": f"questions/{c['id']}.json", "tolerance_m": SETTINGS["side_wall_max_m"],
                         "shows": "the room and its neighbours; click on the wall where the door is"}
            c["recovery"] = {"cause": a["state"], "units": len(rooms[rid])}
            out.append(c)
    return [thread(c, answers or {}) for c in out]


def _answer_text(v):
    return "a clicked point" if isinstance(v, dict) else str(v)


def thread(c, answers):
    """One recovery thread per room (integration of 2026-12-11: a room was asked under changing card kinds and never
    connected). A room that already has an answer in ``legend.room_doors`` and is still not reached is asked again as the
    SAME card (kind room_door, same id), showing the earlier answer and why it did not work; after ``max_failed`` failed
    answers (``legend.room_door_history``, kept by the application) only "the edit stage", a click and free text remain."""
    if c["kind"] not in ("room_door", "branch_blocked"):
        return c
    s = c["subjects"][0]
    key = s["key"]
    prev = (answers.get("room_doors") or {}).get(key)
    if prev is None:
        return c
    hist = (answers.get("room_door_history") or {}).get(key) or [prev]
    failed = max(1, len(hist))
    why = c["recovery"]["cause"]
    if c["kind"] == "branch_blocked":                    # the same card as the room's first one
        from .proposals import _hash, TITLES, WRITES
        c["kind"] = "room_door"
        c["id"] = _hash(["room_door", c["floor"], [key]])
        c["image"] = f"questions/{c['id']}.png"
        c["title"], c["writes"] = TITLES["room_door"], WRITES["room_door"]
        c["pick"]["transform"] = f"questions/{c['id']}.json"
        c["signature"]["kind"] = "room_door"
    s["previous"] = {"answer": _answer_text(prev), "failed": failed, "why": why}
    if failed >= SETTINGS["max_failed"]:
        c["answers"] = [a for a in c["answers"] if a["value"] == "edit_stage"] or [{"value": "edit_stage", "text": "I decide the way in at the edit stage"}]
        c["suggestion"] = None
    return c


def split_card(state, R, fid, fl, g, ok, main, conf, fails, answers):
    """A floor whose valve boxes could not be joined to the riser because the confirmed corridors are separate pieces:
    the pieces numbered P1.. on the picture (largest first), the riser's piece, the boxes on other pieces; the engineer
    clicks a link (the region under the click becomes a corridor; ``legend.corridor_links``, clicks accumulate) or leaves
    the boxes off the riser's piece to the edit stage. Free text always."""
    from scipy import ndimage
    from .proposals import _card
    from .proposals import links_of
    if "edit_stage" in links_of((answers.get("corridor_links") or {}).get(fl.name)):
        return None
    if not any(x.get("what") in ("backbone", "avsu") for x in fails):
        return None
    f = state["f"]
    lab, n = ndimage.label(ok)
    if n < 2:
        return None
    sizes = np.bincount(lab.ravel()); sizes[0] = 0
    order = [int(k) for k in np.argsort(-sizes, kind="stable") if k > 0 and sizes[k] * (g.cell * f) ** 2 >= 1.0]
    num = {k: i + 1 for i, k in enumerate(order)}
    mk = int(np.unique(lab[main])[-1]) if main.any() else None
    elsewhere, marks = [], []
    for b in sorted((b for b in R["valve_boxes"] if b["accepted"] and b["floor"] == fid and not b.get("edit_stage") and b.get("xy")), key=lambda b: b["key"]):
        c = g.nearest_free(*b["xy"], ok, max_m=3.0)
        if c is None or lab[c] != mk:
            elsewhere.append({"box": b["id"], "block": b["block"], "piece": f"P{num.get(int(lab[c]))}" if c is not None and lab[c] in num else None,
                              "units": len(b["units"]), "xy_m": _m(b["xy"], f)})
            marks.append([b["xy"][0], b["xy"][1], b["id"]])
    if not elsewhere:
        return None
    pieces = []
    for k in order:
        rr, cc = np.nonzero(lab == k)
        x, y = g.origin[0] + (cc.mean() + 0.5) * g.cell, g.origin[1] + (rr.mean() + 0.5) * g.cell
        rs = sorted({f"R{int(v)}" for v in np.unique(g.labels[lab == k]) if v > 0}, key=lambda r: int(r[1:]))
        pieces.append({"piece": f"P{num[k]}", "area_m2": round(float(sizes[k] * (g.cell * f) ** 2), 1), "regions": rs, "xy_m": _m((x, y), f)})
        marks.append([x, y, f"P{num[k]}"])
    rx = R["risers"][fid]["xy"]
    marks.append([rx[0], rx[1], "riser"])
    # integration 9: each piece is filled in its own colour, the same as its P label (fixed palette, by piece number)
    pal = ["#1f77b4", "#d62728", "#2ca02c", "#9467bd", "#ff7f0e", "#17becf", "#8c564b", "#e377c2", "#7f7f7f", "#bcbd22"]
    picces = [{"label": x["piece"], "colour": pal[i % len(pal)], "regions": x["regions"]} for i, x in enumerate(pieces)]
    c = _card("corridor_split", fid,
              [{"key": fl.name, "pieces": pieces, "riser_piece": f"P{num.get(mk)}" if mk in num else None, "boxes_elsewhere": elsewhere,
                "units": sum(e["units"] for e in elsewhere)}],
              {"floor": fid, "bbox": [round(v, 3) for v in fl.bbox], "regions": sorted(conf, key=lambda r: int(r[1:])), "marks": marks,
               "pieces": picces},
              [{"value": "edit_stage", "text": "leave the valve boxes off the riser's piece to the edit stage"}], None,
              {"answer": "not connected", "note": "the boxes off the riser's piece stay unconnected and listed"},
              {"floor": fl.name, "recovery": "corridor network split"}, 990)
    c["pick"] = {"kind": "point", "writes": "corridor_links", "transform": f"questions/{c['id']}.json", "tolerance_m": 0.0,
                 "shows": "the confirmed corridor pieces P1.. (filled), the riser and the boxes; click the corridor that joins them"}
    c["recovery"] = {"cause": "corridor network split", "units": c["subjects"][0]["units"]}
    return c


def unreachable(state, fid, g, masks, units, p):
    """The ids of ``units`` that cannot reach point ``p`` inside the corridors and their own room (corridor-only rule)."""
    from scipy import ndimage
    if p is None:
        return [u["id"] for u in units]
    corr = g.pooled_all(masks["corridor"])
    pc = g.rc(*p)
    out = []
    for u in sorted(units, key=lambda u: u["id"]):
        k = int(u["region"][1:])
        rm = masks["rooms"].get(k)
        ok = g.passable(allow_regions=(k,)) & (corr | (g.pooled_all(rm) if rm is not None else False))
        lab, _ = ndimage.label(ok)
        uc = g.nearest_free(*(u.get("approach") or u["xy"]), ok, max_m=1.5)
        if uc is None or not (0 <= pc[0] < ok.shape[0] and 0 <= pc[1] < ok.shape[1]) or lab[uc] == 0 or lab[uc] != lab[pc]:
            out.append(u["id"])
    return out


def branch_card(state, R, fid, fl, rid, ufails, conf):
    """A room whose units' branches found no route though it has a corridor door: the unit, its room, its valve box and
    the direct line between them (blocked); options: a door at one of Python's openings of the room (d<n>), a door in the
    wall toward a confirmed corridor (s<n>), a click, or "connect at the edit stage" (``legend.room_doors``)."""
    from .proposals import _card, _region_sig
    f = state["f"]
    sp = state["spaces"][fid]
    reg = sp.regions[rid]
    a = R["analysis"][fid]["access"][rid]
    ops = R["analysis"][fid]["openings"]
    box = {i: b for b in R["valve_boxes"] if b["accepted"] for i in b["units"]}
    u0, x0 = ufails[0]
    b0 = box.get(u0["id"])
    opts, marks, lines = [], [[u0["xy"][0], u0["xy"][1], "U"]], []
    for u, _ in ufails:
        b = box.get(u["id"])
        if b:
            lines.append([u["xy"][0], u["xy"][1], b["xy"][0], b["xy"][1]])
    if b0:
        marks.append([b0["xy"][0], b0["xy"][1], b0["id"]])
    for o in sorted((o for o in ops if rid in (o["a"], o["b"])), key=lambda o: o["id"]):
        nb = o["b"] if o["a"] == rid else o["a"]
        if nb not in sp.regions or not (on_boundary(sp, o["xy"], rid, f) and on_boundary(sp, o["xy"], nb, f)):
            continue                                        # offered only where it really lies on both regions' edges
        mk = f"d{sum(1 for x in opts if x['value'][0] == 'd') + 1}"
        opts.append({"value": pt_value("d", o["xy"], f), "mark": mk, "region": nb,
                     "text": f"a door is here (an opening {o['width_m']:.1f} m wide toward {region_name(sp, nb)})", "xy_m": _m(o["xy"], f)})
        marks.append([o["xy"][0], o["xy"][1], mk])
    for i, (p, cr, length) in enumerate(sides(state, fid, rid, conf)):
        mk = f"s{i + 1}"
        opts.append({"value": pt_value("s", p, f), "mark": mk, "region": cr,
                     "text": f"a door in the wall toward the corridor {region_name(sp, cr)} here (the wall side is {length:.1f} m long)", "xy_m": _m(p, f)})
        marks.append([p[0], p[1], mk])
    opts.append({"value": "edit_stage", "text": "I connect it at the edit stage"})
    label = " ".join(t for _, t in reg.labels)
    xs = [m[0] for m in marks] + list(reg.bbox[0::2]); ys = [m[1] for m in marks] + list(reg.bbox[1::2])
    pad = SETTINGS["room_card_pad_m"] / f
    c = _card("branch_blocked", fid,
              [{"key": room_key(fl.name, reg, f), "region": rid, "label": label, "room": label or rid, "state": a["state"], "units": len(ufails),
                "unit": u0["id"], "block": u0.get("block"), "box": b0["id"] if b0 else None, "box_block": b0["block"] if b0 else None,
                "reason": x0.get("reason"), "router": x0.get("what"), "signature": _region_sig(reg, fl.name, f)}],
              {"floor": fid, "bbox": [round(min(xs) - pad, 3), round(min(ys) - pad, 3), round(max(xs) + pad, 3), round(max(ys) + pad, 3)],
               "regions": [rid] + sorted(conf, key=lambda r: int(r[1:])), "marks": marks, "outline": [round(v, 3) for v in reg.bbox], "lines": lines},
              opts, None, {"answer": "not connected", "note": "the unit stays unconnected and listed; the engineer connects it at the edit stage"},
              {"floor": fl.name, "room": label, "recovery": "branch blocked"}, 650 + len(ufails))
    c["pick"] = {"kind": "point", "writes": "room_doors", "transform": f"questions/{c['id']}.json", "tolerance_m": SETTINGS["side_wall_max_m"],
                 "shows": "the room, the unit (U), its valve box and the direct line between them; click on the wall where the door is"}
    c["recovery"] = {"cause": "branch: " + str(x0.get("reason")), "units": len(ufails)}
    return c


def _card_any(make, kind, floor, subjects, picture, answers, suggestion, default, evidence, impact):
    """``proposals._card`` for the recovery kinds (their titles and writes are added to the catalogue there)."""
    return make(kind, floor, subjects, picture, answers, suggestion, default, evidence, impact)


def _grow(b, d):
    return (b[0] - d, b[1] - d, b[2] + d, b[3] + d)


def _touches(sp, a, b, f):
    from scipy import ndimage
    ma = sp.labels == int(a[1:])
    grow = max(1, int(round(SETTINGS["side_wall_max_m"] / (sp.cell * f))))
    return bool((ndimage.binary_dilation(ma, iterations=grow) & (sp.labels == int(b[1:]))).any())


def sides(state, fid, rid, confirmed):
    """Where a door could be in the wall between room ``rid`` and a confirmed corridor: [(point, corridor id, length m)].
    A side is a run of the room's own cells whose straight neighbour across at most ``side_wall_max_m`` of wall is a cell
    of a confirmed corridor (4 directions); the point is the middle cell of the longest run per corridor and direction."""
    sp = state["spaces"][fid]
    f = state["f"]
    k = int(rid[1:])
    conf = {int(c[1:]): c for c in confirmed}
    n = max(1, int(round(SETTINGS["side_wall_max_m"] / (sp.cell * f))))
    room = sp.labels == k
    found = {}
    for dr, dc in ((1, 0), (-1, 0), (0, 1), (0, -1)):
        rr, cc = np.nonzero(room)
        hit = np.zeros(len(rr), np.int64)
        alive = np.ones(len(rr), bool)
        for step in range(1, n + 2):
            r2, c2 = rr + dr * step, cc + dc * step
            inside = (r2 >= 0) & (r2 < sp.shape[0]) & (c2 >= 0) & (c2 < sp.shape[1])
            lab = np.where(inside, sp.labels[np.clip(r2, 0, sp.shape[0] - 1), np.clip(c2, 0, sp.shape[1] - 1)], 0)
            wall = np.where(inside, sp.barrier[np.clip(r2, 0, sp.shape[0] - 1), np.clip(c2, 0, sp.shape[1] - 1)], False)
            new = alive & np.isin(lab, list(conf))
            hit[new] = lab[new]
            alive &= ~new & (wall | (lab == 0))             # only across wall or unread cells
        for cid in sorted({int(h) for h in hit if h}):
            sel = hit == cid
            pts = sorted(zip(rr[sel], cc[sel]))
            # runs along the side: consecutive cells in the side's direction of travel
            along = (lambda p: (p[0], p[1])) if dr else (lambda p: (p[1], p[0]))
            pts = sorted(pts, key=along)
            runs, cur = [], [pts[0]]
            for p in pts[1:]:
                q = cur[-1]
                if (dr and p[0] == q[0] and p[1] == q[1] + 1) or (dc and p[1] == q[1] and p[0] == q[0] + 1):
                    cur.append(p)
                else:
                    runs.append(cur); cur = [p]
            runs.append(cur)
            best = max(runs, key=lambda r: (len(r), -r[0][0], -r[0][1]))
            length = len(best) * sp.cell * f
            if length < SETTINGS["side_min_m"]:
                continue
            mid = best[len(best) // 2]
            # the door point: on the wall, half way between the room cell and the corridor
            steps = 1
            while steps <= n + 1:
                r2, c2 = mid[0] + dr * steps, mid[1] + dc * steps
                if 0 <= r2 < sp.shape[0] and 0 <= c2 < sp.shape[1] and sp.labels[r2, c2] == cid:
                    break
                steps += 1
            xy = sp.xy_of(mid[0] + dr * steps / 2, mid[1] + dc * steps / 2)
            key = (cid, dr, dc)
            if key not in found or length > found[key][2]:
                found[key] = (xy, conf[cid], length)
    return [found[k_] for k_ in sorted(found, key=lambda t: (-found[t][2], t))]


def open_door(state, fid, xy, rid=None):
    """An engineer-declared door at ``xy`` (drawing units): the wall cells (never structure) within half a door width of
    the point become free, and with ``rid`` the door's unlabelled cells become the room's, so the reading finds the
    opening there and the room touches the corridor through it. Returns the number of cells opened."""
    sp = state["spaces"][fid]
    f = state["f"]
    r0, c0 = sp.cell_of(*xy)
    h = int(math.ceil(SETTINGS["door_width_m"] / 2 / (sp.cell * f)))
    t = int(math.ceil(SETTINGS["side_wall_max_m"] / (sp.cell * f)))
    r_a, r_b = max(0, r0 - max(h, t)), min(sp.shape[0], r0 + max(h, t) + 1)
    c_a, c_b = max(0, c0 - max(h, t)), min(sp.shape[1], c0 + max(h, t) + 1)
    rr, cc = np.mgrid[r_a:r_b, c_a:c_b]
    disk = np.hypot(rr - r0, cc - c0) <= max(h, t)
    sub = sp.barrier[r_a:r_b, c_a:c_b]
    op = disk & sub & ~sp.structure[r_a:r_b, c_a:c_b]
    sub[op] = False
    if rid is not None:                                  # the door's cells that belong to no region become the room's,
        lab = sp.labels[r_a:r_b, c_a:c_b]                 # so the room touches the corridor there
        lab[disk & (lab == 0) & ~sp.barrier[r_a:r_b, c_a:c_b] & ~sp.structure[r_a:r_b, c_a:c_b]] = int(rid[1:])
    return int(op.sum())
