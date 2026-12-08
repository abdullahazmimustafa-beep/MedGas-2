"""v3.0: floors come from the architecture wherever it is drawn (top level or inside blocks), never from the
medical-gas marks. Found on the held-out drawing, whose department plans are inserted as blocks."""
from medgas_architect.understand.extract import Drawing, BlockInstance
from medgas_architect.understand.floors import find_floors


def _plan(x0, y0, w, h, layer, owner):
    segs = [(x0, y0, x0 + w, y0, layer, owner), (x0 + w, y0, x0 + w, y0 + h, layer, owner),
            (x0 + w, y0 + h, x0, y0 + h, layer, owner), (x0, y0 + h, x0, y0, layer, owner)]
    for k in range(1, 6):
        xx = x0 + k * w / 6
        segs.append((xx, y0, xx, y0 + h, layer, owner))
    return segs


def _block(bid, x0, y0, w, h):
    return BlockInstance(bid, "DEPT PLAN", "dept plan", "sig", "0", x0, y0, 0.0, 1.0, 1.0, (x0, y0, x0 + w, y0 + h),
                         (x0 + w / 2, y0 + h / 2, w, h, 0.0), 0, None)


def _drawing(blocks, segs):
    layers = {}
    for s in segs:
        layers[s[4]] = layers.get(s[4], 0) + 1
    return Drawing("x", 6, blocks, [], segs, [], layers, (-100.0, -100.0, 500.0, 300.0))


def test_floor_plans_drawn_inside_blocks_are_floors():
    segs = _plan(0, 0, 60, 40, "A-WALL", "B1") + _plan(0, 120, 60, 40, "A-WALL", "B2")
    main = [fl for fl in find_floors(_drawing([_block("B1", 0, 0, 60, 40), _block("B2", 0, 120, 60, 40)], segs), 1.0)
            if not fl.auxiliary]
    assert len(main) == 2
    assert all(fl.bbox[2] - fl.bbox[0] >= 59 and fl.bbox[3] - fl.bbox[1] >= 39 for fl in main)


def test_medical_gas_marks_do_not_make_a_floor():
    segs = _plan(0, 0, 60, 40, "A-WALL", None) + _plan(300, 0, 30, 30, "MG-ZONE", None)
    floors = find_floors(_drawing([], segs), 1.0)
    assert floors and all(fl.bbox[0] < 100 for fl in floors)


def test_a_block_larger_than_any_building_does_not_join_floors():
    """A mis-scaled block (a cladding detail 2 km tall) laid across stacked floor plans must not merge them."""
    segs = _plan(0, 0, 60, 40, "A-WALL", "B1") + _plan(0, 60, 60, 40, "A-WALL", "B2") + _plan(0, 3000, 60, 40, "A-WALL", "B4")
    segs += [(30 + k * 0.5, -10, 30 + k * 0.5, 2000, "CLADDING", "B3") for k in range(4)]
    stray = BlockInstance("B3", "KOMPAKT", "kompakt", "sig", "0", 30, -10, 0.0, 1.0, 1.0, (30, -10, 31.5, 2000),
                          (30.75, 995, 2010, 1.5, 90.0), 0, None)
    d = _drawing([_block("B1", 0, 0, 60, 40), _block("B2", 0, 60, 60, 40), _block("B4", 0, 3000, 60, 40), stray], segs)
    d.extents = (-100.0, -100.0, 500.0, 3500.0)
    main = [fl for fl in find_floors(d, 1.0) if not fl.auxiliary]
    assert len(main) == 3 and all(fl.bbox[3] - fl.bbox[1] < 100 for fl in main)


def _title(tid, text, x, y, h=2.0):
    from medgas_architect.understand.extract import Text
    return Text(tid, text, "TITLE", x, y, h)


def test_two_floor_plans_joined_by_a_stray_line_are_split_between_their_titles():
    """Plans stacked 10 m apart, two long lines run from one into the other: the titles of two different levels
    and the near-empty band between the plans split them."""
    segs = _plan(0, 0, 60, 40, "A-WALL", None) + _plan(0, 50, 60, 40, "A-WALL", None)
    segs += [(x, y0, x, y0 + 40, "A-WALL", None) for y0 in (0, 50) for x in range(2, 60, 2)]   # rooms 2 m wide
    segs += [(21, 10, 21, 70, "DEFAULT", None), (41, 10, 41, 70, "DEFAULT", None)]
    d = _drawing([], segs)
    d.texts = [_title("T1", "FIRST FLOOR", 30, -3), _title("T2", "SECOND FLOOR", 30, 46)]
    main = sorted((fl for fl in find_floors(d, 1.0) if not fl.auxiliary), key=lambda fl: fl.bbox[1])
    assert [fl.name for fl in main] == ["FIRST FLOOR", "SECOND FLOOR"]


def test_titles_inside_one_plan_do_not_split_it():
    """Area labels that look like floor titles inside one plan (no empty band between them) keep it whole."""
    segs = _plan(0, 0, 60, 40, "A-WALL", None) + [(0, y, 60, y, "A-WALL", None) for y in range(4, 40, 4)]
    d = _drawing([], segs)
    d.texts = [_title("T1", "ROOF PLAN", 30, -3), _title("T2", "(BASEMENT+GROUND+3)", 30, 20, 1.8)]
    main = [fl for fl in find_floors(d, 1.0) if not fl.auxiliary]
    assert len(main) == 1


