"""v3.0: walls drawn inside an inserted plan block (department plans, cores) are walls; furniture symbols nested in
it are not; a block larger than any building adds nothing. Found on the held-out drawing."""
from medgas_architect.understand.extract import Drawing, BlockInstance
from medgas_architect.understand.floors import Floor
from medgas_architect.understand.rooms import interpret_rooms


def _blk(bid, name, x0, y0, x1, y1, parent=None, depth=0):
    return BlockInstance(bid, name, name.lower(), "sig", "0", x0, y0, 0.0, 1.0, 1.0, (x0, y0, x1, y1),
                         ((x0 + x1) / 2, (y0 + y1) / 2, max(x1 - x0, y1 - y0), min(x1 - x0, y1 - y0), 0.0), depth, parent)


def _rect(x0, y0, x1, y1, layer, owner):
    return [(x0, y0, x1, y0, layer, owner), (x1, y0, x1, y1, layer, owner), (x1, y1, x0, y1, layer, owner), (x0, y1, x0, y0, layer, owner)]


def _space(segs, blocks):
    layers = {}
    for s in segs:
        layers[s[4]] = layers.get(s[4], 0) + 1
    d = Drawing("x", 6, blocks, [], segs, [], layers, (-10.0, -10.0, 70.0, 50.0))
    return interpret_rooms(d, Floor("F1", "FIRST FLOOR", "title", (0.0, 0.0, 60.0, 40.0), 2400.0), 1.0)


def test_walls_inside_an_inserted_plan_block_are_read_as_if_drawn_at_top_level():
    walls = _rect(0, 0, 60, 40, "A-WALL", None) + [(30, 0, 30, 40, "A-WALL", None)]
    top = _space(walls, [])
    inner = _space([s[:5] + ("P",) for s in walls], [_blk("P", "DEPT PLAN", 0, 0, 60, 40)])
    assert (inner.barrier == top.barrier).all() and len(inner.regions) == len(top.regions) == 2


def test_furniture_nested_in_an_inserted_plan_is_not_a_wall():
    segs = _rect(0, 0, 60, 40, "A-WALL", "P") + _rect(10, 10, 12, 11, "FURNITURE", "BED")
    blocks = [_blk("P", "DEPT PLAN", 0, 0, 60, 40), _blk("BED", "BED", 10, 10, 12, 11, parent="P", depth=1)]
    sp = _space(segs, blocks)
    assert not sp.barrier[sp.cell_of(11, 10)]


def test_a_block_larger_than_any_building_adds_no_wall():
    segs = _rect(0, 0, 60, 40, "A-WALL", None) + [(30, -10, 30, 2000, "CLADDING", "K")]
    sp = _space(segs, [_blk("K", "KOMPAKT", 29, -10, 31, 2000)])
    assert not sp.barrier[sp.cell_of(30, 20)]


def test_room_names_written_inside_an_inserted_plan_are_read():
    """Code review: a room name drawn directly inside a department block names its room; one inside a symbol
    (a bed, a tag-less equipment block) does not."""
    from medgas_architect.understand.extract import Text
    from medgas_architect.understand.rooms import plan_text_ids
    blocks = [_blk("P", "DEPT PLAN", 0, 0, 60, 40), _blk("BED", "BED", 10, 10, 12, 11, parent="P", depth=1)]
    d = Drawing("x", 6, blocks, [Text("T1", "ELECTRICAL ROOM", "A-ANNO", 15, 20, 0.3, "", "P"),
                                 Text("T2", "BED", "A-FURN", 11, 10.5, 0.2, "", "BED")], [], [], {}, (-10.0, -10.0, 70.0, 50.0))
    assert plan_text_ids(d, 1.0) == {"T1"}


def test_the_independent_verifier_reads_walls_inside_an_inserted_plan_like_top_level_walls():
    """Held-out drawing: the verifier saw no walls in block-drawn plans, so it called 4,033 pipe pieces 'outside the
    building'. Walls drawn directly inside an inserted plan must give the verifier the same building."""
    from medgas_architect.verify.independent import FloorModel
    walls = _rect(0, 0, 60, 40, "A-WALL", None) + [(30, 0, 30, 40, "A-WALL", None), (0, 20, 25, 20, "A-WALL", None)]
    layers = {"A-WALL": len(walls)}
    top = FloorModel(Drawing("x", 6, [], [], walls, [], layers, (-10.0, -10.0, 70.0, 50.0)), "F1", (0.0, 0.0, 60.0, 40.0), 1.0)
    inner = FloorModel(Drawing("x", 6, [_blk("P", "DEPT PLAN", 0, 0, 60, 40)], [], [s[:5] + ("P",) for s in walls], [], layers,
                               (-10.0, -10.0, 70.0, 50.0)), "F1", (0.0, 0.0, 60.0, 40.0), 1.0)
    assert len(inner.walls) == len(top.walls) and inner.envelope_closed == top.envelope_closed
    assert abs(inner.exterior.area - top.exterior.area) < 1e-6
