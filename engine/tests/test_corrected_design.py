"""Independent control cases for exported design geometry, verification and equipment scope."""
from types import SimpleNamespace as NS

import ezdxf
import pytest
from shapely.geometry import LineString, Point

from medgas_architect.validate import validator as V
from medgas_architect.validate import invariants as I
from medgas_architect.export import legend_draw as LD
from medgas_architect.plan import from_equipment as FE


def test_unavailable_formula_never_becomes_a_pressure_pass_or_monotonicity_number():
    gv = {"pressure_state": "incomplete", "pressure": True, "limit": 5, "worst_path": {"total": 0},
          "rows": [{"id": "a", "from": "s", "to": "b", "flow_lpm": None, "drop": 0},
                   {"id": "b", "from": "b", "to": "c", "flow_lpm": 5, "drop": 0}]}
    calc = {"gases": {"O2": gv}}
    assert V._pressure_status(gv) == "not calculated"
    assert I._pressure(calc, {}, 1)
    assert V._flow_monotonic(calc)["sections_with_more_flow_than_their_upstream"] == 0


@pytest.mark.parametrize("name,kind", [("BHU 5 gases", "bedhead"), ("Wall Trunk 2 Gases", "wall_outlet"),
                                        ("Surgical pendant", "pendant"), ("Bridge 9", None), ("unknown", None)])
def test_marked_kind_uses_terminal_evidence_not_room_name(name, kind):
    assert FE.terminal_kind(NS(name=name)) == kind


def test_identified_valve_not_inserted_twice():
    choices = [{"id": i, "accepted": True, "drawn": val} for i, val in enumerate((False, True))]
    choices += [{"accepted": False}, {"accepted": True, "block_basis": "drawn valve box, kept as placed"}]
    assert LD.new_boxes(choices) == choices[:1]


@pytest.mark.parametrize("scale", [1.0, 0.001])
def test_half_mm_terminal_and_label_are_the_same_point(tmp_path, monkeypatch, scale):
    """Different floating-point spellings of a tie must not break a real connection."""
    import numpy as np
    doc = ezdxf.new()
    m = doc.modelspace()
    p = (13 / scale, 1.3875 / scale)
    q = (10 / scale, p[1])
    for k, at in (("RISER", q), ("SOURCE", q), ("TERMINAL", p)):
        m.add_circle(at, 0.1 / scale, dxfattribs={"layer": "MGA-" + k})
    m.add_text("u O2", dxfattribs={"layer": "MGA-TERMINAL"}).set_placement((p[0]+.15/scale, p[1]+.15/scale))
    m.add_line(q, p, dxfattribs={"layer": "MGA-O2"})
    f = tmp_path / "probe.dxf"
    doc.saveas(f)
    monkeypatch.setattr(V, "_excel_checks", lambda *a: {"ok": True})
    z = np.zeros((1, 1), int)
    sp = NS(regions={}, structure=z, labels=z, shape=z.shape, cell_of=lambda *p: (0, 0))
    d = NS(id="u", xy=(p[0], np.nextafter(p[1], 0)), status="confirmed_required", gases=["O2"])
    state = {"f": scale, "spaces": {"A": sp}, "floors": [NS(id="A", auxiliary=False, bbox=(0,0,20/scale,20/scale))], "demands": [d]}
    result = V.validate(f, "", state, {"zones":[{"demands":["u"]}]}, {"gases":{}})
    assert result["summary"]["connection_rate"] == "1/1", result["demands"]


def test_unavoidable_wall_crossing_downgrades_only_affected_route():
    from medgas_architect.generate.clearance import record_crossings
    from medgas_architect.generate.router import Network
    net = Network(risers={"F": {"xy": (0, 0)}}, gas_offsets={"O2": (0, 0)})
    legs = [((0,0), (2,0), None), ((2,0), (2,4), None), ((2,4), (2,5), "a"), ((2,0), (3,0), "b")]
    edges = [dict(pts=[p,q], gases=["O2"], demand=u, route="strict", zone="Z", level="terminal" if u else "zone")
             for p,q,u in legs]
    routes = {"units":{"a":"strict","b":"strict"}, "crossings":[], "zones":{"Z":"strict"}}
    net.floors["F"] = {"edges": edges, "routes":routes}
    record_crossings(net, "F", [(1, "O2", (2, 3))])
    assert edges[1]["route"] == "wall"
    assert routes["units"] == {"a":"wall","b":"strict"}
    assert routes["crossings"][0]["xy_m"] == [2,3]


