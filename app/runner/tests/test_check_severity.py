"""engine 4.0 check severity: terminal-unit blocks on a non-gas layer inside an AVSU group get no gas, so the check
says how many and where, as something to fix. Such blocks outside every group stay a question (an architect's own
blocks can match the same words)."""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import check as C


def item(rep, code):
    return [i for i in rep["items"] if i["code"] == code]


def _eq(issues, ignored):
    return {"terminals": 1, "avsus": 1, "zones": 1, "routable_zones": 1, "risers": {"F1": {}}, "sources": [{"floor": "F1"}],
            "ignored": ignored, "issues": issues}


OFF = [{"kind": "terminal_off_gas_layer", "id": f"H{k}", "name": "BHU 3 GASES", "xy": [float(k), 2.0], "floor": "F1", "zone": "Z1",
        "detail": "terminal block on layer A-FURN (not a gas layer) inside AVSU group Z1: it gets no gas"} for k in (2, 3)]


def test_terminal_blocks_off_the_gas_layers_inside_a_group_must_be_fixed_with_their_places():
    rep = C.build_report(_eq(OFF, {"terminal symbol on a non-gas layer": 3}), {"unresolved": []}, [])
    (it,) = item(rep, "terminal_off_gas_layer")
    assert it["level"] == "fix" and it["n"] == 2
    assert [(w["floor"], w["xy"], w["id"]) for w in it["where"]] == [("F1", [2.0, 2.0], "H2"), ("F1", [3.0, 2.0], "H3")]
    assert all("Z1" in w["detail"] for w in it["where"])
    assert rep["ready"] is False


def test_the_remaining_blocks_off_the_gas_layers_stay_a_question_and_are_not_counted_twice():
    rep = C.build_report(_eq(OFF, {"terminal symbol on a non-gas layer": 3}), {"unresolved": []}, [])
    (it,) = item(rep, "not_on_gas_layer")
    assert it["level"] == "confirm" and it["n"] == 1


def test_when_every_such_block_is_inside_a_group_there_is_no_question_left():
    rep = C.build_report(_eq(OFF, {"terminal symbol on a non-gas layer": 2}), {"unresolved": []}, [])
    assert item(rep, "not_on_gas_layer") == []


def test_the_plan_item_repeating_the_issue_is_not_listed_again():
    plan = {"unresolved": [{"id": "E-TERMINAL_OFF_GAS_LAYER-H2", "decision": "terminal_off_gas_layer", "proposal": "x"}]}
    rep = C.build_report(_eq(OFF, {}), plan, [])
    assert sum(i["n"] for i in rep["items"]) == 2
