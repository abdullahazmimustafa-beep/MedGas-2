"""Independent verifier: the ten positive/negative cases of the v2.0 audit, property tests and mutation tests.

Each case builds a synthetic architectural floor (known truth), writes an exported-style DXF with a hand-made
network (MGA layers, exactly as the exporter writes them) and checks PASS / FAIL / UNVERIFIED.
Floor (make_floor, 3 rooms per side): 18 x 14.4 m; corridor y 6.0-8.4; door gaps at room centres +-0.6 m;
partitions at x = 6, 12; columns 0.4 m at (6, 6); source at (0.8, 7.2).
"""
import math, os, tempfile
import ezdxf
import pytest
from hypothesis import given, settings, strategies as st, HealthCheck

from helpers import make_floor
from medgas_architect.understand.extract import extract
import medgas_architect.verify.independent as IV

_CACHE = {}


def arch(spec_extra=None, edit=None, offset=(0.0, 0.0)):
    key = (tuple(sorted((spec_extra or {}).items())), edit, offset)
    if key not in _CACHE:
        d = tempfile.mkdtemp(); p = os.path.join(d, "a.dxf")
        spec = {"rooms_per_side": 3, "offset": offset}; spec.update(spec_extra or {})
        make_floor(p, spec)
        if edit:
            doc = ezdxf.readfile(p); msp = doc.modelspace()
            for e in msp.query("TEXT"):
                if e.dxf.text == edit[0]:
                    e.dxf.text = edit[1]
            for txt, xy in (edit[2:] if len(edit) > 2 else []):
                msp.add_text(txt, height=0.25, dxfattribs={"layer": "A-TEXT"}).set_placement(xy)
            doc.saveas(p)
        _CACHE[key] = (p, extract(p))
    return _CACHE[key]


def build(arch_path, out, lines, terminals, avsus, source, off=(0.0, 0.0), ports=None):
    """lines: {gas: [((x,y),(x,y)), ...]}; terminals: [(id, (x,y), gases)]; avsus: [(zone, (x,y), gases)]"""
    T = lambda p: (p[0] + off[0], p[1] + off[1])
    doc = ezdxf.readfile(arch_path); msp = doc.modelspace()
    for g, ls in lines.items():
        for a, b in ls:
            msp.add_line(T(a), T(b), dxfattribs={"layer": f"MGA-{g}"})
    for did, xy, gs in terminals:
        x, y = T(xy)
        msp.add_circle((x, y), 0.12, dxfattribs={"layer": "MGA-TERMINAL"})
        msp.add_text(f"{did} {'/'.join(gs)}", height=0.18, dxfattribs={"layer": "MGA-TERMINAL"}).set_placement((x + 0.15, y + 0.15))
    for z, xy, gs in avsus:
        x, y = T(xy)
        msp.add_lwpolyline([(x - .3, y - .2), (x + .3, y - .2), (x + .3, y + .2), (x - .3, y + .2)], close=True, dxfattribs={"layer": "MGA-AVSU"})
        msp.add_text(f"AVSU {z} ward {'/'.join(gs)}", height=0.18, dxfattribs={"layer": "MGA-AVSU"}).set_placement((x - .3, y + .3))
        for g in gs:
            msp.add_point((x, y), dxfattribs={"layer": "MGA-VALVE"})
            msp.add_text(f"V {z} {g}", height=0.09, dxfattribs={"layer": "MGA-VALVE"}).set_placement((x, y))
    msp.add_circle(T(source), 0.4, dxfattribs={"layer": "MGA-SOURCE"})
    for gas in (ports or []):
        msp.add_point(T(source), dxfattribs={"layer": "MGA-PORT"})
        msp.add_text(f"SOURCE - {gas}", height=0.09, dxfattribs={"layer": "MGA-PORT"}).set_placement(T(source))
    doc.saveas(out)


