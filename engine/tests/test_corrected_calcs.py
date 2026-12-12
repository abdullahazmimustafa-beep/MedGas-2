"""Independent networks for calculation and workbook regressions. Coordinates are in metres."""
from types import SimpleNamespace as NS

import pytest
from openpyxl import load_workbook

from medgas_architect.calc.calculate import _size, calculate
from medgas_architect.export.excel_out import export_excel
from medgas_architect.generate.router import assign_gases
from medgas_architect.legacy.medgas.approved import approved_project


def _case(gas="O2", branches=(("ward", 8),), source=0, floor=0, feed=0, gap=False, kind="bedhead",
          valve=None, provisional=False, minimum=None):
    src, dst = f"F{source}", f"F{floor}"
    floors = [NS(id=f"F{i}", level_index=i, order=i, auxiliary=False) for i in range(max(source, floor) + 1)]
    state = dict(f=1., floors=floors, demands=[])
    plan = dict(source=dict(floor=src, provisional=provisional), zones=[])
    net = NS(risers={f: dict(xy=(0., 0.)) for f in (src, dst)}, floors={f: dict(edges=[]) for f in (src, dst)},
             source=dict(cell_xy=(-feed, 0.)))

    def add(fid, a, b, level, zone=None, demand=None):
        net.floors[fid]["edges"].append(dict(pts=[a, b], gases=[gas], level=level, zone=zone, demand=demand, region=None))

    if feed:
        add(src, (-feed, 0.), (0., 0.), "backbone")
    tee = (10., 0.) if len(branches) > 1 else (0., 0.)
    if tee != (0., 0.):
        add(dst, (0., 0.), tee, "backbone")
    for i, (dep, length) in enumerate(branches):
        did, zone = f"D{i}", f"Z{i}"
        sign = -1 if i else 1
        state["demands"].append(NS(id=did, gases=[gas], department=dep, floor=dst, floor_name=dst, region=did,
                                   counting_basis="unit", position_type="terminal_unit", unit_kind=kind,
                                   status="confirmed_required", room_label=None, reasons=[], gases_basis="synthetic"))
        z = dict(id=zone, demands=[did], department=dep, gases=[gas], floor=dst, floor_name=dst)
        plan["zones"].append(z)
        half = (tee[0], sign * (valve or length / 2))
        if valve:
            z["avsu_cell_xy"] = half
        add(dst, tee, half, "zone", zone)
        start = (half[0], half[1] + sign) if gap and i else half
        add(dst, start, (tee[0], sign * length), "terminal", zone, did)
    assign_gases(net, {d.id: d for d in state["demands"]}, plan)
    sizing = {"start": {gas: (minimum, "synthetic minimum")}, "min": []} if minimum else None
    return (state, plan, net, calculate(state, plan, net, sizing))


def _workbook(tmp_path, case):
    p = tmp_path / "check.xlsx"
    export_excel(p, *case, {"summary": {}, "demands": []}, {})
    return load_workbook(p)


def test_unknown_formula_taints_trunk_and_workbook_totals(tmp_path):
    case = _case(gas="N2O", branches=(("emergency", 8), ("ward", 8)))
    gv = case[-1]["gases"]["N2O"]
    trunk = next(r for r in gv["rows"] if len(r["demands"]) == 2)
    assert trunk["n"] == 2 and trunk["flow_known_lpm"] == 15
    assert trunk["flow_lpm"] is None and trunk["drop"] is None and trunk["diameter_mm"] is None
    assert all(p["total"] is None and p["within_limit"] is None for p in gv["terminals"])
    wb = _workbook(tmp_path, case)
    assert wb["Summary"]["G9"].value == "NOT JUDGED"
    assert wb["Flow"]["G6"].value in (None, "UNKNOWN")
    assert wb["Flow"]["H6"].value
    assert wb["Pressure-N2O"]["K4"].value == "UNKNOWN"
    wb.close()


def test_control_trunk_uses_full_precision_and_keeps_live_sum(tmp_path):
    case = _case(gas="N2O", branches=(("emergency", 8), ("emergency", 8)))
    gv = case[-1]["gases"]["N2O"]
    assert all(t["total_exact"] == pytest.approx(0.01923032897598498) for t in gv["terminals"])
    wb = _workbook(tmp_path, case)
    assert wb["Flow"]["G6"].value == 30 and wb["Summary"]["G9"].value == "YES"
    assert wb["Pressure-N2O"]["K4"].value.startswith("=")
    wb.close()


def test_gap_excludes_unreachable_terminal_and_prevents_global_pass(tmp_path):
    case = _case(branches=(("ward", 8), ("ward", 8)), gap=True)
    gv = case[-1]["gases"]["O2"]
    assert gv["unconnected"] == ["D1"] and [t["demand"] for t in gv["terminals"]] == ["D0"]
    assert gv["pressure_state"] == "incomplete"
    wb = _workbook(tmp_path, case)
    assert wb["Summary"]["G9"].value == "NOT JUDGED" and wb["Summary"]["I9"].value == 1
    wb.close()


