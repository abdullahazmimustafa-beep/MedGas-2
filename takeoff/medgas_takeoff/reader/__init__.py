"""Reader of the takeoff bundle: a drawing with its gas pipes drawn in full -> units, valve boxes, per-gas networks.

    model = reader.read("drawing.dxf", unit_m=0.001)      # units, boxes, groups, issues (never writes the drawing)
    nets = reader.pipes.networks(model)                    # per gas: nodes, edges, source, risers, labels, review
"""
from . import dump, geom, gread, groups, net, pipes  # noqa: F401
from .gread import NoPipesError, UnitSanityError  # noqa: F401


def read(dxf_path, unit_m, confirm_unit=False):
    """Read one drawing. ``unit_m``: metres per drawing unit, chosen by the engineer (always given, never guessed).
    Raises UnitSanityError when that unit makes the plan sheets smaller or larger than a building."""
    dumped = dump.dump(str(dxf_path))
    model = gread.read(dumped, unit_m, confirm_unit=confirm_unit)
    model["loaded_via"] = dumped["loaded_via"]
    model["_mleaders"] = dumped["mleaders"]
    drafted = groups.draft(model, dumped["ents"])
    model["groups"] = drafted["groups"]
    model["unassigned_units"] = drafted["unassigned_units"]
    model["group_review"] = drafted["review"]
    return model


def public(model):
    """The model without its in-memory working data (keys starting with an underscore, sheet segment indexes)."""
    out = {k: v for k, v in model.items() if not k.startswith("_")}
    out["sheets"] = [{k: v for k, v in sh.items() if k != "seg_idx"} for sh in model["sheets"]]
    return out
