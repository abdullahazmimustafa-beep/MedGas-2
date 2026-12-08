"""Which floor cells a forbidden-room rule closes (v3.1), shared by the router and the rule check.

A region whose every room name matches is closed whole. A region holding a matching name and other names (a
patient room drawn open to its toilet) is divided among its names, each cell going to the nearest name; only the
share of the matching names is closed. Without the positions of the names such a region cannot be divided: it stays
open and is returned in ``undivided`` for the engineer.
"""
from __future__ import annotations

import re

import numpy as np


def forbidden_mask(space, regexes, label_xy=None, unit_points=None):
    """(mask at the space's cell resolution, undivided region ids). ``unit_points``: connection points of the
    terminal units the engineer marked; a unit inside a region is evidence that its side of the region is a room,
    so it takes part in the division like a room name that is not forbidden."""
    rx = [re.compile(r, re.I) for r in regexes]
    mask = np.zeros(space.labels.shape, bool)
    undivided = []
    units = {}
    for (x, y) in unit_points or ():
        c = int((x - space.origin[0]) // space.cell); r = int((y - space.origin[1]) // space.cell)
        if 0 <= r < space.labels.shape[0] and 0 <= c < space.labels.shape[1] and space.labels[r, c] > 0:
            units.setdefault(int(space.labels[r, c]), []).append((x, y))
    for rid, reg in space.regions.items():
        if not reg.labels:
            continue
        hit = [any(r.search(t) for r in rx) for _, t in reg.labels]
        if not any(hit):
            continue
        m = space.labels == int(rid[1:])
        extra = units.get(int(rid[1:]), [])
        if all(hit) and not extra:
            mask |= m
            continue
        pts = [(label_xy or {}).get(tid) for tid, _ in reg.labels]
        if any(p is None for p in pts):
            undivided.append(rid)
            continue
        pts = pts + extra; hit = hit + [False] * len(extra)
        rr, cc = np.nonzero(m)
        x = space.origin[0] + (cc + 0.5) * space.cell; y = space.origin[1] + (rr + 0.5) * space.cell
        near = np.zeros(len(rr), int); best = np.full(len(rr), np.inf)
        for i, p in enumerate(pts):
            d = (x - p[0]) ** 2 + (y - p[1]) ** 2
            better = d < best
            near[better] = i; best[better] = d[better]
        closed = np.isin(near, [i for i, h in enumerate(hit) if h])
        mask[rr[closed], cc[closed]] = True
    return mask, undivided
