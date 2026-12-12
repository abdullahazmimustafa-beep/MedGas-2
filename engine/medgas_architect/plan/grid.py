"""Routing cost grid of one floor, derived from the understanding (never from any historical pipe).

Interface: ``RoutingGrid.from_space(space, f, prefs) ``; ``grid.path(a, b, reuse=None)`` returns an orthogonal
cell path with bend penalties (A* over (cell, direction) states), or None with the reason.

Mandatory constraints (hard: cells are impassable)
  - structure (columns, concrete) dilated by the pipe clearance
  - outside the building envelope
  - regions classified ``prohibited`` or ``shaft`` that hold no target of the path (a target inside one may
    be reached, but the route may not pass through another prohibited space)
Preferences (costs; configurable, see config/engineering.json ``routing_preferences``)
  - circulation cells cheap, room interiors dearer (organised distribution along corridors)
  - crossing a wall line costs extra (so room entry falls on door openings where they exist; a wall
    penetration remains allowed because ceiling-void pipes do pass partitions)
  - each 90-degree bend costs extra; cells already carrying the network cost less (shared routes)
Tie-break: heap entries carry (f, g, row, col, dir) so equal costs resolve by position, deterministically.
"""
from __future__ import annotations

import heapq
import math
from dataclasses import dataclass, field

import numpy as np

DIRS = ((0, 1), (1, 0), (0, -1), (-1, 0))


@dataclass
class Prefs:
    cell_m: float = 0.25
    clearance_m: float = 0.10
    cost_circulation: float = 1.0
    cost_room: float = 3.0
    cost_unlabelled: float = 2.0
    cost_wall_cross: float = 8.0
    cost_bend: float = 6.0
    reuse_factor: float = 0.25
    bundle_half_width_m: float = 0.0     # set by the generator: half-width of the parallel gas bundle
    envelope_clearance: bool = True      # B1: a node is passable only when every gas of the bundle drawn at it lies
                                         # in the building (off for the engineer-style export, which fits offsets)
    corridor_band_m: tuple = (0.4, 1.3)  # RP-04: preferred distance of a corridor run from the nearest wall
    cost_corridor_off_band: float = 0.6  # extra cost per corridor cell outside that band
    cost_restricted: float = 6.0         # extra cost per cell in a space that needs permission (car park ...)
    avsu_spacing_m: float = 1.0          # minimum distance between two AVSU points on a floor (separate valve nodes)
    band_everywhere: bool = False        # v3.0: the wall band applies in rooms too (the engineer runs inside rooms)
    rule_forbidden: list = field(default_factory=list)   # v3.0 engineer rules: room-name regexes closed to pipes
    rule_room_cost: list = field(default_factory=list)   # v3.0 engineer rules: [(room-name regex, cost factor)]
    rule_forbidden_boxes: list = field(default_factory=list)   # v3.1 engineer rules: plan boxes (drawing units) closed to pipes
    label_xy: dict = field(default_factory=dict)         # v3.1: text id -> (x, y), to divide a region among its room names
    unit_xy: list = field(default_factory=list)          # v3.1: marked terminal units (evidence of a room in a mixed region)
    corridor_only: dict = None                           # 5.0: {floor: {"corridor": mask, "rooms": {region number: mask}}} (fine cells):
                                                         # the bundle only in confirmed corridors, a room only by its corridor door
    fallback: bool = False                               # 5.2: what the strict rules cannot route is routed in passes (room, wall,
                                                         # direct), each edge carrying its level ("route"); never a missing pipe
    cost_wall_fallback: float = 400.0                    # 5.2, provisional: a wall cell in the "wall" pass costs this much, so
                                                         # the route crosses as few walls as it can and takes openings first

    @staticmethod
    def from_style(style, base=None, project=None):
        """v3.0: preferences from config/learned_style.json (measured on the engineer's drawings):
        the wall band is the measured p25-p75 offset of runs from the wall they follow, in every space;
        rooms cost little more than corridors (he routes through rooms: most of his pipe length is in rooms)."""
        p = base or Prefs()
        w = (style or {}).get("wall_offset_m") or {}
        if "p25" in w and "p75" in w:
            p.corridor_band_m = (float(w["p25"]), float(w["p75"]))
        p.band_everywhere = True
        rp = (style or {}).get("router_preferences") or {}
        for k, v in rp.items():
            if hasattr(p, k) and not isinstance(v, dict):
                setattr(p, k, tuple(v) if isinstance(v, (list, tuple)) else v)
        for k, v in (project or {}).items():           # the project's own settings beat the learned style
            if hasattr(p, k):
                setattr(p, k, tuple(v) if isinstance(v, (list, tuple)) else v)
        return p

    @staticmethod
    def from_dict(d):
        p = Prefs()
        for k, v in (d or {}).items():
            if hasattr(p, k):
                setattr(p, k, tuple(v) if isinstance(v, (list, tuple)) else float(v))
        return p


