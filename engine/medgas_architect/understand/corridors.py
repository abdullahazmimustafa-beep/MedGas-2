"""Doors and corridors (engine 5.0, design item 3, reading side).

    swings = door_swings(drawing, f)                 # door leaves drawn with their swing arc
    A = analyse(state, confirmed=None)               # per floor: openings, corridor proposals, access of every room

Doors. Three kinds of evidence, each kept with the opening:
  swing   a quarter arc of door size with its leaf: the door line (hinge to the closed position) is known exactly; it
          closes the opening for the room reading whatever its width, and the leaf and arc stop counting as walls
  symbol  a door-named block near the opening
  gap     an opening in a wall, 0.6 m to the widest door closure, where two rooms meet
An opening is where the cells of two regions touch without a wall cell between them (after the labels are grown
through free cells across the wall's thickness). Wider contacts are "wide openings" (open plan), narrower ones leaks.

Corridors are proposals, never decisions: a region named with a corridor word (several languages), or long and narrow
with doors of other rooms opening onto it, or with many doors and no room name. Other circulation-like regions are
listed as "possible" (suggested: not a corridor). The engineer confirms per floor; ``analyse(confirmed=...)`` then
gives every room its corridor doors: "corridor door", "no corridor door" (it opens onto other rooms only: named),
"no door found", "open to corridor" (an open bay: a wide opening, no door), or "in corridor" (the region is itself a
confirmed corridor).
Without ``confirmed`` the proposals themselves are used and the result says so (``confirmed: None``).

Settings and their bases: config/corridors.json (all provisional). Deterministic: sorted, no dependence on entity order.
"""
from __future__ import annotations

import json
import math
import re
import unicodedata
from functools import lru_cache
from pathlib import Path

import numpy as np


@lru_cache(maxsize=None)
def config():
    return json.loads((Path(__file__).resolve().parent.parent / "config" / "corridors.json").read_text(encoding="utf-8"))


def _plain(s):
    return "".join(ch for ch in unicodedata.normalize("NFKD", str(s or "")) if not unicodedata.combining(ch))


@lru_cache(maxsize=None)
def _rx(key):
    return re.compile("|".join(f"(?:{_plain(w)})" for w in config()[key]), re.I)


# ---- door swings -----------------------------------------------------------------------------------------------------

def door_swings(d, f):
    """[{"hinge", "ends": [e0, e1], "leaf": [bool, bool], "r", "owner"}] in drawing units, sorted. ``leaf[i]`` says a
    line is drawn from the hinge to end i (the leaf in its open position, or drawn closed)."""
    cfg = config()["door_swing"]
    r0, r1 = cfg["radius_m"]; s0, s1 = cfg["sweep_deg"]
    arcs = [a for a in (getattr(d, "arcs", None) or []) if r0 <= a[2] * f <= r1 and s0 <= a[7] <= s1]
    if not arcs:
        return []
    q = cfg["leaf_tolerance_m"] / f
    lo, hi = 0.8 * r0 / f, 1.1 * r1 / f
    ends = {}
    for s in d.segments:
        L = math.hypot(s[2] - s[0], s[3] - s[1])
        if lo <= L <= hi:
            ends.setdefault((round(s[0] / q), round(s[1] / q)), []).append((s[2], s[3]))
            ends.setdefault((round(s[2] / q), round(s[3] / q)), []).append((s[0], s[1]))

    def leaf(c, e):
        k = (round(c[0] / q), round(c[1] / q))
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for o in ends.get((k[0] + dx, k[1] + dy), ()):
                    if math.dist(o, e) <= 1.5 * q:
                        return True
        return False
    out = []
    for a in arcs:
        c, e0, e1 = (a[0], a[1]), (a[3], a[4]), (a[5], a[6])
        out.append({"hinge": c, "ends": [e0, e1], "leaf": [leaf(c, e0), leaf(c, e1)], "r": a[2], "owner": a[9]})
    out.sort(key=lambda s: (round(s["hinge"][0], 6), round(s["hinge"][1], 6), round(s["ends"][0][0], 6), round(s["ends"][0][1], 6)))
    return out


