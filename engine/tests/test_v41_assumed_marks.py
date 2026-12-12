"""engine 4.1 (task Z): recurring slips in a marked drawing become ONE assumption per floor, not one fix per block.

Rule 1  a terminal outside every MG-ZONE polygon but within ``zone_snap_m`` of exactly one zone (the next zone at least
        ``zone_snap_margin_ratio`` times farther) is assigned to that zone, state "assumed".
Rule 2  a terminal-unit block on a non-gas layer inside a zone whose own name or labels declare its gases is read with
        those gases, state "assumed". A block that declares no gases stays a fix item.
Both are listed as one confirm-level item per floor and rule (I-ASSUMED), each place marked on MG-CHECK-ASSUMED (grey).
Synthetic inputs only; general rules (no drawing-specific value).
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from types import SimpleNamespace as NS

import ezdxf
import pytest

from medgas_architect.equipment.read import Avsu, Terminal, assign_zones, read_equipment, snap_settings

SAMPLE = Path(__file__).resolve().parents[2] / "app" / "build" / "ci" / "sample-8-outlets.dxf"


def _t(i, xy, floor="F1"):
    x, y = xy
    return Terminal(i, "BHU O2 MA4 VAC", "O2", (x, y), (x - 0.3, y - 0.1, x + 0.3, y + 0.1), None, floor, ["O2", "MA4", "VAC"], "name")


def _two_zones():
    from shapely.geometry import box
    return {"Z1": box(0, 0, 10, 10), "Z2": box(20, 0, 30, 10)}


def _av():
    return [Avsu("A1", "AVSU", (1, 1), (0.8, 0.8, 1.2, 1.2), "F1", None, "x"),
            Avsu("A2", "AVSU", (21, 1), (20.8, 0.8, 21.2, 1.2), "F1", None, "x")]


# ---- rule 1: near a zone ------------------------------------------------------------------------------------------
def test_settings_come_from_config():
    s = snap_settings()
    assert s["zone_snap_m"] == 1.0 and s["zone_snap_margin_ratio"] >= 1.5


def test_terminal_0_6_m_outside_one_zone_is_assigned_to_it_as_assumed():
    t = _t("T1", (10.6, 5))
    z, issues = assign_zones([t], _av(), _two_zones(), f=1.0, snap=snap_settings())
    assert t.zone == "Z1" and "T1" in z["Z1"]["terminals"]
    assert not [i for i in issues if i["kind"] == "no_zone"]
    assert t.assumed and t.assumed["rule"] == "nearest_zone" and t.assumed["distance_m"] == pytest.approx(0.6)


def test_distance_is_measured_in_metres_whatever_the_drawing_unit():
    from shapely.geometry import box
    zones = {"Z1": box(0, 0, 10000, 10000), "Z2": box(20000, 0, 30000, 10000)}       # millimetres
    near, far = _t("N", (10600, 5000)), _t("F", (13000, 5000))
    assign_zones([near, far], [], zones, f=0.001, snap=snap_settings())
    assert near.zone == "Z1" and far.zone is None


def test_terminal_3_m_outside_stays_a_fix():
    t = _t("T1", (13, 5))
    z, issues = assign_zones([t], _av(), _two_zones(), f=1.0, snap=snap_settings())
    assert t.zone is None and not t.assumed and [i["kind"] for i in issues] == ["no_zone"]


def test_terminal_equidistant_between_two_zones_stays_a_fix():
    from shapely.geometry import box
    zones = {"Z1": box(0, 0, 10, 10), "Z2": box(11, 0, 21, 10)}
    t = _t("T1", (10.5, 5))
    z, issues = assign_zones([t], [], zones, f=1.0, snap=snap_settings())
    assert t.zone is None and [i["kind"] for i in issues] == ["no_zone"]
    assert "Z1" in issues[0]["detail"] and "Z2" in issues[0]["detail"]          # the ambiguity is named


def test_without_snap_settings_the_earlier_rule_holds():
    t = _t("T1", (10.6, 5))
    z, issues = assign_zones([t], _av(), _two_zones())
    assert t.zone is None and [i["kind"] for i in issues] == ["no_zone"]


# ---- rule 2: block on a non-gas layer inside a zone ----------------------------------------------------------------
def _read(tmp_path, blocks):
    doc = ezdxf.new("R2018"); msp = doc.modelspace()
    msp.add_lwpolyline([(0, 0), (10, 0), (10, 10), (0, 10)], close=True, dxfattribs={"layer": "MG-ZONE"})
    msp.add_text("Z1", dxfattribs={"layer": "MG-ZONE", "insert": (5, 5)})
    p = tmp_path / "in.dxf"; doc.saveas(p)
    blk = lambda n, layer, x, y, h: NS(name=n, layer=layer, depth=0, handle=h, id=h, bbox=(x - 0.5, y - 0.1, x + 0.5, y + 0.1), obb=None)
    drawing = NS(blocks=[blk(*b) for b in blocks] + [blk("AVSU 3 GASES", "MED-GAS", 1, 1, "HA")])
    floors = [NS(id="F1", name="F1", bbox=(-100, -100, 100, 100), auxiliary=False)]
    return read_equipment(p, drawing, floors, f=1.0)


def test_block_declaring_its_gases_on_a_furniture_layer_inside_a_zone_is_read_as_assumed(tmp_path):
    eq = _read(tmp_path, [("BHU O2 MA4 VAC", "MED-GAS", 2, 2, "H1"), ("BHU O2 MA4 VAC", "A-FURN", 4, 4, "H2")])
    by = {t.id: t for t in eq.terminals}
    assert set(by) == {"H1", "H2"}
    assert by["H2"].gases == ["O2", "MA4", "VAC"] and by["H2"].zone == "Z1"
    assert by["H2"].assumed["rule"] == "non_gas_layer" and by["H2"].assumed["layer"] == "A-FURN"
    assert not by["H1"].assumed
    assert not [i for i in eq.issues if i["kind"] == "terminal_off_gas_layer"]
    assert [a["id"] for a in eq.assumed] == ["H2"]
    assert not eq.ignored.get("terminal symbol on a non-gas layer")              # it was read


def test_block_without_declared_gases_on_a_furniture_layer_stays_a_fix(tmp_path):
    eq = _read(tmp_path, [("BHU O2 MA4 VAC", "MED-GAS", 2, 2, "H1"), ("BHU 3 GASES", "A-FURN", 4, 4, "H2"),
                          ("BED HEAD UNIT", "A-FURN", 6, 6, "H3")])
    assert [t.id for t in eq.terminals] == ["H1"]
    assert sorted(i["id"] for i in eq.issues if i["kind"] == "terminal_off_gas_layer") == ["H2", "H3"]
    assert eq.assumed == []


def test_a_declared_block_stacked_on_a_marked_unit_is_not_read_twice(tmp_path):
    eq = _read(tmp_path, [("BHU O2 MA4 VAC", "MED-GAS", 2, 2, "H1"), ("BHU O2 MA4 VAC", "A-FURN", 2, 2, "H2")])
    assert [t.id for t in eq.terminals] == ["H1"] and [(a["id"], a["rule"], a["read"]) for a in eq.assumed] == [("H2", "duplicate_symbol", False)]


# ---- the check: one item per floor and rule, grey markers -----------------------------------------------------------
def _P(assumed):
    return {"zones": [], "assumed_terminals": assumed}


def test_check_run_lists_one_confirm_item_per_floor_and_rule_with_grey_markers():
    from medgas_architect.validate.invariants import check_run, assumed_items
    from medgas_architect.export.dxf_out import marker_layer
    A = [{"id": f"T{k}", "floor": "F1", "xy": [k, 0], "rule": "nearest_zone", "zone": "Z1", "detail": "0.6 m outside Z1"} for k in range(3)]
    A += [{"id": f"L{k}", "floor": "F1", "xy": [k, 5], "rule": "non_gas_layer", "zone": "Z1", "detail": "layer A-FURN"} for k in range(2)]
    A += [{"id": "M1", "floor": "F2", "xy": [0, 9], "rule": "nearest_zone", "zone": "Z9", "detail": "0.4 m outside Z9"}]
    items, marks = assumed_items(A, 1.0)
    assert [(i["id"], i["level"]) for i in items] == [("I-ASSUMED-ZONE-F1", "confirm"), ("I-ASSUMED-LAYER-F1", "confirm"),
                                                    ("I-ASSUMED-ZONE-F2", "confirm")]
    assert items[0]["message"].startswith("3 terminal(s) on floor F1 assigned to the nearest zone")
    assert len(marks) == 6 and {marker_layer(m) for m in marks} == {"MG-CHECK-ASSUMED"}
    V = {"summary": {"connection_rate": "0/0"}, "demands": []}
    chk = check_run(V, _P(A), NS(floors={}), {}, [], [], 1.0)
    assert [i["id"] for i in chk["items"] if i["code"] == "I-ASSUMED"] == [i["id"] for i in items]
    assert len([m for m in chk["markers"] if m["code"] == "I-ASSUMED"]) == 6


def test_assumed_positions_have_the_state_assumed():
    from medgas_architect.validate.invariants import check_run
    V = {"summary": {"connection_rate": "2/2"}, "demands": [{"demand": "T1", "final": "correctly connected"},
                                                          {"demand": "T2", "final": "correctly connected"}]}
    reg = [{"id": "T1", "floor": "F1", "xy": [0, 0], "status": "confirmed_required"},
           {"id": "T2", "floor": "F1", "xy": [1, 0], "status": "confirmed_required"}]
    A = [{"id": "T2", "floor": "F1", "xy": [1, 0], "rule": "nearest_zone", "zone": "Z1", "detail": "x"}]
    chk = check_run(V, _P(A), NS(floors={}), {}, reg, [], 1.0)
    assert chk["state_counts"] == {"settled": 1, "assumed": 1, "unknown": 0, "failed": 0}


# ---- whole runs on the CI sample ---------------------------------------------------------------------------------
def _sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()[:16]


def _notch(tmp_path):
    """Move the ring's left edge so that the first unit's centre is 0.6 m outside it."""
    doc = ezdxf.readfile(str(SAMPLE))
    msp = doc.modelspace()
    units = sorted((e for e in msp.query("INSERT") if e.dxf.name.startswith("BHU")), key=lambda e: e.dxf.insert.x)
    units[3].dxf.layer = "A-FURN"
    first = units[0]
    from ezdxf import bbox as ezbbox
    bb = ezbbox.extents([first])
    cx = (bb.extmin.x + bb.extmax.x) / 2
    ring = [e for e in msp.query("LWPOLYLINE") if e.dxf.layer == "MG-ZONE"][0]
    pts = [(cx + 0.6 if abs(x - 0.3) < 1e-6 else x, y) for x, y, *_ in ring.get_points()]
    ring.set_points(pts)
    p = tmp_path / "slipped.dxf"
    doc.saveas(str(p))
    return p, first.dxf.handle, units[3].dxf.handle


@pytest.fixture(scope="module")
def slipped_run(tmp_path_factory):
    from medgas_architect.api import run_job
    tmp = tmp_path_factory.mktemp("slipped")
    p, near, furn = _notch(tmp)
    r = run_job(p, tmp / "job", unit="m", mode="auto")
    return r, tmp / "job", near, furn


def test_a_slipped_marked_drawing_routes_every_unit_with_one_item_per_rule(slipped_run):
    r, job, near, furn = slipped_run
    assert r["status"] == "done" and r["outlets"]["marked"] == 8 and r["outlets"]["routed"] == 8
    ids = [x["id"] for x in r["for_engineer"] if x.get("code") == "I-ASSUMED"]
    assert ids == ["I-ASSUMED-ZONE-F1", "I-ASSUMED-LAYER-F1"]
    assert all(x["level"] == "confirm" for x in r["for_engineer"] if x.get("code") == "I-ASSUMED")
    assert not [x for x in r["for_engineer"] if str(x["id"]).startswith(("E-NO_ZONE", "E-TERMINAL_OFF_GAS_LAYER"))]
    assert r["outlets"]["states"]["assumed"] == 2
    doc = ezdxf.readfile(r["files"]["dxf"])
    assert "MG-CHECK-ASSUMED" in doc.layers and doc.layers.get("MG-CHECK-ASSUMED").color == 8
    texts = [t.dxf.text for t in doc.modelspace().query("TEXT") if t.dxf.layer == "MG-CHECK-ASSUMED"]
    assert sorted(texts) == sorted([f"ASSUMED {near}", f"ASSUMED {furn}"])
    from openpyxl import load_workbook
    rows = list(load_workbook(r["files"]["xlsx"])["Items to check"].iter_rows(min_row=2, values_only=True))
    assert sum(1 for row in rows if row[0] == "I-ASSUMED" and row[5] and str(row[5]).startswith("ASSUMED ") and "on layer MG-CHECK-ASSUMED" in str(row[5])) == 2
    eqj = json.loads((job / "equipment.json").read_text())
    assert sorted(a["id"] for a in eqj["assumed"]) == sorted([near, furn])


def test_a_slipped_run_is_deterministic(slipped_run, tmp_path):
    from medgas_architect.api import run_job
    r, job, near, furn = slipped_run
    p, _, _ = _notch(tmp_path)
    r2 = run_job(p, tmp_path / "job", unit="m", mode="auto")
    for f in ("network.json", "calculation.json", "check-items.json", "equipment.json"):
        assert (job / f).read_bytes() == (tmp_path / "job" / f).read_bytes(), f
    assert r["for_engineer"] == r2["for_engineer"]


def test_a_clean_marked_drawing_has_no_assumption_and_the_same_calculation(tmp_path):
    from medgas_architect.api import run_job
    r = run_job(SAMPLE, tmp_path / "job", unit="m", mode="auto")
    assert r["outlets"]["routed"] == r["outlets"]["marked"] == 8
    assert not [x for x in r["for_engineer"] if x.get("code") == "I-ASSUMED"]
    from test_corrected_calcs_sample import assert_marked_calculation
    assert_marked_calculation(tmp_path / "job" / "calculation.json")
    assert _sha(tmp_path / "job" / "network.json") == "46c4d4a6104ca62a"
    assert "MG-CHECK-ASSUMED" not in ezdxf.readfile(r["files"]["dxf"]).layers
    assert json.loads((tmp_path / "job" / "equipment.json").read_text())["assumed"] == []


# ---- attributes, ranking and the engineer's refusal ---------------------------------------------------------------
@pytest.mark.parametrize("attribs,gases", [({"GAS": "O2, VAC"}, ["O2", "VAC"]), ({"غازات": "O2/VAC/MA4"}, ["O2", "MA4", "VAC"]),
                                           ({"O2": "1", "VAC": "2", "N2O": "0"}, ["O2", "VAC"]), ({"ROOM": "ICU 3"}, []),
                                           ({"NOTE": "oxygen and vacuum outlets"}, [])])
def test_gases_declared_by_attributes(attribs, gases):
    from medgas_architect.equipment import vocab
    assert vocab.gases_of_attributes(attribs) == gases


def _read_attr(tmp_path, blocks, **kw):
    doc = ezdxf.new("R2018"); msp = doc.modelspace()
    msp.add_lwpolyline([(0, 0), (10, 0), (10, 10), (0, 10)], close=True, dxfattribs={"layer": "MG-ZONE"})
    msp.add_text("Z1", dxfattribs={"layer": "MG-ZONE", "insert": (5, 5)})
    p = tmp_path / "in.dxf"; doc.saveas(p)
    blk = lambda n, layer, x, y, h, at: NS(name=n, layer=layer, depth=0, handle=h, id=h, bbox=(x - 0.5, y - 0.1, x + 0.5, y + 0.1), obb=None, attribs=at)
    drawing = NS(blocks=[blk(*b) for b in blocks] + [blk("AVSU 3 GASES", "MED-GAS", 1, 1, "HA", {})])
    floors = [NS(id="F1", name="F1", bbox=(-100, -100, 100, 100), auxiliary=False)]
    return read_equipment(p, drawing, floors, f=1.0, **kw)


def test_a_block_named_in_another_language_with_gas_attributes_only_is_listed_not_read(tmp_path):
    """review I-1: attributes alone do not make an outlet (a room tag lists services the same way)."""
    eq = _read_attr(tmp_path, [("سرير-٣", "أثاث", 4, 4, "H1", {"غازات": "O2, VAC"})])
    assert eq.terminals == [] and [(a["id"], a["rule"], a["read"]) for a in eq.assumed] == [("H1", "service_block", False)]


def test_a_terminal_like_block_takes_its_gases_from_its_attributes(tmp_path):
    eq = _read_attr(tmp_path, [("WALL OUTLET", "أثاث", 4, 4, "H1", {"غازات": "O2, VAC"})])
    (t,) = eq.terminals
    assert t.gases == ["O2", "VAC"] and t.gas_basis == "block attributes" and t.assumed["rule"] == "non_gas_layer"


def test_name_against_attributes_is_shown_on_a_gas_layer_and_not_assumed_off_it(tmp_path):
    eq = _read_attr(tmp_path, [("BHU O2 VAC", "MED-GAS", 2, 2, "H1", {"GAS": "O2, N2O"}),
                               ("BHU O2 VAC", "A-FURN", 6, 6, "H2", {"GAS": "O2, N2O"})])
    assert [t.id for t in eq.terminals] == ["H1"] and "CONFLICT" in eq.terminals[0].gas_basis
    assert [i["id"] for i in eq.issues if i["kind"] == "gas_name_vs_labels"] == ["H1"]
    (off,) = [i for i in eq.issues if i["kind"] == "terminal_off_gas_layer"]
    assert off["id"] == "H2" and "disagree" in off["detail"]


def test_a_declined_rule_leaves_the_units_out_and_lists_them(tmp_path):
    """review I-3: declining a rule leaves its units out of the run, listed; it does not bring back a fix item."""
    eq = _read_attr(tmp_path, [("BHU O2 MA4 VAC", "A-FURN", 4, 4, "H2", {})], assumptions_off=("non_gas_layer",))
    assert eq.terminals == [] and [(a["id"], a["read"], a["declined"]) for a in eq.assumed] == [("H2", False, True)]
    assert not [i for i in eq.issues if i["kind"] == "terminal_off_gas_layer"]


def _square(cx, cy, half, ang):
    import math
    c, s = math.cos(math.radians(ang)), math.sin(math.radians(ang))
    return [(cx + c * u - s * v, cy + s * u + c * v) for u, v in ((-half, -half), (half, -half), (half, half), (-half, half))]


def test_a_terminal_between_two_turned_zones_in_millimetres_is_not_guessed():
    from shapely.geometry import Polygon
    z1 = Polygon([(x * 1000, y * 1000) for x, y in _square(0, 0, 2, 30)])
    z2 = Polygon([(x * 1000, y * 1000) for x, y in _square(5.2, 0, 2, 30)])
    mid = ((z1.centroid.x + z2.centroid.x) / 2, (z1.centroid.y + z2.centroid.y) / 2)
    t = _t("T", mid)
    z, issues = assign_zones([t], [], {"Z1": z1, "Z2": z2}, f=0.001, snap=snap_settings())
    assert t.zone is None and issues[0]["kind"] == "no_zone" and "not clearly nearer" in issues[0]["detail"]
