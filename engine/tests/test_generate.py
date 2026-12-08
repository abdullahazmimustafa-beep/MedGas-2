"""Pattern-specific tests (config/routing_patterns.json) on synthetic floors."""
import math
from helpers import full_run, understand_spec
from medgas_architect.plan.grid import RoutingGrid, Prefs
from medgas_architect.plan.planner import plan
from medgas_architect.generate.router import generate


def _edges(r, level=None):
    return [e for fn in r["network"].floors.values() for e in fn["edges"] if level is None or e["level"] == level]


def test_offset_pipes_clear_structure():                         # RP-01
    truth, r = full_run({"rooms_per_side": 5, "corridor_w": 2.0})
    assert r["validation"]["summary"]["violations_by_type"] == {}


def test_prohibited_space_avoided():                             # RP-02
    truth, r = full_run({"rooms_per_side": 4, "prohibited_room": 2})
    assert "passes through a prohibited space" not in r["validation"]["summary"]["violations_by_type"]


def test_gas_offsets_parallel_and_connected():                   # RP-05
    truth, r = full_run({"rooms_per_side": 3})
    off = r["network"].gas_offsets
    f = r["network"].f
    vals = sorted(off.values())
    steps = {round(math.dist(a, b) * f / math.sqrt(2), 4) for a, b in zip(vals, vals[1:])}
    assert steps == {0.1}
    assert r["validation"]["summary"]["correctly_connected"] == len(truth["positions"])


def test_room_positions_share_branch():                          # RP-10
    truth, r = full_run({"rooms_per_side": 2, "beds_per_room": 3})
    import networkx as nx
    by_room = {}
    for e in _edges(r):
        if e["level"] in ("zone", "room", "terminal") and e["region"]:
            by_room.setdefault(e["region"], []).append(e)
    assert len(by_room) == len({p["room"] for p in truth["positions"]})
    for reg, es in by_room.items():
        G = nx.Graph()
        for e in es:
            for a, b in zip(e["pts"], e["pts"][1:]):
                G.add_edge(tuple(round(v, 4) for v in a), tuple(round(v, 4) for v in b))
        assert nx.number_connected_components(G) == 1        # one shared branch serves the whole room


def test_backbone_prefers_corridor():                            # RP-06
    truth, S, _ = understand_spec({"rooms_per_side": 4})
    from helpers import PROJECT
    P = plan(S, {"source": {"floor": "F1", "xy": list(truth["source"])}})
    N = generate(S, P)
    sp = next(iter(S["spaces"].values()))
    kinds = {int(x.id[1:]): x.kind for x in sp.regions.values()}
    inside = total = 0
    for e in [e for fn in N.floors.values() for e in fn["edges"] if e["level"] == "backbone"]:
        (x0, y0), (x1, y1) = e["pts"]
        for t in [i / 10 for i in range(11)]:
            k = kinds.get(int(sp.labels[sp.cell_of(x0 + (x1 - x0) * t, y0 + (y1 - y0) * t)]))
            total += 1; inside += k in ("circulation", "source_room")
    assert inside / total >= 0.8


def test_bend_penalty_reduces_bends():                           # RP-08
    truth, S, _ = understand_spec({"rooms_per_side": 3})
    sp = next(iter(S["spaces"].values()))
    def bends(cost):
        g = RoutingGrid(sp, S["f"], Prefs(cost_bend=cost))
        ok = g.passable()
        a = g.nearest_free(*truth["source"], ok); b = g.nearest_free(truth["source"][0] + 15, truth["source"][1] + 0.6, ok)
        cells, _ = g.path(a, {b}, ok)
        return sum(1 for p, q, r_ in zip(cells, cells[1:], cells[2:]) if (q[0] - p[0], q[1] - p[1]) != (r_[0] - q[0], r_[1] - q[1]))
    assert bends(6.0) <= bends(0.0)


def test_corridor_band_preference():                             # RP-04
    truth, S, _ = understand_spec({"rooms_per_side": 4, "corridor_w": 3.0})
    sp = next(iter(S["spaces"].values()))
    g = RoutingGrid(sp, S["f"], Prefs())
    import numpy as np
    circ = [int(x.id[1:]) for x in sp.regions.values() if x.kind == "circulation"]
    m = np.isin(g.labels, circ) & ~g.wall
    assert g.base[m].min() < g.base[m].max()                     # band cells are cheaper than off-band cells


def test_search_never_gives_up_before_every_state_is_seen():
    """A long trunk on a big floor (plant room far from the riser) must not fail on a fixed search budget: the
    budget covers every (cell, direction) state of the floor, so a failure always means 'no route'."""
    truth, S, _ = understand_spec({"rooms_per_side": 3})
    sp = next(iter(S["spaces"].values()))
    g = RoutingGrid(sp, S["f"], Prefs())
    ok = g.passable()
    assert g.search_budget(ok) >= 4 * int(ok.sum()) + 1
    a = g.nearest_free(*truth["source"], ok); b = g.nearest_free(truth["source"][0] + 15, truth["source"][1] + 0.6, ok)
    cells, _ = g.path(a, {b}, ok, max_expand=3)
    assert cells is None
    cells, cost = g.path(a, {b}, ok)
    assert cells and cells[0] == a and cells[-1] == b


def test_an_unreachable_target_is_refused_without_searching_the_floor():
    """Code review: a target outside the start's passable component is refused at once (a failed search used to
    explore the whole floor: 49 s and 1.7 GB on a large one)."""
    truth, S, _ = understand_spec({"rooms_per_side": 3})
    sp = next(iter(S["spaces"].values()))
    g = RoutingGrid(sp, S["f"], Prefs())
    ok = g.passable().copy()
    a = g.nearest_free(*truth["source"], ok)
    t = g.nearest_free(truth["source"][0] + 15, truth["source"][1] + 0.6, ok)
    for dr, dc in ((1, 0), (-1, 0), (0, 1), (0, -1)):
        ok[t[0] + dr, t[1] + dc] = False           # the target cell is passable but walled in
    cells, why = g.path(a, {t}, ok, max_expand=3)
    assert cells is None and why.startswith("no passable route")
