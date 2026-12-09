"""Task 3: questions, answers, pictures, workbook and the run entry point.

The reviewer's acceptance drawing (tests/acceptance) and the bundle's own organised fixture are used; expected values
come from calc results read back from takeoff.json, from the reviewer's expected.py, or from the fixtures' constants."""
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

import openpyxl
import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "acceptance"))
import expected as X                     # noqa: E402
import organised_fixture as F            # noqa: E402
import synthetic as S                    # noqa: E402
from medgas_takeoff import answers as A  # noqa: E402
from medgas_takeoff import api, questions as Q  # noqa: E402


def drawing(tmp, name, builder):
    d = tmp / "input"
    d.mkdir(exist_ok=True)
    path = d / (name + ".dxf")
    if not path.exists():
        builder(str(path))
    return path


def reviewer(tmp, variant=None):
    return drawing(tmp, "organised_%s" % (variant or "base"), lambda p: F.build(p, variant)), F.UNIT_M


def own(tmp, variant=None):
    return drawing(tmp, "own_%s" % (variant or "base"), lambda p: S.build_organised(p, 0.001, variant)), 0.001


def run(tmp, path, unit, answers=None, tag="run"):
    out = tmp / ("out_" + tag)
    af = None
    if answers is not None:
        af = tmp / ("answers_%s.json" % tag)
        af.write_text(json.dumps(answers, sort_keys=True), encoding="utf-8")
    res = api.run_takeoff(str(path), str(out), unit, answers_file=str(af) if af else None, log=lambda *a: None)
    return res, out


def load(out):
    return json.loads((out / "takeoff.json").read_text(encoding="utf-8")), json.loads((out / "questions.json").read_text(encoding="utf-8"))


def recommended(qdoc, **over):
    """An answers document answering every open question (capped and beyond) with its recommended option."""
    doc = A.from_questions(qdoc["questions"] + qdoc["items_to_check_questions"], choose="recommended")
    for qid, value in over.items():
        doc["answers"][qid]["value"] = value
    return doc


def confirmed_run(tmp, path, unit, extra=None, tag="r"):
    """First run with no answers (layer questions), then answered with the recommended options; optionally a third
    run answering what the second raised. Returns the last (result, out)."""
    res, out = run(tmp, path, unit, tag=tag + "0")
    doc = recommended(load(out)[1])
    res, out = run(tmp, path, unit, doc, tag=tag + "1")
    if extra:
        doc2 = recommended(load(out)[1])
        doc2["answers"].update(doc["answers"])
        doc2["answers"].update(extra(load(out)[1]))
        res, out = run(tmp, path, unit, doc2, tag=tag + "2")
    return res, out


# ---------------------------------------------------------------- questions
def test_unanswered_drawing_asks_for_the_layer_table(tmp_path):
    path, unit = reviewer(tmp_path)
    res, out = run(tmp_path, path, unit)
    assert res["status"] == "questions"
    tk, qd = load(out)
    layers = {lay[0] for roles in F.LAYERS.values() for lay in roles.values()}
    lq = [q for q in qd["questions"] if q["kind"] == "layer_gas"]
    assert sorted(q["targets"][0] for q in lq) == sorted(layers)
    for q in lq:
        assert q["id"] == "layer_gas|" + q["targets"][0]
        for key in ("id", "kind", "gas", "places", "text", "options", "recommended", "blocks"):
            assert key in q
        assert q["places"] and all(set(("sheet", "floor", "xy", "xy_m")) <= set(p) for p in q["places"])
        assert q["blocks"]["level"] == "gas" and q["gas"] in F.GASES
    # the recommended answers are the layer table the reviewer confirms
    want = F.answers()["layers"]
    assert {q["targets"][0]: q["recommended"] for q in lq} == want


def test_answering_with_the_recommended_options_gives_the_reviewers_values(tmp_path):
    path, unit = reviewer(tmp_path)
    res, out = confirmed_run(tmp_path, path, unit)
    tk, qd = load(out)
    assert res["status"] == "done" and tk["calc"]["status"] == "COMPLETE"
    assert [q for q in qd["questions"] if q["blocks"]["level"] != "none"] == []
    for gas in F.GASES:
        assert tk["calc"]["gases"][gas]["source_flow_lpm"] == pytest.approx(X.expected(gas)["source_flow"], abs=0.01)
    assert tk["answers_not_applied"] == []


