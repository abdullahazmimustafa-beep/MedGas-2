"""Engine 5.2, integration test 10 in the application (2026-12-12): every unit with gas gets a pipe even when every legal
pass fails (the direct guess is drawn and the broken rule is an item to fix); every rule violation the validator and the
independent check find is an item with its place and counted; the fallback never routes through a region that reaches
the edge of the floor (outside the building); the round record of the question page survives into the draw; the check
announces the number of questions the page will hold."""
import json
import os
import sys
import tempfile

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from synthetic_e5 import make_e5                                              # noqa: E402
from test_v50_corridor_routing import floor                                   # noqa: E402
from medgas_architect.pipeline import run                                     # noqa: E402
from medgas_architect import legend_mode as LM                                # noqa: E402
from medgas_architect.plan import budget as BG, proposals as PR               # noqa: E402

RUN = {"programme": {"approved": True, "source": "synthetic test"}, "one_round": True}


def drawing(floors=None):
    d = tempfile.mkdtemp()
    p = os.path.join(d, "h.dxf")
    make_e5(p, floors)
    return p, d


def go(p, d, name, answers=None, **kw):
    r = run(p, os.path.join(d, name), unit="m", project=dict(RUN, legend_answers=answers or {}, stage_cache=False, **kw), maps=False, legend=True)
    q = json.load(open(os.path.join(d, name, "questions.json")))
    return r, q


def test_a_unit_whose_only_side_crosses_a_closed_space_still_gets_a_direct_pipe_and_an_item_to_fix(monkeypatch):
    # Al-Warith, U-F7-R304-D2: "the only free connection side lies across a space the engineer's rules close" left the
    # unit without a pipe. Here every drop to a unit is made to cross such a space.
    from medgas_architect.generate import router as RT
    monkeypatch.setattr(RT, "_crosses", lambda grid, pts: True)
    p, d = drawing()
    r, _ = go(p, d, "a", question_budget=0)
    comp = r["legend"]["completeness"]
    assert comp["route_levels"]["none"] == 0 and comp["route_levels"]["direct"] == comp["units"] > 0, comp["route_levels"]
    broken = [i for i in comp["other_items"] if i["code"] == "L-RULE-BROKEN"]
    closed = [i for i in broken if "engineer's rules close" in i["message"]]
    assert len(closed) == comp["units"] and all(i["level"] == "fix" and i.get("where_m") for i in broken)
    assert comp["status"] == "INCOMPLETE" and "rule violation" in comp["headline"], comp["headline"]
    assert sum(len(fn["failures"]) for fn in r["network"].floors.values()) == 0


def test_validator_violations_are_items_with_place_and_counts():
    floors = [{"id": "F1", "name": "FIRST", "bbox": [0, 0, 100, 100]}]
    V = {"summary": {"connection_rate": "7/9"}, "violations": [
        {"gas": "O2", "from_m": [1.0, 1.0], "to_m": [2.0, 1.0], "violation": "passes through a prohibited space"},
        {"gas": "VAC", "from_m": [1.1, 1.1], "to_m": [2.1, 1.1], "violation": "passes through a prohibited space"},
        {"gas": "O2", "from_m": [50.0, 50.0], "to_m": [51.0, 50.0], "violation": "crosses structure (column/concrete)"}]}
    IV = {"items": {"G1_exterior": [{"status": "FAIL", "gas": "O2", "floor": "F1", "seg": [[10, 10], [10, 50]], "len_m": 40.0, "why": "outside"},
                                    {"status": "PASS", "gas": "O2", "floor": "F1", "seg": [[0, 0], [1, 1]]}],
                    "G5_prohibited_room": [], "G6_structure": []}}
    out = LM.violation_items(V, IV, floors, 1.0)
    assert out["valid_routes"] == "7 of 9"
    assert out["by_kind"] == {"prohibited space": 1, "structure": 1, "outside the building": 1}
    codes = sorted(i["code"] for i in out["items"])
    assert codes == ["V-OUTSIDE", "V-PROHIBITED", "V-STRUCTURE"]
    assert all(i["level"] == "fix" and i["floor"] == "FIRST" and len(i["where_m"]) == 2 for i in out["items"])


