"""Regression checks for application-to-engine handoffs and safe packaging."""
from pathlib import Path
import sys
import types

import pytest

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "app/runner"))
import job


@pytest.mark.parametrize("beds", [-5, 0, 1.9, True, "4.75", "NaN"])
def test_invalid_capacity_is_not_silently_truncated(beds):
    with pytest.raises(ValueError, match="positive integer"):
        job._project({"beds": beds})


def test_supplied_capacity_is_used_in_calculation_only(tmp_path, monkeypatch):
    seen = {}

    def run(*args, **kw):
        seen.update(kw)
        return {"status": "done"}

    monkeypatch.setitem(sys.modules, "medgas_takeoff.api", types.SimpleNamespace(run_takeoff=run))
    job._takeoff({"beds": 300, "unit": "m", "drawing": "trial.dxf"}, tmp_path)
    assert seen["hospital_beds"] == 300
    assert job._project({"beds": None}) == {}


def test_mac_stage_and_pack_use_verified_temporary_outputs():
    for script, marker in [("update-mac.command", 'open "$DMG"'), ("make-pack.sh", "pack written:")]:
        text = (ROOT / "app/build" / script).read_text()
        assert "mktemp" in text
        assert text.index("gzip -t") < text.index('mv -f "$') < text.index(marker)
    update = (ROOT / "app/build/update-mac.command").read_text()
    assert "codesign --verify" in update and '|| stop "A library' in update
