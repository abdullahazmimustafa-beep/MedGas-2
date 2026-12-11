"""Sheet frames and far-off entities (engine 5.0, design item 7).

    report = find_frames(drawing, f, answers=None)
    drawing2, report = clean(drawing, f, answers=None)      # a copy without frames and far-off entities

A frame or title block around a plan is not the building outline. A closed axis-parallel rectangle (both sides at
least MIN_SIDE_M) gets one verdict:

  frame      nothing of the plan is attached to it from inside (lines that touch it all lie in one strip along one
             edge: a title cell), no door stands on it, and the plan inside keeps at least CLEAR_M from every edge
  building   walls are attached to it on two or more edges (rooms hang on it), or it lies just outside a rectangle
             that is a building (the two faces of one wall), or it lies inside a building
  empty      nothing is drawn inside it
  uncertain  anything else: asked as a picture question (kind ``sheet_frame``); kept in the drawing until answered

Only rectangles with the verdict ``frame`` (or answered so by the engineer) are removed, with their title cells.
Frames drawn at an angle are not found (stated limit).

Far-off entities: a drawing can hold a few stray entities very far from the plans (level markers 1,559 km away made the
floor grid exhaust the memory). Items are grouped along x and y wherever a gap exceeds FAR_GAP_M; the group holding
most of the line work is the drawing; the others are left out and listed (never silently).

Thresholds, all provisional (no measured evidence yet; they live here with their reasons):
  MIN_SIDE_M 10    a sheet around a plan is larger than this on both sides
  TOL_M 0.05       ends that meet
  CLEAR_M 1.0      a frame stands clear of the plan; walls of one building lie closer together
  STRIP_SHARE 0.25 a title cell takes at most a quarter of the frame's depth
  DOUBLE_GAP_M 1.0 two rectangles this close are the two faces of one wall or a double frame
  DOOR_NEAR_M 0.6  a door symbol this near an edge stands on it
  FAR_GAP_M 1000   wider than any building (the engine's own MAX_BLOCK_M assumption)
  SHEET_SHARE 0.8  a removed frame holding at least this share of a floor's line work is that floor's sheet

A floor's sheet (``bound_floors``): the floor finder joins what lies within its closing distance, so a detail drawn just
outside a sheet frame (a plant layout above the sheet) joins the floor. The smallest removed frame that holds at least
SHEET_SHARE of the floor's line work (counted in occupied 1 m cells) is the floor's sheet; what the floor's region holds
outside it is a question for the engineer ("is this part of the floor?", with "not part of the floor" suggested). Only
his answer cuts the floor at the frame; unanswered, the floor stays as read. A small framed box beside a plan holds too
little of the plan and raises nothing.
"""
from __future__ import annotations

import copy
import re

import numpy as np

from .extract import conventions

MIN_SIDE_M = 10.0
TOL_M = 0.05
CLEAR_M = 1.0
STRIP_SHARE = 0.25
DOUBLE_GAP_M = 1.0
DOOR_NEAR_M = 0.6
FAR_GAP_M = 1000.0
ANSWER_MATCH_M = 0.5
SHEET_SHARE = 0.8
PIECE_M = 1.0


def _array(d):
    n = len(d.segments)
    return np.fromiter((v for s in d.segments for v in s[:4]), float, count=4 * n).reshape(n, 4)


def _merge(lines, tol):
    """lines: [(c, a, b)] (constant coordinate, span). Collinear touching or overlapping pieces become one.
    Pieces are grouped by their constant coordinate first (within ``tol`` of the group's first), then joined along the
    span inside a group only: two lines at almost the same coordinate with separate spans (the frame edges of two
    sheets side by side) stay two lines."""
    out, group = [], []

    def flush():
        cur = None
        for c, a, b in sorted(group, key=lambda l: (l[1], l[2], l[0])):
            if cur is not None and a <= cur[2] + tol:
                cur[2] = max(cur[2], b)
            else:
                cur = [c, a, b]
                out.append(cur)

    for l in sorted(lines):
        if group and l[0] - group[0][0] > tol:
            flush()
            group = []
        group.append(l)
    if group:
        flush()
    return out


