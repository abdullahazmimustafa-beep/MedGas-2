"""Engine 5.1 review round (independent reviewer of 5a21ebe, data/review51/review_visual.py): his tests kept as
regression tests, plus the fixes' own tests."""

import copy, json, os, sys, tempfile
import numpy as np
import pytest
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE)); sys.path.insert(0, HERE)
from test_v51_visual import built, fixture_reply, Fixture, region_at_m
from test_v50_proposals import PROJECT
from medgas_architect.understand import visual as VI
from medgas_architect.agent.exchange import Exchange
from medgas_architect.plan import proposals as PR
from medgas_architect import legend_mode as LM
from medgas_architect.pipeline import run

RUN = {"programme": {"approved": True, "source": "synthetic test"}}


def test_provider_failure_leaves_the_run_as_without_visual_reading():
    d, p, truth, S, rec = built()
    ans = LM.settle_recommended(p, os.path.join(d, "q"), unit="m", project=RUN)

    class Boom:
        supports_tools = False; label = "boom"
        def __call__(self, task, prompt, request, tools=None):
            if task == "floor_reading":
                raise RuntimeError("simulated provider outage")
            return {"contract": "1.0", "task": task, "request_id": request.get("request_id", ""), "items": []}
    try:
        r = run(p, os.path.join(d, "run"), unit="m", project=dict(RUN, legend_answers=ans), maps=False, legend=True, provider=Boom())
    except Exception as ex:
        pytest.fail(f"provider failure broke the run: {type(ex).__name__}: {ex}")
    assert r["legend"]["completeness"]["status"] == "COMPLETE"



def test_a_failed_visual_reading_is_listed_with_its_floor_and_reason():
    d, p, truth, S, rec = built()

    class Boom:
        supports_tools = False; label = "boom"
        def __call__(self, task, prompt, request, tools=None):
            raise RuntimeError("simulated provider outage")
    res, visual = LM.visual_stage(p, d, S, PROJECT, rec, provider=Boom())
    assert visual == {}
    fl = next(iter(res["floors"].values()))
    assert fl["status"] == "failed" and "simulated provider outage" in fl["reason"]
    it = res["items"][0]
    assert it["code"] == "L-VISUAL-FAILED" and it["message"].startswith("visual reading failed on floor ")


def test_outside_and_narrow_polygons_are_rejected():
    d, p, truth, S, rec = built()
    def make(rq):
        return fixture_reply(rq, truth, declared=[
            {"id": "D1", "polygon_m": [[200, 200], [210, 200], [210, 203], [200, 203]], "status": "inferred", "evidence": "outside"},
            {"id": "D2", "polygon_m": [[1.0, 7.0], [20.0, 7.0], [20.0, 7.5], [1.0, 7.5]], "status": "inferred", "evidence": "narrow"}])
    prov = Fixture(make)
    res = VI.read(S, d, Exchange(d, provider=prov), rec, PROJECT, arch=p)
    fl = next(iter(res["floors"].values()))
    assert fl["declared_corridors"] == []
    rep = json.load(open(os.path.join(d, "visual", next(iter(res["floors"])), "validation.json")))
    print([r["reason"] for r in rep["rejected"]])
    assert prov.calls == 2


def _reply_without_room(truth, poly, drop_xy):
    def make(rq):
        r = fixture_reply(rq, truth, declared=[{"id": "D1", "polygon_m": poly, "status": "inferred", "evidence": "fixture"}])
        rid = region_at_m(rq["geometry"], drop_xy)
        r["regions"] = [x for x in r["regions"] if x["id"] != rid]        # an incomplete reply: that room is not labelled
        return r
    return make