@pytest.mark.parametrize("src,dst", [(1, 0), (0, 1), (0, 2), (2, 0)])
def test_source_orientation_and_riser_boundaries(src, dst):
    gv = _case(source=src, floor=dst, feed=20)[-1]["gases"]["O2"]
    p = gv["terminals"][0]
    rows = {r["id"]: r for r in gv["rows"]}
    assert [rows[x]["design_m"] for x in p["rows"]] == [22, 5 * abs(dst - src), 12]
    assert all(r["flow_lpm"] == 10 for r in rows.values())
    assert p["total_exact"] == pytest.approx(0.006166262343586431 if abs(dst - src) == 1 else 0.007046290407358011)


def test_valve_box_splits_a_single_child_run():
    gv = _case(valve=4)[-1]["gases"]["O2"]
    assert sorted(r["design_m"] for r in gv["rows"]) == [5, 7]


def test_length_ceil_uses_full_geometry():
    row = _case(branches=(("ward", 5.004),))[-1]["gases"]["O2"]["rows"][0]
    assert row["design_m"] == 9 and row["unit_kind"] == "bedhead"


@pytest.mark.parametrize("settings", [dict(kind=None), dict(provisional=True)])
def test_unconfirmed_terminal_or_source_withholds_verdict(settings):
    gv = _case(**settings)[-1]["gases"]["O2"]
    assert gv["terminals"][0]["within_limit"] is None and gv["pressure_state"] == "incomplete"


def test_off_table_length_only_withholds_affected_path():
    gv = _case(branches=(("ward", 8), ("ward", 414)))[-1]["gases"]["O2"]
    paths = {t["demand"]: t for t in gv["terminals"]}
    assert paths["D0"]["within_limit"] is True and paths["D1"]["total"] is None
    assert paths["D1"]["within_limit"] is None and gv["pressure_state"] == "incomplete"
    assert any("off the table" in issue for issue in gv["sizing_failures"])


def test_disputed_table_cell_requires_review():
    gv = _case(gas="VAC", branches=(("ward", 245),), minimum=108)[-1]["gases"]["VAC"]
    assert gv["rows"][0]["table_warnings"] and gv["terminals"][0]["within_limit"] is None
    assert "1919" in str(gv["terminals"][0]["not_judged_because"])


def test_empty_path_is_never_a_zero_pressure_pass():
    g = {"terminals": []}
    _size("O2", None, [], {}, {"D": "orphan"}, approved_project(), g, "SOURCE")
    assert not g["terminals"] or g["terminals"][0]["within_limit"] is None


def test_terminal_on_a_through_pipe_adds_its_drop_only_on_its_own_branch():
    # Approved Q15/Q16: a bedhead drop is a terminal leg. The farther
    # bedhead is reached along the ceiling run, never through the first drop.
    state, plan, net, control = _case()
    assert control["gases"]["O2"]["index_path"]["length_m"] == 12
    original = state["demands"][0]
    state["demands"].append(NS(**{**vars(original), "id": "next"}))
    plan["zones"][0]["demands"].append("next")
    net.floors["F0"]["edges"].append(dict(pts=[(0., 8.), (0., 16.)], level="terminal",
                                         zone="Z0", demand="next", gases=["O2"]))
    gv = calculate(state, plan, net)["gases"]["O2"]
    paths = {p["demand"]: p for p in gv["terminals"]}
    rows = {r["id"]: r for r in gv["rows"]}
    assert paths["next"]["length_m"] == 9 + 12
    assert paths["D0"]["length_m"] == 9 + 3
    for d, path in paths.items():
        assert [rows[i]["terminal"] for i in path["rows"]] == [None, d]
        assert [rows[i]["n"] for i in path["rows"]] == [2, 1]


def test_edited_route_keeps_a_more_restrictive_segment():
    state, plan, net, _ = _case()
    first, last = net.floors["F0"]["edges"]
    first["route"], last["route"] = "strict", "edited"
    assert calculate(state, plan, net)["gases"]["O2"]["rows"][0]["route"] == "edited"
    first["route"] = "wall"
    assert calculate(state, plan, net)["gases"]["O2"]["rows"][0]["route"] == "wall"


def test_provisional_supply_still_reports_a_measured_breach():
    # The two measured segments alone exceed the approved limit at every OD.
    # Omitting a non-negative upstream loss cannot make that measured breach disappear.
    common = dict(flow_lpm=10000., demands=["D"], n=1, departments=["ward"])
    a = dict(common, _start="SOURCE", _end="junction", design_m=20, terminal=None, id="A")
    b = dict(common, _start="junction", _end="terminal", design_m=60, terminal="D", id="B")
    gv = {"terminals": [], "source_provisional": True}
    _size("VAC", None, [a, b], {"junction": a, "terminal": b}, {"D": "terminal"},
          approved_project(), gv, "SOURCE")
    assert gv["worst_path"]["total_exact"] > gv["limit"]
    assert gv["worst_path"]["within_limit"] is False and not gv["pressure_scope_only"]


def test_missing_drop_alone_is_a_lower_bound_but_missing_formula_is_not():
    for kwargs, expected in ((dict(kind=None), True), (dict(provisional=True), True),
                             (dict(provisional=True, kind=None), True), (dict(), False),
                             (dict(gas="N2O", kind=None), False), (dict(branches=(("ward", 414),)), False)):
        gv = next(iter(_case(**kwargs)[-1]["gases"].values()))
        assert gv["pressure_lower_bound_only"] is expected
        if expected:
            assert gv["pressure_state"] == "incomplete" and gv["worst_path"]["within_limit"] is None
