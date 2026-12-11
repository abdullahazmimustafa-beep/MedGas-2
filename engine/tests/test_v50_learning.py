"""Engine 5.0, item 6 (engine side): answers stored with a case signature; reused only on an exact match that is not
disputed; conflicting answers make the rule DISPUTED; reused answers are marked learned."""
import json
import os
import sys
import tempfile

import ezdxf

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from synthetic_e5 import make_e5, WARD_FLOOR                                  # noqa: E402
from medgas_architect import learning as LN                                   # noqa: E402
from medgas_architect import legend_mode as LM                                # noqa: E402
from medgas_architect.plan import proposals as PR                             # noqa: E402
from medgas_architect.understand.engine import understand, load_state         # noqa: E402

BHU3, WT3 = "Patient BHU 3 GASES", "Wall trunk 3 GASES O2. MA4. VAC"
PROJECT = {"programme": {"approved": True, "source": "synthetic test"}, "door_swings": True}


def card(kind="room_block", key="ward", evidence=None, writes="room_blocks"):
    return {"id": "c1", "kind": kind, "subjects": [{"key": key}], "writes": writes, "suggestion": None,
            "signature": {"kind": kind, "evidence": evidence or {"room_kind": "ward", "candidates": [BHU3]}, "reusable": True}}


def test_the_signature_is_the_question_kind_and_the_exact_evidence():
    a = LN.signature_id("room_block", {"room_kind": "ward", "candidates": [BHU3]})
    assert a == LN.signature_id("room_block", {"candidates": [BHU3], "room_kind": "ward"})          # key order is not evidence
    assert a != LN.signature_id("room_block", {"room_kind": "ward", "candidates": [BHU3, WT3]})
    assert a != LN.signature_id("unit_place", {"room_kind": "ward", "candidates": [BHU3]})


def test_an_answer_is_reused_only_on_an_exact_match(tmp_path):
    st = LN.Store.load(tmp_path / "store.json")
    st.record(card(), BHU3, source="hospital-a.dxf", date="2026-12-11")
    st.save()
    st = LN.Store.load(tmp_path / "store.json")
    ans, used, disputed = LN.apply_learned([card()], {}, st)
    assert ans == {"room_blocks": {"ward": BHU3}} and disputed == []
    assert used[0]["kind"] == "room_block" and used[0]["answer"] == BHU3 and used[0]["source"] == "hospital-a.dxf"
    other = card(evidence={"room_kind": "ward", "candidates": [BHU3, WT3]})
    assert LN.apply_learned([other], {}, st) == ({}, [], [])
    assert st.entries[used[0]["signature_id"]]["times_applied"] == 1
    not_reusable = dict(card(), signature={"kind": "corridors", "evidence": {"x": 1}, "reusable": False})
    assert st.record(not_reusable, "corridor", source="a", date="d") is None


def test_two_different_answers_make_the_rule_disputed_and_it_is_not_applied(tmp_path):
    st = LN.Store.load(tmp_path / "store.json")
    st.record(card(), BHU3, source="a.dxf", date="2026-12-11")
    sid = st.record(card(), "none", source="b.dxf", date="2026-12-12")
    assert st.entries[sid]["state"] == "DISPUTED" and len(st.entries[sid]["answers"]) == 2
    ans, used, disputed = LN.apply_learned([card()], {}, st)
    assert ans == {} and used == [] and disputed[0]["signature_id"] == sid
    c = card()
    LN.annotate(c, st)
    assert c["earlier_answers"]["state"] == "DISPUTED" and [a["answer"] for a in c["earlier_answers"]["answers"]] == [BHU3, "none"]
    st.settle(sid, BHU3, date="2026-12-13")
    assert st.entries[sid]["state"] == "active" and LN.apply_learned([card()], {}, st)[0] == {"room_blocks": {"ward": BHU3}}
    st.delete(sid)
    assert LN.apply_learned([card()], {}, st) == ({}, [], [])


def test_the_same_answer_twice_is_not_a_dispute(tmp_path):
    st = LN.Store.load(tmp_path / "s.json")
    st.record(card(), BHU3, source="a.dxf", date="d1"); sid = st.record(card(), BHU3, source="b.dxf", date="d2")
    assert st.entries[sid]["state"] == "active" and st.entries[sid]["sources"] == ["a.dxf", "b.dxf"]
    rows = st.listing()
    assert rows[0]["text"] and rows[0]["source"] == "a.dxf" and rows[0]["date"] == "d1" and rows[0]["times_applied"] == 0


