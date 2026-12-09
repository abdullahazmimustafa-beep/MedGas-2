"""Task Z (engine 4.1), black box through the app runner: recurring marking slips are ONE confirm item per rule, never a
fix per element; ambiguous or conflicting evidence is never guessed. Synthetic drawings unlike any test hospital:
other block and layer names (Arabic, French), units cm and mm, turned frames, attributes instead of names."""
from __future__ import annotations

import json

import pytest
from gen_drawings import Frame, Spec

AR = {"O2": "أكسجين O2", "VAC": "تفريغ VAC", "MA4": "هواء MA4"}
FR = {"O2": "GAZ MED O2", "VAC": "GAZ MED VIDE VAC", "MA4": "GAZ MED AIR MA4"}


def _check(runner, name, spec, unit):
    dxf, info = runner.drawing(name, spec)
    res = runner.run("check", name, dxf, unit)
    return res, {i["code"]: i for i in res["check"]["items"]}, info


@pytest.mark.parametrize("frame,unit,layers", [(Frame(100, 33, (40, -12)), "cm", AR), (Frame(1000, 118, (5, 9)), "mm", FR)],
                         ids=["ar-cm-33deg", "fr-mm-118deg"])
def test_units_just_outside_their_zone_are_one_assumption_in_any_unit_and_angle(runner, frame, unit, layers):
    # rings stop 0.95 m short of the outer wall: every bed-head centre is 0.6 m outside its own zone, far from the others
    spec = Spec("near", frame, gas_layers=layers, zone_short_m=0.95, rooms_per_side=4)
    res, items, info = _check(runner, f"near-{unit}", spec, unit)
    assert "no_zone" not in items
    it = items["zone_assumed"]
    assert it["level"] == "confirm" and it["n"] == info["beds"] and it["group"]["choices"] == ["accept_all", "exclude_all", "look"]
    assert res["check"]["ready"] is True
    assert res["check"]["counts"]["units"] == res["check"]["counts"]["units_in_groups"] == info["beds"]


def test_units_far_outside_their_zone_stay_to_fix(runner):
    spec = Spec("far", Frame(100, 33, (40, -12)), gas_layers=AR, zone_short_m=3.0, rooms_per_side=4)   # 2.65 m outside
    res, items, info = _check(runner, "far", spec, "cm")
    assert "zone_assumed" not in items
    assert items["no_zone"]["level"] == "fix" and items["no_zone"]["n"] == info["beds"]
    assert items["no_zone"]["group"] == {"count": info["beds"], "proposal": None, "rule": None, "choices": ["look"], "declined": False}


def test_attributes_declare_the_gases_of_a_block_with_a_non_english_name(runner):
    spec = Spec("attr", Frame(1000, 57, (3, 3)), gas_layers=AR, bad_layer="أثاث", bad_layer_rooms=(("N", 0), ("S", 1)),
                bed_block="وحدة رأس سرير", bed_attribs=(("غازات", "O2, VAC, MA4"),), rooms_per_side=4)
    res, items, info = _check(runner, "attr", spec, "mm")
    assert "terminal_off_gas_layer" not in items
    assert items["layer_assumed"]["n"] == 4 and items["layer_assumed"]["level"] == "confirm"
    assert res["check"]["counts"]["units"] == info["beds"]
    assert all("attributes declare (O2, MA4, VAC)" in w["detail"] for w in items["layer_assumed"]["where"])


def test_a_block_declaring_only_some_gases_is_read_with_those_only(runner):
    spec = Spec("part", Frame(100, 0, (0, 0)), gas_layers=FR, bad_layer="MOBILIER", bad_layer_rooms=(("N", 2),),
                bad_bed_block="WALL OUTLET O2", rooms_per_side=4)
    res, items, info = _check(runner, "part", spec, "cm")
    it = items["layer_assumed"]
    assert it["n"] == 2 and all(w["detail"].endswith("name declares (O2)") for w in it["where"])


