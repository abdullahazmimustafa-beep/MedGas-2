"""Visual reading of a floor (engine 5.1): an engineering agent looks at the floor, Python checks what it says.

    res = read(state, out, exchange, recognised, project)       # {"status": "run" | "not run", "reason", "floors": {...}}

Adopted from the hybrid reading experiment of 2026-12-11 (owner's decision 16:13): only what improved on the
engineer's own drawings is used, and only as PROPOSALS the engineer confirms in the application:

  region kinds        corridor / room / stair-lift-shaft / toilet-wet / open area / outside / unknown, with status
                      and evidence: the corridors card pre-selects the regions read as corridor
  declared corridors  corridor areas that are no region of the Python reading (polygons in metres), checked here:
                      inside the building outline, not across walls, wide enough, not covering a room the same reading
                      names; shown on the corridors card, used only when the engineer confirms one
  riser               one point per floor, checked here (inside the building, on a free cell of a region); offered on the
                      riser card as a numbered option
  block identity      corrections for block handles that exist; shown first on the block cards with the reason
  doors / beds        recorded, NEVER used (the experiment found the agent's doors worse than Python's openings)

The request is built like the experiment's (Channel 1: the whole floor as a picture with the region ids; Channel 3: the
exact geometry in metres; Channel 2: zoom windows rendered from the DXF on request, as a tool the provider may call,
at most ``max_zoom_calls`` per floor, or a fixed set of tiles for a provider without tools). It goes through the
provider-neutral contract (agent/exchange.py ``ask_document``): cached by the request's hash, so a run with the same
drawing, settings and engine replays the same reply (a live provider itself is not deterministic). The reply is
validated against ``hybrid-floor-reading/1`` and the semantic checks below; one retry with the rejection reasons;
items still invalid are dropped. Settings and tolerances: config/visual.json (the experiment's validator, version 1).

Off (no provider, or the project's ``visual_reading`` false): ``{"status": "not run", "reason": ...}``, nothing else
changes.
"""
from __future__ import annotations

import base64
import hashlib
import io
import json
import math
from functools import lru_cache
from pathlib import Path

import numpy as np

TASK = "floor_reading"
SCHEMA_ID = "hybrid-floor-reading/1"
PROMPT_FILE = Path(__file__).resolve().parent.parent / "agent" / "prompts" / "floor-reading-1.1.md"
SCHEMA_FILE = Path(__file__).resolve().parent.parent / "agent" / "schema" / "hybrid-floor-reading-1.json"
FIXED_IS = ("not a medical-gas item", "plant or source equipment", "patient position", "shaft mark", "door")
ROOMISH = ("room", "toilet/wet")
PROTECTED = ("room", "toilet/wet", "stair/lift/shaft")
# the engine's own room kinds (understand/rooms.py): a corridor polygon never takes them, whatever a reply says
ENGINE_ROOM_KINDS = ("clinical", "non_clinical", "prohibited", "shaft", "source_room")
REGION_COLOUR = "#1f5fbf"
BLOCK_COLOUR = "#c2185b"


@lru_cache(maxsize=None)
def config():
    return json.loads((Path(__file__).resolve().parent.parent / "config" / "visual.json").read_text(encoding="utf-8"))


@lru_cache(maxsize=None)
def prompt():
    return PROMPT_FILE.read_text(encoding="utf-8")


@lru_cache(maxsize=None)
def schema():
    return json.loads(SCHEMA_FILE.read_text(encoding="utf-8"))


def enabled(project, provider):
    """(on, reason). The project's ``visual_reading`` (true / false) wins; otherwise on when a provider is configured."""
    v = (project or {}).get("visual_reading", config()["enabled"])
    if v is False or v == "off":
        return False, "visual reading switched off for this project"
    if provider is None:
        return False, "no engineering provider is configured (no API key): visual reading not run"
    return True, None


# ---- Channel 3: the floor's exact geometry, from the engine's own reading -------------------------------------------------

