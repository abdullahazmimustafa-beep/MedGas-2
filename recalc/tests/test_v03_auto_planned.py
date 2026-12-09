"""0.3: the edit file and the recalculation work for runs the engine planned automatically (unmarked drawing), and
runs made from a marked drawing (equipment mode) give exactly the results of 0.2.

The runs are made here by the engine in this repository (MEDGAS_BUNDLE or ../engine) on a synthetic floor and on the
small marked sample drawing; nothing needs a real hospital drawing."""
import hashlib
import json
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
SAMPLE = REPO / "app" / "build" / "ci" / "sample-8-outlets.dxf"
RECALC_02 = REPO / "bundles" / "medgas-recalc-0.2.zip"
HERE = Path(__file__).resolve().parent
ENGINE = None
for p in sys.path:
    if (Path(p) / "medgas_architect" / "api.py").exists():
        ENGINE = Path(p)
        break
pytestmark = pytest.mark.skipif(ENGINE is None or not (ENGINE / "medgas_architect" / "questions.py").exists() or not (ENGINE / "tests" / "synthetic.py").exists(),
                                  reason="engine 4.0 with its tests/synthetic.py (a repository checkout, or MEDGAS_BUNDLE pointing at one) is not importable")


def _make_floor(path, spec):
    sys.path.insert(0, str(ENGINE / "tests"))
    from synthetic import make_floor
    make_floor(str(path), spec)


@pytest.fixture(scope="module", params=[{"rooms_per_side": 3}, {"rooms_per_side": 4, "unit": "mm", "beds_per_room": 1}], ids=["m-3", "mm-4"])
def auto_run(request, tmp_path_factory):
    from medgas_architect.api import run_job
    d = tmp_path_factory.mktemp("auto")
    drawing = d / "floor.dxf"
    _make_floor(drawing, request.param)
    r = run_job(drawing, d / "run", unit=request.param.get("unit", "m"), mode="auto")
    assert r["status"] == "done" and r["mode"] == "auto-planned", r
    return {"run": d / "run", "drawing": drawing}


@pytest.fixture(scope="module")
def marked_run(tmp_path_factory):
    if not SAMPLE.exists():
        pytest.skip("app/build/ci/sample-8-outlets.dxf is not next to this package")
    from medgas_architect.api import run_job
    d = tmp_path_factory.mktemp("marked")
    r = run_job(SAMPLE, d / "run", unit="m", mode="auto")
    assert r["status"] == "done" and r["mode"] == "equipment", r
    return {"run": d / "run", "drawing": SAMPLE}


def _rows(calc_json):
    """The sized sections of a calculation, independent of the order and numbering of the pieces. The level label is left out:
    the reader of the edit file calls every piece below a valve box "zone" (it cannot tell a room branch from a zone branch);
    lengths, flows and diameters are what the calculation sizes on. Stubs that feed no outlet carry no flow and are left out."""
    out = []
    for gas, g in sorted(calc_json["gases"].items()):
        for r in g["rows"]:
            if not r["demands"]:
                continue                                                 # a stub that feeds no outlet (flow 0): the reader does not take it back
            out.append((gas, r["floor"], tuple(sorted(r["demands"])), round(r["drawn_m"], 6), r["flow_lpm"], r["diameter_mm"]))
        ip = g["index_path"]
        out.append((gas, "index", g["pressure"], ip["demand"], ip["total"], ip["length_m"], ip["within_limit"]))
    return sorted(out, key=repr)


def test_edit_file_from_an_auto_planned_run(auto_run, tmp_path):
    from medgas_recalc.api import export_edit
    from medgas_recalc import config as C, dxf_io
    edit = tmp_path / "EDIT.dxf"
    counts = export_edit(auto_run["run"], auto_run["drawing"], edit, log=lambda *_: None)
    plan = json.loads((auto_run["run"] / "plan.json").read_text())
    net = json.loads((auto_run["run"] / "network.json").read_text())
    outlets = sum(len(z["demands"]) for z in plan["zones"])
    assert outlets > 0 and counts["outlets"] == outlets and counts["route_lines"] > 0 and counts["todo"] == 0
    _, marks = dxf_io.read_edit_file(edit)
    assert len(marks[C.OUTLET_LAYER]) == outlets                         # locked outlets
    assert len(marks[C.BOX_LAYER]) == len(plan["zones"])                 # one valve box per zone
    assert len(marks[C.RISER_LAYER]) == len(net["risers"])               # the riser
    assert len(marks[C.SOURCE_LAYER]) == 1                               # the source


def test_recalculate_an_auto_planned_run_unchanged_routes(auto_run, tmp_path):
    from medgas_recalc.api import export_edit, recalc
    edit, out = tmp_path / "EDIT.dxf", tmp_path / "out"
    export_edit(auto_run["run"], auto_run["drawing"], edit, log=lambda *_: None)
    rep = recalc(auto_run["run"], auto_run["drawing"], edit, out, log=lambda *_: None)
    assert rep["status"] == "done", rep["blocking"]
    assert rep["outlets_with_pipe"] == rep["outlets"] and rep["connected_by_the_engineer"] == 0 and rep["disconnected_by_the_engineer"] == 0
    was = json.loads((auto_run["run"] / "calculation.json").read_text())
    now = json.loads((out / "calculation.json").read_text())
    assert _rows(now) == _rows(was)                                      # the draw's own flows and diameters
    assert (out / "recalc-report.json").exists() and list(out.glob("*-MGA.xlsx")) and list(out.glob("*-MGA.dxf"))
    assert json.loads((out / "plan.json").read_text()).get("mode") == json.loads((auto_run["run"] / "plan.json").read_text()).get("mode")
    assert rep["run_mode"] == "auto-planned"                             # the report says which sizing path was used


