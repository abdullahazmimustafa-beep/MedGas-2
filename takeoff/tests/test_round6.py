"""Round 6 (integration test of abb69af): a layer answered "not a gas layer" never gives a silent COMPLETE; an open pipe
end is not a unit; a unit whose block names a gas it has no pipe for is listed."""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE / "acceptance"))
import organised_fixture as F            # noqa: E402
import synthetic                          # noqa: E402
from medgas_takeoff import answers as A, api  # noqa: E402


def run_fixture(tmp, change):
    p = tmp / "base.dxf"
    F.build(str(p), None)
    ans = {"layer_gas|%s" % k: {"value": {"gas": v["gas"], "diameter_mm": v["diameter_mm"]}, "targets": [k]}
           for k, v in sorted(F.answers(None)["layers"].items())}
    for layer, value in change.items():
        ans["layer_gas|%s" % layer]["value"] = value
    (tmp / "a.json").write_text(json.dumps({"format": A.FORMAT, "answers": ans}), encoding="utf-8")
    res = api.run_takeoff(str(p), str(tmp / "out"), F.UNIT_M, answers_file=str(tmp / "a.json"), log=lambda *a: None)
    tk = json.loads((tmp / "out" / "takeoff.json").read_text(encoding="utf-8"))
    qs = json.loads((tmp / "out" / "questions.json").read_text(encoding="utf-8"))
    return res, tk, qs


def test_tails_layer_answered_not_gas_is_never_a_silent_complete(tmp_path):
    res, tk, qs = run_fixture(tmp_path, {"MG O2 Ø15": "not_gas"})
    calc = tk["calc"]
    assert calc["status"] == "INCOMPLETE"
    # (a) the open zone-main ends are not units: no terminal is a bare end, and they are asked about as dead ends
    names = [t["demand"] for g in calc["gases"].values() for t in g.get("terminals", [])]
    assert [n for n in names if str(n).startswith("bare@")] == []
    assert calc["gases"]["O2"]["units_on_network"] == 0
    open_ends = [e for e in calc["excluded"] if e["kind"] == "pipe_in_no_section" and e["gas"] == "O2"]
    assert [len(e["places"]) for e in open_ends] == [4]                    # the four zone-main ends, listed with their places
    assert open_ends[0]["metres"] > 100.0                                  # all the O2 pipe left, counted as excluded
    # (b) the layer is listed as excluded by the answer, with its metres and the units that lose their pipe
    ex = [e for e in calc["excluded"] if e["kind"] == "layer_excluded_by_answer"]
    assert [(e["layer"], e["gas"], e["metres"], e["units"]) for e in ex] == [("MG O2 Ø15", "O2", 36.0, 12)]
    assert ex[0]["reason"] == "layer 'MG O2 Ø15' excluded by your answer (36.0 m of lines); 12 units of gas O2 lose their pipe"
    assert calc["summary"]["metres_excluded"] >= 36.0
    assert calc["gases"]["O2"]["source_flow_lpm"] is None                 # no O2 flow is reported "within limit" (it was 40)
    assert calc["gases"]["O2"]["not_judged_because"] == ["no terminal unit is connected to the source"]


def test_a_layer_answered_not_gas_that_touches_nothing_of_a_gas_changes_nothing(tmp_path):
    # the control: every layer confirmed as proposed is still COMPLETE with 12 O2 units
    res, tk, qs = run_fixture(tmp_path, {})
    assert tk["calc"]["status"] == "COMPLETE"
    assert tk["calc"]["gases"]["O2"]["units_on_network"] == 12
    assert [e for e in tk["calc"]["excluded"] if e["kind"] in ("layer_excluded_by_answer", "unit_missing_gas")] == []


