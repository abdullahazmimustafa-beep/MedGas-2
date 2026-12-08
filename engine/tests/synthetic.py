"""Synthetic hospital floors with known content, for tests, property-based tests and Experiment B.

``make_floor(path, spec)`` writes a DXF and returns the verified truth: rooms (polygons, labels, department),
columns, prohibited rooms, source point and the patient positions with their head-wall connection points.
Specs vary layout (single corridor, L-wing, T-corridor), units (m/mm), rotation, translation, entity order,
block naming (named bed blocks, anonymous names, nested blocks) and exploded symbols.
"""
from __future__ import annotations

import math
import random

import ezdxf

UNIT = {"m": 1.0, "mm": 1000.0, "cm": 100.0}


def _tf(spec):
    s = UNIT[spec.get("unit", "m")]
    ang = math.radians(spec.get("rotate_deg", 0))
    ox, oy = spec.get("offset", (0.0, 0.0))
    ca, sa = math.cos(ang), math.sin(ang)
    return lambda x, y: ((x * ca - y * sa) * s + ox * s, (x * sa + y * ca) * s + oy * s)


def make_floor(path, spec=None, doc=None):
    spec = dict(spec or {})
    n = spec.get("rooms_per_side", 4)
    room_w, room_d, corr = spec.get("room_w", 6.0), spec.get("room_d", 6.0), spec.get("corridor_w", 2.4)
    beds = spec.get("beds_per_room", 2)
    T = _tf(spec)
    s = UNIT[spec.get("unit", "m")]
    own_doc = doc is None
    doc = doc if doc is not None else ezdxf.new()
    doc.header["$INSUNITS"] = {"m": 6, "mm": 4, "cm": 5}[spec.get("unit", "m")]
    msp = doc.modelspace()
    ents = []
    W = n * room_w
    H = 2 * room_d + corr
    y0c, y1c = room_d, room_d + corr

    def line(a, b, layer="A-WALL"):
        ents.append(("line", T(*a), T(*b), layer))

    # bed block definition: a rectangle with a pillow line, 2.1 x 0.95 m, head at local x=0
    bed_name = spec.get("bed_block", "PATIENT BED")
    if spec.get("bed_style", "named") != "exploded":
        blk = doc.blocks.new(name=bed_name) if bed_name not in doc.blocks else None
        L, Wd = 2.1 * s, 0.95 * s
        for a, b in [((0, -Wd / 2), (L, -Wd / 2)), ((L, -Wd / 2), (L, Wd / 2)), ((L, Wd / 2), (0, Wd / 2)), ((0, Wd / 2), (0, -Wd / 2)),
                     ((0.35 * s, -Wd / 2 + 0.1 * s), (0.35 * s, Wd / 2 - 0.1 * s))] if blk is not None else []:
            blk.add_line(a, b)
        if spec.get("bed_style") == "nested":
            outer = doc.blocks.new(name="ROOM FURNITURE SET")
            outer.add_blockref(bed_name, (0, 0))
    # envelope
    for a, b in [((0, 0), (W, 0)), ((W, 0), (W, H)), ((W, H), (0, H)), ((0, H), (0, 0))]:
        line(a, b)
    # corridor walls with 1.2 m door gaps per room
    for y in (y0c, y1c):
        x = 0.0
        for i in range(n):
            d0 = i * room_w + room_w / 2 - 0.6
            line((x, y), (d0, y)); x = d0 + 1.2
        line((x, y), (W, y))
    for i in range(1, n):
        line((i * room_w, 0), (i * room_w, y0c)); line((i * room_w, y1c), (i * room_w, H))
    truth = {"rooms": [], "positions": [], "columns": [], "prohibited": [], "source": T(0.8, y0c + corr / 2), "corridor": (0, y0c, W, y1c)}
    prohibited_idx = spec.get("prohibited_room", 1)
    k = 0
    depts = spec.get("departments", ["ward", "critical"])
    labels = {"ward": "WARD", "critical": "ICU", "theatre": "OPERATING ROOM"}
    for side in (0, 1):
        for i in range(n):
            x0 = i * room_w
            ya, yb = (0, y0c) if side == 0 else (y1c, H)
            poly = [T(x0, ya), T(x0 + room_w, ya), T(x0 + room_w, yb), T(x0, yb)]
            if side == 0 and i == prohibited_idx:
                label, dept = spec.get("prohibited_label", "WC"), None
                truth["prohibited"].append(poly)
            else:
                dept = depts[side % len(depts)]
                label = f"{labels[dept]} {i + 1}"
            # "room_labels": {"side,i": text or None} replaces a room's name (None: the room is drawn unnamed); the
            # beds stay as planned, so the truth keeps the intended department
            label = spec.get("room_labels", {}).get(f"{side},{i}", label)
            cx, cy = x0 + room_w / 2, (ya + yb) / 2
            if label is not None:
                ents.append(("text", label, T(cx - 1.0, cy + 1.5 if side == 0 else cy - 1.5), 0.25))
            truth["rooms"].append({"label": label, "dept": dept, "poly": poly})
            if dept is None:
                continue
            # beds against the outer wall, head at the outer wall
            for b in range(beds):
                bx = x0 + room_w * (b + 1) / (beds + 1)
                if side == 0:
                    head = (bx, 0.0); rot = 90           # bed extends +y from the outer wall
                else:
                    head = (bx, H); rot = -90
                k += 1
                ents.append(("bed", T(*head), rot + spec.get("rotate_deg", 0)))
                hp = (head[0], head[1] + 0.15) if side == 0 else (head[0], head[1] - 0.15)
                truth["positions"].append({"id": f"P{k}", "room": label, "dept": dept, "head": T(*head), "connection": T(*hp)})
    # columns 0.4 x 0.4 m on the corridor walls at room partitions (structure hatch on S-COLS)
    for i in (range(1, n, 2) if not spec.get("no_columns") else []):
        cxy = (i * room_w, y0c)
        sq = [(cxy[0] - 0.2, cxy[1] - 0.2), (cxy[0] + 0.2, cxy[1] - 0.2), (cxy[0] + 0.2, cxy[1] + 0.2), (cxy[0] - 0.2, cxy[1] + 0.2)]
        ents.append(("col", [T(*p) for p in sq]))
        truth["columns"].append([T(*p) for p in sq])
    ents.append(("text", "CORRIDOR", T(W / 2, y0c + corr / 2), 0.25))
    ents.append(("text", "MEDICAL GAS PLANT", T(0.3, y0c + 0.3), 0.2))
    for txt, x, y in spec.get("extra_texts", []):            # further labels in plan metres, e.g. a riser tag in the corridor
        ents.append(("text", txt, T(x, y), 0.2))
    if spec.get("shuffle"):
        random.Random(spec["shuffle"]).shuffle(ents)
    for e in ents:
        if e[0] == "line":
            msp.add_line(e[1], e[2], dxfattribs={"layer": e[3]})
        elif e[0] == "text" and spec.get("label_style") == "tag":
            # room names carried only as attributes of a text-only tag block (no geometry), with codes and areas
            if spec.get("tag_block", "RTAG") not in doc.blocks:
                tb = doc.blocks.new(name=spec.get("tag_block", "RTAG"))
                for i, tag in enumerate(("CODE", "NAME", "AREA", "FIN")):
                    tb.add_attdef(tag, (0, -i * 0.3 * s), dxfattribs={"height": (0.25 if tag == "NAME" else 0.18) * s})
            ref = msp.add_blockref(spec.get("tag_block", "RTAG"), e[2], dxfattribs={"layer": "A-ROOMTAG"})
            ref.add_auto_attribs({"CODE": f"MH1-L01-RM-{len(e[1]) * 7 % 97:03d}", "NAME": e[1], "AREA": "36.00m²", "FIN": "F1.1"})
        elif e[0] == "text":
            msp.add_text(e[1], height=e[3] * s, dxfattribs={"layer": "A-TEXT"}).set_placement(e[2])
        elif e[0] == "bed":
            style = spec.get("bed_style", "named")
            if style == "exploded":
                (hx, hy), a = e[1], math.radians(e[2])
                L, Wd = 2.1 * s, 0.95 * s
                loc = [(0, -Wd / 2), (L, -Wd / 2), (L, Wd / 2), (0, Wd / 2)]
                pts = [(hx + px * math.cos(a) - py * math.sin(a), hy + px * math.sin(a) + py * math.cos(a)) for px, py in loc]
                for p, q in zip(pts, pts[1:] + pts[:1]):
                    msp.add_line(p, q, dxfattribs={"layer": "A-FURN"})
            elif style == "nested":
                msp.add_blockref("ROOM FURNITURE SET", e[1], dxfattribs={"rotation": e[2], "layer": "A-FURN"})
            else:
                msp.add_blockref(bed_name, e[1], dxfattribs={"rotation": e[2], "layer": "A-FURN"})
        elif e[0] == "col":
            h = msp.add_hatch(dxfattribs={"layer": "S-COLS"})
            h.paths.add_polyline_path(e[1], is_closed=True)
            for a, b in zip(e[1], e[1][1:] + e[1][:1]):
                msp.add_line(a, b, dxfattribs={"layer": "S-COLS"})
    if spec.get("sheet_frame"):
        # a drawing sheet: double frame 15 m around the building, a legend box with a lift label inside the frame
        for m_ in (15.0, 15.6):
            for a, b in [((-m_, -m_), (W + m_, -m_)), ((W + m_, -m_), (W + m_, H + m_)), ((W + m_, H + m_), (-m_, H + m_)), ((-m_, H + m_), (-m_, -m_))]:
                msp.add_line(T(*a), T(*b), dxfattribs={"layer": "A-SHEET"})
        lx, ly = W + 4.0, 2.0
        for a, b in [((lx, ly), (lx + 8, ly)), ((lx + 8, ly), (lx + 8, ly + 6)), ((lx + 8, ly + 6), (lx, ly + 6)), ((lx, ly + 6), (lx, ly)),
                     ((lx + 1, ly + 1), (lx + 3, ly + 3)), ((lx + 1, ly + 3), (lx + 3, ly + 1))]:
            msp.add_line(T(*a), T(*b), dxfattribs={"layer": "A-WALL"})
        msp.add_text("Visitors Lift", height=0.25 * s, dxfattribs={"layer": "A-TEXT"}).set_placement(T(lx + 1, ly + 4))
    # floor title below the plan (so floors are named)
    msp.add_text(spec.get("title", "FIRST FLOOR PLAN"), height=1.0 * s, dxfattribs={"layer": "A-TEXT"}).set_placement(T(W / 2 - 4, -3))
    if own_doc:
        doc.saveas(path)
    truth["metres_per_unit"] = 1 / s
    return truth


def make_building(path, floor_specs):
    """Several floors in one model space (as architects draw them: side by side). Returns the list of truths."""
    doc = ezdxf.new()
    truths = [make_floor(path, sp, doc=doc) for sp in floor_specs]
    doc.header["$INSUNITS"] = 6
    doc.saveas(path)
    return truths
