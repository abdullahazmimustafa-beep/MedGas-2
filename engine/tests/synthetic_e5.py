"""Synthetic hospital floors for engine 5.0 (corridors, doors, legend blocks), with the truth they were built from.

    truth = make_e5(path, floors, unit="m", door_style="arc")

A floor is a double-loaded corridor: rooms 6 m deep below and above a corridor 2.4 m wide, a shaft (a box with both
diagonals) closing the corridor's right end. Each room: {"label", "w" (6.0), "beds" (0), "doors" (1), "behind" (False:
True = no corridor door, a door in the partition to the room on its left instead), "open" (False: True = no corridor
wall at all, an open bay)}; ``"grid_lines": [{"x" | "y": metres, "layer"}]`` draws structural grid axes across
the whole plan (2 m past the outer walls, engine 5.1); a floor with ``"shaft": False`` has a plain wall at the corridor's right end and no shaft. Doors are 1.0 m openings; with ``door_style="arc"`` a leaf and a quarter arc are drawn on
layer A-DOOR (top-level line work, as many architects draw them), with "block" a DOOR block, with "gap" nothing.
The truth lists walls and door openings as segments, rooms with their polygons, doors and bed heads, the corridor and
the shaft, all in drawing units.
"""
from __future__ import annotations

import math

import ezdxf

UNIT = {"m": 1.0, "cm": 100.0, "mm": 1000.0}
DEPTH, CORR, DOOR = 6.0, 2.4, 1.0

WARD_FLOOR = {"title": "FIRST FLOOR PLAN", "corridor_label": "CORRIDOR",
              "bottom": [{"label": "WARD 1", "beds": 2}, {"label": "WARD 2", "beds": 2}, {"label": "STORE"}, {"label": "WARD 3", "beds": 1}],
              "top": [{"label": "ICU", "beds": 2}, {"label": "X-RAY"}, {"label": "RECOVERY", "beds": 2}, {"label": "NURSE STATION"}]}


def make_e5(path, floors=None, unit="m", door_style="arc", save=True):
    floors = floors or [WARD_FLOOR]
    s = UNIT[unit]
    doc = ezdxf.new()
    doc.header["$INSUNITS"] = {"m": 6, "cm": 5, "mm": 4}[unit]
    msp = doc.modelspace()
    bed = doc.blocks.new("PATIENT BED")
    L, Wd = 2.1 * s, 0.95 * s
    for a, b in [((0, -Wd / 2), (L, -Wd / 2)), ((L, -Wd / 2), (L, Wd / 2)), ((L, Wd / 2), (0, Wd / 2)), ((0, Wd / 2), (0, -Wd / 2)),
                 ((0.35 * s, -Wd / 2 + 0.1 * s), (0.35 * s, Wd / 2 - 0.1 * s))]:
        bed.add_line(a, b)
    if door_style == "block":
        db = doc.blocks.new("DOOR 100")
        db.add_line((0, 0), (0, DOOR * s))
        db.add_arc((0, 0), DOOR * s, 0, 90)
    truths = []
    ox = 0.0
    for spec in floors:
        t = _floor(msp, spec, ox, s, door_style)
        truths.append(t)
        ox += t["width_m"] + 30.0
    if save:
        doc.saveas(path)
    return {"floors": truths, "metres_per_unit": 1 / s, "doc": doc}