def test_a_unit_whose_block_names_a_gas_it_has_no_pipe_for_is_listed_per_gas_and_floor(tmp_path):
    dxf = tmp_path / "d.dxf"
    synthetic.build_organised(str(dxf), variant="declared_gas")
    api.run_takeoff(str(dxf), str(tmp_path / "o1"), 0.001, log=lambda *a: None)
    q = json.loads((tmp_path / "o1" / "questions.json").read_text(encoding="utf-8"))["questions"]
    (tmp_path / "a.json").write_text(json.dumps(A.from_questions([x for x in q if x["kind"] == "layer_gas"])), encoding="utf-8")
    api.run_takeoff(str(dxf), str(tmp_path / "o2"), 0.001, answers_file=str(tmp_path / "a.json"), log=lambda *a: None)
    calc = json.loads((tmp_path / "o2" / "takeoff.json").read_text(encoding="utf-8"))["calc"]
    ex = [e for e in calc["excluded"] if e["kind"] == "unit_missing_gas"]
    assert [(e["gas"], e["floor"], e["units"]) for e in ex] == [("MA4", "FIRST FLOOR PLAN", 1), ("MA4", "GROUND FLOOR PLAN", 1)]
    assert ex[0]["reason"] == "1 unit(s) whose block names MA4 have no MA4 pipe"
    assert len(ex[0]["places"]) == 1 and ex[0]["places"][0]["name"] == "BED HEAD UNIT"
    assert calc["status"] == "INCOMPLETE"
    assert calc["gases"]["MA4"]["source_flow_partial"] is True


# ---------------------------------------------------------------- item 2: the unit stop names the units that would pass
def test_the_unit_stop_carries_the_units_that_would_pass_as_numbers(tmp_path):
    p = tmp_path / "base.dxf"
    F.build(str(p), None)                                   # drawn at 0.01 m per unit
    res = api.run_takeoff(str(p), str(tmp_path / "out"), 0.1, log=lambda *a: None)
    assert res["status"] == "stopped"
    assert res.get("units_that_pass") == [0.01]
    tk = json.loads((tmp_path / "out" / "takeoff.json").read_text(encoding="utf-8"))
    assert tk.get("units_that_pass") == [0.01]
    ok = api.run_takeoff(str(p), str(tmp_path / "out2"), 0.01, log=lambda *a: None)
    assert ok["status"] == "questions" and "units_that_pass" not in ok


# ---------------------------------------------------------------- item 3: how strong a layer proposal is
def _layer_questions(tmp, variant, answers_file=None, tag="o"):
    dxf = tmp / ("%s.dxf" % variant)
    if not dxf.exists():
        synthetic.build_organised(str(dxf), variant=variant)
    api.run_takeoff(str(dxf), str(tmp / tag), 0.001, answers_file=answers_file, log=lambda *a: None)
    qd = json.loads((tmp / tag / "questions.json").read_text(encoding="utf-8"))
    return {q["layer"]["name"]: q for q in qd["questions"] + qd["items_to_check_questions"] if q["kind"] == "layer_gas"}


def test_a_proposal_says_how_strong_it_is_and_a_weak_one_is_not_recommended(tmp_path):
    first = _layer_questions(tmp_path, "unnamed_tails")
    # the name tells the gas: strong, recommended as proposed
    assert first["MA4_22"]["layer"].get("confidence") == "strong"
    assert first["MA4_22"]["recommended"] == {"gas": "MA4", "diameter_mm": 22}
    # 'PIPE-T' has only the colour of the MA4 layers: weak; the gas is shown as a suggestion and never recommended
    assert first["PIPE-T"]["layer"].get("confidence") == "weak"
    assert first["PIPE-T"]["layer"]["proposed"] == {"gas": "MA4", "diameter_mm": None}
    assert first["PIPE-T"]["recommended"] is None
    # once the named layers are confirmed its lines continue MA4 pipes and have the MA4 colour: medium
    af = tmp_path / "a.json"
    af.write_text(json.dumps(A.from_questions([q for q in first.values() if q["layer"].get("confidence") == "strong"])), encoding="utf-8")
    second = _layer_questions(tmp_path, "unnamed_tails", str(af), tag="o2")
    assert list(second) == ["PIPE-T"]
    assert second["PIPE-T"]["layer"].get("confidence") == "medium"
    assert second["PIPE-T"]["recommended"] == {"gas": "MA4", "diameter_mm": None}