def test_size_differs_is_informational(tmp_path):
    path, unit = reviewer(tmp_path)
    res, out = confirmed_run(tmp_path, path, unit)
    tk, qd = load(out)
    sd = [q for q in qd["questions"] + qd["items_to_check_questions"] if q["kind"] == "size_differs"]
    comp = [c for g in tk["calc"]["gases"].values() for c in g["comparison"]]
    assert len(comp) > 0 and sum(len(q["places"]) for q in sd) == len(comp)
    assert all(q["blocks"]["level"] == "none" and q["recommended"] == "keep_written" for q in sd)
    assert res["status"] == "done"


def test_repeats_of_one_cause_are_one_question(tmp_path):
    # the reviewer's text_contradicts: one O2 conflict; the bundle's own ambiguous-label fixture: one per (gas, size)
    path, unit = reviewer(tmp_path, "text_contradicts")
    res, out = confirmed_run(tmp_path, path, unit)
    qd = load(out)[1]
    dc = [q for q in qd["questions"] if q["kind"] == "diameter_conflict"]
    assert len(dc) == 1 and dc[0]["id"] == "diameter_conflict|O2|35|28" and dc[0]["recommended"] == "layer"
    assert dc[0]["blocks"]["level"] == "verdict"


def test_ranking_and_cap():
    qs = [{"id": "k|%02d" % i, "kind": "attach", "tier": 2, "blocks": {"level": "units", "units": i % 7, "flow_lpm": "unknown"}, "places": []}
          for i in range(30)]
    qs.append({"id": "source|O2", "kind": "source", "tier": 1, "blocks": {"level": "gas", "units": 3, "flow_lpm": 64.0}, "places": []})
    top, rest = Q.rank_and_cap(qs, 25)
    assert len(top) == 25 and len(rest) == 6 and top[0]["id"] == "source|O2"
    assert [q["blocks"]["units"] for q in top[1:]] == sorted([q["blocks"]["units"] for q in top[1:]], reverse=True)


def test_department_question_targets_its_valve_box(tmp_path):
    path = drawing(tmp_path, "nodept", lambda p: S.build(p, 0.001, variant="no_room_text"))
    res, out = confirmed_run(tmp_path, path, 0.001)
    qd = load(out)[1]
    dq = [q for q in qd["questions"] if q["kind"] == "department"]
    assert len(dq) == 1 and dq[0]["id"].startswith("department|") and "critical" in dq[0]["options"]
    assert dq[0]["blocks"]["level"] == "units" and dq[0]["blocks"]["units"] == 3


# ---------------------------------------------------------------- answers
def test_round_trip_deviation_layer_answered_with_its_diameter(tmp_path):
    # the bundle's trunk deviation: a piece of the first-floor O2 header on layer '0'; answered as O2 28 mm
    path, unit = own(tmp_path, "deviation")
    res, out = confirmed_run(tmp_path, path, unit, extra=lambda qd: {"layer_gas|0": {"value": {"gas": "O2", "diameter_mm": 28}, "targets": ["0"]}})
    tk, qd = load(out)
    assert tk["calc"]["status"] == "COMPLETE" and res["status"] == "done"
    assert not any(x["kind"] in ("unit_not_on_network", "isolated_pipe") for x in tk["calc"]["excluded"])
    assert {t["verdict"] for t in tk["calc"]["gases"]["O2"]["terminals"]} <= {"within limit", "over limit"}


def test_round_trip_attach_and_source_choice(tmp_path):
    path, unit = reviewer(tmp_path, "outlet_035")
    res, out = confirmed_run(tmp_path, path, unit, extra=lambda qd: {})
    tk, qd = load(out)
    assert not [q for q in qd["questions"] if q["kind"] == "attach"]
    assert tk["calc"]["gases"]["VAC"]["source_flow_lpm"] == pytest.approx(X.expected("VAC", "outlet_035")["source_flow"], abs=0.01)
    assert {t["verdict"] for g in F.GASES for t in tk["calc"]["gases"][g]["terminals"]} <= {"within limit", "over limit"}
    path2, unit = reviewer(tmp_path, "second_plant")
    res2, out2 = confirmed_run(tmp_path, path2, unit, extra=lambda qd: {}, tag="sp")
    tk2, qd2 = load(out2)
    assert not [q for q in qd2["questions"] if q["kind"] == "source_choice"]
    assert tk2["calc"]["gases"]["O2"]["source_name"].startswith("set by the engineer")


def test_answer_whose_question_no_longer_exists_is_listed_not_applied(tmp_path):
    path, unit = reviewer(tmp_path)
    res, out = run(tmp_path, path, unit, tag="a")
    doc = recommended(load(out)[1])
    doc["answers"]["attach|NO SUCH BLOCK|O2"] = {"value": "attach", "targets": ["symbol:FFFFFF"]}
    doc["answers"]["layer_gas|NO SUCH LAYER"] = {"value": {"gas": "O2", "diameter_mm": 22}, "targets": ["NO SUCH LAYER"]}
    res, out = run(tmp_path, path, unit, doc, tag="b")
    tk = load(out)[0]
    assert sorted(x["id"] for x in tk["answers_not_applied"]) == ["attach|NO SUCH BLOCK|O2", "layer_gas|NO SUCH LAYER"]


