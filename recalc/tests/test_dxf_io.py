"""What is taken from a drawing file, as a CAD program writes it."""
import ezdxf

from medgas_recalc import config as C, dxf_io


def _file(tmp_path):
    doc = ezdxf.new("R2010"); msp = doc.modelspace()
    doc.layers.add(C.ROUTE_LAYER); doc.layers.add(C.OUTLET_LAYER); doc.layers.add("WALLS")
    return doc, msp, tmp_path / "t.dxf"


def test_lines_and_straight_polylines_are_read_whatever_their_colour_or_layer_case(tmp_path):
    doc, msp, path = _file(tmp_path)
    msp.add_line((0, 0), (10, 0), dxfattribs={"layer": C.ROUTE_LAYER, "color": 1, "lineweight": 13})
    msp.add_line((10, 0), (10, 5), dxfattribs={"layer": C.ROUTE_LAYER.lower()})
    msp.add_lwpolyline([(10, 5), (20, 5), (20, 9)], dxfattribs={"layer": C.ROUTE_LAYER})
    msp.add_polyline2d([(20, 9), (30, 9), (30, 12)], dxfattribs={"layer": C.ROUTE_LAYER})
    msp.add_line((0, 0), (99, 99), dxfattribs={"layer": "WALLS"})
    doc.saveas(path)
    routes, marks = dxf_io.read_edit_file(path)
    assert routes["offences"] == []
    assert sorted(routes["segments"]) == [((0, 0), (10, 0)), ((10, 0), (10, 5)), ((10, 5), (20, 5)), ((20, 5), (20, 9)), ((20, 9), (30, 9)), ((30, 9), (30, 12))]


def test_a_closed_polyline_is_read_as_its_sides(tmp_path):
    doc, msp, path = _file(tmp_path)
    msp.add_lwpolyline([(0, 0), (4, 0), (4, 3)], close=True, dxfattribs={"layer": C.ROUTE_LAYER})
    doc.saveas(path)
    routes, _ = dxf_io.read_edit_file(path)
    assert len(routes["segments"]) == 3 and ((4.0, 3.0), (0.0, 0.0)) in routes["segments"]


def test_anything_curved_on_the_route_layer_is_an_offence_with_its_place(tmp_path):
    doc, msp, path = _file(tmp_path)
    msp.add_arc((5, 5), 2, 0, 90, dxfattribs={"layer": C.ROUTE_LAYER})
    msp.add_circle((1, 1), 1, dxfattribs={"layer": C.ROUTE_LAYER})
    msp.add_spline([(0, 0), (1, 2), (3, 1)], dxfattribs={"layer": C.ROUTE_LAYER})
    msp.add_lwpolyline([(0, 0, 0, 0, 0.5), (4, 0), (4, 3)], format="xyseb", dxfattribs={"layer": C.ROUTE_LAYER})
    msp.add_arc((50, 50), 2, 0, 90, dxfattribs={"layer": "WALLS"})
    doc.saveas(path)
    routes, _ = dxf_io.read_edit_file(path)
    kinds = sorted(o["type"] for o in routes["offences"])
    assert kinds == ["arc", "circle", "curved polyline piece", "spline"]
    assert all(o["xy"] is not None for o in routes["offences"] if o["type"] != "spline")
    assert routes["segments"] == [((4.0, 0.0), (4.0, 3.0))]                    # the straight side of the bulged polyline is still read


def test_marker_points_are_read_and_route_points_ignored(tmp_path):
    doc, msp, path = _file(tmp_path)
    msp.add_point((3, 4), dxfattribs={"layer": C.OUTLET_LAYER})
    msp.add_circle((3, 4), 0.1, dxfattribs={"layer": C.OUTLET_LAYER})
    msp.add_point((7, 7), dxfattribs={"layer": C.ROUTE_LAYER})
    doc.saveas(path)
    routes, marks = dxf_io.read_edit_file(path)
    assert marks == {C.OUTLET_LAYER: [(3.0, 4.0)]} and routes == {"segments": [], "offences": []}


# ---- 0.2: in the edit file only the engineer's own new lines are magenta
from types import SimpleNamespace as NS
from medgas_recalc.reader import Anchor


def _arch(tmp_path):
    doc = ezdxf.new("R2010"); msp = doc.modelspace()
    doc.layers.add("A-WALL", color=6)                                  # an architectural layer that happens to be magenta
    doc.layers.add("A-DOOR", color=3)
    msp.add_line((0, -5), (20, -5), dxfattribs={"layer": "A-DOOR", "color": 6})      # an entity set magenta by hand
    msp.add_line((0, -8), (20, -8), dxfattribs={"layer": "A-WALL"})
    blk = doc.blocks.new("SINK"); blk.add_circle((0, 0), 1, dxfattribs={"layer": "0", "color": 6})
    msp.add_blockref("SINK", (5, 5), dxfattribs={"layer": "A-DOOR"})
    p = tmp_path / "arch.dxf"; doc.saveas(p)
    return p


def test_existing_routes_are_written_in_a_colour_of_their_own_and_new_lines_stay_magenta(tmp_path):
    N = NS(floors={"F1": {"edges": [{"pts": [(0.0, 0.0), (10.0, 0.0)], "level": "terminal", "demand": "D1"}]}})
    anchors = {"F1": [Anchor("riser", "F1", (0.0, 0.0), None), Anchor("outlet", "D1", (10.0, 0.0), "Z1")]}
    out = tmp_path / "edit.dxf"
    dxf_io.export_edit(_arch(tmp_path), out, 1.0, N, anchors)
    doc = ezdxf.readfile(out)
    route = [e for e in doc.modelspace() if e.dxf.layer == C.ROUTE_LAYER]
    assert route and all(e.dxf.color == C.EXISTING_ROUTE_COLOUR != 6 for e in route)
    assert doc.layers.get(C.ROUTE_LAYER).color == 6                    # what the engineer draws ByLayer is magenta
    assert doc.header["$CECOLOR"] == 256                               # new entities: colour ByLayer


def test_magenta_in_the_architecture_is_greyed_in_the_edit_copy_only(tmp_path):
    arch = _arch(tmp_path)
    N = NS(floors={"F1": {"edges": []}})
    out = tmp_path / "edit.dxf"
    dxf_io.export_edit(arch, out, 1.0, N, {"F1": []})
    doc = ezdxf.readfile(out)
    assert doc.layers.get("A-WALL").color == C.QUIET_COLOUR
    assert all(e.dxf.color != 6 for e in doc.modelspace() if e.dxf.layer != C.ROUTE_LAYER)
    assert all(e.dxf.color != 6 for e in doc.blocks.get("SINK"))
    src = ezdxf.readfile(arch)                                         # the architect's file is untouched
    assert src.layers.get("A-WALL").color == 6
