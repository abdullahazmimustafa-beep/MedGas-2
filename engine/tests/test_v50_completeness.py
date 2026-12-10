"""Engine 5.0, item 4: after routing every block is checked service by service; COMPLETE or INCOMPLETE comes first."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from medgas_architect.generate.router import Network          # noqa: E402
from medgas_architect.validate import completeness as CP       # noqa: E402


def unit(i, xy, gases, region="R2", label="WARD 1", services=True):
    return {"id": i, "floor": "F1", "floor_name": "FIRST FLOOR PLAN", "region": region, "room_label": label, "block": "Patient BHU 3 GASES",
            "xy": xy, "gases": gases, "services": {g: 1 for g in gases} if services else None, "assumed": False, "basis": "bed head"}


def net(failures=()):
    e = [{"pts": [(0, 0), (10, 0)], "level": "backbone", "zone": "V1", "region": None, "demand": None, "gases": ["O2", "VAC"]},
         {"pts": [(10, 0), (10, 5)], "level": "terminal", "zone": "V1", "region": "R2", "demand": "U1", "gases": ["O2", "VAC"]}]
    return Network(floors={"F1": {"edges": e, "failures": list(failures)}}, risers={"F1": {"xy": (0, 0)}}, f=1.0)


def test_a_unit_with_every_service_connected_is_complete():
    r = CP.check([unit("U1", (10, 5), ["O2", "VAC"])], net(), 1.0)
    assert r["status"] == "COMPLETE" and r["units"] == r["complete"] == 1 and r["items"] == []
    assert r["headline"].startswith("COMPLETE")


def test_a_missing_service_is_an_item_with_place_and_reason():
    fails = [{"floor": "F1", "zone": "V1", "demand": "U2", "what": "branch", "reason": "no passable route (blocked by structure, envelope or prohibited spaces)"}]
    units = [unit("U1", (10, 5), ["O2", "MA4", "VAC"]), unit("U2", (20, 5), ["O2"], region="R3", label="WARD 2"),
             unit("U3", (30, 5), [], region="R4", label="OT 1", services=False)]
    access = {"F1": {"R3": {"state": "no corridor door", "opens_to": ["R2"]}, "R2": {"state": "corridor door", "opens_to": []}}}
    r = CP.check(units, net(fails), 1.0, access=access, room_names={"F1": {"R2": "WARD 1"}})
    assert r["status"] == "INCOMPLETE" and r["headline"].startswith("INCOMPLETE: 3 of 3")
    by = {i["unit"]: i for i in r["items"]}
    assert by["U1"]["missing"] == ["MA4"] and by["U1"]["connected"] == ["O2", "VAC"] and by["U1"]["where_m"] == [10.0, 5.0]
    assert by["U2"]["missing"] == ["O2"] and "no door onto a confirmed corridor" in by["U2"]["reason"] and "WARD 1" in by["U2"]["reason"]
    assert by["U3"]["missing"] is None and "states no services" in by["U3"]["reason"]          # unknown, not zero
    assert [row["state"] for row in r["rows"]] == ["INCOMPLETE", "INCOMPLETE", "INCOMPLETE"]


def test_other_open_items_make_the_run_incomplete_too():
    r = CP.check([unit("U1", (10, 5), ["O2", "VAC"])], net(), 1.0, open_items=[{"code": "L-NO-PLACE", "level": "fix", "message": "x"}], open_cards=2)
    assert r["status"] == "INCOMPLETE" and "2 question" in r["headline"]