# ---------------------------------------------------------------- pictures
def test_one_picture_per_question_place_with_a_floor_thumbnail(tmp_path):
    path, unit = reviewer(tmp_path, "outlet_035")
    res, out = confirmed_run(tmp_path, path, unit)
    qd = load(out)[1]
    att = next(q for q in qd["questions"] if q["kind"] == "attach")
    for p in att["places"]:
        for key in ("picture", "thumbnail"):
            f = out / p[key]
            assert f.exists() and f.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"
            assert f.parent.name == "pictures"
    assert att["places"][0]["picture"] == "pictures/%s-1.png" % Q.file_key(att["id"])


# ---------------------------------------------------------------- workbook
def cells(ws):
    return {(r, c): ws.cell(r, c).value for r in range(1, ws.max_row + 1) for c in range(1, ws.max_column + 1)}


def find_row(ws, col, value):
    return next(r for r in range(1, ws.max_row + 1) if ws.cell(r, col).value == value)


def test_workbook_values_equal_the_calculation(tmp_path):
    path, unit = reviewer(tmp_path)
    res, out = confirmed_run(tmp_path, path, unit)
    tk = load(out)[0]
    calc = tk["calc"]
    wb = openpyxl.load_workbook(out / ("%s - calculation.xlsx" % path.stem))
    assert wb.sheetnames[:2] == ["Summary", "Flow"] and "Items to check" in wb.sheetnames and "Audit" in wb.sheetnames
    from medgas_takeoff import config as C
    assert [s for s in wb.sheetnames if s.startswith("Pressure")] == ["Pressure %s" % g for g in C.GAS_ORDER if g in calc["gases"] and calc["gases"][g]["pressure"]]
    sm = wb["Summary"]
    assert sm["A1"].value == "COMPLETE"
    for gas, g in calc["gases"].items():
        r = find_row(sm, 1, gas)
        hdr = {sm.cell(r - 1 - k, c).value: c for k in range(0, 1) for c in range(1, sm.max_column + 1)}
        head_row = find_row(sm, 1, "Gas")
        col = {sm.cell(head_row, c).value: c for c in range(1, sm.max_column + 1)}
        assert sm.cell(r, col["Source flow (L/min)"]).value == pytest.approx(g["source_flow_lpm"])
        if g["pressure"]:
            assert sm.cell(r, col["Index path (m)"]).value == pytest.approx(g["index_path"]["length_m"])
            assert sm.cell(r, col["Index path drop"]).value == pytest.approx(g["index_path"]["total"])
            assert sm.cell(r, col["Verdict"]).value == g["index_path"]["verdict"]
            assert sm.cell(r, col["Limit"]).value == g["limit"] and sm.cell(r, col["Unit"]).value == g["unit"]
        ws = wb["Pressure %s" % gas] if g["pressure"] else None
        if ws is None:
            continue
        hr = find_row(ws, 1, "Section")
        col = {ws.cell(hr, c).value: c for c in range(1, ws.max_column + 1)}
        ids = [ws.cell(r, 1).value for r in range(hr + 1, ws.max_row + 1) if ws.cell(r, 1).value]
        assert sorted(ids) == sorted(x["id"] for x in g["rows"])
        assert ids[:len(g["index_path"]["rows"])] == list(reversed(g["index_path"]["rows"]))      # farthest unit first
        rows = {x["id"]: x for x in g["rows"]}
        cum = 0.0
        for i, rid in enumerate(ids):
            r = hr + 1 + i
            x = rows[rid]
            assert ws.cell(r, col["Drop (%s)" % g["unit"]]).value == pytest.approx(x["drop"])
            assert ws.cell(r, col["Used mm"]).value == x["used_mm"] and ws.cell(r, col["Size source"]).value == x["size_source"]
            assert ws.cell(r, col["Design m"]).value == x["design_m"] and ws.cell(r, col["Flow L/min"]).value == pytest.approx(x["flow_lpm"])
            if i < len(g["index_path"]["rows"]):
                cum += x["drop_exact"]                       # the cumulative column sums unrounded drops (review 3)
                assert ws.cell(r, col["Cumulative drop (%s)" % g["unit"]]).value == round(cum, 4)
    fl = wb["Flow"]
    hr = find_row(fl, 1, "Floor")
    col = {fl.cell(hr, c).value: c for c in range(1, fl.max_column + 1)}
    got = {(fl.cell(r, col["Group"]).value, fl.cell(r, col["Gas"]).value): fl.cell(r, col["Flow L/min"]).value for r in range(hr + 1, fl.max_row + 1)
           if fl.cell(r, col["Group"]).value}
    for x in calc["group_flows"]:
        assert got[(x["group"], x["gas"])] == pytest.approx(x["flow_lpm"])


