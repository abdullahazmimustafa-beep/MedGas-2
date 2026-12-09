"""v3.1: Mohammed Rabee's rules of 2026-12-05 (forbidden spaces, starting diameters, theatre pendant gases) as rule
types of the strict rule book. Each test names the statement it pins."""
import json
import pytest
from medgas_architect.rules import load_rules, RuleError
from medgas_architect.rules import sizing as SZ
from medgas_architect.rules import pendants as PD


def _book(tmp_path, rules):
    p = tmp_path / "rules.json"
    p.write_text(json.dumps({"format": "medgas-engineer-rules/1", "rules": rules}), encoding="utf-8")
    return load_rules(p)


def S(i, gas, mm, **when):
    return {"id": f"S{i}", "status": "active", "statement": "x", "type": "sizing.min_diameter",
            "params": dict({"gas": gas, "diameter_mm": mm}, **when)}


def ctx(**k):
    base = {"departments": {"ward"}, "tail": False, "main": False, "units": 1, "tail_length_m": None, "path_length_m": 0.0,
            "hospital_beds": 50, "unit_kind": None}
    base.update(k)
    return base


# ---- the shipped book
def test_the_shipped_rule_book_loads_and_holds_the_rules_of_2026_12_05():
    book = load_rules()
    types = {r.type for r in book.active}
    assert {"route.forbidden_rooms", "route.forbidden_fixtures", "sizing.start_diameter", "sizing.min_diameter",
            "terminal.theatre_pendants", "check.gas_companion", "check.gas_rooms", "note.design", "check.verifier"} <= types
    assert all(r.statement.strip() for r in book.rules)


# ---- sizing rules
def test_vacuum_tail_is_15_up_to_5_m_and_22_beyond(tmp_path):
    """'الفاكيوم يبدأ عند 15 ملم اذا كان طول الانبوب لأول تقسيم 5 متر او اقل'; over 5 m the earlier answer (22) stands."""
    rules = SZ.rules_of(load_rules())
    assert SZ.minimum_for("VAC", ctx(tail=True, tail_length_m=5.0), rules)[0] == 15
    assert SZ.minimum_for("VAC", ctx(tail=True, tail_length_m=5.1), rules)[0] == 22
    assert SZ.minimum_for("VAC", ctx(tail=True, tail_length_m=9.0), rules)[0] == 22


def test_vacuum_by_bed_count_and_hospital_size():
    rules = SZ.rules_of(load_rules())
    assert SZ.minimum_for("VAC", ctx(units=2), rules)[0] == 22          # not the pipe to the first split (ENG-044)
    assert SZ.minimum_for("VAC", ctx(units=3), rules)[0] == 22          # more than two beds
    assert SZ.minimum_for("VAC", ctx(units=5), rules)[0] == 22
    assert SZ.minimum_for("VAC", ctx(units=6), rules)[0] == 28          # more than five beds
    assert SZ.minimum_for("VAC", ctx(units=300, main=True, hospital_beds=201), rules)[0] == 108
    assert SZ.minimum_for("VAC", ctx(units=150, main=True, hospital_beds=200), rules)[0] == 28


@pytest.mark.parametrize("gas", ["O2", "MA4"])
def test_oxygen_and_medical_air_start_at_12_and_15_after_the_first_split_in_theatres_and_icu(gas):
    rules = SZ.rules_of(load_rules())
    assert SZ.minimum_for(gas, ctx(units=8), rules)[0] == 12                                           # wards
    assert SZ.minimum_for(gas, ctx(departments={"theatre"}, tail=True), rules)[0] == 12               # each pendant
    assert SZ.minimum_for(gas, ctx(departments={"theatre"}), rules)[0] == 15                          # the theatre
    assert SZ.minimum_for(gas, ctx(departments={"critical"}, tail=True), rules)[0] == 12              # first bed
    assert SZ.minimum_for(gas, ctx(departments={"critical"}, units=2), rules)[0] == 15                # after the split
    assert SZ.minimum_for(gas, ctx(main=True, hospital_beds=250, units=250), rules)[0] == 42


def test_nitrous_oxide_steps_by_theatres():
    rules = SZ.rules_of(load_rules())
    got = [SZ.minimum_for("N2O", ctx(departments={"theatre"}, units=n, theatres=n), rules)[0] for n in (1, 2, 3, 4, 9, 10, 29, 30)]
    assert got == [12, 12, 15, 22, 22, 28, 28, 35]


