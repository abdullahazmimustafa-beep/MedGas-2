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


# ---------------------------------------------------------------- round 7: dead ends the engineer declares as units
def _stubs(tmp, extra=None, tag="r"):
    dxf = tmp / "stubs.dxf"
    if not dxf.exists():
        synthetic.build_organised(str(dxf), variant="two_stubs")
        api.run_takeoff(str(dxf), str(tmp / "first"), 0.001, log=lambda *a: None)
    q = json.loads((tmp / "first" / "questions.json").read_text(encoding="utf-8"))["questions"]
    doc = A.from_questions([x for x in q if x["kind"] == "layer_gas"])
    for qid, (val, targets) in (extra or {}).items():
        doc["answers"][qid] = {"value": val, "targets": targets}
    (tmp / ("a_%s.json" % tag)).write_text(json.dumps(doc), encoding="utf-8")
    res = api.run_takeoff(str(dxf), str(tmp / tag), 0.001, answers_file=str(tmp / ("a_%s.json" % tag)), log=lambda *a: None)
    tk = json.loads((tmp / tag / "takeoff.json").read_text(encoding="utf-8"))
    qd = json.loads((tmp / tag / "questions.json").read_text(encoding="utf-8"))
    return res, tk, [x for x in qd["questions"] + qd["items_to_check_questions"] if x["kind"] == "dead_end"]


def test_dead_ends_may_be_declared_units_per_place_with_the_unit_type_and_never_by_themselves(tmp_path):
    res, tk, dead = _stubs(tmp_path)
    q = dead[0]
    # never automatic: the two open ends are dead ends, six O2 units
    assert tk["calc"]["gases"]["O2"]["units_on_network"] == 6
    assert q["declare_units"]["unit_types"] == ["bedhead", "wall_outlet", "pendant"]
    keys = [p["marks"]["candidates"][0]["key"] for p in q["places"]]
    assert keys == ["16000,7000", "20000,6500"]
    assert q["options"] == ["ignore", "remove"]                 # the plain answers stay; units need their type
    # one place declared a wall outlet: seven units, the other place is still asked
    one = {"units": [keys[0]], "unit_type": "wall_outlet", "rest": None}
    res, tk, dead = _stubs(tmp_path, {q["id"]: (one, q["targets"])}, tag="one")
    o2 = tk["calc"]["gases"]["O2"]
    assert o2["units_on_network"] == 7
    assert [len(d["places"]) for d in dead] == [1]
    assert dead[0]["places"][0]["marks"]["candidates"][0]["key"] == keys[1]
    assert tk["calc"]["status"] == "INCOMPLETE"
    assert tk["meta"]["answers_not_applied"] == 0
    # both declared pendants: eight units, no dead end left, the unit rows take the declared type, provenance engineer
    both = {"units": keys, "unit_type": "pendant", "rest": None}
    res, tk, dead = _stubs(tmp_path, {q["id"]: (both, q["targets"])}, tag="both")
    o2 = tk["calc"]["gases"]["O2"]
    assert dead == [] and o2["units_on_network"] == 8
    assert sum(x["n"] for x in tk["calc"]["group_flows"] if x["gas"] == "O2") == 8          # declared units are counted too (both, or neither)
    assert [e for e in tk["calc"]["excluded"] if e["kind"] == "pipe_in_no_section"] == []
    declared = sorted(t["demand"] for t in o2["terminals"] if str(t["demand"]).startswith("declared@"))
    assert declared == ["declared@16000,7000", "declared@20000,6500"]
    kinds = {r["terminal"]: r["unit_kind"] for r in o2["rows"] if r.get("terminal")}
    assert [kinds[d] for d in declared] == ["pendant", "pendant"]
    assert sorted(set(kinds.values())) == ["bedhead", "pendant"]
    notes = [n for n in tk["calc"]["notes"] if n["kind"] == "unit_declared_by_engineer"]
    assert [(n["gas"], n["units"], n["unit_type"], n["provenance"]) for n in notes] == [("O2", 2, "pendant", "engineer")]
    # a unit type the takeoff does not know is not applied, and nothing becomes a unit
    bad = {"units": keys, "unit_type": "sofa", "rest": None}
    res, tk, dead = _stubs(tmp_path, {q["id"]: (bad, q["targets"])}, tag="bad")
    assert tk["calc"]["gases"]["O2"]["units_on_network"] == 6 and tk["meta"]["answers_not_applied"] == 1


