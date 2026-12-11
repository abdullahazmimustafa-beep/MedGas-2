"""Engine 5.1, integration test 9 of ce18163 in the application (data/integ9): fixes, reproduced on synthetic floors."""
import copy
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_v51_recovery import run_with, again                                  # noqa: E402
from test_v50_corridor_routing import floor                                    # noqa: E402
from test_v51_integ8 import SPLIT, cards                                       # noqa: E402


def far_room_key(truth, S_f=1.0):
    T = truth["floors"][0]
    cx, cy = T["rooms"][0]["centre"]                       # WARD 1, left of the wall across the corridor
    return T["title"], (cx, cy)


def test_1_corridor_links_keep_every_answer_a_join_click_and_then_the_edit_stage():
    truth, r, q, ans, d, p = run_with(SPLIT)
    c = next(c for c in q["cards"] if c["kind"] == "corridor_split")
    key = c["subjects"][0]["key"]
    T = truth["floors"][0]
    cx, cy = T["rooms"][2]["centre"]                       # a click on a room region: it becomes a corridor (a join)
    click = {"kind": "corridor_split", "floor": key, "point": [cx, cy], "source": "engineer-click"}
    a2 = dict(copy.deepcopy(ans), corridor_links={key: [click, "edit_stage"]})
    r2 = again(p, d, a2, "run2")
    st = json.load(open(os.path.join(d, "run2", "legend-stage.json")))
    from medgas_architect.understand.engine import load_state
    S = load_state(os.path.join(d, "run2"))
    fid = next(iter(st["corridors"]))
    rid = S["spaces"][fid].region_at(cx, cy).id
    assert rid in st["corridors"][fid]["confirmed"], "the join click was lost"
    assert not [x for x in cards(d, "run2") if x["kind"] in ("corridor_split", "valve_box_place")], "the edit stage was not applied"
    assert any(row["state"] == "EDIT STAGE" for row in r2["legend"]["completeness"]["rows"])


def test_1b_an_answer_that_cannot_be_applied_is_listed_with_its_reason():
    """A door answer for a room whose valve box the engineer left to the edit stage (pieces not joined) cannot be used:
    before, it disappeared with no notice."""
    from medgas_architect.plan.recovery import room_key
    from medgas_architect.understand.engine import load_state
    truth, r, q, ans, d, p = run_with(SPLIT)
    c = next(c for c in q["cards"] if c["kind"] == "corridor_split")
    key = c["subjects"][0]["key"]
    a2 = dict(copy.deepcopy(ans), corridor_links={key: ["edit_stage"]})
    r2 = again(p, d, a2, "run2")
    S = load_state(os.path.join(d, "run2"))
    pl = json.load(open(os.path.join(d, "run2", "plan.json")))
    units = {u["id"]: u for u in pl["legend"]["units"]}
    kept = next(row["unit"] for row in r2["legend"]["completeness"]["rows"] if row["state"] == "EDIT STAGE")
    u = units[kept]
    rk = room_key(key, S["spaces"][u["floor"]].regions[u["region"]], S["f"])
    a3 = dict(copy.deepcopy(a2), room_doors={rk: "s0"})
    r3 = again(p, d, a3, "run3")
    items = r3["legend"]["completeness"]["other_items"]
    hit = [i for i in items if i.get("code") == "L-ANSWER-NOT-APPLIED" and rk in i["message"]]
    assert hit and "edit stage" in hit[0]["message"], [i.get("code") for i in items]


