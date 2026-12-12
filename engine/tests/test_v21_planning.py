"""v2.1 planning fixes (TDD). Found on a development hospital: floors drawn side by side with no readable columns
were 'aligned' with offset zero, so the riser landed on one floor only; and with no source evidence nothing
could be connected. General rules only."""
import os, tempfile, math
from synthetic import make_building
from medgas_architect.pipeline import run
from medgas_architect.understand.engine import load_state

PROJECT = {"programme": {"approved": True, "source": "synthetic"}}


def _building(dx=70.0, columns=False):
    d = tempfile.mkdtemp(); p = os.path.join(d, "b.dxf")
    specs = [{"rooms_per_side": 3, "title": "GROUND FLOOR PLAN", "no_columns": not columns},
             {"rooms_per_side": 3, "title": "FIRST FLOOR PLAN", "offset": (dx, 0.0), "no_columns": not columns}]
    truths = make_building(p, specs)
    return truths, p, d


def test_floors_side_by_side_without_columns_get_a_riser_on_every_floor():
    truths, p, d = _building()
    r = run(p, os.path.join(d, "run"), unit="m", project=dict(PROJECT, source={"floor": "F1", "xy": list(truths[0]["source"])}), maps=False)
    S = load_state(os.path.join(d, "run"))
    fl = {x.id: x for x in S["floors"]}
    for fid, rz in r["plan"]["risers"].items():
        b = fl[fid].bbox
        assert b[0] <= rz["xy"][0] <= b[2] and b[1] <= rz["xy"][1] <= b[3], (fid, rz)
    v = r["validation"]["summary"]
    assert v["correctly_connected"] == v["planned_demands (denominator)"] == sum(len(t["positions"]) for t in truths)


def test_no_source_evidence_gives_a_provisional_source_and_a_connected_network():
    truths, p, d = _building()
    r = run(p, os.path.join(d, "run"), unit="m", project=PROJECT, maps=False)
    src = r["plan"]["source"]
    assert src["xy"] is not None and "PROVISIONAL" in src["basis"]
    assert any(u["id"] == "P-SOURCE" for u in r["plan"]["unresolved"])          # still the engineer's decision
    v = r["validation"]["summary"]
    assert v["correctly_connected"] == v["planned_demands (denominator)"] > 0
    # The riser-to-terminal calculations remain useful, but the plant feed is absent.
    assert src["provisional"] and src["scope"] == "riser_reference"
    assert set(v["pressure_within_limit"].values()) == {"not calculated"}
    for gas in v["pressure_within_limit"]:
        gv = r["calculation"]["gases"][gas]
        assert gv["pressure_scope_only"] and gv["terminals"]
        assert all(t["total_exact"] > 0 and t["within_limit"] is None for t in gv["terminals"])


def test_pressure_not_calculated_is_reported_as_such_not_as_false():
    from medgas_architect.validate.validator import _pressure_status
    assert _pressure_status({"pressure": True, "limit": 3, "worst_path": None}) == "not calculated"
    assert _pressure_status({"pressure": True, "limit": 3, "worst_path": {"total": 2.0}}) is True
    assert _pressure_status({"pressure": True, "limit": 3, "worst_path": {"total": 4.0}}) is False


def test_lowest_floor_is_the_lowest_level_not_the_first_drawn():
    d = tempfile.mkdtemp(); p = os.path.join(d, "b.dxf")
    truths = make_building(p, [{"rooms_per_side": 3, "title": "ROOF FLOOR PLAN", "no_columns": True},
                               {"rooms_per_side": 3, "title": "GROUND FLOOR PLAN", "offset": (70.0, 0.0), "no_columns": True}])
    r = run(p, os.path.join(d, "run"), unit="m", project=PROJECT, maps=False)
    S = load_state(os.path.join(d, "run"))
    names = {x.id: x.name for x in S["floors"]}
    assert names[r["plan"]["source"]["floor"]] == "GROUND FLOOR PLAN"


