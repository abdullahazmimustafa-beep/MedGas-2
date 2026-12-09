"""Example tests for root causes found in the Royal diagnosis (each reproduced on synthetic floors)."""
import math
from helpers import understand_spec, matched


def test_named_beds_found_with_department_and_head_wall():
    truth, S, _ = understand_spec({"rooms_per_side": 3})
    pos = [x for x in S["demands"] if x.position_type == "patient_bed"]
    assert len(pos) == len(truth["positions"])
    assert matched(truth, pos, S["f"]) == len(truth["positions"])          # RP-09: connection at the head wall
    assert {x.department for x in pos} == {"ward", "critical"}


def test_connection_at_head_wall():
    truth, S, _ = understand_spec({"rooms_per_side": 2, "beds_per_room": 1})
    for t in truth["positions"]:
        d = min(S["demands"], key=lambda x: math.dist(x.xy, t["connection"]))
        assert math.dist(d.xy, t["head"]) * S["f"] < 0.5


def test_unnamed_bed_block_is_geometry_candidate_not_lost():
    # Root cause R1 (Royal): bed blocks whose name says nothing were never counted without an agent answer.
    truth, S, _ = understand_spec({"rooms_per_side": 2, "bed_block": "XJ-41 REV0"})
    fam = S["classes"]["XJ-41 REV0"]
    assert fam.status == "candidate_geometry" and fam.role == "patient_bed"
    pos = [x for x in S["demands"] if x.position_type == "patient_bed"]
    assert len(pos) == len(truth["positions"]) and all(x.status == "proposed" for x in pos)


def test_bed_blocks_never_become_walls():
    # Root cause R2: blocks on a wall-pattern layer were rasterised as walls and enclosed their own bed.
    truth, S, _ = understand_spec({"rooms_per_side": 2})
    pos = [x for x in S["demands"] if x.position_type == "patient_bed"]
    assert all(x.containment == "verified_region" for x in pos)


def test_clinical_room_without_symbol_gets_room_level_demand():
    # Root cause R3: clinical rooms drawn without a patient symbol produced no demand at all.
    truth, S, _ = understand_spec({"rooms_per_side": 2, "beds_per_room": 0})
    rl = [x for x in S["demands"] if x.position_type == "room_without_symbol"]
    assert len(rl) == 3 and all(x.status == "proposed" and x.counting_basis == "room" for x in rl)


def test_prohibited_room_detected_and_unit_by_floor_title():
    truth, S, _ = understand_spec({"rooms_per_side": 3})
    sp = next(iter(S["spaces"].values()))
    assert any(r.kind == "prohibited" for r in sp.regions.values())
    assert [x.name for x in S["floors"] if not x.auxiliary] == ["FIRST FLOOR PLAN"]


def test_exploded_beds_are_not_silently_dropped():
    # Limitation recorded: exploded bed symbols are not read from vectors; the rooms still get proposed demands.
    truth, S, _ = understand_spec({"rooms_per_side": 2, "bed_style": "exploded"})
    assert len([x for x in S["demands"] if x.position_type == "room_without_symbol"]) == 3
