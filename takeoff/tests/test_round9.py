"""Round 9 (integration test of 1785163 in the application): an engineer's answer about a size text is final; the
source flow of a gas whose source is not in the drawing is the building total; pictures for every place."""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import synthetic                          # noqa: E402
from medgas_takeoff import answers as A, api, questions as Q  # noqa: E402


def _go(tmp, dxf, tag, doc=None):
    af = None
    if doc is not None:
        af = tmp / ("a-%s.json" % tag)
        af.write_text(json.dumps(doc), encoding="utf-8")
    api.run_takeoff(str(dxf), str(tmp / tag), 0.001, answers_file=str(af) if af else None, log=lambda *a: None)
    tk = json.loads((tmp / tag / "takeoff.json").read_text(encoding="utf-8"))
    qd = json.loads((tmp / tag / "questions.json").read_text(encoding="utf-8"))
    return tk, qd


def _all(qd):
    return qd["questions"] + qd["items_to_check_questions"]


def _app_open_blocking(qd, answers_doc):
    """The application's count on the questions page (renderer/takeoff.js openBlocking): the blocking questions of the
    run, less those settled by an answer given since the run (one the run did not see with that value)."""
    seen = qd.get("answers_seen") or {}
    n = 0
    for q in _all(qd):
        if q["blocks"]["level"] == "none":
            continue
        saved = answers_doc["answers"].get(q["id"])
        if saved is not None and json.dumps(saved["value"], sort_keys=True) != json.dumps(seen.get(q["id"]), sort_keys=True):
            continue
        n += 1
    return n


# ---------------------------------------------------------------- F1: a size-label answer is final
def test_a_nearest_answer_is_final_and_a_contradiction_is_its_own_question_asked_once(tmp_path):
    dxf = tmp_path / "c.dxf"
    synthetic.build(str(dxf), variant="contradicting_label")
    _, qd = _go(tmp_path, dxf, "o1")
    doc = A.from_questions([x for x in _all(qd) if x["kind"] == "layer_gas"])
    tk, qd = _go(tmp_path, dxf, "o2", doc)
    amb = [x for x in _all(qd) if x["kind"] == "ambiguous_label"]
    assert [x["id"] for x in amb] == ["ambiguous_label|O2|15"]
    h15 = amb[0]["targets"][0]
    doc["answers"][amb[0]["id"]] = {"value": "nearest", "targets": amb[0]["targets"]}
    tk, qd = _go(tmp_path, dxf, "o3", doc)
    # the same question never comes back; the text is assigned by the engineer
    assert [x["id"] for x in _all(qd) if x["kind"] == "ambiguous_label"] == []
    lab = next(lb for lb in tk["networks"]["O2"]["labels"] if str(lb["handle"]) == h15)
    assert (lab["state"], lab["provenance"]) == ("read", "engineer")
    # it contradicts the 22 mm text of the same section: a different question, text A / text B / computed
    tc = [x for x in _all(qd) if x["kind"] == "text_conflict"]
    assert len(tc) == 1
    h22 = next(str(lb["handle"]) for lb in tk["networks"]["O2"]["labels"] if lb["mm"] == 22 and lb["edges"] == lab["edges"])
    assert tc[0]["options"] == ["text:%s" % h for h in sorted([h15, h22])] + ["computed"]
    assert tc[0]["blocks"]["level"] == "verdict" and tc[0]["recommended"] is None
    # the questions page and the result count the same blocking questions after the round trip
    assert tk["calc"]["summary"]["questions_open"] == _app_open_blocking(qd, doc) == len(Q.blocking(_all(qd)))
    # answered: never asked again, the chosen text sizes the section (provenance engineer)
    doc["answers"][tc[0]["id"]] = {"value": "text:%s" % h15, "targets": tc[0]["targets"]}
    tk, qd = _go(tmp_path, dxf, "o4", doc)
    assert [x["id"] for x in _all(qd) if x["kind"] in ("ambiguous_label", "text_conflict")] == []
    edges = [e for e in tk["networks"]["O2"]["edges"] if e.get("size_from") == "engineer"]
    assert edges and {e["written_mm"] for e in edges} == {15} and {e["label_state"] for e in edges} == {"read"}
    assert tk["meta"]["answers_not_applied"] == 0
    assert tk["calc"]["summary"]["questions_open"] == _app_open_blocking(qd, doc)
    # "computed": the section keeps the computed diameter, asked no more
    doc["answers"][tc[0]["id"]]["value"] = "computed"
    tk, qd = _go(tmp_path, dxf, "o5", doc)
    assert [x["id"] for x in _all(qd) if x["kind"] in ("ambiguous_label", "text_conflict")] == []
    assert not [e for e in tk["networks"]["O2"]["edges"] if e.get("written_mm") == 15]


