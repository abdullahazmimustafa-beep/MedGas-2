"""Test-input builder (v3.0).

The engineer will hand over drawings that carry the architecture plus the equipment he has marked (source,
risers, AVSUs, terminal units, and which outlets each AVSU serves). To test the package on drawings of that kind,
this module turns one of his finished drawings back into such an input:

* ``strip_pipes``      removes only the pipe geometry (lines, polylines, arcs, leaders on the gas layers) and the
                       diameter labels; every block, riser circle, other text and the architecture stay.
* ``zone_membership``  recovers which AVSU feeds each terminal by tracing HIS drawn network (terminal -> first AVSU
                       along the pipes; a crossing without a shared point is not a joint).
* ``zone_polygons`` / ``write_zones``  write that membership the way he will mark it: one closed polyline per AVSU
                       group on layer ``MG-ZONE`` with the group label inside it and beside its AVSU.

Large files are streamed (ezdxf iterdxf); the source file is never modified.
"""
from __future__ import annotations

import heapq
import math
import re
from collections import Counter, defaultdict

import numpy as np

PIPE_TYPES = {"LINE", "LWPOLYLINE", "POLYLINE", "ARC", "SPLINE", "LEADER", "MULTILEADER", "MLEADER"}
DIAMETER_TEXT = re.compile(r"\d+(?:[.,]\d+)?\s*(?:mm|MM)\b|Ø\s*\d+")


def strip_pipes(src, dst, pipe_layers, label_layers=("COPPER PIPE SIZE TEXT",), zones=None, zone_layer="MG-ZONE"):
    """Copy ``src`` to ``dst`` without pipes: entities of PIPE_TYPES on ``pipe_layers``, every entity on
    ``label_layers`` and diameter texts on pipe layers are dropped. ``zones`` (label -> list of polygons as point
    lists, plus optional "avsu" points) are appended as closed polylines and texts on ``zone_layer``.
    Returns counts {"removed", "kept", "zones"}."""
    from ezdxf.addons import iterdxf
    pipe = {str(x).upper() for x in pipe_layers}
    lab = {str(x).upper() for x in label_layers}
    doc = iterdxf.opendxf(str(src))
    exp = doc.export(str(dst))
    removed = kept = 0
    max_handle, owner = 0, None
    try:
        for e in doc.modelspace():
            layer = (e.dxf.get("layer") or "0").upper()
            t = e.dxftype()
            text = ""
            if t in ("TEXT", "MTEXT"):
                text = (e.dxf.get("text") or "") if t == "TEXT" else (getattr(e, "text", "") or e.dxf.get("text") or "")
            drop = (layer in pipe and t in PIPE_TYPES) or layer in lab or (layer in pipe and t in ("TEXT", "MTEXT") and DIAMETER_TEXT.search(text))
            try:
                max_handle = max(max_handle, int(e.dxf.handle, 16))
            except (TypeError, ValueError):
                pass
            if owner is None:
                owner = e.dxf.get("owner")
            if drop:
                removed += 1
                continue
            _drop_unresolved_xdict(e)
            exp.write(e)
            kept += 1
        nz = 0
        # appended entities take handles far above any handle the source uses (its tables and objects
        # sections are not streamed, so the modelspace maximum alone is not safe)
        max_handle = max(max_handle, 0x7F000000)
        if zones:
            for ent in _zone_entities(zones, zone_layer):
                max_handle += 1
                ent.dxf.handle = f"{max_handle:X}"
                if owner:
                    ent.dxf.owner = owner
                exp.write(ent)
                nz += 1
    finally:
        exp.close()
        doc.close()
    return {"removed": removed, "kept": kept, "zones": nz}


def _drop_unresolved_xdict(e):
    """A streamed entity (or its ATTRIB / VERTEX sub-entities) may point to an extension dictionary that lives in
    the OBJECTS section, which streaming does not load. Drop that link (the dictionary object stays in the file;
    the entity and its geometry are kept unchanged)."""
    subs = []
    for name in ("attribs", "vertices"):           # INSERT.attribs, POLYLINE.vertices (lists; LWPOLYLINE.vertices is a method)
        v = getattr(e, name, None)
        if isinstance(v, list):
            subs += v
    for x in [e] + subs:
        try:
            _ = x.has_extension_dict
        except AssertionError:
            x.extension_dict = None
        except AttributeError:                     # v3.3: a plain point in a vertex list (MESH, MLINE) is not an entity
            pass


def _zone_entities(zones, layer):
    """Scratch entities (closed LWPOLYLINE per polygon part, TEXT label inside it and beside the AVSU)."""
    import ezdxf
    scratch = ezdxf.new("R2018")
    msp = scratch.modelspace()
    out = []
    for label, z in sorted(zones.items()):
        h = z.get("text_height", 0.3)
        for ring in z["polygons"]:
            out.append(msp.add_lwpolyline(ring, close=True, dxfattribs={"layer": layer}))
            cx, cy = z["label_points"][len(out) % len(z["label_points"])] if z.get("label_points") else ring[0]
        for (x, y) in z.get("label_points", []):
            out.append(msp.add_text(label, dxfattribs={"layer": layer, "height": h, "insert": (x, y)}))
        if z.get("avsu"):
            x, y = z["avsu"]
            out.append(msp.add_text(label, dxfattribs={"layer": layer, "height": h, "insert": (x, y)}))
    for e in out:
        msp.unlink_entity(e)
    return out


