"""Stage 2 — PLAN THE NETWORK. Builds an engineering network plan before any pipe geometry exists.

Interface: ``plan(state, project, prefs) -> dict`` (JSON-serialisable; no pipe geometry inside).

Hierarchy produced (mission 10):
  source  ->  riser per served floor  ->  backbone (corridor-preferring tree on each floor)
          ->  service zones (one AVSU each)  ->  room branches  ->  terminal connections
Rules (each is general and documented in ENGINEERING_ROUTING_PATTERNS.md / KNOWLEDGE.md):
  * Only demands with status ``confirmed_required`` or ``proposed`` are planned; every other demand is listed in
    ``not_planned`` with its status and reason (never silently dropped).
  * A zone = demands of one department on one floor that lie within ``zone_link_m`` of each other
    (single linkage). One zone has one AVSU (Mohammed Q9: one group per valve box). Theatres on one floor form
    one zone (Mohammed's workbooks); critical care is never mixed with another department.
  * The AVSU of a zone is placed in circulation space nearest the zone's demand centroid (accessible, at the
    department entrance — HTM 02-01 practice); without circulation on the floor, at the nearest free cell.
  * The source is the plant symbols' cluster (or the project's ``source_xy``); the riser is a shaft region that
    exists at the same aligned place on every served floor; floors are aligned by matching structural columns.
    Both are proposals for engineer confirmation unless the project fixes them.
  * Circuits: one per gas unless the project defines more (``circuits``: {gas: [{"id", "departments"|"zones"}]}).
"""
from __future__ import annotations

import math
import re
from collections import defaultdict

import numpy as np

from ..understand.extract import conventions

ROUTABLE = ("confirmed_required", "proposed")


def column_points(space):
    from scipy import ndimage
    lab, n = ndimage.label(space.structure)
    pts = ndimage.center_of_mass(space.structure, lab, range(1, n + 1)) if n else []
    return [(space.origin[0] + (c + 0.5) * space.cell, space.origin[1] + (r + 0.5) * space.cell) for r, c in pts]


def align(ref_pts, pts, f, q_m=0.25):
    """Translation (dx, dy) mapping pts onto ref_pts by voting over pairwise differences of column centres.
    Returns (dx, dy, votes). General: needs >= 3 coincident columns; otherwise (None, None, votes)."""
    if not ref_pts or not pts:
        return None, None, 0
    q = q_m / f
    votes = defaultdict(int)
    for a in ref_pts:
        for b in pts:
            votes[(round((a[0] - b[0]) / q), round((a[1] - b[1]) / q))] += 1
    (kx, ky), v = max(votes.items(), key=lambda kv: (kv[1], -abs(kv[0][0]), -abs(kv[0][1])))
    if v < 3:
        return None, None, v
    return kx * q, ky * q, v


def core_points(d, space, floor, f):
    """Vertical cores that repeat at the same place on every floor: shafts (X-marked or labelled) and lift/stair
    symbols. Used for alignment when columns cannot be read."""
    from ..understand.rooms import symbol_role
    pts = [r.centroid for r in space.regions.values() if r.kind == "shaft"]
    b = floor.bbox
    for blk in d.blocks:
        if blk.depth == 0 and b[0] <= blk.centre[0] <= b[2] and b[1] <= blk.centre[1] <= b[3] and symbol_role(blk.family) in ("lift", "stair"):
            pts.append(blk.centre)
    return pts


def _label_family(t):
    """Family of a grid-axis label: letters, numbers, or a letter prefix with a number (P1, P2…); primes ignored."""
    b = t.rstrip("'′ ")
    if re.fullmatch(r"[A-Za-z]{1,2}", b):
        return "alpha", (len(b), b)
    if re.fullmatch(r"[0-9]{1,3}", b):
        return "num", (int(b),)
    m = re.fullmatch(r"([A-Za-z]+)[-.]?([0-9]+)", b)
    return (("pre:" + m.group(1).upper()), (int(m.group(2)),)) if m else (None, None)


