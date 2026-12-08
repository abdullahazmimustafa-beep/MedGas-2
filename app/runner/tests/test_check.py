"""Drawing pre-check (app 0.3.1): what the engineer must fix before a run, from the engine's own reading stage."""
import os
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import check as C


def item(rep, code):
    return [i for i in rep["items"] if i["code"] == code]


EQ = {"terminals": 10, "avsus": 2, "zones": 2, "routable_zones": 2, "risers": {"F1": {"gases": ["O2", "VAC"]}}, "sources": [{"floor": "F1"}],
      "ignored": {"terminal symbol on a non-gas layer": 3},
      "issues": [{"kind": "no_zone", "id": "A1", "name": "BHU", "xy": [1.0, 2.0], "floor": "F1", "detail": "x"},
                 {"kind": "no_zone", "id": "A2", "name": "BHU", "xy": [3.0, 4.0], "floor": "F2", "detail": "x"},
                 {"kind": "extra_riser_circles", "id": "F1", "xy": [5.0, 6.0], "floor": "F1", "detail": "7 riser circles outside the main row"},
                 {"kind": "brand_new_kind", "id": "Q", "xy": [0, 0], "floor": "F1", "detail": "something the app has no text for"}]}
PLAN = {"unresolved": [{"id": "P-RISER-F2", "decision": "riser on this floor", "proposal": "no riser mark: this floor is not routed"},
                       {"id": "P-ZONEDEPT-Z05", "decision": "group mixes departments", "proposal": "departments {...}"},
                       {"id": "E-NO_ZONE-A1", "decision": "no_zone", "proposal": "x"}]}
REG = [{"id": "1", "floor": "F1", "xy": [0, 0], "gases": ["O2", "MA4", "VAC"], "gases_basis": "name", "representations": [{"family": "BHU O2 MA4 VAC"}]},
       {"id": "2", "floor": "F1", "xy": [1, 0], "gases": ["O2", "N2O", "MA4", "VAC", "AGSS"], "gases_basis": "count:6", "representations": [{"family": "bhu 6 gases"}]},
       {"id": "3", "floor": "F2", "xy": [2, 0], "gases": ["O2", "N2O", "MA4", "VAC", "AGSS"], "gases_basis": "count:6", "representations": [{"family": "bhu 6 gases"}]}]


def test_units_outside_every_group_are_one_item_with_every_location():
    rep = C.build_report(EQ, PLAN, REG)
    (it,) = item(rep, "no_zone")
    assert it["level"] == "fix" and it["n"] == 2
    assert [(w["floor"], w["xy"]) for w in it["where"]] == [("F1", [1.0, 2.0]), ("F2", [3.0, 4.0])]


def test_an_issue_is_not_listed_twice_when_the_plan_repeats_it():
    rep = C.build_report(EQ, PLAN, REG)
    assert sum(i["n"] for i in item(rep, "no_zone")) == 2


def test_floor_without_riser_must_be_fixed():
    rep = C.build_report(EQ, PLAN, REG)
    (it,) = item(rep, "no_riser")
    assert it["level"] == "fix" and it["where"][0]["floor"] == "F2"


def test_gases_not_written_in_the_block_name_are_shown_for_confirmation_per_block():
    rep = C.build_report(EQ, PLAN, REG)
    (it,) = item(rep, "assumed_gases")
    assert it["level"] == "confirm" and it["n"] == 2
    assert it["blocks"] == [{"name": "bhu 6 gases", "units": 2, "gases": ["O2", "N2O", "MA4", "VAC", "AGSS"], "basis": "count:6"}]


def test_symbols_on_a_non_gas_layer_are_reported_not_dropped_silently():
    rep = C.build_report(EQ, PLAN, REG)
    (it,) = item(rep, "not_on_gas_layer")
    # an architect's own blocks (structural COLUMN, furniture MODULE) match the same words: a question, not an error
    assert it["n"] == 3 and it["level"] == "confirm"


def test_a_kind_the_app_does_not_know_keeps_the_engine_text():
    rep = C.build_report(EQ, PLAN, REG)
    (it,) = item(rep, "other")
    assert it["where"][0]["detail"] == "something the app has no text for"


def test_ready_only_when_nothing_must_be_fixed():
    assert C.build_report(EQ, PLAN, REG)["ready"] is False
    clean = dict(EQ, issues=[], ignored={})
    rep = C.build_report(clean, {"unresolved": []}, REG[:1])
    assert rep["ready"] is True and rep["items"] == []


def test_counts_say_what_was_read():
    c = C.build_report(EQ, PLAN, REG)["counts"]
    assert c == {"units": 10, "units_in_groups": 3, "avsus": 2, "groups": 2, "groups_usable": 2, "floors_with_riser": 1, "source_found": True}


