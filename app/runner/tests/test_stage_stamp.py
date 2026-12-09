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