def test_the_workbook_and_the_result_show_valid_routes_beside_the_completeness():
    from openpyxl import load_workbook
    p, d = drawing()
    r, _ = go(p, d, "v", question_budget=0)
    assert r["legend"]["violations"]["valid_routes"].endswith(f"of {r['legend']['completeness']['units']}")
    ws = load_workbook(str(r["xlsx"]))["Summary"]
    rows = {ws.cell(i, 1).value: ws.cell(i, 2).value for i in range(1, 12)}
    assert "Valid routes" in rows and " of " in str(rows["Valid routes"])


def test_the_fallback_never_routes_through_a_region_that_reaches_the_edge_of_the_floor():
    # Rezgary: the space around the building was read as one "clinical" region (it holds the sheet title); a wall-pass
    # route ran 40 m outside the building in it. A region that reaches the edge of the floor raster is not inside.
    from medgas_architect.generate.router import border_regions
    import numpy as np
    from types import SimpleNamespace
    lab = np.zeros((10, 10), int)
    lab[:, :] = 1                         # the surroundings, touching the edge
    lab[2:8, 2:8] = 2                     # a room
    lab[3:5, 3:5] = 3                     # a room inside it
    sp = SimpleNamespace(labels=lab)
    assert border_regions(sp) == {1}


def test_the_round_record_of_the_page_survives_into_the_draw():
    p, d = drawing()
    r1, q1 = go(p, d, "r1", question_budget=3)
    asked = [c["id"] for c in q1["cards"]]
    ans = PR.recommended(q1["cards"][:1], {})            # the engineer answers the first card only
    ans.update({"_round_done": True, "_round_cards": asked})
    r2, q2 = go(p, d, "r2", answers=ans, question_budget=3)
    st = json.load(open(os.path.join(d, "r2", "legend-stage.json")))["one_round"]
    assert (st["asked"], st["answered"], st["skipped"]) == (3, 1, 2), st
    assert st["not_asked"] == st["assumed"] - st["skipped"] >= 0
    on_page = [a for a in st["assumptions"] if a.get("on_page")]
    assert len(on_page) >= 2 and all(a["card"] in asked for a in on_page)


def test_the_check_announces_the_page_count():
    p, d = drawing()
    rep = LM.check(p, os.path.join(d, "chk"), unit="m", project=dict(RUN, question_budget=3))
    r, q = go(p, d, "c1", question_budget=3)
    assert rep["questions"]["page"] == len(q["cards"]) == 3
    assert rep["questions"]["candidates"] == q["one_round"]["candidates"]


def test_assumption_and_violation_items_carry_their_arabic_text_and_the_workbook_shows_it():
    from openpyxl import load_workbook
    p, d = drawing([floor({("bottom", 0): {"doors": 0}, ("bottom", 1): {"behind": True}}, shaft=False)])
    r, _ = go(p, d, "ar", answers={"_round_done": True})
    items = r["legend"]["completeness"]["other_items"]
    for code in ("L-ASSUMED", "L-WALL-CROSSING", "L-ASSUMED-ROUTE"):
        mine = [i for i in items if i["code"] == code]
        assert mine and all(i.get("message_ar") and any("؀" <= ch <= "ۿ" for ch in i["message_ar"]) for i in mine), code
    wb = load_workbook(str(r["xlsx"]))
    li = wb["Legend items"]
    assert li.cell(1, 7).value == "ما يجب مراجعته"
    assert any(li.cell(k, 7).value for k in range(2, li.max_row + 1))
    asm = wb["Assumptions"]
    assert asm.cell(1, 8).value == "بالعربية" and asm.cell(2, 8).value
