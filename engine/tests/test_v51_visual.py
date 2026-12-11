"""Engine 5.1, items 1-3: the visual reading of a floor gives PROPOSALS that the cards show; nothing is used without the
engineer. Replies here are fixtures built from the request (a stand-in provider), never a live model."""
import base64
import copy
import json
import os
import sys
import tempfile
from types import SimpleNamespace

import numpy as np
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from synthetic_e5 import make_e5, WARD_FLOOR                                   # noqa: E402
from test_v50_proposals import PROJECT                                         # noqa: E402
from medgas_architect.understand.engine import understand, load_state         # noqa: E402
from medgas_architect.understand import visual as VI                           # noqa: E402
from medgas_architect.agent.exchange import Exchange                           # noqa: E402
from medgas_architect.agent import providers as PV                             # noqa: E402
from medgas_architect.plan import proposals as PR                              # noqa: E402
from medgas_architect import legend_mode as LM                                 # noqa: E402


def built(floors=None, unit="m"):
    d = tempfile.mkdtemp()
    p = os.path.join(d, "h.dxf")
    truth = make_e5(p, floors, unit=unit)
    understand(p, os.path.join(d, "u"), unit=unit, project=PROJECT, maps=False)
    S = load_state(os.path.join(d, "u"))
    return d, p, truth, S, LM._recognise(p, S["f"])


def region_at_m(geom, xy):
    from shapely.geometry import Point
    for r in geom["regions"]:
        for poly in r["polygon_m"]:
            from shapely.geometry import Polygon
            if Polygon(poly[0], poly[1:]).buffer(0.05).contains(Point(xy)):
                return r["id"]
    return None


def fixture_reply(request, truth, *, declared=None, riser=None, corrections=()):
    """A reply of the schema made from the request: the corridor's region is a corridor (confirmed), every other region
    a room (inferred), one door per room (recorded only), plus the optional declared polygon, riser and corrections."""
    g = request["geometry"]
    f = g["metres_per_unit"]
    T = truth["floors"][0]
    cx, cy = T["corridor_centre"]
    corr = region_at_m(g, (cx * f, cy * f))
    regions = [{"id": r["id"], "kind": "corridor" if r["id"] == corr else "room", "status": "confirmed" if r["id"] == corr else "inferred",
                "evidence": "fixture: the long band between the room rows" if r["id"] == corr else "fixture"} for r in g["regions"]]
    return {"schema": "hybrid-floor-reading/1", "drawing_sha16": request["drawing_sha16"], "floor": request["floor"]["id"],
            "regions": regions, "declared_corridors": declared or [], "doors": [], "beds": [],
            "block_corrections": list(corrections),
            "riser": riser or {"point_m": None, "status": "unresolved", "evidence": "fixture: no riser given"},
            "conflicts": [], "review": []}


class Fixture:
    """A stand-in provider without tools: answers with ``make(request)`` and counts its calls."""
    supports_tools = False
    label = "fixture"

    def __init__(self, make):
        self.make, self.calls, self.requests = make, 0, []

    def __call__(self, task, prompt, request, tools=None):
        self.calls += 1
        self.requests.append(request)
        return self.make(request)


def test_without_a_provider_the_visual_reading_is_not_run_and_nothing_changes():
    d, p, truth, S, rec = built()
    ex = Exchange(d, provider=None)
    res = VI.read(S, d, ex, rec, PROJECT, arch=p)
    assert res["status"] == "not run" and "no engineering provider" in res["reason"]
    assert PR.propose(S, rec, {})["cards"] == PR.propose(S, rec, {}, visual={})["cards"]


def test_the_request_carries_the_whole_floor_picture_the_geometry_in_metres_and_the_tiles():
    d, p, truth, S, rec = built(unit="mm")
    prov = Fixture(lambda rq: fixture_reply(rq, truth))
    VI.read(S, d, Exchange(d, provider=prov), rec, PROJECT, arch=p)
    rq = prov.requests[0]
    assert rq["schema"] == "hybrid-floor-reading/1" and rq["picture"]["media_type"] == "image/png"
    png = base64.b64decode(rq["picture"]["data_base64"])
    assert png[:8] == b"\x89PNG\r\n\x1a\n"
    g = rq["geometry"]
    assert g["metres_per_unit"] == pytest.approx(0.001)
    W = truth["floors"][0]["width_m"]
    assert g["floor"]["bbox_m"][2] - g["floor"]["bbox_m"][0] == pytest.approx(W, abs=3.0)       # metres, not millimetres
    assert len(rq["tiles"]) == 4 and all(t["picture"]["data_base64"] for t in rq["tiles"])     # no tools: pre-rendered tiles
    assert "Patient BHU 3 GASES" in rq["legend_blocks"]


