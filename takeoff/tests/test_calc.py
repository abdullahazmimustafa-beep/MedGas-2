"""Calculation tests. Expected values come from direct calls to the engine's approved/pressure functions on lengths
and counts stated from the fixture's constants, or from hand arithmetic written in the test; never from calc itself."""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

import synthetic as S
from medgas_architect.calc import calculate as EC
from medgas_architect.legacy.medgas import approved as AP
from medgas_architect.legacy.medgas import pressure as PR
from medgas_architect.rules import sizing as SZ
from medgas_architect.rules.book import load_rules
from medgas_takeoff import calc, reader
from medgas_takeoff.reader import pipes

U = 0.001
DEPT = {0: "ward", 1: "critical"}          # room texts of the fixture: WARD on the ground floor, ICU on the first
PROJECT = AP.approved_project()
HERE = Path(__file__).resolve().parent


def run(path, answers=None):
    model, nets, merged = S.read_confirmed(path, U, answers)
    return model, nets, calc.calculate(model, nets, merged)


@pytest.fixture(scope="module")
def base(tmp_path_factory):
    return run(S.build(str(tmp_path_factory.mktemp("calc") / "base.dxf"), U))


def hand_sections(gas):
    """The sections of one gas, by hand from the fixture: (name, parent, floor, end point m, drawn m, floors crossed,
    unit type at the end, {floor: units of that floor's group downstream})."""
    y, dx, rx = S.MAIN_Y[gas], S.TAIL_DX[gas], S.RISER_X[gas]
    tail = y - S.TAIL_END_Y
    rows = [("source run", None, 0, (rx, y), S.SOURCE_RUN_M[gas], 0, None, {0: 3, 1: 3}),
            ("riser", "source run", 1, (S.SHEET_DX + rx, y), 0.0, 1, None, {1: 3})]
    for f in (0, 1):
        ox = f * S.SHEET_DX
        n = lambda name: "%d %s" % (f, name)
        rows += [(n("header"), "source run" if f == 0 else "riser", f, (ox + S.BOX_X[0], y), S.BOX_X[0] - rx, 0, None, {f: 3}),
                 (n("box to tee 1"), n("header"), f, (ox + 14 + dx, y), 14 + dx - S.BOX_X[1], 0, None, {f: 3}),
                 (n("tail 1"), n("box to tee 1"), f, (ox + 14 + dx, S.TAIL_END_Y), tail, 0, "bedhead", {f: 1}),
                 (n("tee 1 to tee 2"), n("box to tee 1"), f, (ox + 18 + dx, y), 4.0, 0, None, {f: 2}),
                 (n("tail 2"), n("tee 1 to tee 2"), f, (ox + 18 + dx, S.TAIL_END_Y), tail, 0, "bedhead", {f: 1}),
                 (n("last"), n("tee 1 to tee 2"), f, (ox + 22 + dx, S.TAIL_END_Y), 4.0 + tail, 0, "bedhead", {f: 1})]
    return rows


def hand_flow(gas, counts, dept=DEPT):
    return round(sum(AP.approved_flow(dept[f], gas, n) for f, n in counts.items()), 2)


def by_end(result, gas):
    """calc rows keyed by (sheet, end x m, end y m)."""
    return {(r["sheet"], round(r["to_xy"][0] * U, 2), round(r["to_xy"][1] * U, 2)): r for r in result["gases"][gas]["rows"]}


def matched(result, gas):
    """[(hand section, calc row)] in the order of hand_sections; fails when a section has no row."""
    rows = by_end(result, gas)
    assert len(rows) == len(result["gases"][gas]["rows"]) == len(hand_sections(gas)) == 14
    return [(h, rows[(h[2], round(h[3][0], 2), round(h[3][1], 2))]) for h in hand_sections(gas)]


