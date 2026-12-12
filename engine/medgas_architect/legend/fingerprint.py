"""Fingerprint of a block definition (or of a set of entities): what stays the same when the block is renamed, inserted
turned, mirrored or uniformly scaled, or exploded one level and made a block again.

    fp = of_block(doc, name, limit=None)      # None when the definition holds more than ``limit`` primitives
    fp = of_entities(entities, limit=None)

    {"types": {dxftype: n}      primitives after expanding nested INSERTs (texts counted, not measured)
     "texts": [..]              sorted texts, upper case, spacing collapsed
     "nested": [..]             sorted distinct names of nested blocks (evidence only: names change)
     "size": [long, short]      minimum-area rectangle of the geometry points, in the definition's own units
     "aspect": long / short     (None when the short side is zero)
     "n_geometry": n}           primitives that carry geometry

Text entities are left out of the size: their extents depend on fonts and formatting, not on the symbol.
"""
from __future__ import annotations

import re

TEXT_TYPES = ("TEXT", "MTEXT", "ATTDEF", "ATTRIB")
MAX_DEPTH = 6


def norm_text(s):
    return re.sub(r"\s+", " ", str(s or "")).strip().upper()


def _text(e):
    t = e.dxftype()
    try:
        if t == "MTEXT":
            return e.plain_text()
        return e.dxf.text
    except Exception:
        return ""


def _ring(e):
    """The outline points of a hatch in the drawing's coordinates. A hatch stores its outline in its own plane (OCS):
    with the extrusion (0, 0, -1) that plane is mirrored, and the stored x is the negative of the drawn x."""
    from ..understand.extract import _hatch_ring
    return _hatch_ring(e) or []


def _walk(entities, depth, state, limit):
    """Depth-first over entities, expanding INSERTs in place (world coordinates of the outermost container)."""
    for e in entities:
        if state["over"]:
            return
        t = e.dxftype()
        if t == "INSERT":
            state["nested"].add(e.dxf.name)
            if depth >= MAX_DEPTH:
                state["unreadable"] += 1
                continue
            from ..understand.extract import child_entities, insert_occurrences
            for instance, _ in insert_occurrences(e):
                try:
                    children = [child for child, _ in child_entities(instance)]
                except Exception:
                    state["unreadable"] += 1
                    continue
                yield from _walk(children, depth + 1, state, limit)
                if state["over"]:
                    return
            continue
        state["n"] += 1
        if limit is not None and state["n"] > limit:
            state["over"] = True
            return
        yield e


def of_entities(entities, limit=None):
    from ..understand.extract import _entity_points_segments, obb_of
    state = {"n": 0, "over": False, "nested": set(), "unreadable": 0}
    types, texts, pts, n_geo = {}, [], [], 0
    geometry = []
    for e in _walk(entities, 0, state, limit):
        t = e.dxftype()
        types[t] = types.get(t, 0) + 1
        if t in TEXT_TYPES:
            s = norm_text(_text(e))
            if s:
                texts.append(s)
            continue
        if t == "HATCH":
            p = _ring(e)
        else:
            p, _ = _entity_points_segments(e)
        if p:
            n_geo += 1
            pts += p
            geometry.append((t, p))
    if state["over"]:
        return None
    if len(pts) >= 2:
        _, _, lo, sh, _ = obb_of(pts)
    else:
        lo = sh = 0.0
    return {"types": dict(sorted(types.items())), "texts": sorted(texts), "nested": sorted(state["nested"]),
            "size": [round(float(lo), 4), round(float(sh), 4)], "aspect": round(lo / sh, 4) if sh > 1e-12 else None,
            "n_geometry": n_geo, "incomplete": bool(state["unreadable"]),
            "layout": _layout_digest(geometry, pts, lo) if pts and lo > 0 else None}


def _layout_digest(geometry, points, length):
    """Keep internal geometry for conservative cross-drawing reuse, separate from product matching.

    Normalize translation and uniform scale. Round to one millionth of the long side so
    conversion noise does not split an identical definition. Preserve primitive boundaries.
    A changed orientation inside the definition may require a new confirmation.
    """
    import hashlib
    import json
    x0, y0 = min(x for x, y in points), min(y for x, y in points)
    rows = sorted((kind, [(round((x - x0) * 1e6 / length), round((y - y0) * 1e6 / length))
                          for x, y in ps]) for kind, ps in geometry)
    return hashlib.sha256(json.dumps(rows, separators=(",", ":")).encode()).hexdigest()


def of_block(doc, name, limit=None):
    blk = doc.blocks.get(name)
    if blk is None:
        return None
    if limit is not None and sum(1 for _ in blk) > limit:
        return None
    return of_entities(list(blk), limit)


def geometry_points(entities):
    """All geometry points of the entities (nested INSERTs expanded), for boxes."""
    from ..understand.extract import _entity_points_segments
    state = {"n": 0, "over": False, "nested": set(), "unreadable": 0}
    pts = []
    for e in _walk(entities, 0, state, None):
        t = e.dxftype()
        if t in TEXT_TYPES:
            continue
        if t == "HATCH":
            pts += _ring(e)
        else:
            pts += _entity_points_segments(e)[0]
    return pts


def similarity(a, b):
    """0..1: share of primitives two type counts have in common."""
    keys = set(a) | set(b)
    tot = sum(max(a.get(k, 0), b.get(k, 0)) for k in keys)
    return sum(min(a.get(k, 0), b.get(k, 0)) for k in keys) / tot if tot else 0.0
