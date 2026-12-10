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

PROJECT = {"programme": {"approved": True, "source": "synthetic test"}, "door_swings": True}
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