def engine_sized(result, gas, dept=DEPT):
    """The engine's own _size on the hand-built tree (ids borrowed from calc only as labels for tie-breaks).
    Returns ({section name: engine row}, engine g_out)."""
    pairs = matched(result, gas)
    name_of_end = {h[0]: ("end", h[0]) for h, _ in pairs}
    rows, sec_of_node, term_nodes = [], {}, {}
    below = {h[0]: [] for h, _ in pairs}
    for h, r in pairs:                                   # terminals below every section, walking up by hand
        if h[6]:
            up = h[0]
            while up is not None:
                below[up].append(r["terminal"])
                up = next(x[1] for x, _ in pairs if x[0] == up)
    for h, r in pairs:
        name, parent, floor, end, drawn, crossed, unit, counts = h
        row = {"id": r["id"], "flow_lpm": hand_flow(gas, counts, dept), "n": sum(counts.values()), "theatres": 0,
               "departments": sorted({dept[f] for f in counts}), "terminal": r["terminal"] if unit else None,
               "demands": sorted(below[name]), "design_m": AP.design_length(round(drawn, 2), floors_crossed=crossed, unit=unit),
               "_start": name_of_end[parent] if parent else ("SRC",), "_end": name_of_end[name]}
        rows.append(row)
        sec_of_node[row["_end"]] = row
        if unit:
            term_nodes[r["terminal"]] = row["_end"]
    g_out = {"rows": rows, "terminals": []}
    EC._size(gas, None, rows, sec_of_node, term_nodes, PROJECT, g_out, ("SRC",), SZ.rules_of(load_rules()), 6)
    return {h[0]: row for (h, _), row in zip(pairs, rows)}, g_out


def test_result_shape(base):
    _, _, result = base
    assert sorted(result["gases"]) == ["O2", "VAC"]
    for gas in ("O2", "VAC"):
        g = result["gases"][gas]
        for key in ("rows", "terminals", "index_path", "worst_path", "limit", "unit", "comparison"):
            assert key in g
        for r in g["rows"]:
            for key in ("written_mm", "computed_mm", "used_mm", "size_source", "drop_written", "drop_computed"):
                assert key in r
            assert r["size_source"] in ("written", "estimated", "engineer")
    assert (result["gases"]["O2"]["limit"], result["gases"]["O2"]["unit"]) == (3, "psi")
    assert (result["gases"]["VAC"]["limit"], result["gases"]["VAC"]["unit"]) == (50, "mmHg")
    assert result["hospital_beds"]["value"] == 6            # six units, none in a theatre; labelled an estimate
    assert "ESTIMATE" in result["hospital_beds"]["basis"]


@pytest.mark.parametrize("gas", ["O2", "VAC"])
def test_flow_and_design_length_per_section(base, gas):
    _, _, result = base
    for h, r in matched(result, gas):
        name, parent, floor, end, drawn, crossed, unit, counts = h
        assert r["drawn_m"] == pytest.approx(drawn, abs=0.005), name
        assert r["floors_crossed"] == crossed, name
        assert r["n"] == sum(counts.values()), name
        assert r["flow_lpm"] == hand_flow(gas, counts), name
        assert r["design_m"] == AP.design_length(round(drawn, 2), floors_crossed=crossed, unit=unit), name
        assert (r["terminal"] is not None) == bool(unit), name
    # spot values by hand arithmetic: the O2 source run is 3.9 + 7.0 = 10.9 m -> x1.10 = 11.99 -> 12 m;
    # a riser crossing one floor is 5 m; a 2 m O2 tail to a bed-head is 2 x 1.1 + 2.5 = 4.7 -> 5 m
    if gas == "O2":
        d = {h[0]: r for h, r in matched(result, gas)}
        assert d["source run"]["design_m"] == 12.0 and d["riser"]["design_m"] == 5.0 and d["0 tail 1"]["design_m"] == 5.0
        assert d["source run"]["flow_lpm"] == 13.0 + 19.0       # ward n=3 (10 + 2 x 1.5) + critical n=3 (10 + 2 x 4.5)


@pytest.mark.parametrize("gas", ["O2", "VAC"])
def test_computed_sizes_equal_the_engine_sizing(base, gas):
    _, _, result = base
    engine_rows, _ = engine_sized(result, gas)
    for h, r in matched(result, gas):
        e = engine_rows[h[0]]
        assert r["computed_mm"] == e["diameter_mm"], h[0]
        assert r["drop_computed"] == e["drop"], h[0]
        assert r["min_rule"] == e["min_rule"], h[0]