def grid_labels(texts, bbox, cfg=None):
    """v2.1: labelled grid-axis bubbles (texts on a layer named like an axis/grid layer) inside a floor box:
    [(label, x, y)]. The same label marks the same structural axis on every floor of a building."""
    cfg = cfg or conventions()
    rx = re.compile("|".join(cfg.get("grid_axis_layer_vocabulary", [])), re.I)
    out = []
    for t in texts:
        lab = t.text.strip()
        if rx.pattern and rx.search(t.layer or "") and bbox[0] <= t.x <= bbox[2] and bbox[1] <= t.y <= bbox[3] \
                and 0 < len(lab) <= 4 and _label_family(lab)[0]:
            out.append((lab, t.x, t.y))
    return out


def _family_axis(pts):
    """For each label family, the coordinate (0 = x, 1 = y) its axes are spaced along: the one that follows the
    label order (A, B, C … or 1, 2, 3 …). None when fewer than 3 labels or the order is not clear."""
    fam = defaultdict(dict)
    for lab, x, y in pts:
        f, key = _label_family(lab)
        fam[f].setdefault((key, lab), []).append((x, y))
    out = {}
    for f, d in fam.items():
        if len(d) < 3:
            continue
        keys = sorted(d)
        rank = list(range(len(keys)))
        best = None
        for ax in (0, 1):
            # the axis coordinate is shared by all bubbles of one label (both ends of the line)
            spread = max(max(p[ax] for p in d[k]) - min(p[ax] for p in d[k]) for k in keys)
            v = np.array([min(p[ax] for p in d[k]) for k in keys], float)
            rho = 0.0 if np.ptp(v) == 0 else float(np.corrcoef(rank, np.argsort(np.argsort(v)))[0, 1])
            if abs(rho) >= 0.9 and spread <= 1e-6 + 0.02 * (max(min(p[ax] for p in d[k]) for k in keys) - min(min(p[ax] for p in d[k]) for k in keys)):
                best = ax if best is None else -1
        if best in (0, 1):
            out[f] = best
    return out


def label_align(ref, pts, f, q_m=0.25):
    """v2.1: shift (dx, dy, support) mapping a floor's grid-axis bubbles onto the reference floor's. Each label
    family fixes the coordinate it is spaced along; a coordinate needs >= 3 distinct labels agreeing. A coordinate
    that no shared family fixes is None (left to the wall pattern)."""
    axes = _family_axis(ref)
    for k, v in _family_axis(pts).items():
        if axes.get(k, v) != v:
            axes[k] = None
        axes.setdefault(k, v)
    q = q_m / f
    res, sup = [None, None], []
    for ax in (0, 1):
        votes = defaultdict(set)
        for lab, *a in ref:
            fam = _label_family(lab)[0]
            if axes.get(fam) != ax:
                continue
            for lab2, *b in pts:
                if lab2 == lab:
                    votes[round((a[ax] - b[ax]) / q)].add(lab)
        if votes:
            k, labs = max(votes.items(), key=lambda kv: (len(kv[1]), -abs(kv[0])))
            if len(labs) >= 3:
                res[ax] = k * q; sup.append(len(labs))
    return res[0], res[1], (min(sup) if sup else 0)


def _refine_wall_shift(ref, other, coarse, pitch, fixed):
    """Refine a unique coarse peak by exact wall overlap at the native raster pitch.

    Search one coarse cell in either direction to remove the tolerance of binary
    dilation. Prefer the smallest move from the coarse result, then row and column.
    Preserve a grid-label constraint exactly in drawing units.
    """
    if not math.isclose(ref.cell, other.cell, abs_tol=1e-12):
        return tuple(v if v is not None else x for v, x in zip(fixed, coarse))
    cell = ref.cell
    delta = [a - b for a, b in zip(ref.origin, other.origin)]
    radius = int(round(pitch / cell))
    shift = [int(round(((v if v is not None else x) - d) / cell)) for v, x, d in zip(fixed, coarse, delta)]
    left = ref.barrier | ref.structure
    right = other.barrier | other.structure
    # Iterate occupied samples instead of constructing another full-resolution FFT.
    rows, cols = np.nonzero(right)
    best = None
    for dy in ([0] if fixed[1] is not None else range(-radius, radius + 1)):
        y = rows + shift[1] + dy
        mask = (0 <= y) & (y < left.shape[0])
        yy, xx = y[mask], cols[mask] + shift[0]
        for dx in ([0] if fixed[0] is not None else range(-radius, radius + 1)):
            x = xx + dx
            good = (0 <= x) & (x < left.shape[1])
            count = np.count_nonzero(left[yy[good], x[good]])
            candidate = (-count, dy * dy + dx * dx, dy, dx)
            if best is None or candidate < best:
                best = candidate
    _, _, dy, dx = best
    return tuple(float(v if v is not None else d + (s + k) * cell)
                 for v, d, s, k in zip(fixed, delta, shift, (dx, dy)))