def _sha16(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()[:16]


def region_polygons(sp, rid_num, f, simplify_cells=0.5):
    """Outline of one region's cells in metres: [[exterior ring, *holes], ...] (row runs merged, simplified)."""
    from shapely import affinity
    from shapely.geometry import box
    from shapely.ops import unary_union
    m = sp.labels == rid_num
    rows = np.flatnonzero(m.any(axis=1))
    if not len(rows):
        return []
    cols = np.flatnonzero(m.any(axis=0))
    sub = m[rows[0]:rows[-1] + 1, cols[0]:cols[-1] + 1]
    boxes = []
    for r in range(sub.shape[0]):
        d_ = np.diff(np.concatenate([[0], sub[r].view(np.int8), [0]]))
        for c0, c1 in zip(np.flatnonzero(d_ == 1), np.flatnonzero(d_ == -1)):
            boxes.append(box(c0 + cols[0], r + rows[0], c1 + cols[0], r + rows[0] + 1))
    g = unary_union(boxes).simplify(simplify_cells)
    g = affinity.affine_transform(g, [sp.cell * f, 0, 0, sp.cell * f, sp.origin[0] * f, sp.origin[1] * f])
    out = []
    for p in (list(g.geoms) if g.geom_type == "MultiPolygon" else [g]):
        if p.is_empty or p.geom_type != "Polygon":
            continue
        out.append([[[round(x, 3), round(y, 3)] for x, y in p.exterior.coords]] +
                   [[[round(x, 3), round(y, 3)] for x, y in h.coords] for h in p.interiors])
    return out


def _thin_ring(ring, max_points):
    if len(ring) <= max_points:
        return ring
    step = len(ring) / max_points
    out = [ring[int(i * step)] for i in range(max_points)]
    return out + [out[0]] if out[0] != out[-1] else out


def floor_geometry(state, fl, recognised, lib, analysis, drawing_sha16):
    """(geometry for the request, drawing cache for the pictures, raster for validation) of one plan floor."""
    from . import corridors as CO
    from .rooms import symbol_role
    from .classify import PATIENT_ROLES
    from .. import answers as AN
    cfg = config()["request"]
    f = state["f"]
    d = state["drawing"]
    sp = state["spaces"][fl.id]
    a = analysis[fl.id]
    prop = {p["region"]: p for p in a["corridors"]}
    M = lambda xy: [round(float(xy[0]) * f, 3), round(float(xy[1]) * f, 3)]
    BB = lambda b: [round(float(v) * f, 3) for v in b]
    in_box = lambda xy, bb: bb[0] <= xy[0] <= bb[2] and bb[1] <= xy[1] <= bb[3]
    regions, tiny = [], []
    simp = cfg["polygon_simplify_m"] / (sp.cell * f)
    for rid in sorted(sp.regions, key=lambda r: int(r[1:])):
        r = sp.regions[rid]
        if r.area_m2 < cfg["min_region_m2"]:
            tiny.append(rid)
            continue
        poly = region_polygons(sp, int(rid[1:]), f, simplify_cells=max(0.5, simp))
        poly = [[_thin_ring(ring, cfg["polygon_max_points"]) for ring in p] for p in poly]
        p = prop.get(rid)
        acc = a["access"].get(rid)
        regions.append({
            "id": rid, "engine_kind": r.kind, "texts": [t for _, t in r.labels], "department": r.department,
            "area_m2": round(float(r.area_m2), 2), "centroid_m": M(r.centroid), "bbox_m": BB(r.bbox),
            "polygon_m": poly,
            "engine_corridor": {"proposal": ("proposed" if p["proposal"] == "corridor" else "possible") if p else "no",
                                "evidence": p["evidence"] if p else []},
            "engine_access": acc["state"] if acc else None,
            "signature": AN.signature_of(r, fl.name, f)})
    openings = [{"id": o["id"], "a": o["a"], "b": o["b"], "xy_m": M(o["xy"]), "width_m": o["width_m"], "kind": o["kind"],
                 "evidence": o["evidence"]} for o in a["openings"]]
    rec_by_handle = {}
    for r in recognised:
        rec_by_handle.setdefault(r["handle"], r)

    def legend_of(rr):
        if rr is None:
            return None
        return {"block": rr["block"], "evidence": rr["evidence"], "role": lib.by_name[rr["block"]]["role"] if rr["block"] else None,
                "question": (rr["question"] or {}).get("reason") if rr.get("question") else None,
                "candidates": list(rr.get("candidates") or []), "gas_clues": rr.get("gas_clues") or []}
    blocks, seen = [], set()
    for b in sorted(d.blocks, key=lambda b: (b.handle or b.id)):
        if not in_box(b.centre, fl.bbox):
            continue
        rr = rec_by_handle.get(b.handle)
        seen.add(b.handle)
        cls = state["classes"].get(b.family)
        blocks.append({"handle": b.handle, "name": b.name, "layer": b.layer, "depth": b.depth, "centre_m": M(b.centre), "bbox_m": BB(b.bbox),
                       "engine_symbol_role": symbol_role(b.family) or (cls.role if cls else None), "legend": legend_of(rr)})
    for r in recognised:                                    # GROUPs and nested inserts the extraction does not list
        if r["handle"] in seen:
            continue
        c = ((r["bbox"][0] + r["bbox"][2]) / 2, (r["bbox"][1] + r["bbox"][3]) / 2)
        if not in_box(c, fl.bbox):
            continue
        seen.add(r["handle"])
        blocks.append({"handle": r["handle"], "name": r["name"], "layer": r.get("layer"), "depth": r.get("depth"), "centre_m": M(c),
                       "bbox_m": BB(r["bbox"]), "engine_symbol_role": None, "legend": legend_of(r)})
    beds = [{"id": x.id, "type": x.position_type, "head_point_m": M(x.xy), "region": x.region, "room_label": x.room_label,
             "status": x.status, "blocks": [rp.get("handle") for rp in x.representations]}
            for x in state["demands"] if x.floor == fl.id and x.position_type in PATIENT_ROLES]
    shafts = {"regions": [r["id"] for r in regions if r["engine_kind"] == "shaft"],
              "crossed_boxes_m": [BB(xm) for xm in sorted(set(getattr(sp, "xmarks", None) or [])) if in_box(((xm[0] + xm[2]) / 2, (xm[1] + xm[3]) / 2), fl.bbox)],
              "legend_shaft_marks": [b["handle"] for b in blocks if (b["legend"] or {}).get("role") == "shaft_mark"]}
    room_ids = {t.id for t in sp.room_texts}
    texts = []
    for t in sorted(d.texts, key=lambda t: (round(t.x, 4), round(t.y, 4), t.id)):
        s = t.text.replace("\n", " ").strip()
        if not s or len(s) > cfg["text_max_chars"] or not in_box((t.x, t.y), fl.bbox):
            continue
        g = sp.region_at(t.x, t.y)
        texts.append({"text": s, "xy_m": M((t.x, t.y)), "height_m": round(float(t.height or 0) * f, 3), "layer": t.layer,
                      "room_text": t.id in room_ids, "region": g.id if g else None})
    # shortened lists for the request: what matters for the reading first, the count of what was left out is stated
    limits = {}
    keep_b = [b for b in blocks if b["legend"] and (b["legend"]["block"] or b["legend"]["question"] or b["legend"]["gas_clues"])
              or b["engine_symbol_role"]]
    rest_b = [b for b in blocks if b not in keep_b]
    if len(blocks) > cfg["max_blocks"]:
        sel = (keep_b + rest_b)[:cfg["max_blocks"]]
        limits["blocks"] = {"listed": len(sel), "on_floor": len(blocks),
                            "rule": "blocks the legend or the engine's vocabulary recognises first, then the others by handle"}
        blocks_req = sel
    else:
        blocks_req = blocks
    if len(texts) > cfg["max_texts"]:
        sel = [t for t in texts if t["room_text"]] + [t for t in texts if not t["room_text"]]
        texts_req = sel[:cfg["max_texts"]]
        limits["texts"] = {"listed": len(texts_req), "on_floor": len(texts), "rule": "room texts first, then the others by position"}
    else:
        texts_req = texts
    geom = {"format": "hybrid-geometry/1", "drawing_sha16": drawing_sha16, "metres_per_unit": f,
            "units": "metres (drawing coordinates x metres_per_unit)",
            "floor": {"id": fl.id, "name": fl.name, "bbox_m": BB(fl.bbox), "area_m2": round(float(fl.area_m2), 1)},
            "raster_cell_m": round(sp.cell * f, 4),
            "counts": {"regions": len(regions), "tiny_regions_below_1m2": len(tiny), "openings": len(openings), "blocks": len(blocks),
                       "beds": len(beds), "texts": len(texts),
                       "engine_corridors": {k: sum(1 for r in regions if r["engine_corridor"]["proposal"] == k) for k in ("proposed", "possible", "no")}},
            "limits": limits, "regions": regions, "tiny_regions": tiny, "openings": openings, "blocks": blocks_req, "beds": beds,
            "shafts": shafts, "texts": texts_req}
    cache = draw_cache(state, fl, regions, blocks)
    raster = {"origin_m": [sp.origin[0] * f, sp.origin[1] * f], "cell_m": sp.cell * f, "labels": sp.labels.astype(np.int32),
              "barrier": sp.barrier, "structure": sp.structure, "inside": sp.inside}
    return geom, cache, raster, {b["handle"] for b in blocks}


def draw_cache(state, fl, regions, blocks):
    """What the pictures draw, in metres: the floor's line work, hatches, texts, blocks and region outlines."""
    f = state["f"]
    d = state["drawing"]
    x0, y0, x1, y1 = fl.bbox
    pad = 5.0 / f
    S = np.array([s[:4] for s in d.segments], float) if d.segments else np.zeros((0, 4))
    m = (np.maximum(S[:, 0], S[:, 2]) >= x0 - pad) & (np.minimum(S[:, 0], S[:, 2]) <= x1 + pad) & \
        (np.maximum(S[:, 1], S[:, 3]) >= y0 - pad) & (np.minimum(S[:, 1], S[:, 3]) <= y1 + pad)
    hatches = []
    for h in d.hatches:
        ring = h[2]
        if not ring:
            continue
        xs = [p[0] for p in ring]; ys = [p[1] for p in ring]
        if max(xs) < x0 - pad or min(xs) > x1 + pad or max(ys) < y0 - pad or min(ys) > y1 + pad:
            continue
        hatches.append((h[1], np.array(ring, float) * f))
    texts = [(t.x * f, t.y * f, t.text.replace("\n", " "), float(t.height or 0) * f) for t in d.texts
             if x0 - pad <= t.x <= x1 + pad and y0 - pad <= t.y <= y1 + pad and t.text.strip()]
    return {"floor": fl.id, "name": fl.name, "bbox_m": [v * f for v in fl.bbox], "segments": S[m] * f, "hatches": hatches, "texts": texts,
            "blocks": [(b["handle"], b["name"], b["bbox_m"], bool(b["legend"] and b["legend"]["block"])) for b in blocks],
            "regions": [(r["id"], r["centroid_m"], r["area_m2"], r["polygon_m"]) for r in regions]}


# ---- Channels 1 and 2: pictures -------------------------------------------------------------------------------------

def _nice(v):
    for s in (1, 2, 5, 10, 20, 25, 50, 100, 200, 500):
        if s >= v:
            return s
    return 1000


def draw(cache, window, width_px=2000, handles=None, title=None, max_height_px=None):
    """(PNG bytes, world-to-pixel transform) of ``window`` (x0, y0, x1, y1 in metres). ``handles``: None = shown when the
    window is at most ``handles_max_window_m`` wide. Deterministic for the same cache, window and size."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.collections import LineCollection, PolyCollection
    from matplotlib.patches import Rectangle
    x0, y0, x1, y1 = window
    w, h = max(x1 - x0, 1e-6), max(y1 - y0, 1e-6)
    W = int(width_px)
    H = int(round(W * h / w))
    if max_height_px and H > max_height_px:
        H = int(max_height_px); W = int(round(H * w / h))
    margin, dpi = 60, 100
    fig = plt.figure(figsize=((W + 2 * margin) / dpi, (H + 2 * margin) / dpi), dpi=dpi)
    ax = fig.add_axes([margin / (W + 2 * margin), margin / (H + 2 * margin), W / (W + 2 * margin), H / (H + 2 * margin)])
    ax.set_xlim(x0, x1); ax.set_ylim(y0, y1); ax.set_aspect("equal", adjustable="box")
    ppm = W / w
    S = cache["segments"]
    if len(S):
        m = (np.maximum(S[:, 0], S[:, 2]) >= x0) & (np.minimum(S[:, 0], S[:, 2]) <= x1) & (np.maximum(S[:, 1], S[:, 3]) >= y0) & (np.minimum(S[:, 1], S[:, 3]) <= y1)
        S = S[m]
    hp = [(p, r) for p, r in cache["hatches"] if not (r[:, 0].max() < x0 or r[:, 0].min() > x1 or r[:, 1].max() < y0 or r[:, 1].min() > y1)]
    solid = [r for p, r in hp if str(p).upper() == "SOLID"]
    other = [r for p, r in hp if str(p).upper() != "SOLID"]
    if solid:
        ax.add_collection(PolyCollection(solid, facecolors="#9e9e9e", edgecolors="none", alpha=0.55, zorder=1))
    if other:
        ax.add_collection(PolyCollection(other, facecolors="#d7ccc8", edgecolors="#a1887f", linewidths=0.3, alpha=0.45, zorder=1))
    if len(S):
        ax.add_collection(LineCollection(S.reshape(-1, 2, 2), colors="#202020", linewidths=0.35 if ppm < 40 else 0.6, zorder=2))
    for x, y, t, th in cache["texts"]:
        if not (x0 <= x <= x1 and y0 <= y <= y1):
            continue
        px = th * ppm
        if px < 4:
            continue
        ax.text(x, y, t, fontsize=min(px, 40) * 0.72, color="#2e7d32", zorder=3, clip_on=True, va="bottom", ha="left")
    from shapely.geometry import Point, Polygon
    fs = 9 if ppm < 40 else 12
    for rid, c, area, polys in cache["regions"]:
        if not polys:
            continue
        p = c
        try:
            shp = [Polygon(pp[0], pp[1:]) for pp in polys]
            if not any(g.contains(Point(c)) for g in shp):
                rp = max(shp, key=lambda g: g.area).representative_point(); p = (rp.x, rp.y)
        except Exception:
            pass
        if not (x0 <= p[0] <= x1 and y0 <= p[1] <= y1):
            continue
        if ppm >= 25:
            for pp in polys:
                r = np.array(pp[0])
                ax.plot(r[:, 0], r[:, 1], color=REGION_COLOUR, linewidth=0.6, linestyle=(0, (3, 3)), alpha=0.6, zorder=4)
        ax.text(p[0], p[1], rid, fontsize=fs, color=REGION_COLOUR, ha="center", va="center", zorder=6,
                bbox=dict(boxstyle="round,pad=0.1", facecolor="white", edgecolor="none", alpha=0.75))
    show_h = handles if handles is not None else (w <= config()["handles_max_window_m"])
    if show_h:
        for hd, name, bb, legend in cache["blocks"]:
            if bb[2] < x0 or bb[0] > x1 or bb[3] < y0 or bb[1] > y1:
                continue
            if (bb[2] - bb[0]) > 0.8 * w and (bb[3] - bb[1]) > 0.8 * h:
                continue
            ax.add_patch(Rectangle((bb[0], bb[1]), bb[2] - bb[0], bb[3] - bb[1], fill=False, edgecolor=BLOCK_COLOUR,
                                   linewidth=1.2 if legend else 0.6, linestyle="-" if legend else ":", zorder=5))
            ax.text(bb[0], bb[3], hd, fontsize=7, color=BLOCK_COLOUR, va="bottom", ha="left", zorder=6, clip_on=True)
    step = _nice(w / 12)
    ax.set_xticks(np.arange(np.ceil(x0 / step) * step, x1 + 1e-9, step))
    ax.set_yticks(np.arange(np.ceil(y0 / step) * step, y1 + 1e-9, _nice(h / 12) if h > w * 1.5 else step))
    ax.tick_params(labelsize=8, top=True, right=True, labeltop=True, labelright=True)
    ax.grid(True, color="#bbbbbb", linewidth=0.3, alpha=0.5)
    sb = _nice(w / 8)
    bx, by = x0 + 0.02 * w, y0 + 0.02 * h
    ax.plot([bx, bx + sb], [by, by], color="black", linewidth=3, zorder=7)
    ax.text(bx + sb / 2, by + 0.01 * h, f"{sb:g} m", ha="center", va="bottom", fontsize=10, zorder=7, bbox=dict(facecolor="white", edgecolor="none", alpha=0.8))
    if title:
        fig.text(0.5, 1 - 12 / (H + 2 * margin), title, ha="center", va="top", fontsize=10)
    buf = io.BytesIO()
    fig.savefig(buf, dpi=dpi, format="png", metadata={"Software": None})
    Wf, Hf = fig.canvas.get_width_height()
    (X0, Y0), (X1, Y1) = ax.transData.transform([(x0, y0), (x1, y1)])
    sx = (x1 - x0) / max(X1 - X0, 1e-12); sy = (y1 - y0) / max(Y1 - Y0, 1e-12)
    plt.close(fig)
    tr = {"format": "hybrid-picture-transform/1", "width_px": int(Wf), "height_px": int(Hf), "unit": "metre",
          "origin_m": [x0 - X0 * sx, y0 + (Hf - Y0) * sy], "metres_per_px": [sx, sy], "flip_y": True, "window_m": [x0, y0, x1, y1],
          "how": "pixel (px, py) from the top-left corner -> x = origin_m[0] + px * metres_per_px[0], y = origin_m[1] - py * metres_per_px[1]"}
    return buf.getvalue(), tr


def image_item(png, transform=None):
    it = {"media_type": "image/png", "sha256": hashlib.sha256(png).hexdigest(), "data_base64": base64.b64encode(png).decode("ascii")}
    if transform is not None:
        it["transform"] = transform
    return it


def floor_window(cache):
    x0, y0, x1, y1 = cache["bbox_m"]
    pad = 0.02 * max(x1 - x0, y1 - y0)
    return (x0 - pad, y0 - pad, x1 + pad, y1 + pad)


def tiles(cache, cols, rows, px):
    """The floor cut into cols x rows windows (each a little larger than its share, so nothing falls between)."""
    x0, y0, x1, y1 = floor_window(cache)
    w, h = (x1 - x0) / cols, (y1 - y0) / rows
    out = []
    for j in range(rows):
        for i in range(cols):
            win = (x0 + i * w - 0.05 * w, y1 - (j + 1) * h - 0.05 * h, x0 + (i + 1) * w + 0.05 * w, y1 - j * h + 0.05 * h)
            png, tr = draw(cache, win, width_px=px, max_height_px=px)
            out.append({"id": f"T{j * cols + i + 1}", "window_m": [round(v, 3) for v in win], "picture": image_item(png, tr)})
    return out


def zoom_tool(cache, budget):
    """The zoom tool a provider may call: {"name", "description", "input_schema", "run(args) -> (png | None, text)"}."""
    state = {"used": 0}
    lim = config()

    def run(args):
        if state["used"] >= budget:
            return None, f"zoom limit reached ({budget} calls for this floor): answer with what you have"
        try:
            x0, x1 = sorted((float(args["x0"]), float(args["x1"]))); y0, y1 = sorted((float(args["y0"]), float(args["y1"])))
        except (KeyError, TypeError, ValueError):
            return None, "zoom needs numbers x0, y0, x1, y1 (metres)"
        if x1 - x0 < lim["zoom_min_m"] or y1 - y0 < lim["zoom_min_m"]:
            return None, f"window smaller than {lim['zoom_min_m']} m"
        state["used"] += 1
        png, tr = draw(cache, (x0, y0, x1, y1), width_px=lim["zoom_px"], max_height_px=lim["zoom_px"],
                       title=f"{cache['name']} ({cache['floor']}) window x {x0:g}..{x1:g} m, y {y0:g}..{y1:g} m")
        return png, json.dumps({"window_m": [x0, y0, x1, y1], "transform": tr, "calls_left": budget - state["used"]})
    return {"name": "zoom", "description": "Render a window of this floor at full detail from the DXF (metres). "
                                           f"At most {budget} calls for this floor.",
            "input_schema": {"type": "object", "required": ["x0", "y0", "x1", "y1"],
                             "properties": {k: {"type": "number"} for k in ("x0", "y0", "x1", "y1")}},
            "run": run, "used": lambda: state["used"]}


# ---- validation (the experiment's validator, version 1, moved into the engine) ----------------------------------------

def _shapes(geom):
    from shapely.geometry import Polygon
    from shapely.ops import unary_union
    out = {}
    for r in geom["regions"]:
        ps = [Polygon(p[0], p[1:]).buffer(0) for p in r["polygon_m"] if len(p[0]) >= 3]
        out[r["id"]] = unary_union(ps) if ps else None
    return out


def _building(R, outside_ids):
    from scipy import ndimage
    lab = R["labels"]
    occ = R["inside"] | ((lab > 0) & ~np.isin(lab, outside_ids))
    grow = max(1, int(round(0.5 / R["cell_m"])))
    return ndimage.binary_dilation(ndimage.binary_fill_holes(occ), iterations=grow)


def cells_of(poly, R):
    """Boolean raster mask of the cells whose centres lie in ``poly`` (metres)."""
    from shapely import contains_xy
    o, c = R["origin_m"], R["cell_m"]
    ny, nx = R["labels"].shape
    x0, y0, x1, y1 = poly.bounds
    c0, c1 = max(0, int((x0 - o[0]) / c)), min(nx, int((x1 - o[0]) / c) + 1)
    r0, r1 = max(0, int((y0 - o[1]) / c)), min(ny, int((y1 - o[1]) / c) + 1)
    m = np.zeros((ny, nx), bool)
    if c1 <= c0 or r1 <= r0:
        return m
    xs = o[0] + (np.arange(c0, c1) + 0.5) * c; ys = o[1] + (np.arange(r0, r1) + 0.5) * c
    X, Y = np.meshgrid(xs, ys)
    m[r0:r1, c0:c1] = contains_xy(poly, X, Y)
    return m


def room_overlap(g, shp, kinds, engine_kinds):
    """The reason a corridor polygon ``g`` is refused for covering rooms, or None. A room is a region the reply labels
    room / toilet / stair, or one the engine reads as a room kind (ENGINE_ROOM_KINDS) whatever the reply says; the
    polygon may overlap one by at most ``declared_room_overlap`` (2.0 m2 and 15 % of the room: a polygon drawn on the wall
    faces touches the rooms beside it)."""
    a_max, share = config()["validation"]["declared_room_overlap"]
    eaten = []
    for rid in sorted(shp, key=lambda r: int(r[1:])):
        kd, ek = kinds.get(rid), engine_kinds.get(rid)
        if not (kd in PROTECTED or ek in ENGINE_ROOM_KINDS) or shp[rid] is None or not shp[rid].intersects(g):
            continue
        ov = shp[rid].intersection(g).area
        if ov > a_max or ov > share * shp[rid].area:
            who = f"this answer labels {kd}" if kd in PROTECTED else f"the engine reads as {ek}"
            eaten.append(f"{rid} ({who}, {ov:.1f} m2 = {ov / shp[rid].area:.0%})")
    return ("it covers rooms: " + ", ".join(eaten[:8])) if eaten else None


def wall_crossing(g, R):
    """Coordinator's rule (5.1 review, fix 2 revised): a corridor polygon may not cross a drawn wall. The engine's own wall
    reading (wall and structure cells of the raster) inside the polygon shrunk by ``wall_cross_tol_m`` (its edges lie
    on the wall faces) is grouped into connected pieces; a piece longer than ``wall_cross_max_m`` is a wall across the
    polygon: "crosses the wall at (x, y)" (the piece's middle, metres). Both values provisional (config/visual.json)."""
    from scipy import ndimage
    V = config()["validation"]
    inner = g.buffer(-V["wall_cross_tol_m"])
    if inner.is_empty:
        return None
    mi = cells_of(inner, R)
    w = mi & (R["barrier"] | R["structure"])
    if not w.any():
        return None
    lab, n = ndimage.label(w, structure=np.ones((3, 3), int))
    c = R["cell_m"]
    best = None
    for k, sl in enumerate(ndimage.find_objects(lab), 1):
        ext = max(sl[0].stop - sl[0].start, sl[1].stop - sl[1].start) * c
        if best is None or ext > best[0]:
            rr, cc = np.nonzero(lab[sl] == k)
            best = (ext, R["origin_m"][0] + (cc.mean() + sl[1].start + 0.5) * c, R["origin_m"][1] + (rr.mean() + sl[0].start + 0.5) * c)
    if best[0] > V["wall_cross_max_m"]:
        return f"crosses the wall at ({best[1]:.2f}, {best[2]:.2f}) m: a wall {best[0]:.1f} m long lies inside it (max {V['wall_cross_max_m']:g} m)"
    return None


def engine_room_overlaps(g, shp, regions):
    """The regions the engine reads as a room kind that the polygon overlaps by more than the small tolerance: never a
    refusal (a corridor the reading merged with rooms is such a region), a warning shown on the card; the polygon is then
    never pre-selected. [{"region", "kind", "name", "m2"}]"""
    a_max, share = config()["validation"]["declared_room_overlap"]
    out = []
    for rid in sorted(shp, key=lambda r: int(r[1:])):
        r = regions.get(rid) or {}
        if r.get("engine_kind") not in ENGINE_ROOM_KINDS or shp[rid] is None or not shp[rid].intersects(g):
            continue
        ov = shp[rid].intersection(g).area
        if ov > a_max or ov > share * shp[rid].area:
            out.append({"region": rid, "kind": r["engine_kind"], "name": " ".join(r.get("texts") or []) or rid, "m2": round(ov, 1)})
    return out


def declared_polygon(d):
    from shapely.geometry import LineString, Polygon
    if d.get("polygon_m"):
        return Polygon(d["polygon_m"]).buffer(0)
    return LineString(d["centreline_m"]).buffer(d["width_m"] / 2, cap_style="flat", join_style="mitre")


def validate(geom, R, ans, legend_names, handles=None):
    """(accepted, report). ``geom``: the request's geometry; ``R``: the floor's raster in metres; ``ans``: the reply."""
    import jsonschema
    from shapely.geometry import Point
    V = config()["validation"]
    rep = {"format": "hybrid-validation/1", "tolerances": V, "rejected": [], "warnings": [], "accepted_counts": {}}

    def rej(sec, i, why, item=None):
        rep["rejected"].append({"section": sec, "index": i, "reason": why,
                                "item": {k: item[k] for k in ("id", "room", "handle") if isinstance(item, dict) and k in item}})
    if not isinstance(ans, dict):
        rep["fatal"] = "the reply is not one JSON object"
        return None, rep
    v = jsonschema.Draft202012Validator(schema())
    bad, fatal = {}, []
    for e in v.iter_errors(ans):
        p = list(e.absolute_path)
        if len(p) >= 2 and isinstance(p[1], int):
            bad.setdefault((p[0], p[1]), []).append(e.message[:200])
        elif len(p) >= 1 and p[0] == "riser":
            bad.setdefault(("riser", 0), []).append(e.message[:200])
        else:
            fatal.append(f"{'/'.join(map(str, p)) or '(top)'}: {e.message[:200]}")
    if fatal:
        rep["fatal"] = "schema: " + "; ".join(fatal[:10])
        return None, rep
    if ans["drawing_sha16"] != geom["drawing_sha16"] or ans["floor"] != geom["floor"]["id"]:
        rep["fatal"] = f"answer is for drawing {ans['drawing_sha16']} floor {ans['floor']}, request is {geom['drawing_sha16']} {geom['floor']['id']}"
        return None, rep
    shp = _shapes(geom)
    handles = set(handles) if handles is not None else {b["handle"] for b in geom["blocks"]}
    acc = {"schema": ans["schema"], "drawing_sha16": ans["drawing_sha16"], "floor": ans["floor"]}
    kinds, regs = {}, []
    for i, r in enumerate(ans["regions"]):
        if ("regions", i) in bad:
            rej("regions", i, "schema: " + "; ".join(bad[("regions", i)]), r); continue
        if r["id"] not in shp:
            rej("regions", i, f"region {r['id']} is not in the geometry", r); continue
        if r["id"] in kinds:
            rej("regions", i, f"region {r['id']} labelled twice (first kept)", r); continue
        kinds[r["id"]] = r["kind"]; regs.append(r)
    acc["regions"] = regs
    missing = [x for x in shp if x not in kinds]
    rep["regions_missing"] = missing
    if missing:
        rep["warnings"].append(f"{len(missing)} region(s) of the geometry not labelled: {', '.join(missing[:40])}")
    outside_ids = [int(k[1:]) for k, kd in kinds.items() if kd == "outside"] + \
                  [int(r["id"][1:]) for r in geom["regions"] if r["engine_kind"] in ("outside", "exterior") and r["id"] not in kinds]
    bmask = _building(R, outside_ids)
    decl, dshape = [], {}
    a0, a1 = V["declared_area_m2"]
    for i, d in enumerate(ans["declared_corridors"]):
        if ("declared_corridors", i) in bad:
            rej("declared_corridors", i, "schema: " + "; ".join(bad[("declared_corridors", i)]), d); continue
        if d["id"] in dshape:
            rej("declared_corridors", i, f"declared id {d['id']} used twice", d); continue
        try:
            g = declared_polygon(d)
        except Exception as ex:                       # noqa: BLE001 - a geometry the reply cannot describe is rejected
            rej("declared_corridors", i, f"geometry not readable: {ex}", d); continue
        if g.is_empty or not g.is_valid:
            rej("declared_corridors", i, "polygon empty or invalid (self-crossing outline?)", d); continue
        area = g.area
        if not (a0 <= area <= a1):
            rej("declared_corridors", i, f"area {area:.1f} m2 outside {a0}..{a1} m2", d); continue
        width = 2 * area / g.length if g.length else 0
        if width < V["declared_min_width_m"]:
            rej("declared_corridors", i, f"mean width {width:.2f} m < {V['declared_min_width_m']} m", d); continue
        m = cells_of(g, R)
        n = int(m.sum())
        if n == 0:
            rej("declared_corridors", i, "outside the floor's grid", d); continue
        out_share = float((m & ~bmask).sum()) / n
        if out_share > V["declared_outside_max"]:
            rej("declared_corridors", i, f"{out_share:.0%} of it lies outside the building outline (max {V['declared_outside_max']:.0%})", d); continue
        inner = g.buffer(-V["declared_shrink_m"])
        mi = cells_of(inner, R) if not inner.is_empty else np.zeros_like(m)
        ni = int(mi.sum())
        wall_share = float((mi & (R["barrier"] | R["structure"])).sum()) / ni if ni else 0.0
        if wall_share > V["declared_wall_max"]:
            rej("declared_corridors", i, f"{wall_share:.0%} of its inside (shrunk {V['declared_shrink_m']} m) is wall or structure "
                                         f"(max {V['declared_wall_max']:.0%}): it crosses walls", d); continue
        why = wall_crossing(g, R)
        if why:
            rej("declared_corridors", i, why, d); continue
        why = room_overlap(g, shp, kinds, {})               # the rooms the reply itself names (experiment rule)
        if why:
            rej("declared_corridors", i, why, d); continue
        warn = engine_room_overlaps(g, shp, {r["id"]: r for r in geom["regions"]})
        dd = dict(d)
        dd["checked"] = {"area_m2": round(area, 2), "mean_width_m": round(width, 2), "outside_share": round(out_share, 3), "wall_share_inside": round(wall_share, 3)}
        ext = g.exterior if g.geom_type == "Polygon" else max(g.geoms, key=lambda q: q.area).exterior
        dd["polygon_checked_m"] = [[round(x, 3), round(y, 3)] for x, y in list(ext.coords)[:-1]]
        dd["overlaps_rooms"] = warn
        dshape[d["id"]] = g; decl.append(dd)
    acc["declared_corridors"] = decl
    doors = []
    for i, d in enumerate(ans["doors"]):
        if ("doors", i) in bad:
            rej("doors", i, "schema: " + "; ".join(bad[("doors", i)]), d); continue
        room = d["room"]
        if room not in shp:
            rej("doors", i, f"room {room} is not in the geometry", d); continue
        if kinds.get(room) not in ROOMISH:
            rej("doors", i, f"{room} is labelled {kinds.get(room)!r} in this answer, not room or toilet/wet", d); continue
        if d.get("none_found"):
            doors.append(d); continue
        to = d["opens_to"]
        p = Point(d["point_m"])
        other = shp.get(to) if to.startswith("R") else dshape.get(to) if to.startswith("D") else None
        if to != "outside" and other is None:
            rej("doors", i, f"opens_to {to} is not a region of the geometry nor an accepted declared corridor", d); continue
        if to == room:
            rej("doors", i, "opens_to is the room itself", d); continue
        dr = shp[room].distance(p) if shp[room] is not None else 1e9
        if dr > V["door_tol_m"]:
            rej("doors", i, f"point is {dr:.2f} m from room {room} (max {V['door_tol_m']} m)", d); continue
        if other is not None and other.distance(p) > V["door_tol_m"]:
            rej("doors", i, f"point is {other.distance(p):.2f} m from {to} (max {V['door_tol_m']} m): not on the boundary the two share", d); continue
        doors.append(d)
    acc["doors"] = doors
    beds = []
    for i, b in enumerate(ans["beds"]):
        if ("beds", i) in bad:
            rej("beds", i, "schema: " + "; ".join(bad[("beds", i)]), b); continue
        if b["room"] not in shp or shp[b["room"]] is None:
            rej("beds", i, f"room {b['room']} is not in the geometry", b); continue
        dist = shp[b["room"]].distance(Point(b["point_m"]))
        if dist > V["bed_tol_m"]:
            rej("beds", i, f"point is {dist:.2f} m outside room {b['room']} (max {V['bed_tol_m']} m)", b); continue
        if b.get("block_handle") and b["block_handle"] not in handles:
            rej("beds", i, f"block handle {b['block_handle']} is not in the geometry", b); continue
        beds.append(b)
    acc["beds"] = beds
    bc = []
    for i, b in enumerate(ans["block_corrections"]):
        if ("block_corrections", i) in bad:
            rej("block_corrections", i, "schema: " + "; ".join(bad[("block_corrections", i)]), b); continue
        if b["handle"] not in handles:
            rej("block_corrections", i, f"handle {b['handle']} is not in the geometry", b); continue
        if not (b["is"] in legend_names or b["is"] in FIXED_IS or b["is"].startswith("other: ")):
            rej("block_corrections", i, f"'is' = {b['is']!r} is no legend block name nor a fixed word", b); continue
        bc.append(b)
    acc["block_corrections"] = bc
    rs = ans["riser"]
    acc["riser"] = None
    if ("riser", 0) in bad:
        rej("riser", 0, "schema: " + "; ".join(bad[("riser", 0)]), rs)
    elif rs.get("point_m"):
        x, y = rs["point_m"]
        o, c = R["origin_m"], R["cell_m"]
        r_, c_ = int((y - o[1]) / c), int((x - o[0]) / c)
        ny, nx = R["labels"].shape
        if not (0 <= r_ < ny and 0 <= c_ < nx) or not bmask[r_, c_]:
            rej("riser", 0, "point outside the building outline of this floor", rs)
        elif R["barrier"][r_, c_] or R["structure"][r_, c_] or R["labels"][r_, c_] == 0:
            rej("riser", 0, "point on a wall or structure cell (give a point inside the shaft or the corridor beside it)", rs)
        elif rs.get("shaft_region") and rs["shaft_region"] not in shp:
            rej("riser", 0, f"shaft_region {rs['shaft_region']} is not in the geometry", rs)
        else:
            acc["riser"] = dict(rs, point_region=f"R{int(R['labels'][r_, c_])}")
    else:
        acc["riser"] = dict(rs)
    known = set(shp) | set(dshape) | handles
    for sec in ("conflicts", "review"):
        acc[sec] = ans[sec]
        for it in ans[sec]:
            unk = [a for a in it["about"] if a not in known]
            if unk:
                rep["warnings"].append(f"{sec}: references not in the geometry: {unk[:5]}")
    rep["accepted_counts"] = {k: (len(acc[k]) if isinstance(acc[k], list) else int(acc[k] is not None))
                              for k in ("regions", "declared_corridors", "doors", "beds", "block_corrections", "riser", "conflicts", "review")}
    rep["rejected_counts"] = {}
    for r in rep["rejected"]:
        rep["rejected_counts"][r["section"]] = rep["rejected_counts"].get(r["section"], 0) + 1
    return acc, rep


# ---- the stage ---------------------------------------------------------------------------------------------------------

def proposals_of(acc, geom, f):
    """What the cards may show, from the accepted items (drawing units where the engine's cards work in them)."""
    st = config()["corridor_statuses"]
    regions = {r["id"]: {"kind": r["kind"], "status": r["status"], "evidence": r["evidence"], "room_name": r.get("room_name")} for r in acc["regions"]}
    declared = [{"id": d["id"], "polygon_m": d["polygon_checked_m"], "status": d["status"], "evidence": d["evidence"],
                 "overlaps_regions": d.get("overlaps_regions") or [], "checked": d["checked"], "overlaps_rooms": d.get("overlaps_rooms") or [],
                 "preselect": d["status"] in st and not d.get("overlaps_rooms")}
                for d in acc["declared_corridors"]]
    rs = acc.get("riser")
    riser = None
    if rs and rs.get("point_m"):
        riser = {"point_m": rs["point_m"], "point": [rs["point_m"][0] / f, rs["point_m"][1] / f], "status": rs["status"],
                 "evidence": rs["evidence"], "shaft_region": rs.get("shaft_region"), "point_region": rs.get("point_region")}
    elif rs:
        riser = {"point_m": None, "status": rs["status"], "evidence": rs["evidence"]}
    return {"regions": regions, "corridors": sorted((k for k, v in regions.items() if v["kind"] == "corridor" and v["status"] in st), key=lambda r: int(r[1:])),
            "declared_corridors": declared, "riser": riser, "block_corrections": acc["block_corrections"],
            "recorded_not_used": {"doors": len(acc["doors"]), "beds": len(acc["beds"]),
                                  "why": "doors and beds of the visual reading are recorded only: Python's reading is used (experiment of 2026-12-11)"},
            "conflicts": acc["conflicts"], "review": acc["review"]}


def read(state, out, exchange, recognised, project=None, arch=None, lib=None, floors=None):
    """Run the visual reading on every plan floor (or ``floors``). Writes ``visual/<floor>/`` (request without image
    payloads, validation report, accepted items) and ``visual-reading.json``. Returns the stage result."""
    from ..legend import library
    from . import corridors as CO
    out = Path(out)
    provider = getattr(exchange, "provider", None)
    on, why = enabled(project, provider)
    has_cache = exchange is not None and bool(getattr(exchange, "cache", None))
    if not on and not ((project or {}).get("visual_reading") is True and has_cache):
        res = {"status": "not run", "reason": why, "floors": {}}
        _dump(out / "visual-reading.json", res)
        return res
    lib = lib or library.load()
    names = [b["name"] for b in lib.blocks]
    sha = _sha16(arch) if arch else hashlib.sha256(json.dumps(sorted(str(s[:4]) for s in state["drawing"].segments[:2000])).encode()).hexdigest()[:16]
    A = CO.analyse(state, None)
    cfg = config()
    res = {"status": "run", "reason": None, "prompt": PROMPT_FILE.name, "schema": SCHEMA_ID, "floors": {}, "cost": {}, "items": []}
    f = state["f"]
    for fl in state["floors"]:
        if fl.auxiliary or fl.id not in state["spaces"] or (floors and fl.id not in floors):
            continue
        geom, cache, raster, handles = floor_geometry(state, fl, recognised, lib, A, sha)
        png, tr = draw(cache, floor_window(cache), width_px=cfg["picture_px"], max_height_px=cfg["picture_px"],
                       title=f"{fl.name} ({fl.id}) - whole floor, metres; blue = region ids")
        tool = zoom_tool(cache, cfg["max_zoom_calls"])
        uses_tools = bool(getattr(provider, "supports_tools", False))
        request = {"schema": SCHEMA_ID, "drawing_sha16": sha, "floor": {"id": fl.id, "name": fl.name},
                   "answer_must_carry": {"drawing_sha16": sha, "floor": fl.id},
                   "picture": image_item(png, tr), "geometry": geom, "legend_blocks": names,
                   "zoom": {"tool": "zoom", "max_calls": cfg["max_zoom_calls"]} if uses_tools or provider is None else None}
        if provider is not None and not uses_tools:
            request["tiles"] = tiles(cache, cfg["tiles"][0], cfg["tiles"][1], cfg["zoom_px"])

        def check(reply, geom=geom, raster=raster, handles=handles):
            return validate(geom, raster, reply, set(names), handles)
        try:
            got = exchange.ask_document(TASK, prompt(), request, check, tools=[tool] if uses_tools else None,
                                        key_of=cache_key(request, provider))
        except Exception as ex:                       # noqa: BLE001 - a provider failure never stops the run: this floor
            why = f"{type(ex).__name__}: {str(ex)[:300]}"  # goes on as without visual reading, and says so
            res["floors"][fl.id] = {"name": fl.name, "status": "failed", "reason": why}
            res["items"].append({"code": "L-VISUAL-FAILED", "level": "look", "floor": fl.name,
                                 "message": f"visual reading failed on floor {fl.name}: {why}. This floor is read as without visual reading."})
            continue
        fd = out / "visual" / fl.id
        slim = _slim(request)
        _dump(fd / "request.json", slim)
        _dump(fd / "validation.json", got.get("report"))
        if got.get("accepted") is None:
            reason = (got.get("report") or {}).get("fatal") or got.get("reason") or "no usable reply"
            res["floors"][fl.id] = {"name": fl.name, "status": got.get("status", "no reply"), "reason": reason,
                                  "attempts": got.get("attempts")}
            res["items"].append({"code": "L-VISUAL-FAILED", "level": "look", "floor": fl.name,
                                 "message": f"visual reading failed on floor {fl.name}: {reason}. This floor uses Python geometry only."})
            continue
        props = proposals_of(got["accepted"], geom, f)
        _dump(fd / "accepted.json", got["accepted"])
        res["floors"][fl.id] = dict(props, name=fl.name, status="read", source=got.get("source"), attempts=got.get("attempts"),
                                    provider=got.get("provider") or _label(provider), model=getattr(provider, "model", None),
                                    rejected=(got.get("report") or {}).get("rejected_counts", {}))
        res["cost"][fl.id] = {"zoom_calls": tool["used"]() if uses_tools else got.get("zoom_calls"), "usage": got.get("usage"),
                              "request_chars": len(json.dumps(slim, ensure_ascii=False)), "images": 1 + len(request.get("tiles") or [])}
    _dump(out / "visual-reading.json", res)
    return res


def _label(provider):
    return None if provider is None else str(getattr(provider, "label", type(provider).__name__))


def reading_identity(provider):
    """One identity for both a floor reply and the stage that could bypass the reply lookup."""
    from ..agent.providers import provider_identity
    from ..stagecache import digest, engine_identity
    return {"prompt": PROMPT_FILE.name, "prompt_sha": hashlib.sha256(prompt().encode()).hexdigest(),
            "provider": provider_identity(provider), "schema_sha": digest(schema()),
            "settings": digest(config()), "engine": engine_identity()}


def cache_key(request, provider):
    """Geometry and settings identify a reading regardless of transport-only tiles and picture encoding."""
    return {**reading_identity(provider), "schema": request["schema"], "drawing_sha16": request["drawing_sha16"],
            "floor": request["floor"], "geometry": request["geometry"], "legend_blocks": request["legend_blocks"]}


def _slim(request):
    """The request as written to disk: image payloads replaced by their hashes (the transport is never a release file)."""
    def walk(n):
        if isinstance(n, dict):
            return {k: ({kk: vv for kk, vv in v.items() if kk != "data_base64"} if isinstance(v, dict) and "data_base64" in v else walk(v)) for k, v in n.items()}
        if isinstance(n, list):
            return [walk(x) for x in n]
        return n
    return walk(request)


def _dump(path, obj):
    Path(path).parent.mkdir(parents=True, exist_ok=True)

    def default(o):
        if isinstance(o, np.integer):
            return int(o)
        if isinstance(o, np.floating):
            return float(o)
        if isinstance(o, (set, tuple)):
            return list(o)
        return str(o)
    Path(path).write_text(json.dumps(obj, indent=1, ensure_ascii=False, default=default), encoding="utf-8")


# ---- declared corridors as engine input (item 2) -------------------------------------------------------------------------

def check_stored(state, fid, g):
    """5.1 review: the validator's outside and wall checks (share of wall inside, and ``wall_crossing``) for a stored
    corridor polygon ``g`` (metres) against the CURRENT reading of floor ``fid``. The reason it fails, or None."""
    from scipy import ndimage
    V = config()["validation"]
    f = state["f"]
    sp = state["spaces"][fid]
    R = {"origin_m": [sp.origin[0] * f, sp.origin[1] * f], "cell_m": sp.cell * f, "labels": sp.labels, "barrier": sp.barrier,
         "structure": sp.structure, "inside": sp.inside}
    m = cells_of(g, R)
    n = int(m.sum())
    if n == 0:
        return "it lies outside the floor's grid"
    outside = [int(k[1:]) for k, r in sp.regions.items() if r.kind in ("outside", "exterior")]
    out_share = float((m & ~_building(R, outside)).sum()) / n
    if out_share > V["declared_outside_max"]:
        return f"{out_share:.0%} of it lies outside the building outline (max {V['declared_outside_max']:.0%})"
    inner = g.buffer(-V["declared_shrink_m"])
    mi = cells_of(inner, R) if not inner.is_empty else np.zeros_like(m)
    ni = int(mi.sum())
    wall = float((mi & (sp.barrier | sp.structure)).sum()) / ni if ni else 0.0
    if wall > V["declared_wall_max"]:
        return f"{wall:.0%} of its inside is wall or structure in the current reading (max {V['declared_wall_max']:.0%}): it crosses walls"
    return wall_crossing(g, R)                         # the same wall rule as a new reply (coordinator, fix 2 revised)


def carve_polygons(state, fid, polys, protect=()):
    """Make each confirmed corridor polygon a corridor region of floor ``fid``'s reading. ``polys``: [(id, shapely
    polygon in metres)]; ``protect``: region ids no polygon may take cells from (rooms, toilets, shafts the reading or the
    engineer names). Free cells only (no wall, no structure); line work inside the polygon shrunk by 0.3 m that is not
    never opened (5.1 review: a cell of the engine's wall reading stays a wall); the polygon's own edges (the corridor walls) stay walls.
    Regions that lost cells get their area recomputed and keep their centroid and box, so the engineer's answers about them
    (signatures: floor, centroid, label) still match; a region left with no cell is kept with area 0 for the same reason.
    Returns {polygon id: {"region": new region id, "cells": n, "opened": n}} (a polygon with no free cell is left out).
    Deterministic: polygons in the given order, new ids after the largest label."""
    from shapely import contains_xy
    from .rooms import Region
    f = state["f"]
    sp = state["spaces"][fid]
    lab = sp.labels
    ny, nx = lab.shape
    prot = [int(r[1:]) for r in protect]
    made, touched, made_ids = {}, set(), set()
    nxt = max([int(k[1:]) for k in sp.regions] + [int(lab.max())]) + 1
    shrink = config()["validation"]["declared_shrink_m"]
    for did, g in polys:
        x0, y0, x1, y1 = [v / f for v in g.bounds]
        c0, c1 = max(0, int((x0 - sp.origin[0]) / sp.cell)), min(nx, int((x1 - sp.origin[0]) / sp.cell) + 1)
        r0, r1 = max(0, int((y0 - sp.origin[1]) / sp.cell)), min(ny, int((y1 - sp.origin[1]) / sp.cell) + 1)
        if c1 <= c0 or r1 <= r0:
            continue
        xs = (sp.origin[0] + (np.arange(c0, c1) + 0.5) * sp.cell) * f
        ys = (sp.origin[1] + (np.arange(r0, r1) + 0.5) * sp.cell) * f
        X, Y = np.meshgrid(xs, ys)
        m = np.zeros((ny, nx), bool)
        m[r0:r1, c0:c1] = contains_xy(g, X, Y)
        opened = 0
        inner = g.buffer(-shrink)
        if not inner.is_empty:
            mi = np.zeros((ny, nx), bool)
            mi[r0:r1, c0:c1] = contains_xy(inner, X, Y)
            # coordinator's rule (fix 2 revised): carving never opens a cell of the engine's wall reading; the polygon
            # takes free cells only (a wall across it refuses it at validation: ``wall_crossing``)
            opened = 0
        m &= ~sp.barrier & ~sp.structure & ~np.isin(lab, prot)
        if not m.any():
            continue
        # a polygon drawn a little inside the wall faces leaves slivers of the regions it covers between itself and the
        # walls (and the doors in them): cells within ``declared_shrink_m`` outside it that belong to those same regions
        # (or to none) and are free join it; it never grows into a region it does not already cover
        outer = g.buffer(shrink)
        ox0, oy0, ox1, oy1 = [v / f for v in outer.bounds]
        oc0, oc1 = max(0, int((ox0 - sp.origin[0]) / sp.cell)), min(nx, int((ox1 - sp.origin[0]) / sp.cell) + 1)
        or0, or1 = max(0, int((oy0 - sp.origin[1]) / sp.cell)), min(ny, int((oy1 - sp.origin[1]) / sp.cell) + 1)
        OX, OY = np.meshgrid((sp.origin[0] + (np.arange(oc0, oc1) + 0.5) * sp.cell) * f, (sp.origin[1] + (np.arange(or0, or1) + 0.5) * sp.cell) * f)
        mo = np.zeros((ny, nx), bool)
        mo[or0:or1, oc0:oc1] = contains_xy(outer, OX, OY)
        covered = [int(v) for v in np.unique(lab[m]) if v > 0]
        m |= mo & ~sp.barrier & ~sp.structure & (np.isin(lab, covered) | (lab == 0) & sp.inside) & ~np.isin(lab, prot)
        touched |= {int(v) for v in np.unique(lab[m]) if v > 0}
        lab[m] = nxt
        rid = f"R{nxt}"
        sp.regions[rid] = Region(rid, fid, "circulation", [], None, f"declared corridor {did} confirmed by the engineer", 0.0, (0, 0, 0, 0), (0, 0),
                                 None, [f"corridor polygon {did} confirmed by the engineer (legend.corridor_polygons)"])
        made[did] = {"region": rid, "cells": int(m.sum()), "opened": opened}
        made_ids.add(nxt)
        touched.add(nxt)
        nxt += 1
    for k in sorted(touched):
        rid = f"R{k}"
        if rid not in sp.regions:                           # a label the reading keeps no region for (too small)
            continue
        rr, cc = np.nonzero(lab == k)
        reg = sp.regions[rid]
        if not len(rr):                                     # wholly taken by the polygon: kept with no cells, so the
            reg.area_m2 = 0.0                               # engineer's answer about it still matches (not an orphan)
            continue
        reg.area_m2 = float(len(rr) * (sp.cell * f) ** 2)
        if k in made_ids:                                   # the new region's own place; a region that lost cells keeps
            reg.centroid = (float(sp.origin[0] + (cc.mean() + 0.5) * sp.cell), float(sp.origin[1] + (rr.mean() + 0.5) * sp.cell))
            reg.bbox = (float(sp.origin[0] + cc.min() * sp.cell), float(sp.origin[1] + rr.min() * sp.cell),   # its centroid
                        float(sp.origin[0] + (cc.max() + 1) * sp.cell), float(sp.origin[1] + (rr.max() + 1) * sp.cell))  # (answers match it)
    sp.labels = lab
    return made
