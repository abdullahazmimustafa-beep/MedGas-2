"""Stage 3 — GENERATE. Converts the validated network plan into pipe geometry, deterministically.

Interface: ``generate(state, plan, prefs) -> Network`` (JSON-serialisable via ``network_json``).

Construction order on each floor (the hierarchy of the plan, not point-to-point shortest paths):
 1. backbone  : riser -> each AVSU, AVSUs taken in increasing distance; each new path ends on the tree already
                built (shared trunk); corridor cells are cheap, so the trunk follows circulation space.
 2. zone      : AVSU -> each room of the zone; each room path ends on the zone tree built so far.
 3. room      : inside a room the positions are joined by one shared room branch: the first position connects
                to the zone tree, the next ones connect to the nearest point of that room branch.
 4. terminal  : the last cell of a path is joined to the exact connection point (head-wall point or service
                symbol) by a straight drop.
A* is a local tool inside this hierarchy (grid.py). Every failure is recorded with demand, gas, floor and
reason; nothing is silently omitted.

The network is one centre-line topology shared by all gases of each demand; per-gas pipes are the centre line
translated by a gas-specific offset vector (``Prefs.gas_spacing_m``), which preserves connectivity and gives
parallel, coordinated runs on horizontal and vertical legs alike. The validator re-checks every offset pipe
against structure and the building envelope.
"""
from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass, field

import networkx as nx
import numpy as np

from ..plan.grid import RoutingGrid, Prefs, simplify

AVSU_OWNER = 100000  # owner id of an AVSU cell = AVSU_OWNER + zone owner id
BACKBONE = 0          # owner id of the riser/backbone network on the routing grid; zones get 1, 2, ...
GAS_ORDER = ["O2", "N2O", "MA4", "SA7", "VAC", "AGSS", "CO2"]
RANK_OF = {"strict": 0, "edited": 1, "room": 2, "wall": 3, "direct": 4}      # 5.2: route levels, most certain first


@dataclass
class Network:
    floors: dict = field(default_factory=dict)        # fid -> {"edges": [...], "failures": [...]}
    risers: dict = field(default_factory=dict)
    gas_offsets: dict = field(default_factory=dict)   # gas -> (dx, dy) in drawing units
    f: float = 1.0
    source: dict = field(default_factory=dict)


def _node(xy):
    return (round(xy[0], 4), round(xy[1], 4))


def reserve_terminals(grid, points_by_owner, half_width_m, margin_m=0.1):
    """Grid of owner ids (-1 = free): the cells whose centre lies within the bundle half-width (+ margin) of a
    terminal unit's connection point are kept for that unit's zone. Every gas of a unit ends at the unit's point,
    so another zone's bundle passing closer than its half-width would put one of its lines through that point."""
    res = np.full(grid.shape, -1, np.int32)
    d = (half_width_m + margin_m) / grid.f
    for owner in sorted(points_by_owner):
        for (x, y) in points_by_owner[owner]:
            r0, c0 = grid.rc(x - d, y - d); r1, c1 = grid.rc(x + d, y + d)
            for r in range(max(r0, 0), min(r1, grid.shape[0] - 1) + 1):
                for c in range(max(c0, 0), min(c1, grid.shape[1] - 1) + 1):
                    cx, cy = grid.xy(r, c)
                    if abs(cx - x) <= d + 1e-9 and abs(cy - y) <= d + 1e-9 and res[r, c] < 0:
                        res[r, c] = owner
    return res


def border_regions(sp):
    """5.2: the regions that reach the edge of the floor raster. A space inside a building is closed by its outer walls,
    so such a region is outside it (on one drawing the surroundings held the sheet title and were read as a room)."""
    L = sp.labels
    edge = np.concatenate([L[0, :], L[-1, :], L[:, 0], L[:, -1]])
    return {int(v) for v in np.unique(edge) if int(v) > 0}


