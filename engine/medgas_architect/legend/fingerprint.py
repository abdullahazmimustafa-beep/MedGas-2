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
    ring = _hatch_ring(e)
    if not ring:
        return []
    try:
        if e.dxf.extrusion.z < 0:
            ocs = e.ocs()
            return [(w.x, w.y) for w in (ocs.to_wcs((p[0], p[1], 0.0)) for p in ring)]
    except Exception:
        pass
    return list(ring)


def _walk(entities, depth, state, limit):
    """Depth-first over entities, expanding INSERTs in place (world coordinates of the outermost container)."""
    for e in entities:
        if state["over"]:
            return
        t = e.dxftype()
        if t == "INSERT":
            state["nested"].add(e.dxf.name)
            if depth >= MAX_DEPTH:
                continue
            try:
                children = list(e.virtual_entities())
            except Exception:
                state["unreadable"] += 1
                continue
            yield from _walk(children, depth + 1, state, limit)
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
    if state["over"]:
        return None
    if len(pts) >= 2:
        _, _, lo, sh, _ = obb_of(pts)
    else:
        lo = sh = 0.0
    return {"types": dict(sorted(types.items())), "texts": sorted(texts), "nested": sorted(state["nested"]),
            "size": [round(float(lo), 4), round(float(sh), 4)], "aspect": round(lo / sh, 4) if sh > 1e-12 else None,
            "n_geometry": n_geo}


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
