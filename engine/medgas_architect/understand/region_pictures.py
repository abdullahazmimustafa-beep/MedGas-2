"""The picture task: "what kind of room is each numbered region?", asked of the agent with the plan's own line work.

    reqs = picture_requests(state, {floor_id: [region ids]}, out_dir)      # [(request, {ref: (floor, region)})]
    confident = apply_picture_answers(spaces, accepted, threshold, f=f)    # {(floor, region): answer}

``state`` is the dict ``understand`` keeps (``drawing``, ``f``, ``floors``, ``spaces``, ``classes``). One picture holds
at most ``regions_per_picture`` regions and its aspect ratio is at most ``max_tile_aspect``; pictures are cut by a
deterministic rule. The agent names kinds only; confident answers become region overrides ``by: "agent"`` through
``answers.apply_region_overrides`` (so an engineer's answer for the same region always wins). Thresholds live in
``config/questions.json``.
"""
from __future__ import annotations

import base64
import collections
import hashlib
import json
import re
from pathlib import Path

from .. import answers as AN

CONFIG = json.loads((Path(__file__).resolve().parent.parent / "config" / "questions.json").read_text(encoding="utf-8"))
KINDS = list(AN.DEPARTMENTS) + ["corridor", "prohibited", "non_clinical", "exterior", "unknown"]
TASK = "region_kind"
MARGIN_M = 2.0

PROMPT = (
    "You read part of a hospital floor plan for a medical gas design. The picture shows the plan's line work, the "
    "architect's texts in blue, and red ids on some rooms. For every item in the request (its id is the red id on the "
    "picture) say what kind of room it is, choosing exactly one allowed decision. A clinical kind (ward, treatment, "
    "radiology, critical, recovery, newborn, nicu, ldr, emergency, theatre) means patients there receive medical gases. "
    "corridor: corridors, lobbies, waiting halls. prohibited: toilets, showers, electrical rooms, kitchens, lifts, "
    "stairs, shafts. non_clinical: offices, stores, staff rooms and similar. exterior: outside the building, roofs, "
    "courtyards. Use unknown when neither the picture nor the item's table shows it; do not guess. "
    "The confidence is a number from 0 to 1. Return one JSON object in contract 1.0, items keyed by the id given in "
    "the request. Never return coordinates.")


def _cfg(name):
    return CONFIG[name]


# ---- tiles -----------------------------------------------------------------------------------------------------------

def _box(r):
    """(id, x0, y0, x1, y1) of a region given as (id, x, y) or (id, x0, y0, x1, y1)."""
    return (r[0], r[1], r[2], r[1], r[2]) if len(r) == 3 else tuple(r)


def _extent(rs, margin):
    return (min(r[1] for r in rs) - margin, min(r[2] for r in rs) - margin,
            max(r[3] for r in rs) + margin, max(r[4] for r in rs) + margin)


def _aspect(b):
    w, h = b[2] - b[0], b[3] - b[1]
    lo, hi = min(w, h), max(w, h)
    return 1.0 if hi <= 0 else (float("inf") if lo <= 0 else hi / lo)


def make_tiles(regions, max_regions=None, max_aspect=None, margin=0.0):
    """Split ``regions`` ((id, x, y) centres or (id, x0, y0, x1, y1) boxes) into tiles holding at most ``max_regions``
    regions whose bounding box, ``margin`` included, is at most ``max_aspect`` long side to short side. A tile of one
    region is final whatever its shape. Deterministic: the longer side is cut between the two halves of the regions
    ordered along it (ties by id), so every cut makes both parts smaller and the recursion ends.
    Returns [{"bbox": (x0, y0, x1, y1), "regions": [ids]}] in a stable order."""
    max_regions = max_regions or _cfg("regions_per_picture")
    max_aspect = max_aspect or _cfg("max_tile_aspect")
    rs = sorted((_box(r) for r in regions), key=lambda r: (r[1], r[2], str(r[0])))
    out = []

    def cut(part):
        b = _extent(part, margin)
        if len(part) == 1 or (len(part) <= max_regions and _aspect(b) <= max_aspect):
            out.append({"bbox": b, "regions": [r[0] for r in part]})
            return
        axis = 1 if (b[2] - b[0]) >= (b[3] - b[1]) else 2
        ordered = sorted(part, key=lambda r: (r[axis] + r[axis + 2], r[3 - axis] + r[5 - axis], str(r[0])))
        half = len(ordered) // 2
        cut(ordered[:half]); cut(ordered[half:])

    if rs:
        cut(rs)
    return out


# ---- picture ---------------------------------------------------------------------------------------------------------