def _route_floor(fid, sp, f, plan, prefs, zones_by_floor, dem, gases):
    """One floor of ``generate`` (5.1: floors are routed independently, so a floor whose inputs did not change is
    reused from the stage cache). Returns a namespace with floors[fid], risers (this floor) and source (cell_xy)."""
    from types import SimpleNamespace
    fn = SimpleNamespace(floors={}, risers={}, source={})
    grid = RoutingGrid(sp, f, prefs)
    edges, failures = [], []
    riser = plan["risers"].get(fid)
    tree = set()
    ok_base = grid.passable()
    co = (getattr(prefs, "corridor_only", None) or {}).get(fid)      # 5.0: corridors only (legend mode)
    corr_ok = grid.pooled_all(co["corridor"]) if co else None
    if co:
        ok_base = ok_base & corr_ok
    if riser is None:
        failures.append({"floor": fid, "what": "riser", "reason": "no riser planned for this floor"})
        fn.floors[fid] = {"edges": edges, "failures": failures}
        return fn
    fb = bool(getattr(prefs, "fallback", False))
    routes = {"riser": "strict", "zones": {}, "units": {}, "crossings": [], "violations": []}
    # Try a route that accommodates the entire drawn bundle before permitting
    # local offset reduction. A centre line at a door jamb can put an outer gas
    # through the adjacent partition even when both end points have clearance.
    clear = None
    if co and prefs.bundle_half_width_m > 0:
        from .clearance import bundle_cells
        clear = bundle_cells(grid, sp, prefs.bundle_half_width_m / f)
    outside = np.isin(grid.labels, sorted(border_regions(sp))) if fb else None     # closed to the room and wall passes

    def broken(xy, rule, who):
        """5.2: a mandatory rule broken by an ASSUMED-DIRECT piece: an item the engineer fixes at the edit stage."""
        x, y = float(xy[0]), float(xy[1])
        routes["violations"].append({"floor": fid, "xy": [x, y], "xy_m": [round(x * f, 2), round(y * f, 2)], "rule": rule, "who": str(who)})

    def clamp(xy):
        r, c = grid.rc(*xy)
        return (min(max(r, 0), grid.shape[0] - 1), min(max(c, 0), grid.shape[1] - 1))
    rcell = grid.nearest_free_main(*riser["xy"], ok_base, max_m=6.0)      # v2.1: never in an enclosed pocket
    if rcell is None and fb:                     # 5.2: the riser at the nearest free cell of a room, else across a wall
        for lvl, okr in (("room", grid.passable() & ~grid.wall & ~outside), ("wall", grid.passable() & ~outside)):
            rcell = grid.nearest_free_main(*riser["xy"], okr, max_m=50.0) or grid.nearest_free(*riser["xy"], okr, max_m=50.0)
            if rcell is not None:
                routes["riser"] = lvl
                break
        if rcell is None:                        # no legal cell at all: the riser where it was placed, ASSUMED-DIRECT
            rcell = clamp(riser["xy"])
            routes["riser"] = "direct"
            broken(grid.xy(*rcell), "the riser point is on no passable cell", "riser")
    if rcell is None:
        failures.append({"floor": fid, "what": "riser", "reason": "riser point not on a passable cell"})
        fn.floors[fid] = {"edges": edges, "failures": failures}
        return fn
    tree.add(rcell)
    RANK = {"strict": 0, "room": 1, "wall": 2, "direct": 3}

    def relaxed(level, allow, rok):
        ok = grid.passable(allow_regions=allow) & rok & ~outside
        return ok & ~grid.wall if level == "room" else ok

    def crossings(cells, level):
        for i, (r, c) in enumerate(cells):
            if grid.wall[r, c] and (i == 0 or not grid.wall[cells[i - 1]]):
                x, y = grid.xy(r, c)
                routes["crossings"].append({"floor": fid, "xy": [x, y], "xy_m": [round(x * f, 2), round(y * f, 2)], "level": level})

    def find(start, targets, ok, own, allow=(), rok=True):
        """5.2: strict first; then the room pass, then the wall pass (walls at a high cost: as few as possible)."""
        if clear is not None and clear[start]:
            cells, cost = grid.path(start, targets, ok & clear, own=own)
            if cells is not None:
                return cells, cost, "strict"
        cells, cost = grid.path(start, targets, ok, own=own)
        if cells is not None or not fb:
            return cells, cost, "strict"
        for lvl in ("room", "wall"):
            okr = relaxed(lvl, allow, rok)
            if not okr[start]:
                continue
            saved = grid.base
            if lvl == "wall":
                grid.base = saved + grid.wall * prefs.cost_wall_fallback
            try:
                cells, c2 = grid.path(start, targets, okr, own=own)
            finally:
                grid.base = saved
            if cells is not None:
                if lvl == "wall":
                    crossings(cells, lvl)
                return cells, c2, lvl
        return None, cost, None

    def start_cell(xy, ok, allow=(), rok=True, max_m=1.5):
        c = grid.nearest_free(*xy, ok, max_m=max_m)
        if c is not None or not fb:
            return c, "strict"
        for lvl in ("room", "wall"):
            c = grid.nearest_free(*xy, relaxed(lvl, allow, rok), max_m=max(max_m, 3.0))
            if c is not None:
                return c, lvl
        return None, None

    def direct(xy, targets, level, zone, region, gases):
        """5.2, last pass: an orthogonal L from the nearest routed point to ``xy``; its cells join the tree."""
        r0, c0 = grid.rc(*xy)
        r0, c0 = min(max(r0, 0), grid.shape[0] - 1), min(max(c0, 0), grid.shape[1] - 1)
        t = min(targets, key=lambda rc: (abs(rc[0] - r0) + abs(rc[1] - c0), rc))
        a = grid.xy(*t)
        b = grid.xy(r0, c0)                       # on cell centres: every cell the L passes joins it exactly (a later
        corner = (a[0], b[1])                     # branch may end on any of them; a node off the line would not join)
        L = [a, corner, b]
        pts = [p for i, p in enumerate(L) if i == 0 or math.dist(p, L[i - 1]) > 1e-9]
        if len(pts) >= 2:
            edges.append({"pts": pts, "level": level, "zone": zone, "region": region, "demand": None, "gases": list(gases), "route": "direct"})
        cells = []
        for p, q in zip(pts, pts[1:]):
            n = max(1, int(math.dist(p, q) / (grid.cell / 2)))
            for k in range(n + 1):
                rc = grid.rc(p[0] + (q[0] - p[0]) * k / n, p[1] + (q[1] - p[1]) * k / n)
                if 0 <= rc[0] < grid.shape[0] and 0 <= rc[1] < grid.shape[1] and (not cells or cells[-1] != rc):
                    cells.append(rc)
        for i, (r, c) in enumerate(cells):
            if grid.wall[r, c] and (i == 0 or not grid.wall[cells[i - 1]]):
                x, y = grid.xy(r, c)
                routes["crossings"].append({"floor": fid, "xy": [x, y], "xy_m": [round(x * f, 2), round(y * f, 2)], "level": "direct"})
        who = str(zone) + ("/" + str(region) if region else "")
        for rule, m in (("crosses structure (column or concrete)", grid.hard), ("passes outside the building", outside | ~grid.inside),
                        ("passes through a prohibited space or shaft", grid.blocked_kind), ("crosses a space the engineer's rules close", grid.rule_blocked)):
            hit = next((rc for rc in cells if m[rc]), None)
            if hit is not None:                  # one item per piece and rule, at its first cell
                broken(grid.xy(*hit), rule, who)
        return set(cells), b
    zone_owner = {}
    avsu_cells = [rcell]          # v2.1: no AVSU on (or within the AVSU spacing of) the riser node either
    grid.owner[rcell] = BACKBONE; grid.axis[rcell] |= 4
    fn.risers[fid] = {"xy": grid.xy(*rcell), "planned_xy": riser["xy"], "basis": riser["basis"],
                       "by_gas": {g: tuple(p) for g, p in (riser.get("by_gas") or {}).items()}}   # v3.2: drawn circles
    zones = sorted(zones_by_floor.get(fid, []), key=lambda z: (math.dist(z["avsu_xy"], riser["xy"]), z["id"]))
    # v3.1: the cells at each terminal unit belong to its zone (no other zone's bundle through a unit's point)
    zidx = {z["id"]: i + 1 for i, z in enumerate(zones)}
    reserved = reserve_terminals(grid, {zidx[z["id"]]: [tuple(dem[d_].xy) for d_ in z["demands"]] for z in zones}, prefs.bundle_half_width_m)
    reserved[rcell] = -1
    ok_all = ok_base
    ok_base = ok_all & (reserved < 0)
    # source connection on the source floor
    if plan["source"]["floor"] == fid and plan["source"]["xy"]:
        # A provisional reference at the riser has no surveyed plant pipe.
        scell = rcell if plan["source"].get("scope") == "riser_reference" else grid.nearest_free(
            *plan["source"]["xy"], ok_base, max_m=6.0)
        if scell is None:
            failures.append({"floor": fid, "what": "source", "reason": "no passable cell near the source"})
        elif scell != rcell:
            cells, cost = grid.path(scell, {rcell}, ok_base, own={BACKBONE})
            if cells:
                _add(edges, grid, cells, "backbone", "source", None, None, gases)
                tree |= set(cells); grid.mark(cells, BACKBONE)
            else:
                failures.append({"floor": fid, "what": "source-riser", "reason": cost})
        fn.source["cell_xy"] = grid.xy(*scell) if scell else None
    for z in zones:
        zg = z["gases"]
        rok = (reserved < 0) | (reserved == zidx[z["id"]])
        ok_base = ok_all & rok
        acell, alvl = start_cell(z["avsu_xy"], ok_base, rok=rok, max_m=3.0)
        if acell is None and fb:                 # 5.2: no legal cell near the valve box: where it stands, ASSUMED-DIRECT
            acell, alvl = clamp(z["avsu_xy"]), "direct"
            broken(grid.xy(*acell), "the valve box stands on no passable cell", z["id"])
        if acell is None:
            failures += [{"floor": fid, "zone": z["id"], "demand": d_, "what": "avsu", "reason": "AVSU point not passable"} for d_ in z["demands"]]
            continue
        # an AVSU must not sit on another zone's pipes nor on/next to another AVSU (each valve its own node)
        sep = max(1, int(math.ceil(prefs.avsu_spacing_m / (grid.cell * f))))
        near_avsu = np.zeros(grid.shape, bool)
        for (ar, ac) in avsu_cells:
            near_avsu[max(0, ar - sep):ar + sep + 1, max(0, ac - sep):ac + sep + 1] = True
        if grid.owner[acell] >= 0 or near_avsu[acell]:
            # v2.1: an AVSU stands on its own branch, never on an existing trunk cell (a valve on the trunk would
            # also isolate every zone fed through that cell)
            okA = ok_base if alvl == "strict" else relaxed(alvl, (), rok)
            acell = grid.nearest_free(*z["avsu_xy"], okA & (grid.owner < 0) & ~near_avsu, max_m=6.0)
            if acell is None and fb:
                acell = grid.nearest_free(*z["avsu_xy"], relaxed("wall", (), rok) & (grid.owner < 0) & ~near_avsu, max_m=12.0)
                alvl = "wall" if acell is not None else alvl
            if acell is None:
                failures += [{"floor": fid, "zone": z["id"], "demand": d_, "what": "avsu", "reason": "no free cell for the AVSU"} for d_ in z["demands"]]
                continue
        cells, cost, zlvl = find(acell, tree, ok_base, {BACKBONE}, rok=rok)
        if cells is None and fb:
            dc, _ = direct(grid.xy(*acell), tree, "backbone", z["id"], None, zg)
            tree |= dc
            zlvl = "direct"
        elif cells is None:
            failures += [{"floor": fid, "zone": z["id"], "demand": d_, "what": "backbone", "reason": cost} for d_ in z["demands"]]
            continue
        else:
            _add(edges, grid, cells[::-1], "backbone", z["id"], None, None, zg, route=zlvl if fb else None)
            tree |= set(cells); grid.mark(cells, BACKBONE)
        zlvl = max((zlvl, alvl, routes["riser"]), key=RANK.get)
        routes["zones"][z["id"]] = zlvl
        zown = zone_owner.setdefault(z["id"], len(zone_owner) + 1)
        avsu_cells.append(acell)
        # the AVSU is a leaf of the backbone: no later backbone may join at or through it (it would then be
        # downstream of this zone's valve). Only this zone's branches reach it, as their target.
        tree.discard(acell)
        grid.owner[acell] = AVSU_OWNER + zown; grid.axis[acell] |= 4
        ztree = {acell}
        z["avsu_cell_xy"] = grid.xy(*acell)
        for room in sorted(z["rooms"], key=lambda r: (min(math.dist(dem[d_].xy, z["avsu_xy"]) for d_ in r["demands"]), r["region"])):
            rid = int(room["region"][1:]) if room["region"].startswith("R") else None
            ok = grid.passable(allow_regions=(rid,) if rid else ()) & rok
            if co:                                   # 5.0: into the room only through its corridor door, never through a wall
                rm = co["rooms"].get(rid)
                ok = ok & (corr_ok | (grid.pooled_all(rm) if rm is not None else False))
            allow = (rid,) if rid else ()
            rtree = set()
            for d_ in sorted(room["demands"], key=lambda d_: (math.dist(dem[d_].xy, z["avsu_xy"]), d_)):
                x = dem[d_]
                target_xy = getattr(x, "approach", None) or x.xy        # v3.0: approach point in front of the unit
                target = rtree if rtree else ztree
                level = "room" if rtree else "zone"
                tcell, tlvl = start_cell(target_xy, ok, allow=allow, rok=rok)
                if tcell is None and not fb:
                    failures.append({"floor": fid, "zone": z["id"], "demand": d_, "what": "terminal", "reason": "connection point not reachable (in structure or outside)"})
                    continue
                if tcell is not None:
                    drop = _drop(grid.xy(*tcell), tuple(x.xy), getattr(x, "approach", None))
                    if fb and _crosses(grid, drop):
                        # 5.2: every legal side crosses a space the engineer's rules close: the pipe is drawn anyway as an
                        # ASSUMED-DIRECT guess and the broken rule is an item to fix (never silently)
                        broken(tuple(x.xy), "crosses a space the engineer's rules close", d_)
                        tcell = None
                    elif _crosses(grid, drop):
                        # v3.1: the last piece to the unit may not cross a space the engineer closes either
                        failures.append({"floor": fid, "zone": z["id"], "demand": d_, "what": "terminal",
                                         "reason": "the only free connection side lies across a space the engineer's rules close"})
                        continue
                    if tcell is not None and grid.owner[tcell] >= 0 and grid.owner[tcell] != zown:
                        if not fb:
                            failures.append({"floor": fid, "zone": z["id"], "demand": d_, "what": "terminal", "reason": "connection point lies on another zone's pipe run"})
                            continue
                        tcell = None
                cells = None
                if tcell is not None:
                    cells, cost, blvl = find(tcell, target, ok, {zown}, allow=allow, rok=rok)
                    if cells is None and not fb:
                        failures.append({"floor": fid, "zone": z["id"], "demand": d_, "what": "branch", "reason": cost})
                        continue
                if cells is not None:
                    _add(edges, grid, cells[::-1], level, z["id"], room["region"], None, x.gases, route=blvl if fb else None)
                    rtree |= set(cells); ztree |= set(cells) if level == "zone" else set()
                    grid.mark(cells, zown)
                    end = grid.xy(*tcell)
                    blvl = max(blvl, tlvl or "strict", key=RANK.get)
                else:                                     # 5.2, last pass: a straight orthogonal guess to the unit
                    dc, end = direct(tuple(target_xy), target, level, z["id"], room["region"], x.gases)
                    rtree |= dc; ztree |= dc if level == "zone" else set()
                    blvl = "direct"
                ulvl = max((blvl, zlvl), key=RANK.get)
                routes["units"][d_] = ulvl
                edges.append(dict({"pts": _drop(end, tuple(x.xy), getattr(x, "approach", None)), "level": "terminal", "zone": z["id"],
                                   "region": room["region"], "demand": d_, "gases": list(x.gases)}, **({"route": ulvl} if fb else {})))
            ztree |= rtree
    fn.floors[fid] = {"edges": edges, "failures": failures}
    if fb:
        fn.floors[fid]["routes"] = routes
    return fn


