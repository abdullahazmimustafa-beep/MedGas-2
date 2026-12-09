"""Pure-geometry tests of reading hand-drawn routes (no drawing file, no hospital)."""
import random

from medgas_recalc.reader import Anchor, build

R = Anchor("riser", "R", (0.0, 0.0), None)
B1 = Anchor("box", "Z1", (10.0, 0.0), "Z1")
B2 = Anchor("box", "Z2", (10.0, -10.0), "Z2")
O1 = Anchor("outlet", "O1", (15.0, 5.0), "Z1")
O2 = Anchor("outlet", "O2", (20.0, 5.0), "Z1")
O3 = Anchor("outlet", "O3", (15.0, -15.0), "Z2")
ANCH = [R, B1, B2, O1, O2, O3]
BASE = [((0, 0), (10, 0)), ((10, 0), (20, 0)), ((15, 0), (15, 5)), ((20, 0), (20, 5)),
        ((5, 0), (5, -10)), ((5, -10), (10, -10)), ((10, -10), (15, -10)), ((15, -10), (15, -15))]


def run(segs, anchors=ANCH):
    return build([(tuple(map(float, a)), tuple(map(float, b))) for a, b in segs], anchors, f=1.0, heal_m=0.05, near_m=0.30)


def codes(items):
    return sorted(x["code"] for x in items)


def test_clean_network_is_read_whole():
    r = run(BASE)
    assert r["blocking"] == []
    assert r["connected"] == {"O1", "O2", "O3"}
    lv = {(e["level"], e["zone"]) for e in r["edges"]}
    assert ("backbone", None) in lv and ("zone", "Z1") in lv and ("zone", "Z2") in lv
    t = {e["demand"]: e for e in r["edges"] if e["level"] == "terminal"}
    assert set(t) == {"O1", "O2", "O3"} and t["O1"]["pts"][-1] == (15.0, 5.0) and t["O1"]["zone"] == "Z1"
    # the tee made by a line END on another line is a joint
    assert any(e["level"] == "terminal" and e["pts"][0] == (15.0, 0.0) for e in r["edges"])


def test_crossing_without_an_end_is_not_a_joint():
    r = run(BASE + [((12, -3), (12, 3))])
    assert r["blocking"] == []
    assert "LOOSE_PIECE" in codes(r["notices"])
    assert not any((12.0, 0.0) in e["pts"] for e in r["edges"])


def test_small_gap_is_joined_and_logged():
    segs = [s for s in BASE if s != ((15, 0), (15, 5))] + [((15, 0), (15, 4.97))]
    r = run(segs)
    assert r["blocking"] == [] and "O1" in r["connected"]
    h = [x for x in r["notices"] if x["code"] == "GAP_JOINED"]
    assert len(h) == 1 and abs(h[0]["gap_m"] - 0.03) < 1e-9 and h[0]["to"] == "outlet O1"


def test_larger_gap_is_reported_not_joined():
    segs = [s for s in BASE if s != ((15, 0), (15, 5))] + [((15, 0), (15, 4.8))]
    r = run(segs)
    assert "O1" not in r["connected"]
    n = [x for x in r["blocking"] if x["code"] == "NEAR_MISS"]
    assert len(n) == 1 and abs(n[0]["gap_m"] - 0.20) < 1e-9 and n[0]["to"] == "outlet O1"
    assert any(x["code"] == "OUTLET_WITHOUT_PIPE" and x["ref"] == "O1" for x in r["notices"])


def test_gap_onto_a_line_is_joined():
    segs = [s for s in BASE if s != ((15, 0), (15, 5))] + [((15, 0.04), (15, 5))]
    r = run(segs)
    assert r["blocking"] == [] and "O1" in r["connected"]
    assert any(x["code"] == "GAP_JOINED" and x["to"] == "a line" for x in r["notices"])


def test_loop_is_blocking():
    r = run(BASE + [((15, 5), (20, 5))])
    assert "LOOP" in codes(r["blocking"])


def test_outlet_fed_through_the_wrong_box_is_blocking():
    segs = [s for s in BASE if s not in (((5, 0), (5, -10)), ((5, -10), (10, -10)), ((10, -10), (15, -10)), ((15, -10), (15, -15)))]
    r = run(segs + [((18, 0), (18, -15)), ((18, -15), (15, -15))])
    b = [x for x in r["blocking"] if x["code"] == "NOT_THROUGH_OWN_BOX"]
    assert [x["ref"] for x in b] == ["O3"]


def test_pipe_running_on_through_an_outlet_feeds_both():
    segs = [s for s in BASE if s != ((20, 0), (20, 5))] + [((15, 5), (20, 5))]
    r = run(segs)
    assert r["blocking"] == [] and r["connected"] == {"O1", "O2", "O3"}
    t = {e["demand"]: e for e in r["edges"] if e["level"] == "terminal"}
    assert t["O1"]["pts"] == [(15.0, 0.0), (15.0, 5.0)] and t["O2"]["pts"] == [(15.0, 5.0), (20.0, 5.0)]
    assert any(e["level"] == "zone" and e["pts"] == [(15.0, 0.0), (15.0, 5.0)] for e in r["edges"])     # ... and it is a run as well


def test_a_pipe_passing_exactly_over_an_outlet_feeds_it():
    segs = [s for s in BASE if s not in (((15, 0), (15, 5)), ((20, 0), (20, 5)))] + [((20, 0), (20, 5)), ((20, 5), (10, 5))]
    r = run(segs)
    assert r["blocking"] == [] and {"O1", "O2"} <= r["connected"]


