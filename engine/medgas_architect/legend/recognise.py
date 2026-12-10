"""Recognise the legend's blocks in a drawing (engine 5.0, design item 1).

    found = recognise(doc, unit_m)        # doc: an ezdxf document; unit_m: metres per drawing unit

One record per INSERT of model space, and per INSERT nested in a block that is not itself a legend block (plans drawn
as blocks), and per GROUP object whose entities match a legend block ("exploded and regrouped"):

    {"handle", "name", "layer", "xy", "rotation", "mirrored", "bbox", "depth",
     "block": legend block name or None,
     "evidence": "name" | "normalised name" | "fingerprint" | "none",
     "fingerprint_agrees": bool or None       (for a name match: the content is the legend's)
     "size_ratio": drawn size / legend size (metres), "size_agrees": within SIZE_TOL,
     "candidates": [names], "question": None | {"kind": "legend_block", "reason", "candidates"}}

Order of evidence: exact name; normalised name; fingerprint (same primitives after expanding nested blocks, same texts,
same proportions: a renamed, turned, mirrored or uniformly scaled copy). A near match, several equal matches, or a
legend name on other content is a question for the engineer: never decided here. Loose entities of an exploded block
that were not regrouped are not recognised (stated limit).

Thresholds (provisional: no drawing prepared with the legend exists yet):
  ASPECT_TOL 0.02   proportions of an exact fingerprint match
  SIZE_TOL   0.05   drawn size against the legend's, in metres
  NEAR       0.90   share of common primitives that makes a look-alike a question
The result is sorted by position and does not depend on entity order.
"""
from __future__ import annotations

from . import fingerprint as FP
from . import library

ASPECT_TOL = 0.02
SIZE_TOL = 0.05
NEAR = 0.90
NEAR_ASPECT = 0.10
MAX_DEPTH = 4


def _aspect_close(a, b, tol):
    if a is None or b is None:
        return a is None and b is None
    return abs(a - b) <= tol * max(a, b)


def match_fingerprint(fp, lib):
    """(exact names, near names) of the legend blocks a fingerprint matches."""
    if fp is None:
        return [], []
    exact, near = [], []
    for b in lib.blocks:
        L = b["fingerprint"]
        if fp["types"] == L["types"] and fp["texts"] == L["texts"] and _aspect_close(fp["aspect"], L["aspect"], ASPECT_TOL):
            exact.append(b["name"])
        elif (FP.similarity(fp["types"], L["types"]) >= NEAR and _aspect_close(fp["aspect"], L["aspect"], NEAR_ASPECT)
              and (set(fp["texts"]) & set(L["texts"]) or not L["texts"])):
            near.append(b["name"])
    return sorted(exact), sorted(near)


class _Defs:
    """Per block definition of the drawing: its match, cached (a definition is read once however often it is inserted)."""

    def __init__(self, doc, lib):
        self.doc, self.lib, self.cache, self.holds = doc, lib, {}, {}
        self.limit = 2 * lib.max_primitives

    def match(self, name):
        if name in self.cache:
            return self.cache[name]
        lib = self.lib
        res = {"block": None, "evidence": "none", "fingerprint_agrees": None, "candidates": [], "question": None, "fp": None}
        fp = FP.of_block(self.doc, name, self.limit)
        res["fp"] = fp
        exact, near = match_fingerprint(fp, lib)
        named = lib.by_name.get(name)
        normed = None if named else lib.by_norm.get(library.norm_name(name))
        if named or (normed and len(normed) == 1):
            b = named or normed[0]
            res.update(block=b["name"], evidence="name" if named else "normalised name", fingerprint_agrees=b["name"] in exact)
            if not res["fingerprint_agrees"]:
                res["question"] = {"kind": "legend_block", "candidates": [b["name"]],
                                   "reason": "the block carries a legend name but its content differs from the legend's"}
        elif normed:
            res.update(candidates=sorted(b["name"] for b in normed),
                       question={"kind": "legend_block", "candidates": sorted(b["name"] for b in normed),
                                 "reason": "the name fits more than one legend block"})
        elif len(exact) == 1:
            res.update(block=exact[0], evidence="fingerprint", fingerprint_agrees=True)
        elif exact or near:
            c = exact or near
            res.update(candidates=c, question={"kind": "legend_block", "candidates": c,
                                               "reason": "the content equals more than one legend block" if exact
                                               else "the content is close to a legend block but not the same"})
        self.cache[name] = res
        return res

    def holds_legend(self, name, seen=()):
        """True when the definition holds, at any depth, an INSERT that is or may be a legend block."""
        if name in self.holds:
            return self.holds[name]
        blk = self.doc.blocks.get(name)
        out = False
        if blk is not None and name not in seen:
            for e in blk:
                if e.dxftype() != "INSERT":
                    continue
                m = self.match(e.dxf.name)
                if m["block"] or m["question"] or self.holds_legend(e.dxf.name, seen + (name,)):
                    out = True
                    break
        self.holds[name] = out
        return out