def _candidates(A, f):
    tol = TOL_M / f
    dx = np.abs(A[:, 2] - A[:, 0]); dy = np.abs(A[:, 3] - A[:, 1])
    # an edge may be drawn in pieces; pieces under PIECE_M are left out (a large drawing holds millions of short lines)
    piece = PIECE_M / f
    hi = np.flatnonzero((dy <= tol) & (dx >= piece)); vi = np.flatnonzero((dx <= tol) & (dy >= piece))
    H = _merge([((A[i, 1] + A[i, 3]) / 2, min(A[i, 0], A[i, 2]), max(A[i, 0], A[i, 2])) for i in hi], tol)
    V = _merge([((A[i, 0] + A[i, 2]) / 2, min(A[i, 1], A[i, 3]), max(A[i, 1], A[i, 3])) for i in vi], tol)
    side = MIN_SIDE_M / f
    H = [h for h in H if h[2] - h[1] >= side]; V = [v for v in V if v[2] - v[1] >= side]
    q = 4 * tol
    by_span = {}
    for h in H:
        by_span.setdefault((round(h[1] / q), round(h[2] / q)), []).append(h)
    vx = {}
    for v in V:
        vx.setdefault(round(v[0] / q), []).append(v)

    def v_at(x, y0, y1):
        k = round(x / q)
        return any(abs(v[0] - x) <= 2 * tol and v[1] <= y0 + 2 * tol and v[2] >= y1 - 2 * tol
                   for kk in (k - 1, k, k + 1) for v in vx.get(kk, []))
    rects = set()
    for h in H:
        k0, k1 = round(h[1] / q), round(h[2] / q)
        for a in (k0 - 1, k0, k0 + 1):
            for b in (k1 - 1, k1, k1 + 1):
                for g in by_span.get((a, b), []):
                    if g[0] - h[0] < side or abs(g[1] - h[1]) > 2 * tol or abs(g[2] - h[2]) > 2 * tol:
                        continue
                    # corners must be the ends of the lines: a line that runs on past the corner is a wall, not a frame edge
                    if v_at(h[1], h[0], g[0]) and v_at(h[2], h[0], g[0]):
                        rects.add((round(h[1], 6), round(h[0], 6), round(h[2], 6), round(g[0], 6)))
    return sorted(rects)


def _on_edge(A, R, tol):
    x0, y0, x1, y1 = R
    hz = (np.abs(A[:, 1] - A[:, 3]) <= tol) & ((np.abs(A[:, 1] - y0) <= tol) | (np.abs(A[:, 1] - y1) <= tol)) & \
         (np.minimum(A[:, 0], A[:, 2]) >= x0 - tol) & (np.maximum(A[:, 0], A[:, 2]) <= x1 + tol)
    vt = (np.abs(A[:, 0] - A[:, 2]) <= tol) & ((np.abs(A[:, 0] - x0) <= tol) | (np.abs(A[:, 0] - x1) <= tol)) & \
         (np.minimum(A[:, 1], A[:, 3]) >= y0 - tol) & (np.maximum(A[:, 1], A[:, 3]) <= y1 + tol)
    return hz | vt


def _door_rx():
    return [re.compile(p, re.I) for p in conventions()["symbol_vocabulary"]["door"]]


def _doors(d, f):
    """Points where a door is drawn: door-named blocks, entities on door layers' arcs, quarter arcs of door size."""
    rx = _door_rx()
    pts = [b.centre for b in d.blocks if any(p.search(b.family) or p.search(b.layer) for p in rx)]
    for a in getattr(d, "arcs", []) or []:
        if 0.5 <= a[2] * f <= 1.5 and 60.0 <= a[7] <= 100.0:
            pts.append((a[0], a[1]))
    return np.array(pts, float).reshape(-1, 2)


def _near_edges(P, R, dist):
    if not len(P):
        return 0
    x0, y0, x1, y1 = R
    inx = (P[:, 0] >= x0 - dist) & (P[:, 0] <= x1 + dist); iny = (P[:, 1] >= y0 - dist) & (P[:, 1] <= y1 + dist)
    on = (inx & ((np.abs(P[:, 1] - y0) <= dist) | (np.abs(P[:, 1] - y1) <= dist))) | \
         (iny & ((np.abs(P[:, 0] - x0) <= dist) | (np.abs(P[:, 0] - x1) <= dist)))
    return int(on.sum())


