"""Regression tests derived from independently specified networks, metres unless stated."""
import json

import ezdxf
import openpyxl
import pytest

from medgas_takeoff import api, calc, answers
from test_calc import tiny
from synthetic import read_confirmed


def plan(tmp_path, mode="", shift=None):
    d = ezdxf.new("R2010", units=ezdxf.units.M)
    m = d.modelspace()
    for name in ("O2-12", "O2-15", "O2-22", "WALL"):
        d.layers.add(name, color=4 if name == "WALL" else 3)
    for name in ("PLANT", "BHU", "PENDANT", "AVSU"):
        b = d.blocks.new(name)
        b.add_lwpolyline([(-.2, -.2), (.2, -.2), (.2, .2), (-.2, .2)], close=True)

    def pipe(a, b, mm):
        m.add_line(a, b, dxfattribs={"layer": "O2-%d" % mm})

    def text(label, p):
        m.add_text(label, dxfattribs={"height": .2}).set_placement(p)

    def floor(x, a, b, top, bottom):
        text("GROUND FLOOR PLAN" if not x else "FIRST FLOOR PLAN", (x + 2, -11))
        emergency = mode == "worst"
        pipe((x, 0), (x + a, 0), 12 if emergency else 22)
        m.add_blockref("AVSU", (x + a + .2, 0))
        pipe((x + a + .4, 0), (x + b, 0), 12 if emergency else 15)
        for y in (top, -bottom):
            pipe((x + b, 0), (x + b, y), 22 if emergency and y < 0 else 12)
            m.add_blockref("PENDANT" if mode == "mixed" and y < 0 else "BHU", (x + b, y))
            text("EMERGENCY" if emergency else "ICU", (x + b - 1, y + 1))

    m.add_blockref("PLANT", (0, 0))
    floor(0, *((54, 106.4, 52, 60) if mode == "worst" else (12, 30, 10, 8)))
    if mode == "ends":
        for x in (20, 20.9):
            pipe((x, 0), (x, 5), 15)
    if mode == "ambiguous":
        pipe((20, 0), (20, 1), 15)
        pipe((20, 1), (28, 1), 15)
        m.add_blockref("BHU", (28, 1))
        text("O2 28 mm", (24, .4))
    if shift is not None:
        floor(80, 12, 30, 10, 8)
        for x, dx in ((0, 0), (80, shift)):
            m.add_lwpolyline([(x - 3, -12), (x + 40, -12), (x + 40, 14), (x - 3, 14)],
                             close=True, dxfattribs={"layer": "WALL"})
            rx = x + 6 + dx
            pipe((rx, 0), (rx, -6), 22)
            m.add_circle((rx, -6), .05, dxfattribs={"layer": "O2-22"})
    path = tmp_path / "network.dxf"
    d.saveas(path)
    return path


def run(tmp_path, path, extra=None, **kwargs):
    doc = {"format": answers.FORMAT, "answers": {"layer_gas|O2-%d" % i: {
        "targets": ["O2-%d" % i], "value": {"gas": "O2", "diameter_mm": i}
    } for i in [12, 15, 22]}}
    doc["answers"].update(extra or {})
    a = tmp_path / "answers.json"
    a.write_text(json.dumps(doc))
    folder = tmp_path / ("next" if extra else "initial")
    api.run_takeoff(path, folder, 1., answers_file=a, **kwargs)
    return (json.loads((folder / "takeoff.json").read_text()),
            json.loads((folder / "questions.json").read_text())["questions"], folder)


def test_shorter_failed_path_reaches_workbook(tmp_path):
    obj, _, out = run(tmp_path, plan(tmp_path, "worst"))
    gas = obj["calc"]["gases"]["O2"]
    assert gas["index_path"]["total"] == pytest.approx(2.1078)
    assert gas["worst_path"]["total"] == pytest.approx(3.0811)
    book = openpyxl.load_workbook(out / "network - calculation.xlsx")
    assert book["Summary"]["L6"].value == "over limit"
    assert "over limit" in book["Pressure O2"]["A2"].value
    assert "over limit" in str(list(book["Items to check"].values))
    assert obj["calc"]["summary"]["paths_over_limit"] == 1


def test_decisions_use_unrounded_values():
    model, nets = tiny("O2", "critical", [(0, 1, 10.004)], {"A": (1, "A")})
    g = calc.calculate(model, nets)["gases"]["O2"]
    assert g["rows"][0]["design_m"] == 12
    # 10, 83, 71 design metres with the A2 table give 3.00000415139 psi.
    model, nets = tiny("O2", "emergency", [(0, 1, 8.64), (1, 2, 75), (2, 3, 61.82), (2, 4, 70)],
                       {"A": (3, "A"), "B": (4, "B")}, unit_type="bedhead")
    for e in nets["O2"]["edges"]:
        e.update(written_mm=12, label_state="read")
    nets["O2"]["edges"][1]["kind"] = "box"
    first = calc.calculate(model, nets)["gases"]["O2"]["terminals"][0]
    assert first["total"] > 3 and first["within_limit"] is False


def test_registered_xy_is_required(tmp_path):
    for shift in (0, 3):
        model, nets, _ = read_confirmed(str(plan(tmp_path, shift=shift)), 1.)
        g = calc.calculate(model, nets)["gases"]["O2"]
        assert len(nets["O2"]["risers"]) == (0 if shift else 1)
        if shift:
            assert len(g["unconnected"]) == 2
            assert all(t["within_limit"] is None for t in g["terminals"])


def test_terminal_height_comes_from_its_own_symbol(tmp_path):
    model, nets, _ = read_confirmed(str(plan(tmp_path, "mixed")), 1.)
    g = calc.calculate(model, nets)["gases"]["O2"]
    assert sorted((r["unit_kind"], r["design_m"]) for r in g["rows"] if r["terminal"]) == [
        ("bedhead", 14), ("pendant", 9)]


