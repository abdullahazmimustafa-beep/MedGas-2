import os, sys
from pathlib import Path
HERE = Path(__file__).resolve().parent
# The engine the tests run against: MEDGAS_BUNDLE, else the engine/ folder of this repository (when this package sits in it).
_REPO_ENGINE = HERE.parents[1] / "engine"
BUNDLE = os.environ.get("MEDGAS_BUNDLE") or (str(_REPO_ENGINE) if (_REPO_ENGINE / "medgas_architect").is_dir() else "/home/claude/rx/MedGas-Architect-v3.1")
sys.path.insert(0, str(HERE.parent)); sys.path.insert(0, BUNDLE)