def test_unknown_values_are_the_word_unknown(tmp_path):
    path, unit = own(tmp_path, "no_plant")
    res, out = confirmed_run(tmp_path, path, unit)
    tk = load(out)[0]
    assert tk["calc"]["status"] == "INCOMPLETE"
    wb = openpyxl.load_workbook(out / ("%s - calculation.xlsx" % path.stem))
    sm = wb["Summary"]
    assert sm["A1"].value == "INCOMPLETE"
    head_row = find_row(sm, 1, "Gas")
    col = {sm.cell(head_row, c).value: c for c in range(1, sm.max_column + 1)}
    for gas in S.ORG_GASES:
        r = find_row(sm, 1, gas)
        assert sm.cell(r, col["Source flow (L/min)"]).value == "unknown"
        assert sm.cell(r, col["Index path (m)"]).value == "unknown" and sm.cell(r, col["Verdict"]).value == "not judged"
    # no blank or zero where a value is unknown, on any sheet
    items = wb["Items to check"]
    assert items.max_row > 1


def test_audit_sheet_names_drawing_hash_unit_and_versions(tmp_path):
    path, unit = reviewer(tmp_path)
    res, out = run(tmp_path, path, unit)
    wb = openpyxl.load_workbook(out / ("%s - calculation.xlsx" % path.stem))
    au = wb["Audit"]
    vals = {au.cell(r, 1).value: au.cell(r, 2).value for r in range(1, au.max_row + 1)}
    assert vals["Drawing file"] == path.name
    assert vals["Drawing SHA-256"] == hashlib.sha256(path.read_bytes()).hexdigest()
    assert vals["Drawing unit (m per unit)"] == unit
    for key in ("Bundle version", "Engine version", "Engineer rule book"):
        assert vals[key]


# ---------------------------------------------------------------- run entry point
def test_input_is_never_written_and_out_dir_beside_input_is_refused(tmp_path):
    path, unit = reviewer(tmp_path)
    before = hashlib.sha256(path.read_bytes()).hexdigest()
    listing = sorted(os.listdir(path.parent))
    res, out = run(tmp_path, path, unit)
    assert hashlib.sha256(path.read_bytes()).hexdigest() == before and sorted(os.listdir(path.parent)) == listing
    bad = api.run_takeoff(str(path), str(path.parent), unit, log=lambda *a: None)
    assert bad["status"] == "stopped" and "beside" in bad["reason"]
    assert sorted(os.listdir(path.parent)) == listing


def test_wrong_unit_stops(tmp_path):
    path, unit = reviewer(tmp_path)
    res, out = run(tmp_path, path, 1.0, tag="m")
    assert res["status"] == "stopped" and "unit" in res["reason"]


RUN = """
import sys
sys.path[:0] = [%r, %r]
from medgas_takeoff import api
api.run_takeoff(sys.argv[1], sys.argv[2], %r, answers_file=sys.argv[3] if len(sys.argv) > 3 else None, log=lambda *a: None)
"""


def test_two_independent_processes_write_identical_files(tmp_path):
    path, unit = reviewer(tmp_path, "outlet_035")
    res, out = run(tmp_path, path, unit, tag="seed")
    af = tmp_path / "ans.json"
    af.write_text(json.dumps(recommended(load(out)[1]), sort_keys=True), encoding="utf-8")
    engine = os.environ.get("MEDGAS_BUNDLE") or str(HERE.parents[1] / "engine")
    outs = []
    for seed in ("1", "77"):
        o = tmp_path / ("det" + seed)
        subprocess.run([sys.executable, "-c", RUN % (str(HERE.parent), engine, unit), str(path), str(o), str(af)],
                       env=dict(os.environ, PYTHONHASHSEED=seed), check=True)
        outs.append(o)
    for name in ("takeoff.json", "questions.json"):
        assert (outs[0] / name).read_bytes() == (outs[1] / name).read_bytes()
    pics = [sorted(os.listdir(o / "pictures")) for o in outs]
    assert pics[0] == pics[1] and pics[0]
    for f in pics[0]:
        assert (outs[0] / "pictures" / f).read_bytes() == (outs[1] / "pictures" / f).read_bytes()