# ---------------------------------------------------------------- round 7: floor and place for units off the network and unjudged paths
def test_units_off_the_network_and_unjudged_paths_carry_floor_and_place(tmp_path):
    import openpyxl
    dxf = tmp_path / "dev.dxf"
    synthetic.build_organised(str(dxf), variant="deviation")
    api.run_takeoff(str(dxf), str(tmp_path / "o1"), 0.001, log=lambda *a: None)
    q = json.loads((tmp_path / "o1" / "questions.json").read_text(encoding="utf-8"))["questions"]
    doc = A.from_questions([x for x in q if x["kind"] == "layer_gas" and x["layer"]["confidence"] == "strong"])
    (tmp_path / "a.json").write_text(json.dumps(doc), encoding="utf-8")
    api.run_takeoff(str(dxf), str(tmp_path / "o2"), 0.001, answers_file=str(tmp_path / "a.json"), log=lambda *a: None)
    wb = openpyxl.load_workbook(next((tmp_path / "o2").glob("* - calculation.xlsx")))
    rows = [r for r in wb["Items to check"].iter_rows(min_row=4, values_only=True) if r[0]]
    off = [r for r in rows if r[0] == "unit_not_on_network"]
    assert [(r[1], r[2], r[3], r[5]) for r in off] == [("FIRST FLOOR PLAN", 74.15, 2.75, 1), ("FIRST FLOOR PLAN", 78.15, 2.75, 1), ("FIRST FLOOR PLAN", 82.15, 2.75, 1)]
    nj = [r for r in rows if r[0] == "paths not judged" and r[4] == "O2"]
    assert len(nj) == 1 and nj[0][1] == "GROUND FLOOR PLAN" and isinstance(nj[0][2], (int, float))
    assert "(3 places; all in the Audit sheet)" in nj[0][7]
    audit = [r for r in wb["Audit"].iter_rows(values_only=True) if r[0] == "place: paths not judged O2"]
    assert len(audit) == 3 and all(str(r[1]).startswith("GROUND FLOOR PLAN, x ") for r in audit)


# ---------------------------------------------------------------- round 8 item 2: a source question always has options
def _no_plant(tmp):
    from medgas_takeoff import calc as CALC, questions as Q, reader
    from medgas_takeoff.reader import dump as D
    dxf = tmp / "np.dxf"
    synthetic.build_organised(str(dxf), variant="no_plant")
    api.run_takeoff(str(dxf), str(tmp / "first"), 0.001, log=lambda *a: None)
    q = json.loads((tmp / "first" / "questions.json").read_text(encoding="utf-8"))["questions"]
    doc = A.from_questions([x for x in q if x["kind"] == "layer_gas"])
    return dxf, doc, (CALC, Q, reader, D)