def test_validation_drops_what_python_refutes():
    d, p, truth, S, rec = built()
    T = truth["floors"][0]
    wall_poly = [[0.5, -1.0], [3.5, -1.0], [3.5, 20.0], [0.5, 20.0]]           # across the room rows: crosses walls
    corr_poly = [[0.2, 6.2], [23.8, 6.2], [23.8, 8.2], [0.2, 8.2]]             # inside the corridor
    bad = []

    def make(rq):
        r = fixture_reply(rq, truth, declared=[{"id": "D1", "polygon_m": wall_poly, "status": "inferred", "evidence": "fixture across walls"},
                                               {"id": "D2", "polygon_m": corr_poly, "status": "inferred", "evidence": "fixture in the corridor"}],
                          riser={"point_m": [T["walls"][0][0], T["walls"][0][1]], "status": "inferred", "evidence": "fixture on a wall corner"},
                          corrections=[{"handle": "NOPE", "is": "shaft mark", "status": "inferred", "evidence": "fixture unknown handle"}])
        r["regions"].append({"id": "R99999", "kind": "room", "status": "inferred", "evidence": "fixture unknown id"})
        return r
    prov = Fixture(make)
    res = VI.read(S, d, Exchange(d, provider=prov), rec, PROJECT, arch=p)
    fl = next(iter(res["floors"].values()))
    assert prov.calls == 2                                    # one retry with the reasons, then the reply is final
    assert [x["id"] for x in fl["declared_corridors"]] == ["D2"]
    assert fl["riser"] is None or fl["riser"]["point_m"] is None
    assert fl["block_corrections"] == []
    assert "R99999" not in fl["regions"]
    rep = json.loads(open(os.path.join(d, "visual", next(iter(res["floors"])), "validation.json")).read())
    reasons = " ".join(r["reason"] for r in rep["rejected"])
    assert ("crosses walls" in reasons or "covers rooms" in reasons or "crosses the wall at" in reasons) and "wall or structure" in reasons and "not in the geometry" in reasons


def test_proposals_appear_on_the_cards_and_nothing_is_confirmed_by_them():
    d, p, truth, S, rec = built()
    T = truth["floors"][0]
    sx = (T["shaft"][0] + T["shaft"][2]) / 2 * S["f"]; sy = (T["shaft"][1] + T["shaft"][3]) / 2 * S["f"]
    prov = Fixture(lambda rq: fixture_reply(rq, truth, riser={"point_m": [sx - 1.5, sy], "status": "inferred", "evidence": "fixture: corridor end beside the shaft"},
                                            declared=[{"id": "D1", "polygon_m": [[0.2, 6.2], [5.0, 6.2], [5.0, 8.2], [0.2, 8.2]], "status": "inferred",
                                                       "evidence": "fixture: corridor west end"}]))
    res, visual = LM.visual_stage(p, d, S, PROJECT, rec, provider=prov)
    assert res["status"] == "run" and visual
    R = PR.propose(S, rec, {}, visual=visual)
    assert not R["ready"] and not R["units"]                  # nothing accepted from the reading alone
    c = next(c for c in R["cards"] if c["kind"] == "corridors")
    assert c["suggestion"]["by"] == "engine and visual reading"
    assert any(s.get("visual", {}).get("kind") == "corridor" for s in c["subjects"])
    dec = [s for s in c["subjects"] if s.get("declared")]
    assert dec and dec[0]["visual"]["by"] == "visual reading" and c["picture"]["polygons"]
    ans = PR.recommended(R["cards"], {})                     # a test harness accepting the suggestions
    assert ans["corridor_polygons"][T["title"]][0]["id"] == "D1"
    rc = None
    for _ in range(6):                                       # rounds: the riser is asked once units are accepted
        R2 = PR.propose(S, rec, ans, visual=visual)
        rc = next((c for c in R2["cards"] if c["kind"] == "riser"), None)
        if rc:
            break
        ans = PR.recommended(R2["cards"], ans)
    assert rc is not None
    v = [a for a in rc["answers"] if a.get("by") == "visual reading"]
    assert v and v[0]["value"].startswith("c") and v[0]["evidence"]


def test_a_cached_reply_is_replayed_without_a_call():
    d, p, truth, S, rec = built()
    prov = Fixture(lambda rq: fixture_reply(rq, truth))
    cache = tempfile.mkdtemp()
    a, _ = LM.visual_stage(p, d, S, PROJECT, rec, provider=prov, cache_dir=cache)
    again_ = Fixture(lambda rq: fixture_reply(rq, truth))     # the same provider again: replayed from the cache
    b, vb = LM.visual_stage(p, tempfile.mkdtemp(), S, dict(PROJECT, visual_reading=True), rec, provider=again_, cache_dir=cache)
    assert prov.calls == 1 and again_.calls == 0 and b["status"] == "run" and vb
    fa, fb = next(iter(a["floors"].values())), next(iter(b["floors"].values()))
    assert fa["corridors"] == fb["corridors"] and fb["source"] == "cache"


