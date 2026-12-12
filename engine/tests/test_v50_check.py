"""Engine 5.0, fix round of 2026-12-11: the drawing check of the legend mode speaks the legend's terms (standard blocks by
kind and count, what will be asked), never the marked-drawing vocabulary; a drawing with a drawn pipe network stops at
the engineer's choice."""
import json
import os
import sys

import ezdxf
import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE)); sys.path.insert(0, HERE)
from synthetic_e5 import make_e5                                  # noqa: E402
from test_v50_proposals import _legend_def, _with_unknown_blocks, _with_pipes, BHU3     # noqa: E402
from medgas_architect import legend_mode as LM                    # noqa: E402
from medgas_architect.legend import library                       # noqa: E402

PROJECT = {"programme": {"approved": True, "source": "synthetic test"}}
OLD = library.load().by_name[BHU3]["aliases"][0]


def _prepared(doc):
    """A drawing partly prepared with the legend: standard units on gas layers under their names and under an old name,
    a drawn valve box, a shaft mark, and blocks that are no legend block."""
    _with_unknown_blocks(doc)
    k = _legend_def(doc, BHU3, 1.0)
    for n in ("AVSu 3 GASES O2. MA4. VAC", "SHAFT DOWN STREAM"):
        _legend_def(doc, n, 1.0)
    src = ezdxf.readfile(str(library.dxf_path()))
    from ezdxf.addons import Importer
    tmp = ezdxf.new()
    imp = Importer(src, tmp); imp.import_block(BHU3, rename=False); imp.finalize()
    tmp.blocks.rename_block(BHU3, OLD)
    imp = Importer(tmp, doc); imp.import_block(OLD, rename=False); imp.finalize()
    msp = doc.modelspace()
    for x in (1.0, 4.0):
        msp.add_blockref(BHU3, (x, 5.5), dxfattribs={"xscale": k, "yscale": k, "layer": "O2"})
    msp.add_blockref(OLD, (7.0, 5.5), dxfattribs={"xscale": k, "yscale": k, "layer": "O2"})
    msp.add_blockref("AVSu 3 GASES O2. MA4. VAC", (5.0, 7.0), dxfattribs={"xscale": k, "yscale": k, "layer": "O2"})
    msp.add_blockref("SHAFT DOWN STREAM", (25.0, 7.0), dxfattribs={"xscale": k, "yscale": k, "layer": "O2"})


@pytest.fixture(scope="module")
def checked(tmp_path_factory):
    d = tmp_path_factory.mktemp("chk")
    p = str(d / "h.dxf")
    truth = make_e5(p, save=False)
    _prepared(truth["doc"]); truth["doc"].saveas(p)
    return LM.check(p, d / "out", unit="m", project=PROJECT), d, p


def test_the_check_lists_the_standard_blocks_by_kind_count_and_evidence(checked):
    rep, d, _ = checked
    assert rep["mode"] == "legend" and rep["ready"] is True
    got = {e["block"]: (e["role"], e["count"], e["evidence"]) for e in rep["recognised"]}
    assert got[BHU3] == ("terminal_unit", 3, {"name": 2, "alias name": 1})
    assert got["AVSu 3 GASES O2. MA4. VAC"] == ("valve_box", 1, {"name": 1})
    assert got["SHAFT DOWN STREAM"] == ("shaft_mark", 1, {"name": 1})
    assert rep["counts"]["units"] == 3 and rep["counts"]["valve_boxes"] == 1 and rep["counts"]["standard_blocks"] == 5
    assert next(e for e in rep["recognised"] if e["block"] == BHU3)["drawn_as"] == {BHU3: 2, OLD: 1}
    assert rep["kept"]["units_kept_as_placed"] == 3 and rep["kept"]["valve_boxes_drawn"] == 1 and rep["kept"]["shaft_marks"] == 1
    assert json.loads((d / "out" / "legend-check.json").read_text())["counts"] == rep["counts"]