def test_a_source_question_with_no_candidate_offers_every_open_end_on_whole_floor_pictures(tmp_path):
    dxf, doc, (CALC, Q, reader, D) = _no_plant(tmp_path)
    given = A.apply(doc)
    model = reader.read(str(dxf), 0.001, answers=given, dumped=D.dump(str(dxf)))
    nets = reader.pipes.networks(model, given)
    for net in nets.values():
        net["source_candidates"] = []                # as on a drawing where no trunk end is a candidate
    calc = CALC.calculate(model, nets, given)
    top, rest = Q.build(model, nets, calc)
    src = {q["gas"]: q for q in top + rest if q["kind"] == "source"}
    assert sorted(src) == ["MA4", "O2", "VAC"]
    q = src["O2"]
    assert q["options"][-1] == "not_in_drawing" and len(q["options"]) >= 2      # never a question with nothing to choose
    ends = [c for p in q["places"] for c in p["marks"]["candidates"]]
    assert [c["tag"] for c in ends] == list(range(1, len(ends) + 1))
    assert [c["option"] for c in ends] == q["options"][:-1]
    assert all(p.get("whole_floor") is True for p in q["places"])
    # the open end first (the source run's far end), then the pipe ends at riser marks (a source may come up a riser
    # from a floor that is not drawn): a drawing whose pipes all end at units, boxes and risers still has options
    assert ends[0]["xy"] == [synthetic.SOURCE_X * 1000.0, 12000.0] and ends[0]["label"] == "open pipe end"
    assert [c["label"] for c in ends[1:]] == ["pipe end at a riser mark"] * (len(ends) - 1) and len(ends) >= 2
    assert sorted({p["floor"] for p in q["places"]}) == ["FIRST FLOOR PLAN", "GROUND FLOOR PLAN"]
    assert q["text"].endswith("(%d options: %d numbered pipe end(s) (open ends, riser marks), or the source is not in this drawing)" % (len(ends) + 1, len(ends)))
    assert q["recommended"] is None


def test_the_source_question_states_the_options_offered_and_takes_not_in_this_drawing(tmp_path):
    dxf, doc, _ = _no_plant(tmp_path)
    (tmp_path / "a1.json").write_text(json.dumps(doc), encoding="utf-8")
    api.run_takeoff(str(dxf), str(tmp_path / "o1"), 0.001, answers_file=str(tmp_path / "a1.json"), log=lambda *a: None)
    qd = json.loads((tmp_path / "o1" / "questions.json").read_text(encoding="utf-8"))
    src = [q for q in qd["questions"] if q["kind"] == "source"]
    assert len(src) == 3
    for q in src:
        assert q["options"][-1] == "not_in_drawing"
        n = len(q["options"]) - 1
        assert n >= 1 and "(%d options: %d numbered pipe end(s), or the source is not in this drawing)" % (n + 1, n) in q["text"]
    o2 = next(q for q in src if q["gas"] == "O2")
    doc["answers"][o2["id"]] = {"value": "not_in_drawing", "targets": o2["targets"]}
    (tmp_path / "a2.json").write_text(json.dumps(doc), encoding="utf-8")
    res = api.run_takeoff(str(dxf), str(tmp_path / "o2"), 0.001, answers_file=str(tmp_path / "a2.json"), log=lambda *a: None)
    tk = json.loads((tmp_path / "o2" / "takeoff.json").read_text(encoding="utf-8"))
    qd = json.loads((tmp_path / "o2" / "questions.json").read_text(encoding="utf-8"))
    assert [q["gas"] for q in qd["questions"] if q["kind"] == "source"] == ["MA4", "VAC"]        # O2 is settled, the others still asked
    g = tk["calc"]["gases"]["O2"]
    assert g["status"] == "source_not_in_drawing" and g["source_flow_lpm"] == 32.0 and g["index_path"] is None      # round 9: the building total
    assert g["not_judged_because"] == ["the source is not in this drawing (engineer's answer): flows are given, no pressure drop is calculated"]
    assert tk["calc"]["building_flows"]["O2"]["flow_lpm"] == 32.0                              # the flows are still given
    assert [e["gas"] for e in tk["calc"]["excluded"] if e["kind"] == "source_not_in_drawing"] == ["O2"]
    assert tk["calc"]["status"] == "INCOMPLETE" and tk["meta"]["answers_not_applied"] == 0