def wall_align(ref_space, space, f, fix_dx=None, fix_dy=None, res_m=0.5, max_ratio=0.9, min_match=0.5, sep_m=3.0):
    """v2.1: shift (dx, dy, match) overlaying the wall and structure pattern of two floors (FFT cross-correlation).
    A filled footprint is nearly a rectangle and slides; walls do not. Accepted only when the best overlay is
    distinct: every other overlay more than sep_m away scores below max_ratio of it. fix_dx / fix_dy restrict the
    search to one axis (the other came from the grid labels)."""
    from scipy.signal import fftconvolve
    from scipy import ndimage

    def mask(sp):
        m = sp.barrier | sp.structure
        k = max(1, int(round(res_m / (sp.cell * f))))
        ny, nx = m.shape[0] // k, m.shape[1] // k
        return m[:ny * k, :nx * k].reshape(ny, k, nx, k).any(axis=(1, 3)), sp.cell * k

    A, ca = mask(ref_space); B, cb = mask(space)
    if not A.any() or not B.any() or abs(ca - cb) > 1e-9:
        return None, None, 0.0
    c = fftconvolve(ndimage.binary_dilation(A).astype(float), B[::-1, ::-1].astype(float), mode="full")
    # Binary correlations count cells. Remove FFT round-off before ranking ties.
    c = np.maximum(np.rint(c), 0.0)
    to_dx = lambda ix: ref_space.origin[0] + (ix - (B.shape[1] - 1)) * ca - space.origin[0]
    to_dy = lambda iy: ref_space.origin[1] + (iy - (B.shape[0] - 1)) * ca - space.origin[1]
    keep = np.ones_like(c, dtype=bool)
    if fix_dx is not None:
        cols = np.abs(np.array([to_dx(i) for i in range(c.shape[1])]) - fix_dx) <= ca
        keep &= cols[None, :]
    if fix_dy is not None:
        rows = np.abs(np.array([to_dy(i) for i in range(c.shape[0])]) - fix_dy) <= ca
        keep &= rows[:, None]
    c = np.where(keep, c, 0.0)
    iy, ix = np.unravel_index(int(np.argmax(c)), c.shape)
    # A was dilated. Every counted hit represents a cell of B, never more than B.
    best = float(c[iy, ix]); match = best / float(B.sum())
    if best <= 0 or match < min_match:
        return None, None, round(match, 3)
    r = int(np.ceil(sep_m / (ca * f)))
    rest = c.copy(); rest[max(0, iy - r):iy + r + 1, max(0, ix - r):ix + r + 1] = 0
    if rest.max() >= max_ratio * best:
        return None, None, round(match, 3)
    dx, dy = _refine_wall_shift(ref_space, space, (to_dx(ix), to_dy(iy)), ca, (fix_dx, fix_dy))
    return dx, dy, round(match, 3)


def footprint_align(ref_space, space, f, res_m=0.5, min_overlap=0.6, unique=True):
    """v2.1 fallback when columns cannot align two floors: the translation that best overlays the two building
    footprints (FFT cross-correlation of the occupied masks, SciPy). Returns (dx, dy, overlap) mapping the floor's
    coordinates onto the reference floor, or (None, None, overlap) when no shift overlays them well enough."""
    from scipy.signal import fftconvolve

    def mask(sp):
        m = sp.inside | (sp.labels > 0)
        k = max(1, int(round(res_m / (sp.cell * f))))
        ny, nx = m.shape[0] // k, m.shape[1] // k
        return m[:ny * k, :nx * k].reshape(ny, k, nx, k).mean(axis=(1, 3)) > 0.5, sp.cell * k

    A, ca = mask(ref_space); B, cb = mask(space)
    if not A.any() or not B.any() or abs(ca - cb) > 1e-9:
        return None, None, 0.0
    if min(A.sum(), B.sum()) / max(A.sum(), B.sum()) < 0.8:
        return None, None, 0.0          # floors of different size: a smaller one fits at many places (ambiguous)
    corr = fftconvolve(A.astype(float), B[::-1, ::-1].astype(float), mode="full")
    iy, ix = np.unravel_index(int(np.argmax(corr)), corr.shape)
    sr, sc = iy - (B.shape[0] - 1), ix - (B.shape[1] - 1)
    overlap = float(corr[iy, ix]) / float(min(A.sum(), B.sum()))
    if overlap < min_overlap:
        return None, None, round(overlap, 3)
    # v2.1: the best shift must be unique: a smaller floor that fits at many places inside a larger one is ambiguous
    # ambiguity = a plateau: other shifts (beyond the adjacent cells) reach the same overlap. A single peak with a
    # gentle slope (identical large floors) is unique.
    rest = corr.copy(); rest[max(0, iy - 1):iy + 2, max(0, ix - 1):ix + 2] = 0
    if unique and rest.max() >= 0.999 * corr[iy, ix]:
        return None, None, round(overlap, 3)
    dx = ref_space.origin[0] + sc * ca - space.origin[0]
    dy = ref_space.origin[1] + sr * ca - space.origin[1]
    return dx, dy, round(overlap, 3)


