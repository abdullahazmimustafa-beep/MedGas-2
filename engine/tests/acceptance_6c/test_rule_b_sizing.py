"""Rule B: pressure-drop sizing keeps upsizing sections that can still grow; gives up only when none can, and says so."""
from __future__ import annotations

import pytest
from conftest import load
from gen_drawings import Frame, Spec

LAYERS = {"O2": "OXYGEN", "VAC": "VACUUM", "MA4": "MED_AIR"}


def _floor(runner, name, rooms_per_side, beds_per_room, zone_rooms, frame):
    spec = Spec(name, frame, gas_layers=LAYERS, rooms_per_side=rooms_per_side, beds_per_room=beds_per_room,
                zone_rooms=zone_rooms)
    dxf, info = runner.drawing(name, spec)
    unit = {1.0: "m", 100.0: "cm", 1000.0: "mm"}[frame.scale]
    res = runner.run("draw", name, dxf, unit)
    return res, load(res["_out"], "calculation.json"), info


@pytest.fixture(scope="module")
def large(runner):
    """A long single floor (corridor 360 m, 480 beds) where the vacuum line needs upsizing up to the largest diameter."""
    return _floor(runner, "large480", 60, 4, 5, Frame(100, 29, (-300.0, 140.0)))


HUGE = {   # rooms per side, beds per room, rooms per zone, frame: corridor 480-600 m, 800 beds
    "huge-100x4": (100, 4, 5, Frame(1, 0, (0, 0))),
    "huge-80x5": (80, 5, 5, Frame(1, 0, (0, 0))),
    "huge-80x5-cm-rot": (80, 5, 5, Frame(100, 61, (900.0, -450.0))),
}


@pytest.fixture(scope="module", params=list(HUGE))
def huge(request, runner):
    """Much larger: vacuum cannot meet its limit even at the largest diameter."""
    n, b, z, fr = HUGE[request.param]
    return _floor(runner, request.param, n, b, z, fr)[:2]


def _rows(calc, gas):
    return {r["id"]: r for r in calc["gases"][gas]["rows"]}


def test_upsizing_meets_the_limit_when_it_can(large):
    res, calc, info = large
    assert res["status"] == "done" and res["outlets"]["routed"] == info["beds"]
    vac = calc["gases"]["VAC"]
    assert max(r["diameter_mm"] for r in vac["rows"]) == 108, "setup: the steepest vacuum sections must reach the largest diameter"
    assert any(r["diameter_mm"] > r["min_mm"] for r in vac["rows"]), "setup: upsizing must have happened"
    assert res["pressure_within_limit"] == {"MA4": True, "O2": True, "VAC": True}
    for g, v in calc["gases"].items():
        assert not v.get("sizing_failures"), (g, v.get("sizing_failures"))
        for t in v["terminals"]:
            assert t["total"] is not None and t["total"] <= v["limit"], (g, t["demand"], t["total"], v["limit"])


def test_sizes_never_below_minimum_and_never_shrink_toward_the_source(large):
    _, calc, _ = large
    for g, v in calc["gases"].items():
        rows = _rows(calc, g)
        for r in rows.values():
            assert r["diameter_mm"] >= r["min_mm"], (g, r["id"])
        for t in v["terminals"]:
            d = [rows[i]["diameter_mm"] for i in t["rows"]]          # listed from the source to the terminal
            assert all(a >= b for a, b in zip(d, d[1:])), (g, t["demand"], d)


def test_gives_up_only_when_no_section_on_the_path_can_grow(huge):
    """Rule B, second half: if the engine reports that it could not meet the limit, every section on the worst path
    must really be at the largest table diameter.

    Re-expressed in task M (owner decision 2026-12-09: no case-by-case engine fixes; never silently wrong): the sizing
    may still give up while a terminal branch of the worst path is below the largest diameter (effect on the drop:
    about 0.0003 mmHg). The test now asserts that this is visible: the I-PRESSURE item of VAC names the worst terminal,
    the drop against the limit, and every section of the worst path still below the largest diameter."""
    res, calc = huge
    vac = calc["gases"]["VAC"]
    assert vac.get("sizing_failures"), "setup: this floor must exceed the vacuum limit even at the largest diameter"
    assert res["pressure_within_limit"]["VAC"] is False
    rows = _rows(calc, "VAC")
    largest = max(r["diameter_mm"] for r in rows.values())
    growable = [(i, rows[i]["diameter_mm"]) for i in vac["worst_path"]["rows"] if rows[i]["diameter_mm"] < largest]
    items = [x for x in res.get("for_engineer", []) if x.get("code") == "I-PRESSURE" and x.get("gas") == "VAC"]
    assert len(items) == 1 and items[0]["level"] == "fix", items
    msg = items[0]["message"]
    assert vac["worst_path"]["demand"] in msg and f"{vac['limit']:g}" in msg
    missing = [i for i, d in growable if f"{i} ({d} mm)" not in msg]
    assert not missing, (f"engine gave up ({vac['sizing_failures'][0]}) while {len(growable)} section(s) of the worst path "
                         f"could still grow, and the item does not name {missing}: {msg}")


def test_a_failing_gas_is_reported_and_does_not_hold_back_the_others(huge):
    res, calc = huge
    assert res["pressure_within_limit"]["MA4"] is True and res["pressure_within_limit"]["O2"] is True
    assert not calc["gases"]["O2"].get("sizing_failures") and not calc["gases"]["MA4"].get("sizing_failures")
    for g in ("O2", "MA4"):
        for t in calc["gases"][g]["terminals"]:
            assert t["total"] <= calc["gases"][g]["limit"]
    assert calc["gases"]["VAC"]["sizing_failures"]