# ---------------------------------------------------------------- round 8 item 3: an answer per place where it may differ
def test_ambiguous_size_texts_may_be_answered_per_place(tmp_path):
    dxf = tmp_path / "amb.dxf"
    synthetic.build(str(dxf), variant="ambiguous_label")
    api.run_takeoff(str(dxf), str(tmp_path / "o1"), 0.001, log=lambda *a: None)
    q = json.loads((tmp_path / "o1" / "questions.json").read_text(encoding="utf-8"))["questions"]
    doc = A.from_questions([x for x in q if x["kind"] == "layer_gas"])

    def go(tag, extra=None):
        d = json.loads(json.dumps(doc))
        d["answers"].update(extra or {})
        (tmp_path / ("a%s.json" % tag)).write_text(json.dumps(d), encoding="utf-8")
        api.run_takeoff(str(dxf), str(tmp_path / tag), 0.001, answers_file=str(tmp_path / ("a%s.json" % tag)), log=lambda *a: None)
        tk = json.loads((tmp_path / tag / "takeoff.json").read_text(encoding="utf-8"))
        qd = json.loads((tmp_path / tag / "questions.json").read_text(encoding="utf-8"))
        return tk, [x for x in qd["questions"] + qd["items_to_check_questions"] if x["kind"] == "ambiguous_label"]
    tk, amb = go("b")
    assert len(amb) == 1
    a = amb[0]
    assert a.get("per_place") is True
    assert [p.get("target") for p in a["places"]] == a["targets"] and len(a["targets"]) == 1
    # answered for that place only: applied, the question is settled
    tk, left = go("c", {a["id"]: {"value": {"per_place": {a["targets"][0]: "nearest"}}, "targets": a["targets"]}})
    assert left == [] and tk["meta"]["answers_not_applied"] == 0
    # a place the question does not have, or an option it does not offer: not applied, still asked
    for n, bad in enumerate(({"per_place": {"FFFF": "nearest"}}, {"per_place": {a["targets"][0]: "maybe"}}, {"per_place": {}})):
        tk, left = go("d%d" % n, {a["id"]: {"value": bad, "targets": a["targets"]}})
        assert len(left) == 1 and tk["meta"]["answers_not_applied"] == 1


# ---------------------------------------------------------------- round 8 item 5: on the network never exceeds counted
def test_units_on_the_network_are_counted_as_the_flow_counts_them(tmp_path):
    import openpyxl
    dxf = tmp_path / "th.dxf"
    synthetic.build_organised(str(dxf), variant="theatre")
    api.run_takeoff(str(dxf), str(tmp_path / "o1"), 0.001, log=lambda *a: None)
    q = json.loads((tmp_path / "o1" / "questions.json").read_text(encoding="utf-8"))["questions"]
    (tmp_path / "a.json").write_text(json.dumps(A.from_questions([x for x in q if x["kind"] == "layer_gas"])), encoding="utf-8")
    api.run_takeoff(str(dxf), str(tmp_path / "o2"), 0.001, answers_file=str(tmp_path / "a.json"), log=lambda *a: None)
    tk = json.loads((tmp_path / "o2" / "takeoff.json").read_text(encoding="utf-8"))
    theatre = [g for g in tk["model"]["groups"] if g["department"] == "theatre"]
    assert len(theatre) == 1 and theatre[0]["units"]["O2"] == 1 and len(theatre[0]["unit_handles"]["O2"]) == 3
    # three ward units and one theatre (three pendants behind one valve box): 4 counted, 4 on the network, 6 symbols
    counted = sum(x["n"] for x in tk["calc"]["group_flows"] if x["gas"] == "O2")
    assert counted == 4
    assert tk["calc"]["gases"]["O2"]["units_on_network"] == 4
    assert tk["calc"]["gases"]["O2"]["unit_symbols_on_network"] == 6
    sm = openpyxl.load_workbook(next((tmp_path / "o2").glob("* - calculation.xlsx")))["Summary"]
    head = next(r for r in range(1, sm.max_row + 1) if sm.cell(r, 1).value == "Gas")
    names = [sm.cell(head, c).value for c in range(1, sm.max_column + 1)]
    assert names.index("Units counted") + 1 == names.index("Units on the network")
    row = next(r for r in range(head + 1, sm.max_row + 1) if sm.cell(r, 1).value == "O2")
    assert (sm.cell(row, names.index("Units counted") + 1).value, sm.cell(row, names.index("Units on the network") + 1).value) == (4, 4)