def test_the_anthropic_provider_answers_zoom_calls_and_counts_tokens():
    """Request construction and the tool loop with a stand-in client (no network)."""
    d, p, truth, S, rec = built()
    calls = []

    class Msg(SimpleNamespace):
        pass

    class Client:
        def __init__(self):
            self.messages = self

        def create(self, **kw):
            calls.append(kw)
            n = len(calls)
            if n <= 3:
                return Msg(stop_reason="tool_use", usage=SimpleNamespace(input_tokens=1000, output_tokens=50),
                           content=[SimpleNamespace(type="tool_use", id=f"t{n}", name="zoom", input={"x0": 0, "y0": 0, "x1": 10, "y1": 8})])
            rq = json.loads(kw["messages"][0]["content"][0]["text"].split("\n", 1)[1])
            return Msg(stop_reason="end_turn", usage=SimpleNamespace(input_tokens=2000, output_tokens=900),
                       content=[SimpleNamespace(type="text", text=json.dumps(fixture_reply(dict(rq, geometry=rq["geometry"]), truth)))])
    prov = PV.AnthropicProvider(model="test-model", client=Client())
    res = VI.read(S, d, Exchange(d, provider=prov), rec, dict(PROJECT), arch=p)
    fl = next(iter(res["floors"].values()))
    assert fl["status"] == "read"
    cost = next(iter(res["cost"].values()))
    assert cost["zoom_calls"] == 3 and cost["usage"][0]["input_tokens"] == 5000 and cost["usage"][0]["output_tokens"] == 1050
    tool_results = calls[1]["messages"][-1]["content"]
    assert tool_results[0]["type"] == "tool_result" and tool_results[0]["content"][0]["type"] == "image"
    assert "tools" in calls[0] and calls[0]["tools"][0]["name"] == "zoom"
    assert "hybrid-floor-reading/1" in calls[0]["system"]


def test_the_zoom_tool_refuses_calls_past_its_budget():
    d, p, truth, S, rec = built()
    from medgas_architect.understand import corridors as CO
    from medgas_architect.legend import library
    fl = next(x for x in S["floors"] if not x.auxiliary and x.id in S["spaces"])
    geom, cache, raster, handles = VI.floor_geometry(S, fl, rec, library.load(), CO.analyse(S, None), "0" * 16)
    t = VI.zoom_tool(cache, 2)
    assert t["run"]({"x0": 0, "y0": 0, "x1": 5, "y1": 5})[0] is not None
    assert t["run"]({"x0": 0, "y0": 0, "x1": 5, "y1": 5})[0] is not None
    png, text = t["run"]({"x0": 0, "y0": 0, "x1": 5, "y1": 5})
    assert png is None and "limit" in text and t["used"]() == 2


def test_a_confirmed_corridor_polygon_is_a_corridor_of_the_reading():
    """Item 2: the engineer's confirmed polygon is routed in like any confirmed corridor; without it nothing is."""
    d, p, truth, S, rec = built()
    T = truth["floors"][0]
    R, ans = None, {}
    for _ in range(8):
        R = PR.propose(S, rec, ans)
        more = PR.recommended(R["cards"], ans)
        if more == ans:
            break
        ans = more
    none = copy.deepcopy(ans)
    for a in none["corridors"]:
        a["corridor"] = False                                 # the region reading of the corridor is declined
    S1 = copy.deepcopy(S)
    R1 = PR.propose(S1, rec, none)
    assert not R1["ready"]
    poly = {T["title"]: [{"id": "D1", "polygon_m": [[0.1, 6.1], [23.9, 6.1], [23.9, 8.3], [0.1, 8.3]], "corridor": True, "by": "engineer"}]}
    S2 = copy.deepcopy(S)
    R2 = PR.propose(S2, rec, dict(none, corridor_polygons=poly))
    fid = next(iter(R2["analysis"]))
    conf = R2["analysis"][fid]["confirmed"]
    made = [r for r in conf if "declared corridor" in S2["spaces"][fid].regions[r].department_basis]
    assert made, conf
    sp = S2["spaces"][fid]
    cx, cy = T["corridor_centre"]
    assert sp.region_at(cx, cy).id == made[0]
    assert any(a["state"] == "corridor door" for a in R2["analysis"][fid]["access"].values())
