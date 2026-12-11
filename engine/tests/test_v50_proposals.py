"""Engine 5.0, item 2: block proposals in rooms, capacity, valve boxes, risers: picture questions answered through the
answers file. Nothing proposed is used without an answer."""
import json
import math
import os
import sys
import tempfile

import ezdxf
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from synthetic_e5 import make_e5, WARD_FLOOR                                  # noqa: E402
from medgas_architect.understand.engine import understand, load_state         # noqa: E402
from medgas_architect.plan import proposals as PR                             # noqa: E402
from medgas_architect.legend import library                                   # noqa: E402
from medgas_architect.legend.recognise import recognise                       # noqa: E402
from medgas_architect import answers as AN                                    # noqa: E402

PROJECT = {"programme": {"approved": True, "source": "synthetic test"}, "door_swings": True, "drawn_pipes_out": True}
BHU3, BR12, WT2, REC6 = "Patient BHU 3 GASES", "Bridge 12 GASES O2. MA4. VAC", "Wall Trunk 2 GASES O2. VAC", "Recovery BHU 6 GASES"


def read(floors=None, unit="m", edit=None):
    d = tempfile.mkdtemp()
    p = os.path.join(d, "h.dxf")
    truth = make_e5(p, floors, unit=unit, save=edit is None)
    if edit is not None:
        edit(truth["doc"]); truth["doc"].saveas(p)
    understand(p, os.path.join(d, "u"), unit=unit, project=PROJECT, maps=False)
    S = load_state(os.path.join(d, "u"))
    return truth, S, recognise(ezdxf.readfile(p), S["f"]), p


def settle(S, rec, rounds=6):
    """Answer every card as suggested until no new card appears (the test harness, not the engineer)."""
    ans = {}
    for _ in range(rounds):
        R = PR.propose(S, rec, ans)
        more = PR.recommended(R["cards"], ans)
        if more == ans:
            return R, ans
        ans = more
    raise AssertionError("questions did not settle")


def test_nothing_is_accepted_without_an_answer():
    truth, S, rec, _ = read()
    R = PR.propose(S, rec, {})
    assert R["units"] == [] and R["ready"] is False
    kinds = [c["kind"] for c in R["cards"]]
    assert "corridors" in kinds and "room_block" in kinds
    assert all(c["picture"]["floor"] and c["answers"] for c in R["cards"])
    assert R["why_not_ready"]


def test_room_kind_selects_the_legend_block():
    truth, S, rec, _ = read()
    R = PR.propose(S, rec, {})
    by = {r["label"]: r for r in R["rooms"]}
    assert by["WARD 1"]["candidates"] == [BHU3] and by["ICU"]["candidates"] == [BR12]
    assert by["X-RAY"]["candidates"] == [WT2] and by["RECOVERY"]["candidates"] == [REC6]
    assert "STORE" not in by and "NURSE STATION" not in by
    cards = {c["subjects"][0]["key"]: c for c in R["cards"] if c["kind"] == "room_block"}
    assert cards["ward"]["suggestion"]["answers"] == {"ward": BHU3}
    assert cards["ward"]["subjects"][0]["rooms"] == 3                 # one card covers the three wards


def test_units_stand_at_drawn_bed_heads_or_on_the_wall_facing_the_door_assumed():
    truth, S, rec, _ = read()
    R, ans = settle(S, rec)
    T, f = truth["floors"][0], S["f"]
    units = {}
    for u in R["units"]:
        units.setdefault(u["room_label"], []).append(u)
    w1 = next(r for r in T["rooms"] if r["label"] == "WARD 1")
    assert len(units["WARD 1"]) == 2 and all(u["basis"] == "bed head" and u["block"] == BHU3 for u in units["WARD 1"])
    for h in w1["beds"]:
        assert min(math.dist(h, u["xy"]) for u in units["WARD 1"]) * f <= 0.35
    xr = next(r for r in T["rooms"] if r["label"] == "X-RAY")
    (u,) = units["X-RAY"]
    assert u["assumed"] is True and u["basis"].startswith("ASSUMED") and u["block"] == WT2
    assert abs(u["xy"][0] - xr["doors"][0][0]) * f <= 0.6 and abs(u["xy"][1] - 14.4) * f <= 0.4      # the wall opposite the door