def test_solid_wall_still_blocks_a_pipe_inside_swing_buffer():
    from medgas_architect.verify.independent import wall_verdict
    from shapely.geometry import box
    model = NS(doors=box(0,0,4,3))
    assert wall_verdict(model, Point(3.1, 2), True, [], "hard")[0] == "FAIL"
    assert wall_verdict(model, Point(2, 2), False, [], "hard")[0] == "PASS"


def test_labels_keep_their_intended_line_breaks_in_the_saved_dxf(tmp_path):
    from ezdxf import bbox
    from medgas_architect.export import labels
    d = ezdxf.new()
    d.appids.add("MEDGAS")
    section = {"key": "F|x|y", "a": (0,0), "b": (10,0), "text": "O2    12 mm\nMA4 15 mm\nVAC  22 mm", "half_width": .2}
    result = labels.place_labels([section], [], .16, 1)
    labels.draw(d.modelspace(), d, result, .16)
    p = tmp_path / "label.dxf"
    d.saveas(p)
    text, = ezdxf.readfile(p).modelspace().query("MTEXT")
    assert text.plain_text() == section["text"]
    assert text.dxf.width > 0
    bounds = bbox.extents([text])
    planned = result["placed"][0]["box"]
    assert bounds.extmin.y > .2
    assert bounds.extmin.y >= planned[1] - 1e-6 and bounds.extmax.x <= planned[2] + 1e-6


def test_provisional_plant_and_confirmed_terminal_have_independent_scope():
    from medgas_architect.equipment.read import Equipment, Terminal, Avsu
    import numpy as np
    arr = np.zeros((40,40), bool)
    sp = NS(origin=(0,0), cell=.2, labels=np.ones_like(arr, int), regions={"R1": NS(labels=[],kind="room")},
            inside=~arr, barrier=arr, structure=arr)
    state = {"f":1., "spaces":{"A":sp}, "floors":[NS(id="A", name="West", auxiliary=False)]}
    t = Terminal("P1","BHU","O2",(3,4),(2,3,4,5),None,"A",["O2"],"name")
    avsu = Avsu("B","AVSU",(1,2),(0,1,2,3),"A",["O2"],"name")
    eq = Equipment(terminals=[t], avsus=[avsu], zones={"Z":{"avsu":"B","terminals":["P1"]}},
                   risers={"A":{"xy":(1,1),"basis":"confirmed riser"}})
    plan, demands = FE.plan_from_equipment(state, eq, {})
    assert demands[0].unit_kind == "bedhead"
    assert plan["source"]["provisional"] and plan["source"]["scope"] == "riser_reference"
    assert any(i["id"] == "P-SOURCE" for i in plan["unresolved"])


def test_clearance_mask_leaves_room_for_outer_gas_past_a_jamb():
    import numpy as np
    from medgas_architect.generate.clearance import bundle_cells
    wall = np.zeros((40,40), bool)
    wall[20,:14] = True
    wall[20,26:] = True
    space = NS(cell=.1, barrier=wall, structure=np.zeros_like(wall))
    clear = bundle_cells(NS(pooled_all=lambda arr: arr), space, .3)
    assert clear[20,20]
    assert not clear[20,25]
    assert not clear[19,15]


def test_large_drafting_obstacle_has_bounded_grid_memory_and_still_blocks_labels():
    """A large sheet insert must not allocate one entry for each tiny grid cell."""
    from medgas_architect.export.labels import _Index
    idx = _Index(1.0)
    idx.add((-100, -100, 100, 100))
    assert len(idx.grid) < 5000
    assert idx.hits((0, 0, 1, 1))
    assert not idx.hits((100, 0, 101, 1))


def test_service_routed_past_a_box_must_not_pass_isolation():
    from test_verifier import run, demand, TERM, ZONE, VALID

    def verification(past):
        zone = dict(ZONE[0], floor="F1", gases_past_box=past)
        report = run(VALID, TERM, [demand("D1", TERM[0][1])], ZONE, plan_extra={"zones": [zone]})
        return report["items"]["N3_avsu_isolation"][0]["status"]

    assert verification([]) == "PASS"
    assert verification(["O2"]) == "UNVERIFIED"