def test_riser_point_in_an_isolated_pocket_moves_to_the_main_routable_area():
    from helpers import understand_spec
    from medgas_architect.plan.grid import RoutingGrid, Prefs
    truth, S, _ = understand_spec({"rooms_per_side": 3})
    sp = next(iter(S["spaces"].values()))
    g = RoutingGrid(sp, S["f"], Prefs())
    ok = g.passable()
    r0, c0 = g.rc(*truth["source"])
    ok[r0 - 3:r0 + 4, c0 - 3:c0 + 4] = False
    ok[r0 - 1:r0 + 2, c0 - 1:c0 + 2] = True                     # a 3x3 pocket closed on every side
    cell = g.nearest_free_main(*g.xy(r0, c0), ok, max_m=3.0)
    assert cell is not None and not (r0 - 1 <= cell[0] <= r0 + 1 and c0 - 1 <= cell[1] <= c0 + 1)


def test_thick_partition_walls_are_crossable_inside_the_envelope_but_structure_is_not():
    import numpy as np
    from scipy import ndimage
    from helpers import understand_spec
    from medgas_architect.plan.grid import RoutingGrid, Prefs
    truth, S, _ = understand_spec({"rooms_per_side": 3})
    sp = next(iter(S["spaces"].values()))
    thick = ndimage.binary_dilation(sp.barrier, iterations=7)          # thick walls that also close the 1.2 m doors
    sp.inside = sp.inside & ~thick
    sp.barrier = thick
    sp.labels = np.where(thick, 0, sp.labels)
    g = RoutingGrid(sp, S["f"], Prefs())
    ok = g.passable()
    lab, _ = ndimage.label(ok)
    a = g.nearest_free(*truth["source"], ok)
    b = g.nearest_free(*truth["positions"][0]["connection"], ok, max_m=1.5)
    assert a is not None and b is not None and lab[a] == lab[b]
    assert not ok[g.hard].any()                                         # structure stays impassable


def test_footprint_alignment_refuses_an_ambiguous_overlay():
    from helpers import understand_spec
    from medgas_architect.plan.planner import footprint_align
    _, big, _ = understand_spec({"rooms_per_side": 8})
    _, small, _ = understand_spec({"rooms_per_side": 2, "offset": (200.0, 0.0)})
    A = next(iter(big["spaces"].values())); B = next(iter(small["spaces"].values()))
    dx, dy, ov = footprint_align(A, B, big["f"])
    assert dx is None                                   # the small floor fits at many places inside the big one


def test_core_alignment_votes_on_lifts_stairs_and_shafts():
    from medgas_architect.plan.planner import align
    ref = [(10.0, 10.0), (14.0, 10.0), (30.0, 22.0), (31.5, 22.0)]
    other = [(p[0] + 100.0, p[1] - 5.0) for p in ref[:3]] + [(55.0, 3.0)]
    dx, dy, v = align(ref, other, 1.0)
    assert (round(dx, 2), round(dy, 2), v) == (-100.0, 5.0, 3)


def test_identical_large_floors_are_aligned_uniquely_by_footprint():
    from helpers import understand_spec
    from medgas_architect.plan.planner import footprint_align
    _, a, _ = understand_spec({"rooms_per_side": 10})
    _, b, _ = understand_spec({"rooms_per_side": 10, "offset": (150.0, -40.0)})
    A = next(iter(a["spaces"].values())); B = next(iter(b["spaces"].values()))
    dx, dy, ov = footprint_align(A, B, a["f"])
    assert dx is not None and abs(dx + 150.0) <= 0.5 and abs(dy - 40.0) <= 0.5


def test_space_inside_a_sheet_frame_is_outside_the_building():
    from helpers import understand_spec
    truth, S, _ = understand_spec({"rooms_per_side": 3, "sheet_frame": True})
    sp = next(iter(S["spaces"].values()))
    for xy in ((-7.0, 7.0), (9.0, -7.0), (-15.3, 7.0)):              # margin and the band between frame lines
        reg = sp.region_at(*xy)
        assert reg is None or reg.kind in ("outside", "exterior"), (xy, reg and (reg.kind, reg.labels))