def find_frames(d, f, answers=None):
    """{"rectangles": [{"bbox", "bbox_m", "verdict", "basis", "title_cell", "by"}], "questions": [...]}.
    ``answers``: [{"bbox_m": [x0, y0, x1, y1], "answer": "frame" | "building"}] from the engineer."""
    A = _array(d)
    if not len(A):
        return {"rectangles": [], "questions": []}
    tol = TOL_M / f
    rects = _candidates(A, f)
    edge_of = {R: _on_edge(A, R, tol) for R in rects}
    doors = _doors(d, f)
    xmin = np.minimum(A[:, 0], A[:, 2]); xmax = np.maximum(A[:, 0], A[:, 2])
    ymin = np.minimum(A[:, 1], A[:, 3]); ymax = np.maximum(A[:, 1], A[:, 3])
    area = lambda R: (R[2] - R[0]) * (R[3] - R[1])
    out = {}
    for R in sorted(rects, key=lambda R: (area(R), R)):
        x0, y0, x1, y1 = R
        W, Hh = x1 - x0, y1 - y0
        inside = (xmin >= x0 - tol) & (xmax <= x1 + tol) & (ymin >= y0 - tol) & (ymax <= y1 + tol)
        # the faces of one wall and double frames: rectangles within DOUBLE_GAP_M on every side
        twins = [Q for Q in rects if Q != R and max(abs(Q[0] - x0), abs(Q[1] - y0), abs(Q[2] - x1), abs(Q[3] - y1)) * f <= DOUBLE_GAP_M]
        own = edge_of[R].copy()
        for Q in twins:
            own |= edge_of[Q]
        S = inside & ~own
        touch = S & ((np.abs(xmin - x0) <= tol) | (np.abs(xmax - x1) <= tol) | (np.abs(ymin - y0) <= tol) | (np.abs(ymax - y1) <= tol))
        rec = {"bbox": R, "bbox_m": [round(v * f, 2) for v in R], "title_cell": False, "by": "rule", "title": None}
        n_touch = int(touch.sum())
        strip = None
        if n_touch:
            ax0, ay0, ax1, ay1 = xmin[touch].min(), ymin[touch].min(), xmax[touch].max(), ymax[touch].max()
            depth = {"bottom": (ay1 - y0) / Hh, "top": (y1 - ay0) / Hh, "left": (ax1 - x0) / W, "right": (x1 - ax0) / W}
            side, share = min(sorted(depth.items()), key=lambda kv: kv[1])
            if share <= STRIP_SHARE:
                strip = {"bottom": (x0, y0, x1, ay1), "top": (x0, ay0, x1, y1), "left": (x0, y0, ax1, y1), "right": (ax0, y0, x1, y1)}[side]
        title = np.zeros(len(A), bool)
        if strip is not None:
            title = S & (xmin >= strip[0] - tol) & (xmax <= strip[2] + tol) & (ymin >= strip[1] - tol) & (ymax <= strip[3] + tol)
            rec["title_cell"] = True
        plan = S & ~title
        n_door = _near_edges(doors, R, DOOR_NEAR_M / f)
        edges_touched = 0
        if n_touch and strip is None:
            edges_touched = sum(bool((touch & m).any()) for m in ((np.abs(ymin - y0) <= tol), (np.abs(ymax - y1) <= tol),
                                                                  (np.abs(xmin - x0) <= tol), (np.abs(xmax - x1) <= tol)))
        twin_in = [Q for Q in twins if area(Q) < area(R)]
        within = [Q for Q, r in out.items() if r["verdict"] == "building" and Q[0] <= x0 + tol and Q[1] <= y0 + tol
                  and Q[2] >= x1 - tol and Q[3] >= y1 - tol and Q != R]
        if not plan.any():
            rec.update(verdict="empty", basis="nothing is drawn inside it")
        elif any(out[Q]["verdict"] == "building" for Q in twin_in if Q in out):
            rec.update(verdict="building", basis="the outer face of a wall whose inner face carries the rooms")
        elif edges_touched >= 2:
            rec.update(verdict="building", basis=f"walls are attached to it on {edges_touched} edges")
        else:
            px0, py0, px1, py1 = xmin[plan].min(), ymin[plan].min(), xmax[plan].max(), ymax[plan].max()
            fx0, fy0, fx1, fy1 = x0, y0, x1, y1
            if strip is not None:                     # the clearance on the title side is measured from the title cell
                if strip[3] < y1 - tol and strip[1] <= y0 + tol and strip[0] <= x0 + tol and strip[2] >= x1 - tol:
                    fy0 = strip[3]
                elif strip[1] > y0 + tol and strip[0] <= x0 + tol and strip[2] >= x1 - tol:
                    fy1 = strip[1]
                elif strip[2] < x1 - tol:
                    fx0 = strip[2]
                else:
                    fx1 = strip[0]
            gap = min(px0 - fx0, py0 - fy0, fx1 - px1, fy1 - py1) * f
            rec["clearance_m"] = round(float(gap), 2)
            if within:
                rec.update(verdict="building", basis="it lies inside the building")
            elif edges_touched == 0 and n_door == 0 and gap >= CLEAR_M:
                rec.update(verdict="frame", basis=f"nothing of the plan is attached to it, no door stands on it, the plan keeps {gap:.1f} m from it"
                           + (" (lines touching it form a title cell)" if rec["title_cell"] else ""))
            else:
                why = []
                if edges_touched:
                    why.append("lines are attached to one edge")
                if n_door:
                    why.append(f"{n_door} door symbol(s) stand on it")
                if gap < CLEAR_M:
                    why.append(f"the plan comes within {max(gap, 0):.1f} m of it")
                rec.update(verdict="uncertain", basis="; ".join(why))
        rec["title"] = title
        rec["_strip"] = strip
        rec["_free"] = edges_touched == 0 and n_door == 0
        out[R] = rec
    # the lines of one frame: a rectangle the rules above left uncertain, with nothing attached to it and no door on it,
    # is a frame when it is the next line of a multi-line frame (within DOUBLE_GAP_M of a frame on every side), or when
    # every edge of it lies on a frame's edge or in that frame's title strip (the drawing field above a title strip)
    changed = True
    while changed:
        changed = False
        for R in sorted(out):
            rec = out[R]
            if rec["verdict"] != "uncertain" or not rec["_free"]:
                continue
            why = None
            for Q in sorted(out):
                q = out[Q]
                if Q == R or q["verdict"] != "frame":
                    continue
                if max(abs(Q[0] - R[0]), abs(Q[1] - R[1]), abs(Q[2] - R[2]), abs(Q[3] - R[3])) * f <= DOUBLE_GAP_M:
                    why = "a line of a multi-line frame (nothing is attached to it, no door stands on it)"
                    break
                st = q["_strip"]
                if st is not None and all(abs(R[i] - Q[i]) <= tol or (st[i % 2] - tol <= R[i] <= st[i % 2 + 2] + tol) for i in range(4)):
                    why = "formed by a frame and the top line of its title strip"
                    break
            if why:
                rec.update(verdict="frame", basis=why)
                changed = True
    for rec in out.values():
        rec.pop("_free", None); rec.pop("_strip", None)
        if rec["verdict"] != "frame":
            rec["title"] = None
    # a rectangle just outside a frame is a frame too only by its own test; the engineer's answers settle the rest
    for a in answers or []:
        for R, rec in out.items():
            if max(abs(u - v) for u, v in zip(rec["bbox_m"], a["bbox_m"])) <= ANSWER_MATCH_M and a["answer"] in ("frame", "building"):
                rec.update(verdict=a["answer"], basis="answered by the engineer", by="engineer")
    recs = [out[R] for R in sorted(out)]
    questions = [{"kind": "sheet_frame", "bbox": list(r["bbox"]), "bbox_m": r["bbox_m"], "reason": r["basis"],
                  "options": ["frame", "building"], "default": "kept as drawn (not removed)"}
                 for r in recs if r["verdict"] == "uncertain"]
    return {"rectangles": recs, "questions": questions, "_edges": {R: edge_of[R] for R in out}}