def test_line_drawn_over_a_line_changes_nothing():
    a = run(BASE)
    b = run(BASE + [((0, 0), (10, 0)), ((2, 0), (8, 0))])
    assert b["blocking"] == [] and b["connected"] == a["connected"]
    assert sum(e["length"] for e in b["edges"]) == sum(e["length"] for e in a["edges"])


def test_piece_with_outlets_not_joined_to_the_riser_is_blocking():
    segs = [s for s in BASE if s != ((5, 0), (5, -10))]
    r = run(segs)
    assert any(x["code"] == "NOT_JOINED_TO_RISER" and "O3" in x["refs"] for x in r["blocking"])


def test_box_on_a_line_without_a_vertex_is_a_node():
    segs = [s for s in BASE if s not in (((0, 0), (10, 0)), ((10, 0), (20, 0)))] + [((0, 0), (20, 0))]
    r = run(segs)
    assert r["blocking"] == [] and r["connected"] == {"O1", "O2", "O3"}


def test_same_input_in_any_order_gives_the_same_result():
    a = run(BASE)
    segs = [(q, p) if i % 2 else (p, q) for i, (p, q) in enumerate(BASE)]
    random.Random(7).shuffle(segs)
    b = run(segs)
    assert a["edges"] == b["edges"] and a["notices"] == b["notices"]


def test_a_short_last_piece_is_never_swallowed():
    # the pipe turns 3 cm before the outlet: both the corner and the short piece stay exactly as drawn
    segs = [s for s in BASE if s != ((15, 0), (15, 5))] + [((15, 0), (15.03, 0)), ((15.03, 0), (15.03, 5)), ((15.03, 5), (15, 5))]
    r = run(segs)
    assert r["blocking"] == [] and "O1" in r["connected"]
    assert not [x for x in r["notices"] if x["code"] == "GAP_JOINED"]
    t = next(e for e in r["edges"] if e["demand"] == "O1")
    assert t["pts"] == [(15.03, 5.0), (15.0, 5.0)]


def test_two_free_ends_facing_each_other_are_joined_once():
    segs = [s for s in BASE if s != ((10, 0), (20, 0))] + [((10, 0), (14.98, 0)), ((15.01, 0), (20, 0)), ((15, 0.02), (15, 5))]
    segs = [s for s in segs if s != ((15, 0), (15, 5))]
    r = run(segs)
    assert r["blocking"] == [] and r["connected"] == {"O1", "O2", "O3"}


def test_a_stub_left_beside_pipes_that_are_fed_is_only_a_dead_end():
    # an old piece left pointing at a pipe 20 cm away, everything already fed: nothing is missing, so it is not a miss
    r = run(BASE + [((17, 0), (17, 4.8)), ((16.5, 5), (17.2, 5)), ((16.5, 5), (15, 5))][:1] + [((12, 0), (12, -9.8))])
    assert r["blocking"] == [] and r["connected"] == {"O1", "O2", "O3"}
    assert codes(r["notices"]).count("DEAD_END") == 2


def test_a_last_piece_under_a_millimetre_is_kept():
    # the bundle's own networks end some branches with a piece 0.9 mm long, beside a pipe that runs past
    o = Anchor("outlet", "O9", (15.0009, 3.0), "Z1")
    segs = [s for s in BASE if s != ((15, 0), (15, 5))] + [((15, 0), (15, 9)), ((15, 5), (15, 5.0)), ((15, 3), (15.0009, 3))]
    r = build([(tuple(map(float, a)), tuple(map(float, b))) for a, b in segs], ANCH + [o], f=1.0, heal_m=0.05, near_m=0.30)
    assert "O9" in r["connected"] and r["blocking"] == [], (r["blocking"], r["notices"])
    assert not [n for n in r["notices"] if n["code"] == "GAP_JOINED"]


def test_the_source_floor_pipe_to_the_riser_is_kept_though_it_feeds_no_outlet_there():
    S = Anchor("source", "SOURCE", (-20.0, 0.0), None)
    r = build([((-20.0, 0.0), (0.0, 0.0))], [S, R], f=1.0)
    assert r["blocking"] == [] and [e["pts"] for e in r["edges"]] == [[(-20.0, 0.0), (0.0, 0.0)]]
    r2 = build([((-20.0, 0.0), (0.0, 0.0)), ((0.0, 0.0), (0.0, 7.0))], [S, R], f=1.0)       # a stub beyond the riser feeds nothing
    assert [e["pts"] for e in r2["edges"]] == [[(-20.0, 0.0), (0.0, 0.0)]]


def test_clutter_of_a_fraction_of_a_millimetre_makes_no_loop():
    extra = [((15.0, 0.0002), (15.0, 0.0004)), ((15.0002, 0.0), (15.0, 0.0003)), ((14.9998, 0.0), (15.0002, 0.0))]
    r = build([(tuple(map(float, a)), tuple(map(float, b))) for a, b in BASE] + extra, ANCH, f=1.0)
    assert r["blocking"] == [] and r["connected"] == {"O1", "O2", "O3"}


def test_two_outlets_marked_on_one_point_are_both_fed_and_said():
    twin = Anchor("outlet", "O1b", (15.0, 5.0), "Z1")
    r = build([(tuple(map(float, a)), tuple(map(float, b))) for a, b in BASE], ANCH + [twin], f=1.0)
    assert r["blocking"] == [] and r["connected"] == {"O1", "O1b", "O2", "O3"}
    assert sorted(e["demand"] for e in r["edges"] if e["level"] == "terminal") == ["O1", "O1b", "O2", "O3"]
    assert [n["refs"] for n in r["notices"] if n["code"] == "OUTLETS_ON_ONE_POINT"] == [["O1", "O1b"]]