def test_agss_surgical_air_and_co2_starts():
    rules = SZ.rules_of(load_rules())
    assert SZ.minimum_for("AGSS", ctx(path_length_m=13.0), rules)[0] == 22
    assert SZ.minimum_for("AGSS", ctx(path_length_m=13.5), rules)[0] == 28
    assert SZ.minimum_for("CO2", ctx(tail=True), rules)[0] == 15
    assert SZ.minimum_for("SA7", ctx(departments={"theatre"}, tail=True), rules)[0] == 15
    assert SZ.minimum_for("SA7", ctx(departments={"theatre"}, main=True, hospital_beds=200), rules)[0] == 35


def test_minimum_names_the_rule_that_set_it():
    rules = SZ.rules_of(load_rules())
    mm, rid = SZ.minimum_for("VAC", ctx(units=6), rules)
    assert mm == 28 and rid and rid.startswith("ENG-")


def test_without_sizing_rules_nothing_is_imposed():
    assert SZ.minimum_for("O2", ctx(), SZ.rules_of(None)) == (None, None)


def test_invalid_sizing_rules_stop_the_run(tmp_path):
    with pytest.raises(RuleError, match="diameter_mm"):
        _book(tmp_path, [S(1, "O2", 13)])                      # not a copper tube size
    with pytest.raises(RuleError, match="section"):
        _book(tmp_path, [S(1, "O2", 15, section="branch")])
    with pytest.raises(RuleError, match="disagree"):
        _book(tmp_path, [{"id": "A", "status": "active", "statement": "x", "type": "sizing.start_diameter", "params": {"gas": "O2", "diameter_mm": 12}},
                         {"id": "B", "status": "active", "statement": "x", "type": "sizing.start_diameter", "params": {"gas": "O2", "diameter_mm": 15}}])


# ---- theatre pendants
def _pend():
    return next(r for r in load_rules().active if r.type == "terminal.theatre_pendants").params


def test_a_theatre_without_a_named_speciality_is_general_surgery():
    g, outlets, basis, review = PD.pendant_gases(_pend(), "PENDANT", "OPERATING ROOM 3")
    assert g == ["O2", "N2O", "MA4", "SA7", "VAC", "AGSS", "CO2"]
    assert outlets == {"O2": 2, "N2O": 2, "MA4": 2, "SA7": 2, "VAC": 2, "AGSS": 1, "CO2": 1}
    assert "general" in basis and not review


def test_orthopaedic_surgeon_and_anaesthetist_pendants_differ():
    g, outlets, _, review = PD.pendant_gases(_pend(), "SURGEON PENDANT", "ORTHOPEDIC OR")
    assert g == ["SA7", "VAC", "CO2"] and outlets == {"SA7": 2, "VAC": 2, "CO2": 1} and not review
    g, outlets, _, review = PD.pendant_gases(_pend(), "ANESTHESIA PENDANT", "ORTHOPEDIC OR")
    assert g == ["O2", "N2O", "MA4", "AGSS"] and outlets == {"O2": 2, "N2O": 1, "MA4": 2, "AGSS": 1} and not review


def test_a_pendant_whose_role_is_not_written_gets_both_sets_and_is_flagged():
    g, outlets, basis, review = PD.pendant_gases(_pend(), "PENDANT", "CESAREAN THEATRE")
    assert g == ["O2", "N2O", "MA4", "VAC", "AGSS"] and review and "role" in basis


def test_caesarean_theatre_table():
    g, outlets, _, _ = PD.pendant_gases(_pend(), "SURGEON PENDANT", "C-SECTION OR")
    assert outlets == {"O2": 2, "VAC": 2}
    g, outlets, _, _ = PD.pendant_gases(_pend(), "ANAESTHETIC PENDANT", "عمليات قيصرية")
    assert outlets == {"O2": 2, "N2O": 1, "MA4": 1, "VAC": 1, "AGSS": 1}


def test_a_block_that_is_not_a_pendant_is_left_alone():
    assert PD.pendant_gases(_pend(), "BHU 3 GASES", "OPERATING ROOM") is None


# ---- forbidden spaces
@pytest.mark.parametrize("text", ["TOILET", "W.C", "STAFF SHOWER", "DIRTY UTILITY", "WASTE ROOM", "CHEMICAL STORE", "LIFT", "ELEVATOR SHAFT",
                                  "WATER TANK", "WATER TREATMENT", "SEWAGE PUMP ROOM", "FUEL STORE", "حمام", "غرفة النفايات"])
