"""Two-dimensional registration for consecutive floor drawings.

Only translations are supported. Never derive an offset from a pair of risers
being tested. Reject conflicting or non-unique registrations. Coordinates in the
registration record are drawing units, radial residuals in the report are metres.
"""
from collections import defaultdict
from math import dist

from .. import config as C


def outlines(entities, sheets, gas_layers, scale):
    """Closed, straight, non-pipe outlines enclosing exactly one sheet's pipe bounds."""
    found = defaultdict(list)
    if len(sheets) < 2:
        return found
    for e in entities:
        if (e.get("t") not in ("LWPOLYLINE", "POLYLINE") or not e.get("closed") or e.get("bulge")
                or e["l"] in gas_layers or len(e.get("p", ())) < 3):
            continue
        points = sorted(set(map(tuple, e["p"])))
        if len(points) < 3:
            continue
        x, y = zip(*points)
        x0, y0, x1, y1 = min(x), min(y), max(x), max(y)
        if max(x1 - x0, y1 - y0) * scale < C.STRAY_SHEET_M:
            continue
        owners = [s["id"] for s in sheets if x0 <= s["bbox"][0] <= s["bbox"][2] <= x1
                  and y0 <= s["bbox"][1] <= s["bbox"][3] <= y1]
        if len(owners) == 1:
            found[owners[0]].append((e["l"], points))
    return found


def _translation(a, b):
    return tuple(y - x for x, y in zip(a, b))


def _pattern_offsets(model, lo, hi, tolerance):
    """Match a unique pattern containing a valve box and non-collinear terminal/box positions."""
    points = defaultdict(lambda: defaultdict(set))
    for r in model["symbols"]:
        if r["sheet"] in (lo, hi) and r["kind"] in ("box", "term"):
            points[r["sheet"]][(r["kind"], r["n"])].add(tuple(r["c"]))
    low, high = points[lo], points[hi]
    shared = sorted(low.keys() & high.keys())
    # Restrict hypotheses to the boxes. Test all other points by spatial hashing.
    candidates = sorted({_translation(a, b) for k in shared if k[0] == "box" for a in low[k] for b in high[k]})
    cell = lambda p: (round(p[0] / tolerance), round(p[1] / tolerance))
    index = defaultdict(list)
    for key in shared:
        for pt in high[key]:
            index[key, cell(pt)].append(pt)

    def matches(key, pos):
        x, y = cell(pos)
        return any(dist(pos, p) <= tolerance for i in range(x - 1, x + 2)
                   for j in range(y - 1, y + 2) for p in index.get((key, (i, j)), ()))

    scores = defaultdict(list)
    for dx, dy in candidates:
        matched = sorted({(x, y) for k in shared for x, y in low[k] if matches(k, (x + dx, y + dy))})
        if len(matched) < 3:
            continue
        a, b = matched[0], matched[-1]
        if any(abs((x-a[0]) * (b[1]-a[1]) - (y-a[1]) * (b[0]-a[0])) > tolerance * dist(a, b)
               for x, y in matched[1:-1]):
            scores[len(matched)].append((dx, dy))
    return scores[max(scores)] if scores else []


def register(model, lo, hi):
    """Return one auditable translation, an explicitly inferred title offset, or a reason to abstain."""
    cache = model.setdefault("_registration", {})
    if (lo, hi) in cache:
        return cache[lo, hi]
    tolerance = C.NODE_TOL_M / model["scale"]
    frames = model.get("_outlines", {})
    offsets = []
    for la, a in frames.get(lo, ()):
        for lb, b in frames.get(hi, ()):
            if la == lb and len(a) == len(b):
                offset = _translation(a[0], b[0])
                if all(dist(_translation(p, q), offset) <= tolerance for p, q in zip(a, b)):
                    offsets.append(offset)
    features = _pattern_offsets(model, lo, hi, tolerance)
    basis = "matching enclosing outlines" if offsets else "matching valve and terminal pattern"
    if offsets:
        offsets.extend(features)
    else:
        offsets = features
    result = {"offset": None, "basis": "no independent registration", "inferred": False}
    if offsets:
        best = min(offsets)
        if all(dist(best, delta) <= tolerance for delta in offsets):
            result.update(offset=list(best), basis=basis)
        else:
            result.update(basis="conflicting floor registration offsets")
    else:
        titles = model.get("_title_points", {})
        if lo in titles and hi in titles:
            result.update(offset=list(_translation(titles[lo], titles[hi])), basis="title positions only", inferred=True)
    cache[lo, hi] = result
    return result
