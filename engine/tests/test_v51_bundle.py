"""Engine 5.1 bundle: the version, and the visual reading's prompt, schema and settings ship with it."""
import os
import sys
import zipfile


def test_the_51_bundle_ships_the_visual_reading(tmp_path):
    engine = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    sys.path.insert(0, os.path.join(engine, "tools"))
    from build_bundle import build_bundle
    v = open(os.path.join(engine, "VERSION")).read().strip()
    assert v in ("5.1", "5.2", "5.3", "5.4")              # 5.2 (one round) and 5.3 keep everything 5.1 shipped
    build_bundle(engine, tmp_path / "b.zip")
    names = zipfile.ZipFile(tmp_path / "b.zip").namelist()
    for f in ("agent/prompts/floor-reading-1.1.md", "agent/schema/hybrid-floor-reading-1.json", "config/visual.json",
              "understand/visual.py", "plan/recovery.py"):
        assert f"medgas-architect-v{v}/medgas_architect/{f}" in names, f
    assert not any("agent-requests" in n or "visual-replies" in n for n in names)        # transport files never ship
    from medgas_architect.pipeline import VERSION
    assert VERSION == f"MedGas-Architect {v}"