WRITTEN_O2 = {"0 header": 28, "0 box to tee 1": 22, "0 tail 1": 12, "1 header": 22, "1 tee 1 to tee 2": 12}


def written_below(name, written=WRITTEN_O2, gas="O2"):
    """Largest diameter written in the sections fed by ``name`` (by hand from the fixture's tree)."""
    kids = [h[0] for h in hand_sections(gas) if h[1] == name]
    return max([written.get(k, 0) for k in kids] + [written_below(k, written, gas) for k in kids] + [0])


def test_written_size_has_priority_and_estimated_is_marked(base):
    _, _, result = base
    d = {h[0]: r for h, r in matched(result, "O2")}
    written = WRITTEN_O2
    system = PR.system_of("O2", PROJECT)
    for name, r in d.items():
        if name in written:
            assert (r["written_mm"], r["used_mm"], r["size_source"], r["label_state"]) == (written[name], written[name], "written", "read"), name
            want = PR.segment_drop(system, written[name], r["design_m"], r["flow_lpm"], project=PROJECT)
            assert want["ok"]
            assert r["drop_written"] == pytest.approx(want["drop"], abs=1e-4) and r["drop"] == r["drop_written"], name
        else:
            assert (r["written_mm"], r["size_source"], r["label_state"]) == (None, "estimated", "none"), name
            # an estimated diameter is the computed one, raised to the largest diameter written downstream
            assert r["used_mm"] == max(r["computed_mm"], written_below(name)), name
            assert r["drop_written"] is None, name
            if r["used_mm"] == r["computed_mm"]:
                assert r["drop"] == r["drop_computed"], name
            else:
                assert "raised" in r["estimated_basis"], name
        assert r["diameter_mm"] == r["used_mm"]


def test_path_totals_and_limit(base):
    _, _, result = base
    g = result["gases"]["O2"]
    d = {h[0]: r for h, r in matched(result, "O2")}
    engine_rows, _ = engine_sized(result, "O2")
    written = {"0 header": 28, "0 box to tee 1": 22, "0 tail 1": 12, "1 header": 22, "1 tee 1 to tee 2": 12}
    system = PR.system_of("O2", PROJECT)
    hs = {h[0]: h for h in hand_sections("O2")}

    def hand_drop(name, computed=False):
        h = hs[name]
        if computed:
            mm = engine_rows[name]["diameter_mm"]
        else:
            mm = written.get(name) or max(engine_rows[name]["diameter_mm"], written_below(name))
        L = AP.design_length(round(h[4], 2), floors_crossed=h[5], unit=h[6])
        return PR.segment_drop(system, mm, L, hand_flow("O2", h[7]), project=PROJECT)["drop"]
    path = ["source run", "riser", "1 header", "1 box to tee 1", "1 tee 1 to tee 2", "1 last"]     # farthest unit: first floor, x = 22
    far = d["1 last"]["terminal"]
    t = next(t for t in g["terminals"] if t["demand"] == far)
    assert t["rows"] == [d[n]["id"] for n in path]
    assert t["total"] == pytest.approx(sum(hand_drop(n) for n in path), abs=5e-4)
    assert t["total_computed"] == pytest.approx(sum(hand_drop(n, computed=True) for n in path), abs=5e-4)
    # design lengths by hand: 12 + 5 + 9 (8 x 1.1 = 8.8) + 4 (3.6 x 1.1 = 3.96) + 5 (4 x 1.1 = 4.4) + 10 (6 x 1.1 + 2.5 = 9.1)
    assert t["length_m"] == 45.0
    # the path has sections without a written diameter (estimated): it is not judged (finding F3), the total stands
    assert t["within_limit"] is None and t["verdict"] == "not judged"
    assert "a section of the path has no written diameter (estimated)" in t["not_judged_because"]
    assert t["within_limit_computed"] is (t["total_computed"] <= 3)
    assert g["index_path"]["demand"] == far and g["index_path"]["length_m"] == 45.0
    assert len(g["terminals"]) == 6
    worst = max(g["terminals"], key=lambda x: (x["total"], x["demand"]))
    assert g["worst_path"]["demand"] == worst["demand"]
    # total design flow leaving the source: ward n=3 + critical n=3
    assert g["source_flow_lpm"] == 13.0 + 19.0


