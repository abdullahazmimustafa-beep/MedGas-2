"""engine 4.1, review round 1 of task Z (general rules, synthetic drawings):

I-1  a block is read as a terminal unit by its declared gases only when the block itself is terminal-like (its name, its
     definition); a room tag / room-data / schedule block that lists services is never promoted: not read, listed once
     (rule service_block); legend and title symbols stay ignored.
I-2  a unit just outside a ring is assigned to it only with room evidence: its own room lies mostly inside the ring, or
     no wall separates it from the ring. A unit in an un-ringed room back to back with a ringed room stays a fix.
I-3  a declined rule ("exclude all") leaves its units out of the project's runs and lists them (one item, a count); no
     fix item; undone by restoring the rule.
I-4  an off-layer terminal-like block within duplicate_symbol_m of a marked unit in the same room is a duplicate symbol:
     not read, listed once.
"""
from __future__ import annotations

from types import SimpleNamespace as NS

import ezdxf
import numpy as np
import pytest
from shapely.geometry import Polygon, box

from medgas_architect.equipment.read import Terminal, assign_zones, read_equipment, room_evidence, snap_settings
from medgas_architect.understand.rooms import FloorSpace, Region


# ---- a synthetic floor: rooms A (x 0..5) and B (x 5.2..10) back to back on a wall at x = 5.0..5.2, metres ----------
def _space(cell=0.1):
    ny, nx = 60, 100
    barrier = np.zeros((ny, nx), bool)
    labels = np.zeros((ny, nx), int)
    barrier[:, 50:52] = True                              # the shared wall
    barrier[0, :] = barrier[-1, :] = True
    barrier[:, 0] = barrier[:, -1] = True
    labels[1:-1, 1:50] = 1
    labels[1:-1, 52:-1] = 2
    reg = lambda k, x0, x1: Region(f"R{k}", "F1", "room", [], None, "", (x1 - x0) * 6, (x0, 0, x1, 6), ((x0 + x1) / 2, 3))
    return FloorSpace("F1", (0.0, 0.0), cell, (ny, nx), barrier, np.zeros((ny, nx), bool), labels,
                      {"R1": reg(1, 0, 5), "R2": reg(2, 5.2, 10)}, np.ones((ny, nx), bool), [])


def _t(i, xy, floor="F1"):
    x, y = xy
    return Terminal(i, "BHU O2 MA4 VAC", "O2", (x, y), (x - 0.3, y - 0.1, x + 0.3, y + 0.1), None, floor, ["O2", "MA4", "VAC"], "name")


def test_unit_back_to_back_with_a_ringed_room_stays_a_fix():
    """Only room A is ringed; a unit on room B's face of the shared wall is 0.5 m from A's ring, with no other ring."""
    zones = {"ZA": box(0.1, 0.1, 4.9, 5.9)}
    t = _t("T", (5.4, 3.0))
    z, issues = assign_zones([t], [], zones, f=1.0, snap=snap_settings(), room_ok=room_evidence({"F1": _space()}, 1.0))
    assert t.zone is None and not t.assumed
    assert [i["kind"] for i in issues] == ["no_zone"] and "wall" in issues[0]["detail"]


def test_unit_in_its_own_room_with_the_ring_short_is_assumed():
    zones = {"ZA": box(0.1, 0.1, 4.0, 5.9)}                # the ring stops 1 m short of the wall on the unit's side
    t = _t("T", (4.6, 3.0))
    assign_zones([t], [], zones, f=1.0, snap=snap_settings(), room_ok=room_evidence({"F1": _space()}, 1.0))
    assert t.zone == "ZA" and t.assumed["rule"] == "nearest_zone" and "room" in t.assumed["detail"]


def test_unit_on_the_wall_cells_is_assumed_when_no_wall_separates_it_from_the_ring():
    zones = {"ZA": box(0.1, 0.1, 4.4, 5.9)}
    t = _t("T", (4.95, 3.0))                              # its centre sits on the wall face: no room of its own
    assign_zones([t], [], zones, f=1.0, snap=snap_settings(), room_ok=room_evidence({"F1": _space()}, 1.0))
    assert t.zone == "ZA" and t.assumed


def test_without_room_geometry_a_unit_outside_every_ring_is_not_guessed_but_proposed():
    t = _t("T", (4.6, 3.0))
    z, issues = assign_zones([t], [], {"ZA": box(0.1, 0.1, 4.0, 5.9)}, f=1.0, snap=snap_settings(), room_ok=room_evidence({}, 1.0))
    assert t.zone is None and t.assumed["proposed"] and "no room geometry" in t.assumed["detail"] and issues == []


