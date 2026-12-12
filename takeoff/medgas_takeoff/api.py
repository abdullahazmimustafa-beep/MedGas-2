"""Application entry point of MedGas Takeoff (nothing is imported from the engine bundle until a function needs it)."""
from __future__ import annotations

import os
import sys
from pathlib import Path

from . import VERSION  # noqa: F401


def use_engine(path=None):
    """Put the engine bundle on the import path: ``path``, else MEDGAS_BUNDLE, else the engine/ folder beside this
    package in the repository; when none of these holds it but the engine is importable already (the application's
    job runner puts the installed bundle on the path), that one is used. Returns the folder used, or None."""
    folder = path or os.environ.get("MEDGAS_BUNDLE") or str(Path(__file__).resolve().parents[2] / "engine")
    if not (Path(folder) / "medgas_architect").is_dir():
        import importlib.util
        if path is None and importlib.util.find_spec("medgas_architect") is not None:
            return None                       # the application put the installed engine bundle on the path already
        raise FileNotFoundError("engine bundle not found at %s (set MEDGAS_BUNDLE)" % folder)
    if folder not in sys.path:
        sys.path.insert(0, folder)
    return folder


def propose_layers(drawing, unit_m, learned=None):
    """The layer table for the engineer to confirm: {layer: {gas, diameter_mm, evidence, confidence, candidate}}."""
    from . import reader
    return reader.propose_layers(drawing, unit_m, learned=learned)


def read_drawing(drawing, unit_m, answers=None, confirm_unit=False, learned=None, dumped=None):
    """Read the drawing (never written): (model, networks). ``unit_m`` is metres per drawing unit, always given.
    ``answers``: the engineer's confirmations (layers, conflicts, symbols, sources); unconfirmed layers are excluded."""
    from . import reader
    model = reader.read(drawing, unit_m, answers=answers, confirm_unit=confirm_unit, learned=learned, dumped=dumped)
    return model, reader.pipes.networks(model, answers)


def calculate(model, networks, answers=None, engine=None):
    """Flow, design length, diameters and pressure drop of every gas (see calc.py), with status COMPLETE/INCOMPLETE."""
    use_engine(engine)
    from . import calc
    return calc.calculate(model, networks, answers)


def run_takeoff(drawing, out_dir, unit, answers_file=None, log=print, learned=None, hospital_beds=None):
    """Read, calculate, ask and write the outputs (see run.py). Status done | questions | stopped."""
    from .run import run_takeoff as _run
    return _run(drawing, out_dir, unit, answers_file=answers_file, log=log, learned=learned, hospital_beds=hospital_beds)