def generate(state, plan, prefs: Prefs | None = None, *, gas_spacing_m=0.10, floor_hook=None):
    prefs = prefs or Prefs()
    f = state["f"]; spaces = state["spaces"]
    dem = {x.id: x for x in state["demands"]}
    net = Network(f=f, source=plan["source"])
    gases = sorted({g for z in plan["zones"] for g in z["gases"]}, key=GAS_ORDER.index)
    for i, g in enumerate(gases):
        k = i - (len(gases) - 1) / 2
        net.gas_offsets[g] = (k * gas_spacing_m / f, -k * gas_spacing_m / f)
    import copy
    prefs = copy.copy(prefs)
    prefs.bundle_half_width_m = max(abs(i - (len(gases) - 1) / 2) for i in range(len(gases))) * gas_spacing_m if gases else 0.0
    zones_by_floor = defaultdict(list)
    for z in plan["zones"]:
        zones_by_floor[z["floor"]].append(z)
    floors_needed = sorted(set(plan["risers"]) | set(zones_by_floor))
    # 5.1: ``floor_hook(fid, compute)`` may return a stored result of that floor (stage cache) or call ``compute()``
    route_floor = (lambda fid: floor_hook(fid, lambda: _route_floor(fid, spaces[fid], f, plan, prefs, zones_by_floor, dem, gases),
                                          dict(prefs=prefs, gases=gases, zones=zones_by_floor.get(fid, [])))) if floor_hook else None
    for fid in floors_needed:
        fn = route_floor(fid) if route_floor else _route_floor(fid, spaces[fid], f, plan, prefs, zones_by_floor, dem, gases)
        net.floors.update(fn.floors); net.risers.update(fn.risers)
        if "cell_xy" in fn.source:
            net.source["cell_xy"] = fn.source["cell_xy"]
    assign_gases(net, dem, plan)
    if prefs.fallback and plan.get("legend_mode"):
        from .clearance import check_bundle_clearance
        check_bundle_clearance(state, plan, net)
    return net