# ----------------------------------------------------------------------------------------------- tracing
def _graph(segs, q):
    """Nodes = endpoints snapped to q; an endpoint lying on another segment's interior splits it (tee).
    Interiors that only cross are not joined."""
    key = lambda x, y: (int(round(x / q)), int(round(y / q)))
    B = max(q * 100, 1e-9)
    buckets = defaultdict(list)
    for i, (x0, y0, x1, y1) in enumerate(segs):
        for bx in range(int(math.floor(min(x0, x1) / B)), int(math.floor(max(x0, x1) / B)) + 1):
            for by in range(int(math.floor(min(y0, y1) / B)), int(math.floor(max(y0, y1) / B)) + 1):
                buckets[(bx, by)].append(i)
    splits = defaultdict(list)
    for x, y in [(s[0], s[1]) for s in segs] + [(s[2], s[3]) for s in segs]:
        for i in buckets.get((int(math.floor(x / B)), int(math.floor(y / B))), ()):
            x0, y0, x1, y1 = segs[i]
            dx, dy = x1 - x0, y1 - y0
            L2 = dx * dx + dy * dy
            if L2 == 0:
                continue
            t = ((x - x0) * dx + (y - y0) * dy) / L2
            if t <= 0 or t >= 1:
                continue
            if math.hypot(x0 + t * dx - x, y0 + t * dy - y) <= q and math.hypot(t * dx, t * dy) > q and math.hypot((1 - t) * dx, (1 - t) * dy) > q:
                splits[i].append((t, x, y))
    adj = defaultdict(dict); pos = {}
    for i, (x0, y0, x1, y1) in enumerate(segs):
        pts = [(0.0, x0, y0)] + sorted(splits.get(i, [])) + [(1.0, x1, y1)]
        for (ta, xa, ya), (tb, xb, yb) in zip(pts, pts[1:]):
            a, b = key(xa, ya), key(xb, yb)
            if a == b:
                continue
            w = math.hypot(xb - xa, yb - ya)
            adj[a][b] = min(w, adj[a].get(b, math.inf)); adj[b][a] = adj[a][b]
            pos[a] = (xa, ya); pos[b] = (xb, yb)
    return adj, pos


def _inside(p, b, g):
    return b[0] - g <= p[0] <= b[2] + g and b[1] - g <= p[1] <= b[3] + g


def zone_membership(pipes, terminals, avsus, f, tol_m=0.02, term_grow_m=0.3, avsu_grow_m=0.15):
    """terminal id -> AVSU id: for each gas network, the first AVSU reached from the terminal along the drawn
    pipes (shortest path); gases vote, ties go to the shorter total path. Terminals with no pipe, or whose pipes
    reach no AVSU, get no zone."""
    votes = defaultdict(Counter); dist = defaultdict(float)
    for gas, A in pipes.items():
        if A is None or not len(A):
            continue
        adj, pos = _graph([tuple(map(float, s)) for s in A], tol_m / f)
        at_avsu = {n: a for n, p in pos.items() for a, b in avsus.items() if _inside(p, b, avsu_grow_m / f)}
        for t, b in terminals.items():
            start = [n for n, p in pos.items() if _inside(p, b, term_grow_m / f)]
            if not start:
                continue
            seen = {}; heap = [(0.0, n) for n in start]; heapq.heapify(heap)
            found = None
            while heap:
                d, n = heapq.heappop(heap)
                if n in seen:
                    continue
                seen[n] = d
                if n in at_avsu:
                    found = (d, at_avsu[n]); break
                for m, w in adj[n].items():
                    if m not in seen:
                        heapq.heappush(heap, (d + w, m))
            if found:
                votes[t][found[1]] += 1; dist[(t, found[1])] += found[0]
    out = {}
    for t, c in votes.items():
        out[t] = min(c, key=lambda a: (-c[a], dist[(t, a)], a))
    return out


def zone_polygons(points, avsu, f, grow_m=0.6, link_m=0.35):
    """AVSU id -> shapely geometry covering its terminals and its AVSU, linked by a minimum spanning tree, and
    excluding every other group's terminals and AVSU (own points always survive)."""
    from scipy.sparse.csgraph import minimum_spanning_tree
    from shapely.geometry import LineString, Point
    from shapely.ops import unary_union
    g, lk = grow_m / f, link_m / f
    raw = {}
    for a, pts in points.items():
        P = [tuple(p) for p in pts] + [tuple(avsu[a])]
        parts = [Point(p).buffer(g, quad_segs=4) for p in P]
        if len(P) > 1:
            X = np.array(P)
            D = np.hypot(X[:, None, 0] - X[None, :, 0], X[:, None, 1] - X[None, :, 1])
            T = minimum_spanning_tree(D).tocoo()
            parts += [LineString([P[i], P[j]]).buffer(lk, quad_segs=2) for i, j in zip(T.row, T.col)]
        raw[a] = (P, unary_union(parts))
    out = {}
    for a, (P, geom) in raw.items():
        cut = []
        for b, (Q, _) in raw.items():
            if b == a:
                continue
            for q in Q:
                dmin = min(math.dist(q, p) for p in P)
                cut.append(Point(q).buffer(min(0.9 * g, 0.45 * dmin), quad_segs=4))
        out[a] = geom.difference(unary_union(cut)) if cut else geom
    return out


def write_zones(polys, avsu, labels, text_height):
    """Shapely geometries -> the ``zones`` structure strip_pipes appends (rings as point lists)."""
    zones = {}
    for a, geom in polys.items():
        parts = list(geom.geoms) if hasattr(geom, "geoms") else [geom]
        rings = [list(map(tuple, p.exterior.coords))[:-1] for p in parts if not p.is_empty]
        lp = [tuple(p.representative_point().coords[0]) for p in parts if not p.is_empty]
        zones[labels[a]] = {"polygons": rings, "label_points": lp, "avsu": tuple(avsu[a]), "text_height": text_height}
    return zones