# ---- read_equipment helpers -----------------------------------------------------------------------------------------
def _read(tmp_path, blocks, ring=(0, 0, 10, 10), spaces=None, **kw):
    doc = ezdxf.new("R2018"); msp = doc.modelspace()
    x0, y0, x1, y1 = ring
    msp.add_lwpolyline([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], close=True, dxfattribs={"layer": "MG-ZONE"})
    msp.add_text("Z1", dxfattribs={"layer": "MG-ZONE", "insert": ((x0 + x1) / 2, (y0 + y1) / 2)})
    p = tmp_path / "in.dxf"; doc.saveas(p)
    blk = lambda n, layer, x, y, h, at=None: NS(name=n, layer=layer, depth=0, handle=h, id=h, bbox=(x - 0.3, y - 0.1, x + 0.3, y + 0.1),
                                                obb=None, attribs=at or {})
    drawing = NS(blocks=[blk(*b) for b in blocks] + [blk("AVSU 3 GASES", "MED-GAS", 1, 1, "HA")])
    floors = [NS(id="F1", name="F1", bbox=(-100, -100, 100, 100), auxiliary=False)]
    return read_equipment(p, drawing, floors, f=1.0, spaces=spaces, **kw)


# ---- I-1 ------------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("name,attribs", [("ROOM_TAG", {"ROOM_NO": "1.12", "NAME": "WARD", "O2": "2", "VAC": "2"}),
                                          ("RDS-TAG", {"SERVICES": "O2, VAC"}), ("بطاقة غرفة", {"MEDGAS": "O2/VAC/MA4"}),
                                          ("SCHEDULE ROW", {"DESC": "AIR"})])
def test_a_room_data_block_listing_services_is_never_read_as_an_outlet(tmp_path, name, attribs):
    for layer in ("A-ANNO", "MED-GAS"):
        eq = _read(tmp_path, [("BHU O2 MA4 VAC", "MED-GAS", 2, 2, "H1"), (name, layer, 6, 6, "TAG", attribs)])
        assert [t.id for t in eq.terminals] == ["H1"] or layer == "MED-GAS"
        assert "TAG" not in [t.id for t in eq.terminals if t.gas_basis == "block attributes"]
    eq = _read(tmp_path, [("BHU O2 MA4 VAC", "MED-GAS", 2, 2, "H1"), (name, "A-ANNO", 6, 6, "TAG", attribs)])
    assert [(a["id"], a["rule"], a["read"]) for a in eq.assumed] == [("TAG", "service_block", False)]
    assert not [i for i in eq.issues if i["id"] == "TAG"]


def test_legend_and_title_symbols_inside_a_zone_stay_ignored(tmp_path):
    eq = _read(tmp_path, [("BHU O2 MA4 VAC", "MED-GAS", 2, 2, "H1"), ("LEGEND BHU O2 VAC", "A-ANNO", 6, 6, "L1", {"GAS": "O2, VAC"}),
                          ("TITLE BLOCK", "A-ANNO", 7, 7, "T1", {"O2": "1"})])
    assert [t.id for t in eq.terminals] == ["H1"] and eq.assumed == []


def test_attributes_still_give_the_gases_of_a_terminal_like_block(tmp_path):
    eq = _read(tmp_path, [("BED HEAD UNIT", "A-FURN", 6, 6, "H2", {"GASES": "O2, VAC"})])
    (t,) = eq.terminals
    assert t.gases == ["O2", "VAC"] and t.gas_basis == "block attributes" and t.assumed["rule"] == "non_gas_layer"


# ---- I-4 ------------------------------------------------------------------------------------------------------------
def test_an_architectural_symbol_beside_a_marked_unit_is_a_duplicate_not_a_second_outlet(tmp_path):
    eq = _read(tmp_path, [("BHU O2 MA4 VAC", "MED-GAS", 2, 2, "H1"), ("BHU O2 VAC", "A-FURN", 2.35, 2.1, "D1"),
                          ("BED HEAD UNIT", "A-FURN", 1.7, 2.0, "D2"), ("BHU O2 MA4 VAC", "A-FURN", 5.0, 2.0, "H3")])
    assert sorted(t.id for t in eq.terminals) == ["H1", "H3"]                     # H3 is another bed, 3 m away
    assert sorted((a["id"], a["rule"]) for a in eq.assumed if not a["read"]) == [("D1", "duplicate_symbol"), ("D2", "duplicate_symbol")]
    assert not [i for i in eq.issues if i["kind"] == "terminal_off_gas_layer"]


def test_a_symbol_across_the_wall_from_a_marked_unit_is_not_its_duplicate(tmp_path):
    sp = _space()
    eq = _read(tmp_path, [("BHU O2 MA4 VAC", "MED-GAS", 4.85, 3.0, "H1"), ("BHU O2 MA4 VAC", "A-FURN", 5.35, 3.0, "H2")],
               ring=(0, 0, 10, 6), spaces={"F1": sp})
    assert sorted(t.id for t in eq.terminals) == ["H1", "H2"]