def assign_gases(net, dem, plan):
    """Split every floor network into straight segments and give each segment exactly the gases of the
    demands it actually feeds (walk from each terminal to the floor root: the source cell on the source floor,
    else the riser). A trunk built first for one zone thus carries the gases of every zone joined later."""
    for fid, fn in net.floors.items():
        if fid not in net.risers:
            continue
        G = nx.Graph()
        for e in fn["edges"]:
            if e["level"] == "terminal":
                continue
            for a, b in zip(e["pts"], e["pts"][1:]):
                na, nb = _node(a), _node(b)
                if na != nb:
                    rt = e.get("route")
                    if rt and G.has_edge(na, nb) and G.edges[na, nb].get("route"):   # 5.2: a shared piece keeps the less certain level
                        rt = max(rt, G.edges[na, nb]["route"], key=lambda v: RANK_OF.get(v, 0))
                    G.add_edge(na, nb, level=e["level"], zone=e["zone"], region=e["region"], **({"route": rt} if rt else {}))
        _split_tees(G)
        root = _node(net.source["cell_xy"]) if plan["source"]["floor"] == fid and net.source.get("cell_xy") else _node(net.risers[fid]["xy"])
        if root not in G:
            root = _node(net.risers[fid]["xy"])
        gas_of = defaultdict(set)
        if root in G:
            parent = dict(nx.bfs_predecessors(G, root))
            for e in fn["edges"]:
                if e["level"] != "terminal":
                    continue
                n = _node(e["pts"][0])
                while n in parent:
                    p = parent[n]
                    gas_of[frozenset((n, p))] |= set(e["gases"])
                    n = p
            if plan["source"]["floor"] == fid and root != _node(net.risers[fid]["xy"]):
                # the source floor also feeds the risers above: every gas of the plan passes source -> riser
                allg = {g for z in plan["zones"] for g in z["gases"]}
                n = _node(net.risers[fid]["xy"])
                while n in parent:
                    p = parent[n]
                    gas_of[frozenset((n, p))] |= allg
                    n = p
        segs = []
        for a, b, data in sorted(G.edges(data=True)):
            gs = sorted(gas_of.get(frozenset((a, b)), set()), key=GAS_ORDER.index)
            if gs:
                segs.append(dict({"pts": [a, b], "level": data["level"], "zone": data["zone"], "region": data["region"], "demand": None, "gases": gs},
                                 **({"route": data["route"]} if data.get("route") else {})))
        # the terminal connector starts on the SAME rounded node as the network (a 0.5 mm mismatch broke snapping)
        segs += [dict(e, pts=[_node(e["pts"][0])] + list(e["pts"][1:])) for e in fn["edges"] if e["level"] == "terminal"]
        fn["edges"] = segs
        fn["root"] = root


