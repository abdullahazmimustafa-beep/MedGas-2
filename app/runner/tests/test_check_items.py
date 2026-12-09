"""Engine 4.0 task M in the runner: the questions stage reports a card about an answered subject (I-ANSWERS), and a
result rebuilt from a run folder (repair, recalc) carries the run's own check items, states and message."""
import json
import sys
from pathlib import Path

import ezdxf
import pytest

HERE = Path(__file__).resolve().parent
RUNNER = HERE.parent
REPO = RUNNER.parent.parent
ENGINE = REPO / "engine"
sys.path.insert(0, str(RUNNER))
sys.path.insert(0, str(ENGINE))
sys.path.insert(0, str(ENGINE / "tests"))

import job as J                          # noqa: E402
import summary                           # noqa: E402
from synthetic import make_floor         # noqa: E402


@pytest.fixture(scope="module")
def unnamed(tmp_path_factory):
    p = tmp_path_factory.mktemp("dwg") / "floor.dxf"
    make_floor(str(p), {"rooms_per_side": 3})
    doc = ezdxf.readfile(str(p))
    for t in list(doc.modelspace().query("TEXT")):
        if t.dxf.text == "WARD 1":
            doc.modelspace().delete_entity(t)
    doc.saveas(str(p))
    return p


def _spec(drawing, out, **kw):
    return dict({"kind": "questions", "stage": "reading", "drawing": str(drawing), "out": str(out), "unit": "m", "beds": None, "agent": "none"}, **kw)


def test_reading_cards_without_answers_give_no_item(unnamed, tmp_path):
    res = J._questions(_spec(unnamed, tmp_path / "q"), tmp_path / "q")
    assert res["status"] == "questions" and res["for_engineer"] == []


def test_a_card_asked_again_after_its_answer_is_an_item(unnamed, tmp_path):
    res = J._questions(_spec(unnamed, tmp_path / "q1"), tmp_path / "q1")
    card = next(c for c in json.loads((tmp_path / "q1" / "questions.json").read_text())["cards"] if c["kind"] == "room_kind_unnamed")
    s = card["subjects"][0]
    # the engineer answered this room, but the answer names a region id the drawing no longer has: it cannot apply
    answers = {"format": "medgas-answers/1.0",
               "regions": [{"floor": s["floor"], "region": "R999", "kind": "ward", "signature": s["signature"]}]}
    af = tmp_path / "answers.json"
    af.write_text(json.dumps(answers))
    res = J._questions(_spec(unnamed, tmp_path / "q2", answers=str(af)), tmp_path / "q2")
    it = [x for x in res["for_engineer"] if x["code"] == "I-ANSWERS"]
    assert len(it) == 1 and it[0]["level"] == "confirm" and it[0]["where_m"] == s["signature"]["centroid_m"]
    assert "item(s) to check" in res["message"]


def test_a_result_rebuilt_from_a_run_folder_carries_its_check(tmp_path):
    out = tmp_path / "run"
    out.mkdir()
    (out / "x-MGA.dxf").write_text("0\nEOF\n"); (out / "x-MGA.xlsx").write_bytes(b"")
    (out / "validation.json").write_text(json.dumps({"summary": {"connection_rate": "4/5", "pressure_within_limit": {"VAC": False}}}))
    (out / "network.json").write_text(json.dumps({"floors": {}}))
    (out / "plan.json").write_text(json.dumps({"unresolved": [{"id": "P-RISER", "decision": "riser", "proposal": "at source"}]}))
    item = {"id": "I-PRESSURE-VAC", "question": "q", "note": "n", "code": "I-PRESSURE", "level": "fix", "gas": "VAC",
            "floor": "F1", "where_m": [1.0, 2.0], "message": "n"}
    (out / "check-items.json").write_text(json.dumps({"items": [item], "not_routed": [{"id": "D5", "floor": "F1", "reason": "r", "where_m": [3, 4]}],
                                                      "state_counts": {"settled": 4, "assumed": 0, "unknown": 0, "failed": 1}}))
    res = summary.result_from_out(out)
    assert res["outlets"]["not_routed"][0]["id"] == "D5" and res["outlets"]["states"]["failed"] == 1
    assert [x["id"] for x in res["for_engineer"]] == ["P-RISER", "I-PRESSURE-VAC"]
    assert res["message"].startswith("Done with 3 items to check")
