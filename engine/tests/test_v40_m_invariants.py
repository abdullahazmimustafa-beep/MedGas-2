"""engine 4.0, task M: the run is never silently wrong.

At the end of every draw run the engine checks four invariants on its own outputs and turns every breach into an
item for the engineer ({code, level, gas, floor, where_m, message}, plus the id/question/note every for_engineer item
has). Items with a place are drawn on the output DXF (layer MG-CHECK), never on the input drawing. Every position
carries a state (settled | assumed | unknown | failed). The checks are general: nothing here names a drawing.

  I-OUTLETS   routed + listed not routed == planned; every outlet not routed has an id, floor, position and reason
  I-ENVELOPE  no pipe point outside the building envelope (the validator's own test)
  I-PRESSURE  every gas within its pressure-drop limit, or an item names gas, worst terminal, drop and limit;
              a section without a table value ("not calculated") is an item too
  I-ANSWERS   no question card about a subject already answered (cards vs the answers file's signatures)

All drawings are synthetic (tests/synthetic.py) or the CI sample.
"""
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace as NS

import ezdxf
import pytest

from synthetic import make_floor
from medgas_architect.validate import invariants as INV

SAMPLE = Path(__file__).resolve().parents[2] / "app" / "build" / "ci" / "sample-8-outlets.dxf"
FIELDS = {"id", "question", "note", "code", "level", "gas", "floor", "where_m", "message"}


def _reg(i, xy, status="confirmed_required", floor="F1"):
    return {"id": i, "floor": floor, "xy": list(xy), "status": status}


def _V(finals, planned=None, violations=None, by_type=None):
    dem = [{"demand": d, "final": f, "detail": f} for d, f in finals]
    ok = sum(1 for _, f in finals if f == "correctly connected")
    n = planned if planned is not None else sum(1 for _, f in finals if f != "awaiting engineering clarification")
    return {"summary": {"connection_rate": f"{ok}/{n}", "planned_demands (denominator)": n, "correctly_connected": ok,
                        "violations_by_type": by_type or {}, "constraint_violations (segments)": len(violations or [])},
            "demands": dem, "violations": violations or []}


FLOORS = [{"id": "F1", "bbox": (0, 0, 100, 100)}, {"id": "F2", "bbox": (200, 0, 300, 100)}]
NET = NS(floors={"F1": {"edges": [], "failures": []}})


# ---- I-OUTLETS -----------------------------------------------------------------------------------------------------
def test_outlets_clean_run_has_no_item():
    V = _V([("D1", "correctly connected"), ("D2", "awaiting engineering clarification")])
    reg = [_reg("D1", (10, 10)), _reg("D2", (20, 10), "ambiguous")]
    out = INV.check_run(V, {"zones": [{"floor": "F1", "demands": ["D1"]}]}, NET, {"gases": {}}, reg, FLOORS, 1.0)
    assert [i for i in out["items"] if i["code"] == "I-OUTLETS"] == []


def test_outlets_not_accounted_for_is_an_item():
    # the summary says 3 planned, but only 2 outlets are routed or listed: one is lost silently
    V = _V([("D1", "correctly connected"), ("D2", "unconnected")], planned=3)
    reg = [_reg("D1", (10, 10)), _reg("D2", (20, 10))]
    out = INV.check_run(V, {"zones": [{"floor": "F1", "demands": ["D1", "D2"]}]}, NET, {"gases": {}}, reg, FLOORS, 1.0)
    it = [i for i in out["items"] if i["code"] == "I-OUTLETS"]
    assert len(it) == 1 and it[0]["level"] == "fix" and FIELDS <= set(it[0])
    assert "routed 1 + listed not routed 1" in it[0]["message"] and "3" in it[0]["message"]


def test_every_outlet_not_routed_has_id_floor_position_and_reason():
    V = _V([("D1", "correctly connected"), ("D2", "invalid connection"), ("D3", "unconnected")])
    reg = [_reg("D1", (10, 10)), _reg("D2", (20.4, 10)), _reg("D3", (30, 10))]
    out = INV.check_run(V, {"zones": [{"floor": "F1", "demands": ["D1", "D2", "D3"]}]}, NET, {"gases": {}}, reg, FLOORS, 0.01)
    nr = out["not_routed"]
    assert [x["id"] for x in nr] == ["D2", "D3"]
    assert nr[0]["floor"] == "F1" and nr[0]["reason"] and nr[0]["where_m"] == [0.2, 0.1]   # drawing units x f = metres
    assert not [i for i in out["items"] if i["code"] == "I-OUTLETS"]


