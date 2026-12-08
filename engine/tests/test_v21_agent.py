"""v2.1 live-agent integration, with a stand-in provider (no network in tests).
Policy chosen by the engineer's representative (2026-11-29): an agent answer with confidence 'high' counts as
confirmed but is labelled confirmed_by='agent'; any lower confidence keeps the demand 'proposed'."""
import json, os, tempfile
import ezdxf
from helpers import make_floor
from medgas_architect.understand.engine import understand, load_state
from medgas_architect.agent import providers as PV

DEPT = {"YATAKLI SERVIS": "ward", "YOGUN BAKIM": "critical"}


class FakeProvider:
    """Answers like a model would, from the text it is sent. Records every call."""
    def __init__(self, conf="high"):
        self.conf, self.calls = conf, []

    def __call__(self, task, prompt, request):
        self.calls.append((task, prompt, request))
        items = []
        for it in request["items"]:
            if task == "room_department":
                key = " ".join(it["text"].upper().split()[:2])
                items.append({"ref": it["id"], "decision": DEPT.get(key, "non_clinical"), "confidence": self.conf, "why": "test"})
            else:
                items.append({"ref": it["id"], "decision": "cannot_tell", "confidence": "low", "why": "test"})
        return {"contract": "1.0", "task": task, "request_id": request["request_id"], "items": items}


def _floor(n=3):
    d = tempfile.mkdtemp(); p = os.path.join(d, "f.dxf")
    truth = make_floor(p, {"rooms_per_side": n})
    doc = ezdxf.readfile(p)
    for e in doc.modelspace().query("TEXT"):
        e.dxf.text = e.dxf.text.replace("WARD", "YATAKLI SERVIS").replace("ICU", "YOGUN BAKIM")
    doc.saveas(p)
    return truth, p, d


def _run(provider):
    truth, p, d = _floor()
    understand(p, os.path.join(d, "u"), unit="m", project={"programme": {"approved": True}}, provider=provider, maps=False)
    return truth, load_state(os.path.join(d, "u")), d


def test_without_agent_unknown_language_labels_confirm_nothing():
    truth, S, _ = _run(None)
    assert not [x for x in S["demands"] if x.status == "confirmed_required"]


def test_high_confidence_agent_answers_confirm_and_are_labelled_agent():
    fp = FakeProvider("high")
    truth, S, _ = _run(fp)
    conf = [x for x in S["demands"] if x.status == "confirmed_required"]
    assert len(conf) == len(truth["positions"])
    assert {x.confirmed_by for x in conf} == {"agent"}
    assert {x.department for x in conf} == {"ward", "critical"}


def test_lower_confidence_agent_answers_stay_proposed():
    truth, S, _ = _run(FakeProvider("medium"))
    pos = [x for x in S["demands"] if x.position_type == "patient_bed"]
    assert pos and all(x.status == "proposed" for x in pos)
    assert all(x.department in ("ward", "critical") for x in pos)


def test_request_carries_request_id_and_allowed_decisions_are_stated_to_the_model():
    fp = FakeProvider()
    _run(fp)
    task, prompt, req = fp.calls[0]
    system = PV.system_prompt(task, prompt)
    assert "request_id" in req and len(req["request_id"]) >= 8
    assert "ward" in system and "cannot_tell" in system and '"contract": "1.0"' in system


def test_large_label_sets_are_sent_in_batches():
    from medgas_architect.understand import vision as V
    labels = [(f"label {i}", f"Label {i}", 1, []) for i in range(450)]
    batches = V.room_label_batches(labels, size=100)
    assert len(batches) == 5 and all(len(r["items"]) <= 100 for r, _ in batches)
    ids = [i for _, idx in batches for i in idx]
    assert len(ids) == len(set(ids)) == 450


def test_symbol_family_requests_are_batched_with_few_images_each():
    from medgas_architect.understand import engine as E
    chunks = E._chunks(list(range(53)), 20)
    assert [len(c) for c in chunks] == [20, 20, 13] and sum(chunks, []) == list(range(53))


def test_room_label_request_ids_are_unchanged_for_recorded_decisions():
    from medgas_architect.understand import vision as V
    req, index = V.room_label_request([("a", "A", 1, []), ("b", "B", 2, [])])
    assert [i["id"] for i in req["items"]] == ["LBL001", "LBL002"]          # v1.0/v2.0 cache keys depend on these ids


def test_operating_and_examination_tables_are_not_vetoed():
    import json, re
    from medgas_architect.understand.classify import _rx_not_patient
    from medgas_architect.understand.extract import conventions
    rx = _rx_not_patient(conventions())
    for name in ("Operating Table", "OPERATING TABLE 2", "Examination Table", "Surgical table"):
        assert not rx.search(name), name
    for name in ("Over bed table 1", "Side Table", "Meeting Table 100x195"):
        assert rx.search(name), name


def test_recorded_review_decisions_survive_a_prompt_change_but_model_answers_do_not():
    import tempfile
    from medgas_architect.agent.exchange import Exchange
    ex = Exchange(tempfile.mkdtemp())
    ex.remember("room_label", "OPR", {"ref": "L1", "decision": "theatre", "confidence": "high", "why": "[development-session review] operating room"}, "old prompt")
    ex.remember("room_label", "XRAY", {"ref": "L2", "decision": "radiology", "confidence": "high", "why": "model said so"}, "old prompt")
    got = ex.recall("room_label", "new improved prompt")
    assert "OPR" in got and "XRAY" not in got
