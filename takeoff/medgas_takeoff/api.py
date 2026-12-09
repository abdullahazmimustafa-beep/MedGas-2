"""Application entry point of MedGas Takeoff (nothing is imported from the engine bundle until a function needs it)."""
from __future__ import annotations

import os
import sys
from pathlib import Path

from . import VERSION  # noqa: F401


def use_engine(path=None):
    """Put the engine bundle on the import path: ``path``, else MEDGAS_BUNDLE, else the engine/ folder beside this
    package in the repository. Returns the folder used. The engine is imported, never copied or edited."""
    folder = path or os.environ.get("MEDGAS_BUNDLE") or str(Path(__file__).resolve().parents[2] / "engine")
    if not (Path(folder) / "medgas_architect").is_dir():
        raise FileNotFoundError("engine bundle not found at %s (set MEDGAS_BUNDLE)" % folder)
    if folder not in sys.path:
        sys.path.insert(0, folder)
    return folder


def read_drawing(drawing, unit_m, confirm_unit=False):
    """Read the drawing (never written): (model, networks). ``unit_m`` is metres per drawing unit, always given."""
    from . import reader
    model = reader.read(drawing, unit_m, confirm_unit=confirm_unit)
    return model, reader.pipes.networks(model)


def calculate(model, networks, answers=None, engine=None):
    """Flow, design length, diameters and pressure drop of every gas (see calc.py)."""
    use_engine(engine)
    from . import calc
    return calc.calculate(model, networks, answers)