def far_off(d, f):
    """(keep mask over segments, keep ids of blocks, keep ids of texts, report). The main group is the one holding most
    segments (most blocks when there are no segments)."""
    gap = FAR_GAP_M / f
    A = _array(d)
    sx = (A[:, 0] + A[:, 2]) / 2 if len(A) else np.zeros(0); sy = (A[:, 1] + A[:, 3]) / 2 if len(A) else np.zeros(0)
    bx = np.array([b.centre[0] for b in d.blocks if b.depth == 0], float); by = np.array([b.centre[1] for b in d.blocks if b.depth == 0], float)
    top = [b for b in d.blocks if b.depth == 0]
    tx = np.array([t.x for t in d.texts], float); ty = np.array([t.y for t in d.texts], float)
    ks, kb, kt = np.ones(len(A), bool), np.ones(len(top), bool), np.ones(len(d.texts), bool)
    for _ in range(2):
        for S, B, T in ((sx, bx, tx), (sy, by, ty)):
            vals = np.concatenate([S[ks], B[kb], T[kt]])
            if len(vals) < 2:
                continue
            w = np.concatenate([np.full(int(ks.sum()), 1000.0), np.full(int(kb.sum()), 1.0), np.full(int(kt.sum()), 0.001)])
            order = np.argsort(vals, kind="stable")
            v, w = vals[order], w[order]
            cuts = np.flatnonzero(np.diff(v) > gap)
            if not len(cuts):
                continue
            bounds = np.concatenate([[0], cuts + 1, [len(v)]])
            best = max(range(len(bounds) - 1), key=lambda i: (w[bounds[i]:bounds[i + 1]].sum(), -i))
            lo, hi = v[bounds[best]], v[bounds[best + 1] - 1]
            ks &= (S >= lo) & (S <= hi); kb &= (B >= lo) & (B <= hi); kt &= (T >= lo) & (T <= hi)
    items = []
    for b, k in zip(top, kb):
        if not k:
            items.append({"what": "block", "name": b.name, "layer": b.layer, "where_m": [round(b.centre[0] * f, 1), round(b.centre[1] * f, 1)]})
    n_seg = int((~ks).sum())
    if n_seg:
        i = np.flatnonzero(~ks)
        items.append({"what": "line work", "count": n_seg, "where_m": [round(float(sx[i].mean()) * f, 1), round(float(sy[i].mean()) * f, 1)]})
    for t, k in zip(d.texts, kt):
        if not k and t.owner is None:
            items.append({"what": "text", "text": t.text[:40], "where_m": [round(t.x * f, 1), round(t.y * f, 1)]})
    keep_blocks = {b.id for b, k in zip(top, kb) if k}
    return ks, keep_blocks, kt, {"ignored": len(items) if not n_seg else len(items) - 1 + n_seg, "items": items,
                                 "rule": f"groups separated by more than {FAR_GAP_M:g} m from the main drawing are left out and listed"}


