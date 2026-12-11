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
    rec = dict(drawing=drawing, unit=unit, mode=mode, answers_file=answers_file%s)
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
