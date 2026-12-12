"""0.3.1: the package says its own version in one way everywhere, and the release ZIP is built the same way every time."""
import importlib.util
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
BUILDER = ROOT / "tools" / "build_bundle.py"


def test_version_is_0_3_everywhere():
    import medgas_recalc
    assert (ROOT / "VERSION").read_text().strip() == "0.3.1"
    assert medgas_recalc.VERSION.startswith("MedGas-Recalc 0.3.1")
    assert (ROOT / "README.md").read_text().startswith("# MedGas-Recalc 0.3.1")


def _builder():
    spec = importlib.util.spec_from_file_location("recalc_build_bundle", BUILDER)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


@pytest.mark.skipif(not BUILDER.exists(), reason="the builder is not part of the release ZIP")
def test_the_release_zip_is_reproducible_and_has_the_layout_of_0_2(tmp_path):
    b = _builder()
    a1, a2 = tmp_path / "a.zip", tmp_path / "b.zip"
    h1 = b.build_bundle(ROOT, a1)
    (ROOT / "medgas_recalc" / "__pycache__").mkdir(exist_ok=True)           # caches never go into the ZIP
    (ROOT / "medgas_recalc" / "__pycache__" / "x.pyc").write_bytes(b"x")
    try:
        h2 = b.build_bundle(ROOT, a2)
    finally:
        (ROOT / "medgas_recalc" / "__pycache__" / "x.pyc").unlink()
    assert h1 == h2 and a1.read_bytes() == a2.read_bytes()
    names = zipfile.ZipFile(a1).namelist()
    assert names == sorted(names)
    top = {n.split("/")[0] for n in names}
    assert top == {"MedGas-Recalc-0.3.1"}
    for must in ("README.md", "VERSION", "medgas_recalc/api.py", "medgas_recalc/project.py", "medgas_recalc/ENGINEER_RULES_AR.md",
                 "tests/conftest.py", "tests/test_v03_auto_planned.py", "docs/2026-12-06-recalc-design-and-plan.md"):
        assert f"MedGas-Recalc-0.3.1/{must}" in names, must
    assert not any("__pycache__" in n or n.endswith(".pyc") for n in names)
    assert not any("/tools/" in n for n in names)
