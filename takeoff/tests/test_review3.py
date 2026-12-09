"""Review 3 of 7e72795: answers applied only to this run's questions, verdict reasons, one end state per symbol, the
source recommendation and the rejected plant's stub, pictures, and the workbook columns the mutations showed untested."""
import json
import sys
from pathlib import Path

import openpyxl
import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "acceptance"))
import expected as X                     # noqa: E402
import organised_fixture as F            # noqa: E402
from medgas_takeoff import api, calc, config as C, questions as Q  # noqa: E402

U = F.UNIT_M


def answers_doc(variant=None, extra=None):
    """The reviewer's layer table as an answers file (his mkans.py), plus extra {qid: (value, targets)}."""
    ans = {"layer_gas|%s" % k: {"value": {"gas": v["gas"], "diameter_mm": v["diameter_mm"]}, "targets": [k]}
           for k, v in sorted(F.answers(variant)["layers"].items())}
    for qid, (val, tg) in (extra or {}).items():
        ans[qid] = {"value": val, "targets": tg}
    return {"format": "medgas-takeoff-answers/1", "answers": ans}


def go(tmp, variant=None, extra=None, tag="r"):
    d = tmp / "in"
    d.mkdir(exist_ok=True)
    path = d / ("organised_%s.dxf" % (variant or "base"))
    if not path.exists():
        F.build(str(path), variant)
    af = tmp / ("ans_%s.json" % tag)
    af.write_text(json.dumps(answers_doc(variant, extra)), encoding="utf-8")
    out = tmp / ("out_" + tag)
    res = api.run_takeoff(str(path), str(out), U, answers_file=str(af), log=lambda *a: None)
    tk = json.loads((out / "takeoff.json").read_text(encoding="utf-8"))
    qd = json.loads((out / "questions.json").read_text(encoding="utf-8"))
    return res, tk, qd, out, path


def qs(qd):
    return qd["questions"] + qd["items_to_check_questions"]


# ---------------------------------------------------------------- 1. answers only to this run's questions
def test_an_answer_to_a_question_this_run_does_not_ask_is_not_applied(tmp_path):
    # the clean drawing asks no source question; an answer naming a real node of its O2 network must not move the source
    res, tk, qd, out, path = go(tmp_path, None, {"source_choice|O2": ("0:5", ["0:5"])})
    assert [x["id"] for x in tk["answers_not_applied"]] == ["source_choice|O2"]
    assert tk["calc"]["gases"]["O2"]["source_name"].startswith("MEDICAL GAS PLANT")
    wb = openpyxl.load_workbook(next(out.glob("*.xlsx")))
    items = wb["Items to check"]
    assert any(items.cell(r, 1).value == "answer not applied" and "source_choice|O2" in str(items.cell(r, 8).value)
               for r in range(1, items.max_row + 1))


def test_a_source_answer_must_be_one_of_the_offered_options(tmp_path):
    res, tk, qd, out, path = go(tmp_path, "second_plant", tag="a")
    q = next(x for x in qs(qd) if x["kind"] == "source_choice")
    node = next(n for n in tk["networks"]["O2"]["nodes"] if "cand:" + n not in q["options"])
    res, tk, qd, out, path = go(tmp_path, "second_plant", {"source_choice|O2": ("cand:" + node, q["targets"])}, tag="b")
    bad = [x for x in tk["answers_not_applied"] if x["id"] == "source_choice|O2"]
    assert len(bad) == 1 and "not one of the offered options" in bad[0]["reason"]
    assert any(x["kind"] == "source_choice" for x in qs(qd))