def test_carving_never_takes_a_room_of_the_engine_nor_opens_its_wall():
    d, p, truth, S, rec = built()
    poly = [[0.3, 3.8], [5.7, 3.8], [5.7, 8.2], [0.3, 8.2]]              # corridor + 2.2 m of WARD 1 below it
    prov = Fixture(_reply_without_room(truth, poly, (3.0, 2.0)))
    res, visual = LM.visual_stage(p, d, S, PROJECT, rec, provider=prov)
    fl = next(iter(res["floors"].values()))
    # 5.1 review: the validation now refuses it (test below); an engineer could still confirm such a polygon by hand
    fid = next(iter(visual))
    sp = S["spaces"][fid]
    ward = sp.region_at(3.0 / S["f"], 2.0 / S["f"])
    a0 = ward.area_m2; bar0 = int(sp.barrier.sum())
    ans = {"corridor_polygons": {truth["floors"][0]["title"]: [{"id": "D1", "polygon_m": poly, "corridor": True, "by": "engineer"}]}}
    PR.propose(S, rec, ans, visual=visual)
    print("WARD 1", ward.id, "area before", round(a0, 2), "after", round(S["spaces"][fid].regions[ward.id].area_m2, 2),
          "barrier cells opened", bar0 - int(S["spaces"][fid].barrier.sum()))
    assert S["spaces"][fid].regions[ward.id].area_m2 >= a0 - 0.5, "a room region of the engine lost cells to the polygon"
    assert bar0 - int(S["spaces"][fid].barrier.sum()) == 0, "a wall cell next to a room was opened"



def test_a_polygon_crossing_a_wall_is_refused_with_its_place():
    """Coordinator's rule (fix 2, revised): the danger is a wall, not a region label. The reviewer's polygon reaches
    2.2 m into WARD 1 across the corridor wall: refused, "crosses the wall at (x, y)"."""
    d, p, truth, S, rec = built()
    poly = [[0.3, 3.8], [5.7, 3.8], [5.7, 8.2], [0.3, 8.2]]
    prov = Fixture(_reply_without_room(truth, poly, (3.0, 2.0)))
    res = VI.read(S, d, Exchange(d, provider=prov), rec, PROJECT, arch=p)
    fl = next(iter(res["floors"].values()))
    assert fl["declared_corridors"] == []
    rep = json.load(open(os.path.join(d, "visual", next(iter(res["floors"])), "validation.json")))
    why = [r["reason"] for r in rep["rejected"] if r["section"] == "declared_corridors"]
    assert why and why[0].startswith("crosses the wall at ("), why


def test_a_polygon_over_a_corridor_merged_with_a_room_is_offered_with_a_warning_and_opens_no_wall():
    """A region the engine reads as a room but which holds the corridor (an open bay merged with it): the polygon on the
    corridor part is accepted, shown with "overlaps a region read as a room", never pre-selected; carving opens no wall."""
    from test_v50_corridor_routing import floor as floor_
    d, p, truth, S, rec = built([floor_({("bottom", 1): {"open": True}}, corridor_label=None)])   # the bay and the corridor: one region "WARD 2"
    T = truth["floors"][0]
    poly = [[0.2, 6.2], [23.8, 6.2], [23.8, 8.2], [0.2, 8.2]]
    def make(rq):
        r = fixture_reply(rq, truth, declared=[{"id": "D1", "polygon_m": poly, "status": "inferred", "evidence": "fixture corridor"}])
        cy = {g["id"]: g["centroid_m"][1] for g in rq["geometry"]["regions"]}
        for x in r["regions"]:                               # the reply reads the pieces of the corridor band as corridor;
            if 6.0 <= cy[x["id"]] <= 8.4:                    # the engine still reads the merged bay region as a room
                x["kind"] = "corridor"
        return r
    prov = Fixture(make)
    res, visual = LM.visual_stage(p, d, S, PROJECT, rec, provider=prov)
    fl = next(iter(res["floors"].values()))
    assert [x["id"] for x in fl["declared_corridors"]] == ["D1"], fl["rejected"]
    dc = fl["declared_corridors"][0]
    assert dc["overlaps_rooms"] and dc["preselect"] is False
    fid = next(iter(visual))
    R = PR.propose(S, rec, {}, visual=visual)
    c = next(c for c in R["cards"] if c["kind"] == "corridors")
    sub = next(s_ for s_ in c["subjects"] if s_.get("declared") == "D1")
    assert sub["warning"].startswith("overlaps a region read as a room (") and c["suggestion"]["answers"][sub["key"]] == "not corridor"
    bar0 = int(S["spaces"][fid].barrier.sum())
    PR.propose(S, rec, {"corridor_polygons": {T["title"]: [{"id": "D1", "polygon_m": poly, "corridor": True, "by": "engineer"}]}}, visual=visual)
    assert int(S["spaces"][fid].barrier.sum()) == bar0, "carving opened a wall cell"
    assert any("declared corridor" in r.department_basis for r in S["spaces"][fid].regions.values()), "the confirmed polygon was not carved"