def clean(d, f, answers=None):
    """(drawing without far-off entities and without frames, report). The input object is not changed."""
    ks, keep_blocks, kt, far = far_off(d, f)
    d2 = copy.copy(d)
    if far["items"]:
        byid = {b.id: b for b in d.blocks}

        def kept(bid):
            b = byid.get(bid)
            while b is not None and b.parent:
                b = byid.get(b.parent)
            return b is not None and b.id in keep_blocks
        d2.segments = [s for s, k in zip(d.segments, ks) if k and (s[5] is None or kept(s[5]))]
        d2.blocks = [b for b in d.blocks if kept(b.id)]
        d2.texts = [t for t, k in zip(d.texts, kt) if k and (t.owner is None or kept(t.owner))]
        d2.hatches = [h for h in d.hatches if h[3] is None or kept(h[3])]
        d2.arcs = [a for a in getattr(d, "arcs", []) if a[9] is None or kept(a[9])]
        xs = [v for s in d2.segments for v in (s[0], s[2])] + [v for b in d2.blocks for v in (b.bbox[0], b.bbox[2])]
        ys = [v for s in d2.segments for v in (s[1], s[3])] + [v for b in d2.blocks for v in (b.bbox[1], b.bbox[3])]
        d2.extents = (min(xs), min(ys), max(xs), max(ys)) if xs else d.extents
    rep = find_frames(d2, f, answers)
    edges = rep.pop("_edges", {})
    drop = None
    for r in rep["rectangles"]:
        title = r.pop("title", None)
        if r["verdict"] != "frame":
            continue
        m = edges[r["bbox"]].copy()
        if title is not None:
            m |= title
        elif r["by"] == "engineer":
            pass
        drop = m if drop is None else (drop | m)
    if drop is not None and drop.any():
        d2.segments = [s for s, k in zip(d2.segments, drop) if not k]
        xs = [v for s in d2.segments for v in (s[0], s[2])] + [v for b in d2.blocks for v in (b.bbox[0], b.bbox[2])]
        ys = [v for s in d2.segments for v in (s[1], s[3])] + [v for b in d2.blocks for v in (b.bbox[1], b.bbox[3])]
        if xs:
            d2.extents = (min(xs), min(ys), max(xs), max(ys))
    rep["far_off"] = far
    rep["removed_segments"] = int(drop.sum()) if drop is not None else 0
    return d2, rep