def test_the_mode_is_read_from_the_run_and_a_contradiction_stops(auto_run, tmp_path):
    from medgas_recalc import project as PJ
    assert PJ.run_mode(auto_run["run"]) == "auto-planned"
    bad = tmp_path / "bad"
    bad.mkdir()
    (bad / "plan.json").write_text(json.dumps({"zones": []}))
    (bad / "job-result.json").write_text(json.dumps({"mode": "equipment"}))
    with pytest.raises(RuntimeError, match="contradict"):
        PJ.run_mode(bad)
    (bad / "plan.json").write_text(json.dumps({"mode": "sideways", "zones": []}))
    with pytest.raises(RuntimeError, match="sideways"):
        PJ.run_mode(bad)


def test_an_edit_that_breaks_a_route_is_still_reported_for_an_auto_planned_run(auto_run, tmp_path):
    """A different case than the untouched file: the engineer erases every route; nothing is calculated, no guess."""
    import ezdxf
    from medgas_recalc.api import export_edit, recalc
    from medgas_recalc import config as C
    edit, out = tmp_path / "EDIT.dxf", tmp_path / "out"
    export_edit(auto_run["run"], auto_run["drawing"], edit, log=lambda *_: None)
    doc = ezdxf.readfile(edit)
    for e in list(doc.modelspace().query("*")):
        if e.dxf.layer.upper() == C.ROUTE_LAYER:
            doc.modelspace().delete_entity(e)
    doc.saveas(edit)
    rep = recalc(auto_run["run"], auto_run["drawing"], edit, out, log=lambda *_: None)
    assert rep["status"] == "done" and rep["outlets_with_pipe"] == 0 and rep["disconnected_by_the_engineer"] == rep["outlets"]


_DRIVER = r"""
import json, sys
from pathlib import Path
sys.path.insert(0, sys.argv[1]); sys.path.insert(0, sys.argv[2])
from medgas_recalc.api import export_edit, recalc
run, arch, work = sys.argv[3], sys.argv[4], Path(sys.argv[5])
work.mkdir(parents=True, exist_ok=True)
export_edit(run, arch, work / "EDIT.dxf", log=lambda *_: None)
rep = recalc(run, arch, work / "EDIT.dxf", work / "out", log=lambda *_: None)
print(json.dumps({"status": rep["status"], "validation": rep.get("validation"), "issues": rep.get("calculation_issues")}, sort_keys=True, default=str))
"""


def _values(out):
    """Everything a result holds except time stamps: the JSON files and every cell of the workbook."""
    from openpyxl import load_workbook
    res = {}
    for name in ("calculation.json", "network.json", "plan.json", "validation.json"):
        res[name] = hashlib.sha256((out / name).read_bytes()).hexdigest()
    x = next(out.glob("*-MGA.xlsx"))
    wb = load_workbook(x, data_only=False)
    here = str(out)                                                      # the only thing that differs: where the files were written
    res["xlsx"] = {ws.title: [[(c.value.replace(here, "<out>") if isinstance(c.value, str) else c.value) for c in row] for row in ws.iter_rows()]
                   for ws in wb.worksheets}
    return res


def test_equipment_runs_unchanged(marked_run, tmp_path):
    if not RECALC_02.exists():
        pytest.skip("bundles/medgas-recalc-0.2.zip is not next to this package")
    """Same marked run, same edit: 0.2 (from its release ZIP) and 0.3 give the same results."""
    old = tmp_path / "v02"
    with zipfile.ZipFile(RECALC_02) as z:
        z.extractall(old)
    old_pkg = next(old.iterdir())
    new_pkg = HERE.parent
    outs = {}
    for tag, pkg in (("old", old_pkg), ("new", new_pkg)):
        r = subprocess.run([sys.executable, "-I", "-c", _DRIVER, str(pkg), str(ENGINE), str(marked_run["run"]), str(marked_run["drawing"]), str(tmp_path / tag)],
                           capture_output=True, text=True)
        assert r.returncode == 0, r.stderr[-2000:]
        outs[tag] = (json.loads(r.stdout.strip().splitlines()[-1]), _values(tmp_path / tag / "out"))
    assert outs["old"][0]["status"] == "done"
    assert outs["new"][0] == outs["old"][0]
    for k in outs["old"][1]:
        if k == "xlsx":
            for sheet, rows in outs["old"][1]["xlsx"].items():
                diffs = [(a, b) for a, b in zip(rows, outs["new"][1]["xlsx"][sheet]) if a != b]
                assert not diffs and len(rows) == len(outs["new"][1]["xlsx"][sheet]), (sheet, diffs[:3])
        else:
            assert outs["new"][1][k] == outs["old"][1][k], k
