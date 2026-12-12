"""Recognise the legend's blocks in a drawing (engine 5.0, design item 1).

    found = recognise(doc, unit_m)        # doc: an ezdxf document; unit_m: metres per drawing unit

One record per physical INSERT occurrence, including nested equipment and distinct
MINSERT array positions. Container blocks are not counted again. A GROUP with a
matching set of exploded entities is checked against the same physical size limit.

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

Provisional recognition thresholds, to be checked on independent drawings
  ASPECT_TOL 0.02   proportions of an exact fingerprint match
  SIZE_TOL   0.05   drawn size against the legend's, in metres
  NEAR       0.90   share of common primitives that makes a look-alike a question
  NEAR_ASPECT 0.10  proportional tolerance for a look-alike
  NEAREST    5      maximum ranked options with at least 10% primitive overlap
The result is sorted by position and does not depend on entity order.
"""
from __future__ import annotations

from functools import lru_cache
import json
import math
import re

from ..understand.extract import insert_occurrences
from . import fingerprint as FP
from . import library

ASPECT_TOL = 0.02
SIZE_TOL = 0.05
NEAR = 0.90
NEAR_ASPECT = 0.10
# A traversal safeguard, not a distance or a geometric threshold. Cyclic definitions
# are checked separately. Truncation is reported and cannot produce a learned identity.
MAX_DEPTH = 32


def _aspect_close(a, b, tol):
    if a is None or b is None:
        return a is None and b is None
    return abs(a - b) <= tol * max(a, b)


def match_fingerprint(fp, lib):
    """(exact names, near names) of the legend blocks a fingerprint matches."""
    if fp is None or fp.get("incomplete"):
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
            # Retain older variants as candidates. Reconcile any conflicting exact content below.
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
        if res["question"]:
            # A conflicting name does not erase a different exact content match. Keep
            # both for review, and put the content evidence first for the fallback.
            q = res["question"]
            added = [n for n in exact if n not in q["candidates"]]
            if added:
                q["reason"] = "the name conflicts with the exact content match for " + ", ".join(added)
                q["candidates"] = added + q["candidates"]
                res.update(content="conflict", suggested=None, fingerprint_agrees=False)
            res.update(block=None, candidates=list(q["candidates"]))
        if res["block"] is None and res["question"] is None:
            res["gas_clues"] = gas_clues(name, fp or {"nested": [], "texts": []})
        if res["block"] is None and fp is not None:
            res["nearest"] = nearest(fp, lib)
            res["fingerprint_id"] = fingerprint_id(fp)
        self.cache[name] = res
        return res

    def holds_legend(self, name, seen=()):
        """Find descendants with independent evidence, even if no standard block is present."""
        if name in seen or len(seen) >= MAX_DEPTH:
            return True  # traverse to emit a diagnostic
        if name in self.holds:
            return self.holds[name]
        blk = self.doc.blocks.get(name)
        out = False
        for e in blk or ():
            if e.dxftype() != "INSERT":
                continue
            # The outlet symbol itself is evidence for the assembly. Descend for
            # independent units, valve boxes and unknown equipment instead.
            if _outlet_symbol(e.dxf.name):
                continue
            m = self.match(e.dxf.name)
            if (m["block"] or m["question"] or m["gas_clues"] or _equipment_layer(e.dxf.layer)
                    or self.holds_legend(e.dxf.name, seen + (name,))):
                out = True
                break
        self.holds[name] = out
        return out


NEAREST = 5