def test_an_outlet_not_routed_without_a_position_is_an_item():
    V = _V([("D9", "unconnected")])
    out = INV.check_run(V, {"zones": [{"floor": "F1", "demands": ["D9"]}]}, NET, {"gases": {}}, [], FLOORS, 1.0)
    it = [i for i in out["items"] if i["code"] == "I-OUTLETS"]
    assert len(it) == 1 and "D9" in it[0]["message"] and "position" in it[0]["message"]


# ---- I-ENVELOPE ----------------------------------------------------------------------------------------------------
def test_pipe_outside_the_envelope_is_an_item_per_connected_run():
    viol = [{"gas": "VAC", "from_m": (1.0, 1.0), "to_m": (2.0, 1.0), "violation": "outside the building envelope"},
            {"gas": "VAC", "from_m": (2.0, 1.0), "to_m": (2.0, 3.0), "violation": "outside the building envelope"},
            {"gas": "O2", "from_m": (250.0, 5.0), "to_m": (251.0, 5.0), "violation": "outside the building envelope"},
            {"gas": "O2", "from_m": (5.0, 5.0), "to_m": (6.0, 5.0), "violation": "crosses structure (column/concrete)"}]
    V = _V([("D1", "correctly connected")], violations=viol)
    out = INV.check_run(V, {"zones": []}, NET, {"gases": {}}, [_reg("D1", (1, 1))], FLOORS, 1.0)
    it = [i for i in out["items"] if i["code"] == "I-ENVELOPE"]
    assert [(i["gas"], i["floor"]) for i in it] == [("O2", "F2"), ("VAC", "F1")]
    assert all(i["level"] == "fix" and FIELDS <= set(i) and i["where_m"] for i in it)
    assert "3.00 m" in it[1]["message"] and "2 segment" in it[1]["message"]


def test_no_envelope_item_when_no_pipe_leaves_the_building():
    V = _V([("D1", "correctly connected")])
    out = INV.check_run(V, {"zones": []}, NET, {"gases": {}}, [_reg("D1", (1, 1))], FLOORS, 1.0)
    assert not [i for i in out["items"] if i["code"] == "I-ENVELOPE"]


def test_envelope_offenders_beyond_the_listed_ones_are_said():
    viol = [{"gas": "VAC", "from_m": (1.0, 1.0), "to_m": (2.0, 1.0), "violation": "outside the building envelope"}]
    V = _V([("D1", "correctly connected")], violations=viol, by_type={"outside the building envelope": 7})
    out = INV.check_run(V, {"zones": []}, NET, {"gases": {}}, [_reg("D1", (1, 1))], FLOORS, 1.0)
    it = [i for i in out["items"] if i["code"] == "I-ENVELOPE"]
    assert len(it) == 2 and any("6 further" in i["message"] and i["where_m"] is None for i in it)


# ---- I-PRESSURE ----------------------------------------------------------------------------------------------------
def _gas(total, limit, rows=None, fails=None, pressure=True, terminal="D2"):
    g = {"pressure": pressure, "limit": limit, "unit": "mmHg", "rows": rows or [],
         "terminals": [{"demand": terminal, "total": total}], "worst_path": {"demand": terminal, "total": total, "length_m": 80.0}}
    if fails:
        g["sizing_failures"] = fails
    return g


def test_a_gas_over_its_limit_is_an_item_naming_gas_terminal_drop_and_limit():
    C = {"gases": {"VAC": _gas(61.2, 50, fails=["VAC-S7: largest table diameter still insufficient"]), "O2": _gas(1.0, 3)}}
    V = _V([("D2", "correctly connected")])
    out = INV.check_run(V, {"zones": []}, NET, C, [_reg("D2", (40, 20))], FLOORS, 0.5)
    it = [i for i in out["items"] if i["code"] == "I-PRESSURE"]
    assert len(it) == 1 and it[0]["gas"] == "VAC" and it[0]["level"] == "fix" and FIELDS <= set(it[0])
    assert "D2" in it[0]["message"] and "61.2" in it[0]["message"] and "50" in it[0]["message"] and "VAC-S7" in it[0]["message"]
    assert it[0]["where_m"] == [20.0, 10.0] and it[0]["floor"] == "F1"