def _floor(msp, spec, ox, s, door_style):
    P = lambda x, y: ((ox + x) * s, y * s)
    walls, openings, rooms = [], [], []

    def wall(a, b):
        if math.dist(a, b) > 1e-9:
            walls.append((*P(*a), *P(*b)))
            msp.add_line(P(*a), P(*b), dxfattribs={"layer": "A-WALL"})

    def door(hinge, along, into):
        """A 1.0 m opening from ``hinge`` along unit vector ``along``; the leaf swings to the side ``into``."""
        end = (hinge[0] + along[0] * DOOR, hinge[1] + along[1] * DOOR)
        openings.append((*P(*hinge), *P(*end)))
        tip = (hinge[0] + into[0] * DOOR, hinge[1] + into[1] * DOOR)
        if door_style == "arc":
            msp.add_line(P(*hinge), P(*tip), dxfattribs={"layer": "A-DOOR"})
            a0 = math.degrees(math.atan2(along[1], along[0])); a1 = math.degrees(math.atan2(into[1], into[0]))
            if (a1 - a0) % 360 > 180:
                a0, a1 = a1, a0
            msp.add_arc(P(*hinge), DOOR * s, a0, a1, dxfattribs={"layer": "A-DOOR"})
        elif door_style == "block":
            rot = math.degrees(math.atan2(along[1], along[0]))
            cross = along[0] * into[1] - along[1] * into[0]
            msp.add_blockref("DOOR 100", P(*hinge), dxfattribs={"layer": "A-DOOR", "rotation": rot, "yscale": 1 if cross > 0 else -1})
        return ((hinge[0] + end[0]) / 2, (hinge[1] + end[1]) / 2)

    y0c, y1c, H = DEPTH, DEPTH + CORR, 2 * DEPTH + CORR
    W = max(sum(r.get("w", 6.0) for r in spec[side]) for side in ("bottom", "top"))
    for a, b in [((0, 0), (W, 0)), ((0, H), (W, H)), ((0, 0), (0, H)), ((W, 0), (W, y0c)), ((W, y1c), (W, H))]:
        wall(a, b)
    # the shaft closes the corridor's right end: a 2.0 m box with both diagonals ("shaft": False: a plain end wall, no shaft)
    sh = (W, y0c, W + 2.0, y1c)
    if spec.get("shaft", True):
        for a, b in [((sh[0], sh[1]), (sh[2], sh[1])), ((sh[2], sh[1]), (sh[2], sh[3])), ((sh[2], sh[3]), (sh[0], sh[3])), ((sh[0], sh[3]), (sh[0], sh[1]))]:
            wall(a, b)
        msp.add_line(P(sh[0], sh[1]), P(sh[2], sh[3]), dxfattribs={"layer": "A-WALL"})
        msp.add_line(P(sh[0], sh[3]), P(sh[2], sh[1]), dxfattribs={"layer": "A-WALL"})
    else:
        wall((W, y0c), (W, y1c))
        sh = None
    for side in ("bottom", "top"):
        ya, yb = (0.0, y0c) if side == "bottom" else (y1c, H)
        yw = y0c if side == "bottom" else y1c                  # the corridor wall of this side
        into = (0, -1) if side == "bottom" else (0, 1)         # from the corridor into the room
        x = 0.0
        for i, r in enumerate(spec[side]):
            w = r.get("w", 6.0)
            x0, x1 = x, x + w
            doors = []
            n_doors = 0 if (r.get("behind") or r.get("open")) else r.get("doors", 1)
            if r.get("open"):
                pass                                           # no corridor wall: an open bay
            else:
                cuts = [x0 + w * (k + 1) / (n_doors + 1) - DOOR / 2 for k in range(n_doors)]
                cur = x0
                for c in cuts:
                    wall((cur, yw), (c, yw))
                    doors.append(door((c, yw), (1, 0), into))
                    cur = c + DOOR
                wall((cur, yw), (x1, yw))
            if i > 0:                                          # partition to the room on the left
                if r.get("behind"):
                    ym = (ya + yb) / 2
                    wall((x0, ya), (x0, ym - DOOR / 2)); wall((x0, ym + DOOR / 2), (x0, yb))
                    doors.append(door((x0, ym - DOOR / 2), (0, 1), (1, 0)))
                else:
                    wall((x0, ya), (x0, yb))
            heads = []
            for b in range(r.get("beds", 0)):
                bx = x0 + w * (b + 1) / (r.get("beds", 0) + 1)
                head = (bx, 0.0) if side == "bottom" else (bx, H)
                msp.add_blockref("PATIENT BED", P(*head), dxfattribs={"rotation": 90 if side == "bottom" else -90, "layer": "A-FURN"})
                heads.append(P(*head))
            cx, cy = (x0 + x1) / 2, (ya + yb) / 2
            if r.get("label"):
                msp.add_text(r["label"], height=0.25 * s, dxfattribs={"layer": "A-TEXT"}).set_placement(P(cx - 1.0, cy))
            rooms.append({"label": r.get("label"), "side": side, "index": i, "centre": P(cx, cy),
                          "poly": [P(x0, ya), P(x1, ya), P(x1, yb), P(x0, yb)], "doors": [P(*d) for d in doors],
                          "corridor_doors": 0 if r.get("behind") or r.get("open") else n_doors,
                          "behind": bool(r.get("behind")), "open": bool(r.get("open")), "beds": heads})
            x = x1
    for gl in spec.get("grid_lines") or []:                     # structural grid axes drawn across the whole plan (5.1)
        if gl.get("x") is not None:
            msp.add_line(P(gl["x"], -2.0), P(gl["x"], H + 2.0), dxfattribs={"layer": gl.get("layer", "center line")})
        else:
            msp.add_line(P(-2.0, gl["y"]), P(W + 2.0, gl["y"]), dxfattribs={"layer": gl.get("layer", "center line")})
    if spec.get("corridor_label"):
        msp.add_text(spec["corridor_label"], height=0.25 * s, dxfattribs={"layer": "A-TEXT"}).set_placement(P(W / 2 - 1.0, y0c + CORR / 2))
    msp.add_text(spec.get("title", "FIRST FLOOR PLAN"), height=1.0 * s, dxfattribs={"layer": "A-TEXT"}).set_placement(P(W / 2 - 4, -3))
    return {"rooms": rooms, "walls": walls, "openings": openings, "corridor": (*P(0, y0c), *P(W, y1c)),
            "corridor_centre": P(W / 2, y0c + CORR / 2), "shaft": (*P(sh[0], sh[1]), *P(sh[2], sh[3])) if sh else None, "width_m": W + 2.0,
            "title": spec.get("title", "FIRST FLOOR PLAN")}
