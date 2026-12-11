"""Engine 5.0, item 7: sheet frames are not the building; far-off isolated entities are ignored and listed."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from medgas_architect.understand.extract import Drawing, BlockInstance, canonical     # noqa: E402
from medgas_architect.understand import frames as FR                                    # noqa: E402
from medgas_architect.understand import floors as FL                                    # noqa: E402


def rect(x0, y0, x1, y1, layer="A-WALL"):
    return [(x0, y0, x1, y0, layer, None), (x1, y0, x1, y1, layer, None), (x1, y1, x0, y1, layer, None), (x0, y1, x0, y0, layer, None)]


def building(x0=0.0, y0=0.0, n=4, w=6.0, h=14.0):
    """An outer wall with partitions and a corridor wall attached to it."""
    s = rect(x0, y0, x0 + n * w, y0 + h)
    for i in range(1, n):
        s.append((x0 + i * w, y0, x0 + i * w, y0 + 6.0, "A-WALL", None))
        s.append((x0 + i * w, y0 + 8.0, x0 + i * w, y0 + h, "A-WALL", None))
    for y in (6.0, 8.0):
        for i in range(n):
            s.append((x0 + i * w, y0 + y, x0 + i * w + 2.4, y0 + y, "A-WALL", None))
            s.append((x0 + i * w + 3.6, y0 + y, x0 + (i + 1) * w, y0 + y, "A-WALL", None))
    return s


def drawing(segs, blocks=()):
    xs = [v for s in segs for v in (s[0], s[2])]; ys = [v for s in segs for v in (s[1], s[3])]
    return canonical(Drawing("mem", 6, list(blocks), [], list(segs), [], {"A-WALL": len(segs)}, (min(xs), min(ys), max(xs), max(ys))))


def kinds(rep):
    return sorted((round(r["bbox"][0], 1), r["verdict"]) for r in rep["rectangles"])


def test_a_frame_with_a_title_cell_is_a_frame_and_the_outer_wall_is_not():
    segs = building() + rect(-10, -10, 44, 24, "0")
    segs += [(34, -10, 34, -4, "0", None), (34, -4, 44, -4, "0", None), (34, -7, 44, -7, "0", None)]     # title cell, bottom right
    rep = FR.find_frames(drawing(segs), 1.0)
    assert kinds(rep) == [(-10.0, "frame"), (0.0, "building")]
    assert rep["rectangles"][0]["title_cell"] is True or rep["rectangles"][1]["title_cell"] is True
    d2, _ = FR.clean(drawing(segs), 1.0)
    assert not [s for s in d2.segments if min(s[0], s[2]) < -1 or max(s[0], s[2]) > 25]        # frame and title cell gone
    assert len([s for s in d2.segments]) == len(building())


def test_a_double_frame_is_two_frames():
    segs = building() + rect(-10, -10, 34, 24, "0") + rect(-10.6, -10.6, 34.6, 24.6, "0")
    rep = FR.find_frames(drawing(segs), 1.0)
    assert kinds(rep) == [(-10.6, "frame"), (-10.0, "frame"), (0.0, "building")]


def test_a_real_outer_wall_is_never_taken_as_a_frame_even_when_it_is_the_only_rectangle():
    rep = FR.find_frames(drawing(building()), 1.0)
    assert kinds(rep) == [(0.0, "building")]
    d2, _ = FR.clean(drawing(building()), 1.0)
    assert len(d2.segments) == len(building())


def test_an_outline_with_clearance_but_a_door_on_it_is_uncertain_and_kept():
    door = BlockInstance("B1", "DOOR 90", "DOOR 90", "sig", "A-DOOR", 12.0, -3.0, 0.0, 1.0, 1.0, (11.5, -3.1, 12.5, -2.1), (12, -2.6, 1, 1, 0), 0, None)
    segs = building() + rect(-3, -3, 27, 17, "0")
    d = drawing(segs, [door])
    rep = FR.find_frames(d, 1.0)
    assert kinds(rep) == [(-3.0, "uncertain"), (0.0, "building")]
    assert rep["questions"] and rep["questions"][0]["kind"] == "sheet_frame"
    d2, _ = FR.clean(d, 1.0)
    assert len(d2.segments) == len(segs)                       # nothing uncertain is removed
    d3, _ = FR.clean(d, 1.0, answers=[{"bbox_m": rep["questions"][0]["bbox_m"], "answer": "frame"}])
    assert len(d3.segments) == len(building())                 # the engineer's answer settles it


def test_frames_work_in_millimetres_too():
    k = 1000.0
    segs = [(s[0] * k, s[1] * k, s[2] * k, s[3] * k, s[4], s[5]) for s in building() + rect(-10, -10, 34, 24, "0")]
    rep = FR.find_frames(drawing(segs), 0.001)
    assert sorted(r["verdict"] for r in rep["rectangles"]) == ["building", "frame"]


def test_far_off_isolated_entities_are_ignored_and_listed_and_floors_are_found():
    far = [BlockInstance(f"B{i}", "LEVEL MARK", "LEVEL MARK", "sig", "A-ANNO", 1.559e6 + i, 3.0, 0.0, 1.0, 1.0,
                         (1.559e6 + i, 3.0, 1.559e6 + i + 0.5, 3.5), (1.559e6 + i, 3.2, 0.5, 0.5, 0), 0, None) for i in range(4)]
    d = drawing(building(), far)
    d = Drawing(d.source, 6, d.blocks, d.texts, d.segments, d.hatches, d.layers, (0, 0, 1.559e6 + 4, 14))
    d2, rep = FR.clean(d, 1.0)
    assert rep["far_off"]["ignored"] == 4 and len(rep["far_off"]["items"]) == 4
    assert d2.extents[2] < 100 and len(d2.blocks) == 0
    floors = FL.find_floors(d2, 1.0)                           # before: a grid 1,559 km wide (MemoryError)
    assert len([x for x in floors if not x.auxiliary]) == 1
    assert len(d.blocks) == 4                                  # the extraction itself is not changed


def test_understand_leaves_the_frame_out_of_the_floor_and_reports_it():
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from helpers import understand_spec
    truth, S, _ = understand_spec({"rooms_per_side": 3, "sheet_frame": True})
    fl = [x for x in S["floors"] if not x.auxiliary][0]
    assert fl.bbox[0] > -6 and fl.bbox[2] < 33 and fl.bbox[1] > -6      # the frame stands at -15 and 33
    import json
    model = json.loads(open(os.path.join(_, "u", "understanding.json")).read())
    assert sum(1 for r in model["frames"]["rectangles"] if r["verdict"] == "frame") == 2
    assert model["frames"]["removed_segments"] == 8


def test_frames_of_sheets_side_by_side_at_slightly_different_heights_are_all_found():
    # Cause found on a real three-sheet drawing: frame edges of neighbouring sheets lay 0.02-0.04 m apart in y, in an
    # order that made the line merge swallow one sheet's edge into the other's; the double frame was then not seen and
    # the outer frame was "uncertain" (the inner frame read as plan 0.8 m from it).
    segs = []
    for i, dy in enumerate((0.037, 0.018, 0.0)):                        # left sheet highest: the order that failed
        ox = i * 100.0
        segs += [(x0 + ox + 20, y0 + 20, x1 + ox + 20, y1 + 20, l, o) for x0, y0, x1, y1, l, o in building()]
        segs += rect(ox, dy, ox + 90, 60 + dy, "0") + rect(ox + 0.78, 0.78 + dy, ox + 89.22, 59.22 + dy, "0")
    rep = FR.find_frames(drawing(segs), 1.0)
    frames = sorted(round(r["bbox"][0], 2) for r in rep["rectangles"] if r["verdict"] == "frame")
    assert frames == [0.0, 0.78, 100.0, 100.78, 200.0, 200.78]
    assert rep["questions"] == []
    d2, rep2 = FR.clean(drawing(segs), 1.0)
    assert len(d2.segments) == 3 * len(building())


def test_merge_keeps_lines_with_separate_spans_apart():
    out = FR._merge([(18.022, 231.0, 321.0), (18.040, 130.0, 219.0), (18.059, 28.0, 118.0)], 0.05)
    assert sorted((round(a), round(b)) for _, a, b in out) == [(28, 118), (130, 219), (231, 321)]
    out = FR._merge([(5.0, 0.0, 4.0), (5.01, 3.9, 9.0), (5.0, 9.02, 12.0), (5.2, 0.0, 12.0)], 0.05)       # pieces of one edge join
    assert sorted((round(c, 1), round(a), round(b)) for c, a, b in out) == [(5.0, 0, 12), (5.2, 0, 12)]


def test_every_line_of_a_multi_line_frame_with_a_title_strip_is_a_frame():
    # a triple frame; the title strip hangs on the innermost line, so its cell lines come within 0.35 m of the middle
    # line; a rectangle formed by the innermost line and the title strip's top line is part of the frame too
    segs = [(x0 + 20, y0 + 30, x1 + 20, y1 + 30, l, o) for x0, y0, x1, y1, l, o in building()]
    segs += rect(0, 0, 90, 80, "0") + rect(0.78, 0.78, 89.22, 79.22, "0") + rect(1.13, 1.13, 88.87, 78.87, "0")
    segs += [(1.13, 8.4, 88.87, 8.4, "0", None), (30, 1.13, 30, 8.4, "0", None), (60, 1.13, 60, 8.4, "0", None), (30, 5, 88.87, 5, "0", None)]
    segs += [(1.5, 40, 1.6, 40.1, "0", None)]                             # a stray mark 0.4 m inside the innermost line
    rep = FR.find_frames(drawing(segs), 1.0)
    assert sorted((round(r["bbox"][0], 2), round(r["bbox"][1], 2), r["verdict"]) for r in rep["rectangles"]) == [
        (0.0, 0.0, "frame"), (0.78, 0.78, "frame"), (1.13, 1.13, "frame"), (1.13, 8.4, "frame"), (20.0, 30.0, "building")]
    assert rep["questions"] == []
    d2, _ = FR.clean(drawing(segs), 1.0)
    assert len(d2.segments) == len(building()) + 1                       # the frame lines and the title strip are gone


def test_a_rectangle_close_inside_a_frame_with_rooms_on_it_stays_a_building():
    segs = building() + rect(-0.6, -0.6, 24.6, 14.6, "0")               # no clearance: never a frame by nesting
    rep = FR.find_frames(drawing(segs), 1.0)
    assert kinds(rep) == [(-0.6, "building"), (0.0, "building")]


def _sheet_with_a_detail_above():
    plan = [(x0, y0 + 10, x1, y1 + 10, l, o) for x0, y0, x1, y1, l, o in building(n=6, w=8.0, h=40.0)]      # 48 x 40 m, y 10..50
    frame = rect(-3, 2, 51, 52.5, "0")                                    # 2.5 m clear above the plan
    detail = rect(10, 54.5, 18, 58.5, "M-EQ") + [(12, 54.5, 12, 58.5, "M-EQ", None), (14, 54.5, 14, 58.5, "M-EQ", None)]   # 2 m above the frame
    mark = BlockInstance("B9", "PLANT X", "PLANT X", "sig", "M-EQ", 12.0, 56.0, 0.0, 1.0, 1.0, (11.5, 55.5, 12.5, 56.5), (12, 56, 1, 1, 0), 0, None)
    return plan, frame, detail, mark


def test_what_is_drawn_outside_a_floors_sheet_frame_is_asked_and_cut_from_the_floor_only_on_the_engineers_answer():
    # Seen on a real drawing: a plant detail drawn just above the sheet frame joined the floor (the gap is under the
    # floor finder's closing distance), so blocks in the detail were placed "on the floor". The frame is evidence; the
    # decision is the engineer's.
    plan, frame, detail, mark = _sheet_with_a_detail_above()
    d = drawing(plan + frame + detail, [mark])
    d2, rep = FR.clean(d, 1.0)
    floors = FL.find_floors(d2, 1.0)
    fl = [x for x in floors if not x.auxiliary]
    assert len(fl) == 1 and fl[0].bbox[3] > 57                            # the finder alone joins the detail to the floor
    before = fl[0].bbox
    parts = FR.bound_floors(floors, rep, d2, 1.0)
    assert fl[0].bbox == before                                           # not answered: the floor stays as read
    assert len(parts) == 1 and parts[0]["floor"] == fl[0].name and parts[0]["segments"] == len(detail) and parts[0]["answer"] is None
    assert parts[0]["blocks"] == ["PLANT X"] and parts[0]["side"] == "above"
    key = parts[0]["key"]
    assert FR.bound_floors(floors, rep, d2, 1.0, {key: "floor"})[0]["answer"] == "floor" and fl[0].bbox == before
    parts = FR.bound_floors(floors, rep, d2, 1.0, {key: "outside"})
    assert parts[0]["answer"] == "outside" and parts[0]["key"] == key
    assert fl[0].bbox[3] <= 52.5 + 1e-6 and fl[0].bbox[1] <= 10 and fl[0].bbox[0] == before[0]     # cut at the frame; the plan is whole


def test_a_small_framed_box_inside_a_sheet_raises_no_question_about_the_floor():
    plan, _, _, _ = _sheet_with_a_detail_above()
    box = rect(60, 20, 72, 32, "0") + [(62, 22, 70, 22, "0", None), (62, 24, 70, 24, "0", None)]        # a key box beside the plan
    d = drawing(plan + box)
    d2, rep = FR.clean(d, 1.0)
    floors = FL.find_floors(d2, 1.0)
    before = [x.bbox for x in floors]
    assert FR.bound_floors(floors, rep, d2, 1.0) == [] and [x.bbox for x in floors] == before