def test_a_gas_over_its_limit_names_the_sections_of_its_worst_path_that_could_still_grow():
    """The sizing's own claim is not trusted: sections of the worst path below the largest diameter the gas uses are named."""
    rows = [{"id": "VAC-S1", "drop": 30.0, "diameter_mm": 108}, {"id": "VAC-S2", "drop": 20.0, "diameter_mm": 108},
            {"id": "VAC-S3", "drop": 0.1, "diameter_mm": 76}]
    g = _gas(50.1, 50, rows=rows, fails=["VAC-S1: largest table diameter still insufficient"])
    g["worst_path"]["rows"] = ["VAC-S1", "VAC-S2", "VAC-S3"]
    out = INV.check_run(_V([("D2", "correctly connected")]), {"zones": []}, NET, {"gases": {"VAC": g}}, [_reg("D2", (4, 2))], FLOORS, 1.0)
    it = [i for i in out["items"] if i["code"] == "I-PRESSURE"]
    assert len(it) == 1 and "VAC-S3 (76 mm)" in it[0]["message"] and "VAC-S2 (" not in it[0]["message"]


def test_a_section_without_a_table_value_is_a_not_calculated_item():
    rows = [{"id": "VAC-S1", "drop": None, "floor": "F1", "_mid": ("F1", (30.0, 40.0))}, {"id": "VAC-S2", "drop": 0.2, "floor": "F1"}]
    C = {"gases": {"VAC": _gas(None, 50, rows=rows)}}
    out = INV.check_run(_V([("D2", "correctly connected")]), {"zones": []}, NET, C, [_reg("D2", (40, 20))], FLOORS, 1.0)
    it = [i for i in out["items"] if i["code"] == "I-PRESSURE"]
    assert len(it) == 1 and "not calculated" in it[0]["message"] and "VAC-S1" in it[0]["message"]
    assert it[0]["where_m"] == [30.0, 40.0]


def test_gases_within_limit_and_flow_only_gases_give_no_item():
    C = {"gases": {"O2": _gas(1.0, 3), "AGSS": _gas(None, None, pressure=False)}}
    out = INV.check_run(_V([("D2", "correctly connected")]), {"zones": []}, NET, C, [_reg("D2", (40, 20))], FLOORS, 1.0)
    assert not [i for i in out["items"] if i["code"] == "I-PRESSURE"]


# ---- states --------------------------------------------------------------------------------------------------------
def test_every_position_has_a_state_and_unknown_is_not_zero():
    V = _V([("D1", "correctly connected"), ("D2", "correctly connected"), ("D3", "unconnected"),
            ("D4", "awaiting engineering clarification"), ("D5", "awaiting engineering clarification")])
    reg = [_reg("D1", (1, 1)), _reg("D2", (2, 1), "proposed"), _reg("D3", (3, 1)), _reg("D4", (4, 1), "ambiguous"),
           _reg("D5", (5, 1), "excluded")]
    out = INV.check_run(V, {"zones": [{"floor": "F1", "demands": ["D1", "D2", "D3"]}]}, NET, {"gases": {}}, reg, FLOORS, 1.0)
    st = {x["id"]: x["state"] for x in out["positions"]}
    assert st == {"D1": "settled", "D2": "assumed", "D3": "failed", "D4": "unknown", "D5": "settled"}
    assert out["state_counts"] == {"settled": 2, "assumed": 1, "unknown": 1, "failed": 1}
    clean = INV.check_run(_V([("D1", "correctly connected")]), {"zones": []}, NET, {"gases": {}}, [_reg("D1", (1, 1))], FLOORS, 1.0)
    assert clean["state_counts"] == {"settled": 1, "assumed": 0, "unknown": 0, "failed": 0}


def test_the_check_is_deterministic():
    viol = [{"gas": g, "from_m": (float(i), 1.0), "to_m": (float(i) + 0.5, 1.0), "violation": "outside the building envelope"}
            for i, g in enumerate(["VAC", "O2", "MA4", "VAC"])]
    V = _V([("D1", "correctly connected"), ("D3", "unconnected")], violations=viol)
    reg = [_reg("D1", (1, 1)), _reg("D3", (3, 1))]
    a = INV.check_run(V, {"zones": [{"floor": "F1", "demands": ["D1", "D3"]}]}, NET, {"gases": {"VAC": _gas(70, 50)}}, reg, FLOORS, 1.0)
    b = INV.check_run(V, {"zones": [{"floor": "F1", "demands": ["D3", "D1"]}]}, NET, {"gases": {"VAC": _gas(70, 50)}}, list(reversed(reg)), FLOORS, 1.0)
    assert json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True)