def test_written_smaller_than_computed_is_in_the_comparison(base):
    _, _, result = base
    d = {h[0]: r for h, r in matched(result, "O2")}
    engine_rows, _ = engine_sized(result, "O2")
    r = d["1 tee 1 to tee 2"]                          # written 12 mm on a critical-care section that is not a tail
    assert engine_rows["1 tee 1 to tee 2"]["diameter_mm"] > 12
    comp = {c["row"]: c for c in result["gases"]["O2"]["comparison"]}
    c = comp[r["id"]]
    assert (c["written_mm"], c["computed_mm"], c["kind"]) == (12, engine_rows["1 tee 1 to tee 2"]["diameter_mm"], "written_smaller")
    assert c["difference_mm"] == 12 - engine_rows["1 tee 1 to tee 2"]["diameter_mm"]
    big = comp[d["0 header"]["id"]]                    # written 28 mm where the calculation gives less
    assert big["kind"] == "written_larger" and big["written_mm"] == 28
    assert d["0 tail 1"]["id"] not in comp             # written 12 = computed 12: no entry
    assert engine_rows["0 tail 1"]["diameter_mm"] == 12


def test_written_size_the_table_cannot_serve_is_reported_not_replaced(base):
    _, _, result = base
    g = result["gases"]["VAC"]
    d = {h[0]: r for h, r in matched(result, "VAC")}
    r = d["1 header"]                                  # written 12 mm, 60 L/min of vacuum over 9 m
    assert r["flow_lpm"] == 60.0 and r["design_m"] == 9.0      # critical n=3: 40 + 2 x 10; 7.8 x 1.1 = 8.58 -> 9
    assert PR.segment_drop(PR.system_of("VAC", PROJECT), 12, 9.0, 60.0, project=PROJECT)["ok"] is False
    assert (r["written_mm"], r["used_mm"], r["size_source"]) == (12, 12, "written")
    assert r["drop_written"] is None and r["drop"] is None and r["table_ok"] is False
    assert r["computed_mm"] > 12 and r["drop_computed"] is not None
    assert any(r["id"] in i and "12 mm" in i for i in result["issues"])
    # every path through it has an unknown total (not a zero, not the computed one); ground-floor paths are whole
    for t in g["terminals"]:
        through = r["id"] in t["rows"]
        assert (t["total"] is None) == through and t["within_limit"] is None
        assert t["total_computed"] is not None


def test_unknown_department_is_unknown_flow_not_zero(tmp_path):
    path = S.build(str(tmp_path / "x.dxf"), U, variant="no_room_text")
    model, nets, result = run(path)
    gid = next(g["id"] for g in model["groups"] if g["department"] is None)
    assert [(u["group"], u["gas"], u["reason"]) for u in result["unknown_flow_groups"]] == [(gid, "O2", "department unknown"), (gid, "VAC", "department unknown")]
    d = {h[0]: r for h, r in matched(result, "O2")}
    assert d["1 header"]["flow_lpm"] is None and d["1 header"]["flow_state"] == "unknown"
    assert d["1 header"]["drop"] is None and d["1 header"]["computed_mm"] is None
    assert d["source run"]["flow_lpm"] is None                       # the trunk carries the unknown group too
    assert d["source run"]["flow_known_lpm"] == AP.approved_flow("ward", "O2", 3)
    assert d["0 header"]["flow_lpm"] == AP.approved_flow("ward", "O2", 3)
    assert result["gases"]["O2"]["source_flow_lpm"] is None
    assert all(t["total"] is None for t in result["gases"]["O2"]["terminals"])     # every path passes the source run
    assert any(gid in i and "department" in i for i in result["issues"])
    # the engineer's answer settles it, and the result equals the fixture with the room text read
    model2, nets2, answered = run(path, {"departments": {gid: "critical"}})
    for h, r in matched(answered, "O2"):
        assert r["flow_lpm"] == hand_flow("O2", h[7]), h[0]
    assert answered["unknown_flow_groups"] == []


