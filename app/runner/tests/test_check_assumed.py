"""engine 4.1 / task Z: slips a general rule settled (a unit just outside one zone; a unit on a non-gas layer whose
block declares its gases) are ONE confirm-level item per rule in the check, never a fix, and the units count as read."""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import check as C


def item(rep, code):
    return [i for i in rep["items"] if i["code"] == code]


A = ([{"id": f"N{k}", "name": "BHU O2 MA4 VAC", "floor": "F1", "xy": [float(k), 0.0], "zone": "Z1", "rule": "nearest_zone",
       "detail": "0.60 m outside group Z1"} for k in range(3)]
     + [{"id": "N9", "name": "BHU O2 MA4 VAC", "floor": "F2", "xy": [9.0, 0.0], "zone": "Z7", "rule": "nearest_zone", "detail": "0.40 m outside group Z7"}]
     + [{"id": f"L{k}", "name": "BHU O2 MA4 VAC", "floor": "F1", "xy": [float(k), 5.0], "zone": "Z2", "rule": "non_gas_layer",
         "detail": "block on layer A-EQUIPMENT"} for k in range(2)])
EQ = {"terminals": 12, "avsus": 2, "zones": 2, "routable_zones": 2, "risers": {"F1": {}}, "sources": [{"floor": "F1"}],
      "ignored": {}, "issues": [], "assumed": A}
REG = [{"id": str(k), "gases": ["O2"], "gases_basis": "name", "representations": [{"family": "BHU O2"}]} for k in range(12)]


def test_assumed_units_are_one_confirm_item_per_rule_with_every_place_and_floor_counts():
    rep = C.build_report(EQ, {"unresolved": [], "assumed_terminals": A}, REG)
    (z,) = item(rep, "zone_assumed")
    (l,) = item(rep, "layer_assumed")
    assert z["level"] == l["level"] == "confirm"
    assert z["n"] == 4 and z["floors"] == {"F1": 3, "F2": 1}
    assert l["n"] == 2 and l["floors"] == {"F1": 2}
    assert [w["id"] for w in z["where"]] == ["N0", "N1", "N2", "N9"] and all(w["detail"] and w["xy"] for w in z["where"])
    assert rep["ready"] is True
    assert rep["counts"]["units"] == rep["counts"]["units_in_groups"] == 12


def test_the_equipment_list_is_used_when_the_plan_has_none():
    rep = C.build_report(EQ, {"unresolved": []}, REG)
    assert item(rep, "zone_assumed")[0]["n"] == 4


def test_a_clean_drawing_has_no_assumed_item():
    rep = C.build_report(dict(EQ, assumed=[]), {"unresolved": [], "assumed_terminals": []}, REG)
    assert not item(rep, "zone_assumed") and not item(rep, "layer_assumed")


def test_every_place_is_listed_even_past_the_usual_cap():
    many = [dict(A[0], id=f"X{k}") for k in range(100)]
    rep = C.build_report(dict(EQ, assumed=many), {"unresolved": [], "assumed_terminals": many}, REG)
    assert item(rep, "zone_assumed")[0]["n"] == 100 and len(item(rep, "zone_assumed")[0]["where"]) == 100