def test_bridge_capacity_is_asked_and_decides_the_count():
    truth, S, rec, _ = read()
    R, ans = settle(S, rec)
    card = next(c for c in PR.propose(S, rec, {k: v for k, v in ans.items() if k != "unit_capacity"})["cards"] if c["kind"] == "unit_capacity")
    assert card["subjects"][0]["key"] == BR12 and [a["value"] for a in card["answers"]][:2] == [1, 2]
    assert len([u for u in R["units"] if u["room_label"] == "ICU"]) == 2          # suggested: one unit per patient place
    R2 = PR.propose(S, rec, dict(ans, unit_capacity={BR12: 2}))
    icu = [u for u in R2["units"] if u["room_label"] == "ICU"]
    assert len(icu) == 1 and icu[0]["serves_positions"] == 2
    R3 = PR.propose(S, rec, {k: v for k, v in ans.items() if k != "unit_capacity"})
    assert not [u for u in R3["units"] if u["room_label"] == "ICU"]               # no answer, no bridge


def test_valve_boxes_are_proposed_in_the_corridor_with_the_rooms_they_serve():
    truth, S, rec, _ = read()
    R, ans = settle(S, rec)
    T = truth["floors"][0]
    x0, y0, x1, y1 = T["corridor"]
    assert R["valve_boxes"] and R["ready"] is True
    served = set()
    for v in R["valve_boxes"]:
        assert x0 <= v["xy"][0] <= x1 and y0 <= v["xy"][1] <= y1
        box = library.load().by_name[v["block"]]
        assert box["role"] == "valve_box" and set(box["gases"]) == set(v["gases"])
        assert v["accepted"] is True and v["rooms"]
        served |= set(v["units"])
    assert served == {u["id"] for u in R["units"]}
    assert R["risers"] and all(r["accepted"] for r in R["risers"].values())


def test_answers_travel_through_the_answers_file(tmp_path):
    truth, S, rec, _ = read()
    R, ans = settle(S, rec)
    p = tmp_path / "answers.json"
    p.write_text(json.dumps({"format": "medgas-answers/1.0", "legend": ans}))
    project = AN.to_project(AN.load_answers(p), {})
    R2 = PR.propose(S, rec, project["legend_answers"])
    assert [u["id"] for u in R2["units"]] == [u["id"] for u in R["units"]] and R2["ready"]
    p.write_text(json.dumps({"format": "medgas-answers/1.0", "legend": {"room_blocks": {"ward": 7}}}))
    with pytest.raises(AN.AnswersError):
        AN.load_answers(p)


def test_legend_blocks_already_in_the_drawing_are_kept_and_not_proposed_again():
    def edit(doc):
        from ezdxf.addons import Importer
        src = ezdxf.readfile(str(library.dxf_path()))
        imp = Importer(src, doc); imp.import_block(BHU3, rename=False); imp.finalize()
        doc.modelspace().add_blockref(BHU3, (2.0, 0.2), dxfattribs={"xscale": 0.001, "yscale": 0.001})
    truth, S, rec, _ = read(edit=edit)
    R, ans = settle(S, rec)
    w1 = [u for u in R["units"] if u["room_label"] == "WARD 1"]
    assert len(w1) == 1 and w1[0]["basis"] == "drawn legend block" and w1[0]["evidence"] == "name"
    assert len([u for u in R["units"] if u["room_label"] == "WARD 2"]) == 2


def test_proposals_are_deterministic():
    truth, S, rec, _ = read()
    a = PR.propose(S, rec, {}); b = PR.propose(S, rec, {})
    assert json.dumps(a["cards"], sort_keys=True, default=str) == json.dumps(b["cards"], sort_keys=True, default=str)


def test_a_floor_that_is_settled_is_routed_while_another_still_waits():
    two = [dict(WARD_FLOOR), dict(WARD_FLOOR, title="SECOND FLOOR PLAN")]
    truth, S, rec, _ = read(two)
    R, ans = settle(S, rec)
    first = S["floors"][0].name
    ans2 = dict(ans, risers={k: v for k, v in ans["risers"].items() if k == first},
                valve_boxes={k: v for k, v in ans["valve_boxes"].items() if k.startswith(first)})
    R2 = PR.propose(S, rec, ans2)
    assert R2["ready"] is True and "riser" in {c["kind"] for c in R2["cards"]}
    waiting = [u for u in R2["units"] if u["floor_name"] != first]
    assert waiting and all("no riser is settled" in u["not_routed_reason"] for u in waiting)
    assert all("not_routed_reason" not in u for u in R2["units"] if u["floor_name"] == first)