def test_gas_without_source_is_listed_and_others_calculated(tmp_path):
    model, nets, result = run(S.build(str(tmp_path / "x.dxf"), U, variant="no_source"))
    vac = result["gases"]["VAC"]
    assert vac["status"] == "no_source" and vac["rows"] == [] and vac["source_flow_lpm"] is None
    assert len(vac["unconnected"]) == 6
    assert any(i.startswith("VAC") and "source" in i for i in result["issues"])
    assert result["gases"]["O2"]["status"] == "calculated" and len(result["gases"]["O2"]["rows"]) == 14


def test_ambiguous_label_is_not_used(tmp_path):
    model, nets, result = run(S.build(str(tmp_path / "x.dxf"), U, variant="ambiguous_label"))
    d = {h[0]: r for h, r in matched(result, "O2")}
    for name in ("0 tee 1 to tee 2", "0 tail 2", "0 last"):
        assert (d[name]["label_state"], d[name]["written_mm"], d[name]["size_source"]) == ("ambiguous", None, "estimated"), name
        assert d[name]["used_mm"] == d[name]["computed_mm"]
    assert d["0 box to tee 1"]["label_state"] == "read"


def test_engineer_answer_sets_a_diameter(base, tmp_path):
    _, _, result = base
    rid = {h[0]: r for h, r in matched(result, "O2")}["1 tee 1 to tee 2"]["id"]
    model, nets, answered = run(S.build(str(tmp_path / "x.dxf"), U), {"diameters": {rid: 22}})
    r = next(r for r in answered["gases"]["O2"]["rows"] if r["id"] == rid)
    assert (r["used_mm"], r["size_source"], r["written_mm"]) == (22, "engineer", 12)
    want = PR.segment_drop(PR.system_of("O2", PROJECT), 22, r["design_m"], r["flow_lpm"], project=PROJECT)["drop"]
    assert r["drop"] == pytest.approx(want, abs=1e-4)


# ---------------------------------------------------------------- hand-made networks (no drawing)
def tiny(gas, department, pipes_, units, unit_type="pendant"):
    """pipes_: [(parent node, node, metres)] from node 0 (the source); units: {unit: (node, item)}."""
    nodes = {"0:0": {"sheet": 0, "xy": [0.0, 0.0]}}
    edges, parent = [], {}
    for i, (a, b, m) in enumerate(pipes_, 1):
        nodes["0:%d" % b] = {"sheet": 0, "xy": [float(b), 0.0]}
        parent["0:%d" % b] = "0:%d" % a
        edges.append({"id": "%s-E%05d" % (gas, i), "a": "0:%d" % a, "b": "0:%d" % b, "drawn_m": m, "sheet": 0, "kind": "pipe", "floors": 0,
                      "assumed": False, "note": "", "handle": None, "reached": True, "written_mm": None, "label_state": "none"})
    group = {"id": "G1", "floor": "F", "sheet": 0, "department": department, "department_state": "inferred", "unit_type": unit_type,
             "units": {gas: len({item for _, item in units.values()})}, "unit_sheet": {u: 0 for u in units}}
    net = {"nodes": nodes, "edges": edges, "source": "0:0", "source_name": "plant", "parent": parent, "risers": [], "labels": [],
           "terminals": [{"unit": u, "group": "G1", "item": item, "node": "0:%d" % n, "sheet": 0} for u, (n, item) in sorted(units.items())],
           "virtual": [], "unconnected": [], "isolated": [], "review": []}
    model = {"scale": 1.0, "sheets": [{"id": 0, "name": "F", "floors": [0]}], "groups": [group], "issues": []}
    return model, {gas: net}


def test_agss_is_flow_only():
    model, nets = tiny("AGSS", "theatre", [(0, 1, 10.0), (1, 2, 4.0), (1, 3, 6.0)], {"u1": (2, "box1"), "u2": (3, "box2")})
    result = calc.calculate(model, nets)
    g = result["gases"]["AGSS"]
    assert g["pressure"] is False and g["limit"] is None and g["terminals"] == []
    flows = {r["to_node"]: r["flow_lpm"] for r in g["rows"]}
    assert flows == {"0:1": AP.approved_flow("theatre", "AGSS", 2), "0:2": AP.approved_flow("theatre", "AGSS", 1), "0:3": AP.approved_flow("theatre", "AGSS", 1)}
    assert all(r["drop"] is None and r["drop_computed"] is None for r in g["rows"])
    assert g["source_flow_lpm"] == AP.approved_flow("theatre", "AGSS", 2)