# ---- I-ANSWERS -----------------------------------------------------------------------------------------------------
def _sig(cx, cy, label="", floor="GROUND"):
    return {"floor_name": floor, "centroid_m": [cx, cy], "label": label}


def test_a_card_about_an_answered_subject_is_an_item():
    cards = [{"id": "c1", "kind": "symbol_role", "floor": None, "subjects": [{"key": "XQ17", "family": "XQ17"}]},
             {"id": "c2", "kind": "room_kind_label", "floor": None, "subjects": [{"key": "ZORVEX", "label": "Zorvex"}]},
             {"id": "c3", "kind": "room_kind_unnamed", "floor": "F1",
              "subjects": [{"key": "F1|R4", "floor": "F1", "region": "R4", "signature": _sig(12.3, 4.5)},
                           {"key": "F1|R9", "floor": "F1", "region": "R9", "signature": _sig(40.0, 4.5)}]}]
    answers = {"symbols": {"XQ17": "bed"}, "labels": {"zorvex": "ward"},
               "regions": [{"floor": "F1", "region": "R4", "kind": "ward", "by": "agent", "signature": _sig(12.6, 4.4)}]}
    it = INV.check_answers(cards, answers)
    assert [i["id"] for i in it] == ["I-ANSWERS-c1-XQ17", "I-ANSWERS-c2-ZORVEX", "I-ANSWERS-c3-F1|R4"]
    assert all(i["level"] == "confirm" and FIELDS <= set(i) for i in it)
    assert it[2]["where_m"] == [12.3, 4.5] and "agent" in it[2]["message"]


def test_cards_about_unanswered_subjects_give_no_item():
    cards = [{"id": "c3", "kind": "room_kind_unnamed", "floor": "F1",
              "subjects": [{"key": "F1|R4", "floor": "F1", "region": "R4", "signature": _sig(12.3, 4.5)}]}]
    answers = {"regions": [{"floor": "F1", "region": "R4", "kind": "ward", "signature": _sig(13.3, 4.5)}]}   # 1 m away: another room
    assert INV.check_answers(cards, answers) == [] and INV.check_answers(cards, None) == []


# ---- the run: job-result, workbook and MG-CHECK markers -------------------------------------------------------------
def _job(tmp_path, spec, monkeypatch=None, limits=None, **kw):
    from medgas_architect.api import run_job
    p = tmp_path / "floor.dxf"
    truth = make_floor(str(p), spec)
    # These tests isolate wall markers and a forced pressure failure. Supply
    # the fixture's real source so a missing plant is not another open check.
    kw.setdefault("project", {"source": {"floor": "F1", "xy": list(truth["source"])}})
    if limits is not None:
        from medgas_architect.calc import calculate as CC
        real = CC.AP.approved_project

        def tight():
            pr = real()
            for g, v in limits.items():
                pr["path_loss_limits"][g] = dict(pr["path_loss_limits"][g], value=v)
            return pr
        monkeypatch.setattr(CC.AP, "approved_project", tight)
    before = p.read_bytes()
    r = run_job(p, tmp_path / "run", unit=spec.get("unit", "m"), mode="auto-planned", **kw)
    assert p.read_bytes() == before                      # the input drawing is never modified
    return r


MARK_LAYERS = ("MG-CHECK", "MG-CHECK-WALL", "MG-CHECK-OPEN", "MG-CHECK-ENVELOPE")    # fix-wave re-review N1


def _markers(dxf, layers=MARK_LAYERS):
    """(circles, texts, any marker layer present) over the marker layers; MG-CHECK-FAIL (rule book) is not one."""
    doc = ezdxf.readfile(str(dxf))
    msp = doc.modelspace()
    return ([(round(c.dxf.center.x, 6), round(c.dxf.center.y, 6), round(c.dxf.radius, 6)) for c in msp.query("CIRCLE") if c.dxf.layer in layers],
            [t.dxf.text for t in msp.query("TEXT") if t.dxf.layer in layers], any(l in doc.layers for l in layers))


def _check_markers(tmp_path):
    return json.loads((tmp_path / "run" / "check-items.json").read_text(encoding="utf-8")).get("markers") or []


