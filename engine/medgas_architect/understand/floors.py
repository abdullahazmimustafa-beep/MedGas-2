"""Floor separation and drawing-unit determination.

Interface: ``find_floors(drawing, metres_per_unit) -> [Floor]``.

General rule (no coordinates, no names): a sheet may hold several floor plans side by side. Floors are the
large connected regions of top-level line work after closing gaps narrower than ``gap_m``; regions much
smaller than the largest one are kept as ``auxiliary`` regions (details, legends, plant layouts), never
silently dropped. A floor's name comes from the largest-height text matching the configured floor-title
pattern that lies inside the region or within one title band below/above it; if none matches, the floor is
named by its left-to-right order and flagged ``name_inferred``.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field

import numpy as np

from .extract import conventions

GAP_M = 4.0            # corridors, courtyards and drawing gaps narrower than this do not split a floor (assumption)
CELL_M = 1.0
MIN_FLOOR_SHARE = 0.15  # a region below 15% of the largest region's area is auxiliary (assumption, reported)
MIN_TITLED_SHARE = 0.03  # a titled region at least 3% of the largest plan is a floor (towers over podiums)
SPLIT_EMPTY_SHARE = 0.10  # a band with at most 10% of a plan's usual line work between two floor titles splits a region


@dataclass
class Floor:
    id: str
    name: str
    name_basis: str
    bbox: tuple              # drawing units
    area_m2: float
    auxiliary: bool = False
    order: int = 0
    level_index: int | None = None
    notes: list = field(default_factory=list)


_ORDER_WORDS = [("BASEM", -1), ("GROUND", 0), ("FIRST", 1), ("SECOND", 2), ("THIRD", 3), ("FOURTH", 4), ("FIFTH", 5),
                ("SIXTH", 6), ("ROOF", 99), ("MEZZ", 0.5)]


def level_of(name):
    u = name.upper()
    for w, lvl in _ORDER_WORDS:
        if w in u:
            return lvl
    m = re.search(r"(\d+)\s*(ST|ND|RD|TH)", u) or re.search(r"LEVEL\s*(-?\d+)", u)
    return int(m.group(1)) if m else None


def _is_frame(s, ext):
    """A sheet border: a horizontal or vertical segment spanning at least 80% of the drawing extent."""
    W, H = max(ext[2] - ext[0], 1e-9), max(ext[3] - ext[1], 1e-9)
    if abs(s[1] - s[3]) < 1e-6 * H and abs(s[2] - s[0]) >= 0.8 * W:
        return True
    if abs(s[0] - s[2]) < 1e-6 * W and abs(s[3] - s[1]) >= 0.8 * H:
        return True
    return False


SKIP_TOP_LEVEL = ("gas_network",)                          # the engineer's medical-gas marks never outline a floor
SKIP_IN_BLOCKS = ("gas_network", "annotation", "hidden")
BLOCK_EVIDENCE = ("wall", "structure", "door", "window")    # architecture: what makes a block an inserted plan


MAX_BLOCK_M = 1000.0    # a block larger than any building (a mis-scaled detail) never outlines a floor (assumption)


def is_oversized(b, f):
    return f is not None and max(b.bbox[2] - b.bbox[0], b.bbox[3] - b.bbox[1]) * f > MAX_BLOCK_M


def floor_line_work(d, f=None):
    """(top-level, inside-blocks) segments that outline floors: the architecture wherever it is drawn (architects
    often insert department plans as blocks). At the top level every layer but the medical-gas marks counts (as
    before v3.0). Inside blocks, wall/structure/door/window work counts, and the rest of the work of a block that
    holds such architecture (an inserted plan); a sheet frame or title-block table inserted as a block holds none
    and outlines nothing, nor does a furniture symbol. Sheet frames spanning the drawing and blocks larger than
    ``MAX_BLOCK_M`` at any depth (with ``f`` given) are left out. Built with arrays (no per-segment tuples): a large
    hospital drawing holds millions of segments."""
    from .rooms import layer_role
    by_id = {b.id: b for b in d.blocks}
    too_big = {}

    def oversized(bid):
        if bid not in too_big:
            b = by_id.get(bid)
            too_big[bid] = b is not None and (is_oversized(b, f) or (b.parent is not None and oversized(b.parent)))
        return too_big[bid]
    n = len(d.segments)
    A = np.fromiter((v for s in d.segments for v in s[:4]), float, count=4 * n).reshape(n, 4)
    code = {}
    for s in d.segments:
        if s[4] not in code:
            r = layer_role(s[4])
            code[s[4]] = (r in SKIP_TOP_LEVEL) * 1 + (r in SKIP_IN_BLOCKS) * 2 + (r in BLOCK_EVIDENCE) * 4
    # a block holds architecture when wall, structure, door or window work is drawn in it (at any depth): an inserted
    # plan. A sheet frame or a title-block table holds none, and a furniture symbol none either.
    has_arch = set()
    for s in d.segments:
        if s[5] is not None and code[s[4]] & 4 and s[5] not in has_arch:
            b = by_id.get(s[5])
            while b is not None and b.id not in has_arch:
                has_arch.add(b.id)
                b = by_id.get(b.parent) if b.parent else None

    def counts(s):
        c = code[s[4]]
        if s[5] is None:
            return not c & 1
        if oversized(s[5]) or c & 2:
            return False
        return bool(c & 4) or s[5] in has_arch
    skip = ~np.fromiter((counts(s) for s in d.segments), bool, count=n)
    is_top = np.fromiter((s[5] is None for s in d.segments), bool, count=n)
    ext = d.extents
    W, H = max(ext[2] - ext[0], 1e-9), max(ext[3] - ext[1], 1e-9)
    frame = (((np.abs(A[:, 1] - A[:, 3]) < 1e-6 * H) & (np.abs(A[:, 2] - A[:, 0]) >= 0.8 * W)) |
             ((np.abs(A[:, 0] - A[:, 2]) < 1e-6 * W) & (np.abs(A[:, 3] - A[:, 1]) >= 0.8 * H)))
    keep = ~skip & ~frame
    return A[keep & is_top], A[keep & ~is_top]


def _rasterise(grid, S, x0, y0, cell, chunk=400_000):
    """Mark every grid cell a segment passes through (samples one cell apart, both ends included)."""
    ny, nx = grid.shape
    for k in range(0, len(S), chunk):
        A = S[k:k + chunk]
        n = np.maximum(2, (np.hypot(A[:, 2] - A[:, 0], A[:, 3] - A[:, 1]) / cell).astype(int) + 1)
        idx = np.repeat(np.arange(len(A)), n)
        first = np.repeat(np.cumsum(n) - n, n)
        t = (np.arange(int(n.sum())) - first) / np.repeat(n - 1, n)
        tx = A[idx, 0] + t * (A[idx, 2] - A[idx, 0]); ty = A[idx, 1] + t * (A[idx, 3] - A[idx, 1])
        r = ((ty - y0) / cell).astype(int); c = ((tx - x0) / cell).astype(int)
        ok = (r >= 0) & (r < ny) & (c >= 0) & (c < nx)
        grid[r[ok], c[ok]] = True


def _split_between_titles(closed, grid, titles, x0, y0, cell):
    """A region holding the titles of floors of different levels is cut at the emptiest band between two such
    titles when that band is nearly empty (at most SPLIT_EMPTY_SHARE of the region's usual line work per row or
    column): two plans joined by a stray line or a section outline stay two floors. Titles are those within the
    naming band of the region and at least half as tall as its tallest title."""
    from scipy import ndimage
    lab, _ = ndimage.label(closed)
    out = closed.copy()
    for i, sl in enumerate(ndimage.find_objects(lab), 1):
        if sl is None:
            continue
        r0, r1, c0, c1 = sl[0].start, sl[0].stop, sl[1].start, sl[1].stop
        h, w = r1 - r0, c1 - c0
        T = []
        for t in titles:
            c, r = (t.x - x0) / cell, (t.y - y0) / cell
            lv = level_of(t.text)
            if lv is not None and c0 - 0.05 * w <= c <= c1 + 0.05 * w and r0 - 0.25 * h <= r <= r1 + 0.25 * h:
                T.append((r - r0, c - c0, t.height, lv))
        if len({t[3] for t in T}) < 2:
            continue
        T = [t for t in T if t[2] >= 0.5 * max(t[2] for t in T)]
        if len({t[3] for t in T}) < 2:
            continue
        mask = lab[sl] == i
        raw = grid[sl] & mask
        rows = (max(t[0] for t in T) - min(t[0] for t in T)) >= (max(t[1] for t in T) - min(t[1] for t in T))
        ax = 0 if rows else 1
        occ = raw.sum(axis=1 - ax)
        if not (occ > 0).any():
            continue
        ref = float(np.median(occ[occ > 0]))
        used = np.flatnonzero(occ > 0)
        first, last = int(used[0]), int(used[-1])        # never cut in the dilation padding around the line work
        T.sort(key=lambda t: (t[ax], t[3]))
        for a, b in zip(T, T[1:]):
            if a[3] == b[3]:
                continue
            lo, hi = max(first + 1, int(math.floor(a[ax]))), min(last, int(math.ceil(b[ax])) + 1)
            if hi <= lo:
                continue
            k = lo + int(np.argmin(occ[lo:hi]))
            if occ[k] > SPLIT_EMPTY_SHARE * ref:
                continue
            cut = mask.copy()
            if rows:
                cut[k, :] = False
            else:
                cut[:, k] = False
            if ndimage.label(cut)[1] < 2:
                continue                                  # the band does not separate the plans
            if rows:
                out[r0 + k, c0:c1] &= ~mask[k, :]
            else:
                out[r0:r1, c0 + k] &= ~mask[:, k]
            mask = cut
    return out


def find_floors(d, f):
    from scipy import ndimage
    top, inner = floor_line_work(d, f)
    # the drawing window: top-level line work and the extents of the top-level blocks (blocks larger than any
    # building excluded); block line work is kept whole inside it
    boxes = np.array([b.bbox for b in d.blocks if b.depth == 0 and not is_oversized(b, f)], dtype=float).reshape(-1, 4)
    S = np.vstack([top, inner])
    xs = np.concatenate([S[:, 0], S[:, 2], boxes[:, 0], boxes[:, 2]])
    ys = np.concatenate([S[:, 1], S[:, 3], boxes[:, 1], boxes[:, 3]])
    if not len(xs):
        return []
    x0, y0 = xs.min(), ys.min()
    cell = CELL_M / f
    nx = int((xs.max() - x0) / cell) + 2; ny = int((ys.max() - y0) / cell) + 2
    grid = np.zeros((ny, nx), bool)
    _rasterise(grid, S, x0, y0, cell)
    r = max(1, int(round(GAP_M / 2 / CELL_M)))
    closed = ndimage.binary_dilation(grid, iterations=r)
    closed = ndimage.binary_fill_holes(closed)
    pat = re.compile(conventions()["floor_title_pattern"], re.I)
    titles = [t for t in d.texts if t.owner is None and pat.search(t.text) and len(t.text) <= 40]
    closed = _split_between_titles(closed, grid, titles, x0, y0, cell)
    lab, n = ndimage.label(closed)
    regions = []
    for i, sl in enumerate(ndimage.find_objects(lab), 1):
        if sl is None:
            continue
        area = float((lab[sl] == i).sum()) * CELL_M ** 2
        bx = (x0 + sl[1].start * cell, y0 + sl[0].start * cell, x0 + sl[1].stop * cell, y0 + sl[0].stop * cell)
        regions.append((area, bx))
    if not regions:
        return []
    big = max(a for a, _ in regions)
    regions = [r_ for r_ in regions if r_[0] >= 25.0]           # specks under 25 m2 are not plans
    regions.sort(key=lambda r_: (r_[1][0], r_[1][1]))
    floors = []
    used_titles = set()
    for k, (area, bx) in enumerate(regions):
        w, h = bx[2] - bx[0], bx[3] - bx[1]
        thin = min(w, h) * f < 2 * GAP_M          # a strip a few metres wide is a border or a section, not a plan
        aux = area < MIN_FLOOR_SHARE * big or thin
        band = 0.25 * h
        cands = [t for t in titles if bx[0] - 0.05 * w <= t.x <= bx[2] + 0.05 * w and bx[1] - band <= t.y <= bx[3] + band]
        cands.sort(key=lambda t: (-t.height, t.y))
        name, basis = None, "order"
        for t in ([] if (area < MIN_FLOOR_SHARE * big or min(w, h) * f < 2 * GAP_M) else cands):
            if t.id not in used_titles:
                name, basis = t.text.replace("\n", " ").strip(), f"title text {t.id} '{t.text}' (h={t.height:.3g})"
                used_titles.add(t.id)
                break
        if aux:
            name, basis = None, "order"
        big_t = [t for t in cands if t.height >= 0.5 * max((c.height for c in cands), default=0)]
        levels = sorted({lv for lv in (level_of(t.text) for t in big_t) if lv is not None})
        several = (["holds the titles of several floors (" + ", ".join(sorted({t.text.strip() for t in big_t})[:6])
                    + "): not split, no empty band between them; check the floors"] if len(levels) > 1 and not aux else [])
        floors.append(Floor(id=f"F{k + 1}", name=name or f"region {k + 1}", name_basis=basis, bbox=bx,
                            area_m2=round(area, 1), auxiliary=aux, order=k,
                            level_index=level_of(name) if name else None,
                            notes=([] if name else ["floor name inferred from order; confirm"]) +
                                  (["auxiliary region: smaller than 15% of the largest plan"] if aux else []) + several))
    # A floor of a tower over a podium can be far smaller than the largest plan: a region (not a strip, at least
    # MIN_TITLED_SHARE of the largest) that an unused floor title names is a floor. Larger regions choose first.
    used_h = [t.height for t in titles if t.id in used_titles]
    ref_h = float(np.median(used_h)) if used_h else max((t.height for t in titles), default=0.0)
    for fl in sorted(floors, key=lambda x: (-x.area_m2, x.order)):
        bx = fl.bbox
        w, h = bx[2] - bx[0], bx[3] - bx[1]
        if not fl.auxiliary or min(w, h) * f < 2 * GAP_M or fl.area_m2 < MIN_TITLED_SHARE * big:
            continue
        band = 0.25 * h
        cands = sorted((t for t in titles if t.id not in used_titles and level_of(t.text) is not None and t.height >= 0.5 * ref_h
                        and bx[0] - 0.05 * w <= t.x <= bx[2] + 0.05 * w and bx[1] - band <= t.y <= bx[3] + band),
                       key=lambda t: (-t.height, t.y, t.id))
        if not cands:
            continue
        t = cands[0]
        used_titles.add(t.id)
        fl.auxiliary = False
        fl.name, fl.name_basis = t.text.replace("\n", " ").strip(), f"title text {t.id} '{t.text}' (h={t.height:.3g})"
        fl.level_index = level_of(fl.name)
        fl.notes = ["smaller than 15% of the largest plan, kept as a floor because a floor title names it"]
    return floors


def determine_unit(d, declared=None):
    """Metres per drawing unit with its evidence. A declared unit wins but is checked; disagreement raises."""
    from ..legacy import medgas_units as U
    evidence = []
    # door blocks: median width of door-family blocks
    import statistics
    pats = [re.compile(p, re.I) for p in conventions()["symbol_vocabulary"]["door"]]
    doors = [b.obb[2] for b in d.blocks if any(p.search(b.family) for p in pats)]
    cands = (0.001, 0.01, 1.0)
    scores = {}
    w, h = d.extents[2] - d.extents[0], d.extents[3] - d.extents[1]
    for fct in cands:
        ok = True
        if doors:
            ok &= U.door_check(statistics.median(doors), fct)[0]
        # beds and columns: bed-like furniture 1.6–2.6 m long
        scores[fct] = ok
    if doors:
        evidence.append(f"{len(doors)} door blocks, median {statistics.median(doors):.4g} units")
    # furniture-size evidence: the commonest block footprint long side
    longs = sorted(b.obb[2] for b in d.blocks if b.depth == 0 and b.obb[2] > 0)
    if longs:
        med = longs[len(longs) // 2]
        for fct in cands:
            scores[fct] = scores[fct] and 0.15 <= med * fct <= 5.0
        evidence.append(f"median top-level block footprint {med:.4g} units")
    plausible = [fct for fct, ok in scores.items() if ok]
    if declared:
        fct = U.unit_to_m(declared)
        if plausible and fct not in plausible:
            raise U.UnitError(f"declared unit {declared} contradicts the drawing ({'; '.join(evidence)}); plausible: {plausible}")
        return fct, {"basis": "declared and checked", "evidence": evidence, "plausible": plausible}
    if len(plausible) == 1:
        return plausible[0], {"basis": "estimated (single plausible unit)", "evidence": evidence, "plausible": plausible}
    raise U.UnitError(f"drawing unit is ambiguous ({plausible}); declare it. Evidence: {'; '.join(evidence)}")
