"""first_install.py: the installer installs every shipped package once, so the first start of the app is ready."""
import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]


def run(src, dst):
    p = subprocess.run([sys.executable, "-B", str(HERE.parent / "first_install.py"), str(src), str(dst)], capture_output=True, text=True)
    return p.returncode, json.loads(p.stdout.strip().splitlines()[-1])


def test_installs_every_shipped_package_and_a_second_run_changes_nothing(tmp_path):
    src = tmp_path / "shipped"
    src.mkdir()
    for z in ("medgas-architect-v3.3.zip", "medgas-recalc-0.2.zip"):
        (src / z).write_bytes((REPO / "bundles" / z).read_bytes())
    code, rec = run(src, tmp_path / "bundles")
    assert code == 0 and rec["ok"]
    assert sorted(r["file"] for r in rec["installed"]) == ["medgas-architect-v3.3.zip", "medgas-recalc-0.2.zip"]
    assert (tmp_path / "bundles" / "medgas-architect" / "3.3" / "bundle.json").exists()
    code, rec = run(src, tmp_path / "bundles")
    assert code == 0 and rec["ok"] and all(r.get("already") for r in rec["installed"])


def test_a_broken_package_is_reported_but_the_others_still_install(tmp_path):
    src = tmp_path / "shipped"
    src.mkdir()
    (src / "medgas-architect-v3.3.zip").write_bytes((REPO / "bundles" / "medgas-architect-v3.3.zip").read_bytes())
    (src / "broken.zip").write_bytes(b"not a zip")
    code, rec = run(src, tmp_path / "bundles")
    assert code == 0                      # the installer never stops on it: the app installs again at its first start
    assert not rec["ok"]
    assert [r["file"] for r in rec["installed"] if r["ok"]] == ["medgas-architect-v3.3.zip"]