# ---- I-3 ------------------------------------------------------------------------------------------------------------
def test_a_declined_rule_leaves_its_units_out_and_lists_them_without_a_fix(tmp_path):
    sp = _space()
    eq = _read(tmp_path, [("BHU O2 MA4 VAC", "MED-GAS", 2, 2, "H1"), ("BHU O2 MA4 VAC", "A-FURN", 3, 4, "H2"),
                          ("BHU O2 MA4 VAC", "MED-GAS", 4.6, 3.0, "H3")],
               ring=(0.1, 0.1, 4.0, 5.9), spaces={"F1": sp}, assumptions_off=("non_gas_layer", "nearest_zone"))
    assert [t.id for t in eq.terminals] == ["H1"]
    got = sorted((a["id"], a["rule"], a["read"], a.get("declined")) for a in eq.assumed)
    assert got == [("H2", "non_gas_layer", False, True), ("H3", "nearest_zone", False, True)]
    assert not [i for i in eq.issues if i["kind"] in ("no_zone", "terminal_off_gas_layer")]


def test_check_items_name_excluded_duplicate_and_service_groups_once_per_floor():
    from medgas_architect.validate.invariants import assumed_items
    from medgas_architect.export.dxf_out import marker_layer, _marker_text
    A = [{"id": "X1", "floor": "F1", "xy": [0, 0], "rule": "nearest_zone", "read": False, "declined": True, "zone": "Z1", "detail": "d"},
         {"id": "X2", "floor": "F1", "xy": [1, 0], "rule": "nearest_zone", "read": False, "declined": True, "zone": "Z1", "detail": "d"},
         {"id": "D1", "floor": "F1", "xy": [2, 0], "rule": "duplicate_symbol", "read": False, "zone": "Z1", "detail": "d"},
         {"id": "S1", "floor": "F1", "xy": [3, 0], "rule": "service_block", "read": False, "zone": "Z1", "detail": "d"},
         {"id": "A1", "floor": "F1", "xy": [4, 0], "rule": "nearest_zone", "read": True, "zone": "Z1", "detail": "d"}]
    items, marks = assumed_items(A, 1.0)
    assert [i["id"] for i in items] == ["I-ASSUMED-ZONE-F1", "I-ASSUMED-XZONE-F1", "I-ASSUMED-DUP-F1", "I-ASSUMED-TAG-F1"]
    assert all(i["level"] == "confirm" for i in items)
    assert items[1]["message"].startswith("2 terminal(s) on floor F1 left out")
    assert {marker_layer(m) for m in marks} == {"MG-CHECK-ASSUMED"}
    assert sorted(_marker_text(m) for m in marks) == ["ASSUMED A1", "DUPLICATE D1", "EXCLUDED X1", "EXCLUDED X2", "NOT READ S1"]


# ==== review round 2 =================================================================================================
# N-1: a line-of-sight pass is evidence only where walls were read near the unit; otherwise the unit is a PROPOSAL,
#      left out of the run until the engineer accepts it (then assumed, with the reason recorded).
def _no_walls():
    sp = _space()
    sp.barrier[:] = False
    sp.labels[:] = 1
    sp.regions = {"R1": sp.regions["R1"]}
    return sp


def test_with_no_walls_read_the_back_to_back_unit_is_a_proposal_not_an_assignment():
    zones = {"ZA": box(0.1, 0.1, 4.9, 5.9)}
    t = _t("T", (5.4, 3.0))
    z, issues = assign_zones([t], [], zones, f=1.0, snap=snap_settings(), room_ok=room_evidence({"F1": _no_walls()}, 1.0))
    assert t.zone is None and t.assumed["proposed"] is True and "walls not read" in t.assumed["detail"]
    assert issues == []                                                    # listed as a proposal, not a fix item


def test_an_accepted_proposal_is_assigned_with_its_reason_recorded():
    zones = {"ZA": box(0.1, 0.1, 4.9, 5.9)}
    t = _t("T", (5.4, 3.0))
    assign_zones([t], [], zones, f=1.0, snap=snap_settings(), room_ok=room_evidence({"F1": _no_walls()}, 1.0), accepted=True)
    assert t.zone == "ZA" and not t.assumed.get("proposed") and "accepted by the engineer" in t.assumed["detail"]
    assert "walls not read" in t.assumed["detail"]


def test_walls_read_and_a_clear_line_inside_its_own_room_is_still_assumed_with_the_new_wording():
    sp = _space()
    sp.labels[:, 40:50] = 0                                               # the unit's cell has no region: line test decides
    zones = {"ZA": box(0.1, 0.1, 3.9, 5.9)}
    t = _t("T", (4.5, 3.0))
    assign_zones([t], [], zones, f=1.0, snap=snap_settings(), room_ok=room_evidence({"F1": sp}, 1.0))
    assert t.zone == "ZA" and "no wall read between it and the ring" in t.assumed["detail"] and not t.assumed.get("proposed")