class RoutingGrid:
    def __init__(self, space, f, prefs: Prefs):
        from scipy import ndimage
        self.space, self.f, self.p = space, f, prefs
        k = max(1, int(round(prefs.cell_m / (space.cell * f))))
        self.k = k
        ny, nx = space.shape[0] // k, space.shape[1] // k
        self.shape = (ny, nx)
        self.cell = space.cell * k
        self.origin = space.origin

        def pool(a, fn):
            return fn(a[:ny * k, :nx * k].reshape(ny, k, nx, k), axis=(1, 3))
        # Clearance is applied to the whole parallel bundle, not to its centre line: an offset pipe must also keep
        # clear of structure (a valid centre line does not make the offset pipes valid).
        cl = max(1, int(math.ceil((prefs.clearance_m + prefs.bundle_half_width_m) / (space.cell * f))))
        struct = ndimage.binary_dilation(space.structure, iterations=cl)
        self.bundle_cells = int(math.ceil(prefs.bundle_half_width_m / (space.cell * k * f))) if prefs.bundle_half_width_m else 0
        self.hard = pool(struct, np.any)
        # v2.1: a partition wall inside the building envelope belongs to the building (crossable at cost_wall_cross,
        # reported to the engineer by the verifier); only structure is hard. Before, wall cells counted as outside,
        # so thick walls made every partition an impassable obstacle.
        out_ids = [int(r.id[1:]) for r in space.regions.values() if r.kind in ("outside", "exterior")]
        occ = space.inside | (space.labels > 0)
        building = ndimage.binary_fill_holes(space.barrier | (occ & ~np.isin(space.labels, out_ids)))
        occ = (occ | (building & space.barrier & ~space.structure)) & ~np.isin(space.labels, out_ids)
        self.inside = pool(occ, np.mean) > 0.5
        # B1: where the gas bundle drawn at a cell would leave the building, the cell is closed to pipes, also for a
        # route allowed into its own room (``passable(allow_regions=...)``)
        self.bundle_fits = np.ones((ny, nx), bool)
        if prefs.envelope_clearance and prefs.bundle_half_width_m > 0:
            self.bundle_fits = ~self._bundle_leaves_building(np.isin(space.labels, out_ids), prefs.bundle_half_width_m / f)
            self.inside &= self.bundle_fits
        self.wall = pool(space.barrier & ~space.structure, np.any)
        lab = space.labels[:ny * k, :nx * k].reshape(ny, k, nx, k)[:, k // 2, :, k // 2]
        self.labels = lab
        kinds = {int(r.id[1:]): r.kind for r in space.regions.values()}
        cost = np.full((ny, nx), prefs.cost_unlabelled)
        self.blocked_kind = np.zeros((ny, nx), bool)
        for rid, kind in kinds.items():
            m = lab == rid
            if kind == "circulation":
                cost[m] = prefs.cost_circulation
            elif kind in ("clinical", "non_clinical", "source_room"):
                cost[m] = prefs.cost_room
            elif kind in ("prohibited", "shaft"):
                self.blocked_kind |= m
            elif kind in ("outside", "exterior"):
                self.inside[m] = False
        for r_ in space.regions.values():
            if any("restricted space" in n for n in r_.notes):
                cost[lab == int(r_.id[1:])] += prefs.cost_restricted
        if prefs.rule_forbidden or prefs.rule_room_cost:      # v3.0: the engineer's rules on named rooms
            import re as _re
            for r_ in space.regions.values():
                text = " ".join(t for _, t in r_.labels)
                if not text:
                    continue
                m = lab == int(r_.id[1:])
                for rx, k in prefs.rule_room_cost:
                    if _re.search(rx, text, _re.I):
                        cost[m] *= k
        if self.bundle_cells:
            self.blocked_kind = ndimage.binary_dilation(self.blocked_kind, iterations=self.bundle_cells)
        # v3.1: what the engineer's rules close stays closed, even to reach a unit (strict)
        self.rule_blocked = np.zeros((ny, nx), bool)
        self.rule_undivided = []
        self.rule_fine = None
        self.rule_boxes = list(prefs.rule_forbidden_boxes)
        if prefs.rule_forbidden:
            from ..rules.spaces import forbidden_mask
            fm, self.rule_undivided = forbidden_mask(space, prefs.rule_forbidden, prefs.label_xy, prefs.unit_xy)
            self.rule_blocked |= fm[:ny * k, :nx * k].reshape(ny, k, nx, k)[:, k // 2, :, k // 2]
            self.rule_fine = fm                           # at the space's own resolution (for the drop to a unit)
            if self.bundle_cells:                         # no line of the bundle over the closed space either
                self.rule_blocked = ndimage.binary_dilation(self.rule_blocked, iterations=self.bundle_cells)
        for bx in prefs.rule_forbidden_boxes:                 # v3.1: fixtures the engineer closes (basins, sinks); the
            hw = prefs.bundle_half_width_m / f            # the fixture's box widened by the bundle half-width
            c0 = int(math.floor((bx[0] - hw - self.origin[0]) / self.cell)); c1 = int(math.floor((bx[2] + hw - self.origin[0]) / self.cell))
            r0 = int(math.floor((bx[1] - hw - self.origin[1]) / self.cell)); r1 = int(math.floor((bx[3] + hw - self.origin[1]) / self.cell))
            if c1 < 0 or r1 < 0 or c0 >= nx or r0 >= ny:
                continue
            self.rule_blocked[max(r0, 0):min(r1, ny - 1) + 1, max(c0, 0):min(c1, nx - 1) + 1] = True
        # RP-04 (observed in two hospitals, configurable): corridor runs keep a band from the corridor wall
        circ_mask = np.zeros((ny, nx), bool)
        for rid, kind in kinds.items():
            if kind == "circulation":
                circ_mask |= lab == rid
        band_mask = (self.inside & ~self.wall) if prefs.band_everywhere else circ_mask
        if band_mask.any():
            dist_m = ndimage.distance_transform_edt(~self.wall) * self.cell * f
            lo, hi = prefs.corridor_band_m
            cost[band_mask & ((dist_m < lo) | (dist_m > hi))] += prefs.cost_corridor_off_band
        cost[self.wall] += prefs.cost_wall_cross
        self.base = cost
        self.reuse = np.zeros((ny, nx), bool)
        # Network ownership (v2.0, fixes AVSU bypass): owner id per cell (-1 free) and the axis of the owner's run
        # through the cell (1 horizontal, 2 vertical, 4 vertex = end or bend). A path may share cells only with
        # its own network; it may cross another network only straight and perpendicular, where that network has no
        # vertex, so the exported lines cross without a common node (a crossing is not a connection).
        self.owner = np.full((ny, nx), -1, np.int32)
        self.axis = np.zeros((ny, nx), np.int8)

    # coordinates
    def _bundle_leaves_building(self, outside, h):
        """B1: True at the cells where the parallel gas bundle drawn at the cell centre would leave the building.
        The generator offsets gas i by (k_i * s, -k_i * s), so the bundle at a node is the diagonal piece from
        (x - h, y + h) to (x + h, y - h), ``h`` its half-width per axis (drawing units). It is sampled every half
        fine cell against ``outside`` (fine cells of regions read as outside or exterior, the same test the
        independent check applies; beyond the raster counts as outside). A
        centre line that keeps clear of the envelope does not keep the offset pipes inside it: on a drawing turned
        at an angle a cell centre can stand closer to an oblique outer wall than the bundle reaches."""
        sp = self.space
        ny, nx = self.shape
        cy = sp.origin[1] + (np.arange(ny) + 0.5) * self.cell
        cx = sp.origin[0] + (np.arange(nx) + 0.5) * self.cell
        m = max(2, int(math.ceil(2 * h * math.sqrt(2) / (sp.cell / 2)))) + 1
        out = np.zeros((ny, nx), bool)
        for t in np.linspace(-1.0, 1.0, m):
            fr = np.floor((cy - t * h - sp.origin[1]) / sp.cell).astype(int)
            fc = np.floor((cx + t * h - sp.origin[0]) / sp.cell).astype(int)
            okr = (fr >= 0) & (fr < outside.shape[0]); okc = (fc >= 0) & (fc < outside.shape[1])
            hit = np.ones((ny, nx), bool)
            hit[np.ix_(okr, okc)] = outside[np.ix_(fr[okr], fc[okc])]
            out |= hit
        return out

    def pooled_all(self, fine):
        """5.0: a routing cell is allowed only when every fine cell of it is (no cell that holds a wall cell)."""
        ny, nx = self.shape
        k = self.k
        return fine[:ny * k, :nx * k].reshape(ny, k, nx, k).all(axis=(1, 3))

    def rc(self, x, y):
        return (int((y - self.origin[1]) / self.cell), int((x - self.origin[0]) / self.cell))

    def xy(self, r, c):
        return (self.origin[0] + (c + 0.5) * self.cell, self.origin[1] + (r + 0.5) * self.cell)

    def passable(self, allow_regions=()):
        ok = self.inside & ~self.hard & ~self.blocked_kind
        for rid in allow_regions:
            ok |= (self.labels == rid) & ~self.hard & self.bundle_fits
        return ok & ~self.rule_blocked

    def closed_by_rule(self, x, y):
        """True when the point lies in a space or over a fixture the engineer's rules close (exact, not widened)."""
        if any(b[0] <= x <= b[2] and b[1] <= y <= b[3] for b in self.rule_boxes):
            return True
        if self.rule_fine is None:
            return False
        c = int((x - self.space.origin[0]) // self.space.cell); r = int((y - self.space.origin[1]) // self.space.cell)
        return 0 <= r < self.rule_fine.shape[0] and 0 <= c < self.rule_fine.shape[1] and bool(self.rule_fine[r, c])

    def nearest_free(self, x, y, ok, max_m=3.0):
        r0, c0 = self.rc(x, y)
        R = int(max_m / (self.cell * self.f)) + 1
        best = None
        for dr in range(-R, R + 1):
            for dc in range(-R, R + 1):
                r, c = r0 + dr, c0 + dc
                if 0 <= r < self.shape[0] and 0 <= c < self.shape[1] and ok[r, c]:
                    d = dr * dr + dc * dc
                    if best is None or (d, r, c) < best:
                        best = (d, r, c)
        return (best[1], best[2]) if best else None

    def nearest_free_main(self, x, y, ok, max_m=3.0, min_share=0.05):
        """v2.1: nearest passable cell that lies in a component holding at least ``min_share`` of all passable cells
        (a point projected from another floor can fall into a pocket enclosed by walls)."""
        from scipy import ndimage
        lab, n = ndimage.label(ok)
        if n == 0:
            return None
        sizes = np.bincount(lab.ravel()); sizes[0] = 0
        main = sizes >= max(1, min_share * sizes.sum())
        return self.nearest_free(x, y, ok & main[lab], max_m)

    @staticmethod
    def search_budget(ok):
        """Expansions allowed to one search: every (cell, direction) state of the floor once, so a search ends with
        a route or with 'no route', never on an arbitrary limit (v3.0: a plant room far from the riser failed)."""
        return max(2_000_000, 4 * int(ok.sum()) + 1)

    def path(self, a_rc, targets, ok, max_expand=None, own=None):
        """A* from a_rc to the nearest of ``targets`` (set of cells). Returns (cells, cost) or (None, reason).
        ``own``: owner ids of the network being extended. When given, cells of other networks are entered only by
        a straight perpendicular crossing at a non-vertex cell, and only own cells get the re-use discount."""
        if not targets:
            return None, "no target cell"
        if max_expand is None:
            max_expand = self.search_budget(ok)
        if tuple(a_rc) not in targets:
            # a target outside every passable component the start opens onto is refused at once (a failed search
            # would otherwise visit the whole floor)
            from scipy import ndimage
            comp, _ = ndimage.label(ok)
            r0, c0 = a_rc
            mine = {comp[r, c] for r, c in ((r0, c0), (r0 + 1, c0), (r0 - 1, c0), (r0, c0 + 1), (r0, c0 - 1))
                    if 0 <= r < self.shape[0] and 0 <= c < self.shape[1] and ok[r, c]}
            if not any(0 <= r < self.shape[0] and 0 <= c < self.shape[1] and ok[r, c] and comp[r, c] in mine for r, c in targets):
                return None, "no passable route (blocked by structure, envelope or prohibited spaces)"
        tr = np.array([t[0] for t in targets]); tc = np.array([t[1] for t in targets])
        if len(targets) > 64:
            idx = np.argsort((tr - a_rc[0]) ** 2 + (tc - a_rc[1]) ** 2)[:64]
            tr, tc = tr[idx], tc[idx]

        cost = self.base.copy()
        if own is None:
            cost[self.reuse] *= self.p.reuse_factor
            foreign = None
        else:
            mine = np.isin(self.owner, list(own))
            cost[self.reuse & mine] *= self.p.reuse_factor
            foreign = (self.owner >= 0) & ~mine
        # no step costs less than the cheapest passable cell; the heuristic is admissible when it sees every target
        # (64 or fewer; beyond that only the 64 nearest the start are used, which can over-estimate)
        step_min = float(cost[ok].min()) if ok.any() else self.p.cost_circulation * self.p.reuse_factor

        def h(r, c):
            return float(np.min(np.abs(tr - r) + np.abs(tc - c))) * step_min
        start = (a_rc[0], a_rc[1], -1)
        g = {start: 0.0}
        prev = {}
        heap = [(h(*a_rc), 0.0, a_rc[0], a_rc[1], -1)]
        tset = set(targets)
        n = 0
        while heap:
            fsc, gs, r, c, d = heapq.heappop(heap)
            if g.get((r, c, d), math.inf) < gs:
                continue
            if (r, c) in tset:
                cells = [(r, c)]
                key = (r, c, d)
                while key in prev:
                    key = prev[key]
                    cells.append((key[0], key[1]))
                cells.reverse()
                return cells, gs
            n += 1
            if n > max_expand:
                return None, "search limit reached"
            in_foreign = foreign is not None and foreign[r, c] and (r, c) != tuple(a_rc)
            for nd, (dr, dc) in enumerate(DIRS):
                rr, cc = r + dr, c + dc
                if not (0 <= rr < self.shape[0] and 0 <= cc < self.shape[1]) or not ok[rr, cc]:
                    continue
                if in_foreign and nd != d:
                    continue                                   # no bend inside another network's cell
                if foreign is not None and foreign[rr, cc] and (rr, cc) not in tset:
                    ax = self.axis[rr, cc]
                    if ax & 4 or ax & (1 if dr == 0 else 2) or ax == 0:
                        continue                               # only a perpendicular crossing of a straight run
                step = cost[rr, cc] + (self.p.cost_bend if d not in (-1, nd) else 0.0)
                ng = gs + step
                key = (rr, cc, nd)
                if ng < g.get(key, math.inf):
                    g[key] = ng
                    prev[key] = (r, c, d)
                    heapq.heappush(heap, (ng + h(rr, cc), ng, rr, cc, nd))
        return None, "no passable route (blocked by structure, envelope or prohibited spaces)"

    def mark(self, cells, owner=None):
        for i, (r, c) in enumerate(cells):
            self.reuse[r, c] = True
            if owner is None:
                continue
            if self.owner[r, c] < 0:
                self.owner[r, c] = owner
            if i == 0 or i == len(cells) - 1:
                self.axis[r, c] |= 4
                continue
            p, q = cells[i - 1], cells[i + 1]
            a1 = 1 if p[0] == r else 2
            a2 = 1 if q[0] == r else 2
            self.axis[r, c] |= a1 if a1 == a2 else 4


def simplify(points):
    """Drop collinear interior points of an orthogonal polyline."""
    if len(points) < 3:
        return list(points)
    out = [points[0]]
    for i in range(1, len(points) - 1):
        a, b, c = out[-1], points[i], points[i + 1]
        if abs((b[0] - a[0]) * (c[1] - b[1]) - (b[1] - a[1]) * (c[0] - b[0])) > 1e-9:
            out.append(b)
    out.append(points[-1])
    return out
