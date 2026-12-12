"""Engine 5.2 (owner, 2026-12-12 04:27): one question round of at most 25 questions; everything else is the engine's
default, ASSUMED; then ONE routing run that draws a pipe to every unit with gas (strict first, then the room, wall and
direct passes), and the run goes to the edit stage. No recovery cards."""
import json
import os
import sys
import tempfile

import ezdxf
import pytest
from openpyxl import load_workbook

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from synthetic_e5 import make_e5                                              # noqa: E402
from test_v50_corridor_routing import floor                                   # noqa: E402
from medgas_architect.pipeline import run                                     # noqa: E402
from medgas_architect.plan import budget as BG                                # noqa: E402

RUN = {"programme": {"approved": True, "source": "synthetic test"}, "one_round": True}


def drawing(floors=None):
    d = tempfile.mkdtemp()
    p = os.path.join(d, "h.dxf")
    truth = make_e5(p, floors)
    return truth, p, d


def go(p, d, name, answers=None, **kw):
    r = run(p, os.path.join(d, name), unit="m", project=dict(RUN, legend_answers=answers or {}, **kw), maps=False, legend=True)
    q = json.load(open(os.path.join(d, name, "questions.json")))
    return r, q


def test_the_budget_caps_the_page_and_the_rest_is_assumed():
    _, p, d = drawing()
    r, q = go(p, d, "a", question_budget=2)
    assert r.get("stopped"), "the first run asks its one page before anything is routed"
    assert len(q["cards"]) == 2 and q["one_round"]["asked"] == 2
    assert q["one_round"]["candidates"] > 2, q["one_round"]
    stage = json.load(open(os.path.join(d, "a", "legend-stage.json")))
    assert stage["one_round"]["will_assume"], "the questions not asked are listed with the default they will take"


def test_the_page_starts_with_the_blocks_after_the_pipes_already_drawn():        # 5.3 (owner, 2026-12-12 23:20)
    cards = {"a": {"id": "a", "kind": "room_block", "floor": "F1", "subjects": [{"key": "ward", "rooms": 3, "positions_drawn": 6}],
                   "suggestion": {"answers": {}}, "signature": {"evidence": {"k": 1}}},
             "b": {"id": "b", "kind": "corridors", "floor": "F1", "subjects": [{"key": "F1|R1"}], "suggestion": {"answers": {}},
                   "signature": {"evidence": {"k": 2}}},
             "c": {"id": "c", "kind": "drawn_pipes", "floor": "F1", "subjects": [{"key": "drawing"}], "suggestion": None,
                   "signature": {"evidence": {"k": 3}}}}
    R = {"units": [{"id": f"U{i}", "floor": "F1"} for i in range(9)], "proposed_units": []}
    asked, rest = BG.select(cards, R, budget=2)
    assert [c["id"] for c in asked] == ["c", "a"] and [c["id"] for c in rest] == ["b"]


def test_only_the_questions_that_change_the_result_most_are_asked_and_no_kind_takes_the_page():
    # 5.3 (owner, 2026-12-12 23:20 and 23:45): thirty uncertain sheet frames, block cards, a corridor, a riser and a valve
    # box card: only the block kinds and the riser are asked (BG.ASK_KINDS), the blocks first, each kind in turn, the card
    # that gates most units first; corridors, valve boxes and sheet frames take their default
    def card(i, kind, floor="F1", sug=True, **sub):
        return {"id": f"{kind}-{i:02d}", "kind": kind, "floor": floor, "subjects": [dict({"key": f"{kind}{i}"}, **sub)],
                "suggestion": {"answers": {}} if sug else None, "signature": {"evidence": {"k": f"{kind}{i}"}}}
    cs = [card(i, "sheet_frame", sug=False) for i in range(30)]
    cs += [card(i, "room_block", rooms=i + 1) for i in range(4)] + [card(i, "unknown_block", inserts=5 - i) for i in range(4)]
    cs += [card(0, "corridors"), card(0, "riser"), card(0, "valve_box", units=3)]
    R = {"units": [{"id": f"U{i}", "floor": "F1"} for i in range(9)], "proposed_units": []}
    asked, rest = BG.select({c["id"]: c for c in cs}, R, budget=5)
    assert [c["id"] for c in asked] == ["room_block-03", "room_block-02", "unknown_block-00", "unknown_block-01", "riser-00"]
    assert len(rest) == len(cs) - 5 and {"corridors", "valve_box", "sheet_frame"} <= {c["kind"] for c in rest}
    wide, rest = BG.select({c["id"]: c for c in cs}, R, budget=50)
    assert [c["kind"] for c in wide] == ["room_block"] * 4 + ["unknown_block"] * 4 + ["riser"]
    assert {c["kind"] for c in rest} == {"corridors", "valve_box", "sheet_frame"} and len(rest) == 32
    again, _ = BG.select({c["id"]: c for c in reversed(cs)}, R, budget=5)
    assert [c["id"] for c in again] == [c["id"] for c in asked], "the page does not depend on the order the cards were found in"
    assert BG.BUDGET == 10


