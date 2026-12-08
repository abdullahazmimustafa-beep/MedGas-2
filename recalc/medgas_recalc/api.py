"""Application entry point of MedGas Recalc (imports nothing from the engine bundle until a function is called)."""
from __future__ import annotations

from . import VERSION  # noqa: F401


def export_edit(run_dir, architect_dxf, edit_dxf, project=None, log=print):
    """Write the file the engineer edits. Returns counts (route_lines, outlets, todo)."""
    from .run import export_edit as _export
    return _export(run_dir, architect_dxf, edit_dxf, project=project, log=log)


def recalc(run_dir, architect_dxf, edited_dxf, out_dir, project=None, log=print):
    """Read the edited file and, when it can be read without guessing, write a complete new run in out_dir.
    Returns the report (status: done | problems)."""
    from .run import recalc as _recalc
    return _recalc(run_dir, architect_dxf, edited_dxf, out_dir, project=project, log=log)


def check(run_dir, edited_dxf, project=None):
    """Read and check only (seconds, nothing is written): the report with blocking problems and notices."""
    from .run import read
    return read(run_dir, edited_dxf, project=project)[0]


def engineer_rules_ar():
    from pathlib import Path
    return (Path(__file__).parent / "ENGINEER_RULES_AR.md").read_text(encoding="utf-8")
