"""Engine 5.1, item 4: nothing stays silently unanswered after a change or a stop.

- A floor whose corridor answers no longer match the reading (the reading changed: every answer is an orphan) is asked
  again; before, the orphans left the floor "confirmed with no corridor" and nothing was ever asked or routed there.
- Units left unrouted by the router because the riser point, a valve box point or a room's way in is not passable become
  new cards of the same run (recovery cards)."""
import copy
import json
import os
import sys
import tempfile

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_v50_proposals import read, settle, PROJECT                          # noqa: E402
from synthetic_e5 import WARD_FLOOR                                           # noqa: E402
from medgas_architect.plan import proposals as PR                             # noqa: E402


def test_a_floor_whose_corridor_answers_are_all_orphans_is_asked_again():
    truth, S, rec, _ = read()
    R, ans = settle(S, rec)
    moved = copy.deepcopy(ans)
    for a in moved["corridors"]:
        a["signature"]["centroid_m"] = [a["signature"]["centroid_m"][0] + 7.0, a["signature"]["centroid_m"][1]]
    R2 = PR.propose(S, rec, moved)
    kinds = [c["kind"] for c in R2["cards"]]
    assert "corridors" in kinds, f"no corridors card after every corridor answer became an orphan: {kinds}"
    assert any(i["code"] == "L-ANSWER-ORPHAN" for i in R2["items"])
    assert not R2["ready"]


def test_answering_the_corridors_again_settles_the_floor_and_keeps_the_orphans_listed():
    truth, S, rec, _ = read()
    R, ans = settle(S, rec)
    moved = copy.deepcopy(ans)
    for a in moved["corridors"]:
        a["signature"]["centroid_m"] = [a["signature"]["centroid_m"][0] + 7.0, a["signature"]["centroid_m"][1]]
        a["region"] = "R9999"                                # an id the current reading does not have
    ans2 = moved
    for _ in range(6):
        R2 = PR.propose(S, rec, ans2)
        more = PR.recommended(R2["cards"], ans2)
        if more == ans2:
            break
        ans2 = more
    assert R2["ready"] and not any(c["kind"] == "corridors" for c in R2["cards"])
    assert any(i["code"] == "L-ANSWER-ORPHAN" for i in R2["items"])


# ---- recovery cards after routing ---------------------------------------------------------------------------------------
from test_v50_corridor_routing import floor, wall_crossings                 # noqa: E402
from synthetic_e5 import make_e5                                              # noqa: E402
from medgas_architect.pipeline import run                                     # noqa: E402
from medgas_architect import legend_mode as LM                                # noqa: E402

RUN = {"programme": {"approved": True, "source": "synthetic test"}}


def run_with(floors, edit=None):
    d = tempfile.mkdtemp()
    p = os.path.join(d, "h.dxf")
    truth = make_e5(p, floors)
    ans = LM.settle_recommended(p, os.path.join(d, "q"), unit="m", project=RUN)
    if edit:
        edit(ans)
    r = run(p, os.path.join(d, "run"), unit="m", project=dict(RUN, legend_answers=ans), maps=False, legend=True)
    q = json.load(open(os.path.join(d, "run", "questions.json")))
    return truth, r, q, ans, d, p


def again(p, d, ans, name):
    return run(p, os.path.join(d, name), unit="m", project=dict(RUN, legend_answers=ans), maps=False, legend=True)


def test_a_room_with_no_corridor_door_is_asked_after_routing_and_its_answer_is_used():
    truth, r, q, ans, d, p = run_with([floor({("bottom", 1): {"behind": True}})])
    cards = [c for c in q["cards"] if c["kind"] == "room_door"]
    assert len(cards) == 1, [c["kind"] for c in q["cards"]]
    c = cards[0]
    assert c["subjects"][0]["label"] == "WARD 2" and c["recovery"]["units"] == 2
    vals = [a["value"] for a in c["answers"]]
    assert any(v.startswith("o") for v in vals) and any(v.startswith("s") for v in vals) and "edit_stage" in vals
    assert c["pick"]["writes"] == "room_doors" and os.path.exists(os.path.join(d, "run", c["image"]))
    assert q["summary"]["after_routing"] == 1 and q["summary"]["open"] >= 1
    assert r["legend"]["stage"]["questions"]["open"] >= 1           # the app offers "answer the new questions"
    # the door is in the wall toward the corridor (a side Python found): the room is reached, no wall crossed elsewhere
    side = next(v for v in vals if v.startswith("s"))
    a2 = dict(copy.deepcopy(ans), room_doors={c["subjects"][0]["key"]: side})
    r2 = again(p, d, a2, "run2")
    comp = r2["legend"]["completeness"]
    assert comp["complete"] == comp["units"], [i["reason"] for i in comp["items"]]
    # through the neighbour's door instead
    via = next(v for v in vals if v.startswith("o"))
    r3 = again(p, d, dict(copy.deepcopy(ans), room_doors={c["subjects"][0]["key"]: via}), "run3")
    assert r3["legend"]["completeness"]["complete"] == r3["legend"]["completeness"]["units"]
    # "I decide at the edit stage": not asked again, the reason says so
    r4 = again(p, d, dict(copy.deepcopy(ans), room_doors={c["subjects"][0]["key"]: "edit_stage"}), "run4")
    q4 = json.load(open(os.path.join(d, "run4", "questions.json")))
    assert not [c for c in q4["cards"] if c["kind"] == "room_door"]
    bad = [i for i in r4["legend"]["completeness"]["items"] if i["code"] == "C-UNIT"]
    assert bad and all("edit stage" in i["reason"] for i in bad)