def test_after_the_round_nothing_is_asked_again_and_every_unit_has_a_pipe():
    # a room with no corridor door (entered through its neighbour) and a floor with no shaft: strict routing cannot reach
    # the first, the riser of the second is guessed; both are drawn, ASSUMED
    _, p, d = drawing([floor({("bottom", 1): {"behind": True}}, shaft=False)])
    r, q = go(p, d, "b", answers={"_round_done": True})
    assert not r.get("stopped"), r.get("stopped")
    assert q["cards"] == [], "no card after the round (no recovery card either)"
    comp = r["legend"]["completeness"]
    lv = comp["route_levels"]
    assert lv["none"] == 0 and sum(lv.values()) == comp["units"], lv
    assert lv["strict"] < comp["units"], "the room behind its neighbour is not on a strict route"
    assert comp["status"] == "COMPLETE-WITH-ASSUMPTIONS", comp["headline"]
    stage = json.load(open(os.path.join(d, "b", "legend-stage.json")))
    assert any(v["provenance"] == "assumed" for v in stage["risers"].values()), stage["risers"]
    assert stage["one_round"]["assumptions"], "the defaults taken are listed"


def test_a_room_with_no_door_at_all_is_reached_across_one_wall_and_the_crossing_is_listed():
    _, p, d = drawing([floor({("bottom", 0): {"doors": 0}})])
    r, _ = go(p, d, "c", answers={"_round_done": True})
    N = r["network"]
    lv = r["legend"]["completeness"]["route_levels"]
    assert lv["none"] == 0 and lv["wall"] + lv["direct"] >= 1, lv
    cross = [c for fn in N.floors.values() for c in (fn.get("routes") or {}).get("crossings") or []]
    assert cross and all(c["floor"] and len(c["xy_m"]) == 2 for c in cross)
    items = r["legend"]["completeness"]["other_items"]
    assert sum(1 for i in items if i["code"] == "L-WALL-CROSSING") == len(cross)
    doc = ezdxf.readfile(str(r["dxf"]))
    layers = {e.dxf.layer for e in doc.modelspace()}
    assert "MG-ASSUMED-WALL" in layers or "MG-ASSUMED-DIRECT" in layers, sorted(x for x in layers if x.startswith("MG"))
    # the gas lines are still drawn (the calculation reads them), and every route edge carries its level
    assert all(e.get("route") in ("strict", "room", "wall", "direct") for fn in N.floors.values() for e in fn["edges"])


def test_the_workbook_says_complete_with_assumptions_and_marks_assumed_sections():
    _, p, d = drawing([floor({("bottom", 1): {"behind": True}})])
    r, _ = go(p, d, "e", answers={"_round_done": True})
    wb = load_workbook(str(r["xlsx"]))
    assert str(wb["Summary"].cell(2, 2).value).startswith("COMPLETE-WITH-ASSUMPTIONS")
    sec = wb["Sections"]
    head = [c.value for c in sec[1]]
    assert "Route" in head
    col = head.index("Route") + 1
    vals = [sec.cell(i, col).value for i in range(2, sec.max_row + 1)]
    assert any(v and v.startswith("assumed route") for v in vals) and any(v == "strict" for v in vals)
    assert "Assumptions" in wb.sheetnames


