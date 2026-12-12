"""Engine 5.0 in the application: a draw job of a legend project reaches the engine's run_job with mode="legend" and the
application's learning store; any other draw keeps mode "auto"; an engine without the legend mode is never asked for it."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import job  # noqa: E402

FAKE = '''
import json
def run_job(drawing, out, *, unit, hospital_beds=None, agent="none", project=None, cache_dir=None, rules_file=None, answers_file=None, mode="auto"%s):
    rec = dict(drawing=drawing, unit=unit, mode=mode, answers_file=answers_file, project=project%s)
    open(str(out) + "/called.json", "w").write(json.dumps(rec))
    return {"status": "done", "mode": mode}
'''


def _engine(tmp, legend):
    pkg = tmp / ("eng5" if legend else "eng4") / "medgas_architect"
    pkg.mkdir(parents=True)
    (pkg / "__init__.py").write_text("")
    (pkg / "api.py").write_text(FAKE % ((", learning_store=None", ", learning_store=learning_store") if legend else ("", "")))
    return pkg.parent


def _run(tmp, eng, spec_extra):
    for m in [m for m in sys.modules if m.startswith("medgas_architect")]:
        del sys.modules[m]
    sys.path.insert(0, str(eng))
    try:
        out = tmp / ("out_" + eng.name + "_" + str(len(list(tmp.iterdir()))))
        out.mkdir()
        spec = dict({"drawing": "x.dxf", "unit": "m", "answers": None}, **spec_extra)
        job._draw(spec, out)
        return json.loads((out / "called.json").read_text())
    finally:
        sys.path.remove(str(eng))
        for m in [m for m in sys.modules if m.startswith("medgas_architect")]:
            del sys.modules[m]


def test_a_legend_draw_reaches_mode_legend_with_the_learning_store(tmp_path):
    eng = _engine(tmp_path, True)
    rec = _run(tmp_path, eng, {"mode": "legend", "learning_store": "/data/learning.json"})
    assert rec["mode"] == "legend" and rec["learning_store"] == "/data/learning.json"
    rec = _run(tmp_path, eng, {})
    assert rec["mode"] == "auto" and rec["learning_store"] is None


def test_a_legend_draw_passes_the_project_as_the_learning_key(tmp_path):
    # learned answers are counted once per project, not once per answer round (integration test of 136f68a)
    eng = _engine(tmp_path, True)
    rec = _run(tmp_path, eng, {"mode": "legend", "learning_store": "/d/l.json", "learning_key": "P20261211"})
    assert rec["project"] == {"learning_key": "P20261211"}
    rec = _run(tmp_path, eng, {"learning_key": "P20261211"})          # not a legend draw: nothing about the store
    assert rec["project"] is None
    main = (Path(__file__).resolve().parents[2] / "main.js").read_text(encoding="utf-8")
    assert "spec.learning_key = projectId;" in main


def test_an_engine_without_the_legend_mode_is_run_as_before(tmp_path):
    eng = _engine(tmp_path, False)
    rec = _run(tmp_path, eng, {"mode": "legend", "learning_store": "/data/learning.json"})
    assert rec["mode"] == "auto"


def test_a_standard_block_picture_is_drawn_from_the_bundle_legend(tmp_path):
    import subprocess
    eng = Path(__file__).resolve().parents[3] / "engine"
    names = [b["name"] for b in json.loads((eng / "medgas_architect" / "legend" / "legend.json").read_text(encoding="utf-8"))["blocks"]]
    out = tmp_path / "p.png"
    p = subprocess.run([sys.executable, "-B", str(Path(job.__file__).parent / "legendpic.py"), str(eng), names[0], str(out)], capture_output=True, text=True, timeout=120)
    res = json.loads(p.stdout.strip().splitlines()[-1])
    assert res["ok"] and res["segments"] > 10 and out.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"
    p = subprocess.run([sys.executable, "-B", str(Path(job.__file__).parent / "legendpic.py"), str(eng), "No Such Block", str(tmp_path / "q.png")], capture_output=True, text=True, timeout=120)
    assert json.loads(p.stdout.strip().splitlines()[-1]) == {"ok": False, "error": "no such block in the legend"}


def test_a_legend_project_through_the_app_answers_reaches_a_result(tmp_path):
    """The real engine (source tree) in legend mode through job._draw, answered round by round with the app's own answers
    code (lib/answers.js, via node): every answers file the app writes is accepted by the engine. Engine 5.2: one page
    of questions, then every unit has a pipe. Missing flow formulas and unverified isolation still require review."""
    import shutil
    import subprocess
    import pytest
    if not shutil.which("node"):
        pytest.skip("node is not installed")
    eng = Path(__file__).resolve().parents[3] / "engine"
    sys.path.insert(0, str(eng / "tests"))
    from synthetic_e5 import make_e5
    from test_v50_end_to_end import FLOORS
    drawing = tmp_path / "hospital.dxf"
    make_e5(str(drawing), FLOORS)
    helper = Path(__file__).resolve().parents[2] / "test" / "fixtures" / "answer_legend.js"
    for m in [m for m in sys.modules if m.startswith("medgas_architect")]:
        del sys.modules[m]
    sys.path.insert(0, str(eng))
    store = tmp_path / "learning" / "learning-store.json"
    answers, copy, res = tmp_path / "answers.json", None, None
    try:
        for rnd in range(8):
            out = tmp_path / ("out%d" % rnd)
            out.mkdir()
            res = job._draw({"drawing": str(drawing), "unit": "m", "answers": str(copy) if copy else None, "mode": "legend", "learning_store": str(store)}, out)
            assert "answers file was not used" not in res.get("message", ""), res["message"]
            assert "legend" in res, res
            if not res["legend"]["open_questions"]:
                break
            q = json.loads((out / "questions.json").read_text(encoding="utf-8"))
            assert q["stage"] == "legend" and q["cards"]
            copy = tmp_path / ("engine-answers%d.json" % rnd)
            p = subprocess.run(["node", str(helper), str(out / "questions.json"), str(answers), str(copy)], capture_output=True, text=True, timeout=60)
            assert p.returncode == 0, p.stderr
            if q.get("one_round"):                      # engine 5.2: Continue ends the one round (main.js, AN.roundDone)
                a = json.loads(copy.read_text(encoding="utf-8"))
                a.setdefault("legend", {})["_round_done"] = True
                copy.write_text(json.dumps(a), encoding="utf-8")
        assert res["status"] == "done" and not res["legend"]["open_questions"], res.get("message")
        # One answered page routes all 18 units. Two boxes lack AGSS valves and
        # the treatment department has no approved formulas for three services.
        legend = res["legend"]
        assert rnd == 1 and legend["route_levels"]["none"] == 0
        assert legend["complete"] == legend["units"] == res["outlets"]["routed"] == res["outlets"]["marked"] == 18
        assert legend["status"] == "INCOMPLETE", legend["headline"]
        fixes = [i for i in legend["items"] if i["level"] == "fix"]
        assert {i["gas"] for i in fixes if i["code"] == "I-PRESSURE"} == {"CO2", "N2O", "SA7"}
        gaps = [i for i in fixes if i["code"].startswith("P-AVSUGAS-")]
        assert len(gaps) == 2 and all("AGSS" in i["message"] for i in gaps)
        assert json.loads(store.read_text(encoding="utf-8"))["entries"]      # the engineer's reusable answers were learned
        assert json.loads(answers.read_text(encoding="utf-8"))["legend"]["corridors"]
    finally:
        sys.path.remove(str(eng))
        for m in [m for m in sys.modules if m.startswith("medgas_architect")]:
            del sys.modules[m]


def _prepared_drawing(tmp_path):
    eng = Path(__file__).resolve().parents[3] / "engine"
    sys.path.insert(0, str(eng / "tests")); sys.path.insert(0, str(eng))      # one entry each, removed again by the test
    from synthetic_e5 import make_e5
    from test_v50_check import _prepared
    drawing = tmp_path / "prepared.dxf"
    truth = make_e5(str(drawing), save=False)
    _prepared(truth["doc"]); truth["doc"].saveas(str(drawing))
    return eng, drawing


def test_the_check_of_a_legend_project_speaks_of_standard_blocks_never_of_marked_drawing_groups(tmp_path):
    """Fix round of 2026-12-11. The check of an engine-5.0 project ran the marked-drawing reader: standard units were
    "outside every MG-ZONE polygon: will not be drawn" and old-name blocks "ignored". The check job of a legend project
    reaches the engine's legend check; the same drawing checked as a marked drawing still shows why it was wrong."""
    import check
    eng, drawing = _prepared_drawing(tmp_path)
    for m in [m for m in sys.modules if m.startswith("medgas_architect")]:
        del sys.modules[m]
    try:
        (tmp_path / "o1").mkdir(); (tmp_path / "o2").mkdir()
        res = job._check({"drawing": str(drawing), "unit": "m", "beds": None, "mode": "legend"}, tmp_path / "o1")
        rep = res["check"]
        assert res["status"] == "checked" and rep["mode"] == "legend" and rep["ready"] is True
        codes = [i["code"] for i in rep["items"]]
        assert codes == ["legend_unknown_block", "legend_recognised", "legend_drawn_valve_boxes"]
        assert not set(codes) & set(c for c, _ in check.KINDS.values()) and "MG-ZONE" not in json.dumps(res)
        unknown = rep["items"][0]
        assert unknown["n"] == 4 and [(x["name"], x["count"]) for x in unknown["names"]] == [("ZZ MODULE 2 GAS", 3), ("BIG TANK 9", 1)]
        assert all(w["xy"] and w["id"] for w in unknown["where"])                 # every place can be shown on the drawing
        blocks = {b["name"]: b for b in rep["items"][1]["legend_blocks"]}
        assert blocks["Patient BHU 3 GASES"]["count"] == 3 and blocks["Patient BHU 3 GASES"]["evidence"] == {"name": 2, "alias name": 1}
        assert rep["counts"]["units"] == 3 and rep["counts"]["valve_boxes"] == 1 and rep["counts"]["questions"] >= 3
        assert "3 unit(s)" in res["message"] and not (tmp_path / "o1" / "state.pkl").exists()
        old = job._check({"drawing": str(drawing), "unit": "m", "beds": None}, tmp_path / "o2")["check"]      # not a legend project
        assert old.get("mode") != "legend" and "no_zone" in [i["code"] for i in old["items"]]
    finally:
        for p in (str(eng), str(eng / "tests")):
            sys.path.remove(p)                                # the entry this test added; another module's own stays
        for m in [m for m in sys.modules if m.startswith("medgas_architect")]:
            del sys.modules[m]
    main = (Path(__file__).resolve().parents[2] / "main.js").read_text(encoding="utf-8")
    assert "if (kind === 'check' && legendRun(p, b)) spec.mode = 'legend';" in main