def test_labelled_grid_axes_align_a_tower_floor_onto_a_larger_podium_floor():
    """Grid-axis bubbles carry the same label on every floor; matching labels give the shift even when the floors
    differ in size (a tower over a podium) and no columns or cores can be read."""
    from types import SimpleNamespace as T
    from medgas_architect.plan.planner import grid_labels, label_align
    podium = [T(text=t, x=x, y=y, layer="S-GRID") for t, x, y in
              [("A", 0, -5), ("A", 0, 105), ("B", 8, -5), ("B", 8, 105), ("C", 16, -5), ("D", 24, -5),
               ("1", -5, 0), ("2", -5, 8), ("3", -5, 16), ("4", -5, 24), ("ROOM", 3, 3)]]
    tower = [T(text=t, x=x + 300.0, y=y - 40.0, layer="S-GRID") for t, x, y in
             [("B", 8, 30), ("C", 16, 30), ("D", 24, 30), ("2", 2, 8), ("3", 2, 16), ("4", 2, 24)]]
    cfg = {"grid_axis_layer_vocabulary": ["GRID", "AKS", "AXIS"]}
    ref = grid_labels(podium, (-100, -100, 200, 200), cfg)
    oth = grid_labels(tower, (200, -200, 500, 100), cfg)
    assert all(t != "ROOM" for t, _, _ in ref)
    dx, dy, n = label_align(ref, oth, 1.0)
    # x shift fixed by the letters, y by the numbers; the bubbles of one axis share a line, not a point
    assert (round(dx, 2), round(dy, 2)) == (-300.0, 40.0) and n >= 3


def test_label_alignment_needs_three_distinct_labels():
    from medgas_architect.plan.planner import label_align
    ref = [("A", 0.0, 0.0), ("B", 8.0, 0.0), ("Q", 50.0, 50.0)]
    oth = [("A", 10.0, 0.0), ("B", 18.0, 0.0)]
    assert label_align(ref, oth, 1.0)[:2] == (None, None)


def test_label_alignment_reports_one_axis_when_only_one_family_is_shared():
    """A floor showing only the numbered axes fixes dy, not dx: dx is left to the wall pattern."""
    from medgas_architect.plan.planner import label_align
    ref = [(str(i), -5.0, 8.0 * i) for i in range(1, 6)] + [(c, 8.0 * k, -5.0) for k, c in enumerate("ABCD")]
    oth = [(str(i), 40.0, 8.0 * i - 100.0) for i in range(2, 6)]
    dx, dy, n = label_align(ref, oth, 1.0)
    assert dx is None and round(dy, 2) == 100.0 and n == 4


def test_wall_pattern_aligns_identical_floors_and_refuses_a_small_floor_inside_a_big_one():
    from helpers import understand_spec
    from medgas_architect.plan.planner import wall_align
    _, a, _ = understand_spec({"rooms_per_side": 6})
    _, b, _ = understand_spec({"rooms_per_side": 6, "offset": (150.0, -40.0)})
    _, s, _ = understand_spec({"rooms_per_side": 2, "offset": (200.0, 0.0)})
    A = next(iter(a["spaces"].values())); B = next(iter(b["spaces"].values())); S = next(iter(s["spaces"].values()))
    dx, dy, q = wall_align(A, B, a["f"])
    assert dx is not None and abs(dx + 150.0) <= 0.5 and abs(dy - 40.0) <= 0.5
    assert wall_align(A, S, a["f"])[0] is None