def test_zero_questions_draws_at_once_and_is_deterministic():
    _, p, d = drawing()
    r1, q1 = go(p, d, "f", question_budget=0)
    assert not r1.get("stopped") and q1["cards"] == [] and q1["one_round"]["asked"] == 0
    r2, _ = go(p, d, "g", question_budget=0)
    a = json.load(open(os.path.join(d, "f", "network.json")))
    b = json.load(open(os.path.join(d, "g", "network.json")))
    assert a == b


def test_a_floor_whose_rooms_are_all_reached_strictly_stays_complete_without_route_assumptions():
    _, p, d = drawing()
    r, _ = go(p, d, "h", question_budget=0)
    lv = r["legend"]["completeness"]["route_levels"]
    assert lv["strict"] == r["legend"]["completeness"]["units"] and lv["none"] == 0, lv


def test_the_52_bundle_ships_the_budget_and_the_version(tmp_path):
    import zipfile
    engine = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    sys.path.insert(0, os.path.join(engine, "tools"))
    from build_bundle import build_bundle
    v = open(os.path.join(engine, "VERSION")).read().strip()
    assert v in ("5.2", "5.3", "5.4")                     # 5.3 keeps the one round of 5.2 (page order and speed only)
    build_bundle(engine, tmp_path / "b.zip")
    names = zipfile.ZipFile(tmp_path / "b.zip").namelist()
    assert f"medgas-architect-v{v}/medgas_architect/plan/budget.py" in names
    from medgas_architect.pipeline import VERSION
    assert VERSION == f"MedGas-Architect {v}"


def test_a_card_without_a_suggestion_takes_its_first_option_and_a_riser_answered_none_is_guessed():
    riser = {"kind": "riser", "subjects": [{"key": "FIRST"}], "answers": [{"value": "c0", "xy_m": [1, 2]}, {"value": "c1", "xy_m": [3, 4]},
                                                                          {"value": "none"}], "default": {}}
    assert BG.guess(riser)[0] == {"FIRST": "c0"}
    _, p, d = drawing()
    r, _ = go(p, d, "n", answers={"_round_done": True, "risers": {"FIRST FLOOR PLAN": "none"}})
    stage = json.load(open(os.path.join(d, "n", "legend-stage.json")))
    assert [v["provenance"] for v in stage["risers"].values()] == ["assumed"], stage["risers"]
    assert r["legend"]["completeness"]["route_levels"]["none"] == 0


def test_when_every_search_fails_the_direct_lines_still_form_one_connected_network(monkeypatch):
    # found on a real drawing: a later branch joined a cell of an earlier direct L whose centre was off the drawn line,
    # so 9 units had a pipe that was not connected to the riser. Here every A* search fails: everything is direct.
    from medgas_architect.plan import grid as G
    monkeypatch.setattr(G.RoutingGrid, "path", lambda self, a, t, ok, max_expand=None, own=None: (None, "forced"))
    _, p, d = drawing()
    r, _ = go(p, d, "x", question_budget=0, stage_cache=False)
    comp = r["legend"]["completeness"]
    assert comp["route_levels"]["direct"] == comp["units"] > 0, comp["route_levels"]
    assert comp["complete"] == comp["units"], [i["reason"] for i in comp["items"] if i.get("code") == "C-UNIT"][:3]


def test_a_drawn_unit_on_a_wall_line_belongs_to_the_room_beside_it_in_one_round_runs():
    from test_v50_proposals import read, BHU3
    from medgas_architect.legend import library
    from medgas_architect.plan import proposals as PR

    def edit(doc):
        from ezdxf.addons import Importer
        src = ezdxf.readfile(str(library.dxf_path()))
        imp = Importer(src, doc); imp.import_block(BHU3, rename=False); imp.finalize()
        doc.modelspace().add_blockref(BHU3, (2.0, 0.0), dxfattribs={"xscale": 0.001, "yscale": 0.001})   # on the outer wall line
    _, S, rec, _ = read(edit=edit)
    strict = PR.propose(S, rec, {})
    assert any(i["code"] == "L-UNIT-NO-ROOM" for i in strict["items"])
    R, _, _, _ = BG.settle(lambda a: PR.propose(S, rec, a), {})
    assert not any(i["code"] == "L-UNIT-NO-ROOM" for i in R["items"])
    assert any(i["code"] == "L-ASSUMED-UNIT-ROOM" for i in R["items"])
    assert any(u.get("drawn") and u["room_label"] == "WARD 1" for u in R["units"])