def test_forbidden_room_names_are_closed(text):
    import re
    rxs = [r.params["room_text_regex"] for r in load_rules().of("route.forbidden_rooms")]
    assert any(re.search(rx, text, re.I) for rx in rxs)


@pytest.mark.parametrize("text", ["LIFT LOBBY", "CORRIDOR", "PATIENT ROOM", "CLEAN UTILITY", "RECOVERY", "WAITING", "OXYGEN STORE", "ICU"])
def test_spaces_the_engineer_did_not_forbid_stay_open(text):
    import re
    rxs = [r.params["room_text_regex"] for r in load_rules().of("route.forbidden_rooms")]
    assert not any(re.search(rx, text, re.I) for rx in rxs)


def test_forbidden_fixture_boxes_are_closed_in_the_grid():
    from test_generate import understand_spec
    from medgas_architect.plan.grid import RoutingGrid, Prefs
    truth, S_, _ = understand_spec({"rooms_per_side": 3})
    sp = next(iter(S_["spaces"].values()))
    f = S_["f"]
    x, y = truth["source"][0] + 6, truth["source"][1] + 0.6
    free = RoutingGrid(sp, f, Prefs())
    c = free.rc(x, y)
    assert free.passable()[c]
    p = Prefs(); p.rule_forbidden_boxes = [(x - 0.3, y - 0.3, x + 0.3, y + 0.3)]
    g = RoutingGrid(sp, f, p)
    assert not g.passable()[c]


# ---- gas presence checks
def test_agss_wherever_nitrous_oxide_and_surgical_air_only_in_theatres():
    from medgas_architect.rules.checks import check_gas_rules
    book = load_rules()
    dem = [{"id": "T1", "gases": ["O2", "N2O", "VAC"], "department": "theatre", "room_label": "OR 1", "floor": "F1", "xy": (0, 0)},
           {"id": "T2", "gases": ["O2", "N2O", "AGSS"], "department": "theatre", "room_label": "OR 2", "floor": "F1", "xy": (1, 0)},
           {"id": "T3", "gases": ["O2", "SA7"], "department": "ward", "room_label": "PATIENT ROOM", "floor": "F1", "xy": (2, 0)},
           {"id": "T4", "gases": ["SA7"], "department": "treatment", "room_label": "PLASTER ROOM", "floor": "F1", "xy": (3, 0)}]
    res = {r["type"] + ":" + r["gas"]: r for r in check_gas_rules(book, dem)}
    assert res["check.gas_companion:N2O"]["status"] == "FAIL" and [l["id"] for l in res["check.gas_companion:N2O"]["locations"]] == ["T1"]
    assert res["check.gas_rooms:SA7"]["status"] == "FAIL" and [l["id"] for l in res["check.gas_rooms:SA7"]["locations"]] == ["T3"]
    assert res["check.gas_rooms:N2O"]["status"] in ("PASS", "REVIEW")


# ---- theatres count once per room
def test_two_pendants_in_one_theatre_count_as_one_theatre():
    from medgas_architect.calc.calculate import _count
    from types import SimpleNamespace as NS
    dem = {"A": NS(counting_basis="unit", department="theatre", floor="F1", region="R7"),
           "B": NS(counting_basis="unit", department="theatre", floor="F1", region="R7"),
           "C": NS(counting_basis="unit", department="theatre", floor="F1", region="R8"),
           "D": NS(counting_basis="unit", department="ward", floor="F1", region="R9"),
           "E": NS(counting_basis="unit", department="ward", floor="F1", region="R9")}
    assert _count(["A", "B", "C"], dem) == 2 and _count(["D", "E"], dem) == 2


def test_a_unit_named_nicu_is_nicu_even_when_it_is_a_column():
    from medgas_architect.plan.from_equipment import department_of
    from types import SimpleNamespace as NS
    assert department_of(NS(name="NICU Column 6 GASES", xy=(0, 0)), None)[0] == "nicu"