def resolve_swing(sw, is_wall, f):
    """The closed end of a swing (index 0 or 1) or None: the end no leaf is drawn to; with two or no leaves, the end
    whose line runs on into wall at both sides (``is_wall(x, y)`` reads the raster)."""
    if sw["leaf"][0] != sw["leaf"][1]:
        return 1 if sw["leaf"][0] else 0
    c, r = sw["hinge"], sw["r"]
    ok = []
    for i, e in enumerate(sw["ends"]):
        ux, uy = (e[0] - c[0]) / r, (e[1] - c[1]) / r
        step = 0.15 / f
        ok.append(is_wall(e[0] + ux * step, e[1] + uy * step) and is_wall(c[0] - ux * step, c[1] - uy * step))
    return ok.index(True) if ok.count(True) == 1 else None


def door_masks(swings, floor_bbox, origin, cell, shape, barrier, structure, f):
    """(ink, lines, doors): raster cells of leaves and arcs (no longer walls), of the closed door lines, and the door
    lines [{"a", "b", "xy"}] of the swings inside the floor that could be resolved."""
    ny, nx = shape
    ink = np.zeros(shape, bool); lines = np.zeros(shape, bool)
    doors = []

    def cells(x0, y0, x1, y1):
        n = max(2, int(math.hypot(x1 - x0, y1 - y0) / cell * 2) + 1)
        tx = np.linspace(x0, x1, n); ty = np.linspace(y0, y1, n)
        r = ((ty - origin[1]) / cell).astype(int); c = ((tx - origin[0]) / cell).astype(int)
        ok = (r >= 0) & (r < ny) & (c >= 0) & (c < nx)
        return r[ok], c[ok]

    def is_wall(x, y):
        r, c = int((y - origin[1]) / cell), int((x - origin[0]) / cell)
        return bool(barrier[max(0, r - 1):r + 2, max(0, c - 1):c + 2].any()) if 0 <= r < ny and 0 <= c < nx else False
    bb = floor_bbox
    for sw in swings:
        c = sw["hinge"]
        if not (bb[0] <= c[0] <= bb[2] and bb[1] <= c[1] <= bb[3]):
            continue
        i = resolve_swing(sw, is_wall, f)
        if i is None:
            continue
        closed, opened = sw["ends"][i], sw["ends"][1 - i]
        # the same vertices the extraction drew (15 degree steps from the arc's first end), so the same cells
        e0 = sw["ends"][0]
        b0 = math.atan2(e0[1] - c[1], e0[0] - c[0])
        e1 = sw["ends"][1]
        db = (math.atan2(e1[1] - c[1], e1[0] - c[0]) - b0)
        db = (db + math.pi) % (2 * math.pi) - math.pi
        n = max(2, int(abs(math.degrees(db)) / 15 + 1e-9) + 1)
        prev = e0
        for k in range(1, n):
            p = (c[0] + sw["r"] * math.cos(b0 + db * k / (n - 1)), c[1] + sw["r"] * math.sin(b0 + db * k / (n - 1))) if k < n - 1 else e1
            rr, cc = cells(*prev, *p); ink[rr, cc] = True
            prev = p
        rr, cc = cells(*c, *opened); ink[rr, cc] = True
        rr, cc = cells(*c, *closed); lines[rr, cc] = True
        doors.append({"a": c, "b": closed, "xy": ((c[0] + closed[0]) / 2, (c[1] + closed[1]) / 2)})
    ink &= ~structure
    return ink, lines, doors


# ---- openings --------------------------------------------------------------------------------------------------------

def _grow(labels, free, steps):
    """Labels grown through free unlabelled cells, ``steps`` cells, smallest label first (deterministic)."""
    lab = labels.astype(np.int64).copy()
    big = np.iinfo(np.int64).max
    for _ in range(steps):
        todo = free & (lab == 0)
        if not todo.any():
            break
        src = np.where(lab > 0, lab, big)
        best = np.full(lab.shape, big)
        best[1:, :] = np.minimum(best[1:, :], src[:-1, :]); best[:-1, :] = np.minimum(best[:-1, :], src[1:, :])
        best[:, 1:] = np.minimum(best[:, 1:], src[:, :-1]); best[:, :-1] = np.minimum(best[:, :-1], src[:, 1:])
        take = todo & (best < big)
        if not take.any():
            break
        lab[take] = best[take]
    return lab


