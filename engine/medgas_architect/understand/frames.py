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
PIECE_M = 1.0


def _array(d):
    n = len(d.segments)
    return np.fromiter((v for s in d.segments for v in s[:4]), float, count=4 * n).reshape(n, 4)


def _merge(lines, tol):
    """lines: [(c, a, b)] (constant coordinate, span). Collinear touching or overlapping pieces become one."""
    out = []
    for c, a, b in sorted(lines, key=lambda l: (round(l[0] / tol), l[1], l[2])):
        if out and abs(out[-1][0] - c) <= tol and a <= out[-1][2] + tol:
            out[-1][2] = max(out[-1][2], b)
        else:
            out.append([c, a, b])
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
        rec["title"] = title if rec.get("verdict") == "frame" else None
        out[R] = rec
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
