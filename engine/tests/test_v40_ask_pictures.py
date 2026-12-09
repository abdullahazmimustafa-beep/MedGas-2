"""4.0: ask_pictures, the picture task for chosen regions outside understand (the crossing stage)."""
import json

import ezdxf
from helpers import PROJECT
from synthetic import make_floor
from medgas_architect.understand.engine import understand, load_state, ask_pictures


class Provider:
    def __init__(self):
        self.calls = 0

    def __call__(self, task, prompt, request):
        self.calls += 1
        return {"contract": "1.0", "task": task, "request_id": request["request_id"],
                "items": [{"ref": it["id"], "decision": "ward", "confidence": 0.95, "why": "test"} for it in request["items"]]}


def _state(tmp_path):
    p = tmp_path / "floor.dxf"
    make_floor(str(p), {"rooms_per_side": 3})
    doc = ezdxf.readfile(str(p))
    for t in list(doc.modelspace().query("TEXT")):
        if t.dxf.text in ("WARD 1", "WARD 3"):
            doc.modelspace().delete_entity(t)
    doc.saveas(str(p))
    understand(str(p), str(tmp_path / "u"), unit="m", project=PROJECT, maps=False)
    st = load_state(tmp_path / "u")
    fid = next(iter(st["spaces"]))
    ids = sorted(r for r, x in st["spaces"][fid].regions.items() if x.kind == "unlabelled" and x.area_m2 >= 4)
    return st, fid, ids


def test_chosen_regions_are_asked_applied_and_replayed(tmp_path):
    st, fid, ids = _state(tmp_path)
    assert ids
    prov = Provider()
    res = ask_pictures(st, {fid: ids}, tmp_path / "q", provider=prov)
    assert prov.calls == 1 == res["calls"]
    assert {(e["floor"], e["region"]) for e in res["entries"]} == {(fid, i) for i in ids}
    assert all(e["kind"] == "ward" and e["applied"] for e in res["entries"]) and res["applied"] == len(ids)
    assert all(st["spaces"][fid].regions[i].kind != "unlabelled" for i in ids)       # applied to the state in memory
    assert (tmp_path / "q" / "agent-decisions.json").exists()
    st2 = load_state(tmp_path / "u")
    again = ask_pictures(st2, {fid: ids}, tmp_path / "q")                      # no provider: the saved answers are used
    assert again["calls"] == 0 and [e["kind"] for e in again["entries"]] == ["ward"] * len(ids)


def test_without_a_provider_nothing_is_applied_and_the_request_is_kept(tmp_path):
    st, fid, ids = _state(tmp_path)
    res = ask_pictures(st, {fid: ids}, tmp_path / "q")
    assert res["applied"] == 0 and all(e["kind"] is None and e["applied"] is False for e in res["entries"])
    assert list((tmp_path / "q" / "agent-requests").glob("*.json"))


def test_small_regions_and_unknown_floors_are_not_asked(tmp_path):
    st, fid, ids = _state(tmp_path)
    res = ask_pictures(st, {fid: ["R-none"], "F-none": ids}, tmp_path / "q", provider=Provider())
    assert res["entries"] == [] and res["calls"] == 0