def test_a_stored_polygon_is_not_revalidated_against_the_current_reading():
    d, p, truth, S, rec = built()
    fid = next(fl.id for fl in S["floors"] if not fl.auxiliary and fl.id in S["spaces"])
    sp = S["spaces"][fid]
    bar0 = int(sp.barrier.sum())
    poly = [[1.0, 1.0], [17.0, 1.0], [17.0, 4.0], [1.0, 4.0]]             # across three wards and two partitions
    ans = {"corridor_polygons": {truth["floors"][0]["title"]: [{"id": "D9", "polygon_m": poly, "corridor": True, "by": "visual reading"}]}}
    PR.propose(S, rec, ans)
    opened = bar0 - int(S["spaces"][fid].barrier.sum())
    print("partition cells opened by a stored polygon:", opened)
    assert opened == 0



def test_a_stored_polygon_that_fails_the_checks_is_asked_again_with_its_reason():
    d, p, truth, S, rec = built()
    R0, ans = None, {}
    for _ in range(8):
        R0 = PR.propose(S, rec, ans)
        more = PR.recommended(R0["cards"], ans)
        if more == ans:
            break
        ans = more
    assert R0["ready"]
    poly = [[1.0, 1.0], [17.0, 1.0], [17.0, 4.0], [1.0, 4.0]]             # across three wards and two partitions
    title = truth["floors"][0]["title"]
    a2 = dict(copy.deepcopy(ans), corridor_polygons={title: [{"id": "D9", "polygon_m": poly, "corridor": True, "by": "engineer"}]})
    R = PR.propose(S, rec, a2)
    c = next((c for c in R["cards"] if c["kind"] == "corridors"), None)
    assert c is not None, "a refused stored polygon must re-open the floor's corridors"
    sub = next(s for s in c["subjects"] if s.get("declared") == "D9")
    assert sub["refused"].startswith("crosses the wall at (") and c["suggestion"]["answers"][sub["key"]] == "not corridor"
    assert any(i["code"] == "L-POLYGON-REFUSED" and "D9" in i["message"] for i in R["items"])
    # answering it (not a corridor) settles the floor again
    a3 = PR.recommended(R["cards"], a2)
    assert PR.propose(S, rec, a3)["ready"]


# ---- review item 4: blocked branches and the reachability of a suggested move (reviewer's "split" case) ----------------
from test_v51_recovery import run_with, again                                  # noqa: E402
from test_v50_corridor_routing import floor                                    # noqa: E402