def test_answers_seen_by_the_run_are_written_with_the_questions(tmp_path):
    """The questions page counts from the run's own list: an answer the run already applied (or refused) settles
    nothing on the page; only an answer given since the run does."""
    dxf = tmp_path / "c.dxf"
    synthetic.build(str(dxf), variant="ambiguous_label")
    _, qd = _go(tmp_path, dxf, "o1")
    doc = A.from_questions([x for x in _all(qd) if x["kind"] == "layer_gas"])
    doc["answers"]["ambiguous_label|O2|99"] = {"value": "nearest", "targets": []}      # never asked: not applied
    tk, qd = _go(tmp_path, dxf, "o2", doc)
    assert qd["answers_seen"] == {k: v["value"] for k, v in doc["answers"].items()}
    assert tk["calc"]["summary"]["questions_open"] == _app_open_blocking(qd, doc) == len(Q.blocking(_all(qd))) > 0


# ---------------------------------------------------------------- F2: no source in the drawing: the building total
def test_a_gas_whose_source_is_not_in_the_drawing_reports_the_building_total_as_its_source_flow(tmp_path):
    import openpyxl
    dxf = tmp_path / "np.dxf"
    synthetic.build_organised(str(dxf), variant="no_plant")
    _, qd = _go(tmp_path, dxf, "o1")
    doc = A.from_questions([x for x in _all(qd) if x["kind"] == "layer_gas"])
    _, qd = _go(tmp_path, dxf, "o2", doc)
    for q in _all(qd):
        if q["kind"] == "source":
            doc["answers"][q["id"]] = {"value": "not_in_drawing", "targets": q["targets"]}
    tk, qd = _go(tmp_path, dxf, "o3", doc)
    for gas, g in tk["calc"]["gases"].items():
        b = tk["calc"]["building_flows"][gas]
        assert g["status"] == "source_not_in_drawing"
        assert b["flow_lpm"] is not None and g["source_flow_lpm"] == b["flow_lpm"], gas
        assert g["source_flow_basis"] == "building total (no source in the drawing)"
        assert g["index_path"] is None and g["not_judged_because"]          # pressure not judged
    assert tk["calc"]["gases"]["O2"]["source_flow_lpm"] == 32.0
    ws = openpyxl.load_workbook(str(tmp_path / "o3" / "np - calculation.xlsx"))["Summary"]
    head = next(r for r in ws.iter_rows(values_only=True) if r and r[0] == "Gas")
    row = next(r for r in ws.iter_rows(values_only=True) if r and r[0] == "O2")
    cell = dict(zip(head, row))
    assert cell["Source flow (L/min)"] == 32.0 and cell["Source flow basis"] == "building total (no source in the drawing)"
    assert cell["Verdict"] == "not judged"


# ---------------------------------------------------------------- F3: a picture for every place (up to the cap)
def test_every_place_of_a_question_has_its_picture_up_to_the_cap_and_the_rest_are_said(tmp_path):
    from medgas_takeoff import config as C, pictures
    from medgas_takeoff.reader import dump as D
    dxf = tmp_path / "b.dxf"
    synthetic.build(str(dxf))
    model, nets, _ = synthetic.read_confirmed(str(dxf))
    sid = model["sheets"][0]["id"]

    def q(n):
        return {"id": "dead_end|O2|P%d" % n, "kind": "dead_end", "gas": "O2",
                "places": [Q._place(model, sid, [12000.0 + 10 * i, 5000.0], {"points": [[12000.0 + 10 * i, 5000.0]]}, "place %d" % i) for i in range(n)]}
    cap = getattr(C, "PICTURE_PLACES_MAX", 30)
    qs = [q(8), q(cap + 2)]
    pictures.render(D.dump(str(dxf)), model, qs, str(tmp_path / "out"))
    assert [bool(p.get("picture")) for p in qs[0]["places"]] == [True] * 8
    many = qs[1]["places"]
    assert all(p.get("picture") and (tmp_path / "out" / p["picture"]).is_file() for p in many[:cap])
    assert [p.get("picture") for p in many[cap:]] == [None, None]
    assert {p.get("picture_note") for p in many[cap:]} == {"no picture: only the first %d places of a question have one; this place is listed" % cap}
    assert C.PICTURE_PLACES_MAX == 30 and "PICTURE_PLACES_MAX" in C.EVIDENCE