def test_unknown_blocks_are_to_be_asked_once_per_name_and_nothing_is_ignored(checked):
    rep, _, _ = checked
    ask = {e["name"]: e for e in rep["to_ask"]}
    assert sorted(ask) == ["BIG TANK 9", "ZZ MODULE 2 GAS"]
    assert ask["ZZ MODULE 2 GAS"]["count"] == 3 and ask["ZZ MODULE 2 GAS"]["kind"] == "unknown_block" and len(ask["ZZ MODULE 2 GAS"]["where"]) == 3
    assert rep["questions"]["by_kind"]["unknown_block"] == 2
    text = json.dumps(rep)
    for word in ("MG-ZONE", "polygon", "ignored", "no_zone", "unknown_equipment"):
        assert word not in text, word


def test_the_check_reads_no_pipe_question_into_a_drawing_without_a_network(checked):
    rep, _, _ = checked
    assert rep["pipes_question"] is False and rep["drawn_pipes"]["in_floors_m"] == 0.0


def test_a_drawn_network_is_stated_at_the_check_and_stops_the_run_at_the_engineers_choice(tmp_path):
    from medgas_architect.api import run_job
    p = str(tmp_path / "h.dxf")
    truth = make_e5(p, save=False)
    _with_pipes(truth["doc"]); truth["doc"].saveas(p)
    rep = LM.check(p, tmp_path / "chk", unit="m", project=PROJECT)
    assert rep["pipes_question"] is True and rep["questions"]["by_kind"]["drawn_pipes"] == 1 and rep["drawn_pipes"]["in_floors_m"] > 80
    r = run_job(p, str(tmp_path / "o1"), unit="m", mode="legend", project=PROJECT)
    q = json.loads((tmp_path / "o1" / "questions.json").read_text())
    assert r["status"] == "stopped" and q["cards"][0]["kind"] == "drawn_pipes" and os.path.exists(tmp_path / "o1" / q["cards"][0]["image"])
    assert "already has pipes" in r["message"]
    for i, (a, word) in enumerate((("calculation_only", "Calculation only"), ("stop", "chose to stop"))):
        af = tmp_path / f"a{i}.json"
        af.write_text(json.dumps({"format": "medgas-answers/1.0", "legend": {"drawn_pipes": {"drawing": a}}}))
        r = run_job(p, str(tmp_path / f"s{i}"), unit="m", mode="legend", project=PROJECT, answers_file=str(af))
        assert r["status"] == "stopped" and word in r["message"] and r["legend"]["open_questions"] == 0
        assert not list((tmp_path / f"s{i}").glob("*.dxf"))                      # nothing was routed or written
    af = tmp_path / "anew.json"
    af.write_text(json.dumps({"format": "medgas-answers/1.0", "legend": {"drawn_pipes": {"drawing": "route_anew"}}}))
    r = run_job(p, str(tmp_path / "o2"), unit="m", mode="legend", project=PROJECT, answers_file=str(af))
    kinds = [c["kind"] for c in json.loads((tmp_path / "o2" / "questions.json").read_text())["cards"]]
    assert "drawn_pipes" not in kinds and "room_block" in kinds                  # the ordinary questions follow (5.3: corridors are not asked)


def _sheet_and_detail(doc, pipes=False):
    """A sheet frame around the floor and a plant detail drawn just above the frame, near enough to join the floor."""
    msp = doc.modelspace()
    doc.layers.add("O2")
    for a, b in (((-6, -8), (32, -8)), ((32, -8), (32, 15.9)), ((32, 15.9), (-6, 15.9)), ((-6, 15.9), (-6, -8))):
        msp.add_line(a, b, dxfattribs={"layer": "0"})
    for a, b in (((8, 17.4), (16, 17.4)), ((16, 17.4), (16, 20.4)), ((16, 20.4), (8, 20.4)), ((8, 20.4), (8, 17.4)), ((12, 17.4), (12, 20.4))):
        msp.add_line(a, b, dxfattribs={"layer": "M-EQ"})
    tank = doc.blocks.new("BIG TANK 9")
    tank.add_circle((0, 0), 0.6); tank.add_line((-0.6, 0), (0.6, 0))
    msp.add_blockref("BIG TANK 9", (10.0, 19.0), dxfattribs={"layer": "O2"})
    if pipes:                                             # plant pipework in the detail: 14 m on a gas layer, between two tanks
        msp.add_blockref("BIG TANK 9", (14.0, 19.0), dxfattribs={"layer": "O2"})
        for a, b in (((10, 19), (14, 19)), ((10, 19), (10, 18)), ((10, 18), (15.5, 18)), ((15.5, 18), (15.5, 20)), ((14, 19), (14, 20.2)), ((14, 20.2), (15.3, 20.2))):
            msp.add_line(a, b, dxfattribs={"layer": "O2"})