# ---- engine 5.4 (owner, 2026-12-13): an unclear block is suggested from its own name; room words
def test_an_unclear_block_is_suggested_from_its_name_never_from_its_shape():
    from medgas_architect.legend import library
    from medgas_architect.plan.proposals import unit_suggestion as S
    lib = library.load()
    blk = lambda name, rooms, clues=("name",): (S(name, rooms, lib, clues) or {}).get("block")
    # a bed head unit is a medical term on its own; the room most inserts with a read room stand in chooses the block
    assert blk("BHU", [None] * 100 + ["ward"] * 20 + ["ot_recovery"] * 10) == "Patient BHU 3 GASES"
    assert blk("BHU", ["ot_recovery"] * 3) == "Recovery BHU 6 GASES"
    assert blk("B.H.U", [None]) == "Patient BHU 3 GASES"                 # no room read: the unit for daily patient use
    assert "daily patient use" in S("BHU", [None], lib, ("name",))["basis"]
    assert blk("BHU", ["critical"] * 3) is None                          # a read room kind with no bed head unit of its own
    # gases and counts written in the name
    assert blk("BHU 3 GASES O2 MA4 VAC", [None]) == "Patient BHU 3 GASES"
    assert blk("LDRP BHU 4 GASES", [None]) == "LDR BHU 4 GASES"
    assert blk("ICU SERVICE BRIDGE 3 GASES O2 MA4 VAC", [None]) == "Bridge 12 GASES O2. MA4. VAC"
    assert blk("CEILING COLUMN 3 GASES O2 MA4 VAC", [None]) == "3-6 GASES COlomn O2. MA4. VAC"
    assert blk("WALL OUTLET 5 GASES.", [None]) == "Wall trunk 5 Gaeses O2. N2O. MA4. VAC. AGSS"
    assert blk("WALLOUTLET 6 GASES CO2", [None]) == "Wall trunk 6 gases O2. N2O. MA4. VAC. CO2. AGSS"
    for name in ("BHU 2 GASES", "BHU CO2", "BHU 13 GASES", "WALL OUTLET 3 GASES MA7"):        # the name contradicts every candidate
        assert blk(name, [None]) is None, name
    # words that also name structure, lights and furniture need other evidence of medical gas (independent review, 5.4)
    for name, rooms in (("COLUMN 40x40", [None]), ("RC COLUMN C1", [None]), ("PENDANT LIGHT", ["theatre"]), ("SPRINKLER PENDANT", [None]),
                        ("CABLE BRIDGE", ["critical"]), ("BEDHEADBOARD", ["ward"]), ("BED HEAD LAMP", [None]), ("PENDANT", [None])):
        assert blk(name, rooms) is None, name
    assert blk("pendant-2", ["theatre"], ("name", "layer")) == "Pendant"
    assert blk("BRIDGE", ["ward"] * 9 + ["critical"], ("name", "layer")) is None      # a minority room never decides
    # a name that says nothing: no suggestion
    for name in ("ZZ MODULE 2 GAS", "chair", "BHUTAN", "AVSU ZONE VALVE BOX", "2 GASES"):
        assert S(name, [None], lib, ("name", "layer")) is None, name
    assert S("BHU", [None] * 5, lib) == S("BHU", [None] * 5, lib)          # deterministic


def test_room_words_of_54():
    from medgas_architect.legend.library import kind_of_text as K
    assert K("Surgery") == K("surgery 2") == K("Surgical Room") == "theatre"
    assert K("Minor Surgery") == K("Minor Surgical Room") == "special_procedures"
    for t in ("Lasik eye surgery", "Day Surgery Unit", "Surgery waiting", "Surgical Room Store", "قسم الجراحة"):
        assert K(t) is None, t
    assert K("Single Bed") == K("Double bed room 2") == K("Isolated Room") == "ward"
    assert K("Doctor on call single bed") is None and K("Isolated Room Lobby") is None
    assert K("Mamograph") == K("Mammography") == "imaging"
    assert K("Patient") is None and K("Out Patient") is None            # too general to name a ward room