# ---- fix round of 2026-12-11 (first real drawing prepared with the legend)

def _legend_def(doc, name, s):
    """The legend's definition of a standard block, brought into the drawing under its own name (legend millimetres)."""
    from ezdxf.addons import Importer
    src = ezdxf.readfile(str(library.dxf_path()))
    imp = Importer(src, doc)
    imp.import_block(name, rename=False)
    imp.finalize()
    return 0.001 * s                                    # insert scale that draws it at its real size


def _with_unknown_blocks(doc):
    msp = doc.modelspace()
    doc.layers.add("O2"); doc.layers.add("FURNITURE")
    old = doc.blocks.new("ZZ MODULE 2 GAS")              # no legend block, but it reads as a unit: name, layer, gas texts
    old.add_lwpolyline([(0, 0), (0.3, 0), (0.3, 0.15), (0, 0.15)], close=True)
    old.add_text("O2", height=0.03).set_placement((0.05, 0.05)); old.add_text("VAC", height=0.03).set_placement((0.2, 0.05))
    tank = doc.blocks.new("BIG TANK 9")
    tank.add_circle((0, 0), 0.6); tank.add_line((-0.6, 0), (0.6, 0))
    chair = doc.blocks.new("CHAIR")
    chair.add_lwpolyline([(0, 0), (0.5, 0), (0.5, 0.5), (0, 0.5)], close=True)
    for x in (2.0, 8.0, 14.0):
        msp.add_blockref("ZZ MODULE 2 GAS", (x, 0.3), dxfattribs={"layer": "O2"})
    msp.add_blockref("BIG TANK 9", (15.0, 3.0), dxfattribs={"layer": "O2"})
    for x in (3.0, 9.0):
        msp.add_blockref("CHAIR", (x, 3.0), dxfattribs={"layer": "FURNITURE"})


def test_an_unknown_block_that_looks_like_medical_gas_is_one_question_per_name_never_ignored():
    truth, S, rec, _ = read(edit=_with_unknown_blocks)
    R = PR.propose(S, rec, {})
    cards = {c["subjects"][0]["key"]: c for c in R["cards"] if c["kind"] == "unknown_block"}
    assert sorted(cards) == ["BIG TANK 9", "ZZ MODULE 2 GAS"]                       # the chair is not asked about
    c = cards["ZZ MODULE 2 GAS"]
    assert c["subjects"][0]["inserts"] == 3 and c["writes"] == "legend_blocks" and c["title"] == "Which standard block is this?"
    values = [a["value"] for a in c["answers"]]
    assert values[-2:] == ["none", "plant"] and set(values[:-2]) == {b["name"] for b in library.load().blocks} and len(values) == 40
    assert "layer" in c["subjects"][0]["clues"] and "name" in c["subjects"][0]["clues"]
    assert c["suggestion"] is None and cards["BIG TANK 9"]["suggestion"]["answers"] == {"BIG TANK 9": "plant"}
    assert len(c["picture"]["marks"]) == 3                                           # every place of the group is marked
    assert not [i for i in R["items"] if "ignored" in i["message"]]


def test_the_answer_to_an_unknown_block_makes_it_a_unit_plant_or_nothing():
    truth, S, rec, _ = read(edit=_with_unknown_blocks)
    R = PR.propose(S, rec, {"legend_blocks": {"ZZ MODULE 2 GAS": WT2, "BIG TANK 9": "plant"}})
    assert not [c for c in R["cards"] if c["kind"] == "unknown_block"]
    mine = [u for u in R["units"] if u["block"] == WT2 and u["drawn"]]
    assert len(mine) == 3 and all(u["evidence"] == "engineer" for u in mine)
    plant = [i for i in R["items"] if i["code"] == "L-PLANT"]
    assert len(plant) == 1 and "BIG TANK 9" in plant[0]["message"] and plant[0]["level"] == "look"
    R = PR.propose(S, rec, {"legend_blocks": {"ZZ MODULE 2 GAS": "none", "BIG TANK 9": "none"}})
    assert not [u for u in R["units"] if u["drawn"]] and not [c for c in R["cards"] if c["kind"] == "unknown_block"]