def test_a_clean_run_has_no_breach_item_and_marks_only_its_wall_crossings(tmp_path):
    """fix wave (Task 7t F2): partition crossings that need the engineer's authorisation are no longer silent; on a
    clean synthetic floor they are the only items (one per floor) and the only markers (one per crossing)."""
    r = _job(tmp_path, {"rooms_per_side": 3})
    assert r["status"] == "done"
    assert [x["code"] for x in r["for_engineer"] if str(x["id"]).startswith("I-")] == ["I-WALLS"]
    assert r["outlets"]["states"]["failed"] == 0 and set(r["outlets"]["states"]) == {"settled", "assumed", "unknown", "failed"}
    n = len(r["for_engineer"]) + len(r["outlets"]["not_routed"])
    assert r["message"].startswith(f"Done with {n} items to check")
    circles, texts, layer = _markers(r["files"]["dxf"])
    marks = _check_markers(tmp_path)
    assert layer and len(circles) == len(texts) == len(marks) > 0 and set(texts) == {"WALL"}
    # re-review N1: the wall crossings to authorise are on their own muted layer; MG-CHECK (action) stays empty
    assert _markers(r["files"]["dxf"], ("MG-CHECK-WALL",))[1] == texts and not _markers(r["files"]["dxf"], ("MG-CHECK",))[2]
    doc = json.loads((tmp_path / "run" / "check-items.json").read_text(encoding="utf-8"))
    assert [i["code"] for i in doc["items"]] == ["I-WALLS"] and doc["state_counts"] == r["outlets"]["states"]
    from openpyxl import load_workbook
    assert "Items to check" in load_workbook(r["files"]["xlsx"]).sheetnames


def test_a_pressure_breach_reaches_the_engineer_on_the_drawing_and_in_the_workbook(tmp_path, monkeypatch):
    r = _job(tmp_path, {"rooms_per_side": 3, "unit": "mm"}, monkeypatch, limits={"VAC": -1.0})
    assert r["status"] == "done" and r["pressure_within_limit"]["VAC"] is False
    it = [x for x in r["for_engineer"] if x.get("code") == "I-PRESSURE"]
    assert len(it) == 1 and it[0]["gas"] == "VAC" and FIELDS <= set(it[0]) and it[0]["where_m"]
    n = len(r["for_engineer"]) + len(r["outlets"]["not_routed"])
    assert r["message"].startswith(f"Done with {n} items to check")
    located = [x for x in r["for_engineer"] if x.get("where_m")] + [x for x in r["outlets"]["not_routed"] if x.get("where_m")]
    circles, texts, layer = _markers(r["files"]["dxf"])
    assert layer and len(circles) == len(located) + len(_check_markers(tmp_path)) == len(texts)
    x, y = it[0]["where_m"]
    assert any(abs(c[0] / 1000 - x) < 1e-6 and abs(c[1] / 1000 - y) < 1e-6 and abs(c[2] - 500) < 1e-6 for c in circles)   # r = 0.5 m in mm
    assert "I-PRESSURE" in texts
    from openpyxl import load_workbook
    ws = load_workbook(r["files"]["xlsx"])["Items to check"]
    assert any(row[0] == "I-PRESSURE" for row in ws.iter_rows(min_row=2, values_only=True))


def test_same_inputs_twice_give_identical_outputs_and_items(tmp_path, monkeypatch):
    spec = {"rooms_per_side": 3, "rotate_deg": 27, "offset": (40.0, -10.0)}
    (tmp_path / "a").mkdir(); (tmp_path / "b").mkdir()
    a = _job(tmp_path / "a", spec, monkeypatch, limits={"VAC": -1.0})
    b = _job(tmp_path / "b", spec, monkeypatch, limits={"VAC": -1.0})
    for f in ("network.json", "calculation.json", "check-items.json"):
        assert (tmp_path / "a" / "run" / f).read_bytes() == (tmp_path / "b" / "run" / f).read_bytes(), f
    assert a["for_engineer"] == b["for_engineer"] and a["outlets"] == b["outlets"]


# ---- equipment mode: clean marked drawings are unchanged ------------------------------------------------------------
def _sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()[:16]


def test_a_clean_marked_drawing_keeps_its_calculation_and_lists_only_its_wall_crossings(tmp_path):
    from medgas_architect.api import run_job
    before = SAMPLE.read_bytes()
    r = run_job(SAMPLE, tmp_path / "job", unit="m", mode="auto")
    assert SAMPLE.read_bytes() == before
    assert r["mode"] == "equipment" and r["outlets"]["routed"] == r["outlets"]["marked"] == 8
    assert _sha(tmp_path / "job" / "network.json") == "46c4d4a6104ca62a"
    from test_corrected_calcs_sample import assert_marked_calculation
    assert_marked_calculation(tmp_path / "job" / "calculation.json")
    # fix wave (Task 7t F2): the sample's partition crossings needing authorisation are now one item and one marker
    # each; the network hash remains fixed and terminal drops are checked per path
    assert [x["code"] for x in r["for_engineer"] if str(x["id"]).startswith("I-")] == ["I-WALLS"]
    assert r["outlets"]["states"] == {"settled": 8, "assumed": 0, "unknown": 0, "failed": 0}
    circles, texts, layer = _markers(r["files"]["dxf"])
    assert layer and set(texts) == {"WALL"} and len(texts) == len(json.loads((tmp_path / "job" / "check-items.json").read_text())["markers"])


