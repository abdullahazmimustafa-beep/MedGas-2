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
    assert fl.bbox[0] > -6 and fl.bbox[2] < 18 + 14           # building 18 m wide (+ legend box), not the 49 m sheet
    import json
    model = json.loads(open(os.path.join(_, "u", "understanding.json")).read())
    assert sum(1 for r in model["frames"]["rectangles"] if r["verdict"] == "frame") == 2
    assert model["frames"]["removed_segments"] == 8