def test_a_drawn_standard_unit_is_a_unit_in_any_room_and_its_room_gets_no_proposal():
    def edit(doc):
        k = _legend_def(doc, BHU3, 1.0)
        msp = doc.modelspace()
        msp.add_blockref(BHU3, (13.0, 0.4), dxfattribs={"xscale": k, "yscale": k})      # in STORE: no room kind of the legend
        msp.add_blockref(BHU3, (1.0, 0.4), dxfattribs={"xscale": k, "yscale": k})       # in WARD 1
    truth, S, rec, _ = read(edit=edit)
    R = PR.propose(S, rec, {})
    drawn = sorted((u["room_label"], u["block"], u["evidence"], u["basis"]) for u in R["units"] if u["drawn"])
    assert drawn == [("STORE", BHU3, "name", "drawn legend block"), ("WARD 1", BHU3, "name", "drawn legend block")]
    ward = next(c for c in R["cards"] if c["kind"] == "room_block" and c["subjects"][0]["key"] == "ward")
    assert ward["subjects"][0]["rooms"] == 2                       # WARD 2 and WARD 3: WARD 1 holds a drawn unit
    store = next(u for u in R["units"] if u["room_label"] == "STORE")
    assert store["room_kind"] is None and store["department"] is None


def _with_pipes(doc, units=True, short=False):
    doc.layers.add("O2"); doc.layers.add("VAC")
    msp = doc.modelspace()
    if units:
        k = _legend_def(doc, BHU3, 1.0)
        for x in (2.25, 8.25, 14.25):                                   # placed units the branches end at
            msp.add_blockref(BHU3, (x, 0.4), dxfattribs={"xscale": k, "yscale": k})
    if short:                                                            # a mark beside the shaft: 3 m, reaching nothing
        msp.add_line((20.0, 7.0), (23.0, 7.0), dxfattribs={"layer": "O2"})
        return
    for layer, y in (("O2", 7.0), ("VAC", 7.3)):
        msp.add_line((0.5, y), (23.0, y), dxfattribs={"layer": layer})
        for x in (3.0, 9.0, 15.0):
            msp.add_line((x, y), (x, 0.6), dxfattribs={"layer": layer})          # branches through the corridor wall to the units


def test_a_drawing_that_already_has_a_pipe_network_is_asked_about_first_and_never_routed_over_silently():
    truth0, S0, _, _ = read()
    truth, S, rec, _ = read(edit=_with_pipes)
    dp = S["drawn_pipes"]
    assert dp["in_floors_m"] == pytest.approx(22.5 + 3 * 6.4 + 22.5 + 3 * 6.7, abs=0.2) and sorted(dp["by_gas"]) == ["O2", "VAC"]
    # the drawn pipes are not walls: the rooms read as without them
    assert len(S["spaces"][next(iter(S["spaces"]))].regions) == len(S0["spaces"][next(iter(S0["spaces"]))].regions)
    R = PR.propose(S, rec, {})
    c = R["cards"][0]
    assert c["kind"] == "drawn_pipes" and R["ready"] is False and c["subjects"][0]["units_reached"] == 3
    assert [a["value"] for a in c["answers"]] == ["calculation_only", "route_anew", "stop"]
    assert c["suggestion"] is None and c["writes"] == "drawn_pipes"
    assert any("already has pipes" in w for w in R["why_not_ready"])
    R = PR.propose(S, rec, {"drawn_pipes": {"drawing": "route_anew"}})
    assert not [c for c in R["cards"] if c["kind"] == "drawn_pipes"] and R["stop"] is None
    assert [i for i in R["items"] if i["code"] == "L-DRAWN-PIPES" and "ignored" in i["message"]]
    for a in ("calculation_only", "stop"):
        R = PR.propose(S, rec, {"drawn_pipes": {"drawing": a}})
        assert R["ready"] is False and R["stop"]["answer"] == a and R["cards"] == []
    assert "Calculation only" in PR.propose(S, rec, {"drawn_pipes": {"drawing": "calculation_only"}})["stop"]["reason"]