def test_a_move_whose_rooms_cannot_reach_the_box_is_not_recommended_and_blocked_branches_are_asked():
    truth, r, q, ans, d, p = run_with([floor(grid_lines=[{"x": 9.0, "layer": "A-WALL"}])])   # a wall across the corridor
    vc = [c for c in q["cards"] if c["kind"] == "valve_box_place"]
    assert vc
    for c in vc:
        key = c["subjects"][0]["key"]
        assert (c["suggestion"] or {}).get("answers", {}).get(key) != "move", "a move its rooms cannot reach is recommended"
        mv = next((a for a in c["answers"] if a["value"] == "move"), None)
        assert mv is None or ("cannot reach" in mv["text"] and mv["unreachable"] >= 1 and mv["units"] >= mv["unreachable"] and mv["distance_m"] >= 0)
    a2 = copy.deepcopy(ans)                                  # the engineer moves the box anyway (the reviewer's run)
    for c in vc:
        a2.setdefault("valve_box_places", {})[c["subjects"][0]["key"]] = "move"
    r2 = again(p, d, a2, "run2")
    q2 = json.load(open(os.path.join(d, "run2", "questions.json")))
    bc = [c for c in q2["cards"] if c["kind"] == "branch_blocked"]
    assert bc, [c["kind"] for c in q2["cards"]]
    c = bc[0]
    s = c["subjects"][0]
    assert s["units"] >= 1 and s["box"] and s["room"] is not None and c["writes"] == "room_doors"
    vals = [a["value"] for a in c["answers"]]
    assert any(v.startswith("d") for v in vals) and "edit_stage" in vals and c["pick"]["writes"] == "room_doors"
    assert c["picture"]["lines"], "the blocked line is drawn"
    # "connect at the edit stage": not asked again, the reason says so
    a3 = copy.deepcopy(a2)
    a3.setdefault("room_doors", {}).update({c_["subjects"][0]["key"]: "edit_stage" for c_ in bc})
    r3 = again(p, d, a3, "run3")
    q3 = json.load(open(os.path.join(d, "run3", "questions.json")))
    assert not [c_ for c_ in q3["cards"] if c_["kind"] == "branch_blocked"]
    assert any("edit stage" in i["reason"] for i in r3["legend"]["completeness"]["items"] if i.get("code") == "C-UNIT")


def test_same_request_same_key_in_an_independent_rerun():
    d, p, truth, S, rec = built()
    keys = []
    for _ in range(2):
        prov = Fixture(lambda rq: fixture_reply(rq, truth))
        dd = tempfile.mkdtemp()
        LM.visual_stage(p, dd, copy.deepcopy(S), PROJECT, rec, provider=prov)
        keys.append(prov.requests[0]["request_id"])
    assert keys[0] == keys[1]


def test_the_cache_key_holds_the_provider_and_the_prompt_and_not_the_picture_bytes():
    d, p, truth, S, rec = built()
    cache = tempfile.mkdtemp()
    a = Fixture(lambda rq: fixture_reply(rq, truth)); a.label = "REPLAY"
    res1, _ = LM.visual_stage(p, d, S, PROJECT, rec, provider=a, cache_dir=cache)
    b = Fixture(lambda rq: fixture_reply(rq, truth)); b.label = "anthropic"
    res2, _ = LM.visual_stage(p, tempfile.mkdtemp(), S, PROJECT, rec, provider=b, cache_dir=cache)
    assert b.calls == 1, "a reply of another provider (REPLAY) was reused"
    assert next(iter(res1["floors"].values()))["provider"] == "REPLAY"
    assert next(iter(res2["floors"].values()))["provider"] == "anthropic"
    c = Fixture(lambda rq: fixture_reply(rq, truth)); c.label = "REPLAY"
    S2 = copy.deepcopy(S)
    import medgas_architect.understand.visual as V2
    real = V2.draw
    V2.draw = lambda *a_, **k_: (b"other bytes of the same picture", real(*a_, **k_)[1])
    try:
        LM.visual_stage(p, tempfile.mkdtemp(), S2, PROJECT, rec, provider=c, cache_dir=cache)
    finally:
        V2.draw = real
    assert c.calls == 0, "the cache key depends on the picture's bytes"


def test_a_room_door_answer_that_matches_no_room_is_listed_as_an_orphan():
    d, p, truth, S, rec = built()
    R0, ans = None, {}
    for _ in range(8):
        R0 = PR.propose(S, rec, ans)
        more = PR.recommended(R0["cards"], ans)
        if more == ans:
            break
        ans = more
    a2 = dict(copy.deepcopy(ans), room_doors={f"{truth['floors'][0]['title']}|99.00|99.00": "s0"})
    R = PR.propose(S, rec, a2)
    it = [i for i in R["items"] if i["code"] == "L-ANSWER-ORPHAN" and "room door" in i["message"]]
    assert it and it[0]["where_m"] == [99.0, 99.0]