def test_read_equipment_leaves_a_proposed_unit_out_and_lists_it(tmp_path):
    eq = _read(tmp_path, [("BHU O2 MA4 VAC", "MED-GAS", 2, 2, "H1"), ("BHU O2 MA4 VAC", "MED-GAS", 5.4, 3.0, "H2")],
               ring=(0.1, 0.1, 4.9, 5.9), spaces={"F1": _no_walls()})
    assert [t.id for t in eq.terminals] == ["H1"]
    assert [(a["id"], a["rule"], a["read"], a["proposed"]) for a in eq.assumed] == [("H2", "nearest_zone", False, True)]
    eq = _read(tmp_path, [("BHU O2 MA4 VAC", "MED-GAS", 2, 2, "H1"), ("BHU O2 MA4 VAC", "MED-GAS", 5.4, 3.0, "H2")],
               ring=(0.1, 0.1, 4.9, 5.9), spaces={"F1": _no_walls()}, proposals_accepted=("nearest_zone",))
    assert sorted(t.id for t in eq.terminals) == ["H1", "H2"]
    assert [(a["id"], a["read"], a["proposed"]) for a in eq.assumed] == [("H2", True, False)]


# N-2: a duplicate must not declare a gas the marked unit lacks
def test_a_symbol_declaring_other_gases_beside_a_marked_unit_is_a_conflict_not_a_duplicate(tmp_path):
    sp = _space()
    eq = _read(tmp_path, [("OUTLET O2", "MED-GAS", 2, 3, "H1"), ("OUTLET VAC", "A-FURN", 2.3, 3, "D1")], ring=(0, 0, 5, 6), spaces={"F1": sp})
    assert [t.id for t in eq.terminals] == ["H1"] and eq.assumed == []
    (i,) = [i for i in eq.issues if i["id"] == "D1"]
    assert i["kind"] == "terminal_off_gas_layer" and "CONFLICT" in i["detail"] and "H1" in i["detail"]


def test_a_symbol_declaring_a_subset_of_the_marked_gases_is_a_duplicate(tmp_path):
    sp = _space()
    eq = _read(tmp_path, [("BHU O2 MA4 VAC", "MED-GAS", 2, 3, "H1"), ("BHU O2 VAC", "A-FURN", 2.3, 3, "D1")], ring=(0, 0, 5, 6), spaces={"F1": sp})
    assert [(a["id"], a["rule"], a["proposed"]) for a in eq.assumed] == [("D1", "duplicate_symbol", False)]
    assert "same room" in eq.assumed[0]["detail"]


# N-4: without walls read, "same room" is not claimed: the duplicate is a proposal (not read either way until accepted)
def test_a_duplicate_without_walls_read_is_a_proposal_and_does_not_claim_the_same_room(tmp_path):
    eq = _read(tmp_path, [("BHU O2 MA4 VAC", "MED-GAS", 2, 2, "H1"), ("BHU O2 VAC", "A-FURN", 2.3, 2.0, "D1")])
    (a,) = eq.assumed
    assert (a["rule"], a["read"], a["proposed"]) == ("duplicate_symbol", False, True)
    assert "in the same room" not in a["detail"] and "walls not read" in a["detail"]
    eq = _read(tmp_path, [("BHU O2 MA4 VAC", "MED-GAS", 2, 2, "H1"), ("BHU O2 VAC", "A-FURN", 2.3, 2.0, "D1")],
               proposals_accepted=("duplicate_symbol",))
    (a,) = eq.assumed
    assert (a["rule"], a["proposed"]) == ("duplicate_symbol", False) and "accepted by the engineer" in a["detail"]


def test_check_items_for_proposals():
    from medgas_architect.validate.invariants import assumed_items
    from medgas_architect.export.dxf_out import _marker_text
    A = [{"id": "P1", "floor": "F1", "xy": [0, 0], "rule": "nearest_zone", "read": False, "proposed": True, "zone": "Z1", "detail": "d"},
         {"id": "P2", "floor": "F1", "xy": [1, 0], "rule": "duplicate_symbol", "read": False, "proposed": True, "zone": "Z1", "detail": "d"}]
    items, marks = assumed_items(A, 1.0)
    assert [i["id"] for i in items] == ["I-ASSUMED-PZONE-F1", "I-ASSUMED-PDUP-F1"]
    assert "walls were not read" in items[0]["message"]
    assert sorted(_marker_text(m) for m in marks) == ["PROPOSED P1", "PROPOSED P2"]
