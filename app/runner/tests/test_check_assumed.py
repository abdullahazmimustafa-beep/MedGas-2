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


# ---- every finding is one group with its count and one decision (owner, task Z) ------------------------------------
def test_every_finding_of_every_kind_is_one_group_with_one_decision():
    eq = dict(EQ, ignored={"terminal symbol on a non-gas layer": 5},
              issues=[{"kind": "no_zone", "id": f"Q{k}", "name": "BHU", "xy": [k, 1.0], "floor": "F1", "detail": "x"} for k in range(30)]
              + [{"kind": "extra_riser_circles", "id": "F1", "xy": [5.0, 6.0], "floor": "F1", "detail": "7 circles"}])
    plan = {"unresolved": [{"id": "P-ZONEDEPT-Z05", "decision": "group mixes departments", "proposal": "x"}], "assumed_terminals": A}
    reg = REG + [{"id": "z", "gases": ["O2"], "gases_basis": "count:2", "representations": [{"family": "bhu 2"}]}]
    rep = C.build_report(eq, plan, reg)
    codes = [i["code"] for i in rep["items"]]
    assert len(codes) == len(set(codes))                      # one line per cause, never one per element
    for it in rep["items"]:
        g = it["group"]
        assert g["count"] == it["n"] and g["choices"] and g["choices"][-1] == "look"
        if it["level"] == "fix":
            assert g["proposal"] is None and g["choices"] == ["look"]
        elif it["code"] in ("zone_assumed", "layer_assumed"):
            assert g["proposal"] == "assumed" and g["choices"] == ["accept_all", "exclude_all", "look"]
        else:
            assert g["proposal"] == "default" and g["choices"] == ["accept_all", "look"]
    assert item(rep, "no_zone")[0]["n"] == 30


def test_a_declined_rule_is_one_excluded_group_with_restore_and_the_check_stays_ready():
    """review I-3: the engine lists the units of a declined rule as left out (read False, declined True)."""
    X = [dict(a, read=False, declined=True) for a in A if a["rule"] == "nearest_zone"] + [a for a in A if a["rule"] == "non_gas_layer"]
    rep = C.build_report(dict(EQ, assumed=X), {"unresolved": [], "assumed_terminals": X}, REG, declined=["nearest_zone"])
    (x,) = item(rep, "zone_excluded")
    assert x["level"] == "confirm" and x["n"] == 4 and x["group"]["choices"] == ["restore", "look"] and x["group"]["declined"] is True
    assert x["group"]["rule"] == "nearest_zone"
    assert not item(rep, "zone_assumed") and item(rep, "layer_assumed")[0]["group"]["declined"] is False
    assert rep["ready"] is True and rep["assumptions_off"] == ["nearest_zone"]


def test_duplicates_and_service_blocks_are_one_group_each():
    D = [{"id": f"D{k}", "name": "BHU", "floor": "F1", "xy": [k, 1.0], "zone": "Z1", "rule": "duplicate_symbol", "read": False, "detail": "d"} for k in range(5)]
    S = [{"id": f"S{k}", "name": "ROOM_TAG", "floor": "F2", "xy": [k, 2.0], "zone": "Z2", "rule": "service_block", "read": False, "detail": "s"} for k in range(3)]
    rep = C.build_report(dict(EQ, assumed=D + S), {"unresolved": [], "assumed_terminals": D + S}, REG)
    (d,) = item(rep, "duplicate_symbols")
    (s,) = item(rep, "service_blocks_not_read")
    assert (d["n"], d["level"], d["group"]["choices"]) == (5, "confirm", ["accept_all", "look"])
    assert (s["n"], s["level"], s["group"]["choices"]) == (3, "confirm", ["look"])
    assert rep["ready"] is True


def test_the_draw_job_passes_the_declined_rules_to_engines_that_take_a_project(monkeypatch, tmp_path):
    import types
    import job as J
    seen = {}

    def run_job(drawing, out, *, unit, hospital_beds=None, agent="none", project=None, cache_dir=None, answers_file=None, mode="auto"):
        seen["project"] = project
        return {"status": "done"}
    api = types.ModuleType("medgas_architect.api"); api.run_job = run_job
    monkeypatch.setitem(sys.modules, "medgas_architect", types.ModuleType("medgas_architect"))
    monkeypatch.setitem(sys.modules, "medgas_architect.api", api)
    J._draw({"drawing": "x.dxf", "unit": "m", "assumptions_off": ["non_gas_layer"]}, tmp_path)
    assert seen["project"] == {"assumptions_off": ["non_gas_layer"]}
    J._draw({"drawing": "x.dxf", "unit": "m"}, tmp_path)
    assert seen["project"] is None


# ---- review round 2: proposals where walls were not read -----------------------------------------------------------
def test_proposals_are_one_group_each_left_out_until_accepted():
    P = [{"id": f"P{k}", "name": "BHU", "floor": "F1", "xy": [k, 1.0], "zone": "Z1", "rule": "nearest_zone", "read": False,
          "proposed": True, "detail": "walls not read"} for k in range(3)]
    P += [{"id": "Q1", "name": "BHU", "floor": "F1", "xy": [9, 1.0], "zone": "Z1", "rule": "duplicate_symbol", "read": False,
           "proposed": True, "detail": "walls not read"}]
    rep = C.build_report(dict(EQ, assumed=P), {"unresolved": [], "assumed_terminals": P}, REG)
    (z,) = item(rep, "zone_proposed")
    (d,) = item(rep, "duplicate_proposed")
    assert (z["n"], z["level"], z["group"]["proposal"], z["group"]["choices"], z["group"]["rule"]) == (3, "confirm", "proposed", ["accept_all", "look"], "nearest_zone")
    assert (d["n"], d["group"]["rule"]) == (1, "duplicate_symbol")
    assert not item(rep, "zone_assumed") and not item(rep, "duplicate_symbols") and rep["ready"] is True


def test_the_draw_job_passes_accepted_proposals(monkeypatch, tmp_path):
    import types
    import job as J
    seen = {}

    def run_job(drawing, out, *, unit, hospital_beds=None, agent="none", project=None, cache_dir=None, answers_file=None, mode="auto"):
        seen["project"] = project
        return {"status": "done"}
    api = types.ModuleType("medgas_architect.api"); api.run_job = run_job
    monkeypatch.setitem(sys.modules, "medgas_architect", types.ModuleType("medgas_architect"))
    monkeypatch.setitem(sys.modules, "medgas_architect.api", api)
    J._draw({"drawing": "x.dxf", "unit": "m", "proposals_accepted": ["nearest_zone"], "assumptions_off": []}, tmp_path)
    assert seen["project"] == {"proposals_accepted": ["nearest_zone"]}