def _crosses(grid, pts):
    """True when the polyline passes through a space or over a fixture the engineer's rules close (sampled every
    5 cm; exact spaces and boxes, not the widened routing mask)."""
    step = 0.05 / grid.f
    for p, q in zip(pts, pts[1:]):
        n = max(1, int(math.dist(p, q) / step))
        for k in range(n + 1):
            t = k / n
            if grid.closed_by_rule(p[0] + t * (q[0] - p[0]), p[1] + t * (q[1] - p[1])):
                return True
    return False


def _drop(end, conn, appr):
    """v3.0: the last piece from the routed end to the unit, orthogonal: along the drop direction first
    (approach -> unit), then the short remainder along the unit. Without an approach point: the v2.1 straight end."""
    if not appr or tuple(appr) == tuple(conn):
        return [end, conn]
    dx, dy = conn[0] - appr[0], conn[1] - appr[1]
    corner = (end[0], conn[1]) if abs(dy) >= abs(dx) else (conn[0], end[1])
    pts = [end, corner, conn]
    return [p for i, p in enumerate(pts) if i == 0 or math.dist(p, pts[i - 1]) > 1e-9]


def _add(edges, grid, cells, level, zone, region, demand, gases, route=None):
    pts = simplify([grid.xy(r, c) for r, c in cells])
    if len(pts) >= 2:
        edges.append(dict({"pts": pts, "level": level, "zone": zone, "region": region, "demand": demand, "gases": list(gases)},
                          **({"route": route} if route else {})))