# ---- a shaft label kept against other evidence is visible (not silently decided) -----------------------------------
@pytest.mark.parametrize("other", ["LOBBY", "WARD 9"])
def test_a_small_room_kept_as_a_shaft_against_other_evidence_is_listed(other):
    """The rule keeps a small room with a shaft label a shaft (routing unchanged); when the room also carries another
    kind's text, that decision is listed for the engineer (P-SHAFTLABEL) instead of being taken silently."""
    from helpers import understand_spec
    from medgas_architect.understand import rooms as RM
    spec = {"rooms_per_side": 4, "room_w": 4.0, "room_d": 4.0, "room_labels": {"0,0": other}, "extra_texts": [("SHAFT", 2.0, 1.0)]}
    _, S, _ = understand_spec(spec)
    sp = next(iter(S["spaces"].values()))
    reg = sp.region_at(*[v / 1.0 for v in (2.0, 1.5)])
    assert reg.kind == "shaft"
    items = RM.shaft_label_items(S["spaces"], S["f"])
    assert len(items) == 1 and reg.id in items[0]["id"] and other.split()[0] in items[0]["proposal"]
    assert "kept as a shaft" in items[0]["decision"]
    # review I3: a local item carries its place (region centroid in metres) and floor
    assert items[0]["floor"] == reg.floor and items[0]["where_m"] == [round(reg.centroid[0] * S["f"], 2), round(reg.centroid[1] * S["f"], 2)]


def test_a_shaft_label_item_is_marked_on_the_output_drawing(tmp_path):
    """review I3: P-SHAFTLABEL items reach job-result with where_m and get one MG-CHECK marker each (drawing in cm)."""
    r = _job(tmp_path, {"rooms_per_side": 4, "room_w": 4.0, "room_d": 4.0, "unit": "cm", "room_labels": {"0,0": "LOBBY"},
                        "extra_texts": [("SHAFT", 2.0, 1.0)]})
    sh = [x for x in r["for_engineer"] if x["id"].startswith("P-SHAFTLABEL")]
    assert len(sh) == 1 and sh[0]["where_m"] and sh[0]["floor"]
    circles, texts, layer = _markers(r["files"]["dxf"])
    assert layer and texts.count("P-SHAFTLABEL") == 1
    x, y = sh[0]["where_m"]
    assert any(abs(c[0] / 100 - x) < 1e-6 and abs(c[1] / 100 - y) < 1e-6 and abs(c[2] - 50) < 1e-6 for c in circles)
    located = [x for x in r["for_engineer"] if x.get("where_m")] + [x for x in r["outlets"]["not_routed"] if x.get("where_m")]
    assert len(circles) == len(texts) == len(located) + len(_check_markers(tmp_path))


def test_markers_written_again_replace_the_earlier_ones(tmp_path):
    """review M4: a resumed run rewrites the MG-CHECK markers instead of adding a second set."""
    from medgas_architect.export.dxf_out import add_check_markers
    p = tmp_path / "out.dxf"
    ezdxf.new().saveas(str(p))
    chk = {"items": [{"code": "I-PRESSURE", "where_m": [1.0, 2.0]}], "not_routed": [{"id": "D1", "where_m": [3.0, 4.0]}]}
    add_check_markers(p, chk, 1.0, clear=True)
    add_check_markers(p, chk, 1.0, clear=True)
    assert len(_markers(p)[0]) == 2
    add_check_markers(p, {"items": [], "not_routed": []}, 1.0, clear=True)
    assert _markers(p)[0] == []


def test_a_small_room_with_only_a_shaft_label_is_not_listed():
    from helpers import understand_spec
    from medgas_architect.understand import rooms as RM
    spec = {"rooms_per_side": 4, "room_w": 4.0, "room_d": 4.0, "room_labels": {"0,0": None}, "extra_texts": [("SHAFT", 2.0, 1.0)]}
    _, S, _ = understand_spec(spec)
    assert RM.shaft_label_items(S["spaces"], S["f"]) == []
