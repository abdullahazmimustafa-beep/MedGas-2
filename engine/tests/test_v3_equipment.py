"""v3.0: reading the equipment the engineer marked (general vocabulary; review-focus cases 1-4)."""
from types import SimpleNamespace as NS
import ezdxf
import pytest
from medgas_architect.equipment import vocab
from medgas_architect.equipment.read import read_equipment, assign_zones, pick_riser, Terminal, Avsu


@pytest.mark.parametrize("name,role", [("AVSU 3 GASES MEDICOP", "avsu"), ("Zone valve box 2", "avsu"), ("LVAs", "line_valve"),
                                       ("VANA", "line_valve"), ("WUXI MANIDOLD", "plant"), ("VACUUM PUMP QUADRA", "plant"),
                                       ("BHU 3 GASES 1500 mm", "terminal"), ("PENDANT", "terminal"), ("hb1-xyz", "unknown")])
def test_block_roles_from_general_tokens(name, role):
    assert vocab.role_of_block(name) == role


@pytest.mark.parametrize("name,gases", [("BHU 3 GASES 1500 mm", ["O2", "MA4", "VAC"]), ("WALL OUTLET 2 GASES", ["O2", "VAC"]),
                                        ("WALL OUTLET 6 GASES SA7", ["O2", "N2O", "MA4", "SA7", "VAC", "AGSS"]),
                                        ("TRAUMA BRIDGE 10 GASES", ["O2", "N2O", "MA4", "VAC", "AGSS"]),
                                        ("VAC OUTLET", ["VAC"]), ("PENDANT", ["O2", "N2O", "MA4", "SA7", "VAC", "AGSS"])])
def test_terminal_gases(name, gases):
    assert vocab.terminal_gases(name)[0] == gases


def _zones():
    from shapely.geometry import box
    return {"Z1": box(0, 0, 10, 10), "Z2": box(20, 0, 30, 10)}


def test_terminal_outside_every_group_is_reported_not_routed():           # review focus 1
    t = Terminal("T9", "BHU", "O2", (15, 5), (14, 4, 16, 6), None, "F1", ["O2"], "x")
    z, issues = assign_zones([t], [Avsu("A1", "AVSU", (1, 1), (0.8, 0.8, 1.2, 1.2), "F1", None, "x")], _zones())
    assert t.zone is None and [i["kind"] for i in issues] == ["no_zone"]


def test_group_with_two_avsus_is_reported_and_not_routed():               # review focus 2
    t = Terminal("T1", "BHU", "O2", (5, 5), (4, 4, 6, 6), None, "F1", ["O2"], "x")
    av = [Avsu("A1", "AVSU", (1, 1), (0.8, 0.8, 1.2, 1.2), "F1", None, "x"), Avsu("A2", "AVSU", (9, 9), (8.8, 8.8, 9.2, 9.2), "F1", None, "x")]
    z, issues = assign_zones([t], av, _zones())
    assert z["Z1"]["avsu"] is None and any(i["kind"] == "zone_avsu_count" and i["id"] == "Z1" for i in issues)


def test_unknown_block_is_a_terminal_only_inside_a_group(tmp_path):      # review focus 3
    doc = ezdxf.new("R2018"); msp = doc.modelspace()
    msp.add_lwpolyline([(0, 0), (10, 0), (10, 10), (0, 10)], close=True, dxfattribs={"layer": "MG-ZONE"})
    msp.add_text("Z1", dxfattribs={"layer": "MG-ZONE", "insert": (5, 5)})
    msp.add_circle((50, 50), 0.04, dxfattribs={"layer": "O2"}); msp.add_circle((50.1, 50), 0.04, dxfattribs={"layer": "MA4"})
    p = tmp_path / "in.dxf"; doc.saveas(p)
    blk = lambda n, x, y, h: NS(name=n, layer="med-gaz", depth=0, handle=h, id=h, bbox=(x - 0.5, y - 0.1, x + 0.5, y + 0.1), obb=None)
    drawing = NS(blocks=[blk("hb1-abc", 5, 5, "H1"), blk("hb1-abc", 40, 40, "H2"), blk("AVSU 3 GASES", 1, 1, "H3")])
    floors = [NS(id="F1", name="F1", bbox=(-100, -100, 100, 100), auxiliary=False)]
    eq = read_equipment(p, drawing, floors, f=1.0)
    assert [t.id for t in eq.terminals] == ["H1"] and eq.terminals[0].zone == "Z1"
    assert [i["kind"] for i in eq.issues] == ["unknown_equipment"] and eq.issues[0]["id"] == "H2"
    assert eq.zones["Z1"]["avsu"] == "H3" and eq.risers["F1"]["circles"] == 2


def test_riser_is_the_row_of_circles_not_a_stray_circle():                # review focus 4 (input side)
    row = [(10 + 0.1 * k, 5, 0.04, g) for k, g in enumerate(["O2", "MA4", "VAC"])]
    assert pick_riser(row + [(40, 40, 0.04, "O2")], link=1.0)["circles"] == 3
    assert pick_riser([], link=1.0) is None


def test_group_label_beside_an_avsu_picks_it_when_two_stand_inside():
    """Two AVSUs side by side inside one boundary: the engineer writes the group label beside its AVSU."""
    t = Terminal("T1", "BHU", "O2", (5, 5), (4, 4, 6, 6), None, "F1", ["O2"], "x")
    av = [Avsu("A1", "AVSU", (1, 1), (0.8, 0.8, 1.2, 1.2), "F1", None, "x"), Avsu("A2", "AVSU", (1.6, 1), (1.4, 0.8, 1.8, 1.2), "F1", None, "x")]
    z, issues = assign_zones([t], av, _zones(), avsu_label_points=[("Z1", 1.65, 1.0), ("Z1", 5, 5)])
    assert z["Z1"]["avsu"] == "A2" and not issues