def _both_ways(fn, A, B, f):
    """v2.1: an overlay test run in both directions (B onto A, A onto B). The raster's cell origin makes the
    uniqueness test slightly direction-dependent (found on Karbala); the shift is accepted when either direction
    finds it unique and the two directions' best shifts agree within 1 m (the refused direction's best shift is
    computed without the uniqueness test)."""
    r1 = fn(A, B, f); r2 = fn(B, A, f)
    if r1[0] is not None and r2[0] is not None:
        return r1 if abs(r1[0] + r2[0]) <= 1.0 / f and abs(r1[1] + r2[1]) <= 1.0 / f else None
    if r1[0] is None and r2[0] is None:
        return None
    ok, other = (r1, (B, A, -1)) if r1[0] is not None else (r2, (A, B, -1))
    bx, by = _best_shift(fn, *other[:2], f)
    if bx is None:
        return None
    sx, sy = (ok[0], ok[1]) if r1[0] is not None else (-ok[0], -ok[1])
    # the agreeing shift, expressed as B onto A
    cx, cy = (-bx, -by) if r1[0] is not None else (bx, by)
    if abs(sx - cx) <= 1.0 / f and abs(sy - cy) <= 1.0 / f:
        return sx, sy, ok[2]
    return None


def _best_shift(fn, A, B, f):
    """best shift of B onto A by fn with the uniqueness test switched off"""
    kw = {"max_ratio": 10.0} if fn is wall_align else {"unique": False}
    r = fn(A, B, f, **kw)
    return r[0], r[1]


def common_riser_point(spaces, offsets, floors, centroid, f, step_m=1.0):
    """v2.1: a provisional riser point (reference coordinates) that stands in circulation, clear of walls and
    structure, on as many of the given aligned floors as possible; among those, the one nearest the centroid of
    the demand. Returns (xy, number of floors) or (None, 0)."""
    masks = {}
    for fid in floors:
        sp = spaces[fid]
        ids = [int(k[1:]) for k, r in sp.regions.items() if r.kind == "circulation" and k[1:].isdigit()]
        masks[fid] = np.isin(sp.labels, ids) & ~sp.barrier & ~sp.structure
    cand = []
    for fid in floors:                                  # candidates: circulation cells of every floor, ~1 m apart
        sp = spaces[fid]; k = max(1, int(round(step_m / (sp.cell * f))))
        r, c = np.nonzero(masks[fid][::k, ::k])
        dx, dy = offsets[fid][0], offsets[fid][1]
        cand.append(np.c_[sp.origin[0] + (c * k + 0.5) * sp.cell + dx, sp.origin[1] + (r * k + 0.5) * sp.cell + dy])
    if not cand or not sum(len(x) for x in cand):
        return None, 0
    P = np.unique(np.round(np.vstack(cand), 6), axis=0)
    count = np.zeros(len(P), int)
    for fid in floors:
        sp = spaces[fid]; m = masks[fid]
        x = P[:, 0] - offsets[fid][0]; y = P[:, 1] - offsets[fid][1]
        cc = np.floor((x - sp.origin[0]) / sp.cell).astype(int); rr = np.floor((y - sp.origin[1]) / sp.cell).astype(int)
        ok = (rr >= 0) & (rr < m.shape[0]) & (cc >= 0) & (cc < m.shape[1])
        hit = np.zeros(len(P), bool); hit[ok] = m[rr[ok], cc[ok]]
        count += hit
    d = np.hypot(P[:, 0] - centroid[0], P[:, 1] - centroid[1])
    i = int(np.lexsort((P[:, 1], P[:, 0], d, -count))[0])     # most floors, then nearest, then a fixed tie-break
    return (float(P[i, 0]), float(P[i, 1])), int(count[i])