def test_two_slips_on_one_unit_are_not_guessed(runner):
    """A unit on a non-gas layer AND outside its ring: two weak clues at once; it is not read (counted, a question)."""
    spec = Spec("two", Frame(100, 33, (40, -12)), gas_layers=AR, zone_short_m=0.95, rooms_per_side=4,
                bad_layer="أثاث", bad_layer_rooms=(("N", 1),))
    res, items, info = _check(runner, "two", spec, "cm")
    assert items["zone_assumed"]["n"] == info["beds"] - 2 and "layer_assumed" not in items
    assert res["check"]["counts"]["units"] == info["beds"] - 2
    assert items["not_on_gas_layer"]["n"] == 2


def test_a_block_whose_name_and_attributes_disagree_is_not_guessed(runner):
    spec = Spec("conf", Frame(100, 21, (2, 2)), gas_layers=FR, bad_layer="MOBILIER", bad_layer_rooms=(("N", 1),),
                bed_block="BHU O2 VAC", bed_attribs=(("GAS", "O2, N2O"),), rooms_per_side=4)
    res, items, info = _check(runner, "conf", spec, "cm")
    assert "layer_assumed" not in items
    it = items["terminal_off_gas_layer"]
    assert it["level"] == "fix" and it["n"] == 2 and all("disagree" in w["detail"] for w in it["where"])


def test_the_draw_routes_every_assumed_unit_and_lists_one_item_per_rule(runner):
    spec = Spec("neardraw", Frame(100, 33, (40, -12)), gas_layers=AR, zone_short_m=0.95, rooms_per_side=4)
    dxf, info = runner.drawing("neardraw", spec)
    res = runner.run("draw", "neardraw", dxf, "cm")
    assert res["status"] == "done" and res["outlets"]["marked"] == info["beds"]
    ids = [x["id"] for x in res["for_engineer"] if x.get("code") == "I-ASSUMED"]
    assert ids == ["I-ASSUMED-ZONE-" + res["for_engineer"][[x["id"] for x in res["for_engineer"]].index(ids[0])]["floor"]]
    assert res["outlets"]["routed"] == res["outlets"]["marked"]
    assert res["outlets"]["states"]["assumed"] == info["beds"]          # every bed sits outside its shortened ring
    eq = json.loads((res["_out"] / "equipment.json").read_text())
    assert len(eq["assumed"]) == info["beds"]


def test_a_declined_rule_puts_its_units_back_to_fix(runner, tmp_path):
    import os
    import subprocess
    import sys
    spec = Spec("decl", Frame(100, 33, (40, -12)), gas_layers=AR, zone_short_m=0.95, rooms_per_side=4)
    dxf, info = runner.drawing("decl", spec)
    out = tmp_path / "out"
    sp = tmp_path / "spec.json"
    sp.write_text(json.dumps({"kind": "check", "bundle_dir": runner.bundle_dir, "drawing": str(dxf), "out": str(out), "unit": "cm",
                              "beds": None, "agent": "none", "cache_dir": str(tmp_path / "cache"), "app_version": "z", "run_id": "decl",
                              "assumptions_off": ["nearest_zone"]}))
    from conftest import REPO
    r = subprocess.run([sys.executable, str(REPO / "app/runner/job.py"), str(sp)], capture_output=True, text=True, cwd=REPO,
                       env={k: v for k, v in os.environ.items() if k != "ANTHROPIC_API_KEY"}, timeout=1500)
    res = json.loads(r.stdout.strip().splitlines()[-1].split("MEDGAS-RESULT", 1)[1])
    items = {i["code"]: i for i in res["check"]["items"]}
    assert "zone_assumed" not in items and items["no_zone"]["n"] == info["beds"] and items["no_zone"]["level"] == "fix"
    assert res["check"]["assumptions_off"] == ["nearest_zone"]