def test_lines_on_gas_layers_that_are_no_network_are_listed_and_not_asked_about():
    # long lines that reach no placed unit (plant detail), and a short mark: neither is a network
    for edit, metres in ((lambda doc: _with_pipes(doc, units=False), 84.3), (lambda doc: _with_pipes(doc, short=True), 3.0)):
        truth, S, rec, _ = read(edit=edit)
        assert S["drawn_pipes"]["in_floors_m"] == pytest.approx(metres, abs=0.2)
        R = PR.propose(S, rec, {})
        assert not [c for c in R["cards"] if c["kind"] == "drawn_pipes"] and R["stop"] is None
        it = [i for i in R["items"] if i["code"] == "L-GAS-LAYER-LINES"]
        assert len(it) == 1 and it[0]["level"] == "look" and "not taken as a pipe network" in it[0]["message"]


def test_a_drawing_without_pipes_is_not_asked_about_them():
    truth, S, rec, _ = read()
    assert S["drawn_pipes"]["in_floors_m"] == 0.0
    R = PR.propose(S, rec, {})
    assert not [c for c in R["cards"] if c["kind"] == "drawn_pipes"] and R["stop"] is None
    assert not [i for i in R["items"] if i["code"] == "L-GAS-LAYER-LINES"]


def test_drawn_valve_boxes_are_kept_and_proposed_with_the_units_nearest_to_each():
    AV3, AV2, AV1 = "AVSu 3 GASES O2. MA4. VAC", "AVSU 2 GASES O2 and VAC", "AVSU 1 GAS O2"

    def edit(doc):
        k = _legend_def(doc, BHU3, 1.0)
        for n in (AV3, AV2, AV1):
            _legend_def(doc, n, 1.0)
        msp = doc.modelspace()
        for x in (1.0, 7.0, 19.0):                                     # WARD 1, WARD 2, WARD 3: drawn bed heads (O2, MA4, VAC)
            msp.add_blockref(BHU3, (x, 0.4), dxfattribs={"xscale": k, "yscale": k})
        msp.add_blockref(AV3, (3.0, 6.3), dxfattribs={"xscale": k, "yscale": k})        # in the corridor, at its lower wall
        msp.add_blockref(AV3, (19.0, 6.3), dxfattribs={"xscale": k, "yscale": k})
        msp.add_blockref(AV2, (7.0, 6.3), dxfattribs={"xscale": k, "yscale": k})        # nearest to WARD 2, but it carries no MA4
        msp.add_blockref(AV1, (12.0, 6.3), dxfattribs={"xscale": k, "yscale": k})       # no unit needs oxygen alone
    truth, S, rec, _ = read(edit=edit)
    R, ans = settle(S, rec)
    room = lambda i: next(u["room_label"] for u in R["units"] if u["id"] == i)
    gases = lambda i: set(next(u["gases"] for u in R["units"] if u["id"] == i))
    boxes = sorted((b for b in R["valve_boxes"] if b.get("drawn")), key=lambda b: b["xy"][0])
    assert [(b["block"], b["accepted"], b["block_basis"]) for b in boxes] == [(n, True, "drawn valve box, kept as placed") for n in (AV3, AV2, AV3)]
    wards = [sorted(r for r in map(room, b["units"]) if r.startswith("WARD")) for b in boxes]
    assert wards == [["WARD 1", "WARD 2"], [], ["WARD 3"]]            # WARD 2 goes to the nearest box that carries its gases
    assert boxes[1]["units"] and all(gases(i) <= {"O2", "VAC"} for i in boxes[1]["units"])
    assert all(gases(i) <= {"O2", "MA4", "VAC"} for b in (boxes[0], boxes[2]) for i in b["units"])
    assert all(abs(b["xy"][0] - x) < 1.6 and 6.0 <= b["xy"][1] <= 8.4 for b, x in zip(boxes, (3.2, 7.2, 19.2)))       # in the corridor, at the box
    unused = [i for i in R["items"] if i["code"] == "L-DRAWN-BOX-UNUSED"]
    assert len(unused) == 1 and AV1 in unused[0]["message"] and unused[0]["level"] == "confirm"
    # nothing is used before the engineer accepts: the first card about the boxes offers the drawn ones
    ans0 = {k: v for k, v in ans.items() if k != "valve_boxes"}
    R0 = PR.propose(S, rec, ans0)
    card = next(c for c in R0["cards"] if c["kind"] == "valve_box")
    assert sum(1 for s in card["subjects"] if s["block_basis"].startswith("drawn valve box")) == 3
    assert not any(b["accepted"] for b in R0["valve_boxes"])
