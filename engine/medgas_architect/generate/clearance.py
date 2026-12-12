"""Check the complete drawn bundle, including its offsets and terminal drops.

The first routing pass favours enough clearance for every gas. Final checks use the
exporter's exact vertices before sizing. A residual penetration is never strict.
"""
from __future__ import annotations

import math
from collections import defaultdict

import networkx as nx
from scipy.ndimage import maximum_filter
from shapely import STRtree
from shapely.geometry import LineString

from ..export.engineer_style import drawing_offsets, pipe_points
from ..understand.rooms import block_owner_reader, layer_role, symbol_role, _equipment_sized
from .router import RANK_OF, _node


def bundle_cells(grid, space, half_width):
    """Square envelope for offsets (dx, -dx), conservatively pooled at routing resolution."""
    radius = math.ceil(half_width / space.cell - 1e-9)
    blocked = maximum_filter(space.barrier | space.structure, size=2 * radius + 1, mode="constant", cval=True)
    return grid.pooled_all(~blocked)


def _wall_index(drawing, f):
    """Index original non-symbol wall faces. Unclassified lines also need raster barrier evidence."""
    owner_of = block_owner_reader(drawing, f)
    layers, symbols = {}, {}
    walls, explicit = [], []

    def role(layer):
        if layer not in layers:
            layers[layer] = layer_role(layer)
        return layers[layer]

    def add(a, b, solid):
        if a[0] != b[0] or a[1] != b[1]:
            walls.append(LineString([a[:2], b[:2]]))
            explicit.append(solid)

    for s in drawing.segments:
        r = role(s[4])
        if r in ("gas_network", "annotation", "door", "site", "hidden"):
            continue
        owner = owner_of(s[5]) if s[5] is not None else None
        if owner is False:
            continue
        if owner is not None:
            k = (owner.family, owner.layer)
            if k not in symbols:
                symbols[k] = symbol_role(owner.family) or symbol_role(owner.layer)
            sr = symbols[k]
            if sr not in ("window", "column", "lift", "stair") and not (
                    sr is None and role(owner.layer) in ("wall", "structure", "window") and not _equipment_sized(owner, f)):
                continue
            r = "wall"
        add(s[:2], s[2:4], r in ("wall", "window", "structure"))
    for layer, _, pts, owner, *_ in drawing.hatches:
        if owner is not None or role(layer) not in ("wall", "structure", "window") or len(pts) < 3:
            continue
        for a, b in zip(pts, pts[1:] + pts[:1]):
            add(a, b, True)
    return STRtree(walls), explicit


def _path_levels(fn, root):
    """Propagate a downgraded trunk to the units it feeds, preserving gas-specific connectivity."""
    levels = fn["routes"].setdefault("units", {})
    edges = fn["edges"]
    for gas in sorted({g for e in edges for g in e["gases"]}):
        graph = nx.Graph()
        terminals = []
        for edge in edges:
            if gas not in edge["gases"]:
                continue
            route = edge.get("route", "strict")
            if edge["level"] == "terminal":
                terminals.append((edge["demand"], _node(edge["pts"][0]), route))
                continue
            for a, b in zip(edge["pts"], edge["pts"][1:]):
                graph.add_edge(_node(a), _node(b), route=route)
        seen = {root: "strict"}
        if root in graph:
            for a, b in nx.bfs_edges(graph, root, sort_neighbors=sorted):
                seen[b] = max(seen[a], graph[a][b]["route"], key=RANK_OF.get)
        for uid, node, route in terminals:
            levels[uid] = max(levels.get(uid, "strict"), route, seen.get(node, "strict"), key=RANK_OF.get)


def record_crossings(net, fid, hits):
    """Store actual per-gas intersections, replacing duplicate nearby raster estimates."""
    fn = net.floors[fid]
    rt = fn.setdefault("routes", {})
    crossings = rt.setdefault("crossings", [])
    exact = defaultdict(set)
    for index, gas, point in sorted(hits):
        edge = fn["edges"][index]
        previous = edge.get("route", "strict")
        if previous == "edited":
            edge["prior_route"] = previous
        edge["route"] = level = max(previous, "wall", key=RANK_OF.get)
        point = tuple(float(c) for c in point)
        exact[(point, level)].add(gas)
    if not exact:
        return
    # Raster entries are estimates at the wall cells of the centre line. Prefer
    # the precise gas-line hits there, leaving other entries (including thick walls) intact.
    radius = max((math.hypot(*off) for off in net.gas_offsets.values()), default=0) + .15 / net.f
    crossings[:] = [c for c in crossings if c.get("gases") or not any(
        math.dist(c["xy"], hit) <= radius and c["level"] == level for hit, level in exact)]
    for (point, level), gases in sorted(exact.items()):
        crossings.append({"floor": fid, "xy": list(point), "xy_m": [round(c * net.f, 4) for c in point],
                          "level": level, "gases": sorted(gases)})
    root = fn.get("root") or net.risers.get(fid, {}).get("xy")
    if root is not None:
        _path_levels(fn, _node(root))


def check_bundle_clearance(state, plan, net):
    """Check every final gas segment against wall faces before writing reports and the DXF."""
    if state.get("drawing") is None:
        raise ValueError("Bundle clearance requires the original drawing geometry.")
    tree, explicit = _wall_index(state["drawing"], state["f"])
    goff = drawing_offsets(state, net)
    for fid, fn in sorted(net.floors.items()):
        space = state["spaces"].get(fid)
        hits = []
        for index, edge in enumerate(fn["edges"]):
            for gas in edge["gases"]:
                pts = pipe_points(edge, fid, gas, goff)
                for a, b in zip(pts, pts[1:]):
                    if math.dist(a, b) <= 1e-9:
                        continue
                    seg = LineString([a, b])
                    for i in tree.query(seg, predicate="crosses"):
                        p = seg.intersection(tree.geometries[i])
                        if not explicit[i] and space is not None:
                            r, c = space.cell_of(p.x, p.y)
                            if not (0 <= r < space.shape[0] and 0 <= c < space.shape[1] and space.barrier[r, c]):
                                continue
                        hits.append((index, gas, (p.x, p.y)))
        record_crossings(net, fid, hits)
