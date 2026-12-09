"""The stage written into the stamp of every output Excel and DXF is the step's number and name in the app's one step
list (renderer/steps.js), the same list the interface draws (fix round 1, owner's addition)."""
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import job

STEPS_JS = Path(__file__).resolve().parents[2] / "renderer" / "steps.js"


def test_every_kind_is_stamped_with_its_step_number_and_name():
    assert {k: job.stage_name(k) for k in ("check", "questions", "draw", "repair", "edit", "recalc")} == {
        "check": "1 drawing check", "questions": "2 questions", "draw": "3 draw and calculate",
        "repair": "4 complete connections", "edit": "5 edit file", "recalc": "5 recalculate"}


def test_no_second_list_in_the_runner():
    src = (Path(job.__file__)).read_text(encoding="utf-8")
    assert "STAGE_NAME = {" not in src and "0b questions" not in src and "drawing check" not in src


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_the_runner_reads_the_list_the_interface_loads():
    out = subprocess.run(["node", "-e", f"process.stdout.write(JSON.stringify(require({json.dumps(str(STEPS_JS))})))"],
                         capture_output=True, text=True, check=True).stdout
    assert job.load_steps(STEPS_JS) == json.loads(out)


def test_a_missing_or_broken_list_stamps_the_kind_only(tmp_path):
    assert job.stage_name("draw", tmp_path / "none.js") == "draw"
    bad = tmp_path / "steps.js"
    bad.write_text("/*STEPS-JSON*/[{'key': broken]/*END-STEPS-JSON*/", encoding="utf-8")
    assert job.stage_name("draw", bad) == "draw"
    assert job.stage_name("unknown-kind") == "unknown-kind"


def test_a_list_of_the_wrong_shape_stamps_the_kind_only(tmp_path):
    for body in ('{"key": "draw"}', '[1, 2]', '[{"key": "draw"}]', '[{"kinds": ["draw"]}]', '[{"kinds": {"draw": "x"}, "key": "draw"}, null]',
                 '"text"', '[{"kinds": null}]'):
        f = tmp_path / "steps.js"
        f.write_text("/*STEPS-JSON*/" + body + "/*END-STEPS-JSON*/", encoding="utf-8")
        got = job.stage_name("recalc", f)
        assert got == "recalc", (body, got)
    f.write_text('/*STEPS-JSON*/[{"key": "edit3"}, {"kinds": {"draw": 7}}]/*END-STEPS-JSON*/', encoding="utf-8")
    assert job.stage_name("draw", f) == "draw"        # a name that is not text


# ---- a real draw through the installed bundle: reopen the exported Excel and DXF and read the stamp back
REPO = Path(__file__).resolve().parents[3]
ENGINE = REPO / "engine"
SAMPLE = REPO / "app" / "build" / "ci" / "sample-8-outlets.dxf"


@pytest.fixture(scope="module")
def installed(tmp_path_factory):
    sys.path.insert(0, str(ENGINE / "tools"))
    import bundle as B
    from build_bundle import build_bundle
    root = tmp_path_factory.mktemp("bundles")
    v = (ENGINE / "VERSION").read_text().strip()
    z = root / f"medgas-architect-v{v}.zip"
    build_bundle(ENGINE, z)
    res = B.install(z, root / "installed")
    assert res["ok"], res
    return root / "installed" / "medgas-architect" / v


def test_a_draw_job_stamps_its_step_into_the_excel_and_the_dxf(installed, tmp_path):
    import ezdxf
    import openpyxl
    want = "3 draw and calculate"
    assert job.stage_name("draw") == want
    out = tmp_path / "out"
    spec = {"kind": "draw", "bundle_dir": str(installed), "drawing": str(SAMPLE), "out": str(out), "unit": "m", "beds": None,
            "agent": "none", "app_version": "t", "run_id": "R1"}
    (tmp_path / "spec.json").write_text(json.dumps(spec), encoding="utf-8")
    p = subprocess.run([sys.executable, "-B", str(Path(job.__file__)), str(tmp_path / "spec.json")], capture_output=True, text=True, timeout=900)
    res = json.loads(next(x for x in reversed(p.stdout.splitlines()) if x.startswith("MEDGAS-RESULT "))[len("MEDGAS-RESULT "):])
    assert res["status"] == "done" and res["stamp"]["stage"] == want and res["stamp"]["written"] == {"xlsx": "ok", "dxf": "ok"}
    # reopen what was written
    wb = openpyxl.load_workbook(res["files"]["xlsx"])
    rows = {r[0]: r[1] for r in wb["MedGas Info"].iter_rows(values_only=True)}
    assert rows["stage"] == want
    doc = ezdxf.readfile(res["files"]["dxf"])
    texts = list(doc.modelspace().query('TEXT[layer=="MG-STAMP"]'))
    assert "stage: " + want in [t.dxf.text for t in texts]
    xd = next(t for t in texts if t.has_xdata("MEDGAS_STAMP")).get_xdata("MEDGAS_STAMP")
    assert json.loads("".join(v for _, v in xd))["stage"] == want
