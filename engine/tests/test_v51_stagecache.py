"""Engine 5.1, the project's stage cache (owner's requirement of 2026-12-11 22:13): a round of answers recomputes only
what it can change. Correctness first: the cached, incremental result equals a full recompute (canonical JSON)."""
import copy
import json
import os
import sys
import tempfile

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from synthetic_e5 import make_e5, WARD_FLOOR                                  # noqa: E402
from test_v50_corridor_routing import floor                                    # noqa: E402
from medgas_architect.pipeline import run                                     # noqa: E402
from medgas_architect import legend_mode as LM                                # noqa: E402

RUN = {"programme": {"approved": True, "source": "synthetic test"}}
COMPARED = ("network.json", "calculation.json", "legend-result.json", "questions.json", "check-items.json", "validation.json")


def canon(path):
    def strip(o):
        if isinstance(o, dict):
            return {k: strip(v) for k, v in o.items() if k not in ("seconds", "elapsed_s", "s", "input", "run", "questions", "file")}
        if isinstance(o, list):
            return [strip(x) for x in o]
        return o
    return json.dumps(strip(json.load(open(path))), sort_keys=True, ensure_ascii=False)


@pytest.fixture(scope="module")
def hospital():
    d = tempfile.mkdtemp()
    p = os.path.join(d, "h.dxf")
    make_e5(p, [WARD_FLOOR, dict(WARD_FLOOR, title="SECOND FLOOR PLAN")])
    ans = LM.settle_recommended(p, os.path.join(d, "q"), unit="m", project=RUN)
    ans.pop("_recommended", None)
    return d, p, ans


def go(p, out, ans, cache, project=None):
    pr = dict(RUN, legend_answers=ans, **(project or {}))
    if cache is None:
        pr["stage_cache"] = False
        cache = tempfile.mkdtemp()                         # extraction and reply caches only, no stage cache
    r = run(p, out, unit="m", project=pr, maps=False, legend=True, cache_dir=cache)
    return r, json.load(open(os.path.join(out, "stage-cache.json")))


def box_key(ans, floor_name):
    return sorted(k for k in ans["valve_boxes"] if k.startswith(floor_name))[0]


def test_incremental_rounds_equal_a_full_recompute_and_reuse_what_is_unchanged(hospital):
    d, p, ans = hospital
    cache = tempfile.mkdtemp()
    a_f1 = copy.deepcopy(ans); a_f1["valve_boxes"][box_key(ans, "FIRST FLOOR PLAN")] = "skip"           # touches F1 only
    a_f2 = copy.deepcopy(a_f1); a_f2["valve_boxes"][box_key(ans, "SECOND FLOOR PLAN")] = "skip"        # then F2 only
    seq = [ans, a_f1, a_f2, ans]
    reports = []
    for i, a in enumerate(seq):
        _, rep = go(p, os.path.join(d, f"c{i}"), a, cache)
        _, rep_full = go(p, os.path.join(d, f"f{i}"), a, None)
        assert rep_full["on"] is False
        for n in COMPARED:
            assert canon(os.path.join(d, f"c{i}", n)) == canon(os.path.join(d, f"f{i}", n)), f"round {i}: {n} differs from a full recompute"
        reports.append(rep)
    assert reports[0]["reused"] == [] and "reading" in reports[0]["recomputed"]
    r1 = reports[1]                                          # an answer on F1: F2's routing is reused
    assert "routing:F2" in r1["reused"] and "routing:F1" in r1["recomputed"] and "reading" in r1["reused"] and "recognition" in r1["reused"]
    r2 = reports[2]
    assert "routing:F1" in r2["reused"] and "routing:F2" in r2["recomputed"]
    r3 = reports[3]                                          # back to the first answers: everything is reused
    assert r3["recomputed"] == [], r3


def test_a_floor_independent_answer_invalidates_every_floor_and_a_reading_answer_everything(hospital):
    d, p, ans = hospital
    cache = tempfile.mkdtemp()
    go(p, os.path.join(d, "g0"), ans, cache)
    a2 = dict(copy.deepcopy(ans), legend_blocks=dict(ans.get("legend_blocks") or {}, **{"A BLOCK NOT DRAWN": "none"}))   # block identity
    _, rep = go(p, os.path.join(d, "g1"), a2, cache)
    assert {"routing:F1", "routing:F2", "tail"} <= set(rep["recomputed"]) and "reading" in rep["reused"]
    _, rep = go(p, os.path.join(d, "g2"), ans, cache, project={"frame_answers": [{"bbox_m": [900, 900, 901, 901], "answer": "building"}]})
    assert {"reading", "routing:F1", "routing:F2", "tail", "visual"} <= set(rep["recomputed"]), rep
    _, rep_full = go(p, os.path.join(d, "g3"), ans, None, project={"frame_answers": [{"bbox_m": [900, 900, 901, 901], "answer": "building"}]})
    for n in COMPARED:
        assert canon(os.path.join(d, "g2", n)) == canon(os.path.join(d, "g3", n)), n


def test_nothing_is_reused_by_another_engine_or_another_drawing(hospital, monkeypatch):
    d, p, ans = hospital
    cache = tempfile.mkdtemp()
    go(p, os.path.join(d, "h0"), ans, cache)
    import medgas_architect.stagecache as SCm
    monkeypatch.setattr(SCm, "_IDENTITY", "5.1+another-build")
    _, rep = go(p, os.path.join(d, "h1"), ans, cache)
    assert rep["reused"] == []
    monkeypatch.setattr(SCm, "_IDENTITY", None)
    q = os.path.join(d, "copy.dxf")
    data = open(p, "rb").read()
    open(q, "wb").write(data + b"\n999\nchanged\n")             # another file (a comment group at the end)
    _, rep = go(q, os.path.join(d, "h2"), ans, cache)
    assert rep["reused"] == []
