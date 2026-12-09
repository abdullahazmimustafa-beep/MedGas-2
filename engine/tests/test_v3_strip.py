"""v3.0: test inputs = the engineer's drawing with only the pipes removed, plus his AVSU groups (MG-ZONE)."""
import hashlib
import ezdxf
import numpy as np


def _doc(tmp_path):
    doc = ezdxf.new("R2018")
    for n in ("O2", "VAC", "A-WALL"):
        doc.layers.add(n)
    blk = doc.blocks.new("BHU 3 GASES")
    blk.add_line((0, 0), (1.5, 0)); blk.add_line((1.5, 0), (1.5, 0.2)); blk.add_line((1.5, 0.2), (0, 0.2)); blk.add_line((0, 0.2), (0, 0))
    msp = doc.modelspace()
    msp.add_line((0, 0), (10, 0), dxfattribs={"layer": "O2"})                 # pipe
    msp.add_lwpolyline([(10, 0), (10, 5)], dxfattribs={"layer": "VAC"})       # pipe
    msp.add_text("O2    12 mm", dxfattribs={"layer": "O2"})                  # diameter label
    msp.add_text("VAC", dxfattribs={"layer": "VAC"})                         # equipment annotation stays
    msp.add_blockref("BHU 3 GASES", (3, 2), dxfattribs={"layer": "O2"})       # terminal stays
    msp.add_circle((0, 0), 0.04, dxfattribs={"layer": "O2"})                  # riser stays
    msp.add_line((-5, -5), (20, -5), dxfattribs={"layer": "A-WALL"})          # architecture stays
    p = tmp_path / "gas.dxf"; doc.saveas(p)
    return p


def test_strip_removes_only_pipes_and_diameter_labels(tmp_path):
    from medgas_architect.equipment.strip import strip_pipes
    src = _doc(tmp_path); before = hashlib.sha256(src.read_bytes()).hexdigest()
    dst = tmp_path / "in.dxf"
    n = strip_pipes(src, dst, {"O2", "VAC"})
    assert hashlib.sha256(src.read_bytes()).hexdigest() == before
    msp = ezdxf.readfile(dst).modelspace()
    kinds = sorted((e.dxftype(), e.dxf.layer) for e in msp)
    assert ("LINE", "O2") not in kinds and ("LWPOLYLINE", "VAC") not in kinds
    assert ("INSERT", "O2") in kinds and ("CIRCLE", "O2") in kinds and ("LINE", "A-WALL") in kinds
    texts = [e.dxf.text for e in msp.query("TEXT")]
    assert texts == ["VAC"]
    assert n["removed"] == 3 and n["kept"] == 4


def test_zone_membership_follows_the_drawn_pipes_not_proximity():
    """Two AVSUs; terminal T2 sits next to A1 but its pipe goes to A2. A crossing (no shared point) is not a joint."""
    from medgas_architect.equipment.strip import zone_membership
    pipes = {"O2": np.array([
        [0, 0, 10, 0],        # A1 (box at 0,0) -> T1 at (10,0)
        [20, 0, 20, 10],      # A2 (box at 20,0) -> up
        [20, 10, 2, 10],      # -> T2 at (2,10), near A1 in plan distance? (A1 at 0,0: 10 m; A2 path 28 m)
        [5, -3, 5, 3],        # crossing the first pipe without a shared point: not connected
    ], float)}
    box = lambda x, y: (x - 0.2, y - 0.2, x + 0.2, y + 0.2)
    terminals = {"T1": box(10, 0), "T2": box(2, 10), "T3": box(5, 3)}
    avsus = {"A1": box(0, 0), "A2": box(20, 0)}
    z = zone_membership(pipes, terminals, avsus, f=1.0)
    assert z == {"T1": "A1", "T2": "A2"}          # T3 sits on a pipe that only crosses another: no zone


def test_zone_polygons_contain_their_own_terminals_only(tmp_path):
    from medgas_architect.equipment.strip import zone_polygons
    pts = {"A1": [(0, 0), (4, 0), (4, 3)], "A2": [(10, 0), (12, 2)]}
    avsu = {"A1": (-1, 0), "A2": (9, 0)}
    polys = zone_polygons(pts, avsu, f=1.0)
    from shapely.geometry import Point
    for a, P in polys.items():
        for b, ps in pts.items():
            for p in ps:
                assert P.contains(Point(p)) == (a == b)
        assert P.contains(Point(avsu[a]))


def test_an_entity_whose_vertices_are_plain_points_is_kept():      # v3.3: found on a drawing with MESH/MLINE entities
    from types import SimpleNamespace as NS
    from medgas_architect.equipment.strip import _drop_unresolved_xdict
    e = NS(vertices=[(0.0, 0.0, 0.0), (1.0, 0.0, 0.0)], has_extension_dict=False)
    _drop_unresolved_xdict(e)                        # must not raise
