"""Final review I3: the Mac app must start from what the build copies. The pack check lists every file the
application loads (main.js requires, files main.js opens beside itself, the page's scripts, the runner's own
modules) and every bundle the feed names; a missing one stops the build."""
import json
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
APP = HERE.parent.parent
REPO = APP.parent
CHECK = APP / "build" / "check_pack.py"


def _check(app_dir, *extra):
    return subprocess.run([sys.executable, "-B", str(CHECK), str(app_dir), *extra], capture_output=True, text=True)


def _copy_app(dst):
    shutil.copytree(APP, dst, ignore=shutil.ignore_patterns("build", "test", "tests", "__pycache__", "node_modules"))
    return dst


def test_the_source_app_passes_the_pack_check():
    r = _check(APP, "--bundles", str(REPO / "bundles"), "--feed", str(REPO / "updates.json"))
    assert r.returncode == 0, r.stdout + r.stderr


def test_a_missing_module_or_template_stops_the_check(tmp_path):
    a = _copy_app(tmp_path / "app")
    assert _check(a).returncode == 0
    (a / "lib" / "answers.js").unlink()
    (a / "templates" / "MedGas-Block-Template.dxf").unlink()
    (a / "runner" / "questions_job.py").unlink()
    r = _check(a)
    assert r.returncode != 0
    for name in ("lib/answers.js", "templates/MedGas-Block-Template.dxf", "runner/questions_job.py"):
        assert name in r.stdout, r.stdout


def test_a_bundle_named_by_the_feed_must_be_in_the_pack(tmp_path):
    b = tmp_path / "bundles"
    b.mkdir()
    r = _check(APP, "--bundles", str(b), "--feed", str(REPO / "updates.json"))
    assert r.returncode != 0 and "medgas-architect-v4.0.zip" in r.stdout


def test_the_assembly_copies_lib_templates_and_docs_and_runs_the_check():
    src = (APP / "build" / "assemble-mac.sh").read_text()
    line = next(l for l in src.splitlines() if l.startswith("cp -R \"$SRC/package.json\""))
    for d in ("lib", "templates", "docs", "renderer", "runner"):
        assert f'"$SRC/{d}"' in line
    assert "check_pack.py" in src
    upd = (APP / "build" / "update-mac.command").read_text()
    assert "check_pack.py" in upd
    pack = (APP / "build" / "make-pack.sh").read_text()
    assert "check_pack.py" in pack