# ---------------------------------------------------------------- round 8 item 5: layers that are only the colour of a gas; generic layers in round one
def test_a_layer_that_has_only_the_colour_of_a_gas_is_listed_as_not_used_and_blocks_nothing(tmp_path):
    dxf = tmp_path / "cl.dxf"
    synthetic.build_organised(str(dxf), variant="centre_lines")
    api.run_takeoff(str(dxf), str(tmp_path / "o1"), 0.001, log=lambda *a: None)
    qd = json.loads((tmp_path / "o1" / "questions.json").read_text(encoding="utf-8"))
    top = {q["id"]: q for q in qd["questions"]}
    rest = {q["id"]: q for q in qd["items_to_check_questions"]}
    assert "layer_gas|CL-GRID" not in top                       # it takes none of the question slots
    cl = rest["layer_gas|CL-GRID"]
    assert cl["layer"]["other"] is True and cl["layer"]["confidence"] == "weak"
    assert cl["blocks"]["level"] == "none" and cl["recommended"] is None
    assert all(q["layer"].get("other") is False for q in top.values() if q["kind"] == "layer_gas")
    # the named layers confirmed: nothing of the grid layer holds the result back, and it is said
    (tmp_path / "a.json").write_text(json.dumps(A.from_questions([q for q in top.values() if q["kind"] == "layer_gas"])), encoding="utf-8")
    res = api.run_takeoff(str(dxf), str(tmp_path / "o2"), 0.001, answers_file=str(tmp_path / "a.json"), log=lambda *a: None)
    tk = json.loads((tmp_path / "o2" / "takeoff.json").read_text(encoding="utf-8"))
    assert res["status"] == "done" and tk["calc"]["status"] == "COMPLETE"
    assert [e for e in tk["calc"]["excluded"] if e["kind"] == "layer_unconfirmed"] == []
    notes = [n for n in tk["calc"]["notes"] if n["kind"] == "layers_not_used"]
    assert [(n["layers"], n["line_m"]) for n in notes] == [(["CL-GRID"], 12.0)]
    # still answerable: said to be O2 15 mm, its lines are read as O2 pipes (connected to no source: listed)
    doc = json.loads((tmp_path / "a.json").read_text(encoding="utf-8"))
    doc["answers"][cl["id"]] = {"value": {"gas": "O2", "diameter_mm": 15}, "targets": cl["targets"]}
    (tmp_path / "a2.json").write_text(json.dumps(doc), encoding="utf-8")
    api.run_takeoff(str(dxf), str(tmp_path / "o3"), 0.001, answers_file=str(tmp_path / "a2.json"), log=lambda *a: None)
    tk3 = json.loads((tmp_path / "o3" / "takeoff.json").read_text(encoding="utf-8"))
    assert tk3["meta"]["answers_not_applied"] == 0 and tk3["calc"]["status"] == "INCOMPLETE"


def test_a_generic_layer_that_continues_strongly_proposed_pipes_is_asked_in_the_first_round(tmp_path):
    dxf = tmp_path / "dev.dxf"
    synthetic.build_organised(str(dxf), variant="deviation")
    api.run_takeoff(str(dxf), str(tmp_path / "o1"), 0.001, log=lambda *a: None)
    qd = json.loads((tmp_path / "o1" / "questions.json").read_text(encoding="utf-8"))
    q0 = {q["id"]: q for q in qd["questions"]}.get("layer_gas|0")
    assert q0 is not None, "layer '0' (4 m continuing the O2 header) is asked only after the named layers are confirmed"
    assert q0["layer"]["other"] is False and q0["blocks"]["level"] != "none"
    assert "line ends meet pipes of layers proposed (not yet confirmed): O2 1" in q0["layer"]["evidence"]
    assert q0["recommended"] is None                            # never recommended on proposals alone