def test_single_answer_only_declares_one_open_end(tmp_path):
    path = plan(tmp_path, "ends")
    _, qs, _ = run(tmp_path, path)
    q = next(q for q in qs if q["kind"] == "dead_end")
    keys = [p["marks"]["candidates"][0]["key"] for p in q["places"]]
    assert len(set(keys)) == 2
    obj, qs, _ = run(tmp_path, path, {q["id"]: {"targets": q["targets"], "value": {
        "units": [keys[0]], "unit_type": "bedhead", "rest": None}}})
    g = obj["calc"]["gases"]["O2"]
    assert (g["units_on_network"], g["source_flow_lpm"]) == (3, 19)
    assert obj["calc"]["status"] == "INCOMPLETE"
    assert next(q for q in qs if q["kind"] == "dead_end")["places"][0]["marks"]["candidates"][0]["key"] == keys[1]


def test_ambiguous_label_over_confirmed_layers_still_blocks(tmp_path):
    obj, qs, _ = run(tmp_path, plan(tmp_path, "ambiguous"))
    assert any(q["kind"] == "ambiguous_label" for q in qs)
    assert obj["calc"]["status"] == "INCOMPLETE"
    assert all(t["within_limit"] is None for t in obj["calc"]["gases"]["O2"]["terminals"])


def test_stale_row_cannot_be_retargeted(tmp_path):
    obj, _, _ = run(tmp_path, plan(tmp_path), {"size_differs|O2|22|15": {
        "value": "use_computed", "targets": ["row:O2-S999:42"]}})
    assert obj["calc"]["gases"]["O2"]["rows"][0]["used_mm"] == 22
    assert obj["meta"]["answers_not_applied"] == 1


def test_hospital_size_reaches_engine(tmp_path):
    obj, _, out = run(tmp_path, plan(tmp_path), hospital_beds=300)
    assert obj["calc"]["hospital_beds"]["value"] == 300
    main = obj["calc"]["gases"]["O2"]["rows"][0]
    assert main["computed_mm"] >= 42 and main["used_mm"] == 22
    assert "300" in str(list(openpyxl.load_workbook(out / "network - calculation.xlsx")["Summary"].values))


def test_disputed_table_cell_prevents_verdict(monkeypatch):
    model, nets = tiny("O2", "critical", [(0, 1, 8)], {"A": (1, "A")})
    nets["O2"]["edges"][0].update(written_mm=22, label_state="read")
    original = calc.PR.segment_drop
    monkeypatch.setattr(calc.PR, "segment_drop", lambda *a, **kw: dict(original(*a, **kw), warnings=["review required"]))
    g = calc.calculate(model, nets)["gases"]["O2"]
    assert g["terminals"][0]["within_limit"] is None
    assert "review required" in g["rows"][0]["table_warnings"]


def test_other_drawing_hash_is_not_an_answer(tmp_path):
    path = plan(tmp_path)
    doc = {"format": answers.FORMAT, "sha256": "0" * 64, "answers": {
        "layer_gas|O2-22": {"value": {"gas": "O2", "diameter_mm": 22}, "targets": ["O2-22"]}}}
    name = tmp_path / "wrong-revision.json"
    name.write_text(json.dumps(doc))
    report = api.run_takeoff(path, tmp_path / "hash", 1., answers_file=name)
    obj = json.loads((tmp_path / "hash" / "takeoff.json").read_text())
    assert report["answers_not_applied"] == 1 and obj["meta"]["answers_applied"] == 0
    assert obj["calc"]["gases"] == {}
    assert "different drawing" in obj["answers_not_applied"][0]["reason"]


def test_two_decimal_places_are_distinct_and_unit_is_exact(tmp_path):
    from medgas_takeoff.reader.gread import end_key
    assert end_key((1.01, 7.0)) != end_key((1.11, 7.0))
    assert end_key((1.01, 7.0)) == "1.01,7"


def test_ambiguous_terminal_height_is_only_a_lower_bound():
    model, nets = tiny("O2", "critical", [(0, 1, 10)], {"A": (1, "A"), "B": (1, "B")})
    model["groups"][0]["unit_types"] = {"A": "pendant", "B": "bedhead"}
    nets["O2"]["edges"][0].update(written_mm=22, label_state="read")
    g = calc.calculate(model, nets)["gases"]["O2"]
    assert g["rows"][0]["unit_kind"] is None
    assert "lower bound" in g["rows"][0]["length_basis"]
    assert all(t["within_limit"] is None for t in g["terminals"])


def test_bad_bed_count_cannot_be_silently_estimated(tmp_path):
    path = plan(tmp_path)
    for invalid in (False, 0, -1, 1.2):
        result = api.run_takeoff(path, tmp_path / "invalid", 1., hospital_beds=invalid)
        assert result["status"] == "stopped"


def test_workbook_reports_the_same_drawn_length_as_json(tmp_path):
    path = plan(tmp_path)
    doc = ezdxf.readfile(path)
    line = next(e for e in doc.modelspace().query("LINE") if e.dxf.layer == "O2-15")
    line.dxf.start = (12.4, 0)
    # Translation preserves the section, but its subtraction may carry floating-point noise.
    for entity in doc.modelspace():
        entity.translate(110, 0, 0)
    doc.saveas(path)
    obj, _, out = run(tmp_path, path)
    rows = {r["id"]: r for r in obj["calc"]["gases"]["O2"]["rows"]}
    sheet = openpyxl.load_workbook(out / "network - calculation.xlsx")["Pressure O2"]
    for row in list(sheet.values)[4:]:
        assert row[4] == rows[row[0]]["drawn_m"]