# ---------------------------------------------------------------- 2. the reasons of every not-judged gas
def test_not_judged_because_is_filled_and_listed(tmp_path):
    res, tk, qd, out, path = go(tmp_path, "text_contradicts")
    o2 = tk["calc"]["gases"]["O2"]
    assert o2["index_path"]["verdict"] == "not judged"
    assert any("diameter conflict" in w for w in o2["not_judged_because"])
    wb = openpyxl.load_workbook(next(out.glob("*.xlsx")))
    sm = wb["Summary"]
    head = next(r for r in range(1, sm.max_row + 1) if sm.cell(r, 1).value == "Gas")
    col = {sm.cell(head, c).value: c for c in range(1, sm.max_column + 1)}
    row = next(r for r in range(head + 1, sm.max_row + 1) if sm.cell(r, 1).value == "O2")
    assert "diameter conflict" in sm.cell(row, col["Not judged because"]).value
    items = wb["Items to check"]
    assert any(items.cell(r, 1).value == "paths not judged" and items.cell(r, 5).value == "O2" for r in range(1, items.max_row + 1))


# ---------------------------------------------------------------- 4. one end state per symbol
def test_a_unit_beside_a_pipe_end_is_not_also_pipeless(tmp_path):
    res, tk, qd, out, path = go(tmp_path, "outlet_035")
    att = next(x for x in qs(qd) if x["kind"] == "attach")
    ex = tk["calc"]["excluded"]
    assert not any(x["kind"] == "terminal_symbol_without_pipe" and set(att["targets"]) & set(x["unit_ids"]) for x in ex)
    assert tk["calc"]["summary"]["terminal_symbols_without_pipe"] == 0


# ---------------------------------------------------------------- 5. source recommendation; the rejected plant's stub
def test_the_recommended_source_is_the_main_plant_not_the_nearest(tmp_path):
    res, tk, qd, out, path = go(tmp_path, "second_plant")
    q = next(x for x in qs(qd) if x["kind"] == "source_choice")
    cand = {c["id"]: c for c in tk["networks"]["O2"]["source_choice"]}
    assert cand[q["recommended"]]["plant"] == "MEDICAL GAS PLANT"


def test_no_evidence_no_recommendation():
    same = [{"id": "cand:0:1", "plant": "X", "plant_gases": [], "plant_area_m2": 2.0, "gap_m": 0.05},
            {"id": "cand:0:2", "plant": "Y", "plant_gases": [], "plant_area_m2": 2.0, "gap_m": 0.20}]
    assert Q.recommend_source(same, "O2") is None
    named = [dict(same[0], plant_gases=["O2"], plant_area_m2=3.5), dict(same[1], plant_area_m2=0.9)]
    assert Q.recommend_source(named, "O2") == "cand:0:1"


def test_after_the_source_answer_the_stub_is_a_question_and_complete_is_reachable(tmp_path):
    res, tk, qd, out, path = go(tmp_path, "second_plant", tag="a")
    q = next(x for x in qs(qd) if x["kind"] == "source_choice")
    res, tk, qd, out, path = go(tmp_path, "second_plant", {q["id"]: (q["recommended"], q["targets"])}, tag="b")
    dead = [x for x in qs(qd) if x["kind"] == "dead_end"]
    assert len(dead) == 1 and dead[0]["gas"] == "O2" and set(dead[0]["options"]) == {"ignore", "remove"}
    assert tk["calc"]["status"] == "INCOMPLETE"
    res, tk, qd, out, path = go(tmp_path, "second_plant", {q["id"]: (q["recommended"], q["targets"]),
                                                            dead[0]["id"]: ("ignore", dead[0]["targets"])}, tag="c")
    assert tk["calc"]["status"] == "COMPLETE" and res["status"] == "done"
    assert tk["calc"]["gases"]["O2"]["source_flow_lpm"] == pytest.approx(X.expected("O2")["source_flow"], abs=0.01)


# ---------------------------------------------------------------- 6. what a picture must show
def test_picture_marks_name_the_options(tmp_path):
    res, tk, qd, out, path = go(tmp_path, "second_plant")
    q = next(x for x in qs(qd) if x["kind"] == "source_choice")
    tags = [c["tag"] for p in q["places"] for c in p.get("marks", {}).get("candidates", [])]
    assert sorted(tags) == list(range(1, len(q["options"]) + 1))
    assert [c["option"] for p in q["places"] for c in p["marks"]["candidates"]] == q["options"]
    assert all("O2" in p["title"] and p["floor"] in p["title"] for p in q["places"])


