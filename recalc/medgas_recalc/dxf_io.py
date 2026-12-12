"""Drawing files: write the file the engineer edits, read back the routes he drew.

Reading is streamed (only the route and marker layers are kept), so a whole-hospital drawing is never loaded."""
from __future__ import annotations

import math
from collections import defaultdict
from pathlib import Path

from . import config as C

STRAIGHT = ("LINE", "LWPOLYLINE", "POLYLINE")
NOT_STRAIGHT = ("ARC", "SPLINE", "ELLIPSE", "CIRCLE")


def read_edit_file(path):
    """({"segments": [((x, y), (x, y))], "offences": [...]}, {marker layer: [(x, y)]}).
    ``offences``: things on the route layer that are not straight lines (each with its type and a point)."""
    from ezdxf.addons import iterdxf
    route = C.ROUTE_LAYER.upper()
    marker = {L.upper(): L for L in C.MARKER_LAYERS}
    segs, off, marks = [], [], defaultdict(list)
    for e in iterdxf.modelspace(str(path), types=list(STRAIGHT + NOT_STRAIGHT) + ["POINT"]):
        layer = str(e.dxf.get("layer", "0")).upper()
        t = e.dxftype()
        if layer in marker:
            if t == "POINT":
                marks[marker[layer]].append((float(e.dxf.location.x), float(e.dxf.location.y)))
            continue
        if layer != route:
            continue
        if t == "LINE":
            segs.append(((float(e.dxf.start.x), float(e.dxf.start.y)), (float(e.dxf.end.x), float(e.dxf.end.y))))
        elif t == "LWPOLYLINE":
            pts = [(float(p[0]), float(p[1]), float(p[4])) for p in e.get_points("xyseb")]
            ring = pts + pts[:1] if e.closed else pts
            for a, b in zip(ring, ring[1:]):
                if abs(a[2]) > 1e-12:
                    off.append({"type": "curved polyline piece", "xy": (a[0], a[1])})
                else:
                    segs.append(((a[0], a[1]), (b[0], b[1])))
        elif t == "POLYLINE":
            try:
                vs = [(float(v.dxf.location.x), float(v.dxf.location.y), float(v.dxf.get("bulge", 0.0))) for v in e.vertices]
                closed = bool(e.is_closed)
            except Exception:
                off.append({"type": "old-style polyline that could not be read", "xy": None}); continue
            ring = vs + vs[:1] if closed else vs
            for a, b in zip(ring, ring[1:]):
                if abs(a[2]) > 1e-12:
                    off.append({"type": "curved polyline piece", "xy": (a[0], a[1])})
                else:
                    segs.append(((a[0], a[1]), (b[0], b[1])))
        elif t == "POINT":
            continue
        else:
            xy = None
            for k in ("center", "start"):
                if e.dxf.hasattr(k):
                    v = e.dxf.get(k); xy = (float(v.x), float(v.y)); break
            off.append({"type": t.lower(), "xy": xy})
    return {"segments": segs, "offences": off}, dict(marks)


def _quiet_magenta(doc):
    """Grey every magenta layer and every entity set magenta by hand, in model space and in block definitions, so
    magenta in the edit file means only "drawn by the engineer". Returns how many were changed."""
    n = 0
    for layer in doc.layers:
        if abs(layer.color) == 6:
            layer.color = C.QUIET_COLOUR if layer.color > 0 else -C.QUIET_COLOUR
            n += 1
    def scan(space):
        nonlocal n
        for e in space:
            try:
                if e.dxf.hasattr("color") and e.dxf.color == 6:
                    e.dxf.color = C.QUIET_COLOUR; n += 1
                if e.dxf.hasattr("true_color") and e.dxf.true_color == 0xFF00FF:
                    e.dxf.discard("true_color"); e.dxf.color = C.QUIET_COLOUR; n += 1
            except Exception:                       # an entity type without colour attributes
                pass
    scan(doc.modelspace())
    for blk in doc.blocks:
        scan(blk)
    return n