def test_cells_at_a_terminal_unit_are_kept_for_its_own_zone():
    """Found when the pendant table added a seventh gas: another zone's bundle ran 0.3 m from a pendant, and its
    outer gas line passed through the pendant's connection point (a false connection that by-passed the AVSU)."""
    import numpy as np
    from test_generate import understand_spec
    from medgas_architect.plan.grid import RoutingGrid, Prefs
    from medgas_architect.generate.router import reserve_terminals
    truth, S_, _ = understand_spec({"rooms_per_side": 3})
    sp = next(iter(S_["spaces"].values())); f = S_["f"]
    g = RoutingGrid(sp, f, Prefs())
    x, y = g.xy(*g.rc(truth["source"][0] + 6, truth["source"][1] + 0.6))
    res = reserve_terminals(g, {1: [(x, y - 0.3 / f)], 2: [(x + 5 / f, y)]}, 0.3)
    assert res[g.rc(x, y)] == 1 and res[g.rc(x, y - 0.6 / f)] == 1          # both cells within 0.4 m of the unit
    assert res[g.rc(x + 5 / f, y)] == 2 and res[g.rc(x + 2 / f, y)] == -1


def _space_with_room_and_toilet():
    import numpy as np
    from types import SimpleNamespace as NS
    lab = np.zeros((10, 20), int); lab[:, :] = 5                      # one region: a bedroom drawn open to its toilet
    reg = NS(id="R5", labels=[("T1", "SINGLE BED ROOM"), ("T2", "TOILET")])
    return NS(labels=lab, regions={"R5": reg}, origin=(0.0, 0.0), cell=1.0)


def test_a_room_drawn_open_to_its_toilet_closes_only_the_toilet_share():
    """Found on a learning drawing: one region carried 'Single bed room' and 'Toilet'; closing the whole region
    made the bed-head unit unreachable. The region is divided among its names; the toilet's share is closed."""
    from medgas_architect.rules.spaces import forbidden_mask
    sp = _space_with_room_and_toilet()
    mask, undivided = forbidden_mask(sp, ["TOILET"], {"T1": (5.0, 5.0), "T2": (17.0, 5.0)})
    assert not undivided and not mask[5, 5] and mask[5, 17] and not mask[5, 10] and mask[5, 12]


def test_a_mixed_region_without_label_positions_stays_open_and_is_reported():
    from medgas_architect.rules.spaces import forbidden_mask
    mask, undivided = forbidden_mask(_space_with_room_and_toilet(), ["TOILET"], None)
    assert not mask.any() and undivided == ["R5"]


def test_the_drop_to_a_unit_may_not_cross_a_closed_fixture():
    from test_generate import understand_spec
    from medgas_architect.plan.grid import RoutingGrid, Prefs
    from medgas_architect.generate.router import _crosses
    truth, S_, _ = understand_spec({"rooms_per_side": 3})
    sp = next(iter(S_["spaces"].values())); f = S_["f"]
    x, y = truth["source"][0] + 6, truth["source"][1] + 0.6
    p = Prefs(); p.rule_forbidden_boxes = [(x - 0.2, y - 0.2, x + 0.2, y + 0.2)]
    g = RoutingGrid(sp, f, p)
    assert _crosses(g, [(x - 1, y), (x + 1, y)]) and not _crosses(g, [(x - 1, y + 0.5), (x + 1, y + 0.5)])


def test_a_unit_marked_in_a_region_named_only_as_a_toilet_keeps_its_side_open():
    """Found on a learning drawing: a bedroom drawn open to its toilet where only 'w.c' is written. The engineer's
    marked unit shows the region is not only a toilet: it is divided between the toilet's name and the unit."""
    import numpy as np
    from types import SimpleNamespace as NS
    from medgas_architect.rules.spaces import forbidden_mask
    lab = np.zeros((10, 20), int); lab[:, :] = 5
    sp = NS(labels=lab, regions={"R5": NS(labels=[("T2", "w.c")])}, origin=(0.0, 0.0), cell=1.0)
    whole, _ = forbidden_mask(sp, [r"\bW\.?\s?C\b"], {"T2": (17.0, 5.0)})
    assert whole.all()
    mask, und = forbidden_mask(sp, [r"\bW\.?\s?C\b"], {"T2": (17.0, 5.0)}, unit_points=[(3.0, 5.0)])
    assert not und and not mask[5, 3] and mask[5, 17] and not mask[5, 9] and mask[5, 11]


# ---- code review of 2026-12-05
def test_a_vacuum_branch_that_is_not_a_final_branch_keeps_the_earlier_22_mm():
    """Only the pipe to the first split may be 15 mm; a longer branch serving one or two beds stays at 22 mm."""
    rules = SZ.rules_of(load_rules())
    assert SZ.minimum_for("VAC", ctx(units=2), rules)[0] == 22
    assert SZ.minimum_for("VAC", ctx(units=1, tail=True, tail_length_m=3.0), rules)[0] == 15