# ---------------------------------------------------------------- the workbook columns the mutations showed untested
def test_written_and_computed_columns_and_the_difference_sign(tmp_path):
    res, tk, qd, out, path = go(tmp_path)
    wb = openpyxl.load_workbook(next(out.glob("*.xlsx")))
    seen_plus = seen_minus = 0
    for gas in F.GASES:
        ws = wb["Pressure %s" % gas]
        hr = next(r for r in range(1, ws.max_row + 1) if ws.cell(r, 1).value == "Section")
        col = {ws.cell(hr, c).value: c for c in range(1, ws.max_column + 1)}
        rows = {x["id"]: x for x in tk["calc"]["gases"][gas]["rows"]}
        for r in range(hr + 1, ws.max_row + 1):
            x = rows[ws.cell(r, 1).value]
            assert ws.cell(r, col["Written mm"]).value == x["written_mm"]
            assert ws.cell(r, col["Computed mm"]).value == x["computed_mm"]
            flag = ws.cell(r, col["Written differs"]).value
            if x["written_mm"] != x["computed_mm"]:
                d = x["written_mm"] - x["computed_mm"]
                assert flag == "written %+d mm" % d
                seen_plus += d > 0
                seen_minus += d < 0
            else:
                assert flag == "no"
    assert seen_plus > 0                         # the clean drawing writes larger than computed in places


# ---------------------------------------------------------------- optional items
def test_path_totals_are_sums_of_unrounded_drops(tmp_path):
    res, tk, qd, out, path = go(tmp_path)
    for gas in F.GASES:
        e = X.expected(gas)
        nodes = tk["networks"][gas]["nodes"]
        xy = lambda nid: tuple(round(c * U, 3) for c in nodes[nid]["xy"])
        term_xy = {t["unit"]: xy(t["node"]) for t in tk["networks"][gas]["terminals"]}
        got = {term_xy[t["demand"]]: t["total"] for t in tk["calc"]["gases"][gas]["terminals"]}
        for p in e["paths"]:                                    # the reviewer rounds the sum of unrounded drops
            assert got[tuple(round(c, 3) for c in p["terminal"])] == p["total"], (gas, p)


def test_headers_carry_units_and_layer_rows_their_place(tmp_path):
    d = tmp_path / "in"
    d.mkdir()
    path = d / "b.dxf"
    F.build(str(path))
    out = tmp_path / "o"
    api.run_takeoff(str(path), str(out), U, log=lambda *a: None)        # nothing confirmed: every layer is an item
    wb = openpyxl.load_workbook(next(out.glob("*.xlsx")))
    items = wb["Items to check"]
    rows = [r for r in range(1, items.max_row + 1) if items.cell(r, 1).value == "layer_unconfirmed"]
    assert rows and all(isinstance(items.cell(r, 3).value, (int, float)) and items.cell(r, 2).value != "unknown" for r in rows)
    res, tk, qd, out, path = go(tmp_path)
    wb = openpyxl.load_workbook(next(out.glob("*.xlsx")))
    hr = lambda ws: next(r for r in range(1, ws.max_row + 1) if ws.cell(r, 1).value == "Section")
    assert wb["Pressure O2"].cell(hr(wb["Pressure O2"]), 14).value == "Drop (psi)"
    assert wb["Pressure VAC"].cell(hr(wb["Pressure VAC"]), 14).value == "Drop (mmHg)"
    assert wb["Pressure VAC"].cell(hr(wb["Pressure VAC"]), 15).value == "Cumulative drop (mmHg)"
    assert not hasattr(C, "PIPELESS_SYMBOL_MARKS_GAS_PARTIAL")


