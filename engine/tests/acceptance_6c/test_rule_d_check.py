"""Rule D: recognised terminal-unit blocks on a non-gas layer inside a zone are reported at level 'fix' when the block
does not declare its gases; engine 4.1 (task Z): a block whose own name declares its gases is read with them, as ONE
confirm-level item (layer_assumed), and counted as read."""
from __future__ import annotations

import pytest
from gen_drawings import Frame, Spec

PLAIN = {"O2": "OXYGEN", "VAC": "VACUUM", "MA4": "MED_AIR"}
AR = {"O2": "أكسجين O2", "VAC": "تفريغ VAC", "MA4": "هواء MA4"}


def _check(runner, name, spec, unit):
    dxf, info = runner.drawing(name, spec)
    res = runner.run("check", name, dxf, unit)
    items = {i["code"]: i for i in res["check"]["items"]}
    return res, items, info


@pytest.mark.parametrize("bad_layer,frame,unit,layers", [
    ("FURNITURE", Frame(100, 37, (50, -20)), "cm", PLAIN),
    ("أثاث", Frame(1000, 90, (8, 3)), "mm", AR),
    ("MOBILIER", Frame(1, 0, (0, 0)), "m", PLAIN),
], ids=["en-cm-rot", "ar-mm-rot", "fr-m"])
def test_terminal_blocks_on_a_non_gas_layer_inside_a_zone_are_fix(runner, bad_layer, frame, unit, layers):
    spec = Spec("off", frame, gas_layers=layers, bad_layer=bad_layer, bad_layer_rooms=(("N", 1), ("S", 2)), bed_block="BED HEAD UNIT")
    res, items, info = _check(runner, "off-" + bad_layer, spec, unit)
    it = items.get("terminal_off_gas_layer")
    assert it, f"no off-gas-layer item at all: {list(items)}"
    assert it["level"] == "fix", it["level"]
    assert it["n"] == 4                       # 2 rooms x 2 beds
    assert {w["name"] for w in it["where"]} == {spec.bed_block}
    assert all(bad_layer in w["detail"] for w in it["where"])
    assert res["check"]["counts"]["units"] == info["beds"] - 4        # they are not read: they would get no gas


@pytest.mark.parametrize("bad_layer,frame,unit,layers", [
    ("FURNITURE", Frame(100, 37, (50, -20)), "cm", PLAIN),
    ("أثاث", Frame(1000, 90, (8, 3)), "mm", AR),
], ids=["en-cm-rot", "ar-mm-rot"])
def test_blocks_declaring_their_gases_on_a_non_gas_layer_inside_a_zone_are_one_assumption(runner, bad_layer, frame, unit, layers):
    spec = Spec("offdecl", frame, gas_layers=layers, bad_layer=bad_layer, bad_layer_rooms=(("N", 1), ("S", 2)))
    res, items, info = _check(runner, "offdecl-" + bad_layer, spec, unit)
    assert "terminal_off_gas_layer" not in items
    it = items["layer_assumed"]
    assert it["level"] == "confirm" and it["n"] == 4 and len(it["where"]) == 4
    assert res["check"]["ready"] is True
    assert res["check"]["counts"]["units"] == res["check"]["counts"]["units_in_groups"] == info["beds"]


def test_not_flagged_outside_a_zone_and_not_for_furniture(runner):
    """Edge: a terminal-unit block on a non-gas layer OUTSIDE every zone is not this problem; ordinary furniture blocks
    (SOFA) on the same layer inside zones are not terminal units at all."""
    spec = Spec("offedge", Frame(100, 12, (9, 9)), gas_layers=PLAIN, bad_layer="FURNITURE", bad_layer_rooms=(("N", 1),),
                furniture_in_rooms=True, bed_block="BED HEAD UNIT", stray=(("BHU O2 VAC MA4", "FURNITURE", -6.0, 0.5),))   # in the plant room, no zone
    res, items, info = _check(runner, "offedge", spec, "cm")
    it = items["terminal_off_gas_layer"]
    assert it["level"] == "fix" and it["n"] == 2            # only the two beds of room N2; not the stray unit, not the sofas
    assert all(w["name"] == spec.bed_block for w in it["where"])


def test_nothing_to_fix_when_every_unit_is_on_a_gas_layer(runner):
    spec = Spec("clean", Frame(100, 5, (1, 1)), gas_layers=PLAIN, furniture_in_rooms=True,
                stray=(("BHU O2 VAC MA4", "FURNITURE", -6.0, 0.5),))
    res, items, info = _check(runner, "clean", spec, "cm")
    assert "terminal_off_gas_layer" not in items
    assert all(i["level"] != "fix" for i in items.values())
    assert res["check"]["counts"]["units"] == info["beds"]


def test_every_unit_of_a_zone_on_the_wrong_layer_is_still_fix(runner):
    """Edge: one whole zone's outlets are on the non-gas layer; the zone itself is still reported, not silently dropped."""
    bad = tuple((s, i) for s in "NS" for i in range(4))     # rooms of zone 1 (4 rooms per side)
    spec = Spec("wholezone", Frame(), gas_layers=PLAIN, bad_layer_rooms=bad, bed_block="BED HEAD UNIT")
    res, items, info = _check(runner, "wholezone", spec, "m")
    it = items["terminal_off_gas_layer"]
    assert it["level"] == "fix" and it["n"] == 16