def test_theatres_count_once_per_valve_box():
    # two pendants behind the same theatre valve box are one theatre for the formula (n = theatres)
    model, nets = tiny("O2", "theatre", [(0, 1, 10.0), (1, 2, 4.0), (1, 3, 6.0)], {"u1": (2, "box1"), "u2": (3, "box1")})
    result = calc.calculate(model, nets)
    trunk = next(r for r in result["gases"]["O2"]["rows"] if r["to_node"] == "0:1")
    assert trunk["n"] == 1 and trunk["flow_lpm"] == AP.approved_flow("theatre", "O2", 1)


def test_monotonic_flow_rule_as_in_the_engine():
    # approved surgical-air rule: 875 L/min at four theatres, 700 at five; a section never carries less than one it feeds
    assert AP.approved_flow("theatre", "SA7", 4) > AP.approved_flow("theatre", "SA7", 5)
    pipes_ = [(0, 1, 10.0), (1, 2, 5.0), (1, 3, 5.0)] + [(3, 4 + i, 3.0) for i in range(4)]
    units = {"u0": (2, "box0")}
    units.update({"u%d" % (i + 1): (4 + i, "box%d" % (i + 1)) for i in range(4)})
    model, nets = tiny("SA7", "theatre", pipes_, units)
    result = calc.calculate(model, nets)
    rows = {r["to_node"]: r for r in result["gases"]["SA7"]["rows"]}
    assert rows["0:3"]["n"] == 4 and rows["0:3"]["flow_lpm"] == AP.approved_flow("theatre", "SA7", 4)
    assert rows["0:1"]["n"] == 5 and rows["0:1"]["flow_lpm"] == AP.approved_flow("theatre", "SA7", 4)
    assert "raised" in rows["0:1"]["flow_basis"]
    assert any("not monotonic" in i for i in result["issues"])


def test_department_without_a_formula_for_the_gas_is_unknown_not_zero():
    # the approved rules give no nitrous-oxide formula for a ward
    with pytest.raises(KeyError):
        AP.approved_flow("ward", "N2O", 1)
    model, nets = tiny("N2O", "ward", [(0, 1, 10.0)], {"u1": (1, "u1")}, unit_type="bedhead")
    result = calc.calculate(model, nets)
    r = result["gases"]["N2O"]["rows"][0]
    assert r["flow_lpm"] is None and r["flow_state"] == "unknown" and r["drop"] is None
    assert result["unknown_flow_groups"] == [{"group": "G1", "gas": "N2O", "reason": result["unknown_flow_groups"][0]["reason"]}]
    assert "no approved formula" in result["unknown_flow_groups"][0]["reason"]


# ---------------------------------------------------------------- determinism: independent re-runs
RERUN = """
import json, sys
sys.path[:0] = [%r, %r, %r]
from medgas_takeoff import calc, reader
import synthetic as S
model, nets, answers = S.read_confirmed(sys.argv[1], 0.001)
out = {"model": reader.public(model), "networks": nets, "calc": calc.calculate(model, nets, answers)}
sys.stdout.write(json.dumps(out, sort_keys=True, ensure_ascii=False, default=list))
"""


def test_two_independent_runs_are_identical(tmp_path):
    path = S.build(str(tmp_path / "det.dxf"), U, variant="ambiguous_label")
    script = RERUN % (str(HERE), str(HERE.parent), os.environ.get("MEDGAS_BUNDLE") or str(HERE.parents[1] / "engine"))
    outs = []
    for seed in ("1", "2"):                               # different hash seeds: no result may depend on set order
        env = dict(os.environ, PYTHONHASHSEED=seed)
        p = subprocess.run([sys.executable, "-c", script, path], capture_output=True, text=True, env=env, check=True)
        outs.append(p.stdout)
    assert outs[0] == outs[1]
    parsed = json.loads(outs[0])
    assert len(parsed["calc"]["gases"]["O2"]["rows"]) == 14