def find_openings(d, sp, f):
    """Openings between regions of one floor, sorted and numbered: [{"id", "a", "b", "xy", "width_m", "kind": "door" |
    "wide opening", "evidence": "swing" | "symbol" | "gap", "bbox"}]."""
    from scipy import ndimage
    from .rooms import symbol_role
    cfg = config()["opening"]
    cell_m = sp.cell * f
    walls = sp.barrier
    lab = _grow(sp.labels, ~walls, max(1, int(round(cfg["grow_m"] / cell_m))))
    ny, nx = lab.shape
    contact = np.zeros(lab.shape, bool)
    h = (lab[:, :-1] != lab[:, 1:]) & (lab[:, :-1] > 0) & (lab[:, 1:] > 0)
    v = (lab[:-1, :] != lab[1:, :]) & (lab[:-1, :] > 0) & (lab[1:, :] > 0)
    contact[:, :-1] |= h; contact[:, 1:] |= h; contact[:-1, :] |= v; contact[1:, :] |= v
    comp, n = ndimage.label(contact, structure=np.ones((3, 3), int))
    doors = getattr(sp, "door_lines", None) or []
    blocks = [b.centre for b in d.blocks if symbol_role(b.family) == "door" or symbol_role(b.layer) == "door"]
    out = []
    for i, sl in enumerate(ndimage.find_objects(comp), 1):
        if sl is None:
            continue
        m = comp[sl] == i
        ids = np.unique(lab[sl][m])
        ids = [int(x) for x in ids if x > 0]
        if len(ids) < 2:
            continue
        rr, cc = np.nonzero(m)
        for ai in range(len(ids)):
            for bi in range(ai + 1, len(ids)):
                a, b = ids[ai], ids[bi]
                sel = np.isin(lab[sl][rr, cc], (a, b))
                if len(ids) > 2:                                # keep the cells where exactly these two meet
                    sub = lab[sl]
                    pm = np.zeros(m.shape, bool)
                    hh = ((sub[:, :-1] == a) & (sub[:, 1:] == b)) | ((sub[:, :-1] == b) & (sub[:, 1:] == a))
                    vv = ((sub[:-1, :] == a) & (sub[1:, :] == b)) | ((sub[:-1, :] == b) & (sub[1:, :] == a))
                    pm[:, :-1] |= hh; pm[:, 1:] |= hh; pm[:-1, :] |= vv; pm[1:, :] |= vv
                    sel = pm[rr, cc]
                if not sel.any():
                    continue
                r_, c_ = rr[sel] + sl[0].start, cc[sel] + sl[1].start
                hgt, wid = (r_.max() - r_.min() + 1), (c_.max() - c_.min() + 1)
                width = (max(hgt, wid) if min(hgt, wid) <= 3 else math.hypot(hgt, wid)) * cell_m
                if width < cfg["min_m"]:
                    continue
                xy = (sp.origin[0] + (c_.mean() + 0.5) * sp.cell, sp.origin[1] + (r_.mean() + 0.5) * sp.cell)
                near = cfg["symbol_near_m"] / f
                if any(math.dist(xy, dl["xy"]) <= 0.6 / f for dl in doors):
                    ev = "swing"
                elif any(math.dist(xy, p) <= near for p in blocks):
                    ev = "symbol"
                else:
                    ev = "gap"
                bbox = (sp.origin[0] + c_.min() * sp.cell, sp.origin[1] + r_.min() * sp.cell,
                        sp.origin[0] + (c_.max() + 1) * sp.cell, sp.origin[1] + (r_.max() + 1) * sp.cell)
                out.append({"a": f"R{a}", "b": f"R{b}", "xy": (round(float(xy[0]), 4), round(float(xy[1]), 4)),
                            "width_m": round(float(width), 2), "kind": "door" if round(float(width), 2) < cfg["max_door_m"] else "wide opening",
                            "evidence": ev, "bbox": tuple(round(float(x), 4) for x in bbox), "horizontal": bool(wid >= hgt)})
    out.sort(key=lambda o: (o["xy"][0], o["xy"][1], o["a"], o["b"]))
    for i, o in enumerate(out):
        o["id"] = i
    return out


# ---- corridor proposals ----------------------------------------------------------------------------------------------

ROOM_KINDS_OUT = ("outside", "exterior", "shaft")