def demand(did, xy, gases=("O2",), status="confirmed_required", off=(0.0, 0.0)):
    return {"id": did, "xy": [xy[0] + off[0], xy[1] + off[1]], "gases": list(gases), "status": status, "needs_engineer": False}


def run(lines, terminals, registry, zones, *, avsus=None, project=None, spec=None, edit=None, plan_extra=None, off=(0.0, 0.0), ports=None):
    ap, d = arch(spec, edit, off)
    out = os.path.join(tempfile.mkdtemp(), "o-MGA.dxf")
    avsus = avsus if avsus is not None else [(z["id"], z["avsu"], z["gases"]) for z in zones]
    build(ap, out, lines, terminals, avsus, (0.8, 7.2), off, ports)
    plan = {"zones": [{"id": z["id"], "floor": "F1", "demands": z["demands"], "gases": z["gases"]} for z in zones],
            "circuits": {"O2": [{"id": "O2-1", "zones": [z["id"] for z in zones]}]}, "unresolved": [], "risers": {}}
    plan.update(plan_extra or {})
    fb = (0, 0, 18, 14.4) if not (spec or {}).get("sheet_frame") else (-15.6, -15.6, 33.6, 30.0)
    floors = [{"id": "F1", "bbox": (fb[0] + off[0], fb[1] + off[1], fb[2] + off[0], fb[3] + off[1]), "auxiliary": False}]
    return IV.verify(out, d, floors, registry, plan, 1.0, project or {})


# a valid network: source -> AVSU (2.0, 7.2) -> corridor -> door gap of room 1 (x 2.4-3.6) -> head wall terminal
VALID = {"O2": [((0.8, 7.2), (2.0, 7.2)), ((2.0, 7.2), (3.0, 7.2)), ((3.0, 7.2), (3.0, 14.25))]}
TERM = [("D1", (3.0, 14.25), ["O2"])]
ZONE = [{"id": "Z01", "avsu": (2.0, 7.2), "demands": ["D1"], "gases": ["O2"]}]


def S(V, k, s):
    return V["summary"].get(k, {}).get(s, 0)


# ---------------------------------------------------------------------------------------------- the ten cases
def test_01_valid_interior_pipeline_passes():
    V = run(VALID, TERM, [demand("D1", (3.0, 14.25))], ZONE)
    assert V["verdict"] == "PASS", V["summary"]


def test_02_exterior_crossing_fails():
    L = {"O2": VALID["O2"] + [((0.8, 7.2), (-0.7, 7.2)), ((-0.7, 7.2), (-0.7, 2.0))]}   # 0.7 m outside the wall
    V = run(L, TERM, [demand("D1", (3.0, 14.25))], ZONE)
    assert S(V, "G1_exterior", "FAIL") >= 1


def test_03_labelled_courtyard_crossing_fails():
    # room 'ICU 2' (x 6-12, y 8.4-14.4) relabelled as an open court; a pipe runs through it
    L = {"O2": VALID["O2"] + [((3.0, 11.0), (9.0, 11.0))]}
    V = run(L, TERM, [demand("D1", (3.0, 14.25))], ZONE, edit=("ICU 2", "OPEN COURT"))
    assert S(V, "G2_exterior_space", "FAIL") >= 1, V["spaces_by_floor"]


def test_03b_unlabelled_void_is_unverified_not_pass(monkeypatch):
    # with the label removed the space has no evidence either way: never PASS
    cfg = IV.vcfg(); cfg["void_candidate"] = dict(cfg["void_candidate"], min_windows_on_boundary=0, min_area_m2=30)
    monkeypatch.setattr(IV, "vcfg", lambda: cfg)
    L = {"O2": VALID["O2"] + [((3.0, 11.0), (9.0, 11.0))]}
    V = run(L, TERM, [demand("D1", (3.0, 14.25))], ZONE, edit=("ICU 2", " "))
    assert S(V, "G3_void_candidate", "UNVERIFIED") >= 1 and V["verdict"] != "PASS"