def floor_graph(edges, gas=None):
    """Undirected graph of one floor's centre lines (optionally only edges carrying ``gas``). Edge polylines are
    split into straight segments; nodes are rounded coordinates, so touching ends join."""
    G = nx.Graph()
    for e in edges:
        if gas and gas not in e["gases"]:
            continue
        for a, b in zip(e["pts"], e["pts"][1:]):
            na, nb = _node(a), _node(b)
            if na != nb:
                G.add_edge(na, nb, level=e["level"], zone=e["zone"], **({"route": e["route"]} if e.get("route") else {}))
    # join T-junctions: a node lying on another segment splits it
    _split_tees(G)
    return G


def _split_tees(G, tol=1e-6):
    """Join T-junctions: every edge is split at every existing node lying on it (inside its box +- tol and on its
    line within tol x its Manhattan length), the pieces keeping the edge's data. One pass over the edges with a
    bucket index of the nodes; no node is created, so the result is the one-tee-at-a-time splitting of v1.0, which
    restarted its edges x nodes scan after every split and never finished on a full hospital network."""
    nodes = [n for n in G.nodes if isinstance(n, tuple) and len(n) == 2]
    if len(nodes) < 3:
        return
    xs = [n[0] for n in nodes]; ys = [n[1] for n in nodes]
    x0, y0 = min(xs), min(ys)
    B = max(max(xs) - x0, max(ys) - y0, tol) / 256.0 + tol
    buckets = {}
    for n in nodes:
        buckets.setdefault((int((n[0] - x0) // B), int((n[1] - y0) // B)), []).append(n)
    for (a, b, data) in sorted(G.edges(data=True), key=lambda e: (e[0], e[1])):
        if not (isinstance(a, tuple) and len(a) == 2 and isinstance(b, tuple) and len(b) == 2):
            continue
        ax, ay = a; bx, by = b
        lx, hx, ly, hy = min(ax, bx) - tol, max(ax, bx) + tol, min(ay, by) - tol, max(ay, by) + tol
        lim = tol * max(1.0, abs(bx - ax) + abs(by - ay))
        on = []
        for i in range(int((lx - x0) // B), int((hx - x0) // B) + 1):
            for j in range(int((ly - y0) // B), int((hy - y0) // B) + 1):
                for n in buckets.get((i, j), ()):
                    if n == a or n == b or not (lx <= n[0] <= hx and ly <= n[1] <= hy):
                        continue
                    if abs((bx - ax) * (n[1] - ay) - (by - ay) * (n[0] - ax)) <= lim:
                        on.append(n)
        if not on:
            continue
        L2 = (bx - ax) ** 2 + (by - ay) ** 2 or 1.0
        on.sort(key=lambda n: (((n[0] - ax) * (bx - ax) + (n[1] - ay) * (by - ay)) / L2, n))
        G.remove_edge(a, b)
        chain = [a] + on + [b]
        for p, q in zip(chain, chain[1:]):
            if p != q:
                G.add_edge(p, q, **data)


def network_json(net: Network):
    return {"floors": net.floors, "risers": net.risers, "gas_offsets": net.gas_offsets, "f": net.f, "source": net.source}
