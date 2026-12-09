"""Pipe graph of one gas layer.

Rules: a LINE/LWPOLYLINE on a gas layer is a pipe run. Two runs are joined when an endpoint of one coincides with an
endpoint of the other, or lies on the interior of the other (tee), within ``tol`` drawing units. Runs that merely
cross (no endpoint on the other) are NOT joined: a visual crossing is not a connection.
"""
import math
from collections import defaultdict

from . import geom


class Graph:
    def __init__(self, gas, tol):
        self.gas = gas
        self.tol = tol
        self.segs = []          # (p, q, handle)
        self.nodes = []         # node coordinates, drawing units
        self._grid = defaultdict(list)
        self.adj = defaultdict(dict)  # node -> {node: length in drawing units}
        self.edge_handle = {}

    # -- node registry with spatial hashing
    def _key(self, p):
        c = max(self.tol, 1.0) * 4
        return (int(math.floor(p[0] / c)), int(math.floor(p[1] / c)))

    def node(self, p):
        kx, ky = self._key(p)
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for i in self._grid[(kx + dx, ky + dy)]:
                    q = self.nodes[i]
                    if abs(q[0] - p[0]) <= self.tol and abs(q[1] - p[1]) <= self.tol:
                        return i
        self.nodes.append((p[0], p[1]))
        i = len(self.nodes) - 1
        self._grid[(kx, ky)].append(i)
        return i

    def add_run(self, pts, handle):
        for i in range(len(pts) - 1):
            p, q = tuple(pts[i]), tuple(pts[i + 1])
            if geom.seg_len(p, q) < 1e-6:
                continue
            self.segs.append((p, q, handle))

    def build(self):
        ends = []
        for p, q, h in self.segs:
            ends.append(p)
            ends.append(q)
        # split every segment at any endpoint lying on its interior
        for p, q, h in self.segs:
            cuts = [(0.0, p), (1.0, q)]
            L = geom.seg_len(p, q)
            xmin, xmax = min(p[0], q[0]) - self.tol, max(p[0], q[0]) + self.tol
            ymin, ymax = min(p[1], q[1]) - self.tol, max(p[1], q[1]) + self.tol
            for e in ends:
                if not (xmin <= e[0] <= xmax and ymin <= e[1] <= ymax):
                    continue
                d, t = geom.point_seg_dist(e, p, q)
                if d <= self.tol and self.tol < t * L < L - self.tol:
                    cuts.append((t, (p[0] + t * (q[0] - p[0]), p[1] + t * (q[1] - p[1]))))
            cuts.sort(key=lambda c: c[0])
            for (t0, a), (t1, b) in zip(cuts, cuts[1:]):
                if t1 - t0 <= 0:
                    continue
                na, nb = self.node(a), self.node(b)
                if na == nb:
                    continue
                w = geom.seg_len(a, b)
                if nb not in self.adj[na] or w < self.adj[na][nb]:
                    self.adj[na][nb] = w
                    self.adj[nb][na] = w
                    self.edge_handle[(min(na, nb), max(na, nb))] = h
        return self

    # -- queries
    def components(self):
        seen, comps = set(), []
        for s in list(self.adj):
            if s in seen:
                continue
            stack, comp = [s], []
            seen.add(s)
            while stack:
                u = stack.pop()
                comp.append(u)
                for v in self.adj[u]:
                    if v not in seen:
                        seen.add(v)
                        stack.append(v)
            comps.append(comp)
        return comps

    def length(self, comp):
        s = set(comp)
        return sum(w for u in comp for v, w in self.adj[u].items() if v in s) / 2.0


def build_graph(runs, gas, tol):
    """runs: [(points, handle)] of one gas on one sheet -> built Graph."""
    g = Graph(gas, tol)
    for pts, handle in runs:
        g.add_run(pts, handle)
    return g.build()