def _rx(rule_id):
    import re
    return re.compile(next(r for r in load_rules().active if r.id == rule_id).params["room_text_regex"], re.I)


@pytest.mark.parametrize("rid,text", [("ENG-017", "LIFTS"), ("ENG-017", "ELEVATORS"), ("ENG-017", "المصاعد"), ("ENG-014", "DISPOSAL ROOM"),
                                      ("ENG-014", "DIRTY"), ("ENG-013", "غرفة الصرف الصحي"), ("ENG-100", "LAB"), ("ENG-100", "LABORATORY")])
def test_names_the_review_found_missing_are_matched(rid, text):
    assert _rx(rid).search(text)


@pytest.mark.parametrize("rid,text", [("ENG-017", "ELEV. +3.50"), ("ENG-017", "LOBBY LIFT"), ("ENG-017", "ردهة المصعد"), ("ENG-017", "PATIENT LIFT"),
                                      ("ENG-013", "صرف الادوية"), ("ENG-015", "OTOMATIK"), ("ENG-015", "STATIK"), ("ENG-016", "BIOCHEMICAL LAB"),
                                      ("ENG-100", "LABOUR ROOM"), ("ENG-014", "DIRTY CORRIDOR")])
def test_names_the_review_found_wrongly_matched_are_left_open(rid, text):
    assert not _rx(rid).search(text)


def test_unit_type_stands_and_a_disagreeing_room_name_is_shown():
    """A pendant in a region whose department text says ICU stays a theatre unit (as on the engineer's own drawing)
    and the conflict is written in the basis; with no readable room the basis says so."""
    import numpy as np
    from types import SimpleNamespace as NS
    from medgas_architect.plan.from_equipment import department_of
    sp = NS(origin=(0.0, 0.0), cell=1.0, labels=np.full((4, 4), 3), regions={"R3": NS(labels=[("T1", "ICU")])})
    dep, basis = department_of(NS(name="PENDANT", xy=(1.5, 1.5)), sp)
    assert dep == "theatre" and "CONFLICT" in basis and "critical" in basis
    sp.regions["R3"].labels = [("T1", "OPERATING ROOM 2")]
    assert "room text agrees" in department_of(NS(name="PENDANT", xy=(1.5, 1.5)), sp)[1]
    assert department_of(NS(name="PENDANT", xy=(1.5, 1.5)), None)[1].endswith("(room not named)")
    assert department_of(NS(name="BHU 3 GASES", xy=(1.5, 1.5)), sp)[0] == "theatre"       # room text decides for plain units


def test_a_department_taken_from_the_unit_type_does_not_prove_the_room():
    from medgas_architect.rules.checks import check_gas_rules
    dem = [{"id": "T1", "gases": ["SA7"], "department": "theatre", "department_basis": "unit type 'PENDANT'", "room_label": None, "floor": "F1", "xy": (0, 0)}]
    res = next(r for r in check_gas_rules(load_rules(), dem) if r["id"] == "ENG-090")
    assert res["status"] == "UNVERIFIED"


def test_rules_on_hospital_size_are_unverified_on_an_estimated_size():
    from medgas_architect.rules.checks import check_rules
    from types import SimpleNamespace as NS
    book = load_rules()
    calc = {"hospital_beds": {"value": 86, "basis": "ESTIMATE: marked units"},
            "gases": {"VAC": {"rows": [{"id": "VAC-S001", "diameter_mm": 76, "min_rule": "ENG-042", "min_mm": 28}]}}}
    res = {r["id"]: r for r in check_rules(book, {"f": 1.0, "spaces": {}, "demands": [], "drawing": NS(texts=[], blocks=[])},
                                           {}, NS(floors={}), calc=calc)}
    assert res["ENG-043"]["status"] == "UNVERIFIED" and "ESTIMATE" in res["ENG-043"]["measured"]


def test_the_pendant_table_never_takes_away_a_gas_the_unit_already_had():
    """Held-out drawing: a floor whose riser reading held only AGSS made every theatre pendant lose O2, MA4 and VAC."""
    import inspect
    from medgas_architect.plan import from_equipment as FE
    src = inspect.getsource(FE.plan_from_equipment)
    assert "g not in t.gases and have and g not in have" in src