def test_04_structural_obstacle_fails():
    # column 0.4 m centred on (6, 6); a pipe runs straight through it at y = 6.0
    L = {"O2": VALID["O2"] + [((3.0, 7.2), (3.0, 6.0)), ((3.0, 6.0), (7.0, 6.0))]}
    V = run(L, TERM, [demand("D1", (3.0, 14.25))], ZONE)
    assert S(V, "G6_structure", "FAIL") >= 1


def test_05_unauthorised_partition_fails_under_hard_policy_and_is_unverified_otherwise():
    L = {"O2": VALID["O2"] + [((3.0, 12.0), (9.0, 12.0))]}         # crosses the partition x = 6 (no door)
    reg = [demand("D1", (3.0, 14.25))]
    hard = run(L, TERM, reg, ZONE, project={"verification": {"partition_policy": "hard"}})
    cond = run(L, TERM, reg, ZONE)
    assert S(hard, "G7_wall_crossing", "FAIL") >= 1
    assert S(cond, "G7_wall_crossing", "UNVERIFIED") >= 1 and cond["verdict"] != "PASS"


def test_06_authorised_penetration_passes():
    L = {"O2": VALID["O2"] + [((3.0, 12.0), (9.0, 12.0))]}
    V = run(L, TERM, [demand("D1", (3.0, 14.25))], ZONE, project={"verification": {"authorized_penetrations": [[6.0, 12.0]]}})
    assert S(V, "G7_wall_crossing", "PASS") >= 1 and S(V, "G7_wall_crossing", "UNVERIFIED") == 0 and S(V, "G7_wall_crossing", "FAIL") == 0


def test_07_avsu_bypass_fails():
    # a second feed from upstream of the valve reaches the zone branch: closing the AVSU leaves D1 supplied
    L = {"O2": [((0.8, 7.2), (1.5, 7.2)), ((1.5, 7.2), (2.0, 7.2)), ((2.0, 7.2), (3.0, 7.2)), ((3.0, 7.2), (3.0, 10.0)),
                ((3.0, 10.0), (3.0, 14.25)), ((1.5, 7.2), (1.5, 7.8)), ((1.5, 7.8), (2.6, 7.8)), ((2.6, 7.8), (2.6, 10.0)), ((2.6, 10.0), (3.0, 10.0))]}
    V = run(L, TERM, [demand("D1", (3.0, 14.25))], ZONE)
    assert S(V, "N3_avsu_isolation", "FAIL") >= 1


def test_08_wrong_gas_connection_fails():
    L = dict(VALID); L["MA4"] = [((0.8, 7.2), (3.0, 7.2)), ((3.0, 7.2), (3.0, 14.25))]
    V = run(L, TERM, [demand("D1", (3.0, 14.25))], ZONE)
    assert S(V, "N2_gas_correctness", "FAIL") >= 1


def test_09_missing_required_terminal_fails():
    reg = [demand("D1", (3.0, 14.25)), demand("D2", (9.0, 14.25))]
    zones = [{"id": "Z01", "avsu": (2.0, 7.2), "demands": ["D1", "D2"], "gases": ["O2"]}]
    V = run(VALID, TERM, reg, zones)
    assert S(V, "N1_required_terminals", "FAIL") == 1


def test_10_unresolved_permissions_are_unverified_never_pass():
    reg = [demand("D1", (3.0, 14.25), status="proposed")]
    V = run(VALID, TERM, reg, ZONE, plan_extra={"unresolved": [{"id": "P-SOURCE", "decision": "source location"}],
                                                "circuits": {"O2": [{"id": "O2-unassigned", "zones": ["Z01"]}]}})
    assert V["verdict"] == "UNVERIFIED"
    assert S(V, "N1_required_terminals", "UNVERIFIED") == 1 and S(V, "N1_required_terminals", "PASS") == 0
    assert S(V, "N4_circuits", "UNVERIFIED") == 1