def propose_corridors(sp, openings, f):
    """[{"region", "proposal": "corridor" | "possible", "evidence": [..], "area_m2", "doors", "holds_rooms": [..],
    "label"}] sorted by region number. Regions that are neither are not listed."""
    from .rooms import CIRC_BY_SHAPE, oriented_extents
    from ..legend.library import kind_of_text
    cfg = config(); shp = cfg["corridor_shape"]
    yes, maybe = _rx("corridor_words"), _rx("possible_corridor_words")
    neigh = {}
    for o in openings:
        neigh.setdefault(o["a"], set()).add(o["b"]); neigh.setdefault(o["b"], set()).add(o["a"])
    out, cand = [], {}
    for rid in sorted(sp.regions, key=lambda r: int(r[1:])):
        r = sp.regions[rid]
        if r.kind in ROOM_KINDS_OUT or r.area_m2 < cfg["min_region_m2"]:
            continue
        texts = [_plain(t) for _, t in r.labels]
        joined = " | ".join(texts)
        doors = len({n for n in neigh.get(rid, ()) if sp.regions.get(n) is not None and sp.regions[n].kind not in ROOM_KINDS_OUT})
        by_text = bool(texts and yes.search(joined))
        rooms_named = [t for t in texts if kind_of_text(t) is not None and not yes.search(t)]
        m = sp.labels == int(rid[1:])
        rr, cc = np.nonzero(m)
        span, short = (v * sp.cell * f for v in oriented_extents(rr, cc)[:2]) if len(rr) else (0.0, 0.0)
        width = r.corridor_width_m if r.corridor_width_m else (r.area_m2 / span if span else 0.0)
        elong = span >= shp["min_span_m"] and 0 < width <= shp["max_width_m"]
        named = [t for t in texts if not yes.search(t) and not maybe.search(t) and not re.fullmatch(r"[\d\s.,m²]*", t)]
        ev = []
        if by_text:
            ev.append("text: " + ", ".join(repr(t) for t in texts if yes.search(t)))
        if elong:
            ev.append(f"shape: {span:.0f} m long, about {width:.1f} m wide")
        if doors:
            ev.append(f"doors: {doors} other room(s) open onto it")
        if by_text or (elong and doors >= shp["min_doors"] and not named) or (doors >= shp["doors_alone"] and not named):
            prop = "corridor"
        elif (texts and maybe.search(joined)) or r.kind == "circulation" or (not named and doors >= shp["min_doors"]):
            prop = "possible"
            if texts and maybe.search(joined):
                ev.append("text: a lobby, hall or waiting word (not a corridor word)")
        else:
            prop = None
        cand[rid] = (r, named)
        if prop is None:
            continue
        out.append({"region": rid, "proposal": prop, "evidence": ev, "area_m2": r.area_m2, "doors": doors,
                    "holds_rooms": sorted(rooms_named), "label": " ".join(sorted(t for _, t in r.labels)),
                    "centroid": (round(float(r.centroid[0]), 4), round(float(r.centroid[1]), 4))})
    # a corridor continues through openings without a door: an unnamed region joined to a proposed corridor by a plain
    # opening at least join_min_m wide is the same corridor; a named room joined so is an open bay (possible)
    by = {p["region"]: p for p in out}
    join = shp["join_min_m"]
    changed = True
    while changed:
        changed = False
        for o in openings:
            if o["evidence"] != "gap" or o["width_m"] < join:
                continue
            for x, y in ((o["a"], o["b"]), (o["b"], o["a"])):
                if by.get(x, {}).get("proposal") != "corridor" or y not in cand:
                    continue
                r, named = cand[y]
                want = "possible" if named else "corridor"
                cur = by.get(y)
                if cur is not None and (cur["proposal"] == "corridor" or cur["proposal"] == want):
                    continue
                ev = (f"open to corridor {x} through an opening {o['width_m']:.1f} m wide without a door"
                      + (": an open bay; pipes pass only if it is confirmed" if named else ": the corridor continues"))
                if cur is None:
                    cur = by[y] = {"region": y, "proposal": want, "evidence": [ev], "area_m2": r.area_m2, "doors": 0, "holds_rooms": [],
                                   "label": " ".join(sorted(t for _, t in r.labels)),
                                   "centroid": (round(float(r.centroid[0]), 4), round(float(r.centroid[1]), 4))}
                else:
                    cur["proposal"] = want; cur["evidence"].append(ev)
                changed = True
    return sorted(by.values(), key=lambda p: int(p["region"][1:]))


