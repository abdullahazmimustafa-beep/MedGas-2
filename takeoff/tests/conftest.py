import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
# The engine the tests run against: MEDGAS_BUNDLE, else the engine/ folder of this repository.
ENGINE = os.environ.get("MEDGAS_BUNDLE") or str(HERE.parents[1] / "engine")
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, ENGINE)