def test_fix_items_come_before_confirm_items():
    levels = [i["level"] for i in C.build_report(EQ, PLAN, REG)["items"]]
    assert levels == sorted(levels, key=["fix", "confirm"].index)


ENGINE = os.environ.get("MEDGAS_ENGINE_DIR")
DRAWING = os.environ.get("MEDGAS_CHECK_DRAWING")


@pytest.mark.skipif(not (ENGINE and DRAWING), reason="set MEDGAS_ENGINE_DIR and MEDGAS_CHECK_DRAWING for the real-drawing test")
def test_real_drawing_is_checked_without_routing(tmp_path):
    sys.path.insert(0, ENGINE)
    res = C.run_check({"drawing": DRAWING, "unit": os.environ.get("MEDGAS_CHECK_UNIT", "m"), "beds": None}, tmp_path)
    assert res["status"] == "checked"
    assert res["check"]["counts"]["units"] > 0
    assert not (tmp_path / "network.json").exists()          # nothing was routed
    assert not list(tmp_path.glob("*.dxf"))


def test_a_drawing_with_nothing_to_route_is_a_stop_with_the_reason(tmp_path, monkeypatch):
    import types
    fake = types.ModuleType("medgas_architect.pipeline")
    fake.run = lambda *a, **k: {"stopped": {"stage": "plan", "reason": "No AVSU group can be routed"}}
    monkeypatch.setitem(sys.modules, "medgas_architect", types.ModuleType("medgas_architect"))
    monkeypatch.setitem(sys.modules, "medgas_architect.pipeline", fake)
    res = C.run_check({"drawing": "x.dxf", "unit": "m"}, tmp_path)
    assert res["status"] == "checked" and res["check"]["ready"] is False
    assert res["check"]["stopped"] == "No AVSU group can be routed"


# ---- engine 3.3: gases read from the labels inside a block
def test_gases_read_from_block_labels_are_not_called_assumed():
    reg = [{"id": "1", "gases": ["O2", "MA4", "VAC"], "gases_basis": "block labels", "representations": [{"family": "bhu 6 gases"}]},
           {"id": "2", "gases": ["O2", "VAC"], "gases_basis": "name (CONFLICT: labels inside the block give O2,MA4,VAC)", "representations": [{"family": "BHU O2 VAC"}]}]
    rep = C.build_report(dict(EQ, issues=[], ignored={}), {"unresolved": []}, reg)
    assert item(rep, "assumed_gases") == []


def test_name_against_labels_and_box_gas_gap_are_shown_for_confirmation():
    eq = dict(EQ, ignored={}, issues=[{"kind": "gas_name_vs_labels", "id": "A", "name": "BHU O2 VAC", "xy": [1, 2], "floor": "F1", "detail": "the block name gives O2, VAC; the labels give O2, MA4, VAC"}])
    plan = {"unresolved": [{"id": "P-AVSUGAS-Z05", "decision": "group gas not listed by its valve box", "proposal": "the units of the group need AGSS, but valve box 'AVSU 5' lists only O2, N2O"}]}
    rep = C.build_report(eq, plan, [])
    (a,) = item(rep, "gas_name_vs_labels"); (b,) = item(rep, "box_gas_gap")
    assert a["level"] == b["level"] == "confirm" and a["where"][0]["detail"].startswith("the block name") and b["where"][0]["name"] == "Z05"
    assert "AGSS" in b["where"][0]["detail"]


# ---- app 0.3.5: every located item keeps the CAD handle the engine gave, so it can be shown on the drawing
def test_located_items_keep_the_handle_of_the_element():
    rep = C.build_report(EQ, PLAN, REG)
    (it,) = item(rep, "no_zone")
    assert [w["id"] for w in it["where"]] == ["A1", "A2"]


def test_the_check_leaves_a_geometry_index_of_the_drawing_it_read(tmp_path, monkeypatch):
    import types
    calls = []
    fake = types.ModuleType("medgas_architect.pipeline")
    def run(*a, **k):
        (tmp_path / "state.pkl").write_bytes(b"x")
        return {"plan": {}}
    fake.run = run
    monkeypatch.setitem(sys.modules, "medgas_architect", types.ModuleType("medgas_architect"))
    monkeypatch.setitem(sys.modules, "medgas_architect.pipeline", fake)
    import geomindex
    monkeypatch.setattr(geomindex, "ensure_index", lambda out, dwg, root: calls.append((Path(out).exists() and (Path(out) / "state.pkl").exists(), dwg, root)) or {"dir": "d"})
    C.run_check({"drawing": "x.dxf", "unit": "m", "geom_dir": "/g"}, tmp_path)
    assert calls == [(True, "x.dxf", "/g")]                    # indexed while the engine state still exists
    assert not (tmp_path / "state.pkl").exists()
