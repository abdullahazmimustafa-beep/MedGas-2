"""Engine 5.1, integration test of bdab454 in the application on the first real legend drawing (data/integ8): what kept
the run from settling, reproduced on synthetic floors (no drawing-specific rule)."""
import copy
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_v51_recovery import run_with, again                                  # noqa: E402
from test_v50_corridor_routing import floor                                    # noqa: E402

SPLIT = [floor(grid_lines=[{"x": 9.0, "layer": "A-WALL"}])]                    # a wall across the corridor


def cards(d, name):
    return json.load(open(os.path.join(d, name, "questions.json")))["cards"]


def test_1_a_valve_box_kept_for_the_edit_stage_is_not_asked_again_and_counts_as_the_engineers_decision():
    truth, r, q, ans, d, p = run_with(SPLIT)
    vc = [c for c in q["cards"] if c["kind"] == "valve_box_place"]
    assert vc
    a2 = copy.deepcopy(ans)
    for c in vc:
        a2.setdefault("valve_box_places", {})[c["subjects"][0]["key"]] = "keep"
    r2 = again(p, d, a2, "run2")
    assert not [c for c in cards(d, "run2") if c["kind"] == "valve_box_place"], "a box kept for the edit stage is asked again"
    comp = r2["legend"]["completeness"]
    kept = [row for row in comp["rows"] if row["state"] == "EDIT STAGE"]
    assert kept and all(i["level"] == "decided" for i in comp["items"] if i.get("code") == "C-UNIT" and i["unit"] in {k["unit"] for k in kept})
    assert "left to the edit stage by the engineer" in comp["headline"]


def test_2_a_suggested_riser_point_is_one_the_router_accepts_and_never_beside_the_refused_one():
    """In the application a riser answered in a small piece of corridor cut off from the floor's network (more than 6 m
    from it, under 5 % of its cells) was refused, and the card offered c0 7 cm away, in the same piece: accepting it failed
    again, round after round. The corridor mask is made here by hand: a 0.6 m pocket and the network from x = 9 m."""
    import math
    import numpy as np
    from test_v51_visual import built
    from medgas_architect.plan import recovery as RC
    from medgas_architect.understand import corridors as CO
    d, p, truth, S, rec = built()
    fid = next(fl.id for fl in S["floors"] if not fl.auxiliary and fl.id in S["spaces"])
    sp = S["spaces"][fid]
    T = truth["floors"][0]
    corr = CO.corridor_mask(sp, [sp.region_at(*T["corridor_centre"]).id])
    xs = sp.origin[0] + (np.arange(sp.shape[1]) + 0.5) * sp.cell
    corr &= ((xs < 0.6) | (xs > 9.0))[None, :]
    refused = (0.3, 7.2)
    g, ok, main = RC.network(S, fid, corr, refused)
    p_ = RC.riser_candidate(g, ok, refused)
    assert p_ is not None
    assert math.dist(p_, refused) > RC.SETTINGS["riser_avoid_m"], f"c0 {p_} lies beside the refused point"
    assert g.nearest_free_main(*p_, ok, max_m=6.0) is not None, "the router would refuse the suggested point"


def test_2b_after_a_failed_riser_answer_the_card_says_so():
    def edit(ans):
        k = next(iter(ans["risers"]))
        ans["risers"][k] = {"xy_m": [-7.0, 3.0], "basis": "test: outside"}
    truth, r, q, ans, d, p = run_with([floor()], edit)
    c = next(c for c in q["cards"] if c["kind"] == "riser" and c.get("recovery"))
    rej = c["subjects"][0]["rejected"]
    assert rej["previous_answer"] == "test: outside" and rej["failed"] is True