def test_cumulative_drop_ends_at_the_path_total(tmp_path):
    # the cumulative column sums unrounded drops like the path total does (review 3, optional item; cmp_wb column O)
    res, tk, qd, out, path = go(tmp_path)
    wb = openpyxl.load_workbook(next(out.glob("*.xlsx")))
    for gas in F.GASES:
        g = tk["calc"]["gases"][gas]
        ws = wb["Pressure %s" % gas]
        hr = next(r for r in range(1, ws.max_row + 1) if ws.cell(r, 1).value == "Section")
        last = hr + len(g["index_path"]["rows"])
        assert ws.cell(last, 15).value == g["index_path"]["total"] == X.expected(gas)["index"]["total"], gas


def test_no_blank_cells_in_the_summary_rows(tmp_path):
    # the reviewer's scan.py: a judged gas says "none" under "Not judged because", never a blank cell
    res, tk, qd, out, path = go(tmp_path)
    sm = openpyxl.load_workbook(next(out.glob("*.xlsx")))["Summary"]
    head = next(r for r in range(1, sm.max_row + 1) if sm.cell(r, 1).value == "Gas")
    for r in range(head + 1, head + 1 + len(F.GASES)):
        assert all(sm.cell(r, c).value not in (None, "") for c in range(1, 16)), r
        assert sm.cell(r, 15).value == "none"



# ---------------------------------------------------------------- coordinator decisions of 2026-12-10 (after round 4)
def test_dead_ends_of_one_gas_and_floor_are_one_question(tmp_path):
    import synthetic as S
    d = tmp_path / "in"
    d.mkdir()
    path = d / "two.dxf"
    S.build_organised(str(path), 0.001, "two_stubs")
    from medgas_takeoff.reader import dump, layers
    from medgas_takeoff import reader
    ans = {"format": "medgas-takeoff-answers/1", "answers": {"layer_gas|%s" % k: {"value": {"gas": v["gas"], "diameter_mm": v["diameter_mm"]}, "targets": [k]}
           for k, v in layers.accept_proposals(reader.propose_layers(str(path), 0.001))["layers"].items()}}
    af = tmp_path / "a.json"
    af.write_text(json.dumps(ans), encoding="utf-8")
    out = tmp_path / "o"
    api.run_takeoff(str(path), str(out), 0.001, answers_file=str(af), log=lambda *a: None)
    qd = json.loads((out / "questions.json").read_text(encoding="utf-8"))
    dead = [q for q in qs(qd) if q["kind"] == "dead_end"]
    assert len(dead) == 1 and len(dead[0]["places"]) == 2 and dead[0]["id"] == "dead_end|O2|GROUND FLOOR PLAN"
    assert [c["tag"] for p in dead[0]["places"] for c in p["marks"]["candidates"]] == [1, 2]
    ans["answers"][dead[0]["id"]] = {"value": "ignore", "targets": dead[0]["targets"]}
    af.write_text(json.dumps(ans), encoding="utf-8")
    api.run_takeoff(str(path), str(tmp_path / "o2"), 0.001, answers_file=str(af), log=lambda *a: None)
    tk = json.loads((tmp_path / "o2" / "takeoff.json").read_text(encoding="utf-8"))
    assert not any(x["kind"] == "pipe_in_no_section" for x in tk["calc"]["excluded"]) and tk["calc"]["status"] == "COMPLETE"


def test_the_main_plant_ratio_is_a_setting_with_its_evidence():
    assert getattr(C, "MAIN_PLANT_RATIO", None) == 1.5
    assert "coordinator decision 2026-12-10" in C.EVIDENCE["MAIN_PLANT_RATIO"]
    assert not hasattr(Q, "MAIN_PLANT_RATIO")


def test_labels_beside_units_are_not_room_texts(tmp_path):
    import synthetic as S
    path = tmp_path / "b.dxf"
    S.build(str(path), 0.001, variant="brand_label")
    model, nets, merged = S.read_confirmed(str(path), 0.001)
    ground = next(g for g in model["groups"] if g["floor"] == "GROUND FLOOR PLAN")
    assert "Zeus" not in ground["room_texts"] and "WARD" in ground["room_texts"] and ground["department"] == "ward"


def test_the_readme_notes_the_runtime_with_answers():
    text = (HERE.parent / "README.md").read_text(encoding="utf-8")
    assert "up to about twice" in text
