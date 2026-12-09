import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[4]
JOB = REPO / "app" / "runner" / "job.py"
BUNDLE_ZIP = REPO / "bundles" / "medgas-architect-v4.1.zip"
sys.path.insert(0, str(Path(__file__).parent))
import drawings  # noqa: E402


@pytest.fixture(scope="session")
def bundle_dir(tmp_path_factory):
    root = tmp_path_factory.mktemp("bundles")
    r = subprocess.run([sys.executable, str(REPO / "app/runner/bundle.py"), "install",
                        str(BUNDLE_ZIP), str(root)], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    found = sorted(p for p in root.glob("*/*") if p.is_dir())
    assert found, f"no installed bundle under {root}"
    return found[0]


@pytest.fixture(scope="session")
def dxf(tmp_path_factory):
    d = tmp_path_factory.mktemp("drawings")
    return {
        "mm": drawings.make_mm_two_floors(str(d / "mm_two_floors.dxf")),
        "mm_revised": drawings.make_mm_two_floors(str(d / "mm_revised.dxf"), revised=True),
        "m_twin": drawings.make_mm_two_floors(str(d / "m_twin.dxf"), unit_mm=False),
        "mm_rot27": drawings.make_mm_two_floors(str(d / "mm_rot27.dxf"), angle=27.0),
        "m_rot30_arabic": drawings.make_m_rotated_twin(str(d / "m_rot30_arabic.dxf")),
        "m_arabic_bed": drawings.make_m_rotated(str(d / "m_arabic_bed.dxf")),
        "marked": drawings.make_marked(str(d / "marked.dxf")),
    }


@pytest.fixture
def run(bundle_dir, tmp_path):
    counter = {"n": 0}

    def _run(kind, drawing, unit="mm", **extra):
        counter["n"] += 1
        out = tmp_path / f"out{counter['n']}"
        spec = dict(kind=kind, bundle_dir=str(bundle_dir), drawing=str(drawing),
                    out=str(out), unit=unit, beds=None, agent="none",
                    cache_dir=str(tmp_path / "cache"), app_version="acc",
                    run_id=f"acc{counter['n']}")
        spec.update(extra)
        sp = tmp_path / f"spec{counter['n']}.json"
        sp.write_text(json.dumps(spec))
        env = {k: v for k, v in os.environ.items() if k != "ANTHROPIC_API_KEY"}
        p = subprocess.run([sys.executable, str(JOB), str(sp)], capture_output=True,
                           text=True, env=env, timeout=600)
        lines = [l for l in p.stdout.strip().splitlines() if l.strip()]
        result = None
        if lines:
            last = lines[-1]
            last = last[len("MEDGAS-RESULT "):] if last.startswith("MEDGAS-RESULT ") else last
            try:
                result = json.loads(last)
            except ValueError:
                result = None
        return type("Run", (), dict(proc=p, result=result, out=out))
    return _run


def write_answers(path, **body):
    body = {"format": "medgas-answers/1.0", **body}
    Path(path).write_text(json.dumps(body))
    return str(path)
