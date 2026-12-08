"""Rule C: a run that routes 0 of its outlets is never 'done'."""
from __future__ import annotations

import json

import pytest
from conftest import load
from gen_drawings import Frame, Spec

LAYERS = {"O2": "GAS O2 BORUSU", "VAC": "GAS VAC BORUSU", "MA4": "GAS MA4 BORUSU"}


def _case(runner, name, frame, unit, **kw):
    spec = Spec(name, frame, gas_layers=LAYERS, **kw)
    dxf, info = runner.drawing(name, spec)
    return runner.run("draw", name, dxf, unit), info


@pytest.fixture(scope="module")
def sealed(runner):
    """All zones lie east of a full-height structural wall (expansion joint) with no opening; riser and plant are west."""
    return _case(runner, "sealed", Frame(100, 33, (700.0, -250.0)), "cm", rooms_per_side=8, zone_rooms=2,
                 divider_x=24.0, divider_layer="CONCRETE STRUCTURE", only_east_of=24.0)


@pytest.fixture(scope="module")
def partial(runner):
    """Same joint, but zones on both sides: the west zones are reachable, the east ones are not."""
    return _case(runner, "partial", Frame(1000, 0, (12.0, 12.0)), "mm", rooms_per_side=8, zone_rooms=2,
                 divider_x=24.0, divider_layer="CONCRETE STRUCTURE")


def test_zero_routed_is_stopped_not_done(sealed):
    res, info = sealed
    assert res["outlets"]["routed"] == 0 and res["outlets"]["marked"] == info["beds"]
    assert res["status"] != "done"
    assert res["status"] == "stopped"
    assert res["message"].strip()
    assert "0 of" in res["message"] or "No outlet" in res["message"]


def test_stopped_result_file_agrees_and_each_outlet_has_a_reason(sealed):
    res, info = sealed
    on_disk = load(res["_out"], "job-result.json")
    assert on_disk["status"] == "stopped"
    nr = on_disk["outlets"]["not_routed"]
    assert len(nr) == info["beds"]
    assert all(x["reason"].strip() for x in nr)
    assert len({x["id"] for x in nr}) == len(nr)


def test_partial_routing_is_not_stopped_and_lists_every_missing_outlet(partial):
    res, info = partial
    o = res["outlets"]
    assert 0 < o["routed"] < o["marked"] == info["beds"]
    assert res["status"] == "done"
    assert o["routed"] + len(o["not_routed"]) == o["marked"]
    assert all(x["reason"].strip() for x in o["not_routed"])
    assert not res["message"].startswith(f"{o['marked']} of {o['marked']}")


def test_no_riser_marked_is_stopped_with_a_reason(runner):
    res, info = _case(runner, "noriser", Frame(), "m", riser=False)
    assert res["status"] == "stopped"
    assert "riser" in res["message"].lower()


@pytest.mark.parametrize("name", ["sealed", "partial"])
def test_check_and_draw_do_not_disagree_on_readiness(runner, request, name):
    """The drawing check must not call a drawing whose run stops with 0 outlets routed fully ready without saying anything
    about the structure: at minimum it must not crash and it must read all outlets."""
    res, info = request.getfixturevalue(name)
    spec_unit = "cm" if name == "sealed" else "mm"
    dxf = res["_out"].parent / f"{name}.dxf"
    chk = runner.run("check", name, dxf, spec_unit)
    assert chk["status"] == "checked"
    assert chk["check"]["counts"]["units"] == info["beds"]


@pytest.mark.parametrize("rot", [0, 90, 212, 305])
def test_outlet_accounting_is_consistent_on_rotated_drawings(runner, rot):
    """Edge: whatever the drawing's rotation, 'routed' + 'listed as not routed' must equal 'marked'. An outlet that is
    neither routed nor listed (with a reason) is lost silently."""
    res, info = _case(runner, f"rot{rot}", Frame(1, rot, (-55.0, 310.0)), "m")
    o = res["outlets"]
    assert o["marked"] == info["beds"]
    assert o["routed"] + len(o["not_routed"]) == o["marked"], \
        f"rot {rot}: {res['message']} but only {len(o['not_routed'])} outlets listed as not routed"