def bound_floors(floors, report, d, f, answers=None):
    """What a plan floor's region holds outside its sheet frame (module docstring), and the engineer's word on it.
    ``answers``: {key: "outside" | "floor"}. Unanswered, the floor stays as read and the part is a question (the frame is
    evidence, the decision is the engineer's); answered "outside", ``floor.bbox`` is cut at the frame on that side (in
    place). Returns [{"key", "floor", "floor_id", "side", "bbox", "bbox_m", "segments", "blocks": [names], "texts",
    "answer": None | "outside" | "floor"}], sorted."""
    answers = answers or {}
    frames = [tuple(r["bbox"]) for r in report.get("rectangles", []) if r["verdict"] == "frame"]
    if not frames or not len(d.segments):
        return []
    A = _array(d)
    mx = (A[:, 0] + A[:, 2]) / 2; my = (A[:, 1] + A[:, 3]) / 2
    tol = TOL_M / f
    out = []
    for fl in floors:
        if fl.auxiliary:
            continue
        b = fl.bbox
        infl = (mx >= b[0]) & (mx <= b[2]) & (my >= b[1]) & (my <= b[3])
        if not infl.any():
            continue
        # the share is counted in occupied 1 m cells, not in segments: a detail drawn with very fine line work (a
        # plant copied from a maker's drawing) must not outweigh the plan
        cell = 1.0 / f
        cells = lambda m: len(set(zip(((mx[m] - b[0]) // cell).astype(int).tolist(), ((my[m] - b[1]) // cell).astype(int).tolist())))
        n = cells(infl)
        best = None
        for R in sorted(frames, key=lambda R: ((R[2] - R[0]) * (R[3] - R[1]), R)):
            if R[0] <= b[0] + tol and R[1] <= b[1] + tol and R[2] >= b[2] - tol and R[3] >= b[3] - tol:
                continue                                    # holds the whole region: bounds nothing
            inside = infl & (mx >= R[0] - tol) & (mx <= R[2] + tol) & (my >= R[1] - tol) & (my <= R[3] + tol)
            if inside.any() and cells(inside) >= SHEET_SHARE * n:
                best = (R, inside)
                break
        if best is None:
            continue
        R, inside = best
        cut = [max(b[0], R[0]), max(b[1], R[1]), min(b[2], R[2]), min(b[3], R[3])]
        new = list(b)
        for side, box, i in (("above", (b[0], cut[3], b[2], b[3]), 3), ("below", (b[0], b[1], b[2], cut[1]), 1),
                             ("left", (b[0], cut[1], cut[0], cut[3]), 0), ("right", (cut[2], cut[1], b[2], cut[3]), 2)):
            if box[2] - box[0] <= tol or box[3] - box[1] <= tol:
                continue
            m = infl & ~inside & (mx >= box[0]) & (mx <= box[2]) & (my >= box[1]) & (my <= box[3])
            blocks = sorted(x.name for x in d.blocks if x.depth == 0 and box[0] <= x.centre[0] <= box[2] and box[1] <= x.centre[1] <= box[3])
            texts = sum(1 for t in d.texts if t.owner is None and box[0] <= t.x <= box[2] and box[1] <= t.y <= box[3])
            if not m.any() and not blocks:
                continue                                    # nothing drawn there (texts alone: a sheet title)
            xs = np.concatenate([A[m, 0], A[m, 2]]) if m.any() else np.array([box[0], box[2]])
            ys = np.concatenate([A[m, 1], A[m, 3]]) if m.any() else np.array([box[1], box[3]])
            bb = [float(xs.min()), float(ys.min()), float(xs.max()), float(ys.max())]
            bbm = [round(v * f, 2) for v in bb]
            key = f"{fl.name}|{side}|" + "|".join(str(v) for v in bbm)
            ans = answers.get(key) if answers.get(key) in ("outside", "floor") else None
            out.append({"key": key, "floor": fl.name, "floor_id": fl.id, "side": side, "bbox": bb, "bbox_m": bbm,
                        "segments": int(m.sum()), "blocks": blocks, "texts": texts, "answer": ans,
                        "rule": "drawn outside the sheet frame that holds the floor's plan: asked; not part of the floor when answered so"})
            if ans == "outside":
                new[i] = cut[i]
        if tuple(new) != tuple(b):
            fl.bbox = tuple(new)
            fl.notes = list(fl.notes) + [f"cut at its sheet frame as the engineer answered ({', '.join(str(round(v * f, 2)) for v in R)} m)"]
    return sorted(out, key=lambda o: (o["floor"], o["side"]))