def _stage(floors, store, answers=None, name="h.dxf", date="2026-12-11"):
    d = tempfile.mkdtemp()
    p = os.path.join(d, name)
    make_e5(p, floors)
    project = dict(PROJECT, learning_store=store, learning_date=date, question_pictures=False)
    if answers is None:
        answers = LM.settle_recommended(p, os.path.join(d, "q"), unit="m", project=PROJECT)
        answers.pop("_recommended")                     # here they stand for the engineer's answers
    project["legend_answers"] = answers
    model = understand(p, os.path.join(d, "u"), unit="m", project=project, maps=False)
    return LM.run_stage(p, os.path.join(d, "u"), load_state(os.path.join(d, "u")), model, project), answers


def test_answers_learned_on_one_drawing_settle_the_same_questions_on_another(tmp_path):
    store = str(tmp_path / "store.json")
    a, ans_a = _stage(None, store)                                   # the engineer answers hospital A: recorded
    assert a["ready"] and a["learned"]["applied"] == []
    kinds = {e["kind"] for e in json.loads(open(store).read())["entries"].values()}
    assert kinds == {"room_block", "unit_capacity", "unit_place"}
    other = {"title": "FIRST FLOOR PLAN", "corridor_label": "CORRIDOR",
             "bottom": [{"label": "WARD A", "beds": 3, "w": 8.0}, {"label": "ICU 2", "beds": 1}],
             "top": [{"label": "STORE"}, {"label": "WARD B", "beds": 2, "w": 8.0}]}
    b0, _ = _stage([other], None, answers={}, name="b.dxf")          # without the store: everything is asked
    assert {"room_block", "corridors"} <= {c["kind"] for c in b0["R"]["cards"]}
    b, _ = _stage([other], store, answers={}, name="b.dxf")          # with it: only what belongs to this drawing
    assert {c["kind"] for c in b["R"]["cards"]} == {"corridors"}
    assert {x["kind"] for x in b["learned"]["applied"]} >= {"room_block"}
    corr = {"corridors": PR.recommended(b["R"]["cards"], {})["corridors"]}
    b2, _ = _stage([other], store, answers=corr, name="b.dxf")
    assert b2["R"]["units"] and all(u["learned"] for u in b2["R"]["units"])
    assert {c["kind"] for c in b2["R"]["cards"]} <= {"riser", "valve_box"}
    before = json.loads(open(store).read())
    assert all(e["state"] == "active" for e in before["entries"].values())
    assert sum(e["times_applied"] for e in before["entries"].values()) >= 3


def test_times_applied_counts_once_per_drawing_run_not_per_round(tmp_path):
    # integration test of 136f68a: each answer round of one project's drawing applied the entry again and counted again
    st = LN.Store.load(tmp_path / "store.json")
    st.record(card(), BHU3, source="a.dxf", date="d1")
    sid = LN.signature_id("room_block", card()["signature"]["evidence"])
    for _ in range(3):                                   # three rounds (draw, answer, continue) of project P1
        LN.apply_learned([card()], {}, st, run_key="P1")
    assert st.entries[sid]["times_applied"] == 1
    LN.apply_learned([card()], {}, st, run_key="P2")     # another project's drawing
    LN.apply_learned([card()], {}, st, run_key="P2")
    assert st.entries[sid]["times_applied"] == 2 and st.entries[sid]["applied_in"] == ["P1", "P2"]
    st.save()
    assert LN.Store.load(tmp_path / "store.json").listing()[0]["times_applied"] == 2


def test_a_legend_run_counts_by_its_learning_key(tmp_path):
    store = str(tmp_path / "store.json")
    _stage(None, store)                                  # hospital A answered: recorded
    other = {"title": "FIRST FLOOR PLAN", "corridor_label": "CORRIDOR",
             "bottom": [{"label": "WARD A", "beds": 3, "w": 8.0}], "top": [{"label": "WARD B", "beds": 2, "w": 8.0}]}
    d = tempfile.mkdtemp()
    p = os.path.join(d, "b.dxf")
    make_e5(p, [other])
    for i in range(3):                                   # three rounds of one project on one drawing
        project = dict(PROJECT, learning_store=store, learning_date="d", question_pictures=False, legend_answers={}, learning_key="P9")
        model = understand(p, os.path.join(d, f"u{i}"), unit="m", project=project, maps=False)
        LM.run_stage(p, os.path.join(d, f"u{i}"), load_state(os.path.join(d, f"u{i}")), model, project)
    entries = json.loads(open(store).read())["entries"].values()
    applied = [e for e in entries if e["times_applied"]]
    assert applied and all(e["times_applied"] == 1 and e["applied_in"] == ["P9"] for e in applied)


def test_the_legend_stop_reason_names_no_internal_file():
    src = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "medgas_architect", "pipeline.py"), encoding="utf-8").read()
    i = src.index("INCOMPLETE: nothing is routed yet.")
    assert "questions.json" not in src[i:i + 300] and "Answer the legend questions and run again." in src[i:i + 300]
    api = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "medgas_architect", "api.py"), encoding="utf-8").read()
    assert '"open": list((lg.get("stage") or lg).get("why_not_ready") or [])' in api
