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

A record that is no legend block but may be medical-gas equipment carries ``gas_clues`` (["layer", "name", "outlet
symbols", "gas texts"]) and ``role_by_name``: it is asked about once per block name, never ignored.

Order of evidence: exact name; normalised name; an old name of the block recorded in the legend file ("alias name", with
the legend's content; an old name on a close older drawing of the block is asked, with that block suggested); fingerprint (same primitives after expanding nested blocks, same texts,
same proportions: a renamed, turned, mirrored or uniformly scaled copy). A near match, several equal matches, a
legend name (or old name) on other content, an old name that stands for several blocks, or a block drawn at another size
than the legend's (SIZE_TOL) is a question for the engineer listing only its candidates: never decided here, never dropped. Loose entities of an exploded block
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
        res = {"block": None, "evidence": "none", "fingerprint_agrees": None, "candidates": [], "question": None, "fp": None,
               "content": None, "gas_clues": [], "nearest": [], "fingerprint_id": None, "suggested": None}
        fp = FP.of_block(self.doc, name, self.limit)
        res["fp"] = fp
        exact, near = match_fingerprint(fp, lib)
        named = lib.by_name.get(name)
        normed = None if named else lib.by_norm.get(library.norm_name(name))
        alias = [] if named or normed else lib.aliased(name)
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
        elif len(alias) == 1:
            # an old name of one standard block (the legend file holds that definition): two clues, the name and the
            # content; the content may be an older drawing of the block (close), never another block
            b = alias[0]["name"]
            if b in exact:
                res.update(block=b, evidence="alias name", fingerprint_agrees=True, content="same")
            elif b in near:                               # an older drawing of the block: most likely it, asked once
                L = lib.by_name[b]["fingerprint"]
                res.update(candidates=[b], evidence="alias name", content="close", suggested=b,
                           question={"kind": "legend_block", "candidates": [b],
                                     "reason": f"the block carries an old name of this legend block and its content is close to it "
                                               f"({FP.similarity(fp['types'], L['types']):.0%} of the primitives in common), not the same"})
            else:
                res.update(candidates=[b], question={"kind": "legend_block", "candidates": [b],
                                                     "reason": "the block carries an old name of a legend block but its content differs from the legend's"})
        elif alias:
            c = sorted(b["name"] for b in alias)
            res.update(candidates=c, question={"kind": "legend_block", "candidates": c,
                                               "reason": "the old name stands for more than one legend block"})
        elif len(exact) == 1:
            res.update(block=exact[0], evidence="fingerprint", fingerprint_agrees=True)
        elif exact or near:
            c = exact or near
            res.update(candidates=c, question={"kind": "legend_block", "candidates": c,
                                               "reason": "the content equals more than one legend block" if exact
                                               else "the content is close to a legend block but not the same"})
        if res["block"] is None and res["question"] is None:
            res["gas_clues"] = gas_clues(name, fp or {"nested": [], "texts": []})
        if res["block"] is None and fp is not None:
            res["nearest"] = nearest(fp, lib)
            res["fingerprint_id"] = fingerprint_id(fp)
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


NEAREST = 5


def fingerprint_id(fp):
    """The case signature of a block's content: its primitives by type, its texts and its proportions (the size in
    drawing units is left out: the same block inserted at another scale is the same case)."""
    import hashlib
    import json
    blob = json.dumps([fp["types"], fp["texts"], round(fp["aspect"], 2) if fp["aspect"] else None], sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()[:16]


def nearest(fp, lib):
    """The legend blocks nearest to a content, most alike first: [{"block", "similarity", "reason"}] (at most NEAREST,
    none below a tenth in common). A ranking for the engineer's question, never a decision."""
    out = []
    for i, b in enumerate(lib.blocks):
        L = b["fingerprint"]
        sim = FP.similarity(fp["types"], L["types"])
        if sim < 0.1:
            continue
        texts = len(set(fp["texts"]) & set(L["texts"]))
        prop = (f"proportions {fp['aspect']:.1f} against {L['aspect']:.1f}" if fp["aspect"] and L["aspect"] else "proportions not comparable")
        out.append((-round(sim, 4), i, {"block": b["name"], "similarity": round(sim, 2),
                                        "reason": f"{sim:.0%} of the primitives in common, {texts} text(s) in common, {prop}"}))
    return [x[2] for x in sorted(out, key=lambda x: (x[0], x[1]))[:NEAREST]]


def gas_clues(name, fp):
    """What says a block that is no legend block may still be medical-gas equipment, strongest first: its name reads
    as a unit, a valve box, a line valve or plant in the equipment vocabulary ("name"); it holds outlet symbols
    ("outlet symbols"); texts inside it are gas names ("gas texts"). The layer is added per insert ("layer")."""
    import json
    import re
    from ..equipment import vocab
    al = json.loads((library.DIR / "aliases.json").read_text(encoding="utf-8"))
    clues = []
    if vocab.role_of_block(name) in ("terminal", "avsu", "line_valve", "plant"):
        clues.append("name")
    if any(re.search(rx, n, re.I) for n in fp["nested"] for rx, _ in al["outlet_block_gases"]):
        clues.append("outlet symbols")
    if sum(1 for t in fp["texts"] if re.sub(r"[^A-Z0-9]", "", t) in al["gas_tokens"]) >= 2:      # one such text may be anything
        clues.append("gas texts")
    return clues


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
           "size_ratio": None, "size_agrees": None, "content": m.get("content"), "suggested": m.get("suggested"),
           "nearest": list(m.get("nearest") or []), "fingerprint_id": m.get("fingerprint_id")}
    if m["block"] and m["fp"] and m["fp"]["size"][0] > 0:
        legend_long = lib.by_name[m["block"]]["fingerprint"]["size_m"][0]
        if legend_long > 0:
            ratio = m["fp"]["size"][0] * abs(sx) * unit_m / legend_long
            rec["size_ratio"] = round(ratio, 4)
            rec["size_agrees"] = abs(ratio - 1.0) <= SIZE_TOL
            if not rec["size_agrees"] and not rec["question"]:
                # name and content say one block, the drawn size says otherwise: asked with that block only, never
                # settled and never dropped (size in metres is supporting evidence)
                rec.update(block=None, candidates=[m["block"]], suggested=m["block"],
                           question={"kind": "legend_block", "candidates": [m["block"]],
                                     "reason": f"the block is drawn at another size than the legend's: {m['fp']['size'][0] * abs(sx) * unit_m:.2f} m long, "
                                               f"the legend's is {legend_long:.2f} m"})
    if rec["block"] is None and rec["question"] is None:
        clues = list(m.get("gas_clues") or [])
        from ..equipment import vocab
        if vocab.is_equipment_layer(rec["layer"]):
            clues.insert(0, "layer")
        if clues:
            rec["gas_clues"] = clues
            rec["role_by_name"] = vocab.role_of_block(rec["name"])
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
        if depth == 0 and (_small(e, defs) or _named_equipment(e)):
            out.append(_record(e, m, lib, unit_m, depth))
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


def _named_equipment(e):
    """A top-level insert too large to compare (a plant drawn in full detail) is still listed when its name reads as
    medical-gas equipment or it stands on a gas layer: asked about or listed, never dropped."""
    from ..equipment import vocab
    return vocab.role_of_block(e.dxf.name) in ("terminal", "avsu", "line_valve", "plant") or vocab.is_equipment_layer(e.dxf.get("layer", "0"))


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