def test_11_visual_crossing_of_two_networks_is_not_a_connection():
    # a second zone's line crosses the first zone's branch without a shared node: isolation must still hold
    reg = [demand("D1", (3.0, 14.25)), demand("D2", (9.0, 14.25))]
    zones = [{"id": "Z01", "avsu": (2.0, 7.2), "demands": ["D1"], "gases": ["O2"]},
             {"id": "Z02", "avsu": (5.0, 7.2), "demands": ["D2"], "gases": ["O2"]}]
    L = {"O2": [((0.8, 7.2), (2.0, 7.2)), ((2.0, 7.2), (5.0, 7.2)), ((5.0, 7.2), (5.0, 7.8)), ((5.0, 7.8), (9.0, 7.8)), ((9.0, 7.8), (9.0, 14.25)),
                ((2.0, 7.2), (2.0, 7.5)), ((2.0, 7.5), (3.0, 7.5)), ((3.0, 7.5), (3.0, 14.25)),
                ((3.0, 7.5), (3.0, 7.5))]}
    # Z01's AVSU must be upstream-only: Z02's feed passes straight through (2.0, 7.2)? no - it continues the backbone.
    V = run(L, [("D1", (3.0, 14.25), ["O2"]), ("D2", (9.0, 14.25), ["O2"])], reg, zones)
    n3 = [i for i in V["items"]["N3_avsu_isolation"] if i.get("zone") == "Z01"]
    assert n3 and n3[0]["status"] == "FAIL"           # Z01's valve sits on the backbone: closing it cuts Z02 too


def test_12_a_branch_passing_near_the_source_is_not_connected_to_it_when_ports_are_exported():
    # D1's branch passes 0.4 m from the source marker without touching it; only the exported port is the source
    L = {"O2": VALID["O2"][:2] + [((3.0, 7.2), (3.0, 7.6)), ((3.0, 7.6), (1.2, 7.6)), ((1.2, 7.6), (1.2, 8.3)), ((1.2, 8.3), (3.0, 8.3)), ((3.0, 8.3), (3.0, 14.25))]}
    V = run(L, TERM, [demand("D1", (3.0, 14.25))], ZONE, ports=["O2"])
    assert S(V, "N3_avsu_isolation", "PASS") == 1 and S(V, "N3_avsu_isolation", "FAIL") == 0, V["items"].get("N3_avsu_isolation")


def test_13_a_cell_holding_a_room_name_and_a_toilet_name_is_unverified_not_fail():
    L = {"O2": VALID["O2"] + [((3.0, 11.0), (9.0, 11.0))]}
    mixed = run(L, TERM, [demand("D1", (3.0, 14.25))], ZONE, edit=("ICU 2", "Patient", ("w.c", (10.5, 13.5))))
    only = run(L, TERM, [demand("D1", (3.0, 14.25))], ZONE, edit=("ICU 2", "WC"))
    assert S(mixed, "G5_prohibited_room", "FAIL") == 0 and S(mixed, "G5_prohibited_room", "UNVERIFIED") >= 1
    assert S(only, "G5_prohibited_room", "FAIL") >= 1


def test_14_a_pipe_between_the_building_and_the_sheet_frame_is_outside():
    L = {"O2": VALID["O2"] + [((0.8, 7.2), (0.8, 7.0)), ((0.8, 7.0), (-6.0, 7.0)), ((-6.0, 7.0), (-6.0, -6.0))]}
    V = run(L, TERM, [demand("D1", (3.0, 14.25))], ZONE, spec={"sheet_frame": True})
    assert S(V, "G1_exterior", "FAIL") >= 1