def test_a_sheet_frame_inserted_as_a_block_is_not_a_floor():
    """Code review: a frame block (with its title-block table) holds no walls, so it outlines no floor and takes no
    floor title; the plan drawn inside it is the floor."""
    frame = [(0, 0, 84, 0, "FRAME", "FR"), (84, 0, 84, 59, "FRAME", "FR"), (84, 59, 0, 59, "FRAME", "FR"),
             (0, 59, 0, 0, "FRAME", "FR")] + [(60, y, 84, y, "FRAME", "FR") for y in (2, 4, 6, 8, 10)] + [(60, 0, 60, 10, "FRAME", "FR")]
    plan = _plan(10, 15, 40, 30, "A-WALL", None)
    fr = BlockInstance("FR", "A1 FRAME", "a1 frame", "sig", "0", 0, 0, 0.0, 1.0, 1.0, (0, 0, 84, 59), (42, 29.5, 84, 59, 0.0), 0, None)
    d = _drawing([fr], frame + plan)
    d.texts = [_title("T1", "GROUND FLOOR PLAN", 30, 12)]
    main = [fl for fl in find_floors(d, 1.0) if not fl.auxiliary]
    assert len(main) == 1 and main[0].name == "GROUND FLOOR PLAN" and main[0].bbox[2] - main[0].bbox[0] < 60


def test_a_mis_scaled_block_nested_in_a_plan_block_does_not_join_floors():
    """Code review: the 2 km cladding block nested inside a plan block is excluded like a top-level one."""
    segs = _plan(0, 0, 60, 40, "A-WALL", "B1") + _plan(0, 60, 60, 40, "A-WALL", "B2") + _plan(0, 3000, 60, 40, "A-WALL", "B4")
    segs += [(30 + k * 0.5, -10, 30 + k * 0.5, 2000, "A-WALL", "B3") for k in range(4)]
    stray = BlockInstance("B3", "KOMPAKT", "kompakt", "sig", "0", 30, -10, 0.0, 1.0, 1.0, (30, -10, 31.5, 2000),
                          (30.75, 995, 2010, 1.5, 90.0), 1, "B1")
    d = _drawing([_block("B1", 0, 0, 60, 40), _block("B2", 0, 60, 60, 40), _block("B4", 0, 3000, 60, 40), stray], segs)
    d.extents = (-100.0, -100.0, 500.0, 3500.0)
    main = [fl for fl in find_floors(d, 1.0) if not fl.auxiliary]
    assert len(main) == 3 and all(fl.bbox[3] - fl.bbox[1] < 100 for fl in main)


def test_a_long_plan_block_with_few_top_level_marks_is_not_cut_short():
    """Code review: the drawing window comes from the blocks' extents, not their centres."""
    segs = _plan(0, 0, 160, 40, "A-WALL", "B1") + [(80, 20, 81, 20, "MARK", None)]
    main = [fl for fl in find_floors(_drawing([_block("B1", 0, 0, 160, 40)], segs), 1.0) if not fl.auxiliary]
    assert len(main) == 1 and main[0].bbox[2] - main[0].bbox[0] >= 159


def test_plans_with_titles_above_them_are_split_even_away_from_the_raster_edge():
    """Code review: the empty band is searched between the region's line work, never in its padding."""
    segs = _plan(0, 0, 60, 40, "A-WALL", None) + _plan(0, 50, 60, 40, "A-WALL", None)
    segs += [(x, y0, x, y0 + 40, "A-WALL", None) for y0 in (0, 50) for x in range(2, 60, 2)]
    segs += [(21, 10, 21, 70, "DEFAULT", None), (41, 10, 41, 70, "DEFAULT", None), (0, -30, 1, -30, "MARK", None)]
    d = _drawing([], segs)
    d.texts = [_title("T1", "FIRST FLOOR", 30, 42), _title("T2", "SECOND FLOOR", 30, 92)]
    main = sorted((fl for fl in find_floors(d, 1.0) if not fl.auxiliary), key=lambda fl: fl.bbox[1])
    assert [fl.name for fl in main] == ["FIRST FLOOR", "SECOND FLOOR"]


def test_a_small_tower_floor_titled_as_a_floor_is_a_floor():
    """A tower floor far smaller than the podium (under 15% of it) is a floor when a floor title names it; an
    untitled detail of the same size stays auxiliary (found on the held-out drawing: 11th and 12th floors)."""
    segs = _plan(0, 0, 200, 150, "A-WALL", None) + _plan(0, 300, 40, 40, "A-WALL", None) + _plan(300, 300, 40, 40, "A-WALL", None)
    d = _drawing([], segs)
    d.extents = (-100.0, -100.0, 500.0, 500.0)
    d.texts = [_title("T1", "GROUND FLOOR", 100, -5, 3.0), _title("T2", "11TH FLOOR", 20, 295, 3.0)]
    fl = find_floors(d, 1.0)
    main = sorted((x.name for x in fl if not x.auxiliary))
    assert main == ["11TH FLOOR", "GROUND FLOOR"]
    assert [x for x in fl if x.auxiliary and x.bbox[0] >= 290]