def test_what_lies_outside_a_floors_sheet_frame_is_a_question_and_its_blocks_wait_for_the_answer(tmp_path):
    from medgas_architect.api import run_job
    p = str(tmp_path / "h.dxf")
    truth = make_e5(p, save=False)
    _sheet_and_detail(truth["doc"]); truth["doc"].saveas(p)
    rep = LM.check(p, tmp_path / "chk", unit="m", project=PROJECT)
    assert rep["frames"]["removed"] == 1 and len(rep["outside_sheets"]) == 1 and rep["outside_sheets"][0]["answer"] is None
    assert rep["questions"]["by_kind"]["floor_part"] == 1 and "unknown_block" not in rep["questions"]["by_kind"]      # the tank waits
    key = rep["outside_sheets"][0]["key"]
    run_job(p, str(tmp_path / "o0"), unit="m", mode="legend", project=PROJECT)
    card = next(c for c in json.loads((tmp_path / "o0" / "questions.json").read_text())["cards"] if c["kind"] == "floor_part")
    assert card["subjects"][0]["key"] == key and card["suggestion"]["answers"] == {key: "outside"} and card["writes"] == "floor_parts"
    assert [a["value"] for a in card["answers"]] == ["outside", "floor"] and os.path.exists(tmp_path / "o0" / card["image"])
    kinds = {}
    for i, a in enumerate(("outside", "floor")):
        af = tmp_path / f"a{i}.json"
        af.write_text(json.dumps({"format": "medgas-answers/1.0", "legend": {"floor_parts": {key: a}}}))
        run_job(p, str(tmp_path / f"o{i + 1}"), unit="m", mode="legend", project=PROJECT, answers_file=str(af))
        kinds[a] = [c["kind"] for c in json.loads((tmp_path / f"o{i + 1}" / "questions.json").read_text())["cards"]]
        stage = json.loads((tmp_path / f"o{i + 1}" / "legend-stage.json").read_text())
        if a == "outside":
            assert any(it["code"] == "L-OUTSIDE-FLOORS" and "BIG TANK 9" in it["message"] for it in stage["items"])
    assert "floor_part" not in kinds["outside"] and "unknown_block" not in kinds["outside"]       # not part of the floor: listed, not asked
    assert "floor_part" not in kinds["floor"] and kinds["floor"].count("unknown_block") == 1      # part of the floor: the tank is asked about


def test_pipework_of_a_detail_outside_the_sheet_is_not_a_pipe_network_of_the_floor_while_its_area_is_asked_about(tmp_path):
    # Seen on a real drawing: until the engineer says whether the detail above the sheet is part of the floor, its plant
    # pipework (lines on gas layers between plant blocks) must not raise "this drawing already has pipes".
    from medgas_architect.api import run_job
    p = str(tmp_path / "h.dxf")
    truth = make_e5(p, save=False)
    _sheet_and_detail(truth["doc"], pipes=True); truth["doc"].saveas(p)
    rep = LM.check(p, tmp_path / "chk", unit="m", project=PROJECT)
    assert rep["drawn_pipes"]["in_floors_m"] > 12 and rep["pipes_question"] is False and "drawn_pipes" not in rep["questions"]["by_kind"]
    assert rep["questions"]["by_kind"]["floor_part"] == 1 and rep["to_ask"] == [] and rep["waiting_for_floor_part"] == 2
    key = rep["outside_sheets"][0]["key"]
    kinds = {}
    for i, a in enumerate(("outside", "floor")):
        af = tmp_path / f"a{i}.json"
        af.write_text(json.dumps({"format": "medgas-answers/1.0", "legend": {"floor_parts": {key: a}}}))
        run_job(p, str(tmp_path / f"o{i}"), unit="m", mode="legend", project=PROJECT, answers_file=str(af))
        kinds[a] = [c["kind"] for c in json.loads((tmp_path / f"o{i}" / "questions.json").read_text())["cards"]]
    assert "drawn_pipes" not in kinds["outside"]
    assert kinds["floor"][0] == "drawn_pipes"             # he says it is part of the floor: then its pipes are asked about