def plan(state, project, *, zone_link_m=30.0, max_zone_positions=16):
    d, f, spaces, demands, classes = state["drawing"], state["f"], state["spaces"], state["demands"], state["classes"]
    floors = [x for x in state["floors"] if not x.auxiliary and x.id in spaces]
    fl_by = {x.id: x for x in floors}

    def level(fid):
        """v2.1: vertical order by the level read from the floor title; drawing order only when the title says nothing"""
        lv = fl_by[fid].level_index
        return (0, lv, fl_by[fid].order) if lv is not None else (1, fl_by[fid].order, 0)
    routable = [x for x in demands if x.status in ROUTABLE and x.gases]
    not_planned = [{"demand": x.id, "status": x.status, "reason": "; ".join(x.reasons) or "no gases"} for x in demands
                   if x not in routable]
    served = sorted({x.floor for x in routable}, key=level)
    # --- floor alignment
    # v2.1: every pair of floors is tried, by the strongest evidence first: columns, labelled grid axes (one axis
    # may be completed by the wall pattern), vertical cores, footprint (similar areas, unique overlay), wall
    # pattern (similar areas, distinct overlay). The reference is a floor of the largest group of floors linked
    # this way (most links, lowest level); offsets are composed along the links. A floor outside that group gets
    # no riser and an open P-ALIGN question.
    area = {fl.id: max(fl.area_m2, 1e-9) for fl in floors}
    sim = lambda a, b: min(area[a], area[b]) / max(area[a], area[b])
    cols = {fid: column_points(spaces[fid]) for fid in fl_by}
    cores = {fid: core_points(d, spaces[fid], fl_by[fid], f) for fid in fl_by}
    labels = {fid: grid_labels(d.texts, fl_by[fid].bbox) for fid in fl_by}

    def pair(a, b):
        """(dx, dy, how) mapping floor b onto floor a, or None"""
        dx, dy, v = align(cols[a], cols[b], f)
        if dx is not None:
            return dx, dy, f"{v} coincident columns"
        lx, ly, n = label_align(labels[a], labels[b], f)
        if lx is not None and ly is not None:
            return lx, ly, f"grid axes: {n} matching axis labels"
        if (lx is None) != (ly is None):
            wx, wy, m = wall_align(spaces[a], spaces[b], f, fix_dx=lx, fix_dy=ly)
            if wx is not None:
                return wx, wy, f"grid axes ({n} labels) on one axis + wall pattern {m:.0%} on the other"
        dx, dy, v = align(cores[a], cores[b], f)
        if dx is not None:
            return dx, dy, f"{v} coincident vertical cores"
        if sim(a, b) >= 0.8:
            r = _both_ways(footprint_align, spaces[a], spaces[b], f)
            if r:
                return r[0], r[1], f"footprint overlay {r[2]:.0%}"
            r = _both_ways(wall_align, spaces[a], spaces[b], f)
            if r:
                return r[0], r[1], f"wall pattern {r[2]:.0%}"
        return None

    ids = sorted(fl_by, key=level)
    links = defaultdict(dict)
    for i, a in enumerate(ids):
        for b in ids[i + 1:]:
            r = pair(a, b)
            if r is not None:
                links[a][b] = r                                     # b -> a
                links[b][a] = (-r[0], -r[1], r[2])                  # a -> b
    groups, seen = [], set()
    for a in ids:
        if a in seen:
            continue
        g, todo = [], [a]; seen.add(a)
        while todo:
            x = todo.pop(); g.append(x)
            for y in links[x]:
                if y not in seen:
                    seen.add(y); todo.append(y)
        groups.append(g)
    main = min(groups, key=lambda g: (-len(g), min(level(x) for x in g)))
    ref_id = min(main, key=lambda k: (-len(links[k]), level(k)))
    offsets = {ref_id: (0.0, 0.0, None)}
    align_basis = {ref_id: "reference floor"}
    # Each floor takes the shift on which most links from already aligned floors agree (within 1 m), then the
    # strongest evidence; one weak link (3 coincident "cores" 5 m off, Al-Warith) cannot outvote agreeing links.
    weight = lambda how: (1 if how.endswith("columns") or how.startswith("grid axes:") else
                          2 if "vertical cores" in how or how.startswith("grid axes (") else
                          3 if how.startswith("footprint") else 4)
    tol = 1.0 / f
    while True:
        best = None
        for y in ids:
            if y in offsets:
                continue
            # links[x][y] maps y onto x, so y's offset = x's offset + that shift
            cand = [(offsets[x][0] + links[x][y][0], offsets[x][1] + links[x][y][1], weight(links[x][y][2]), links[x][y][2], x)
                    for x in links[y] if x in offsets]
            if not cand:
                continue
            for c in cand:
                sup = [o for o in cand if abs(o[0] - c[0]) <= tol and abs(o[1] - c[1]) <= tol]
                key = (-len(sup), c[2], level(y))
                if best is None or key < best[0]:
                    best = (key, y, c, len(sup))
        if best is None:
            break
        _, y, (ox, oy, _, how, x), n = best
        offsets[y] = (ox, oy, None)
        align_basis[y] = how + ("" if x == ref_id else f" (via {fl_by[x].name})") + (f"; {n} links agree" if n > 1 else "")
    for fid in ids:
        if fid not in offsets:
            offsets[fid] = (None, None, 0)
            align_basis[fid] = ("NOT ALIGNED: no shared columns, grid-axis labels or vertical cores, and no unique "
                                "footprint or wall overlay with an aligned floor")
    # --- source
    src = project.get("source")
    if src:
        src_floor, sxy, src_basis = src["floor"], tuple(src["xy"]), "project (engineer) source"
    else:
        plants = [b for b in d.blocks if b.depth == 0 and classes.get(b.family) and classes[b.family].role == "source_plant"]
        by_floor = defaultdict(list)
        for b in plants:
            for fl in floors:
                if fl.bbox[0] <= b.centre[0] <= fl.bbox[2] and fl.bbox[1] <= b.centre[1] <= fl.bbox[3]:
                    by_floor[fl.id].append(b)
        if by_floor:
            src_floor = max(by_floor, key=lambda k: (len(by_floor[k]), -fl_by[k].order))
            pts = [b.centre for b in by_floor[src_floor]]
            sxy = (float(np.mean([p[0] for p in pts])), float(np.mean([p[1] for p in pts])))
            src_basis = f"centroid of {len(pts)} plant symbols on {fl_by[src_floor].name} (proposal, engineer confirms)"
        else:
            src_floor, sxy, src_basis = (served[0] if served else None), None, "NO SOURCE FOUND: engineer must give the source"
    # --- riser: shaft regions present on all served floors (aligned)
    def to_ref(fid, xy):
        dx, dy, _ = offsets.get(fid, (0, 0, None))
        return (xy[0] + (dx or 0), xy[1] + (dy or 0))

    def from_ref(fid, xy):
        dx, dy, _ = offsets.get(fid, (0, 0, None))
        return (xy[0] - (dx or 0), xy[1] - (dy or 0))

    need = sorted(set(served) | ({src_floor} if src_floor else set()), key=level)
    cands = []
    for fid in need:
        for r in spaces[fid].regions.values():
            if r.kind == "shaft":
                cands.append((fid, r, to_ref(fid, r.centroid)))
    riser = None
    best = None
    for fid, r, p in cands:
        present = {fid}
        for fid2, r2, p2 in cands:
            if fid2 != fid and math.dist(p, p2) * f <= 2.0:
                present.add(fid2)
        cover = len(present & set(need))
        dist_src = math.dist(p, to_ref(src_floor, sxy)) * f if sxy else 0
        dem = [to_ref(x.floor, x.xy) for x in routable]
        dist_dem = float(np.mean([math.dist(p, q) for q in dem])) * f if dem else 0
        key = (-cover, round(dist_src + 0.5 * dist_dem, 1), p)
        if best is None or key < best[0]:
            best = (key, fid, r, p, present)
    riser_by_floor = {}
    if project.get("riser"):
        rp = tuple(project["riser"]["xy_ref"])
        basis = "project (engineer) riser"
        present = set(need)
    elif best:
        _, fid, r, rp, present = best
        basis = f"shaft region {r.id} '{r.labels[0][1] if r.labels else ''}' aligned on {len(present & set(need))}/{len(need)} floors (proposal)"
    elif sxy:
        rp, basis, present = to_ref(src_floor, sxy), "no shaft found: riser at the source (proposal)", set(need)
    elif routable:
        # v2.1: no shaft and no source evidence: PROVISIONAL riser at a circulation point common to as many served
        # aligned floors as possible, nearest the centroid of all demand (the engineer places the real shaft).
        # Hospital 7: a point chosen on the lowest floor alone fell outside the tower above it.
        on = [x for x in need if offsets.get(x, (None,))[0] is not None]
        dem = [to_ref(x.floor, x.xy) for x in routable if x.floor in on] or [to_ref(x.floor, x.xy) for x in routable]
        c = (float(np.mean([p[0] for p in dem])), float(np.mean([p[1] for p in dem])))
        rp, n = common_riser_point(spaces, offsets, on, c, f)
        if rp is None:
            low = need[0]
            xs = [x.xy for x in routable if x.floor == low]
            p0, _ = _avsu_point(spaces[low], (float(np.mean([p[0] for p in xs])), float(np.mean([p[1] for p in xs]))), f)
            rp, n = to_ref(low, p0), 1
        basis = (f"NO SHAFT FOUND: PROVISIONAL riser at a circulation point common to {n}/{len(on)} aligned floors, "
                 "nearest the demand centroid (engineer places the shaft)")
        present = set(need)
    else:
        rp, basis, present = None, "no riser", set()
    provisional_source = sxy is None and rp is not None and bool(need)
    if provisional_source:
        # v2.1: no source evidence: PROVISIONAL source at the riser foot on the lowest served floor; P-SOURCE stays open
        src_floor = need[0]
        sxy = from_ref(src_floor, rp)
        src_basis = (f"NO SOURCE FOUND: PROVISIONAL source at the riser foot on {fl_by[src_floor].name}; the engineer must "
                     "locate the plant (the loss from the plant to the riser is NOT included)")
    for fid in need:
        if rp is None:
            continue
        if fid != ref_id and offsets.get(fid, (None,))[0] is None:
            continue                                    # v2.1: an unaligned floor gets no riser rather than a wrong one
        riser_by_floor[fid] = {"xy": from_ref(fid, rp), "basis": basis + ("" if fid in present else "; no shaft at this place on this floor: penetration needs engineer approval"),
                               "shaft_present": fid in present}
    # --- zones
    zones = []
    zone_of = {}
    by_fd = defaultdict(list)
    for x in routable:
        dep = x.department or "unknown"
        by_fd[(x.floor, dep)].append(x)
    zk = 0
    for (fid, dep), xs in sorted(by_fd.items(), key=lambda kv: (fl_by[kv[0][0]].order, kv[0][1])):
        xs = sorted(xs, key=lambda x: (x.xy[0], x.xy[1]))
        if dep == "theatre":
            groups = [xs]
        else:
            groups = [h for g in _single_linkage(xs, zone_link_m / f) for h in _bisect(g, max_zone_positions)]
        for g in groups:
            zk += 1
            zid = f"Z{zk:02d}"
            cx = float(np.mean([x.xy[0] for x in g])); cy = float(np.mean([x.xy[1] for x in g]))
            sp = spaces[fid]
            avsu, abasis = _avsu_point(sp, (cx, cy), f)
            rooms = defaultdict(list)
            for x in g:
                rooms[x.region or f"noregion-{x.id}"].append(x.id)
                zone_of[x.id] = zid
            zones.append({"id": zid, "floor": fid, "floor_name": fl_by[fid].name, "department": dep,
                          "demands": [x.id for x in g], "avsu_xy": avsu, "avsu_basis": abasis,
                          "rooms": [{"region": k, "demands": v} for k, v in sorted(rooms.items())],
                          "gases": sorted({gg for x in g for gg in x.gases})})
    # --- circuits
    circuits = {}
    gases = sorted({g for x in routable for g in x.gases})
    for gas in gases:
        defs = (project.get("circuits") or {}).get(gas)
        if not defs:
            circuits[gas] = [{"id": f"{gas}-1", "zones": [z["id"] for z in zones if gas in z["gases"]], "basis": "one circuit per gas (default)"}]
        else:
            cs = []
            for c in defs:
                zs = [z["id"] for z in zones if gas in z["gases"] and (z["department"] in c.get("departments", []) or z["id"] in c.get("zones", []))]
                cs.append({"id": c["id"], "zones": zs, "basis": "project circuit definition"})
            rest = [z["id"] for z in zones if gas in z["gases"] and not any(z["id"] in c["zones"] for c in cs)]
            if rest:
                cs.append({"id": f"{gas}-unassigned", "zones": rest, "basis": "zones not named by any circuit: engineer decides"})
            circuits[gas] = cs
    unresolved = []
    if not src:
        unresolved.append({"id": "P-SOURCE", "decision": "source location", "proposal": src_basis})
    if not project.get("riser"):
        unresolved.append({"id": "P-RISER", "decision": "riser shaft", "proposal": basis if rp else "none"})
    for fid, (dx, dy, v) in offsets.items():
        if fid != ref_id and dx is None:
            unresolved.append({"id": f"P-ALIGN-{fid}", "decision": "floor alignment", "proposal": align_basis.get(fid, f"only {v} coincident columns") + ": no riser on this floor until the engineer aligns it"})
    for z in zones:
        if z["department"] == "unknown":
            unresolved.append({"id": f"P-ZONE-{z['id']}", "decision": "department of zone", "proposal": "unknown"})
    from ..understand.rooms import shaft_label_items
    unresolved += shaft_label_items(state["spaces"], state["f"])          # engine 4.0: shaft labels overruled by size and evidence
    return {"version": "architect-2.1", "alignment": align_basis, "source": {"floor": src_floor, "xy": sxy, "basis": src_basis,
            **({"provisional": True, "scope": "riser_reference"} if provisional_source else {})},
            "floor_alignment": {k: {"dx": v[0], "dy": v[1], "column_votes": v[2]} for k, v in offsets.items()},
            "risers": riser_by_floor, "zones": zones, "circuits": circuits, "served_floors": served,
            "not_planned": not_planned, "unresolved": unresolved, "zone_link_m": zone_link_m, "max_zone_positions": max_zone_positions,
            "hierarchy": ["source", "riser", "backbone", "zone (AVSU)", "room branch", "terminal"]}