def fingerprint_id(fp, service=None):
    """Case signature for learning. Never reuse a partial or geometry-free reading."""
    import hashlib
    if not fp or not fp.get("layout") or fp.get("incomplete"):
        return None
    blob = json.dumps(["layout/2", fp["layout"], fp["types"], fp["texts"], service],
                      sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


@lru_cache(maxsize=1)
def _aliases():
    return json.loads((library.DIR / "aliases.json").read_text(encoding="utf-8"))


def _outlet_symbol(name):
    aliases = _aliases()
    return (name.upper() in aliases["generic_outlet_blocks"]
            or any(re.search(rx, name, re.I) for rx, _ in aliases["outlet_block_gases"]))


def _equipment_layer(layer):
    from ..equipment import vocab
    return vocab.is_equipment_layer(layer) or any(re.search(rx, layer, re.I) for rx in _aliases()["equipment_layer_patterns"])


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
    from ..equipment import vocab
    al = _aliases()
    clues = []
    if vocab.role_of_block(name) in ("terminal", "avsu", "line_valve", "plant"):
        clues.append("name")
    if any(_outlet_symbol(n) for n in fp["nested"]):
        clues.append("outlet symbols")
    # A single whole gas token warrants review, never automatic identification.
    if any(re.sub(r"[^A-Z0-9]", "", t) in al["gas_tokens"] for t in fp["texts"]):
        clues.append("gas texts")
    return clues


def _record(e, m, lib, unit_m, depth, handle, layer, parent):
    """Keep the entire parent affine transform. A rotated child of a nonuniform
    INSERT may be sheared and cannot be represented by another DXF INSERT."""
    from ..equipment import vocab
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
    if parent is not None:
        w = parent.transform((*xy, 0.))
        xy = (w.x, w.y)
        pts = [(v.x, v.y) for v in parent.transform_vertices((x, y, 0.) for x, y in pts)]
    xs = [p[0] for p in pts] or [xy[0]]; ys = [p[1] for p in pts] or [xy[1]]
    matrix = e.matrix44()
    if parent is not None:
        matrix = matrix @ parent
    ux, uy = matrix.transform_direction((1, 0, 0)), matrix.transform_direction((0, 1, 0))
    sx, sy = ux.magnitude, uy.magnitude
    mirrored = ux.x * uy.y - ux.y * uy.x < 0
    rotation = float(e.dxf.rotation) if parent is None else math.degrees(math.atan2(ux.y, ux.x))
    rec = {"handle": handle, "name": e.dxf.name, "layer": layer,
           "xy": (round(xy[0], 6), round(xy[1], 6)), "rotation": round(rotation, 4),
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
        if _equipment_layer(layer):
            clues.insert(0, "layer")
        if clues:
            rec["gas_clues"] = clues
            rec["role_by_name"] = vocab.role_of_block(rec["name"])
    if rec["fingerprint_id"] and _equipment_layer(layer):
        # Reuse across renamed copies only when the service evidence also agrees.
        rec["fingerprint_id"] = fingerprint_id(m["fp"], vocab.gas_of_layer(layer) or layer.upper())
    # Relative numerical tolerance on the unit basis vectors, not an engineering allowance.
    if (abs(sx - sy) > 1e-6 * max(sx, sy) or abs(ux.dot(uy)) > 1e-6 * sx * sy) and m["block"]:
        candidates = [m["block"]]
        rec.update(block=None, candidates=candidates, size_agrees=False, size_ratio=None,
                   question={"kind": "legend_block", "candidates": candidates,
                             "reason": "the block is inserted with different scales along its two axes or a shear"})
    return rec


def recognise(doc, unit_m, legend=None):
    lib = legend or library.load()
    defs = _Defs(doc, lib)
    out = []

    def visit(e, path, parent=None, inherited_layer="0", ancestors=()):
        name = e.dxf.name
        layer = e.dxf.layer if e.dxf.layer != "0" else inherited_layer
        depth = len(ancestors)
        m = defs.match(name)
        if name in ancestors or depth >= MAX_DEPTH:
            r = _record(e, m, lib, unit_m, depth, path, layer, parent)
            r.update(block=None, question=None, fingerprint_id=None,
                     reading_issue="cyclic or excessively deep block nesting")
            out.append(r)
            return
        # A plan can inherit gas labels and symbols from an entire unit. Prefer
        # its independently identifiable occurrences over counting the plan too.
        if not (m["block"] or m["question"]) and defs.holds_legend(name):
            before = len(out)
            matrix = e.matrix44()
            if parent is not None:
                matrix = matrix @ parent
            for c in doc.blocks.get(name) or ():
                if c.dxftype() != "INSERT":
                    continue
                for child, suffix in insert_occurrences(c):
                    visit(child, f"{path}/{c.dxf.handle}{suffix}", matrix, layer, ancestors + (name,))
            if len(out) > before:
                return
        if (m["block"] or m["question"] or m["gas_clues"] or _equipment_layer(layer)
                or (depth == 0 and m["fp"] is not None)):
            out.append(_record(e, m, lib, unit_m, depth, path, layer, parent))

    for e in doc.modelspace():
        if e.dxftype() == "INSERT":
            for instance, suffix in insert_occurrences(e):
                visit(instance, (e.dxf.handle or "") + suffix)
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
        wrong_size = one and ratio is not None and abs(ratio - 1.0) > SIZE_TOL
        settled = one and not wrong_size
        out.append({"handle": f"group:{name}", "name": f"group {name}", "layer": ents[0].dxf.get("layer", "0"),
                    "xy": (round((min(xs) + max(xs)) / 2, 6), round((min(ys) + max(ys)) / 2, 6)), "rotation": None, "mirrored": None,
                    "bbox": (min(xs), min(ys), max(xs), max(ys)), "obb": obb_of(pts) if len(pts) >= 3 else None, "depth": 0,
                    "block": exact[0] if settled else None, "evidence": "fingerprint" if one else "none", "fingerprint_agrees": one or None,
                    "candidates": [] if settled else (exact or near), "suggested": exact[0] if wrong_size else None,
                    "fingerprint_id": fingerprint_id(fp, sorted({e.dxf.layer for e in ents if _equipment_layer(e.dxf.layer)})),
                    "question": None if settled else {"kind": "legend_block", "candidates": exact or near,
                              "reason": "the group has a different size from the legend block" if wrong_size
                                        else "a group of entities is close to a legend block"},
                    "size_ratio": round(ratio, 4) if ratio else None,
                    "size_agrees": abs(ratio - 1.0) <= SIZE_TOL if ratio else None})
    out.sort(key=lambda r: (r["xy"][0], r["xy"][1], r["name"], r["handle"]))
    return out


def summary(found):
    from collections import Counter
    return {"inserts": len(found), "recognised": sum(1 for r in found if r["block"]),
            "by_evidence": dict(sorted(Counter(r["evidence"] for r in found).items())),
            "by_block": dict(sorted(Counter(r["block"] for r in found if r["block"]).items())),
            "questions": sum(1 for r in found if r["question"])}
