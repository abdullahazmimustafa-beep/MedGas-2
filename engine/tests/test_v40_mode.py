"""4.0: run_job picks equipment mode for a marked drawing and the automatic planner for an unmarked one."""
import json
import shutil
from pathlib import Path

import pytest
import helpers  # noqa: F401  (puts the engine on sys.path)
from synthetic import make_floor
from medgas_architect.api import run_job

SAMPLE = Path(__file__).resolve().parents[2] / "app" / "build" / "ci" / "sample-8-outlets.dxf"


def test_an_unmarked_drawing_uses_the_automatic_planner(tmp_path):
    p = tmp_path / "floor.dxf"
    make_floor(str(p), {"rooms_per_side": 3})
    r = run_job(p, tmp_path / "job", unit="m", mode="auto")
    assert r["mode"] == "auto-planned"
    assert json.loads((tmp_path / "job" / "job-result.json").read_text())["mode"] == "auto-planned"
    assert not (tmp_path / "job" / "equipment.json").exists()          # the equipment reader's result is written only in equipment mode


def test_a_marked_drawing_keeps_the_equipment_mode(tmp_path):
    r = run_job(SAMPLE, tmp_path / "job", unit="m", mode="auto")
    assert r["mode"] == "equipment" and r["status"] == "done"
    assert (tmp_path / "job" / "equipment.json").exists()
    assert json.loads((tmp_path / "job" / "job-result.json").read_text())["mode"] == "equipment"


def test_the_mode_can_be_forced(tmp_path):
    r = run_job(SAMPLE, tmp_path / "job", unit="m", mode="equipment")
    assert r["mode"] == "equipment"
    with pytest.raises(ValueError):
        run_job(SAMPLE, tmp_path / "job2", unit="m", mode="sideways")