def export_edit(arch, out, f, N, anchors):
    """The file the engineer edits: the architect's drawing with every layer locked, the current routes as single
    lines on the route layer (0.2: in their own colour), and locked markers. Returns counts."""
    import ezdxf
    doc = ezdxf.readfile(str(arch))
    msp = doc.modelspace()
    greyed = _quiet_magenta(doc)
    for layer in doc.layers:
        layer.lock()
    def L(name, color, lock=True, lw=None):
        lay = doc.layers.get(name) if name in doc.layers else doc.layers.add(name)
        lay.color = color
        if lw is not None:
            lay.dxf.lineweight = lw
        lay.lock() if lock else lay.unlock()
        lay.on(); lay.thaw()
        return lay
    L(C.ROUTE_LAYER, 6, lock=False, lw=50)          # magenta, 0.50 mm: the only layer left open
    L(C.OUTLET_LAYER, 3); L(C.BOX_LAYER, 2); L(C.RISER_LAYER, 5); L(C.SOURCE_LAYER, 5); L(C.TODO_LAYER, 1, lw=70)
    th = 0.18 / f
    # the current routes, read the same way the edited file will be read: one line per straight piece of the tree
    # that feeds an outlet (the bundle's network also holds short overshoots that feed nothing; they are not pipe)
    from .reader import build
    n_lines = joined = 0
    for fid in sorted(N.floors):
        segs = [(tuple(a), tuple(b)) for e in N.floors[fid]["edges"] for a, b in zip(e["pts"], e["pts"][1:])]
        r = build(segs, anchors.get(fid, []), f, C.HEAL_M, C.NEAR_M, C.MIN_PIECE_M)
        joined += sum(1 for x in r["notices"] if x["code"] == "GAP_JOINED")
        # An inline outlet has a terminal record and a through-run record
        # for the same pipe. Keep both in the reader, but draw it only once.
        drawn = set()
        for e in r["edges"]:
            a, b = map(tuple, e["pts"])
            key = (a, b) if a <= b else (b, a)
            if key in drawn:
                continue
            drawn.add(key)
            msp.add_line(a, b, dxfattribs={"layer": C.ROUTE_LAYER, "color": C.EXISTING_ROUTE_COLOUR})
            n_lines += 1
    piped = {e["demand"] for fn in N.floors.values() for e in fn["edges"] if e["level"] == "terminal" and e.get("demand")}
    layer_of = {"outlet": C.OUTLET_LAYER, "box": C.BOX_LAYER, "riser": C.RISER_LAYER, "source": C.SOURCE_LAYER}
    todo = 0
    for fid in sorted(anchors):
        for a in anchors[fid]:
            lay = layer_of[a.kind]
            msp.add_point(a.xy, dxfattribs={"layer": lay})          # the exact point to snap to (node snap)
            if a.kind == "outlet":
                msp.add_circle(a.xy, 0.12 / f, dxfattribs={"layer": lay})
                if a.id not in piped:
                    todo += 1
                    msp.add_circle(a.xy, 0.60 / f, dxfattribs={"layer": C.TODO_LAYER})
                    msp.add_text(f"TODO {todo}: {a.id} ({a.zone})", height=th * 1.6, dxfattribs={"layer": C.TODO_LAYER}).set_placement((a.xy[0] + 0.7 / f, a.xy[1] + 0.3 / f))
            elif a.kind == "box":
                x, y = a.xy
                msp.add_lwpolyline([(x - 0.3 / f, y - 0.2 / f), (x + 0.3 / f, y - 0.2 / f), (x + 0.3 / f, y + 0.2 / f), (x - 0.3 / f, y + 0.2 / f)], close=True, dxfattribs={"layer": lay})
                msp.add_text(f"BOX {a.id}", height=th, dxfattribs={"layer": lay}).set_placement((x - 0.3 / f, y + 0.3 / f))
            else:
                msp.add_circle(a.xy, (0.25 if a.kind == "riser" else 0.40) / f, dxfattribs={"layer": lay})
                msp.add_text("RISER" if a.kind == "riser" else "SOURCE", height=th * 1.3, dxfattribs={"layer": lay}).set_placement((a.xy[0] + 0.3 / f, a.xy[1] - 0.3 / f))
    doc.header["$CLAYER"] = C.ROUTE_LAYER                       # the file opens with the route layer current: new lines land on it
    doc.header["$CECOLOR"] = 256                                # and take the layer's colour (ByLayer): magenta
    doc.saveas(str(out))
    return {"route_lines": n_lines, "gaps_joined_in_the_run_network": joined, "outlets": sum(1 for v in anchors.values() for a in v if a.kind == "outlet"), "todo": todo, "magenta_greyed": greyed}