# ---------------------------------------------------------------- item 5: no number for an unjudged path; counts agree
def test_an_unjudged_path_shows_no_drop_as_if_judged_and_the_counts_agree_with_the_workbook(tmp_path):
    import openpyxl
    dxf = tmp_path / "stubs.dxf"
    synthetic.build_organised(str(dxf), variant="two_stubs")
    api.run_takeoff(str(dxf), str(tmp_path / "o1"), 0.001, log=lambda *a: None)
    q = json.loads((tmp_path / "o1" / "questions.json").read_text(encoding="utf-8"))["questions"]
    (tmp_path / "a.json").write_text(json.dumps(A.from_questions([x for x in q if x["kind"] == "layer_gas"])), encoding="utf-8")
    res = api.run_takeoff(str(dxf), str(tmp_path / "o2"), 0.001, answers_file=str(tmp_path / "a.json"), log=lambda *a: None)
    tk = json.loads((tmp_path / "o2" / "takeoff.json").read_text(encoding="utf-8"))
    qd = json.loads((tmp_path / "o2" / "questions.json").read_text(encoding="utf-8"))
    wb = openpyxl.load_workbook(next((tmp_path / "o2").glob("* - calculation.xlsx")))
    sm = wb["Summary"]
    head = next(r for r in range(1, sm.max_row + 1) if sm.cell(r, 1).value == "Gas")
    col = {sm.cell(head, c).value: c for c in range(1, sm.max_column + 1)}
    rows = {sm.cell(r, 1).value: r for r in range(head + 1, sm.max_row + 1) if sm.cell(r, 1).value in tk["calc"]["gases"]}
    # O2 is not judged (two dead ends): its drop cell is words, with the estimate apart; a judged gas keeps its number
    assert sm.cell(rows["O2"], col["Verdict"]).value == "not judged"
    assert sm.cell(rows["O2"], col["Index path drop"]).value == "not judged (estimate 0.0092 with computed sizes)"
    assert sm.cell(rows["VAC"], col["Index path drop"]).value == 1.6522
    # the counts on screen come from takeoff.json and equal the workbook's
    it = wb["Items to check"]
    data_rows = sum(1 for r in range(4, it.max_row + 1) if it.cell(r, 1).value)
    assert tk["calc"]["summary"].get("items_to_check_rows") == data_rows
    assert res["summary"]["items_to_check_rows"] == data_rows
    blocking = sum(1 for x in qd["questions"] + qd["items_to_check_questions"] if x["blocks"]["level"] != "none")
    assert blocking == 1
    assert tk["calc"]["summary"]["questions_open"] == blocking
    assert "open questions: %d |" % blocking in sm["A2"].value


# ---------------------------------------------------------------- item 7: floor and place in the lists
def test_items_and_the_attachment_note_name_the_floor_and_the_place(tmp_path):
    import openpyxl
    p = tmp_path / "o35.dxf"
    F.build(str(p), "outlet_035")
    ans = {"layer_gas|%s" % k: {"value": {"gas": v["gas"], "diameter_mm": v["diameter_mm"]}, "targets": [k]}
           for k, v in sorted(F.answers("outlet_035")["layers"].items())}
    (tmp_path / "a.json").write_text(json.dumps({"format": A.FORMAT, "answers": ans}), encoding="utf-8")
    api.run_takeoff(str(p), str(tmp_path / "out"), F.UNIT_M, answers_file=str(tmp_path / "a.json"), log=lambda *a: None)
    wb = openpyxl.load_workbook(next((tmp_path / "out").glob("* - calculation.xlsx")))
    rows = [r for r in wb["Items to check"].iter_rows(min_row=4, values_only=True) if r[0] == "unit_near_pipe_end"]
    assert len(rows) == 3
    assert {r[1] for r in rows} == {"GROUND FLOOR PLAN"}
    assert all(isinstance(r[2], (int, float)) and isinstance(r[3], (int, float)) for r in rows)
    notes = [str(r[0]) for r in wb["Summary"].iter_rows(values_only=True) if r[0] and "units attached" in str(r[0])]
    assert sorted(notes)[0] == "5 units attached 0.10-0.10 m from their MA4 pipe end on GROUND FLOOR PLAN"
    assert sum(1 for n in notes if n.endswith(" on FIRST FLOOR PLAN")) == 3
