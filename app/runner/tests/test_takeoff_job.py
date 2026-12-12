"""The calculation-only job (kind "takeoff") through job.py with the installed engine and takeoff bundles, on the
reviewer's acceptance drawing of the takeoff bundle. The stamp names no project step: the takeoff is outside the five."""
import hashlib
import json
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import job  # noqa: E402

REPO = Path(__file__).resolve().parents[3]
ENGINE = REPO / "engine"
TAKEOFF = REPO / "takeoff"
ACCEPT = TAKEOFF / "tests" / "acceptance"


def _load(name, path):
    """A build script by file path under its own module name (the engine's and the takeoff's share a file name)."""
    import importlib.util
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_the_takeoff_is_stamped_calculation_only_without_a_step_number():
    assert job.stage_name("takeoff") == "Calculation only"
    assert len(job.load_steps()) == 5
    assert all("takeoff" not in (s.get("kinds") or {}) for s in job.load_steps())
    assert job.stage_name("draw") == "3 draw and calculate"          # the five steps keep their numbers


def test_the_bundle_zip_is_reproducible_and_matches_the_feed(tmp_path):
    build_bundle = _load("takeoff_build_bundle", TAKEOFF / "tools" / "build_bundle.py").build_bundle
    a, b = tmp_path / "a.zip", tmp_path / "b.zip"
    assert build_bundle(TAKEOFF, a) == build_bundle(TAKEOFF, b) == hashlib.sha256(a.read_bytes()).hexdigest()
    shipped = REPO / "bundles" / "medgas-takeoff-0.1.1.zip"
    feed = json.loads((REPO / "updates.json").read_text(encoding="utf-8"))
    entry = next(x for x in feed["more_bundles"] if x["name"] == "medgas-takeoff" and x["version"] == "0.1.1")
    assert entry["file"] == "bundles/medgas-takeoff-0.1.1.zip" and entry["needs"] == "medgas-architect 4.1" and entry["min_app"] == "2.0.0-alpha.10"
    assert entry["sha256"] == hashlib.sha256(shipped.read_bytes()).hexdigest() == hashlib.sha256(a.read_bytes()).hexdigest()
    assert entry["bytes"] == shipped.stat().st_size


@pytest.fixture(scope="module")
def installed(tmp_path_factory):
    import bundle as B
    build_engine = _load("engine_build_bundle", ENGINE / "tools" / "build_bundle.py").build_bundle
    root = tmp_path_factory.mktemp("bundles")
    v = (ENGINE / "VERSION").read_text().strip()
    ez = root / ("medgas-architect-v%s.zip" % v)
    build_engine(ENGINE, ez)
    assert B.install(ez, root / "installed")["ok"]
    tz = root / "medgas-takeoff-0.1.1.zip"
    _load("takeoff_build_bundle", TAKEOFF / "tools" / "build_bundle.py").build_bundle(TAKEOFF, tz)
    res = B.install(tz, root / "installed")
    assert res["ok"], res
    assert res["bundle"]["name"] == "medgas-takeoff" and res["bundle"]["version"] == "0.1.1"
    return root / "installed" / "medgas-architect" / v, root / "installed" / "medgas-takeoff" / "0.1.1"


def run_job(tmp, engine, helper, drawing, answers=None, tag="a", unit="cm"):
    out = tmp / ("out_" + tag)
    spec = {"kind": "takeoff", "bundle_dir": str(engine), "helper_dir": str(helper), "drawing": str(drawing), "out": str(out),
            "unit": unit, "answers": str(answers) if answers else None, "app_version": "t", "run_id": "R-" + tag}
    f = tmp / ("spec_%s.json" % tag)
    f.write_text(json.dumps(spec), encoding="utf-8")
    p = subprocess.run([sys.executable, "-B", str(Path(job.__file__)), str(f)], capture_output=True, text=True, timeout=900, cwd=str(tmp))
    line = next(x for x in reversed(p.stdout.splitlines()) if x.startswith("MEDGAS-RESULT "))
    res = json.loads(line[len("MEDGAS-RESULT "):])
    assert json.loads((out / "job-result.json").read_text(encoding="utf-8"))["status"] == res["status"]
    return res, out