def _bisect(g, cap):
    """Split a group larger than ``cap`` along its longer extent into halves until each fits (deterministic).
    Engineering basis: an AVSU isolates one section; very large sections defeat isolation (HTM 02-01 places
    AVSUs per ward/department section). The cap is a configurable assumption pending engineer confirmation."""
    if len(g) <= cap:
        return [g]
    xs = [x.xy[0] for x in g]; ys = [x.xy[1] for x in g]
    axis = 0 if max(xs) - min(xs) >= max(ys) - min(ys) else 1
    s = sorted(g, key=lambda x: (x.xy[axis], x.xy[1 - axis], x.id))
    h = len(s) // 2
    return _bisect(s[:h], cap) + _bisect(s[h:], cap)


def _single_linkage(xs, link):
    groups = []
    seen = set()
    for i, x in enumerate(xs):
        if i in seen:
            continue
        stack, g = [i], []
        seen.add(i)
        while stack:
            j = stack.pop()
            g.append(xs[j])
            for k, y in enumerate(xs):
                if k not in seen and math.dist(xs[j].xy, y.xy) <= link:
                    seen.add(k); stack.append(k)
        groups.append(sorted(g, key=lambda x: x.id))
    return groups


def _avsu_point(space, xy, f):
    circ = {int(r.id[1:]) for r in space.regions.values() if r.kind == "circulation"}
    if not circ:
        return xy, "no circulation on this floor: AVSU at the zone centre (engineer to place)"
    mask = np.isin(space.labels, list(circ))
    rr, cc = np.nonzero(mask)
    r0, c0 = space.cell_of(*xy)
    k = int(np.argmin((rr - r0) ** 2 + (cc - c0) ** 2))
    p = space.xy_of(rr[k], cc[k])
    return p, f"circulation cell nearest the zone centre ({math.dist(p, xy) * f:.1f} m away)"