def room_access(sp, openings, corridors):
    """{region id: {"state", "corridor_doors": [opening ids], "other_doors": [...], "opens_to": [region ids]}}."""
    corridors = set(corridors)
    acc = {}
    for rid in sorted(sp.regions, key=lambda r: int(r[1:])):
        r = sp.regions[rid]
        if r.kind in ROOM_KINDS_OUT:
            continue
        mine = [o for o in openings if rid in (o["a"], o["b"])]
        other = lambda o: o["b"] if o["a"] == rid else o["a"]
        cd = [o["id"] for o in mine if other(o) in corridors]
        od = [o["id"] for o in mine if other(o) not in corridors]
        opens = sorted({other(o) for o in mine if other(o) not in corridors and other(o) in sp.regions
                        and sp.regions[other(o)].kind not in ROOM_KINDS_OUT}, key=lambda x: int(x[1:]))
        if rid in corridors:
            state = "in corridor"
        elif cd:
            wide = all(o["kind"] == "wide opening" for o in mine if o["id"] in cd)
            state = "open to corridor" if wide else "corridor door"
        elif od:
            state = "no corridor door"
        else:
            state = "no door found"
        acc[rid] = {"state": state, "corridor_doors": cd, "other_doors": od, "opens_to": opens}
    return acc


_FLOOR_MEMO = {}


def _read_floor(d, sp, f):
    """(openings, corridor proposals) of one floor. Neither depends on the engineer's answers, and one run asks for them
    many times (every proposal round of ``plan/proposals.propose``), so 5.3 keeps them per floor reading for the life of
    the process. The key is the reading itself (a digest of the pickled floor), so a floor changed in place is read
    again; each caller gets its own copy."""
    import copy
    import hashlib
    import pickle
    try:
        key = (id(d), id(sp), repr(f), hashlib.sha1(pickle.dumps(sp, protocol=pickle.HIGHEST_PROTOCOL)).hexdigest())
    except Exception:                                  # a reading that cannot be digested is simply read again
        key = None
    hit = _FLOOR_MEMO.get(key) if key else None
    if hit is None:
        ops = find_openings(d, sp, f)
        hit = (d, sp, ops, propose_corridors(sp, ops, f))      # d and sp are held so their ids stay theirs
        if key:
            _FLOOR_MEMO[key] = hit
    return copy.deepcopy(hit[2]), copy.deepcopy(hit[3])


def analyse(state, confirmed=None):
    """Per plan floor: {"openings", "corridors" (proposals), "confirmed": [region ids] or None, "access"}.
    ``confirmed``: {floor id: [region ids]} from the engineer's answers; a floor without an entry is not confirmed."""
    out = {}
    d, f = state["drawing"], state["f"]
    for fl in state["floors"]:
        sp = state["spaces"].get(fl.id)
        if sp is None:
            continue
        ops, props = _read_floor(d, sp, f)
        conf = None
        if confirmed is not None and fl.id in confirmed:
            conf = sorted((r for r in confirmed[fl.id] if r in sp.regions), key=lambda x: int(x[1:]))
        use = conf if conf is not None else [p["region"] for p in props if p["proposal"] == "corridor"]
        out[fl.id] = {"openings": ops, "corridors": props, "confirmed": conf, "access": room_access(sp, ops, use)}
    return out


def corridor_mask(sp, region_ids):
    ids = [int(r[1:]) for r in region_ids]
    return np.isin(sp.labels, ids) & ~sp.barrier if ids else np.zeros(sp.labels.shape, bool)


def mask_polygon(sp, mask):
    """The cells of a mask as one shapely geometry in drawing units (row runs merged)."""
    from shapely.geometry import box
    from shapely.ops import unary_union
    boxes = []
    for r in np.flatnonzero(mask.any(axis=1)):
        row = mask[r]
        d_ = np.diff(np.concatenate([[0], row.view(np.int8), [0]]))
        for c0, c1 in zip(np.flatnonzero(d_ == 1), np.flatnonzero(d_ == -1)):
            boxes.append(box(sp.origin[0] + c0 * sp.cell, sp.origin[1] + r * sp.cell, sp.origin[0] + c1 * sp.cell, sp.origin[1] + (r + 1) * sp.cell))
    return unary_union(boxes) if boxes else None
