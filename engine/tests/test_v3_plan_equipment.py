"""v3.0: plan from the marked equipment (review focus 4: no riser mark, no riser)."""
from types import SimpleNamespace as NS
import numpy as np
from medgas_architect.equipment.read import Equipment, Terminal, Avsu
from medgas_architect.plan.from_equipment import plan_from_equipment


def _space():
    lab = np.ones((100, 100), int)
    return NS(origin=(0.0, 0.0), cell=0.1, labels=lab, regions={"R1": NS(labels=[("t", "WARD")], kind="room")},
              barrier=np.zeros((100, 100), bool), structure=np.zeros((100, 100), bool), inside=np.ones((100, 100), bool))


def _state():
    fl = lambda i, n: NS(id=i, name=n, bbox=(0, 0, 10, 10), auxiliary=False, level_index=int(i[1:]))
    return {"f": 1.0, "floors": [fl("F1", "GROUND"), fl("F2", "FIRST")], "spaces": {"F1": _space(), "F2": _space()}}


def _eq(risers):
    eq = Equipment()
    eq.terminals = [Terminal("T1", "BHU 3 GASES", "O2", (5.0, 5.0), (4.2, 4.9, 5.8, 5.1), None, "F2", ["O2", "MA4", "VAC"], "count:3", zone="Z1")]
    eq.avsus = [Avsu("A1", "AVSU 3 GASES", (1.0, 1.0), (0.8, 0.9, 1.2, 1.1), "F2", ["O2", "MA4", "VAC"], "count:3", zone="Z1")]
    eq.zones = {"Z1": {"avsu": "A1", "terminals": ["T1"], "floor": "F2"}}
    eq.risers = risers
    eq.sources = [{"floor": "F1", "xy": (2.0, 2.0), "names": ["O2 MANIFOLD"], "items": 1, "rank_on_floor": 0}]
    return eq


def test_floor_without_a_riser_mark_gets_no_riser_and_an_open_question():          # review focus 4
    P, dems = plan_from_equipment(_state(), _eq({"F1": {"xy": (3.0, 3.0), "basis": "marked"}}), {})
    assert "F2" not in P["risers"] and any(u["id"] == "P-RISER-F2" for u in P["unresolved"])
    assert [d.id for d in dems] == ["T1"] and dems[0].zone == "Z1" and dems[0].status == "confirmed_required"


def test_marked_risers_and_plant_give_the_plan_without_any_guess():
    P, dems = plan_from_equipment(_state(), _eq({"F1": {"xy": (3.0, 3.0), "basis": "marked"}, "F2": {"xy": (3.0, 3.0), "basis": "marked"}}), {})
    assert set(P["risers"]) == {"F1", "F2"} and P["source"]["basis"].startswith("marked plant")
    assert [z["id"] for z in P["zones"]] == ["Z1"] and P["zones"][0]["gases"] == ["O2", "MA4", "VAC"]
    assert not [u for u in P["unresolved"] if u["id"].startswith("P-")]