def _record(e, m, lib, unit_m, depth):
    from ..understand.extract import obb_of
    try:
        pts = FP.geometry_points([e])
    except Exception:
        pts = []
    ins = e.dxf.insert
    try:
        w = e.ocs().to_wcs(ins)
        xy = (float(w.x), float(w.y))
    except Exception:
        xy = (float(ins.x), float(ins.y))
    xs = [p[0] for p in pts] or [xy[0]]; ys = [p[1] for p in pts] or [xy[1]]
    sx, sy = float(e.dxf.get("xscale", 1.0)), float(e.dxf.get("yscale", 1.0))
    mirrored = (sx * sy < 0) != (e.dxf.extrusion.z < 0)
    rec = {"handle": e.dxf.handle or "", "name": e.dxf.name, "layer": e.dxf.get("layer", "0"),
           "xy": (round(xy[0], 6), round(xy[1], 6)), "rotation": round(float(e.dxf.get("rotation", 0.0)), 4),
           "mirrored": bool(mirrored), "bbox": (min(xs), min(ys), max(xs), max(ys)),
           "obb": obb_of(pts) if len(pts) >= 3 else None, "depth": depth,
           "block": m["block"], "evidence": m["evidence"], "fingerprint_agrees": m["fingerprint_agrees"],
           "candidates": list(m["candidates"]), "question": dict(m["question"]) if m["question"] else None,
           "size_ratio": None, "size_agrees": None}
    if m["block"] and m["fp"] and m["fp"]["size"][0] > 0:
        legend_long = lib.by_name[m["block"]]["fingerprint"]["size_m"][0]
        if legend_long > 0:
            ratio = m["fp"]["size"][0] * abs(sx) * unit_m / legend_long
            rec["size_ratio"] = round(ratio, 4)
            rec["size_agrees"] = abs(ratio - 1.0) <= SIZE_TOL
    if abs(abs(sx) - abs(sy)) > 1e-6 * max(abs(sx), abs(sy), 1e-12) and (m["block"] or m["question"]):
        rec["question"] = {"kind": "legend_block", "candidates": [m["block"]] if m["block"] else list(m["candidates"]),
                           "reason": "the block is inserted with different scales along its two axes"}
    return rec


def recognise(doc, unit_m, legend=None):
    lib = legend or library.load()
    defs = _Defs(doc, lib)
    out = []

    def visit(e, depth):
        m = defs.match(e.dxf.name)
        if m["block"] or m["question"]:
            out.append(_record(e, m, lib, unit_m, depth))
            return
        if depth == 0:
            out.append(_record(e, m, lib, unit_m, depth)) if _small(e, defs) else None
        if depth >= MAX_DEPTH or not defs.holds_legend(e.dxf.name):
            return
        blk = doc.blocks.get(e.dxf.name)
        try:
            mat = e.matrix44()
        except Exception:
            return
        for c in blk:
            if c.dxftype() != "INSERT":
                continue
            try:
                w = c.copy()
                w.transform(mat)
            except Exception:
                continue                      # a nested insert that cannot be placed (non-uniform scaling) is not read
            visit(w, depth + 1)

    for e in doc.modelspace():
        if e.dxftype() == "INSERT":
            visit(e, 0)
    for g in getattr(doc, "groups", []) or []:
        try:
            name, grp = g
            ents = [x for x in grp if x.is_alive and x.dxftype() != "INSERT"]
        except Exception:
            continue
        if len(ents) < 2 or len(ents) > defs.limit:
            continue
        fp = FP.of_entities(ents, defs.limit)
        exact, near = match_fingerprint(fp, lib)
        if not exact and not near:
            continue
        pts = FP.geometry_points(ents)
        if not pts:
            continue
        from ..understand.extract import obb_of
        xs = [p[0] for p in pts]; ys = [p[1] for p in pts]
        one = len(exact) == 1
        ratio = fp["size"][0] * unit_m / lib.by_name[exact[0]]["fingerprint"]["size_m"][0] if one else None
        out.append({"handle": f"group:{name}", "name": f"group {name}", "layer": ents[0].dxf.get("layer", "0"),
                    "xy": (round((min(xs) + max(xs)) / 2, 6), round((min(ys) + max(ys)) / 2, 6)), "rotation": None, "mirrored": None,
                    "bbox": (min(xs), min(ys), max(xs), max(ys)), "obb": obb_of(pts) if len(pts) >= 3 else None, "depth": 0,
                    "block": exact[0] if one else None, "evidence": "fingerprint" if one else "none", "fingerprint_agrees": one or None,
                    "candidates": [] if one else (exact or near),
                    "question": None if one else {"kind": "legend_block", "candidates": exact or near,
                                                  "reason": "a group of entities is close to a legend block"},
                    "size_ratio": round(ratio, 4) if ratio else None,
                    "size_agrees": abs(ratio - 1.0) <= SIZE_TOL if ratio else None})
    out.sort(key=lambda r: (r["xy"][0], r["xy"][1], r["name"], r["handle"]))
    return out


def _small(e, defs):
    """A top-level insert that is not a legend block is listed only when its definition is small enough to have been
    compared (a plan inserted as a block is not a candidate)."""
    return defs.match(e.dxf.name)["fp"] is not None


def summary(found):
    from collections import Counter
    return {"inserts": len(found), "recognised": sum(1 for r in found if r["block"]),
            "by_evidence": dict(sorted(Counter(r["evidence"] for r in found).items())),
            "by_block": dict(sorted(Counter(r["block"] for r in found if r["block"]).items())),
            "questions": sum(1 for r in found if r["question"])}