def test_a_riser_point_the_router_cannot_use_is_asked_again():
    T = {}

    def edit(ans):                                         # a riser answered far from any corridor
        k = next(iter(ans["risers"]))
        ans["risers"][k] = {"xy_m": [-7.0, 3.0], "basis": "test: a point 7 m outside the building"}
    truth, r, q, ans, d, p = run_with([floor()], edit)
    rc = [c for c in q["cards"] if c["kind"] == "riser"]
    assert rc and rc[0]["recovery"]["cause"] == "riser point not passable"
    assert "6 m" in rc[0]["subjects"][0]["rejected"]["reason"] and rc[0]["pick"]["kind"] == "point"
    opt = next(a for a in rc[0]["answers"] if a["value"] == "c0")
    a2 = copy.deepcopy(ans)
    a2["risers"][rc[0]["subjects"][0]["key"]] = {"xy_m": opt["xy_m"], "basis": opt["text"]}
    r2 = again(p, d, a2, "run2")
    assert r2["legend"]["completeness"]["status"] == "COMPLETE"


def test_a_valve_box_the_router_cannot_reach_is_asked_and_moved_by_the_answer():
    from medgas_architect.plan import recovery as RC
    from medgas_architect.plan import from_legend as FLg
    from medgas_architect.understand.engine import load_state
    truth, r, q, ans, d, p = run_with([floor()])
    S = load_state(os.path.join(d, "run"))
    # the stage of that run, with one box moved into a room by hand, and the router's failure for it
    stage = LM.run_stage(p, os.path.join(d, "st"), S, {"frames": None}, dict(RUN, legend_answers=ans, door_swings=True, drawn_pipes_out=True), pictures=False)
    R = stage["R"]
    b = next(b for b in R["valve_boxes"] if b["accepted"])
    b["xy"] = (b["xy"][0], 0.5)                             # in the rooms below the corridor
    fid = b["floor"]

    class Net:
        floors = {fid: {"edges": [], "failures": [{"floor": fid, "zone": b["id"], "demand": u, "what": "avsu", "reason": "AVSU point not passable"} for u in b["units"]]}}
    cards = RC.cards(S, R, Net, stage["masks"])
    vc = [c for c in cards if c["kind"] == "valve_box_place"]
    assert len(vc) == 1 and [a["value"] for a in vc[0]["answers"]] == ["move", "keep"] and vc[0]["suggestion"]["answers"][b["key"]] == "move"
    mv = next(a for a in vc[0]["answers"] if a["value"] == "move")["xy_m"]
    # the answer "move" puts the box on the corridor network (recomputed by the engine exactly as shown)
    items = []
    from medgas_architect.understand import corridors as CO
    cm = CO.corridor_mask(S["spaces"][fid], R["analysis"][fid]["confirmed"])
    PR.apply_box_place(S, b, {"valve_box_places": {b["key"]: "move"}}, cm, R["risers"][fid]["xy"], items)
    assert [round(b["xy"][0] * S["f"], 2), round(b["xy"][1] * S["f"], 2)] == mv and not items
    PR.apply_box_place(S, b, {"valve_box_places": {b["key"]: "keep"}}, cm, R["risers"][fid]["xy"], items)
    assert b["edit_stage"]


def test_a_room_door_answer_applies_on_a_floor_that_also_holds_an_orphaned_corridor_answer():
    """Found on the real drawing: a floor asked again for an orphan and settled by its matching answers was not yet in the
    confirmed set when the engineer's room doors were applied, so every door answer there was ignored."""
    def orphan(ans):
        a = copy.deepcopy(ans["corridors"][0])
        a["region"] = "R9999"; a["signature"] = dict(a["signature"], centroid_m=[500.0, 500.0], label="GONE")
        ans["corridors"].append(a)
    truth, r, q, ans, d, p = run_with([floor({("bottom", 1): {"behind": True}})], orphan)
    c = next(c for c in q["cards"] if c["kind"] == "room_door")
    side = next(a["value"] for a in c["answers"] if a["value"].startswith("s"))
    r2 = again(p, d, dict(copy.deepcopy(ans), room_doors={c["subjects"][0]["key"]: side}), "run2")
    comp = r2["legend"]["completeness"]
    assert comp["complete"] == comp["units"], [i["reason"] for i in comp["items"]]