def test_3_door_options_name_regions_like_the_reason_and_carry_their_place():
    """The reason said "opens only to R10, R25" while the option said "toward R39"; and d<n>/o<n>/s<n> were numbers into
    a list that changed between rounds (doors opened meanwhile), so an answer could open another opening. Options now
    carry their place, and options and reasons name a region the same way: "<name> (R<n>)"."""
    import re
    truth, r, q, ans, d, p = run_with([floor({("bottom", 1): {"behind": True}})])
    c = next(c for c in q["cards"] if c["kind"] == "room_door")
    pts = [a for a in c["answers"] if a["value"] != "edit_stage"]
    assert pts and all(re.fullmatch(r"[ods]-?\d+_-?\d+", a["value"]) for a in pts), [a["value"] for a in pts]
    assert all(a.get("mark") and a["mark"][0] == a["value"][0] for a in pts)
    marks = {m[2] for m in c["picture"]["marks"]}
    assert all(a["mark"] in marks for a in pts)
    o = next(a for a in pts if a["value"].startswith("o"))
    assert re.search(r"WARD 1 \(R\d+\)", o["text"]), o["text"]
    reason = next(i["reason"] for i in r["legend"]["completeness"]["items"] if i.get("code") == "C-UNIT" and i["room"] == "WARD 2")
    assert re.search(r"WARD 1 \(R\d+\)", reason), reason
    # the answer opens the door where the option showed it
    a2 = dict(copy.deepcopy(ans), room_doors={c["subjects"][0]["key"]: next(a["value"] for a in pts if a["value"].startswith("s"))})
    r2 = again(p, d, a2, "run2")
    assert r2["legend"]["completeness"]["complete"] == r2["legend"]["completeness"]["units"]


def test_5_a_cached_run_reports_the_same_pending_agent_requests_as_a_full_run():
    import tempfile
    from synthetic_e5 import make_e5
    from medgas_architect.api import run_job
    d = tempfile.mkdtemp()
    p = os.path.join(d, "h.dxf")
    make_e5(p, [floor({("bottom", 2): {"label": "QWERTY ZONE"}})])          # a room name no vocabulary reads: asked
    cache = os.path.join(d, "cache")
    a = run_job(p, os.path.join(d, "o1"), unit="m", mode="legend", cache_dir=cache)
    b = run_job(p, os.path.join(d, "o2"), unit="m", mode="legend", cache_dir=cache)
    assert a["agent"]["pending_requests"] >= 1
    assert b["agent"]["pending_requests"] == a["agent"]["pending_requests"], (a["agent"], b["agent"])


def test_6_each_corridor_piece_has_its_own_colour_matching_its_label():
    import numpy as np
    from PIL import Image
    truth, r, q, ans, d, p = run_with(SPLIT)
    c = next(c for c in q["cards"] if c["kind"] == "corridor_split")
    pcs = c["picture"]["pieces"]
    assert len(pcs) >= 2 and len({x["colour"] for x in pcs}) == len(pcs)
    assert {x["label"] for x in pcs} <= {m[2] for m in c["picture"]["marks"]}
    img = np.asarray(Image.open(os.path.join(d, "run", c["image"])).convert("RGB")).astype(int)
    for x in pcs:
        rgb = np.array([int(x["colour"][i:i + 2], 16) for i in (1, 3, 5)])
        near = (np.abs(img - rgb).sum(axis=2) < 60).sum()
        assert near > 50, f"piece {x['label']} not drawn in its colour {x['colour']}"


def test_7_the_job_result_carries_the_completeness_counts():
    import tempfile
    from synthetic_e5 import make_e5
    from medgas_architect import legend_mode as LM
    from medgas_architect.api import run_job
    d = tempfile.mkdtemp()
    p = os.path.join(d, "h.dxf")
    make_e5(p, [floor()])
    ans = LM.settle_recommended(p, os.path.join(d, "q"), unit="m", project={"programme": {"approved": True}})
    ans.pop("_recommended", None)
    af = os.path.join(d, "a.json")
    json.dump({"format": "medgas-answers/1.0", "legend": ans}, open(af, "w"))
    res = run_job(p, os.path.join(d, "o"), unit="m", mode="legend", answers_file=af)
    comp = json.load(open(os.path.join(d, "o", "legend-result.json")))["completeness"]
    assert res["legend"]["units"] == comp["units"] and res["legend"]["complete"] == comp["complete"]
