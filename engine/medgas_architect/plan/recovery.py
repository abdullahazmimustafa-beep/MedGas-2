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
}


def _m(xy, f):
    return [round(float(xy[0]) * f, 2), round(float(xy[1]) * f, 2)]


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
    if riser_xy is not None:
        c = g.nearest_free(*riser_xy, ok, max_m=6.0)
        if c is not None:
            keep = lab[c]
    if keep is None:
        sizes = np.bincount(lab.ravel()); sizes[0] = 0
        keep = int(np.argmax(sizes))
    return g, ok, lab == keep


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


def cards(state, R, net, masks, prefs=None):
    """New cards for what the router could not do (see the module text). ``R``: plan/proposals.propose result;
    ``net``: the routed network; ``masks``: from_legend.corridor_masks."""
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
            p, d = nearest_on(g, main, riser["xy"])
            units = sum(1 for u in R["units"] if u["floor"] == fid)
            opts = ([{"value": "c0", "text": "the nearest point of the floor's main corridor network", "xy_m": _m(p, f)}] if p else []) \
                + [{"value": "none", "text": "none of these (click the riser on the picture)"}]
            c = _card("riser", fid, [{"key": fl.name, "candidates": 1 if p else 0,
                                      "rejected": {"point": [round(riser["xy"][0], 3), round(riser["xy"][1], 3)],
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
            opts = ([{"value": "move", "text": f"move it to the nearest point of the corridor network that reaches the riser ({d:.1f} m away)", "xy_m": _m(p, f)}]
                    if p else []) + [{"value": "keep", "text": "keep it where it is; I connect it at the edit stage"}]
            c = _card_any(_card, "valve_box_place", fid,
                          [{"key": b["key"], "block": b["block"], "units": len(b["units"]), "rooms": b["rooms"], "xy_m": _m(b["xy"], f),
                            "reason": cause, "router": x.get("reason")}],
                          {"floor": fid, "bbox": _bbox_of([(b["xy"][0], b["xy"][1], b["xy"][0], b["xy"][1])] + ([(p[0], p[1], p[0], p[1])] if p else []), 6.0 / f),
                           "regions": sorted(conf, key=lambda r: int(r[1:])),
                           "marks": [[b["xy"][0], b["xy"][1], b["id"]]] + ([[p[0], p[1], "move"]] if p else [])},
                          opts, {b["key"]: "move"} if p else None,
                          {"answer": "not routed", "note": "its rooms stay unconnected and listed"},
                          {"floor": fl.name, "box": b["block"], "recovery": cause}, 700 + len(b["units"]))
            c["pick"] = {"kind": "point", "writes": "valve_box_places", "transform": f"questions/{c['id']}.json",
                         "tolerance_m": SETTINGS["point_snap_m"], "shows": "confirmed corridors (filled)"}
            c["recovery"] = {"cause": x.get("reason"), "units": len(b["units"])}
            out.append(c)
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
                if not nb_acc.get("corridor_doors"):
                    continue                                # a door into a room that has no corridor door itself
                nl = " ".join(t for _, t in sp.regions[nb].labels) or nb
                opts.append({"value": f"o{oid}", "text": f"through the door to {nl} ({o['width_m']:.1f} m wide), then by its corridor door",
                             "xy_m": _m(o["xy"], f)})
                marks.append([o["xy"][0], o["xy"][1], f"o{oid}"])
            for i, (p, cr, length) in enumerate(sides(state, fid, rid, conf)):
                cl = " ".join(t for _, t in sp.regions[cr].labels) or cr
                opts.append({"value": f"s{i}", "text": f"a door in the wall toward the corridor {cl} here (the wall side is {length:.1f} m long)",
                             "xy_m": _m(p, f)})
                marks.append([p[0], p[1], f"s{i}"])
            opts.append({"value": "edit_stage", "text": "I decide the way in at the edit stage"})
            label = " ".join(t for _, t in reg.labels)
            nbs = sorted(set(a.get("opens_to") or []) | {c_ for c_ in conf if _touches(sp, rid, c_, f)}, key=lambda r: int(r[1:]))
            c = _card_any(_card, "room_door", fid,
                          [{"key": key, "region": rid, "label": label, "state": a["state"], "units": len(rooms[rid]),
                            "opens_to": [{"region": r, "label": " ".join(t for _, t in sp.regions[r].labels)} for r in a.get("opens_to") or []],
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
    return out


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
