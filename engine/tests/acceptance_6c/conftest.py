"""Black-box harness: installs the engine bundle once, runs jobs through app/runner/job.py (agent "none")."""
from __future__ import annotations

import glob
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
sys.path.insert(0, str(HERE))

from gen_drawings import Frame, Spec, build  # noqa: E402


@pytest.fixture(scope="session")
def bundle_dir(tmp_path_factory):
    dest = tmp_path_factory.mktemp("bundle")
    r = subprocess.run([sys.executable, str(REPO / "app/runner/bundle.py"), "install",
                        str(REPO / "bundles/medgas-architect-v4.1.zip"), str(dest)],
                       capture_output=True, text=True, cwd=REPO)
    assert r.returncode == 0, r.stdout + r.stderr
    found = sorted(glob.glob(str(dest / "*" / "*")))
    assert found, "bundle folder missing"
    return found[0]


class Runner:
    def __init__(self, bundle_dir, root: Path):
        self.bundle_dir, self.root, self.cache = bundle_dir, root, {}

    def drawing(self, name: str, spec: Spec) -> tuple[Path, dict]:
        p = self.root / f"{name}.dxf"
        info = build(spec, p)
        return p, info

    def run(self, kind: str, name: str, dxf: Path, unit: str, run_tag: str = "a", stage: str | None = None) -> dict:
        key = (kind, name, unit, run_tag, stage)
        if key in self.cache:
            return self.cache[key]
        out = self.root / f"out-{kind}-{name}-{run_tag}"
        spec = {"kind": kind, "bundle_dir": self.bundle_dir, "drawing": str(dxf), "out": str(out), "unit": unit,
                "beds": None, "agent": "none", "cache_dir": str(self.root / f"cache-{name}-{run_tag}"),
                "app_version": "acceptance-6c", "run_id": f"{name}-{run_tag}"}
        if stage:
            spec["stage"] = stage
        sp = self.root / f"spec-{kind}-{name}-{run_tag}.json"
        sp.write_text(json.dumps(spec))
        env = {k: v for k, v in os.environ.items() if k != "ANTHROPIC_API_KEY"}
        r = subprocess.run([sys.executable, str(REPO / "app/runner/job.py"), str(sp)], capture_output=True, text=True,
                           cwd=REPO, env=env, timeout=1500)
        last = [ln for ln in r.stdout.splitlines() if ln.strip()][-1] if r.stdout.strip() else ""
        assert "MEDGAS-RESULT" in last, f"no result line; rc={r.returncode}\nstdout tail={r.stdout[-800:]}\nstderr tail={r.stderr[-800:]}"
        res = json.loads(last.split("MEDGAS-RESULT", 1)[1])
        res["_out"] = out
        res["_rc"] = r.returncode
        res["_cmd"] = f"python3 app/runner/job.py {sp}"
        self.cache[key] = res
        return res


@pytest.fixture(scope="session")
def runner(bundle_dir, tmp_path_factory):
    return Runner(bundle_dir, tmp_path_factory.mktemp("work"))


def load(out: Path, name: str):
    return json.loads((Path(out) / name).read_text(encoding="utf-8"))


def regions_with(out: Path, label: str):
    """Regions of understanding.json that carry a given text label."""
    u = load(out, "understanding.json")
    return [r for rs in u["regions"].values() for r in rs.values() if any(l[1] == label for l in r["labels"])]


def shaft_items(res: dict):
    return [x for x in res.get("for_engineer", []) if x["id"].startswith("P-SHAFTLABEL")]