def test_a_takeoff_job_end_to_end_with_the_stamped_workbook(installed, tmp_path):
    import openpyxl
    engine, helper = installed
    sys.path.insert(0, str(ACCEPT))
    sys.path.insert(0, str(engine))                 # the reviewer's expected values call the (installed) engine directly
    import organised_fixture as F
    import expected as X
    d = tmp_path / "input"
    d.mkdir()
    drawing = d / "organised_base.dxf"
    F.build(str(drawing))
    before = hashlib.sha256(drawing.read_bytes()).hexdigest()
    # first run: nothing confirmed yet, the layer questions
    res, out = run_job(tmp_path, engine, helper, drawing, tag="q")
    assert res["status"] == "questions" and res["stage"] == "takeoff" and res["takeoff"]["questions"] > 0
    assert res["stamp"]["stage"] == "Calculation only" and res["stamp"]["written"]["xlsx"] == "ok"
    # the engineer answers with the recommended options
    qd = json.loads((out / "questions.json").read_text(encoding="utf-8"))
    sys.path.insert(0, str(helper))
    from medgas_takeoff import answers as A
    af = tmp_path / "answers.json"
    af.write_text(json.dumps(A.from_questions(qd["questions"] + qd["items_to_check_questions"])), encoding="utf-8")
    res, out = run_job(tmp_path, engine, helper, drawing, af, tag="done")
    assert res["status"] == "done" and res["takeoff"]["result"] == "COMPLETE"
    stamp = res["stamp"]
    assert stamp["stage"] == "Calculation only" and stamp["helper"] == "medgas-takeoff 0.1.1" and stamp["bundle"] == "medgas-architect " + (ENGINE / "VERSION").read_text().strip()
    assert stamp["input_sha256"] == before and stamp["drawing_unit"] == "cm" and stamp["written"] == {"xlsx": "ok", "dxf": None}
    wb = openpyxl.load_workbook(res["files"]["xlsx"])
    info = {r[0]: r[1] for r in wb["MedGas Info"].iter_rows(values_only=True)}
    assert info["stage"] == "Calculation only" and info["helper"] == "medgas-takeoff 0.1.1"
    sm = wb["Summary"]
    assert sm["A1"].value == "COMPLETE"
    head = next(r for r in range(1, sm.max_row + 1) if sm.cell(r, 1).value == "Gas")
    col = {sm.cell(head, c).value: c for c in range(1, sm.max_column + 1)}
    row = {sm.cell(r, 1).value: r for r in range(head + 1, sm.max_row + 1)}
    assert sm.cell(row["O2"], col["Source flow (L/min)"]).value == pytest.approx(X.expected("O2")["source_flow"], abs=0.01)
    assert sm.cell(row["VAC"], col["Index path drop"]).value == pytest.approx(X.expected("VAC")["index"]["total"], abs=1e-3)
    assert hashlib.sha256(drawing.read_bytes()).hexdigest() == before and sorted(p.name for p in d.iterdir()) == ["organised_base.dxf"]


def test_unit_words_become_metres_per_drawing_unit():
    assert [job.takeoff_unit(u) for u in ("m", "cm", "mm", 0.01, "0.001")] == [1.0, 0.01, 0.001, 0.01, 0.001]
    with pytest.raises(ValueError):
        job.takeoff_unit("inch")


def test_a_numeric_unit_runs_and_a_wrong_unit_stops_with_the_units_that_would_pass(installed, tmp_path):
    engine, helper = installed
    sys.path.insert(0, str(ACCEPT))
    import organised_fixture as F
    d = tmp_path / "input"
    d.mkdir()
    drawing = d / "organised_base.dxf"
    F.build(str(drawing))                                   # 0.01 m per drawing unit
    res, out = run_job(tmp_path, engine, helper, drawing, tag="num", unit=0.01)
    assert res["status"] == "questions"                     # "other": metres per drawing unit as a number
    res, out = run_job(tmp_path, engine, helper, drawing, tag="bad", unit=0.1)
    assert res["status"] == "stopped"
    assert res["takeoff"]["units_that_pass"] == [0.01]