def test_3_one_recovery_thread_per_room_the_failed_answer_is_shown_and_after_two_only_the_edit_stage():
    truth, r, q, ans, d, p = run_with([floor({("bottom", 1): {"behind": True}})])
    c = next(c for c in q["cards"] if c["kind"] == "room_door")
    key = c["subjects"][0]["key"]
    cx, cy = truth["floors"][0]["rooms"][1]["centre"]
    click = {"kind": "room_door", "floor": key, "point": [cx, cy], "source": "engineer-click"}     # the middle of the room: no wall
    a2 = dict(copy.deepcopy(ans), room_doors={key: click}, room_door_history={key: [click]})
    again(p, d, a2, "run2")
    c2 = [x for x in cards(d, "run2") if x.get("recovery") and x["subjects"][0]["key"] == key]
    assert len(c2) == 1 and c2[0]["id"] == c["id"] and c2[0]["kind"] == "room_door", [(x["kind"], x["id"]) for x in c2]
    prev = c2[0]["subjects"][0]["previous"]
    assert prev["failed"] == 1 and prev["answer"] == "a clicked point" and prev["why"]
    assert len(c2[0]["answers"]) > 1
    a3 = dict(copy.deepcopy(a2), room_door_history={key: [click, dict(click, point=[cx + 0.5, cy])]})
    a3["room_doors"] = {key: dict(click, point=[cx + 0.5, cy])}
    again(p, d, a3, "run3")
    c3 = next(x for x in cards(d, "run3") if x.get("recovery") and x["subjects"][0]["key"] == key)
    assert c3["subjects"][0]["previous"]["failed"] == 2
    assert [a["value"] for a in c3["answers"]] == ["edit_stage"] and c3["pick"]["kind"] == "point"


def test_5_the_job_result_says_the_visual_reading_was_not_run_without_a_provider():
    import tempfile
    from synthetic_e5 import make_e5
    from medgas_architect.api import run_job
    d = tempfile.mkdtemp()
    p = os.path.join(d, "h.dxf")
    make_e5(p, [floor()])
    res = run_job(p, os.path.join(d, "out"), unit="m", mode="legend")
    vr = res["legend"]["visual_reading"]
    assert vr["status"] == "not run" and "no API key" in vr["reason"]


def test_6_a_split_corridor_network_is_shown_and_its_joining_asked():
    """In the application floor F2 stayed 0 routed: its confirmed corridors were 9 separate pieces, the riser on one and
    the valve boxes on others ("no corridor route joins its valve boxes to the riser"). Synthetic: a wall across the
    corridor."""
    truth, r, q, ans, d, p = run_with(SPLIT)
    sc = [c for c in q["cards"] if c["kind"] == "corridor_split"]
    assert len(sc) == 1, [c["kind"] for c in q["cards"]]
    c = sc[0]
    s = c["subjects"][0]
    assert len(s["pieces"]) >= 2 and s["riser_piece"] in [x["piece"] for x in s["pieces"]] and s["boxes_elsewhere"]
    assert c["pick"]["writes"] == "corridor_links" and [a["value"] for a in c["answers"]] == ["edit_stage"]
    assert any(str(m[2]).startswith("P") for m in c["picture"]["marks"])
    a2 = dict(copy.deepcopy(ans), corridor_links={s["key"]: "edit_stage"})
    r2 = again(p, d, a2, "run2")
    left = [c_ for c_ in cards(d, "run2") if c_["kind"] in ("corridor_split", "valve_box_place")]
    assert not left, [c_["kind"] for c_ in left]
    assert any(row["state"] == "EDIT STAGE" for row in r2["legend"]["completeness"]["rows"])


def test_6b_a_click_on_the_floor_confirms_the_region_under_it_as_a_corridor_link():
    from test_v50_proposals import read, settle
    from medgas_architect.plan import proposals as PR
    truth, S, rec, _ = read([floor({("bottom", 1): {"label": "LINK"}})])
    R, ans = settle(S, rec)
    fid = next(iter(R["analysis"]))
    T = truth["floors"][0]
    cx, cy = T["rooms"][1]["centre"]
    rid = S["spaces"][fid].region_at(cx, cy).id
    assert rid not in R["analysis"][fid]["confirmed"]
    key = T["title"]
    a2 = dict(copy.deepcopy(ans), corridor_links={key: [{"kind": "corridor_split", "floor": key, "point": [cx, cy], "source": "engineer-click"}]})
    R2 = PR.propose(S, rec, a2)
    assert rid in R2["analysis"][fid]["confirmed"]