def test_overlay_alignment_does_not_depend_on_which_floor_is_the_reference():
    """Karbala: footprint overlay accepted B onto A but refused A onto B (raster origin). The pair test must give
    the same link either way round."""
    from helpers import understand_spec
    from medgas_architect.plan.planner import _both_ways, footprint_align, wall_align
    _, a, _ = understand_spec({"rooms_per_side": 6})
    _, b, _ = understand_spec({"rooms_per_side": 6, "offset": (150.3, -40.2)})
    A = next(iter(a["spaces"].values())); B = next(iter(b["spaces"].values()))
    for fn in (footprint_align, wall_align):
        r1 = _both_ways(fn, A, B, a["f"]); r2 = _both_ways(fn, B, A, a["f"])
        assert (r1 is None) == (r2 is None)
        if r1:
            assert abs(r1[0] + r2[0]) <= 1.0 and abs(r1[1] + r2[1]) <= 1.0


def test_wall_pattern_shift_is_refined_below_the_coarse_raster():
    """Al-Warith: the 0.5 m wall raster left the floor 0.5 m off its neighbours; the shift is refined on the
    routing cell."""
    from helpers import understand_spec
    from medgas_architect.plan.planner import wall_align
    _, a, _ = understand_spec({"rooms_per_side": 6})
    _, b, _ = understand_spec({"rooms_per_side": 6, "offset": (150.3, -40.2)})
    A = next(iter(a["spaces"].values())); B = next(iter(b["spaces"].values()))
    dx, dy, _ = wall_align(A, B, a["f"])
    tol = A.cell * a["f"] + 1e-6
    assert abs(dx + 150.3) <= tol and abs(dy - 40.2) <= tol, (dx, dy, tol)


def test_a_source_at_the_riser_foot_feeds_the_riser_even_with_no_pipe_on_that_floor():
    """Al-Warith: surgical air (SA7) is needed only on an upper floor; the provisional source stands at the riser
    foot, so the ground floor carries no SA7 pipe and the old validator found 'no path to the source'."""
    import networkx as nx
    from medgas_architect.validate.validator import _attach_markers
    G = nx.Graph(); G.add_edge((10.0, 50.0), (14.0, 50.0))          # upper-floor branch ending at its riser
    _attach_markers(G, risers=[("F2", (10.0, 50.0)), ("F1", (10.0, 0.0))], sources=[("F1", (10.05, 0.0))], f=1.0)
    assert nx.has_path(G, ("SOURCE",), (14.0, 50.0))


def _fake_space(origin, shape, circ_boxes, cell=1.0):
    import numpy as np
    from types import SimpleNamespace as T
    lab = np.zeros(shape, int)
    regions = {}
    for k, (r0, r1, c0, c1) in enumerate(circ_boxes, start=1):
        lab[r0:r1, c0:c1] = k
        regions[f"R{k}"] = T(id=f"R{k}", kind="circulation", index=k)
    z = np.zeros(shape, bool)
    return T(origin=origin, cell=cell, labels=lab, regions=regions, barrier=z.copy(), structure=z.copy())


def test_provisional_riser_stands_in_circulation_on_every_floor_it_serves():
    """Hospital 7: the provisional riser was placed in the podium corridor nearest the demand centroid, which is
    not inside the tower above, so six tower floors had no riser. It must stand where every served floor has
    circulation."""
    from medgas_architect.plan.planner import common_riser_point
    podium = _fake_space((0.0, 0.0), (40, 60), [(18, 22, 0, 60)])             # corridor along the whole podium
    tower = _fake_space((1000.0, 0.0), (40, 20), [(18, 22, 0, 20)])          # tower corridor over x 40..60
    offsets = {"P": (0.0, 0.0, None), "T": (-960.0, 0.0, None)}             # tower x 1000 -> podium x 40
    p, n = common_riser_point({"P": podium, "T": tower}, offsets, ["P", "T"], centroid=(10.0, 20.0), f=1.0)
    assert n == 2 and 40.0 <= p[0] <= 60.0 and 18.0 <= p[1] <= 22.0


def test_grid_label_family_ignores_superscripts_and_other_unicode_digits():
    """Royal: a text '²' on an axis layer crashed planning (str.isdigit accepts it, int() does not)."""
    from medgas_architect.plan.planner import _label_family
    assert _label_family("²") == (None, None)
    assert _label_family("12")[0] == "num" and _label_family("B'")[0] == "alpha"
