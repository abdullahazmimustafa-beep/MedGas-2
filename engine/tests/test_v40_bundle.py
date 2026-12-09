"""v4.0: the reproducible runtime bundle builder (engine/tools/build_bundle.py)."""
import sys
import zipfile
from pathlib import Path

ENGINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ENGINE / "tools"))
from build_bundle import build_bundle  # noqa: E402

V = (ENGINE / "VERSION").read_text().strip()


def test_bundle_layout_matches_the_runtime_bundle(tmp_path):
    build_bundle(ENGINE, tmp_path / "b.zip")
    names = zipfile.ZipFile(tmp_path / "b.zip").namelist()
    assert all(n.startswith(f"medgas-architect-v{V}/") for n in names)
    assert f"medgas-architect-v{V}/medgas_architect/api.py" in names
    assert f"medgas-architect-v{V}/VERSION" in names
    assert f"medgas-architect-v{V}/requirements.txt" in names
    assert f"medgas-architect-v{V}/rules/engineer-rules.json" in names
    assert not [n for n in names if "/tests/" in n or "__pycache__" in n or "/experiments/" in n]


def test_bundle_is_reproducible(tmp_path):
    assert build_bundle(ENGINE, tmp_path / "a.zip") == build_bundle(ENGINE, tmp_path / "b.zip")
    assert (tmp_path / "a.zip").read_bytes() == (tmp_path / "b.zip").read_bytes()
    assert all(i.date_time == (1980, 1, 1, 0, 0, 0) for i in zipfile.ZipFile(tmp_path / "a.zip").infolist())