def test_nothing_routable_stops_with_a_reason():                    # review finding: silent PASS with nothing routed
    from medgas_architect.plan.from_equipment import nothing_routable
    from medgas_architect.equipment.read import Equipment
    eq = Equipment(); eq.ignored["terminal symbol on a non-gas layer"] = 12
    msg = nothing_routable({"zones": []}, eq)
    assert msg and "12" in msg and "MG-ZONE" in msg
    eq.risers["F1"] = {"xy": (0, 0)}                        # v3.3: a group also needs a riser mark on some floor
    assert nothing_routable({"zones": [{"id": "Z1", "floor": "F1"}]}, eq) is None


def test_default_gases_or_department_need_the_engineer():           # review finding: guesses labelled as confirmed
    from medgas_architect.plan.from_equipment import review_flags
    assert review_flags("default", "default: bed-head unit, room not named", "drop 0.60 m")[0] is True
    assert review_flags("count:3", "room text 'WARD'", "drop 0.60 m") == (False, [])


@pytest.mark.parametrize("name,gases", [("O2 GAS OUTLET", ["O2"]), ("CO2 GAS OUTLET", ["CO2"]), ("BHU O2+VAC", ["O2", "VAC"])])
def test_digits_inside_gas_names_are_not_a_count_and_explicit_gases_win(name, gases):   # review finding
    assert vocab.terminal_gases(name)[0] == gases


@pytest.mark.parametrize("layer,gas", [("O2", "O2"), ("+MEDİKAL GAZ O2 HATTI", "O2"), ("MEDICAL GAS VACUUM LINE", "VAC"),
                                       ("M-GAS-CO2", "CO2"), ("+MEDİKAL GAZ SA7 HATTI", "SA7"), ("+MEDİKAL GAZ CİHAZ LİSTESİ", None),
                                       ("A-WALL", None), ("O2 N2O", None)])
def test_gas_named_inside_a_layer_name_is_found(layer, gas):     # held-out drawing: layers named in another language
    assert vocab.gas_of_layer(layer) == gas


def _square(x0, y0, x1, y1):
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


def test_overlapping_rings_take_the_label_written_only_inside_them():
    """Two groups side by side whose rings overlap; each label is written once inside its own ring only and once
    in the overlap (beside two AVSUs standing together). The label inside one ring only decides that ring."""
    from medgas_architect.equipment.read import zones_from_marks
    from shapely.geometry import Point
    rings = [_square(0, 0, 4, 4), _square(3, 0, 7, 4)]
    texts = [("A", 1, 2), ("B", 6, 2), ("A", 3.5, 1), ("B", 3.5, 3)]
    issues = []
    z = zones_from_marks(rings, texts, issues)
    assert set(z) == {"A", "B"} and z["A"].contains(Point(1, 2)) and z["B"].contains(Point(6, 2))
    assert not [i for i in issues if i["kind"] == "zone_label_conflict"]


def test_ring_holding_two_labels_of_its_own_is_a_conflict():
    """Two different labels written only inside one ring: which group the ring is cannot be read. Reported, not used."""
    from medgas_architect.equipment.read import zones_from_marks
    issues = []
    z = zones_from_marks([_square(0, 0, 4, 4)], [("A", 1, 2), ("B", 3, 2)], issues)
    assert z == {} and [i["id"] for i in issues if i["kind"] == "zone_label_conflict"] == ["A/B"]


def test_avsu_standing_where_two_groups_overlap_joins_the_group_labelled_beside_it():
    """Two AVSUs side by side where the rings of their groups overlap: each joins the group whose label is written
    beside it (found on the learning drawings once overlapping rings keep their own labels)."""
    from medgas_architect.equipment.read import zones_from_marks
    rings = [_square(0, 0, 4, 4), _square(3, 0, 7, 4)]
    texts = [("Z1", 1, 2), ("Z2", 6, 2), ("Z1", 3.3, 1.0), ("Z2", 3.7, 3.0)]
    zones = zones_from_marks(rings, texts, [])
    av = [Avsu("A1", "AVSU", (3.3, 1.4), (3.15, 1.25, 3.45, 1.55), "F1", None, "x"),
          Avsu("A2", "AVSU", (3.7, 2.6), (3.55, 2.45, 3.85, 2.75), "F1", None, "x")]
    t = [Terminal("T1", "BHU", "O2", (1, 1), (0.8, 0.8, 1.2, 1.2), None, "F1", ["O2"], "x"),
         Terminal("T2", "BHU", "O2", (6, 1), (5.8, 0.8, 6.2, 1.2), None, "F1", ["O2"], "x")]
    z, issues = assign_zones(t, av, zones, avsu_label_points=texts)
    assert z["Z1"]["avsu"] == "A1" and z["Z2"]["avsu"] == "A2" and not issues


@pytest.mark.parametrize("layer", ["FP-CO2", "M-REFRIG-SUCTION", "P-FIRE PUMP SUCTION", "KITCHEN SUCTION HOOD",
                                   "CENTRAL VACUUM CLEANING", "O2 SENSOR"])
def test_other_services_named_with_a_gas_word_are_not_gas_layers(layer):     # code review: fire, refrigeration, HVAC
    assert vocab.gas_of_layer(layer) is None


@pytest.mark.parametrize("layer,gas", [("N2O LINE", "N2O"), ("MGPS VACUUM", "VAC"), ("VACUUM", "VAC"), ("Med Air", "MA4")])
def test_unambiguous_gas_codes_and_medical_layers_still_name_their_gas(layer, gas):
    assert vocab.gas_of_layer(layer) == gas