def render(tile, drawing, space, f, out_png, *, margin_m=MARGIN_M, px=1568):
    """Grey line work of the tile area, room texts as drawn, and each asked region's id in red at its centre."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.collections import LineCollection

    ids = sorted(tile["regions"])
    m = margin_m / f
    x0, y0, x1, y1 = _extent([(i, *space.regions[i].bbox[:2], *space.regions[i].bbox[2:]) for i in ids], m)
    segs = [((s[0], s[1]), (s[2], s[3])) for s in drawing.segments
            if min(s[0], s[2]) <= x1 and max(s[0], s[2]) >= x0 and min(s[1], s[3]) <= y1 and max(s[1], s[3]) >= y0]
    w, h = x1 - x0, y1 - y0
    k = px / 100 / max(w, h, 1e-9)
    fig = plt.figure(figsize=(max(w * k, 0.5), max(h * k, 0.5)), dpi=100)
    ax = fig.add_axes([0, 0, 1, 1]); ax.set_xlim(x0, x1); ax.set_ylim(y0, y1); ax.set_aspect("equal"); ax.axis("off")
    ax.add_collection(LineCollection(segs, colors="#555555", linewidths=0.4))
    for t in drawing.texts:
        if x0 <= t.x <= x1 and y0 <= t.y <= y1 and t.owner is None and len(t.text) <= 40:
            ax.text(t.x, t.y, t.text.replace("\n", " "), fontsize=5, color="#1a3c8a")
    for i in ids:
        cx, cy = space.regions[i].centroid
        ax.text(cx, cy, i, fontsize=7, color="red", ha="center", va="center", fontweight="bold",
                bbox=dict(facecolor="white", edgecolor="red", linewidth=0.4, pad=0.6, alpha=0.85))
    fig.savefig(out_png, metadata={"Software": None}); plt.close(fig)
    return (x0, y0, x1, y1)


def _png_payload(path):
    data = Path(path).read_bytes()
    return {"media_type": "image/png", "sha256": hashlib.sha256(data).hexdigest(), "data_base64": base64.b64encode(data).decode()}


def symbols_in_regions(state, floor_id):
    """region id -> {role or 'other symbol': count} for top-level symbols whose centre lies in the region."""
    space, classes = state["spaces"][floor_id], state["classes"]
    out = collections.defaultdict(collections.Counter)
    for b in state["drawing"].blocks:
        if b.depth:
            continue
        r = space.region_at(b.obb[0], b.obb[1])
        if r is not None:
            c = classes.get(b.family)
            out[r.id][(c.role if c and c.role and c.status != "rejected" else None) or "other symbol"] += 1
    return out


def _safe(s):
    return re.sub(r"[^A-Za-z0-9_.-]+", "-", str(s)).strip("-") or "floor"


def picture_requests(state, region_ids_by_floor, out_dir, failures=None):
    """One request per picture: [(request, {ref: (floor, region)})]. Pictures are written to
    ``<out_dir>/<floor>-<nn>.png``. A floor with no regions to ask gives none. With ``failures`` (a list) a picture that
    cannot be drawn is recorded there as {"floor", "tile", "regions", "error"} and skipped; without it the error is raised."""
    d, f = state["drawing"], state["f"]
    out = []
    for floor_id in sorted(region_ids_by_floor):
        space = state["spaces"][floor_id]
        ids = sorted({i for i in region_ids_by_floor[floor_id] if i in space.regions})
        if not ids:
            continue
        syms = symbols_in_regions(state, floor_id)
        m = MARGIN_M / f
        tiles = make_tiles([(i, *space.regions[i].bbox) for i in ids], margin=m)
        Path(out_dir).mkdir(parents=True, exist_ok=True)
        for n, tile in enumerate(tiles):
            tid = f"{_safe(floor_id)}-{n:02d}"
            png = Path(out_dir) / f"{tid}.png"
            try:
                render(tile, d, space, f, png)
                payload = _png_payload(png)
            except Exception as exc:
                if failures is None:
                    raise
                failures.append({"floor": floor_id, "tile": tid, "regions": sorted(tile["regions"]),
                                 "error": f"{type(exc).__name__}: {str(exc)[:200]}"})
                continue
            items = [{"id": i, "area_m2": round(space.regions[i].area_m2, 1), "symbols_inside": dict(sorted(syms.get(i, {}).items()))}
                     for i in sorted(tile["regions"])]
            req = {"task": TASK, "id": tid, "allowed": list(KINDS), "items": items, "image": payload}
            out.append((req, {i: (floor_id, i) for i in tile["regions"]}))
    return out


# ---- answers ---------------------------------------------------------------------------------------------------------

def valid_answer(kind, confidence):
    """The checks every picture answer passes before use: an allowed kind and a number from 0 to 1 (not a bool)."""
    return kind in KINDS and isinstance(confidence, (int, float)) and not isinstance(confidence, bool) and 0 <= confidence <= 1


def is_confident(answer, threshold):
    return answer["kind"] != "unknown" and answer["confidence"] >= threshold


def apply_picture_answers(spaces, accepted, threshold, f, floor_names=None):
    """Apply the confident answers in ``accepted`` ({(floor, region): {"kind", "confidence", ...}}) to ``spaces`` as
    region overrides by the agent; return the answers applied. Weak answers and ``unknown`` change nothing.
    ``f`` is metres per drawing unit and has no default (a wrong one orphans the answers silently; the signature of each override is taken from the region itself)."""
    ov, applied = {}, {}
    for (floor, rid), a in sorted(accepted.items()):
        sp = spaces.get(floor)
        if sp is None or rid not in sp.regions or not is_confident(a, threshold):
            continue
        name = (floor_names or {}).get(floor)
        ov.setdefault(floor, {})[rid] = {"kind": a["kind"], "by": "agent", "signature": AN.signature_of(sp.regions[rid], name, f)}
        applied[(floor, rid)] = a
    if ov:
        AN.apply_region_overrides(spaces, ov, f, floor_names)
    return applied