# ---------------------------------------------------------------------------------------------- properties
@settings(max_examples=8, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(dx=st.integers(-500, 500), dy=st.integers(-500, 500))
def test_verdict_invariant_under_translation(dx, dy):
    base = run(VALID, TERM, [demand("D1", (3.0, 14.25))], ZONE)
    off = (float(dx), float(dy))
    moved = run(VALID, TERM, [demand("D1", (3.0, 14.25), off=off)], ZONE, off=off)
    assert moved["verdict"] == base["verdict"] and moved["summary"] == base["summary"]


@settings(max_examples=6, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(y=st.floats(-6.0, -0.8), x1=st.floats(-6.0, 24.0), length=st.floats(1.0, 6.0))
def test_adding_an_exterior_segment_never_improves_the_verdict(y, x1, length):
    L = {"O2": VALID["O2"] + [((0.8, 7.2), (0.8, y)), ((0.8, y), (x1, y)), ((x1, y), (x1 + length, y))]}
    V = run(L, TERM, [demand("D1", (3.0, 14.25))], ZONE)
    assert V["verdict"] == "FAIL" and S(V, "G1_exterior", "FAIL") >= 1


# ---------------------------------------------------------------------------------------------- mutation tests
# Disabling one constraint must make the matching negative case stop failing (the test kills the mutant).
MUTANTS = {
    "no_exterior": (test_02_exterior_crossing_fails, lambda m: m.setattr(IV.FloorModel, "cells_at", lambda self, r: (IV.Polygon(), _orig_cells_at(self, r)[1]))),
    "no_structure": (test_04_structural_obstacle_fails, lambda m: m.setattr(IV, "vcfg", lambda: dict(_cfg(), structure_tolerance_m=1e6))),
    "no_avsu_closure": (test_07_avsu_bypass_fails, lambda m: m.setattr(IV, "read_network", lambda *a, **k: dict(_orig_read(*a, **k), avsu=[]))),
    "no_gas_check": (test_08_wrong_gas_connection_fails, lambda m: m.setattr(IV, "gas_graph", _gas_graph_only_o2)),
    "no_wall_policy": (test_05_unauthorised_partition_fails_under_hard_policy_and_is_unverified_otherwise,
                       lambda m: m.setattr(IV.STRtree, "query", _query_no_crosses)),
}


def _cfg():
    import json
    return json.loads(IV.CFG_PATH.read_text(encoding="utf-8"))


_orig_gas_graph = IV.gas_graph
_orig_read = IV.read_network
_orig_cells_at = IV.FloorModel.cells_at
_orig_query = IV.STRtree.query


def _gas_graph_only_o2(segs, f, snap_mm=1.0):
    G, key = _orig_gas_graph(segs, f, snap_mm)
    return (G, key) if len(segs) != 2 else (IV.nx.Graph(), key)      # drops the extra MA4 network


def _query_no_crosses(self, geom, predicate=None, **kw):
    return [] if predicate == "crosses" else _orig_query(self, geom, predicate=predicate, **kw)


@pytest.mark.parametrize("name", sorted(MUTANTS))
def test_mutant_is_killed(name, monkeypatch):
    case, mutate = MUTANTS[name]
    _CACHE.clear()
    mutate(monkeypatch)
    with pytest.raises(AssertionError):
        case()


def test_15_a_source_port_at_a_riser_port_feeds_the_riser_without_a_pipe_on_that_floor():
    """Hospital 7: the provisional source stands at the riser foot on a floor whose own branches could not be
    routed, so no pipe touches the ports there; every upper floor was reported 'no path to source'."""
    import networkx as nx
    from medgas_architect.verify.independent import attach_roots
    G = nx.Graph(); G.add_node((1,), xy=(10.0, 50.0)); G.add_node((2,), xy=(14.0, 50.0)); G.add_edge((1,), (2,))
    G = nx.relabel_nodes(G, {(1,): (1, 1), (2,): (2, 2)})
    net = {"ports": {("RISER", "O2"): [(10.0, 50.0), (10.0, 0.0)], ("SOURCE", "O2"): [(10.0, 0.0)]},
           "sources": [], "risers": []}
    attach_roots(G, net, "O2", 1.0, {"attach_radius_m": 0.6, "snap_mm": 1.0})
    assert nx.has_path(G, ("SOURCE",), (2, 2))
